<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { api } from "../api";
import { newest } from "../records";
import { t } from "../i18n";
import { tripSegments, visibleSegments } from "../routeHistory";
import OperationMap from "./OperationMap.vue";
import EventTimeline from "./EventTimeline.vue";

const props = defineProps({
  ride: Object,
  reports: Array,
  review: Boolean,
  refreshKey: Number,
});
const detail = ref(null);
const loading = ref(false);
const error = ref(false);
const playing = ref(false);
const cursor = ref(0);
const segments = computed(() =>
  tripSegments(detail.value, props.ride.id, __AMODE_MAP__),
);
const count = computed(() =>
  segments.value.reduce((n, line) => n + line.length, 0),
);
const lines = computed(() => visibleSegments(segments.value, cursor.value));
const timeline = computed(() => {
  const events = new Map();
  for (const row of [...(detail.value?.events ?? []), ...props.reports]) {
    if (String(row.requestId) === String(props.ride.id))
      events.set(row.id, row);
  }
  return newest([...events.values()]);
});
let timer;
function pause() {
  clearInterval(timer);
  playing.value = false;
}
function rewind() {
  pause();
  cursor.value = 0;
}
function play() {
  if (playing.value) return pause();
  if (cursor.value >= count.value) cursor.value = 0;
  playing.value = true;
  timer = setInterval(() => {
    cursor.value = Math.min(
      count.value,
      cursor.value + Math.max(1, Math.ceil(count.value / 120)),
    );
    if (cursor.value >= count.value) pause();
  }, 80);
}
watch(
  [() => props.ride.id, () => props.refreshKey],
  ([id], _, cleanup) => {
    rewind();
    detail.value = null;
    error.value = false;
    loading.value = true;
    const request = new AbortController();
    let next;
    cleanup(() => {
      request.abort();
      clearTimeout(next);
    });

    async function load() {
      const active = !["COMPLETED", "CANCELLED"].includes(props.ride.status);
      try {
        const result = await api(
          "/operations/requests/" + encodeURIComponent(id) + "/route",
          { signal: request.signal },
        );
        if (request.signal.aborted) return;
        if (String(result.requestId) !== String(id))
          throw new Error("Wrong history record");
        detail.value = result;
        cursor.value = count.value;
        error.value = false;
      } catch {
        if (!request.signal.aborted) error.value = true;
      } finally {
        if (!request.signal.aborted) {
          loading.value = false;
          // Keep active trips current. Freeze a review once it is ready for playback.
          if (active && !(props.review && count.value > 1))
            next = setTimeout(load, 2500);
        }
      }
    }
    load();
  },
  { immediate: true },
);
onBeforeUnmount(pause);
</script>
<template>
  <div class="stack">
    <p v-if="loading" role="status">{{ t("routeLoading") }}</p>
    <p v-else-if="error" role="alert">{{ t("routeError") }}</p>
    <p v-else-if="!count" class="muted">{{ t("routeEmpty") }}</p>
    <OperationMap
      v-else
      :vehicles="[]"
      :segments="lines"
      :title="t('reviewHeading')"
    >
      <p class="muted">
        {{ t(detail.truncated ? "routePartial" : "routeRecordedNote") }}
      </p>
      <div v-if="review" class="stack">
        <label
          >{{ t("positionCount") }} · {{ cursor }} / {{ count }}
          <input
            type="range"
            min="0"
            :max="count"
            v-model.number="cursor"
            @input="pause"
          />
        </label>
        <div class="actions">
          <button class="primary" @click="play">
            {{ t(playing ? "replayPause" : "replayStart") }}
          </button>
          <button @click="rewind">{{ t("timelineReset") }}</button>
          <button :disabled="playing || cursor >= count" @click="cursor++">
            {{ t("next") }}
          </button>
        </div>
      </div>
    </OperationMap>
    <EventTimeline :events="timeline" :title="t('tripTimeline')" />
  </div>
</template>
