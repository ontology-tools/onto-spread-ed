import os
from typing import Annotated, Iterable, Literal, Optional, cast

from flask import Blueprint, abort, jsonify, request
from github import Github, GithubException, UnknownObjectException
from pydantic import BaseModel, BeforeValidator, Field, TypeAdapter, ValidationError

from ose.ontology.import_sheet import (ID, NEW_TERM_TABLES, TERM_FIELDS, ImportRow, ImportSheet, TermTable,
                                       TermTableKind, diff_rows, new_import_sheet, parse_cell, read_import_sheet,
                                       read_term_table, validate_imports, validate_term_table, write_import_sheet,
                                       write_term_table)
from ose.project import Project
from ose.schema import TermIdentifier, UnresolvedTermIdentifier
from ose_app.guards.with_permission import requires_permissions
from ose_app.PermissionManager import PermissionManager
from ose_app.services.ConfigurationService import ConfigurationService
from ose_app.services.TermLookupService import LookupServiceError, TermLookupService
from ose_app.utils.github import get_branches, get_content, save_file

bp = Blueprint("api_external", __name__, url_prefix="/api/external")

CONFLICT = "The file was changed meanwhile. Reload it and apply your changes again."


@bp.errorhandler(ValidationError)
def invalid_request(e: ValidationError):
    return jsonify({"success": False, "error": f"Invalid request: {e}"}), 400


@bp.errorhandler(LookupServiceError)
def lookup_failed(e: LookupServiceError):
    return jsonify({"success": False, "error": str(e)}), 502


class GuessParentRequest(BaseModel):
    term: TermIdentifier
    parent: UnresolvedTermIdentifier


class ImportRequest(BaseModel):
    ontologyId: str = Field(min_length=2)
    terms: list[TermIdentifier] = Field(min_length=1)
    purl: Optional[str] = None
    rootId: Annotated[TermIdentifier, BeforeValidator(lambda v: parse_cell("root_id", v))] = TermIdentifier(
        id="BFO:0000001", label="entity")
    intermediates: Literal["all", "minimal", "none"] = "all"
    prefix: Annotated[list[tuple[str, str]], BeforeValidator(lambda v: parse_cell("prefixes", v))] = []
    branch: Optional[str] = None


def _project(repo: str, config: ConfigurationService, permission_manager: PermissionManager) -> Project:
    project = config.get(repo)
    if project is None or not permission_manager.current_user_has_permissions(repository=repo):
        abort(404, f"No such repository '{repo}'")
    return project


def _read(gh: Github, project: Project, path: str, branch: str) -> tuple[Optional[str], Optional[bytes]]:
    try:
        return get_content(gh, project.full_repository_name, path, branch)
    except UnknownObjectException:
        return None, None


def _commit(gh: Github, project: Project, path: str, content: bytes, branch: str, sha: Optional[str], title: str,
            changes: Iterable[object]) -> str:
    message = "\n".join([title, "", *map(str, changes)]).strip()
    try:
        return save_file(gh, project.full_repository_name, path, content, message, branch, sha=sha)
    except GithubException as e:
        if e.status in (409, 422):
            abort(409, CONFLICT)
        raise


def _sheet_json(path: str, sha: Optional[str], content: Optional[bytes]) -> dict:
    try:
        sheet, error = read_import_sheet(content or new_import_sheet()), None
    except Exception as e:
        sheet, sha, error = ImportSheet(columns=[]), None, f"The file could not be read: {e}"
    return {"path": path, "sha": sha, "error": error, **sheet.model_dump(mode="json")}


def _table_json(kind: TermTableKind, path: str, sha: Optional[str], content: Optional[bytes]) -> dict:
    try:
        table, error = read_term_table(content) if content is not None else NEW_TERM_TABLES[kind], None
    except Exception as e:
        table, sha, error = None, None, f"The file could not be read: {e}"
    return {"path": path, "sha": sha, "error": error, "table": table.model_dump(mode="json") if table else None}


@bp.route("/<repo>/imports", methods=["GET"])
@requires_permissions("view")
def get_imports(repo: str, gh: Github, config: ConfigurationService, permission_manager: PermissionManager,
                lookup: TermLookupService):
    project = _project(repo, config, permission_manager)
    branch = request.args.get("branch") or project.main_branch
    branches = get_branches(gh, project.full_repository_name)
    if branch not in branches:
        abort(404, f"The repository has no branch '{branch}'")

    return jsonify({
        "success": True,
        "repo": repo,
        "branch": branch,
        "main_branch": project.main_branch,
        "branches": branches,
        "target": project.external.target.file,
        "sheets": [_sheet_json(path, *_read(gh, project, path, branch)) for path in project.external.import_sheets],
        "tables": {kind: _table_json(kind, path, *_read(gh, project, path, branch)) if path else None
                   for kind, path in project.external.term_tables.items()},
        "permissions": {
            "edit": permission_manager.current_user_has_permissions("edit", repository=repo),
            "manage_ontologies": permission_manager.current_user_has_permissions("add-external-ontology",
                                                                                 repository=repo),
        },
        "lookup": {"name": lookup.name, "term_url": lookup.term_url},
    })


@bp.route("/<repo>/imports/sheets/<path:path>", methods=["PUT"])
@requires_permissions("edit")
def save_import_sheet(repo: str, path: str, gh: Github, config: ConfigurationService,
                      permission_manager: PermissionManager):
    project = _project(repo, config, permission_manager)
    if path not in project.external.import_sheets:
        abort(404, f"'{path}' is not an import spreadsheet of {repo}")
    body = request.get_json(silent=True)
    rows = TypeAdapter(list[ImportRow]).validate_python(body.get("rows") if isinstance(body, dict) else None)

    branch = request.args.get("branch") or project.main_branch
    sha, content = _read(gh, project, path, branch)
    if sha is not None and not request.if_match.contains(sha):
        abort(409, CONFLICT)
    content = content or new_import_sheet()

    changes = diff_rows(read_import_sheet(content).rows, rows)
    if not changes:
        return jsonify({"success": True, "changed": False, "sheet": _sheet_json(path, sha, content)})
    if any(c.fields - TERM_FIELDS for c in changes) and not permission_manager.current_user_has_permissions(
            "add-external-ontology", repository=repo):
        abort(403, "Only the imported terms can be changed: adding, removing or changing imported ontologies "
                   "requires the permission 'add-external-ontology'")

    # Problems of unchanged rows do not prevent saving
    changed = [n for n, r in enumerate(rows) if any(c.after is r for c in changes)]
    issues = validate_imports(rows)
    errors = [f"{rows[n].id}: {i.msg}" for n in changed for i in issues if i.index == n and i.severity == "error"]
    if errors:
        abort(400, f"The imports are invalid: {'; '.join(errors)}")

    try:
        new_content = write_import_sheet(content, rows)
    except ValueError as e:
        abort(400, str(e))
    sha = _commit(gh, project, path, new_content, branch, sha, f"Update imports in {os.path.basename(path)}", changes)
    return jsonify({"success": True, "changed": True, "sheet": _sheet_json(path, sha, new_content)})


@bp.route("/<repo>/imports/tables/<any(renamings, new_parents):kind>", methods=["PUT"])
@requires_permissions("edit")
def save_term_table(repo: str, kind: str, gh: Github, config: ConfigurationService,
                    permission_manager: PermissionManager):
    kind = cast(TermTableKind, kind)  # the route only matches the table kinds
    project = _project(repo, config, permission_manager)
    path = project.external.term_tables[kind]
    if not path:
        abort(404, f"{repo} has no file configured for this table")
    table = TermTable.model_validate(request.get_json(silent=True))
    errors = [(f"row {i.index + 1}: " if i.index is not None else "") + i.msg
              for i in validate_term_table(kind, table) if i.severity == "error"]
    if errors:
        abort(400, f"The table is invalid: {'; '.join(errors)}")

    branch = request.args.get("branch") or project.main_branch
    sha, content = _read(gh, project, path, branch)
    if sha is not None and not request.if_match.contains(sha):
        abort(409, CONFLICT)
    old_table = read_term_table(content) if content is not None else None
    if old_table == table:
        return jsonify({"success": True, "changed": False, "table": _table_json(kind, path, sha, content)})

    old = {r.get(ID, ""): r for r in old_table.rows} if old_table else {}
    new = {r.get(ID, ""): r for r in table.rows}
    changes = ([f"{'Change' if i in old else 'Add'} {i}" for i, r in new.items() if old.get(i) != r] +
               [f"Remove {i}" for i in old.keys() - new.keys()])
    new_content = write_term_table(table, content)
    sha = _commit(gh, project, path, new_content, branch, sha, f"Update {os.path.basename(path)}", changes)
    return jsonify({"success": True, "changed": True, "table": _table_json(kind, path, sha, new_content)})


@bp.route("/<repo>/import", methods=["POST"])
@requires_permissions("edit")
def import_term(repo: str, gh: Github, config: ConfigurationService, permission_manager: PermissionManager,
                lookup: TermLookupService):
    """Adds terms to an imported ontology, or adds the ontology to the first import spreadsheet"""
    project = _project(repo, config, permission_manager)
    body = ImportRequest.model_validate(request.get_json(silent=True))
    branch = body.branch or project.main_branch
    sheets = []
    for path in project.external.import_sheets:
        sha, content = _read(gh, project, path, branch)
        sheets.append((path, sha, content or new_import_sheet()))
    if not sheets:
        abort(404, f"{repo} has no import spreadsheet")

    for path, sha, content in sheets:
        old = read_import_sheet(content).rows
        rows = [r.model_copy(deep=True) for r in old]
        imported = next((r for r in rows if r.id.lower() == body.ontologyId.lower()), None)
        if imported is not None:
            known = {t.id for t in imported.imported_terms}
            imported.imported_terms += [t for t in body.terms if t.id not in known]
            break
    else:
        if not permission_manager.current_user_has_permissions("add-external-ontology", repository=repo):
            abort(403, f"{body.ontologyId} is not imported yet and you lack the permission to add an ontology")
        path, sha, content = sheets[0]
        old = read_import_sheet(content).rows
        info = lookup.ontology(body.ontologyId) if body.purl is None else None
        iri = body.purl or (info and info.iri) or f"http://purl.obolibrary.org/obo/{body.ontologyId.lower()}.owl"
        rows = old + [ImportRow(id=body.ontologyId, iri=iri, root_id=body.rootId, intermediates=body.intermediates,
                                imported_terms=body.terms, prefixes=body.prefix)]

    changes = diff_rows(old, rows)
    if not changes:
        return jsonify({"success": True, "changed": False}), 200
    _commit(gh, project, path, write_import_sheet(content, rows), branch, sha,
            f"Update imports in {os.path.basename(path)}", changes)
    return jsonify({"success": True, "changed": True}), 201


@bp.route("/search", methods=["GET"])
@requires_permissions("view")
def search_terms(lookup: TermLookupService):
    query = request.args.get("q", "").strip()
    terms = lookup.search(query, request.args.get("ontology") or None) if query else []
    return jsonify({"success": True, "terms": [t.model_dump() for t in terms]})


@bp.route("/ontologies/<ontology>", methods=["GET"])
@requires_permissions("view")
def lookup_ontology(ontology: str, lookup: TermLookupService):
    result = lookup.ontology(ontology)
    if result is None:
        abort(404, f"The {lookup.name} does not know the ontology '{ontology}'")
    return jsonify({"success": True, "ontology": result.model_dump()})


@bp.route("/guess-parent", methods=["POST"])
@requires_permissions("view")
def guess_parent(lookup: TermLookupService):
    """Parents of the term in its ontology or, if it is unknown, terms labelled like the given parent"""
    body = GuessParentRequest.model_validate(request.get_json(silent=True))
    prefix = body.term.id.split(":")[0].lower()
    candidates = lookup.parents(body.term.id) or (lookup.search(body.parent.label) if body.parent.label else [])
    return jsonify([{"ontology_id": t.id.split(":")[0], "term": {"id": t.id, "label": t.label}}
                    for t in candidates if t.id.split(":")[0].lower() != prefix])
