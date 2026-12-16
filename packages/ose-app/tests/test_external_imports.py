import hashlib
import importlib
import io
from types import SimpleNamespace

import openpyxl
import pytest
from flask import Flask
from github import GithubException, UnknownObjectException
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

from ose.ontology.import_sheet import read_import_sheet, read_term_table
from ose.project import Project
from ose_app import routes
from ose_app.services.TermLookupService import LookupOntology, LookupTerm, TermLookupService

external = importlib.import_module("ose_app.routes.api.external")

SHEET = "imports/External.xlsx"
PARENTS = "imports/New_Parents.csv"
LABELS = "imports/New_Labels.csv"


def blob_sha(content: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def workbook(*rows) -> bytes:
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class GitHub:
    """Fake PyGithub client serving the files of a single branch"""

    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.commits: list[dict] = []

    def get_repo(self, full_name):
        return self

    def get_branches(self):
        return [SimpleNamespace(name="main")]

    def get_contents(self, path, ref=None):
        if path not in self.files:
            raise UnknownObjectException(404, {}, {})
        return SimpleNamespace(sha=blob_sha(self.files[path]), encoding="base64", decoded_content=self.files[path])

    def update_file(self, path, message, content, sha, branch=None):
        if sha != blob_sha(self.files[path]):
            raise GithubException(409, {}, {})
        return self.create_file(path, message, content, branch)

    def create_file(self, path, message, content, branch=None):
        self.files[path] = content
        self.commits.append({"path": path, "message": message, "branch": branch})
        return {"content": SimpleNamespace(sha=blob_sha(content))}


class Permissions:
    def __init__(self, *permissions: str):
        self.permissions = set(permissions)

    def current_user_has_permissions(self, *permissions, repository=None):
        return repository == "EX" and all(p in self.permissions for p in permissions)


class Configuration:
    def __init__(self, project):
        self.project = project

    def get(self, name):
        return self.project if name == "EX" else None


class Lookup(TermLookupService):
    name = "Fake lookup"
    term_url = "https://example.org/{id}"

    def search(self, query, ontology=None):
        return [LookupTerm(id="BFO:0000015", label="process")]

    def ontology(self, ontology_id):
        return LookupOntology(id="obi", prefix="OBI", iri="http://purl.obolibrary.org/obo/obi/obi.owl")

    def parents(self, term_id):
        return [LookupTerm(id="BFO:0000015", label="process"), LookupTerm(id="GO:1", label="go")]


@pytest.fixture
def api(request):
    project = Project.model_validate({
        "short_name": "EX", "full_name": "Example", "iri_prefix": "http://example.org/",
        "short_repository_name": "ex", "full_repository_name": "example/ex", "main_branch": "main",
        "external": {"sources": [SHEET], "target": "external.owl", "addParentsFile": PARENTS,
                     "renameTermFile": LABELS},
        "files": {}, "build_configurations": [],
    })
    gh = GitHub({
        SHEET: workbook(["Ontology ID", "IRI", "IDs", "Note"],
                        ["BFO", "http://purl.obolibrary.org/obo/bfo.owl", "process [BFO:0000015]", "keep me"],
                        ["BROKEN", "http://example.org/broken.owl", "no id", None]),
        PARENTS: b"ID,NEW PARENT ID,Comment\r\nID,SC %,\r\nGO:1,BFO:2,x\r\n",
    })
    permissions = Permissions(*getattr(request, "param", ("view", "edit", "add-external-ontology")))
    config, lookup = Configuration(project), Lookup()

    app = Flask(__name__)
    app.register_error_handler(HTTPException, routes._handle_http_exception)
    app.register_error_handler(ValidationError, external.invalid_request)
    app.add_url_rule("/api/imports", "get",
                     lambda: external.get_imports.__wrapped__("EX", gh, config, permissions, lookup))
    app.add_url_rule("/api/imports/sheets/<path:path>", "sheet", methods=["PUT"],
                     view_func=lambda path: external.save_import_sheet.__wrapped__("EX", path, gh, config, permissions))
    app.add_url_rule("/api/import", "import", methods=["POST"],
                     view_func=lambda: external.import_term.__wrapped__("EX", gh, config, permissions, lookup))
    app.add_url_rule("/api/imports/tables/<any(renamings, new_parents):kind>", "table", methods=["PUT"],
                     view_func=lambda kind: external.save_term_table.__wrapped__("EX", kind, gh, config, permissions))
    app.add_url_rule("/api/guess-parent", "guess", methods=["POST"],
                     view_func=lambda: external.guess_parent.__wrapped__(lookup))
    return app.test_client(), gh


def test_get_lists_sheets_tables_and_permissions(api):
    client, gh = api
    data = client.get("/api/imports").get_json()

    [sheet] = data["sheets"]
    assert sheet["sha"] == blob_sha(gh.files[SHEET])
    assert sheet["rows"][0]["imported_terms"] == [{"id": "BFO:0000015", "label": "process"}]
    assert [(r["row"], r["cells"]["IDs"]) for r in sheet["invalid"]] == [(3, "no id")]
    assert data["tables"]["new_parents"]["table"]["template"] == ["ID", "SC %", ""]
    assert data["tables"]["renamings"]["sha"] is None
    assert data["tables"]["renamings"]["table"]["columns"] == ["ID", "TYPE", "NEW LABEL"]
    assert data["permissions"] == {"edit": True, "manage_ontologies": True}
    assert data["lookup"]["term_url"] == "https://example.org/{id}"


def test_save_sheet_commits_and_detects_conflicts(api):
    client, gh = api
    sheet = client.get("/api/imports").get_json()["sheets"][0]
    rows = sheet["rows"]
    rows[0]["imported_terms"].append({"id": "BFO:0000023", "label": "role"})
    headers = {"If-Match": f'"{sheet["sha"]}"'}

    response = client.put(f"/api/imports/sheets/{SHEET}", json={"rows": rows}, headers=headers)

    assert response.status_code == 200, response.get_json()
    assert response.get_json()["sheet"]["sha"] == blob_sha(gh.files[SHEET])
    assert gh.commits[0]["message"] == "Update imports in External.xlsx\n\nBFO: change imported_terms +BFO:0000023"
    written = openpyxl.load_workbook(io.BytesIO(gh.files[SHEET])).active
    assert [c.value for c in written[2]][3] == "keep me"
    assert [c.value for c in written[3]][0] == "BROKEN"

    stale = client.put(f"/api/imports/sheets/{SHEET}", json={"rows": rows}, headers=headers)
    assert stale.status_code == 409
    assert client.put(f"/api/imports/sheets/{SHEET}", json={"rows": rows}).status_code == 409


def test_invalid_rows_and_unknown_files_are_rejected(api):
    client, gh = api
    sheet = client.get("/api/imports").get_json()["sheets"][0]
    headers = {"If-Match": f'"{sheet["sha"]}"'}

    no_id = sheet["rows"] + [{"id": "OBI", "iri": None, "imported_terms": [{"id": None, "label": "planned process"}]}]
    assert client.put(f"/api/imports/sheets/{SHEET}", json={"rows": no_id}, headers=headers).status_code == 400
    no_iri = sheet["rows"] + [{"id": "OBI", "imported_terms": [{"id": "OBI:1", "label": "planned process"}]}]
    response = client.put(f"/api/imports/sheets/{SHEET}", json={"rows": no_iri}, headers=headers)
    assert response.status_code == 400
    assert "OBI needs an IRI" in response.get_json()["error"]
    assert client.put("/api/imports/sheets/other.xlsx", json={"rows": []}, headers=headers).status_code == 404
    assert gh.commits == []


@pytest.mark.parametrize("api", [("view", "edit")], indirect=True)
def test_changing_ontologies_needs_permission(api):
    client, gh = api
    data = client.get("/api/imports").get_json()
    assert data["permissions"] == {"edit": True, "manage_ontologies": False}
    sheet = data["sheets"][0]
    headers = {"If-Match": f'"{sheet["sha"]}"'}

    assert client.put(f"/api/imports/sheets/{SHEET}", json={"rows": []}, headers=headers).status_code == 403

    rows = sheet["rows"]
    rows[0]["excluding"] = [{"id": "BFO:0000040", "label": "material entity"}]
    assert client.put(f"/api/imports/sheets/{SHEET}", json={"rows": rows}, headers=headers).status_code == 200


def test_save_tables(api):
    client, gh = api
    tables = client.get("/api/imports").get_json()["tables"]

    parents = tables["new_parents"]
    parents["table"]["rows"].append({"ID": "GO:3", "NEW PARENT ID": "BFO:4", "Comment": ""})
    response = client.put("/api/imports/tables/new_parents", json=parents["table"],
                          headers={"If-Match": f'"{parents["sha"]}"'})
    assert response.status_code == 200, response.get_json()
    assert gh.files[PARENTS] == b"ID,NEW PARENT ID,Comment\r\nID,SC %,\r\nGO:1,BFO:2,x\r\nGO:3,BFO:4,\r\n"
    assert gh.commits[-1]["message"] == "Update New_Parents.csv\n\nAdd GO:3"

    renamings = tables["renamings"]["table"]
    renamings["rows"].append({"ID": "OBI:1", "TYPE": "class", "NEW LABEL": "organisation"})
    assert client.put("/api/imports/tables/renamings", json=renamings).status_code == 200
    assert read_term_table(gh.files[LABELS]).rows == renamings["rows"]
    assert client.put("/api/imports/tables/renamings", json=renamings).status_code == 409

    invalid = client.put("/api/imports/tables/renamings", json={"columns": ["ID"], "rows": []},
                         headers={"If-Match": f'"{blob_sha(gh.files[LABELS])}"'})
    assert invalid.status_code == 400
    assert client.put("/api/imports/tables/other", json=renamings).status_code == 404


def test_import_adds_terms_to_the_configured_spreadsheet(api):
    client, gh = api

    response = client.post("/api/import", json={"ontologyId": "bfo", "terms": [{"id": "BFO:0000023", "label": "role"}]})
    assert response.status_code == 201, response.get_json()
    assert [t.id for t in read_import_sheet(gh.files[SHEET]).rows[0].imported_terms] == ["BFO:0000015", "BFO:0000023"]

    assert client.post("/api/import", json={"ontologyId": "BFO", "terms": [{"id": "BFO:0000023", "label": "role"}]}
                       ).status_code == 200
    assert len(gh.commits) == 1

    response = client.post("/api/import", json={"ontologyId": "OBI",
                                                "prefix": '"OBI: http://purl.obolibrary.org/obo/OBI_"',
                                                "terms": [{"id": "OBI:0000011", "label": "planned process"}]})
    assert response.status_code == 201
    obi = read_import_sheet(gh.files[SHEET]).rows[1]
    assert (obi.id, obi.iri, obi.root_id.id) == ("OBI", "http://purl.obolibrary.org/obo/obi/obi.owl", "BFO:0000001")
    assert obi.prefixes == [("OBI", "http://purl.obolibrary.org/obo/OBI_")]

    invalid = client.post("/api/import", json={"ontologyId": "IAO", "prefix": "IAO http://purl.obolibrary.org/obo/IAO_",
                                               "terms": [{"id": "IAO:0000030", "label": "information content entity"}]})
    assert invalid.status_code == 400


@pytest.mark.parametrize("api", [("view", "edit")], indirect=True)
def test_import_of_a_new_ontology_needs_permission(api):
    client, gh = api
    response = client.post("/api/import", json={"ontologyId": "OBI",
                                                "terms": [{"id": "OBI:0000011", "label": "planned process"}]})
    assert response.status_code == 403
    assert gh.commits == []


def test_guess_parent_skips_terms_of_the_same_ontology(api):
    client, _ = api
    response = client.post("/api/guess-parent", json={"term": {"id": "GO:2", "label": "x"}, "parent": {"label": "p"}})
    assert response.get_json() == [{"ontology_id": "BFO", "term": {"id": "BFO:0000015", "label": "process"}}]
