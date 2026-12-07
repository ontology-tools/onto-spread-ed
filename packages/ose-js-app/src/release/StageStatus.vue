<script lang="ts" setup>
import {computed} from "vue";
import {type Diagnostic, type Release, currentStage, formatDate, formatText, pluralise, releaseStages} from "@ontospreaded/js-core";

const props = defineProps<{
  release: Release,
  stage: number,
}>();

type Status = {
  variant: "info" | "warning" | "danger" | "secondary" | "light",
  icon: string,
  title: string,
  text: string,
  reasons?: Diagnostic[],
  hint?: string,
};

const stageResult = computed(() => props.release.context?.stage_results[props.stage] ?? null);
const errors = computed<Diagnostic[]>(() => stageResult.value?.log.errors ?? []);
const current = computed(() => currentStage(props.release));

function stageName(i: number): string {
  const name = releaseStages(props.release)[i]?.name;
  return name ? `"${formatText(name)}"` : "an unknown step";
}

// Besides its own diagnostics, a stage's log holds the exceptions of the build and the interruptions of the runner
const kind = (e: Diagnostic): string => e.type;
const by = (user: string | null) => user ? ` by ${user}` : "";
const on = (date: string | Date | null) => date ? ` on ${formatDate(date)}` : "";

const WAITING_FOR_RUNNER = "Waiting for the release runner. If this does not change, contact the administrator. They should make sure the release runner is running.";

/** A request the release runner did not pick up yet, or that stops the running stage */
const pendingRequest = computed<Status | null>(() => {
  const r = props.release;
  const waiting = r.worker_id === null ? ` ${WAITING_FOR_RUNNER}` : "";
  const title = "Request pending";
  switch (r.requested_action) {
    case "run":
      if (r.state === "starting") return null; // described as starting
      return {variant: "info", icon: "fa-solid fa-spinner fa-spin", title, text: `Continuing the release was requested${by(r.requested_by)}.${waiting}`};
    case "skip":
      return {variant: "info", icon: "fa-solid fa-spinner fa-spin", title, text: `Skipping this step was requested${by(r.requested_by)}.${waiting}`};
    case "rerun":
      return {
        variant: "info", icon: "fa-solid fa-spinner fa-spin", title,
        text: r.worker_id === null
          ? `Running this step again was requested${by(r.requested_by)}.${waiting}`
          : `Running this step again was requested${by(r.requested_by)}. The step is stopped and then started again.`
      };
    default:
      return null;
  }
});

const status = computed<Status | null>(() => {
  const r = props.release;
  const result = stageResult.value?.result;

  if (result === "skipped") {
    return errors.value.length > 0 ? {
      variant: "warning", icon: "fa-solid fa-forward", title: "Skipped",
      text: `This step failed and was skipped. The release continued without its results.`,
      reasons: errors.value,
    } : {
      variant: "warning", icon: "fa-solid fa-forward", title: "Skipped",
      text: "This step was skipped. The release continued with the next step.",
    };
  }

  if (props.stage > current.value) {
    switch (r.state) {
      case "cancelled":
        return {
          variant: "secondary", icon: "fa-solid fa-ban", title: "Not run",
          text: `This step did not run because the release was cancelled${by(r.requested_by)} ` +
              (r.context?.current_stage == null ? "before it started." : `in step ${stageName(current.value)}.`),
        };
      case "errored":
        return {
          variant: "secondary", icon: "fa-solid fa-ban", title: "Not run",
          text: `This step did not run because the release stopped at the failed step ${stageName(current.value)}.`,
        };
      default:
        return {variant: "light", icon: "fa-regular fa-clock", title: "Not started", text: "This step has not started yet."};
    }
  }

  if (props.stage < current.value) {
    // Earlier stages completed (described by their views) or were skipped; a cancelled one is unexpected
    return result === "cancelled"
      ? {variant: "secondary", icon: "fa-regular fa-circle-xmark", title: "Cancelled", text: "This step was cancelled."}
      : null;
  }

  // The current stage
  switch (r.state) {
    case "starting": {
      const message = r.progress?.message;
      return {
        variant: "info", icon: "fa-solid fa-spinner fa-spin", title: "Starting",
        text: message ? `${message}.` : r.worker_id === null ? `The release has not started yet. ${WAITING_FOR_RUNNER}` : "The release is starting.",
      };
    }
    case "running":
      return pendingRequest.value;
    case "paused":
      return pendingRequest.value ?? {
        variant: "warning", icon: "fa-solid fa-user-clock", title: "Paused",
        text: "The release is paused. It waits in this step until it is confirmed to continue.",
      };
    case "errored":
      return pendingRequest.value ?? {
        variant: "danger", icon: "fa-solid fa-triangle-exclamation", title: "Failed",
        text: errors.value.length > 0
          ? "The release stopped because this step failed."
          : "The release stopped because of an error. No reason was recorded, the log of the release runner may contain more details.",
        reasons: errors.value,
        hint: errors.value.length > 0 && errors.value.every(e => kind(e) === "interrupted")
          ? "The step can be run again (\"Rerun\" at the bottom right) or the release restarted."
          : "Fix the cause and restart the release, or cancel it.",
      };
    case "cancelled":
      return {
        variant: "secondary", icon: "fa-regular fa-circle-xmark", title: "Cancelled",
        text: `The release was cancelled${by(r.requested_by)}${on(r.end)} ` +
            (r.context?.current_stage == null ? "before it started." : "during this step.") +
            (r.end === null && r.worker_id !== null ? " The step is being stopped." : ""),
      };
    default:
      return null;
  }
});

const isTechnical = (e: Diagnostic) => kind(e) === "exception" || kind(e) === "interrupted";
const technical = computed(() => (status.value?.reasons ?? []).filter(isTechnical));
const otherReasons = computed(() => (status.value?.reasons ?? []).filter(e => !isTechnical(e)));

function reasonText(e: Diagnostic): string {
  return typeof e.msg === "string" && e.msg ? e.msg : formatText(e.type ?? "error");
}
</script>

<template>
  <div v-if="status" :class="`alert-${status.variant}`" class="alert stage-status" role="status">
    <h5 class="mb-1">
      <i :class="status.icon" class="me-1"></i>
      {{ status.title }}
    </h5>
    <p class="mb-0">{{ status.text }}</p>

    <div v-for="(e, i) in technical" :key="i" class="mt-2">
      <strong>{{ kind(e) === 'interrupted' ? 'Interrupted' : 'Error' }}:</strong> {{ reasonText(e) }}
      <details v-if="e.traceback">
        <summary>Technical details</summary>
        <pre class="mb-0 mt-1">{{ e.traceback }}</pre>
      </details>
    </div>
    <p v-if="otherReasons.length" class="mt-2 mb-0">
      The step reported {{ otherReasons.length }} {{ pluralise("error", otherReasons) }}<template
        v-if="otherReasons.length === 1 && typeof otherReasons[0].msg === 'string'">: {{ otherReasons[0].msg }}</template><template
        v-else>, see below.</template>
    </p>
    <p v-if="status.hint" class="mt-2 mb-0">{{ status.hint }}</p>
  </div>
</template>

<style scoped>
.stage-status summary {
  cursor: pointer;
}

.stage-status pre {
  white-space: pre-wrap;
}
</style>
