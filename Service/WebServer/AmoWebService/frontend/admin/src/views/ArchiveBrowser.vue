<script setup>
import { onBeforeUnmount, reactive, ref, watch } from "vue";
import { api } from "../api";
import { t } from "../i18n";

const props = defineProps({
  resource: { type: String, required: true },
  refreshKey: Number,
  newestId: [Number, String],
});
const limit = 50;
const filters = reactive({ q: "", serviceType: "", from: "", until: "" });
const rows = ref([]);
const matching = ref(0);
const offset = ref(0);
const busy = ref(false);
const error = ref("");
let current;
let timer;

function cancel() {
  clearTimeout(timer);
  current?.abort();
  current = null;
}
async function read(target = 0) {
  cancel();
  const params = new URLSearchParams({
    q: filters.q.trim(),
    limit,
    offset: target,
  });
  if (filters.serviceType) params.set("serviceType", filters.serviceType);
  for (const key of ["from", "until"]) {
    if (filters[key]) params.set(key, filters[key] + "T00:00:00Z");
  }
  const request = new AbortController();
  current = request;
  error.value = "";
  busy.value = true;
  try {
    const result = await api("/operations/" + props.resource + "?" + params, {
      signal: request.signal,
    });
    if (current !== request) return;
    rows.value = result.rows;
    matching.value = result.matching;
    offset.value = target;
  } catch (failure) {
    if (current !== request) return;
    error.value = failure.status === 403 ? "denied" : "error";
    rows.value = [];
    matching.value = 0;
  } finally {
    if (current === request) busy.value = false;
  }
}
watch(
  () => props.refreshKey,
  () => read(offset.value),
  { immediate: true },
);
watch(
  () => props.newestId,
  () => {
    if (
      !busy.value &&
      offset.value === 0 &&
      !Object.values(filters).some(Boolean)
    )
      read();
  },
);
watch(
  () => filters.serviceType,
  () => read(),
);
watch(
  () => filters.q,
  () => {
    cancel();
    timer = setTimeout(() => read(), 250);
  },
);
function clear() {
  Object.assign(filters, { q: "", serviceType: "", from: "", until: "" });
  read();
}
onBeforeUnmount(cancel);
</script>

<template>
  <section class="panel stack" :aria-busy="busy">
    <form class="actions" @submit.prevent="read()">
      <label v-if="resource === 'requests'"
        >{{ t("service") }}
        <select v-model="filters.serviceType">
          <option value="">{{ t("all") }}</option>
          <option
            v-for="key in ['ONE_WAY', 'RENT', 'CARGO']"
            :value="key"
            :key="key"
          >
            {{ t(key) }}
          </option>
        </select>
      </label>
      <label
        >{{ t("historySearch")
        }}<input v-model="filters.q" type="search" maxlength="100"
      /></label>
      <label
        >{{ t("fromUtc") }}<input v-model="filters.from" type="date"
      /></label>
      <label
        >{{ t("untilUtc") }}<input v-model="filters.until" type="date"
      /></label>
      <button class="primary" :disabled="busy">{{ t("search") }}</button>
      <button type="button" @click="clear">{{ t("clearSearch") }}</button>
    </form>
    <p v-if="error" role="alert">{{ t(error) }}</p>
    <div v-else class="line">
      <small role="status">{{ t("matchingRows") }} · {{ matching }}</small>
      <div v-if="offset || matching > limit" class="actions">
        <button
          :disabled="busy || !offset"
          @click="read(Math.max(0, offset - limit))"
        >
          {{ t("previousPage") }}
        </button>
        <small>{{ t("page") }} {{ 1 + offset / limit }}</small>
        <button
          :disabled="busy || offset + limit >= matching"
          @click="read(offset + limit)"
        >
          {{ t("next") }}
        </button>
      </div>
    </div>
  </section>
  <slot :rows="rows" :busy="busy" />
</template>
