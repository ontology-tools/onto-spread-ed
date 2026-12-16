import io

import openpyxl
import pytest

from ose.ontology import ExcelOntology
from ose.ontology.import_sheet import (ImportRow, TermTable, diff_rows, new_import_sheet, read_import_sheet,
                                       read_term_table, validate_imports, validate_term_table, write_import_sheet,
                                       write_term_table)
from ose.result import is_successful
from ose.schema import DEFAULT_IMPORT_SCHEMA, ColumnMappingKind, TermIdentifier as Term


def workbook(*rows) -> bytes:
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def cells(content: bytes) -> list[list]:
    return [list(r) for r in openpyxl.load_workbook(io.BytesIO(content)).active.iter_rows(values_only=True)]


SHEET = workbook(
    ["Ontology ID", "PURL", "ROOT_ID", "IDs", "Intermediates", "Prefix", "Comment"],
    ["BFO", "http://purl.obolibrary.org/obo/bfo.owl", "entity [BFO:0000001]",
     "process [BFO:0000015];role [BFO:0000023]", "all", None, "upper level"],
    [None, None, None, None, None, None, None],
    ["BCIO", "http://humanbehaviourchange.org/ontology/bcio.owl", None, "intervention [BCIO:037000]", "minimal",
     '"BCIO: http://humanbehaviourchange.org/ontology/BCIO_"', None],
    ["BROKEN", "http://example.org/broken.owl", None, "no id", None, None, None],
)


def test_read_keeps_row_numbers_and_returns_invalid_rows():
    sheet = read_import_sheet(SHEET)

    assert [r.row for r in sheet.rows] == [2, 4]
    bfo, bcio = sheet.rows
    assert bfo.root_id == Term(id="BFO:0000001", label="entity")
    assert bfo.imported_terms == [Term(id="BFO:0000015", label="process"), Term(id="BFO:0000023", label="role")]
    assert bcio.prefixes == [("BCIO", "http://humanbehaviourchange.org/ontology/BCIO_")]
    [broken] = sheet.invalid
    assert (broken.row, broken.cells["IDs"], broken.issues[0].field) == (5, "no id", "imported_terms")
    assert validate_imports(sheet.rows) == []


def test_unchanged_rows_are_not_rewritten():
    assert cells(write_import_sheet(SHEET, read_import_sheet(SHEET).rows)) == cells(SHEET)


def test_write_changes_deletes_and_appends_but_keeps_invalid_rows():
    bfo = read_import_sheet(SHEET).rows[0]
    bfo.imported_terms.append(Term(id="BFO:0000029", label="site"))
    obi = ImportRow(id="OBI", iri="http://purl.obolibrary.org/obo/obi.owl",
                    imported_terms=[Term(id="OBI:0000011", label="planned process")],
                    excluding=[Term(id="OBI:0000070", label="assay")])

    content = write_import_sheet(SHEET, [bfo, obi])
    result = cells(content)

    assert result[0][-1] == "Exclude"
    assert result[1][3] == "process [BFO:0000015]; role [BFO:0000023]; site [BFO:0000029]"
    assert result[1][6] == "upper level"
    assert [r[0] for r in result[1:] if r[0]] == ["BFO", "BROKEN", "OBI"]

    reread = read_import_sheet(content)
    assert [r.model_dump(exclude={"row"}) for r in reread.rows] == [r.model_dump(exclude={"row"}) for r in (bfo, obi)]

    ontology = ExcelOntology("http://example.org/external.owl")
    result = ontology.add_imported_terms("imports.xlsx", content)
    assert [e["type"] for e in result.log.errors] == ["invalid-value"]
    assert [i.id for i in ontology.imports()] == ["BFO", "OBI"]


def test_unknown_row_numbers_are_rejected():
    with pytest.raises(ValueError):
        write_import_sheet(SHEET, [ImportRow(row=3, id="X")])


def test_diff_rows():
    old = read_import_sheet(SHEET).rows
    new = [r.model_copy(deep=True) for r in old]
    new[0].imported_terms = new[0].imported_terms[:1]
    new[1].excluding = [Term(id="BCIO:1", label="x")]

    assert [(c.fields, str(c)) for c in diff_rows(old, new)] == [
        ({"imported_terms"}, "BFO: change imported_terms -BFO:0000023"),
        ({"excluding"}, "BCIO: change excluding +BCIO:1"),
    ]
    assert [str(c) for c in diff_rows(old, old[:1] + [ImportRow(id="OBI")])] == ["Remove BCIO", "Add OBI"]
    assert diff_rows(old, old) == []


def test_validation():
    rows = [
        ImportRow(id="A", iri="http://a.org/a.owl"),
        ImportRow(id="a b", version_iri="http://a.org/a.owl", prefixes=[("A", "x"), ("A", "y")],
                  imported_terms=[Term(id="A:1", label="x"), Term(id="A:1", label="x")]),
        ImportRow(id="A", imported_terms=[Term(id="A:1", label="x")], excluding=[Term(id="A:1", label="x")]),
    ]

    issues = {(i.index, i.field, i.severity) for i in validate_imports(rows)}
    assert issues == {(0, "imported_terms", "error"), (0, "id", "error"), (2, "id", "error"),
                      (1, "id", "error"), (1, "prefixes", "error"), (1, "imported_terms", "warning"),
                      (2, "iri", "error"), (2, "excluding", "warning")}


def test_new_sheet_has_a_column_for_each_field():
    assert read_import_sheet(new_import_sheet()).columns == [
        "Ontology ID", "PURL", "Exclude", "ROOT_ID", "VERSION", "IDs", "Intermediates", "Prefix"]


@pytest.mark.parametrize("kind, text", [
    (ColumnMappingKind.IMPORTED_ID, "process [BFO:0000015]; role [BFO:0000023]"),
    (ColumnMappingKind.ROOT_ID, "entity [BFO:0000001]"),
    (ColumnMappingKind.PREFIX, '"A: http://a.org/A_";"B: http://b.org/B_"'),
    (ColumnMappingKind.ONTOLOGY_IRI, "http://a.org/a.owl"),
])
def test_format_value_is_the_inverse_of_get_value(kind, text):
    mapping = next(m for m in DEFAULT_IMPORT_SCHEMA.mappings if m.get_kind() == kind)
    assert mapping.format_value(mapping.get_value(text)) == text


def test_term_table_round_trip_keeps_template_row_and_line_endings():
    content = b"ID,NEW PARENT ID,Comment\r\nID,SC %,\r\nGO:0008150,http://purl.obolibrary.org/obo/BFO_0000015,\"a, b\"\r\n"
    table = read_term_table(content)

    assert table.template == ["ID", "SC %", ""]
    assert table.rows == [{"ID": "GO:0008150", "NEW PARENT ID": "http://purl.obolibrary.org/obo/BFO_0000015",
                           "Comment": "a, b"}]
    assert write_term_table(table, content) == content
    assert validate_term_table("new_parents", table) == []

    invalid = TermTable(columns=["ID", "TYPE"], rows=[{"ID": "", "TYPE": "individual"}])
    messages = [i.msg for i in validate_term_table("renamings", invalid)]
    assert messages == ["The column NEW LABEL is missing", "ID is missing", "Unknown type 'individual'"]


def test_renamings_are_read_by_column_name(tmp_path):
    imports = workbook(["Ontology ID", "IRI", "IDs"], ["OBI", "http://example.org/obi.owl", "organization [OBI:1]"])
    renamings = tmp_path / "renamings.csv"
    renamings.write_text("ID,TYPE,NEW LABEL\nID,TYPE,LABEL\nOBI:1,class,organisation\n")
    ontology = ExcelOntology("http://example.org/external.owl")
    assert is_successful(ontology.add_imported_terms("imports.xlsx", imports))

    ontology.apply_renamings(str(renamings), scope="import")

    assert [t.label for t in ontology.imported_terms()] == ["organisation"]
