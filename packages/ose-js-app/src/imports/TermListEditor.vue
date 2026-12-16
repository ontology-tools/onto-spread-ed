<script lang="ts" setup>
import {computed, ref, watch} from "vue";
import type {TermIdentifier} from "@ontospreaded/js-core";
import {lookupService, termLink} from "./model";
import TermSearch from "./TermSearch.vue";

/** Edits `terms` in place. Terms that differ from `saved` are highlighted, removed ones can be restored. */
const props = defineProps<{
  terms: TermIdentifier[]
  saved?: TermIdentifier[]
  editable: boolean
  ontology?: string
  /** Initial filter, e.g. from the search on the page */
  filter?: string
  emptyText: string
  /** Fill the height of the parent (a flex column) instead of a fixed maximum height */
  fill?: boolean
}>();

const filter = ref(props.filter ?? "");
watch(() => props.filter, f => filter.value = f ?? "");

const existing = computed(() => new Set(props.terms.map(t => t.id)));
const key = (t: TermIdentifier) => `${t.id ?? ""}\u0000${t.label ?? ""}`;
const savedKeys = computed(() => new Set((props.saved ?? []).map(key)));
const savedIds = computed(() => new Set((props.saved ?? []).map(t => t.id)));

function matches(t: TermIdentifier) {
  const f = filter.value.trim().toLowerCase();
  return !f || (t.label ?? "").toLowerCase().includes(f) || (t.id ?? "").toLowerCase().includes(f);
}

const visible = computed(() => props.terms.map((term, index) => ({term, index})).filter(({term}) => matches(term)));
const removed = computed(() => props.saved ? props.saved.filter(t => !existing.value.has(t.id) && matches(t)) : []);

function state(t: TermIdentifier): "added" | "changed" | null {
  if (!props.saved) return null;
  // Compares ID and label, an ID can be listed several times with different labels
  if (savedKeys.value.has(key(t))) return null;
  return savedIds.value.has(t.id) ? "changed" : "added";
}

const duplicates = computed(() => {
  const seen = new Set<string | undefined>(), dup = new Set<string | undefined>();
  for (const t of props.terms) {
    if (t.id && seen.has(t.id)) dup.add(t.id);
    seen.add(t.id);
  }
  return dup;
});

/** The value of an input; an empty part of a term is missing */
const value = (e: Event) => (e.target as HTMLInputElement).value.trim() || undefined;

function add(term: TermIdentifier) {
  if (!existing.value.has(term.id)) props.terms.push(term);
}

function restore(term: TermIdentifier) {
  props.terms.push({...term});
}
</script>

<template>
  <div :class="{fill}" class="term-list">
    <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
      <slot name="title"/>
      <TermSearch v-if="editable" :existing="existing" :ontology="ontology" class="flex-grow-1" @pick="add"/>
      <input v-if="terms.length > 8 || filter" v-model="filter" aria-label="Filter the terms"
             class="form-control form-control-sm filter" placeholder="Filter the terms" type="search">
    </div>

    <slot/>
    <p v-if="!terms.length && !removed.length" class="text-body-secondary small fst-italic mb-0">{{ emptyText }}</p>
    <p v-else-if="!visible.length && !removed.length" class="text-body-secondary small mb-0">
      No term matches '{{ filter }}'.
    </p>
    <div v-else class="table-responsive terms">
      <table class="table table-sm align-middle mb-0">
        <thead class="sticky-top">
        <tr>
          <th scope="col">Label</th>
          <th class="id-col" scope="col">ID</th>
          <th class="actions" scope="col"><span class="visually-hidden">Actions</span></th>
        </tr>
        </thead>
        <tbody>
        <tr v-for="{term, index} in visible" :key="index"
            :class="{'table-success': state(term) === 'added', 'table-warning': state(term) === 'changed'}">
          <td>
            <input :class="{'is-invalid': !term.label || /[\[\];]/.test(term.label)}" :readonly="!editable"
                   :value="term.label" aria-label="Label" class="form-control form-control-sm cell" type="text"
                   @change="term.label = value($event)">
          </td>
          <td>
            <input :class="{'is-invalid': !term.id || /[\[\];]/.test(term.id), 'text-warning-emphasis': duplicates.has(term.id)}"
                   :readonly="!editable" :title="duplicates.has(term.id) ? 'Listed more than once' : undefined"
                   :value="term.id" aria-label="ID" class="form-control form-control-sm cell font-monospace" type="text"
                   @change="term.id = value($event)">
          </td>
          <td class="text-end text-nowrap">
            <span v-if="state(term)" class="badge me-1"
                  :class="state(term) === 'added' ? 'text-bg-success' : 'text-bg-warning'">{{ state(term) }}</span>
            <a v-if="term.id" :href="termLink(term.id)" class="btn btn-sm btn-link px-1" rel="noopener"
               target="_blank" :title="`Look up in the ${lookupService.name}`">
              <i class="fa fa-arrow-up-right-from-square"></i>
            </a>
            <button v-if="editable" class="btn btn-sm btn-link text-danger px-1" title="Remove" type="button"
                    @click="terms.splice(index, 1)">
              <i class="fa fa-trash"></i>
            </button>
          </td>
        </tr>
        <tr v-for="(term, i) in removed" :key="`removed-${i}`" class="table-danger removed">
          <td><span class="cell-text text-decoration-line-through">{{ term.label }}</span></td>
          <td><span class="cell-text font-monospace text-decoration-line-through">{{ term.id }}</span></td>
          <td class="text-end text-nowrap">
            <span class="badge text-bg-danger me-1">removed</span>
            <button v-if="editable" class="btn btn-sm btn-link px-1" title="Restore" type="button"
                    @click="restore(term)">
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
  width: 14rem;
}

.fill {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.fill .terms {
  flex: 0 1 auto;
  min-height: 0;
  max-height: none;
}

.terms {
  max-height: 16rem;
  overflow-y: auto;
  border: var(--bs-border-width) solid var(--bs-border-color);
  border-radius: var(--bs-border-radius);
}

.terms thead th {
  background: var(--bs-tertiary-bg);
  font-weight: 600;
  font-size: .85em;
}

.id-col {
  width: 14rem;
}

.actions {
  width: 8rem;
}

.cell {
  border-color: transparent;
  background: transparent;
}

.cell:hover:not([readonly]), .cell:focus {
  border-color: var(--bs-border-color);
  background: var(--bs-body-bg);
}

.cell.is-invalid {
  border-color: var(--bs-form-invalid-border-color);
}

.cell-text {
  display: block;
  padding: .25rem .5rem;
  font-size: .875rem;
}

td {
  padding-top: 1px;
  padding-bottom: 1px;
}
</style>
