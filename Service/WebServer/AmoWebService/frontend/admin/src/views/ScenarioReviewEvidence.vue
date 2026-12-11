<script setup>
import { computed, ref, watch } from "vue";
import { reviewText as label, dateTime } from "../i18n";

const props = defineProps({ events: { type: Array, required: true } });
const index = ref(0);
watch(
  () => props.events,
  (rows) => {
    index.value = rows.length - 1;
  },
  { immediate: true },
);
const record = computed(() => props.events[index.value]);
</script>
<template>
  <section class="panel stack">
    <label
      >{{ label("reviewEvidence") }}
      <select v-model.number="index">
        <option v-for="(event, i) in events" :key="i" :value="i">
          {{ i + 1 }} · {{ label(event.step) }}
        </option>
      </select>
    </label>
    <template v-if="record">
      <small>{{ dateTime(record.time) }}</small>
      <strong>{{ label("expected") }}</strong>
      <p lang="en">{{ record.expected }}</p>
      <strong>{{ label("result") }}</strong>
      <p lang="en">{{ record.result }}</p>
    </template>
  </section>
</template>
<style scoped>
label,
select {
  min-width: 0;
  max-width: 100%;
}
</style>
