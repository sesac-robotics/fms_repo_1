<script setup>
import { computed } from "vue";
import { t } from "../i18n";
import { onBoard, projectTraces, viewWidth } from "../mapGeometry";
import MapSites from "./MapSites.vue";

const props = defineProps({
  vehicles: { type: Array, default: () => [] },
  segments: { type: Array, default: () => [] },
  title: String,
  selectedId: [String, Number],
});
defineEmits(["select"]);
const board = __AMODE_MAP__;
const artwork = __AMODE_OVERVIEW__;
const { width, height } = board;
const viewHeight = (viewWidth * height) / width;
const traces = computed(() => projectTraces(props.segments, board));
const markers = computed(() =>
  props.vehicles.flatMap((vehicle) => {
    const { xM, yM, positionAt, connection } = vehicle;
    if (!onBoard(vehicle, board)) return [];
    const age = Date.now() - Date.parse(positionAt);
    return [
      {
        ...vehicle,
        stale:
          connection !== "CONNECTED" || !Number.isFinite(age) || age > 3000,
        style: {
          left: (xM / width) * 100 + "%",
          top: (1 - yM / height) * 100 + "%",
        },
      },
    ];
  }),
);
</script>

<template>
  <section class="panel operation-map">
    <h2>{{ title || t("map") }}</h2>
    <div class="map" :style="{ aspectRatio: width / height }">
      <svg
        :viewBox="`0 0 ${viewWidth} ${viewHeight}`"
        role="img"
        :aria-label="title || t('map')"
      >
        <image :href="artwork" :width="viewWidth" :height="viewHeight" />
        <g
          v-for="(run, i) in traces"
          :key="i"
          stroke-linecap="round"
          stroke-linejoin="round"
          fill="none"
        >
          <polyline :points="run.join(' ')" stroke="white" stroke-width="13" />
          <polyline :points="run.join(' ')" stroke="#116acc" stroke-width="8" />
          <circle
            v-for="(p, n) in [run[0], run[run.length - 1]]"
            :key="n"
            :cx="p[0]"
            :cy="p[1]"
            r="10"
            stroke="white"
            stroke-width="3"
            :fill="n ? '#ef6d28' : '#127462'"
          />
        </g>
        <MapSites />
      </svg>
      <button
        v-for="marker in markers"
        :key="marker.id"
        class="map-marker"
        aria-haspopup="dialog"
        :aria-pressed="marker.id === selectedId"
        :class="{ stale: marker.stale, charging: marker.status === 'CHARGING' }"
        :aria-label="marker.vehicleNo"
        :title="
          marker.vehicleNo + ' · ' + t(marker.stale ? 'stale' : marker.phase)
        "
        :style="marker.style"
        @click="$emit('select', marker.id)"
      >
        {{ marker.vehicleNo.replace(/^PINKY-/, "") }}
      </button>
    </div>
    <slot />
    <p v-if="vehicles.length" class="muted">{{ t("mapNote") }}</p>
  </section>
</template>

<style scoped>
.map {
  width: 100%;
  border-radius: 0.85rem;
  background: #e7efe9;
  border-color: #d2dfd8;
  container-type: inline-size;
}
.map svg {
  border-radius: inherit;
}
.map-marker {
  width: 4.8%;
  min-width: 17px;
  font-size: clamp(0.56rem, 2.1cqw, 0.95rem);
  font-weight: 750;
  border-color: #fff;
  background: #125fb7;
  color: white;
  box-shadow: 0 2px 5px #0d3a504a;
}
.map-marker.charging {
  background: #007550;
  color: white;
}
.map-marker.stale {
  opacity: 0.7;
  border-style: dashed;
}
.map-marker:hover,
.map-marker:focus-visible,
.map-marker[aria-pressed="true"] {
  background: #ffe357;
  color: #15170c;
  border-color: #171806;
  box-shadow:
    0 0 0 3px #fff,
    0 0 0 4px #375164;
  z-index: 1;
}
</style>
