<script setup>
import { computed, ref } from "vue";
import { t, dateTime } from "../i18n";
import RideLabel from "./RideLabel.vue";
import RecordedRoute from "./RecordedRoute.vue";

const props = defineProps({
  rows: Array,
  data: Object,
  busy: Boolean,
  refreshKey: Number,
  review: Boolean,
});
const picked = ref(null);
const records = computed(() => {
  const recent = new Map(
    props.data.requests.map((ride) => [String(ride.id), ride]),
  );
  return props.rows.map((ride) => recent.get(String(ride.id)) ?? ride);
});
const selected = computed(
  () => records.value.find((r) => r.id === picked.value) ?? records.value[0],
);
</script>
<template>
  <div class="operation-grid">
    <section class="panel">
      <p v-if="!records.length">{{ t(busy ? "busy" : "empty") }}</p>
      <div v-else class="table-scroll">
        <table>
          <thead>
            <tr>
              <th
                v-for="key in ['time', 'service', 'name', 'route', 'status']"
                :key="key"
              >
                {{ t(key) }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="ride in records"
              :key="ride.id"
              :class="{ chosen: ride.id === selected.id }"
            >
              <td>
                <button
                  class="quiet"
                  :aria-pressed="ride.id === selected.id"
                  @click="picked = ride.id"
                >
                  <strong>#{{ ride.id }}</strong
                  ><small>{{ dateTime(ride.receivedAt) }}</small>
                </button>
              </td>
              <td>{{ t(ride.serviceType) }}</td>
              <td>{{ ride.passengerName ?? "—" }}</td>
              <td>
                {{ t(ride.pickup) }} →
                {{ t(ride.destination ?? "afterHandover") }}
              </td>
              <td>{{ t(ride.servicePhase || ride.status) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
    <section class="panel stack" v-if="selected">
      <h2>{{ t("tripRecord") }} · #{{ selected.id }}</h2>
      <RideLabel :ride="selected" />
      <RecordedRoute
        :ride="selected"
        :reports="data.events"
        :review="review"
        :refresh-key="refreshKey"
      />
    </section>
  </div>
</template>

<style scoped>
table {
  overflow-wrap: normal;
}
th,
td:nth-child(2) {
  white-space: nowrap;
}
td button.quiet {
  white-space: normal;
  text-align: start;
  min-width: 7.5rem;
}
td small {
  display: block;
  font-weight: 400;
}
</style>
