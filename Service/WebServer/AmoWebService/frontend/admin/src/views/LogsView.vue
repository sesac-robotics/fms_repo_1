<script setup>
import { computed, ref } from "vue";
import { dateTime, t } from "../i18n";
import ArchiveBrowser from "./ArchiveBrowser.vue";
import TestResults from "./TestResults.vue";
import VisionReadings from "./VisionReadings.vue";

const props = defineProps({
  data: Object,
  admin: Boolean,
  tests: Boolean,
  refreshKey: Number,
});
const selected = ref("events");
const resource = computed(() =>
  props.tests ? "test-history" : selected.value,
);
const tabs = computed(() =>
  props.admin ? ["events", "commands", "audit"] : ["events", "commands"],
);
const columns = {
  "test-history": ["recorded", "name", "result", "latency"],
  events: ["time", "vehicle", "event", "detail"],
  commands: ["time", "vehicle", "action", "target", "outcome"],
  audit: ["time", "actor", "member", "action"],
};
function values(row) {
  switch (resource.value) {
    case "test-history":
      return [
        dateTime(row.recordedAt),
        t(row.name),
        row.passed + " / " + row.total,
        row.latencyMs == null ? "—" : row.latencyMs + " ms",
      ];
    case "commands":
      return [
        dateTime(row.issuedAt),
        row.vehicle,
        t(row.type),
        t(row.target),
        [row.status, row.outcome].filter(Boolean).map(t).join(" · "),
      ];
    case "audit":
      return [dateTime(row.time), row.actor, row.member, t(row.action)];
    default:
      return [dateTime(row.time), row.vehicle, t(row.type), t(row.detail)];
  }
}
</script>
<template>
  <TestResults
    v-if="tests"
    :results="data.tests ?? []"
    :events="data.events.slice(0, 4)"
  />
  <div v-else class="actions">
    <button
      v-for="key in tabs"
      :key="key"
      :class="{ primary: key === resource }"
      :aria-pressed="key === resource"
      @click="selected = key"
    >
      {{ t(key) }}
    </button>
  </div>
  <ArchiveBrowser
    :key="resource"
    :resource="resource"
    :newest-id="data[resource]?.[0]?.id"
    :refresh-key="refreshKey"
    v-slot="{ rows, busy }"
  >
    <section class="panel">
      <p v-if="!rows.length">{{ t(busy ? "busy" : "empty") }}</p>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr>
              <th v-for="column in columns[resource]" :key="column">
                {{ t(column) }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id">
              <td v-for="(value, index) in values(row)" :key="index">
                {{ value ?? "—" }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </ArchiveBrowser>
  <VisionReadings
    v-if="!tests && resource === 'events'"
    :entries="data.vision"
  />
</template>
