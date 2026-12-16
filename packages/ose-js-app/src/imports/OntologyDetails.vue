<script lang="ts" setup>
import {computed, ref, watch} from "vue";
import {api} from "../api";
import {
  blank, formatTerm, ImportField, ImportRow, INTERMEDIATES, Issue, LookupOntology, lookupOntologyOf, lookupService, parseTerm,
} from "./model";
import TermListEditor from "./TermListEditor.vue";

/** Edits one imported ontology (a row of the import spreadsheet) in place */
const props = defineProps<{
  row: ImportRow
  /** The row as saved, null for a new row */
  saved: ImportRow | null
  issues: Issue[]
  canEdit: boolean
  canManage: boolean
  filter?: string
}>();
const emit = defineEmits<{ remove: [] }>();

const ontology = computed(() => lookupOntologyOf(props.row));
const issuesFor = (field: ImportField) => props.issues.filter(i => i.field === field);
const hasError = (field: ImportField) => issuesFor(field).some(i => i.severity === "error");
const changed = (field: ImportField) =>
    props.saved !== null && JSON.stringify(props.saved[field]) !== JSON.stringify(props.row[field]);

// The root term is edited as `label [ID]`, like in the spreadsheet
const rootText = ref("");
watch(() => props.row.root_id, r => rootText.value = r ? formatTerm(r) : "", {immediate: true});

function setRoot() {
  const v = rootText.value.trim();
  props.row.root_id = v ? parseTerm(v) : null;
}

// Looking up the ontology, to fill in a new import or to find a newer version
const lookupId = ref("");
const lookup = ref<LookupOntology | null>(null);
const lookupState = ref<"idle" | "loading" | "error">("idle");
const lookupError = ref<string | null>(null);

watch(() => props.row, () => {
  lookupId.value = props.row.id ? ontology.value : "";
  lookup.value = null;
  lookupState.value = "idle";
}, {immediate: true});

async function lookUp() {
  const id = lookupId.value.trim();
  if (!id) return;
  lookupState.value = "loading";
  lookupError.value = null;
  try {
    const resp = await api<{ ontology: LookupOntology }>(`/api/external/ontologies/${encodeURIComponent(id)}`);
    lookup.value = resp.ontology;
    lookupState.value = "idle";
    if (props.saved === null) {
      if (!props.row.id) props.row.id = resp.ontology.prefix;
      if (!props.row.iri && resp.ontology.iri) props.row.iri = resp.ontology.iri;
    }
  } catch (e: any) {
    lookupError.value = e.message;
    lookupState.value = "error";
  }
}

const newerVersion = computed(() => {
  const v = lookup.value?.version_iri;
  return v && v !== props.row.version_iri ? v : null;
});

function addPrefix() {
  props.row.prefixes.push(["", ""]);
}

/** The fields edited in the (collapsible) import settings */
const SETTINGS: ImportField[] = ["id", "iri", "version_iri", "root_id", "intermediates", "prefixes"];
const settingErrors = computed(() => props.issues.filter(i => i.severity === "error" && SETTINGS.includes(i.field as ImportField)));
const settingsChanged = computed(() => SETTINGS.some(changed));
// New imports and imports with broken settings start with the settings open
const settingsOpen = ref(props.saved === null || settingErrors.value.length > 0);
const download = computed(() => props.row.version_iri || props.row.iri);

/** Sets a text field from an input; an empty value is a missing value */
function set(field: "id" | "iri" | "version_iri", e: Event) {
  props.row[field] = blank((e.target as HTMLInputElement).value);
}
</script>

<template>
  <div class="ontology-details">
    <header class="mb-2">
      <div class="d-flex align-items-center gap-2">
        <h4 class="mb-0 text-break">{{ row.id || "New import" }}</h4>
        <span v-if="saved === null" class="badge text-bg-success">new</span>
        <span v-if="row.row !== null" class="text-body-secondary small">row {{ row.row }}</span>
        <button :aria-expanded="settingsOpen" class="btn btn-sm btn-outline-secondary ms-auto" type="button"
                @click="settingsOpen = !settingsOpen">
          <i class="fa fa-sliders"></i> Settings <i :class="settingsOpen ? 'fa-chevron-up' : 'fa-chevron-down'" class="fa small"></i>
        </button>
        <button v-if="canManage" class="btn btn-sm btn-outline-danger" title="Remove this import" type="button"
                @click="emit('remove')">
          <i class="fa fa-trash"></i><span class="visually-hidden">Remove import</span>
        </button>
      </div>
      <!-- One line summarising the settings, to keep the terms in focus -->
      <div class="summary small text-body-secondary mt-1">
        <span v-if="settingErrors.length" class="badge text-bg-danger me-1" role="button" @click="settingsOpen = true">
          {{ settingErrors.length }} problem{{ settingErrors.length === 1 ? "" : "s" }}
        </span>
        <span v-if="settingsChanged" class="badge text-bg-warning me-1">changed</span>
        <a v-if="download" :href="download" :title="row.version_iri ? `Pinned version of ${row.iri}` : undefined"
           class="font-monospace" rel="noopener" target="_blank">{{ download }}</a>
        <span v-else class="fst-italic">no download IRI</span>
        <template v-if="row.root_id"> · root {{ formatTerm(row.root_id) }}</template>
        <template v-if="row.intermediates"> · intermediates {{ row.intermediates }}</template>
        <template v-if="row.prefixes.length"> · {{ row.prefixes.length }} prefix{{ row.prefixes.length === 1 ? "" : "es" }}</template>
      </div>
    </header>

    <section v-if="settingsOpen" class="settings mb-3 p-2 rounded">
      <small v-if="canEdit && !canManage" class="d-block text-body-secondary mb-2">
        <i class="fa fa-lock"></i> Changing the settings needs the permission 'add-external-ontology'
      </small>

      <div v-if="canManage" class="mb-2">
        <div class="input-group input-group-sm">
          <span class="input-group-text"><i class="fa fa-book-atlas me-1"></i> {{ lookupService.name }}</span>
          <input v-model.trim="lookupId" :aria-label="`${lookupService.name} ontology ID`" class="form-control" placeholder="e.g. obi"
                 type="text" @keydown.enter.prevent="lookUp">
          <button :disabled="!lookupId || lookupState === 'loading'" class="btn btn-outline-primary" type="button"
                  @click="lookUp">
            <span v-if="lookupState === 'loading'" class="spinner-border spinner-border-sm"></span>
            <template v-else>{{ saved === null ? "Fill in" : "Check version" }}</template>
          </button>
        </div>
        <div v-if="lookupState === 'error'" class="small text-danger mt-1">{{ lookupError }}</div>
        <div v-else-if="lookup" class="small mt-1">
          <strong>{{ lookup.title }}</strong>
          <span class="text-body-secondary"> · download {{ lookup.iri }}</span>
          <div v-if="newerVersion" class="mt-1">
            Current release: <code>{{ newerVersion }}</code>
            <button class="btn btn-sm btn-outline-success py-0 ms-2" type="button"
                    @click="row.version_iri = newerVersion!">
              Pin this version
            </button>
          </div>
          <div v-else-if="lookup.version_iri" class="mt-1 text-success">
            <i class="fa fa-check"></i> The pinned version is the current release.
          </div>
        </div>
        <div v-else-if="saved === null" class="small text-body-secondary mt-1">
          Look up the ontology to fill in the import ID and the download IRI.
        </div>
      </div>

      <fieldset :disabled="!canManage" class="row g-2">
        <div class="col-md-3">
          <label class="form-label" for="import-id" title="Identifies this import. An ontology can be imported several times with different settings.">
            Import ID
          </label>
          <input id="import-id" :class="{'is-invalid': hasError('id'), changed: changed('id')}" :value="row.id"
                 class="form-control form-control-sm" type="text" @change="set('id', $event)">
          <div v-for="i in issuesFor('id')" :key="i.msg" class="invalid-feedback">{{ i.msg }}</div>
        </div>
        <div class="col-md-9">
          <label class="form-label" for="ontology-iri">IRI</label>
          <input id="ontology-iri" :class="{'is-invalid': hasError('iri'), changed: changed('iri')}" :value="row.iri"
                 class="form-control form-control-sm" placeholder="http://purl.obolibrary.org/obo/….owl" type="url"
                 @change="set('iri', $event)">
          <div v-for="i in issuesFor('iri')" :key="i.msg" class="invalid-feedback">{{ i.msg }}</div>
        </div>
        <div class="col-12">
          <label class="form-label" for="ontology-version">
            Version IRI <span class="text-body-secondary">(optional, pins a release)</span>
          </label>
          <input id="ontology-version" :class="{'is-invalid': hasError('version_iri'), changed: changed('version_iri')}"
                 :value="row.version_iri" class="form-control form-control-sm" type="url"
                 @change="set('version_iri', $event)">
          <div v-for="i in issuesFor('version_iri')" :key="i.msg" class="invalid-feedback">{{ i.msg }}</div>
        </div>
        <div class="col-md-8">
          <label class="form-label" for="ontology-root">
            Root term <span class="text-body-secondary">(label [ID], upper term of the extracted module)</span>
          </label>
          <input id="ontology-root" v-model="rootText" :class="{'is-invalid': hasError('root_id'), changed: changed('root_id')}"
                 class="form-control form-control-sm" placeholder="entity [BFO:0000001]" type="text" @change="setRoot">
          <div v-for="i in issuesFor('root_id')" :key="i.msg" class="invalid-feedback">{{ i.msg }}</div>
        </div>
        <div class="col-md-4">
          <label class="form-label" for="ontology-intermediates">Intermediates</label>
          <select id="ontology-intermediates" v-model="row.intermediates"
                  :class="{'is-invalid': hasError('intermediates'), changed: changed('intermediates')}"
                  class="form-select form-select-sm">
            <option :value="null">ROBOT default</option>
            <option v-for="i in INTERMEDIATES" :key="i" :value="i">{{ i }}</option>
            <option v-if="row.intermediates && !(INTERMEDIATES as readonly string[]).includes(row.intermediates)"
                    :value="row.intermediates">{{ row.intermediates }}</option>
          </select>
          <div v-for="i in issuesFor('intermediates')" :key="i.msg" class="invalid-feedback">{{ i.msg }}</div>
        </div>
        <div class="col-12">
          <label class="form-label d-block">
            Prefixes <span class="text-body-secondary">(for IDs ROBOT does not know)</span>
            <button v-if="canManage" class="btn btn-sm btn-link p-0 ms-2 align-baseline" type="button" @click="addPrefix">
              <i class="fa fa-add"></i> Add prefix
            </button>
          </label>
          <div v-for="(p, i) in row.prefixes" :key="i" class="input-group input-group-sm mb-1">
            <input v-model.trim="p[0]" :class="{changed: changed('prefixes')}" aria-label="Prefix"
                   class="form-control prefix" placeholder="PREFIX" type="text">
            <span class="input-group-text">:</span>
            <input v-model.trim="p[1]" :class="{changed: changed('prefixes')}" aria-label="IRI of the prefix"
                   class="form-control" placeholder="http://example.org/PREFIX_" type="url">
            <button class="btn btn-outline-danger" title="Remove the prefix" type="button"
                    @click="row.prefixes.splice(i, 1)"><i class="fa fa-trash"></i></button>
          </div>
          <div v-for="i in issuesFor('prefixes')" :key="i.msg" class="small text-danger">{{ i.msg }}</div>
        </div>
      </fieldset>
    </section>

    <section class="terms-section">
      <TermListEditor :editable="canEdit" :filter="filter" :ontology="ontology" :saved="saved?.imported_terms"
                      :terms="row.imported_terms" empty-text="No terms are imported from this ontology yet." fill>
        <template #title>
          <h5 class="mb-0 me-2 text-nowrap">
            Imported terms <span class="badge rounded-pill text-bg-primary">{{ row.imported_terms.length }}</span>
          </h5>
        </template>
        <div v-for="i in issuesFor('imported_terms')" :key="i.msg" :class="i.severity === 'error' ? 'text-danger' : 'text-warning-emphasis'"
             class="small mb-1"><i class="fa fa-triangle-exclamation"></i> {{ i.msg }}</div>
      </TermListEditor>
    </section>

    <section class="terms-section mt-3">
      <TermListEditor :editable="canEdit" :filter="filter" :ontology="ontology" :saved="saved?.excluding"
                      :terms="row.excluding" empty-text="No terms are excluded." fill>
        <template #title>
          <h5 class="mb-0 me-2 text-nowrap"
              title="Excluded terms are removed from the extracted module together with their subclasses">
            Excluded terms <span class="badge rounded-pill text-bg-primary">{{ row.excluding.length }}</span>
          </h5>
        </template>
        <div v-for="i in issuesFor('excluding')" :key="i.msg" :class="i.severity === 'error' ? 'text-danger' : 'text-warning-emphasis'"
             class="small mb-1"><i class="fa fa-triangle-exclamation"></i> {{ i.msg }}</div>
      </TermListEditor>
    </section>
  </div>
</template>

<style scoped>
/* Fills the details pane: the term lists take the remaining height */
.ontology-details {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.ontology-details > * {
  flex-shrink: 0;
}

/* The imported and the excluded terms: each only as high as its terms, both shrink (and scroll) to stay in view */
.ontology-details > .terms-section {
  flex: 0 1 auto;
  min-height: 10rem;
  display: flex;
  flex-direction: column;
}

.summary {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.settings {
  background: var(--bs-tertiary-bg);
}

.settings .form-label {
  font-size: .8rem;
  margin-bottom: .15rem;
}

.prefix {
  flex: 0 1 9rem;
}

.form-control.changed:not(.is-invalid), .form-select.changed:not(.is-invalid) {
  border-color: var(--bs-warning);
  background-color: var(--bs-warning-bg-subtle);
}

.invalid-feedback {
  display: block;
}
</style>
