<script lang="ts" setup>
import {computed, onBeforeUnmount, ref, watch} from "vue";
import {api} from "../api";
import type {TermIdentifier} from "@ontospreaded/js-core";
import {LookupTerm, lookupService, parseTerm} from "./model";

/**
 * Search field for terms in the term lookup service of the server. Picking a result (or entering `label [ID]` and pressing
 * Enter) emits it. `ontology` restricts the search to an ontology unless the user widens it.
 */
const props = defineProps<{
  ontology?: string
  /** IDs that are already in the list; their results are shown as added */
  existing?: Set<string | undefined>
  placeholder?: string
}>();
const emit = defineEmits<{ pick: [term: TermIdentifier] }>();

const query = ref("");
const onlyOntology = ref(true);
const results = ref<LookupTerm[]>([]);
const loading = ref(false);
const error = ref<string | null>(null);
const open = ref(false);
const active = ref(-1);

const restrictTo = computed(() => onlyOntology.value && props.ontology ? props.ontology : "");
const manual = computed(() => parseTerm(query.value));
const manualValid = computed(() => !!manual.value.id && !!manual.value.label);

let timer: ReturnType<typeof setTimeout> | null = null;
let requestId = 0;

async function search() {
  const q = query.value.trim();
  const id = ++requestId;
  if (q.length < 2) {
    results.value = [];
    loading.value = false;
    return;
  }
  loading.value = true;
  error.value = null;
  try {
    const params = new URLSearchParams({q});
    if (restrictTo.value) params.set("ontology", restrictTo.value);
    const resp = await api<{ terms: LookupTerm[] }>(`/api/external/search?${params}`);
    if (id !== requestId) return;
    results.value = resp.terms;
    active.value = resp.terms.length ? 0 : -1;
  } catch (e: any) {
    if (id === requestId) {
      error.value = e.message;
      results.value = [];
    }
  } finally {
    if (id === requestId) loading.value = false;
  }
}

watch([query, restrictTo], () => {
  if (timer !== null) clearTimeout(timer);
  open.value = query.value.trim().length > 0;
  timer = setTimeout(search, 300);
});
onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer);
});

function pick(term: TermIdentifier) {
  emit("pick", {id: term.id, label: term.label});
  query.value = "";
  results.value = [];
  open.value = false;
}

function onKey(e: KeyboardEvent) {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    open.value = true;
    const n = results.value.length;
    if (n) active.value = (active.value + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
  } else if (e.key === "Enter") {
    e.preventDefault();
    const r = results.value[active.value];
    if (open.value && r && !props.existing?.has(r.id)) pick(r);
    else if (manualValid.value) pick(manual.value);
  } else if (e.key === "Escape") {
    open.value = false;
  }
}

// Closing on blur is delayed so that a click on a result still counts
function onBlur() {
  setTimeout(() => open.value = false, 150);
}
</script>

<template>
  <div class="term-search position-relative">
    <div class="input-group input-group-sm">
      <span class="input-group-text"><i class="fa fa-search"></i></span>
      <input v-model="query" :placeholder="placeholder ?? 'Search a term by label or ID, or enter label [ID]'"
             aria-label="Search a term" class="form-control" type="search" @blur="onBlur" @focus="open = !!query.trim()"
             @keydown="onKey">
      <span v-if="ontology" class="input-group-text">
        <span class="form-check form-switch mb-0" :title="`Search only this ontology in the ${lookupService.name}`">
          <input :id="`only-${ontology}`" v-model="onlyOntology" class="form-check-input" type="checkbox">
          <label :for="`only-${ontology}`" class="form-check-label small">only {{ ontology }}</label>
        </span>
      </span>
    </div>
    <div v-if="open" class="results list-group shadow-sm">
      <div v-if="loading && !results.length" class="list-group-item small text-body-secondary">
        <span class="spinner-border spinner-border-sm me-1"></span> Searching the {{ lookupService.name }}…
      </div>
      <div v-else-if="error" class="list-group-item small text-danger">{{ error }}</div>
      <template v-else>
        <button v-for="(r, i) in results" :key="r.id" :class="{active: i === active}"
                :disabled="existing?.has(r.id)" class="list-group-item list-group-item-action py-1" type="button"
                @mousedown.prevent @click="pick(r)" @mouseenter="active = i">
          <div class="d-flex align-items-baseline gap-2">
            <span class="fw-semibold">{{ r.label }}</span>
            <code class="small">{{ r.id }}</code>
            <span class="ms-auto badge text-bg-light border">{{ r.type }}</span>
            <span v-if="existing?.has(r.id)" class="badge text-bg-success"><i class="fa fa-check"></i> added</span>
          </div>
          <div v-if="r.description" class="small text-truncate opacity-75">{{ r.description }}</div>
        </button>
        <div v-if="!results.length && query.trim().length >= 2 && !loading"
             class="list-group-item small text-body-secondary">
          No terms found{{ restrictTo ? ` in ${restrictTo}` : "" }}.
        </div>
      </template>
      <button v-if="manualValid && !existing?.has(manual.id)" class="list-group-item list-group-item-action py-1 small"
              type="button" @mousedown.prevent @click="pick(manual)">
        <i class="fa fa-keyboard me-1"></i> Add <strong>{{ manual.label }}</strong> <code>{{ manual.id }}</code> as entered
      </button>
    </div>
  </div>
</template>

<style scoped>
.results {
  position: absolute;
  z-index: 1050;
  left: 0;
  right: 0;
  max-height: 22rem;
  overflow-y: auto;
}

.list-group-item.active code {
  color: inherit;
}
</style>
