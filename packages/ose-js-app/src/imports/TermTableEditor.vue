<script lang="ts" setup>
import {computed, ref} from "vue";
import {ENTITY_TYPES, lookupService, termLink, TableKind, TABLES, TermTable, validateTable} from "./model";

/** Edits the rows of a CSV term table in place */
const props = defineProps<{
  kind: TableKind
  table: TermTable
  saved: TermTable | null
  path: string
  exists: boolean
  editable: boolean
  /** Labels of the imported terms by ID, shown next to IDs */
  labels: Map<string, string>
}>();

const filter = ref("");
const info = computed(() => TABLES[props.kind]);
const issues = computed(() => validateTable(props.kind, props.table));
const savedById = computed(() => new Map((props.saved?.rows ?? []).map(r => [r["ID"], r])));

const visible = computed(() => {
  const f = filter.value.trim().toLowerCase();
  return props.table.rows.map((row, index) => ({row, index}))
      .filter(({row}) => !f || Object.values(row).some(v => v.toLowerCase().includes(f))
          || (props.labels.get(row["ID"]) ?? "").toLowerCase().includes(f));
});

function state(row: Record<string, string>): "added" | "changed" | null {
  if (!props.saved) return "added";
  const before = savedById.value.get(row["ID"]);
  if (!before) return "added";
  return props.table.columns.some(c => (before[c] ?? "") !== (row[c] ?? "")) ? "changed" : null;
}

const removed = computed(() => {
  const ids = new Set(props.table.rows.map(r => r["ID"]));
  return (props.saved?.rows ?? []).filter(r => !ids.has(r["ID"]));
});

const cellIssue = (index: number, column: string) => issues.value.get(index)?.find(i => i.field === column);

function add() {
  const row = Object.fromEntries(props.table.columns.map(c => [c, ""]));
  if ("TYPE" in row) row["TYPE"] = "class";
  props.table.rows.push(row);
  filter.value = "";
}
</script>

<template>
  <div class="term-table">
    <p class="text-body-secondary small mb-2">
      {{ info.description }} Stored in <code>{{ path }}</code><template v-if="!exists">, which does not exist yet and
      is created when you save</template>.
    </p>
    <div v-for="i in issues.get(-1) ?? []" :key="i.msg" class="alert alert-danger py-2 small">{{ i.msg }}</div>

    <div class="d-flex gap-2 mb-2">
      <button v-if="editable" class="btn btn-sm btn-outline-primary" type="button" @click="add">
        <i class="fa fa-add"></i> Add row
      </button>
      <input v-model="filter" aria-label="Filter the rows" class="form-control form-control-sm ms-auto filter"
             placeholder="Filter the rows" type="search">
    </div>

    <div class="table-responsive rows">
      <table class="table table-sm align-middle mb-0">
        <thead class="sticky-top">
        <tr>
          <th v-for="c in table.columns" :key="c" scope="col">{{ c }}</th>
          <th class="actions" scope="col"><span class="visually-hidden">Actions</span></th>
        </tr>
        </thead>
        <tbody>
        <tr v-if="!table.rows.length && !removed.length">
          <td :colspan="table.columns.length + 1" class="text-body-secondary small fst-italic">No rows yet.</td>
        </tr>
        <tr v-for="{row, index} in visible" :key="index"
            :class="{'table-success': state(row) === 'added', 'table-warning': state(row) === 'changed'}">
          <td v-for="c in table.columns" :key="c">
            <select v-if="c === 'TYPE'" v-model="row[c]" :disabled="!editable" :aria-label="c"
                    class="form-select form-select-sm cell">
              <option v-for="t in ENTITY_TYPES" :key="t" :value="t">{{ t }}</option>
              <option v-if="row[c] && !(ENTITY_TYPES as readonly string[]).includes(row[c])" :value="row[c]">{{ row[c] }}</option>
            </select>
            <template v-else>
              <input v-model.trim="row[c]" :aria-label="c" :class="{'is-invalid': cellIssue(index, c)?.severity === 'error',
                     'font-monospace': c === 'ID' || c.endsWith(' ID')}" :readonly="!editable"
                     :title="cellIssue(index, c)?.msg" class="form-control form-control-sm cell" type="text">
              <div v-if="c === 'ID' && labels.get(row[c])" class="small text-body-secondary px-2">
                {{ labels.get(row[c]) }}
              </div>
            </template>
          </td>
          <td class="text-end text-nowrap">
            <span v-if="state(row)" :class="state(row) === 'added' ? 'text-bg-success' : 'text-bg-warning'"
                  class="badge me-1">{{ state(row) }}</span>
            <a v-if="row['ID']" :href="termLink(row['ID'])" class="btn btn-sm btn-link px-1" rel="noopener"
               target="_blank" :title="`Look up in the ${lookupService.name}`">
              <i class="fa fa-arrow-up-right-from-square"></i>
            </a>
            <button v-if="editable" class="btn btn-sm btn-link text-danger px-1" title="Remove" type="button"
                    @click="table.rows.splice(index, 1)">
              <i class="fa fa-trash"></i>
            </button>
          </td>
        </tr>
        <tr v-for="(row, i) in removed" :key="`removed-${i}`" class="table-danger">
          <td v-for="c in table.columns" :key="c" class="small text-decoration-line-through px-3">{{ row[c] }}</td>
          <td class="text-end text-nowrap">
            <span class="badge text-bg-danger me-1">removed</span>
            <button v-if="editable" class="btn btn-sm btn-link px-1" title="Restore" type="button"
                    @click="table.rows.push({...row})">
              <i class="fa fa-rotate-left"></i>
            </button>
          </td>
        </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
.filter {
  width: 16rem;
}

.rows {
  border: var(--bs-border-width) solid var(--bs-border-color);
  border-radius: var(--bs-border-radius);
}

.rows thead th {
  background: var(--bs-tertiary-bg);
  font-size: .85em;
}

.actions {
  width: 8rem;
}

.cell {
  border-color: transparent;
  background-color: transparent;
}

.cell:hover:not([readonly]):not(:disabled), .cell:focus {
  border-color: var(--bs-border-color);
  background-color: var(--bs-body-bg);
}

.cell.is-invalid {
  border-color: var(--bs-form-invalid-border-color);
}

td {
  padding-top: 1px;
  padding-bottom: 1px;
}
</style>
