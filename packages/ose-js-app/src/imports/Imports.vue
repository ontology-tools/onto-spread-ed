<script lang="ts" setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from "vue";
import {onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter} from "vue-router";
import {api} from "../api";
import {layout} from "../state";
import {confirmDialog} from "../common/bootbox";
import {
  changedRows, describeChanges, ImportRow, ImportsResponse, Issue, lookupService, newRow, normaliseRow, SheetData, TableData,
  TableKind, TABLES, TermTable, validateRow, validateTable,
} from "./model";
import OntologyDetails from "./OntologyDetails.vue";
import TermTableEditor from "./TermTableEditor.vue";

type Sheet = SheetData & { saved: ImportRow[] }
type Table = TableData & { table: TermTable, saved: TermTable | null }

const route = useRoute();
const router = useRouter();

const repo = computed(() => route.params.repo as string);
const branch = computed(() => (route.query.branch as string | undefined) ?? undefined);

const data = ref<ImportsResponse | null>(null);
const sheets = ref<Sheet[]>([]);
const tables = ref<Partial<Record<TableKind, Table>>>({});
const loadError = ref<string | null>(null);
const saving = ref<"idle" | "saving" | "error" | "success">("idle");
const saveError = ref<string | null>(null);

const tab = ref<"ontologies" | TableKind>("ontologies");
const showChanges = ref(false);
const filter = ref("");
const selected = ref<ImportRow | null>(null);

const canEdit = computed(() => !!data.value?.permissions.edit);
const canManage = computed(() => !!data.value?.permissions.manage_ontologies);

// Stable keys for the rows in v-for, also for rows without a row number
const keys = new WeakMap<object, number>();
let nextKey = 0;
const keyOf = (o: object) => keys.get(o) ?? (keys.set(o, ++nextKey), nextKey);

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v));

async function load() {
  const [r, b] = [repo.value, branch.value];
  data.value = null;
  loadError.value = null;
  saveError.value = null;
  saving.value = "idle";
  layout.breadcrumb = [{name: r, to: `/repo/${r}`}, {name: "Ontology imports"}];
  layout.activeBranch = b ?? null;
  try {
    const resp = await api<ImportsResponse>(`/api/external/${encodeURIComponent(r)}/imports`
        + (b ? `?branch=${encodeURIComponent(b)}` : ""));
    if (r !== repo.value || b !== branch.value) return;
    apply(resp);
    layout.branches = resp.branches;
    layout.activeBranch = resp.branch;
    layout.mainBranch = resp.main_branch;
  } catch (e: any) {
    if (r === repo.value && b === branch.value) loadError.value = e.message;
  }
}

function apply(resp: ImportsResponse) {
  const previous = selected.value?.id ?? (route.query.ontology as string | undefined);
  data.value = resp;
  Object.assign(lookupService, resp.lookup);
  sheets.value = resp.sheets.map(s => sheetState(s));
  tables.value = Object.fromEntries(Object.entries(resp.tables)
      .filter(([, t]) => t?.table)
      .map(([k, t]) => [k, {...t!, table: t!.table!, saved: t!.sha ? clone(t!.table!) : null}]));
  selected.value = allRows.value.find(r => r.id === previous) ?? allRows.value[0] ?? null;
}

function sheetState(s: SheetData): Sheet {
  const rows = s.rows.map(normaliseRow);
  return {...s, rows, saved: clone(rows)};
}

const allRows = computed(() => sheets.value.flatMap(s => s.rows));
const sheetOf = (row: ImportRow) => sheets.value.find(s => s.rows.includes(row))!;
const savedOf = (row: ImportRow) => row.row === null ? null : sheetOf(row)?.saved.find(r => r.row === row.row) ?? null;

const issues = computed(() => {
  const map = new Map<ImportRow, Issue[]>();
  for (const s of sheets.value) for (const r of s.rows) map.set(r, validateRow(r, s.rows));
  return map;
});
const errorCount = (row: ImportRow) => issues.value.get(row)?.filter(i => i.severity === "error").length ?? 0;
const warningCount = (row: ImportRow) => issues.value.get(row)?.filter(i => i.severity === "warning").length ?? 0;

function rowState(row: ImportRow): "new" | "changed" | null {
  const saved = savedOf(row);
  if (saved === null) return "new";
  return JSON.stringify(saved) !== JSON.stringify(row) ? "changed" : null;
}

const sheetDirty = (s: Sheet) => JSON.stringify(s.rows) !== JSON.stringify(s.saved);
const tableDirty = (t: Table) => t.saved === null ? t.table.rows.length > 0 : JSON.stringify(t.table) !== JSON.stringify(t.saved);
const dirtyTables = computed(() => (Object.entries(tables.value) as [TableKind, Table][]).filter(([, t]) => tableDirty(t)));
const dirty = computed(() => sheets.value.some(sheetDirty) || dirtyTables.value.length > 0);

const changes = computed(() => [
  ...sheets.value.filter(sheetDirty).flatMap(s => describeChanges(s.saved, s.rows)
      .map(line => sheets.value.length > 1 ? `${s.path.split("/").pop()}: ${line}` : line)),
  ...dirtyTables.value.map(([k]) => `${TABLES[k].title}: changed`),
]);

/** Errors that prevent saving: those in changed rows */
const blockingErrors = computed(() => sheets.value.flatMap(s => changedRows(s.saved, s.rows)
    .flatMap(r => (issues.value.get(r) ?? []).filter(i => i.severity === "error")
        .map(i => ({row: r, msg: i.msg})))));
const tableErrors = computed(() => dirtyTables.value.some(([kind, t]) =>
    [...validateTable(kind, t.table).values()].flat().some(i => i.severity === "error")));

// Searching the ontologies and their terms
const matchCount = (row: ImportRow) => {
  const f = filter.value.trim().toLowerCase();
  if (!f) return 0;
  return [...row.imported_terms, ...row.excluding]
      .filter(t => (t.label ?? "").toLowerCase().includes(f) || (t.id ?? "").toLowerCase().includes(f)).length;
};
const visibleRows = (s: Sheet) => {
  const f = filter.value.trim().toLowerCase();
  return s.rows.filter(r => !f || (r.id ?? "").toLowerCase().includes(f) || matchCount(r) > 0);
};
const termFilter = computed(() => {
  const f = filter.value.trim();
  return selected.value && f && !(selected.value.id ?? "").toLowerCase().includes(f.toLowerCase()) ? f : "";
});
const removedRows = (s: Sheet) => s.saved.filter(r => !s.rows.some(x => x.row === r.row));

const termCount = computed(() => allRows.value.reduce((n, r) => n + r.imported_terms.length, 0));
const labels = computed(() => new Map(allRows.value.flatMap(r => r.imported_terms
    .filter(t => t.id && t.label).map(t => [t.id!, t.label!] as const))));

function select(row: ImportRow) {
  selected.value = row;
  router.replace({query: {...route.query, ontology: row.id || undefined}});
}

async function addOntology(sheet: Sheet) {
  const row = newRow();
  sheet.rows.push(row);
  filter.value = "";
  selected.value = row;
  await nextTick();
  document.getElementById("import-id")?.focus();
}

async function removeOntology(row: ImportRow) {
  const sheet = sheetOf(row);
  if (row.row !== null && !await confirmDialog({
    title: `Remove ${row.id}?`,
    message: `No terms will be imported from <code>${row.id}</code> anymore. ` +
        `The ${row.imported_terms.length} imported terms are removed from the external ontology with the next build.`,
    buttons: {
      confirm: {label: "Remove", className: "btn-danger"},
      cancel: {label: "Cancel", className: "btn-secondary"},
    },
  })) return;
  const index = sheet.rows.indexOf(row);
  sheet.rows.splice(index, 1);
  selected.value = sheet.rows[Math.min(index, sheet.rows.length - 1)] ?? null;
}

function restoreOntology(sheet: Sheet, saved: ImportRow) {
  const row = clone(saved);
  const index = sheet.rows.findIndex(r => r.row === null || r.row > saved.row!);
  sheet.rows.splice(index === -1 ? sheet.rows.length : index, 0, row);
  select(row);
}

function discard() {
  for (const s of sheets.value) s.rows = clone(s.saved);
  for (const t of Object.values(tables.value)) t!.table = t!.saved ? clone(t!.saved) : {...t!.table, rows: []};
  const id = selected.value?.id;
  selected.value = allRows.value.find(r => r.id === id) ?? allRows.value[0] ?? null;
  saveError.value = null;
}

const precondition = (sha: string | null): Record<string, string> => sha ? {"If-Match": `"${sha}"`} : {};

let resetSaveState: ReturnType<typeof setTimeout> | null = null;

async function save() {
  if (blockingErrors.value.length || tableErrors.value) {
    saveError.value = "Fix the errors marked in red first.";
    saving.value = "error";
    return;
  }
  const r = repo.value;
  const query = data.value?.branch ? `?branch=${encodeURIComponent(data.value.branch)}` : "";
  if (resetSaveState !== null) clearTimeout(resetSaveState);
  saving.value = "saving";
  saveError.value = null;
  try {
    for (const s of sheets.value.filter(sheetDirty)) {
      const resp = await api<{ sheet: SheetData }>(`/api/external/${encodeURIComponent(r)}/imports/sheets/${s.path.split("/").map(encodeURIComponent).join("/")}${query}`, {
        method: "PUT", headers: precondition(s.sha), body: JSON.stringify({rows: s.rows}),
      });
      const id = selected.value?.id;
      const wasSelected = selected.value !== null && s.rows.includes(selected.value);
      Object.assign(s, sheetState(resp.sheet));
      if (wasSelected) selected.value = s.rows.find(x => x.id === id) ?? s.rows[0] ?? null;
    }
    for (const [kind, t] of dirtyTables.value) {
      const resp = await api<{ table: TableData }>(`/api/external/${encodeURIComponent(r)}/imports/tables/${kind}${query}`, {
        method: "PUT", headers: precondition(t.sha), body: JSON.stringify(t.table),
      });
      Object.assign(t, resp.table, {saved: clone(resp.table.table)});
    }
    saving.value = "success";
  } catch (e: any) {
    saveError.value = e.message;
    saving.value = "error";
  }
  resetSaveState = setTimeout(() => {
    if (saving.value !== "saving") saving.value = "idle";
    resetSaveState = null;
  }, 3000);
}

/** Loads the current files again, e.g. after a conflict, if the user agrees to discard the changes */
async function reload() {
  if (await confirmLeave()) await load();
}

async function confirmLeave(): Promise<boolean> {
  return !dirty.value || await confirmDialog({
    title: "Unsaved changes",
    message: `The imports of ${repo.value} have unsaved changes. Do you want to discard them?`,
    buttons: {
      confirm: {label: "Discard changes", className: "btn-danger"},
      cancel: {label: "Keep editing", className: "btn-primary"},
    },
  });
}

onBeforeRouteLeave(() => confirmLeave());
onBeforeRouteUpdate((to, from) =>
    to.params.repo === from.params.repo && to.query.branch === from.query.branch || confirmLeave());

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (dirty.value) event.preventDefault();
}

watch([repo, branch], () => {
  if (route.name === "imports") load();
});
onMounted(() => {
  window.addEventListener("beforeunload", onBeforeUnload);
  load();
});
onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", onBeforeUnload);
  if (resetSaveState !== null) clearTimeout(resetSaveState);
});
</script>

<template>
  <div class="imports-page">
    <div class="d-flex flex-wrap align-items-baseline gap-2 mb-2">
      <h4 class="mb-0">Ontology imports</h4>
      <span v-if="data" class="text-body-secondary small flex-grow-1">
        {{ allRows.length }} imports · {{ termCount }} terms, extracted into
        <code :title="`The next release writes the imported terms to ${data.target}`">{{ data.target.split("/").pop() }}</code>
        <template v-for="s in sheets" :key="s.path">
          ·
          <RouterLink :to="{name: 'edit', params: {repo, path: s.path.split('/')}, query: branch ? {branch} : {}}"
                      title="Open the spreadsheet">
            <i class="fa-regular fa-file-excel"></i> {{ s.path.split("/").pop() }}
          </RouterLink>
        </template>
        <span v-if="!canEdit" class="badge text-bg-secondary ms-1"
              title="You can view the imports but you lack the permission to change them">
          <i class="fa fa-lock"></i> read-only
        </span>
      </span>
      <span v-else class="flex-grow-1"></span>
      <template v-if="data && canEdit">
        <button v-if="dirty" :aria-expanded="showChanges" class="btn btn-sm btn-link text-body-secondary text-decoration-none px-1"
                type="button" @click="showChanges = !showChanges">
          <i class="fa fa-circle text-warning small"></i>
          {{ changes.length || "" }} unsaved change{{ changes.length === 1 ? "" : "s" }}
          <i :class="showChanges ? 'fa-chevron-up' : 'fa-chevron-down'" class="fa small"></i>
        </button>
        <button :disabled="!dirty || saving === 'saving'" class="btn btn-sm btn-outline-secondary" type="button"
                @click="discard">
          <i class="fa fa-rotate-left"></i> Discard
        </button>
        <button :class="{'btn-primary': saving === 'idle' || saving === 'saving', 'btn-success': saving === 'success',
                         'btn-danger': saving === 'error'}"
                :disabled="!dirty || saving === 'saving'" class="btn btn-sm" type="button" @click="save">
          <i :class="{'fa-save': saving === 'idle', 'fa-spin fa-spinner': saving === 'saving',
                      'fa-check': saving === 'success', 'fa-xmark': saving === 'error'}" class="fa"></i>
          Save<template v-if="data.branch !== data.main_branch"> to {{ data.branch }}</template>
        </button>
      </template>
    </div>

    <div v-if="loadError" class="alert alert-danger">Loading the imports of {{ repo }} failed: {{ loadError }}</div>
    <div v-else-if="!data" class="placeholder-wave" role="status">
      <span class="visually-hidden">Loading the imports…</span>
      <div aria-hidden="true" class="d-flex gap-3 mt-3">
        <div class="ontology-list">
          <span v-for="i in 8" :key="i" class="placeholder placeholder-lg d-block mb-2 col-12"></span>
        </div>
        <div class="flex-grow-1">
          <span class="placeholder placeholder-lg col-4 d-block mb-3"></span>
          <span v-for="w in [8, 12, 6, 10]" :key="w" :class="`col-${w}`" class="placeholder d-block mb-3"></span>
        </div>
      </div>
    </div>

    <template v-else>
      <div v-if="saveError" class="alert alert-danger py-2">
        Saving failed: {{ saveError }}
        <button v-if="!blockingErrors.length" class="btn btn-sm btn-outline-danger ms-2 py-0" type="button"
                @click="reload">
          <i class="fa fa-rotate"></i> Reload from GitHub
        </button>
        <ul v-if="blockingErrors.length" class="mb-0 small">
          <li v-for="(e, i) in blockingErrors.slice(0, 8)" :key="i">
            <a class="alert-link" href="#" @click.prevent="select(e.row); tab = 'ontologies'">{{ e.row.id || "New import" }}</a>: {{ e.msg }}
          </li>
        </ul>
      </div>
      <ul v-if="showChanges && dirty && changes.length" class="changes small mb-2 py-1 rounded">
        <li v-for="(c, i) in changes" :key="i">{{ c }}</li>
      </ul>

      <ul class="nav nav-tabs mb-2">
        <li class="nav-item">
          <a :class="{active: tab === 'ontologies'}" class="nav-link" href="#" @click.prevent="tab = 'ontologies'">
            <i class="fa fa-cubes"></i> Imports
            <span class="badge rounded-pill text-bg-secondary">{{ allRows.length }}</span>
          </a>
        </li>
        <li v-for="(t, kind) in tables" :key="kind" class="nav-item">
          <a :class="{active: tab === kind}" class="nav-link" href="#" @click.prevent="tab = kind">
            <i :class="TABLES[kind].icon" class="fa"></i> {{ TABLES[kind].title }}
            <span class="badge rounded-pill text-bg-secondary">{{ t!.table.rows.length }}</span>
            <i v-if="tableDirty(t!)" class="fa fa-circle text-warning ms-1 small" title="Unsaved changes"></i>
          </a>
        </li>
      </ul>

      <div v-if="tab === 'ontologies'" class="ontologies">
        <aside class="ontology-list">
          <input v-model="filter" aria-label="Search imports and terms" class="form-control form-control-sm mb-2"
                 placeholder="Search imports and terms" type="search">
          <div class="list">
            <template v-for="s in sheets" :key="s.path">
              <div v-if="sheets.length > 1" class="small fw-semibold text-body-secondary mt-2 mb-1">
                {{ s.path.split("/").pop() }}
              </div>
              <div v-if="s.error" class="alert alert-danger small py-1">{{ s.error }}</div>
              <div class="list-group list-group-flush">
                <button v-for="r in visibleRows(s)" :key="keyOf(r)" :class="{active: selected === r}"
                        class="list-group-item list-group-item-action d-flex align-items-center gap-2 py-1"
                        type="button" @click="select(r)">
                  <span class="text-truncate">
                    <span class="fw-semibold">{{ r.id || "New import" }}</span>
                    <span v-if="matchCount(r)" class="d-block small opacity-75">
                      {{ matchCount(r) }} matching term{{ matchCount(r) === 1 ? "" : "s" }}
                    </span>
                  </span>
                  <span class="ms-auto d-flex align-items-center gap-1">
                    <i v-if="errorCount(r)" :title="`${errorCount(r)} errors`" class="fa fa-circle-exclamation text-danger"></i>
                    <i v-else-if="warningCount(r)" :title="`${warningCount(r)} warnings`"
                       class="fa fa-triangle-exclamation text-warning"></i>
                    <span v-if="rowState(r)" :class="rowState(r) === 'new' ? 'text-bg-success' : 'text-bg-warning'"
                          class="badge">{{ rowState(r) }}</span>
                    <span class="badge rounded-pill text-bg-light border">{{ r.imported_terms.length }}</span>
                  </span>
                </button>
                <RouterLink v-for="r in s.invalid" :key="`invalid-${r.row}`"
                            :title="`Row ${r.row} cannot be read and is kept as it is. Fix it in the spreadsheet.\n` +
                              r.issues.map(i => `${i.field}: ${i.msg}`).join('\n')"
                            :to="{name: 'edit', params: {repo, path: s.path.split('/')}, query: branch ? {branch} : {}}"
                            class="list-group-item list-group-item-action d-flex align-items-center gap-2 py-1">
                  <span class="text-truncate">{{ Object.values(r.cells)[0] ?? `Row ${r.row}` }}</span>
                  <i class="fa fa-circle-exclamation text-danger ms-auto"></i>
                  <span class="badge text-bg-danger">invalid</span>
                </RouterLink>
                <div v-for="r in removedRows(s)" :key="`removed-${r.row}`"
                     class="list-group-item d-flex align-items-center gap-2 py-1 list-group-item-danger">
                  <span class="text-decoration-line-through">{{ r.id }}</span>
                  <span class="badge text-bg-danger ms-auto">removed</span>
                  <button v-if="canManage" class="btn btn-sm btn-link p-0" title="Restore" type="button"
                          @click="restoreOntology(s, r)"><i class="fa fa-rotate-left"></i></button>
                </div>
              </div>
              <p v-if="filter && !visibleRows(s).length" class="small text-body-secondary px-2 mt-2">
                Nothing matches '{{ filter }}'.
              </p>
              <button v-if="canManage" class="btn btn-sm btn-outline-primary w-100 mt-2" type="button"
                      @click="addOntology(s)">
                <i class="fa fa-add"></i> Add import<template v-if="sheets.length > 1"> to {{ s.path.split("/").pop() }}</template>
              </button>
            </template>
            <p v-if="!sheets.length" class="small text-body-secondary">
              The project configures no import spreadsheet. Add one as a source of the external ontology in the
              project settings.
            </p>
          </div>
        </aside>

        <main class="details">
          <OntologyDetails v-if="selected" :key="keyOf(selected)" :can-edit="canEdit" :can-manage="canManage"
                           :filter="termFilter" :issues="issues.get(selected) ?? []" :row="selected"
                           :saved="savedOf(selected)" @remove="removeOntology(selected!)"/>
          <p v-else class="text-body-secondary">Select an import to see its imported terms.</p>
        </main>
      </div>

      <div v-else-if="tables[tab]" class="table-tab">
        <TermTableEditor :editable="canEdit" :exists="tables[tab]!.sha !== null" :kind="tab" :labels="labels"
                         :path="tables[tab]!.path" :saved="tables[tab]!.saved" :table="tables[tab]!.table"/>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* The route fills the window (meta.fillHeight): the list and the details scroll separately */
.imports-page {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.ontologies {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 1.5rem;
}

.ontology-list {
  flex: 0 0 18rem;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.ontology-list .list {
  overflow-y: auto;
  min-height: 0;
  padding-bottom: 1rem;
}

.details {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  padding-right: .5rem;
  padding-bottom: 1rem;
}

.table-tab {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-bottom: 1rem;
}

.list-group-item.active .text-bg-light {
  color: var(--bs-body-color) !important;
}

.changes {
  background: var(--bs-tertiary-bg);
  max-height: 8rem;
  overflow-y: auto;
}

@media (max-width: 768px) {
  .ontologies {
    flex-direction: column;
  }

  .ontology-list {
    flex: none;
  }
}
</style>
