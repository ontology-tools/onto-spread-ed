/**
 * Types of the `/api/external/<repo>/imports` API (mirroring `ose.ontology.import_sheet`) and the client-side checks
 * that give immediate feedback. The server repeats the checks before saving.
 */

import {reactive} from "vue";
import type {TermIdentifier} from "@ontospreaded/js-core";

/** One imported ontology, a row of the import spreadsheet (`ImportRow` of `ose.ontology.import_sheet`) */
export type ImportRow = {
    /** Row in the spreadsheet, null for a new one */
    row: number | null
    id: string | null
    iri: string | null
    version_iri: string | null
    root_id: TermIdentifier | null
    imported_terms: TermIdentifier[]
    excluding: TermIdentifier[]
    intermediates: string | null
    /** Prefix and IRI */
    prefixes: [string, string][]
}

export type ImportField = Exclude<keyof ImportRow, "row">

/** A row the server cannot read as an import; it is kept as it is when saving */
export type InvalidRow = { row: number, cells: Record<string, string>, issues: Issue[] }

export type SheetData = {
    path: string
    sha: string | null
    columns: string[]
    rows: ImportRow[]
    invalid: InvalidRow[]
    error: string | null
}

export type TermTable = { columns: string[], template: string[] | null, rows: Record<string, string>[] }
export type TableKind = "renamings" | "new_parents"
export type TableData = { path: string, sha: string | null, table: TermTable | null, error: string | null }

export type ImportsResponse = {
    repo: string
    branch: string
    main_branch: string
    branches: string[]
    target: string
    sheets: SheetData[]
    tables: Record<TableKind, TableData | null>
    permissions: { edit: boolean, manage_ontologies: boolean }
    lookup: { name: string, term_url: string }
}

export type LookupTerm = {
    id: string, label: string, iri: string | null, ontology: string | null, type: string | null,
    description: string | null
}
export type LookupOntology = {
    id: string, prefix: string, title: string | null, description: string | null, iri: string | null,
    version_iri: string | null, base_uri: string | null
}

export type Issue = { severity: "error" | "warning", field?: string, msg: string }

export const INTERMEDIATES = ["all", "minimal", "none"] as const;
export const ENTITY_TYPES = ["class", "object property", "data property"] as const;

export const TABLES: Record<TableKind, { title: string, icon: string, required: string[], description: string }> = {
    renamings: {
        title: "Renamed terms", icon: "fa-pen", required: ["ID", "NEW LABEL"],
        description: "Imported terms that get a different label in this ontology.",
    },
    new_parents: {
        title: "New parents", icon: "fa-sitemap", required: ["ID", "NEW PARENT ID"],
        description: "Imported terms that are placed under a different parent in this ontology.",
    },
};

export function formatTerm(t: TermIdentifier): string {
    return t.id ? `${t.label ?? ""} [${t.id}]`.trim() : t.label ?? "";
}

/** Parses `label [ID]`, `ID` (if it looks like a CURIE) or a plain label */
export function parseTerm(value: string): TermIdentifier {
    const v = value.trim();
    const m = v.match(/^(.*?)\s*\[([^\]]*)]$/);
    if (m) return {label: m[1].trim() || undefined, id: m[2].trim() || undefined};
    return /^[A-Za-z][\w.-]*:\w+$/.test(v) ? {id: v} : {label: v || undefined};
}

/** The value of a text input, null if it is empty */
export const blank = (value: string): string | null => value.trim() || null;

/** Drops missing term parts (null from the server), so that unchanged rows compare equal */
export function normaliseRow(row: ImportRow): ImportRow {
    const term = (t: TermIdentifier): TermIdentifier => ({
        ...(t.id ? {id: t.id} : {}), ...(t.label ? {label: t.label} : {}),
    });
    return {
        ...row, root_id: row.root_id ? term(row.root_id) : null,
        imported_terms: row.imported_terms.map(term), excluding: row.excluding.map(term),
    };
}

export function newRow(): ImportRow {
    return {
        row: null, id: null, iri: null, version_iri: null, root_id: null, imported_terms: [], excluding: [],
        intermediates: "all", prefixes: [],
    };
}

/** The term lookup service of the server, set when the imports are loaded */
export const lookupService = reactive({name: "", term_url: ""});

/** The lookup ontology an import most likely comes from, e.g. `ro` for `RO-CORE` */
export function lookupOntologyOf(row: ImportRow): string {
    return (row.id ?? "").split(/[-_]/)[0].toLowerCase();
}

export function termLink(id: string): string {
    return lookupService.term_url.replace("{id}", encodeURIComponent(id));
}

const IRI = /^[a-zA-Z][a-zA-Z0-9+.-]*:\S+$/;
const PREFIX = /^[\p{L}\p{N}_]+$/u;

/**
 * Issues of `row`, for immediate feedback while editing; `all` are all rows of its spreadsheet, to find duplicate IDs.
 * The server checks the rows again before saving.
 */
export function validateRow(row: ImportRow, all: ImportRow[]): Issue[] {
    const issues: Issue[] = [];
    const issue = (field: ImportField, msg: string, severity: Issue["severity"] = "error") =>
        issues.push({severity, field, msg});

    const id = row.id ?? "";
    if (!id) issue("id", "The import ID is missing");
    else if (/\s/.test(id)) issue("id", "The import ID must not contain whitespace");
    else if (all.some(r => r !== row && (r.id ?? "").toLowerCase() === id.toLowerCase())) {
        issue("id", `The import ID '${id}' is used more than once`);
    }

    if (!row.iri && !row.version_iri) issue("iri", "An IRI or a version IRI is needed to download the ontology");
    for (const field of ["iri", "version_iri"] as const) {
        const v = row[field];
        if (v && !IRI.test(v)) issue(field, `'${v}' is not an IRI`);
    }
    if (row.intermediates && !(INTERMEDIATES as readonly string[]).includes(row.intermediates)) {
        issue("intermediates", `Unknown value '${row.intermediates}'`);
    }
    if (row.imported_terms.length === 0) {
        issue("imported_terms", "No terms are imported (ROBOT needs at least one to extract a module)");
    }

    for (const [field, terms, what] of [["root_id", row.root_id ? [row.root_id] : [], "root term"],
        ["imported_terms", row.imported_terms, "term"], ["excluding", row.excluding, "excluded term"]] as const) {
        const counts = new Map<string, number>();
        for (const t of terms) {
            if (!t.id) issue(field, `The ${what} '${t.label ?? ""}' has no ID`);
            if (!t.label) issue(field, `The ${what} ${t.id ?? ""} has no label`);
            if (/[[\];]/.test((t.id ?? "") + (t.label ?? ""))) {
                issue(field, `The ${what} '${formatTerm(t)}' must not contain '[', ']' or ';'`);
            }
            if (t.id) counts.set(t.id, (counts.get(t.id) ?? 0) + 1);
        }
        for (const [termId, n] of counts) if (n > 1) issue(field, `The ${what} ${termId} is listed more than once`, "warning");
    }
    const excluded = new Set(row.excluding.map(t => t.id));
    for (const t of row.imported_terms) {
        if (t.id && excluded.has(t.id)) issue("excluding", `${t.id} is both imported and excluded`, "warning");
    }

    const prefixes = new Set<string>();
    for (const [prefix, iri] of row.prefixes) {
        if (!PREFIX.test(prefix)) issue("prefixes", `'${prefix}' is not a valid prefix (only letters, digits and '_')`);
        if (!iri) issue("prefixes", `The prefix '${prefix}' needs an IRI`);
        if (prefixes.has(prefix)) issue("prefixes", `The prefix '${prefix}' is defined more than once`);
        prefixes.add(prefix);
    }
    return issues;
}

/** Issues of the rows of a term table by row index, -1 for the whole table */
export function validateTable(kind: TableKind, table: TermTable): Map<number, Issue[]> {
    const issues = new Map<number, Issue[]>();
    const add = (i: number, issue: Issue) => issues.set(i, [...issues.get(i) ?? [], issue]);
    const missing = TABLES[kind].required.filter(c => !table.columns.includes(c));
    if (missing.length) add(-1, {severity: "error", msg: `The columns ${missing.join(", ")} are missing`});

    const ids = new Set<string>();
    table.rows.forEach((row, i) => {
        for (const c of TABLES[kind].required) {
            if (table.columns.includes(c) && !(row[c] ?? "").trim()) add(i, {severity: "error", field: c, msg: `${c} is missing`});
        }
        const type = (row["TYPE"] ?? "").trim().toLowerCase();
        if (type && !(ENTITY_TYPES as readonly string[]).includes(type)) {
            add(i, {severity: "warning", field: "TYPE", msg: `Unknown type '${type}'`});
        }
        const id = (row["ID"] ?? "").trim();
        if (id && ids.has(id)) add(i, {severity: "warning", field: "ID", msg: `${id} is listed more than once`});
        ids.add(id);
    });
    return issues;
}

/** Rows that are new or differ from the saved row they replace; only their errors prevent saving */
export function changedRows(saved: ImportRow[], rows: ImportRow[]): ImportRow[] {
    const byRow = new Map(saved.map(r => [r.row, r]));
    return rows.filter(r => r.row === null || !byRow.has(r.row) || JSON.stringify(byRow.get(r.row)) !== JSON.stringify(r));
}

/** Summary of the unsaved changes */
export function describeChanges(saved: ImportRow[], rows: ImportRow[]): string[] {
    const byRow = new Map(saved.map(r => [r.row, r]));
    const kept = new Set(rows.map(r => r.row));
    const lines = saved.filter(r => !kept.has(r.row)).map(r => `Remove ${r.id || `row ${r.row}`}`);

    for (const r of rows) {
        const before = r.row !== null ? byRow.get(r.row) : undefined;
        if (!before) {
            const n = r.imported_terms.length;
            lines.push(`Add ${r.id || "a new import"} (${n} term${n === 1 ? "" : "s"})`);
            continue;
        }
        const name = r.id || before.id;
        if (before.id !== r.id) lines.push(`Rename ${before.id} to ${r.id}`);
        for (const [field, verb] of [["imported_terms", "import"], ["excluding", "exclude"]] as const) {
            const oldIds = new Map(before[field].map(t => [t.id, t]));
            const newIds = new Map(r[field].map(t => [t.id, t]));
            const added = [...newIds.values()].filter(t => !oldIds.has(t.id)).map(formatTerm);
            const removed = [...oldIds.values()].filter(t => !newIds.has(t.id)).map(formatTerm);
            const relabelled = [...newIds.values()].filter(t => oldIds.has(t.id) && oldIds.get(t.id)!.label !== t.label).map(formatTerm);
            if (added.length) lines.push(`${name}: ${verb} ${added.join(", ")}`);
            if (removed.length) lines.push(`${name}: no longer ${verb} ${removed.join(", ")}`);
            if (relabelled.length) lines.push(`${name}: relabel ${relabelled.join(", ")}`);
            const count = (terms: TermIdentifier[], id?: string) => terms.filter(t => t.id === id).length;
            const deduplicated = [...newIds.keys()].filter(id => count(r[field], id) < count(before[field], id));
            if (deduplicated.length) lines.push(`${name}: drop duplicates of ${deduplicated.join(", ")}`);
        }
        for (const [field, what] of [["iri", "IRI"], ["version_iri", "version IRI"], ["root_id", "root term"],
            ["intermediates", "intermediates"], ["prefixes", "prefixes"]] as const) {
            if (JSON.stringify(before[field]) !== JSON.stringify(r[field])) lines.push(`${name}: change ${what}`);
        }
    }
    return lines;
}
