<script setup>
import { ref, watch } from "vue";
import { dateTime, reviewText as label } from "../i18n";

const props = defineProps({
  runs: { type: Array, required: true },
  busy: Boolean,
});
defineEmits(["open", "clear"]);
const picked = ref("");
watch(
  () => props.runs,
  (rows) => {
    picked.value = rows[0]?.id ?? "";
  },
  { immediate: true },
);
</script>

<template>
  <div v-if="runs.length" class="actions">
    <label
      >{{ label("reviewHistory") }}
      <select v-model="picked" :disabled="busy">
        <option v-for="run in runs" :key="run.id" :value="run.id">
          {{ label(run.plan) }} · {{ dateTime(run.events.at(-1)?.time) }} ·
          {{ run.id.slice(0, 8) }}
        </option>
      </select>
    </label>
    <button :disabled="busy || !picked" @click="$emit('open', picked)">
      {{ label("reviewOpenRecord") }}
    </button>
    <button :disabled="busy" class="quiet" @click="$emit('clear')">
      {{ label("reviewResetHistory") }}
    </button>
  </div>
  <p v-else>{{ label("empty") }}</p>
</template>
<style scoped>
.actions {
  align-items: end;
}
label,
select {
  min-width: 0;
  max-width: 100%;
}
</style>
