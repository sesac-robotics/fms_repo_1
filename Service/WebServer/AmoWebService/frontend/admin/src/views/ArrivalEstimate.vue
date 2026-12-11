<script setup>
import { shallowRef, watch } from "vue";
import { liveArrival } from "../arrival";
import { t, timeOf } from "../i18n";

const props = defineProps({ vehicle: { type: Object, required: true } });
const arrival = shallowRef(null);

// A delayed network request must never keep an old arrival time on screen.
watch(
  () => props.vehicle,
  (vehicle, _, cleanup) => {
    let timer;
    function update() {
      const now = Date.now();
      arrival.value = liveArrival(vehicle, now);
      if (arrival.value)
        timer = setTimeout(update, arrival.value.nextUpdate - now);
    }
    update();
    cleanup(() => clearTimeout(timer));
  },
  { immediate: true },
);
</script>
<template>
  <small v-if="arrival" class="arrival" :title="t(arrival.target)">
    <span>{{ t("eta") }} · {{ t(arrival.place) }}</span>
    <time :datetime="new Date(arrival.at).toISOString()"
      >{{ timeOf(arrival.at) }} · {{ arrival.seconds
      }}{{ t("secondsUnit") }}</time
    >
  </small>
</template>
<style scoped>
.arrival {
  display: flex;
  flex: 1 0 100%;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.2rem 0.5rem;
  text-align: start;
  color: var(--text);
  font-weight: 550;
}
time {
  color: var(--accent);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
