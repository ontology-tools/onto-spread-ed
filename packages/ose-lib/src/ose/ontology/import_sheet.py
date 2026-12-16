"""
The import spreadsheets (one row per imported ontology, `DEFAULT_IMPORT_SCHEMA`) and the CSV tables that rename imported
terms or give them new parents (`ProjectFile.renameTermFile` / `addParentsFile`).
"""
import csv
import dataclasses
import io
from collections import Counter
from typing import IO, Any, Literal, Optional

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, ValidationError

from ose.schema import DEFAULT_IMPORT_SCHEMA, ColumnMapping, ColumnMappingKind, Schema, TermIdentifier, TermMapping
from ose.utils import str_stripped


class OntologyImport(BaseModel):
    id: str
    iri: str | None = None
    root_id: TermIdentifier | None = None
    intermediates: Literal["all", "minimal", "none"] | None = None
    version_iri: Optional[str] = None
    imported_terms: list[TermIdentifier] = []
    prefixes: list[tuple[str, str]] = []
    excluding: list[TermIdentifier] = []


class ImportRow(OntologyImport):
    """An import with its row in the spreadsheet, `None` for a new one"""
    row: Optional[int] = None


class Issue(BaseModel):
    severity: Literal["error", "warning"] = "error"
    index: Optional[int] = None
    field: Optional[str] = None
    msg: str


class InvalidRow(BaseModel):
    row: int
    cells: dict[str, str]
    issues: list[Issue]


class ImportSheet(BaseModel):
    columns: list[str]
    rows: list[ImportRow] = []
    invalid: list[InvalidRow] = []


_FIELDS = {
    ColumnMappingKind.ONTOLOGY_ID: "id",
    ColumnMappingKind.ONTOLOGY_IRI: "iri",
    ColumnMappingKind.VERSION_IRI: "version_iri",
    ColumnMappingKind.ROOT_ID: "root_id",
    ColumnMappingKind.IMPORTED_ID: "imported_terms",
    ColumnMappingKind.EXCLUDED_IMPORT_ID: "excluding",
    ColumnMappingKind.PREFIX: "prefixes",
}
TERM_FIELDS = {"imported_terms", "excluding"}


def _field(mapping: Optional[ColumnMapping]) -> Optional[str]:
    if mapping is None:
        return None
    if mapping.get_kind() == ColumnMappingKind.PLAIN:
        return "intermediates" if mapping.get_name().lower() == "intermediates" else None
    return _FIELDS.get(mapping.get_kind())


_MAPPINGS: dict[str, ColumnMapping] = {f: m for m in DEFAULT_IMPORT_SCHEMA.mappings if (f := _field(m)) is not None}


def parse_cell(field: str, text: str, mapping: Optional[ColumnMapping] = None) -> Any:
    """The value of `field` written as `text` in the spreadsheet. Raises a `ValueError` if it is invalid."""
    mapping = mapping or _MAPPINGS[field]
    if not mapping.valid(text):
        raise ValueError(f"Invalid value '{text}' in column '{mapping.get_name()}'")
    value = mapping.get_value(text)
    if isinstance(mapping, TermMapping):
        terms = [dataclasses.asdict(t) for t in value]
        return terms if mapping.separator else next(iter(terms), None)
    return value


def _worksheet(file: bytes | str | IO[bytes]) -> tuple[openpyxl.Workbook, Worksheet]:
    wb = openpyxl.load_workbook(io.BytesIO(file) if isinstance(file, bytes) else file)
    if not isinstance(wb.active, Worksheet):
        raise ValueError("The import spreadsheet has no active worksheet")
    return wb, wb.active


def read_import_sheet(file: bytes | str | IO[bytes], schema: Schema = DEFAULT_IMPORT_SCHEMA,
                      origin: str = "") -> ImportSheet:
    """Rows that are no valid `ImportRow` are returned as `invalid`. Empty rows are skipped."""
    values = _worksheet(file)[1].iter_rows(values_only=True)
    header = [str_stripped(v) for v in next(values, ())]
    mappings = [schema.get_mapping(origin, h) if h else None for h in header]
    sheet = ImportSheet(columns=[h for h in header if h])

    for number, row in enumerate(values, start=2):
        cells = [str_stripped(v) for v in row]
        if not any(cells):
            continue
        data: dict[str, Any] = {"row": number}
        issues = []
        for mapping, text in zip(mappings, cells):
            field = _field(mapping)
            if mapping is None or field is None or not text or field in data:
                continue
            try:
                data[field] = parse_cell(field, text, mapping)
            except ValueError as e:
                issues.append(Issue(field=field, msg=str(e)))
        if not issues:
            try:
                sheet.rows.append(ImportRow.model_validate(data))
                continue
            except ValidationError as e:
                issues = [Issue(field=str(err["loc"][0]), msg=err["msg"]) for err in e.errors()]
        sheet.invalid.append(InvalidRow(row=number, cells={h: c for h, c in zip(header, cells) if h and c},
                                        issues=issues))

    return sheet


def new_import_sheet() -> bytes:
    wb = openpyxl.Workbook()
    wb.active.append([m.get_name() for m in _MAPPINGS.values()])  # type: ignore[union-attr]
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def write_import_sheet(content: bytes, rows: list[ImportRow]) -> bytes:
    """
    Changes rows with a number in place, appends rows without one and deletes the valid rows missing in `rows`. Only
    changed cells are written, so invalid rows, formatting and unknown columns are kept.
    """
    old = {n: r for r in read_import_sheet(content).rows if (n := r.row) is not None}
    numbers = [n for r in rows if (n := r.row) is not None]
    if len(numbers) != len(set(numbers)) or not old.keys() >= set(numbers):
        raise ValueError("The rows do not match the rows of the import spreadsheet. Reload it.")

    wb, sheet = _worksheet(content)
    fields = [_field(DEFAULT_IMPORT_SCHEMA.get_mapping("", h)) if (h := str_stripped(c.value)) else None
              for c in sheet[1]]

    def write(number: int, row: ImportRow, before: Optional[ImportRow]):
        for field, mapping in _MAPPINGS.items():
            value = getattr(row, field)
            if before is not None and getattr(before, field) == value:
                continue
            text = mapping.format_value([value] if isinstance(value, TermIdentifier) else value) if value else None
            if field not in fields:
                if text is None:
                    continue
                fields.append(field)
                sheet.cell(row=1, column=len(fields), value=mapping.get_name())
            # Only the first column of a field keeps a value, the others would be read if it was empty
            for column, f in enumerate(fields, start=1):
                if f == field:
                    sheet.cell(row=number, column=column, value=text)
                    text = None

    for r in rows:
        if r.row is not None:
            write(r.row, r, old[r.row])
    for number in sorted(old.keys() - set(numbers), reverse=True):
        sheet.delete_rows(number)
    last = max((c.row or 1 for row in sheet.iter_rows() for c in row if c.value not in (None, "")), default=1)
    for r in rows:
        if r.row is None:
            last += 1
            write(last, r, None)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@dataclasses.dataclass
class RowChange:
    before: Optional[ImportRow]
    after: Optional[ImportRow]
    fields: set[str]

    def __str__(self) -> str:
        if self.before is None or self.after is None:
            return f"Add {self.after.id}" if self.after else f"Remove {self.before.id}"  # type: ignore[union-attr]
        changes = []
        for field in sorted(self.fields):
            if field in TERM_FIELDS:
                old, new = ({t.id for t in getattr(r, field)} for r in (self.before, self.after))
                ids = [f"+{i}" for i in sorted(new - old)] + [f"-{i}" for i in sorted(old - new)]
                changes.append(f"{field} {' '.join(ids)}" if ids else field)
            else:
                changes.append(field)
        return f"{self.after.id}: change {', '.join(changes)}"


def diff_rows(old: list[ImportRow], new: list[ImportRow]) -> list[RowChange]:
    by_number = {r.row: r for r in old}
    kept = {r.row for r in new}
    changes = [RowChange(r, None, set(OntologyImport.model_fields)) for r in old if r.row not in kept]
    for r in new:
        before = by_number.get(r.row) if r.row is not None else None
        fields = {f for f in OntologyImport.model_fields if before is None or getattr(before, f) != getattr(r, f)}
        if fields:
            changes.append(RowChange(before, r, fields))
    return changes


def validate_imports(rows: list[ImportRow]) -> list[Issue]:
    """Checks what the model cannot: unique IDs, a source to download and terms to extract"""
    issues: list[Issue] = []
    ids = Counter(r.id.lower() for r in rows)
    for i, r in enumerate(rows):
        if ids[r.id.lower()] > 1:
            issues.append(Issue(index=i, field="id", msg=f"The import ID '{r.id}' is used more than once"))
        if not r.id.strip() or any(c.isspace() for c in r.id):
            issues.append(Issue(index=i, field="id", msg="The import ID must not be empty or contain whitespace"))
        if not r.iri and not r.version_iri:
            issues.append(Issue(index=i, field="iri", msg=f"{r.id} needs an IRI or a version IRI to be downloaded from"))
        if not r.imported_terms:
            issues.append(Issue(index=i, field="imported_terms",
                                msg="No terms are imported (ROBOT needs at least one to extract a module)"))
        issues += [Issue(severity="warning", index=i, field=field, msg=f"{term_id} is listed more than once")
                   for field in sorted(TERM_FIELDS)
                   for term_id, n in Counter(t.id for t in getattr(r, field)).items() if n > 1]
        issues += [Issue(severity="warning", index=i, field="excluding", msg=f"{t} is both imported and excluded")
                   for t in sorted({t.id for t in r.imported_terms} & {t.id for t in r.excluding})]
        issues += [Issue(index=i, field="prefixes", msg=f"The prefix '{prefix}' is defined more than once")
                   for prefix, n in Counter(p for p, _ in r.prefixes).items() if n > 1]
    return issues


TermTableKind = Literal["renamings", "new_parents"]
ID, TYPE, NEW_LABEL, NEW_PARENT = "ID", "TYPE", "NEW LABEL", "NEW PARENT ID"
REQUIRED_COLUMNS: dict[TermTableKind, list[str]] = {"renamings": [ID, NEW_LABEL], "new_parents": [ID, NEW_PARENT]}
ENTITY_TYPES = ("class", "object property", "data property")


class TermTable(BaseModel):
    """A CSV file with a header, optionally a ROBOT template row, and one row per term"""
    columns: list[str]
    template: Optional[list[str]] = None
    rows: list[dict[str, str]]


NEW_TERM_TABLES: dict[TermTableKind, TermTable] = {
    "renamings": TermTable(columns=[ID, TYPE, NEW_LABEL], template=[ID, TYPE, "LABEL"], rows=[]),
    "new_parents": TermTable(columns=[ID, NEW_PARENT, "Comment"], template=[ID, "SC %", ""], rows=[]),
}


def read_term_table(content: bytes | str) -> TermTable:
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    reader = csv.reader(io.StringIO(text), skipinitialspace=True)
    columns = [c.strip() for c in next(reader, [])]
    table = TermTable(columns=columns, rows=[])
    for values in reader:
        values = [v.strip() for v in values] + [""] * (len(columns) - len(values))
        if not any(values):
            continue
        # The ROBOT template row repeats "ID" in the ID column
        if table.template is None and not table.rows and values[columns.index(ID) if ID in columns else 0] == ID:
            table.template = values[:len(columns)]
        else:
            table.rows.append(dict(zip(columns, values)))
    return table


def write_term_table(table: TermTable, previous: Optional[bytes] = None) -> bytes:
    """Keeps the line endings of the `previous` content"""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n" if previous and b"\r\n" in previous else "\n")
    writer.writerow(table.columns)
    if table.template is not None:
        writer.writerow(table.template + [""] * (len(table.columns) - len(table.template)))
    writer.writerows([row.get(c, "").strip() for c in table.columns] for row in table.rows)
    return out.getvalue().encode("utf-8")


def validate_term_table(kind: TermTableKind, table: TermTable) -> list[Issue]:
    issues = [Issue(msg=f"The column {c} is missing") for c in REQUIRED_COLUMNS[kind] if c not in table.columns]
    if len(set(table.columns)) != len(table.columns) or not all(c.strip() for c in table.columns):
        issues.append(Issue(msg="The column names must be unique and not empty"))

    ids = Counter(row.get(ID, "").strip() for row in table.rows)
    for i, row in enumerate(table.rows):
        issues += [Issue(index=i, field=c, msg=f"{c} is missing")
                   for c in REQUIRED_COLUMNS[kind] if c in table.columns and not row.get(c, "").strip()]
        entity_type = row.get(TYPE, "").strip().lower()
        if entity_type and entity_type not in ENTITY_TYPES:
            issues.append(Issue(severity="warning", index=i, field=TYPE, msg=f"Unknown type '{entity_type}'"))
        if ids[term_id := row.get(ID, "").strip()] > 1 and term_id:
            issues.append(Issue(severity="warning", index=i, field=ID, msg=f"{term_id} is listed more than once"))
    return issues
