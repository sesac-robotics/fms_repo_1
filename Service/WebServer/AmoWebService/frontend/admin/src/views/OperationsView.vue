<script setup>
import { computed, ref } from "vue";
import { activeRequests, fleetRows, measurement, newest } from "../records";
import { t, timeOf } from "../i18n";
import ArrivalEstimate from "./ArrivalEstimate.vue";
import VisionReadings from "./VisionReadings.vue";
import OperationMap from "./OperationMap.vue";
import VehicleDetail from "./VehicleDetail.vue";
import RideLabel from "./RideLabel.vue";

const props = defineProps({ data: { type: Object, required: true } });
const picked = ref(null);
const highlighted = ref(null);
function inspect(id) {
  highlighted.value = id;
  picked.value = id;
}
const requests = computed(() => activeRequests(props.data.requests));
const fleet = computed(() => fleetRows(props.data.vehicles, requests.value));
const selected = computed(() => fleet.value.find((v) => v.id === picked.value));
const events = computed(() => newest(props.data.events).slice(0, 4));
</script>

<template>
  <div class="operation-grid">
    <OperationMap
      :vehicles="fleet"
      :selected-id="highlighted"
      @select="inspect"
    />
    <div class="stack">
      <section class="panel">
        <h2>{{ t("recentLogs") }}</h2>
        <p v-if="!events.length">{{ t("empty") }}</p>
        <div v-for="event in events" :key="event.id" class="line log">
          <small>{{ timeOf(event.time) }}</small>
          <strong>{{ t(event.type) }}</strong>
          <small>{{ event.vehicle ?? "—" }}</small>
        </div>
      </section>
      <section class="panel">
        <h2>{{ t("vehicles") }} · {{ fleet.length }}</h2>
        <p v-if="!fleet.length">{{ t("empty") }}</p>
        <button
          v-for="vehicle in fleet"
          :key="vehicle.id"
          class="vehicle"
          aria-haspopup="dialog"
          :class="{ chosen: vehicle.id === highlighted }"
          @click="inspect(vehicle.id)"
        >
          <strong>{{ vehicle.vehicleNo }}</strong>
          <span
            class="state"
            :class="{ warning: vehicle.connection !== 'CONNECTED' }"
          >
            {{
              t(
                vehicle.connection === "CONNECTED"
                  ? vehicle.phase
                  : vehicle.connection,
              )
            }}
          </span>
          <small>{{ measurement(vehicle.batteryPercent, "%") }} ›</small>
          <ArrivalEstimate :vehicle="vehicle" />
        </button>
      </section>
      <section class="panel">
        <h2>{{ t("requests") }}</h2>
        <p v-if="!requests.length">{{ t("empty") }}</p>
        <RideLabel v-for="ride in requests" :key="ride.id" :ride="ride" />
      </section>
    </div>
    <VehicleDetail
      v-if="selected"
      :vehicle="selected"
      :ride="selected.ride"
      :events="data.events"
      @close="picked = null"
    />
  </div>
  <VisionReadings v-if="data.vision?.length" :entries="data.vision" />
</template>
