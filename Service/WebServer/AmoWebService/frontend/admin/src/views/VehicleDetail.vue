<script setup>
import { computed, onMounted, ref } from "vue";
import { t, timeOf } from "../i18n";
import { measurement, newest } from "../records";
import ArrivalEstimate from "./ArrivalEstimate.vue";
import EventTimeline from "./EventTimeline.vue";
import RideLabel from "./RideLabel.vue";

const props = defineProps({
  vehicle: { type: Object, required: true },
  events: { type: Array, required: true },
  ride: Object,
});
defineEmits(["close"]);
const dialog = ref(null);
const recent = computed(() =>
  newest(
    props.events.filter((e) => e.vehicle === props.vehicle.vehicleNo),
  ).slice(0, 4),
);
onMounted(() => dialog.value.showModal());
</script>

<template>
  <dialog ref="dialog" @close="$emit('close')" aria-labelledby="vehicle-title">
    <form method="dialog" class="line">
      <h2 id="vehicle-title">
        {{ vehicle.vehicleNo }} · {{ t(vehicle.phase) }}
      </h2>
      <button>{{ t("done") }}</button>
    </form>
    <RideLabel v-if="ride" :ride="ride" />
    <ArrivalEstimate :vehicle="vehicle" />
    <p v-if="vehicle.needsOperator" class="state warning">
      {{ t("operator") }}
    </p>
    <p v-if="vehicle.stopReason">
      {{ t("stopReason") }} ·
      {{
        t(
          vehicle.stopReason === "OPERATOR"
            ? "operatorStop"
            : vehicle.stopReason,
        )
      }}
    </p>
    <dl class="details">
      <dt>{{ t("connection") }}</dt>
      <dd>{{ t(vehicle.connection) }}</dd>
      <dt>{{ t("reported") }}</dt>
      <dd>{{ timeOf(vehicle.lastReportAt) }}</dd>
      <dt>{{ t("battery") }}</dt>
      <dd>
        {{ measurement(vehicle.batteryPercent, "%", 1) }} ·
        {{ measurement(vehicle.batteryVoltageV, " V", 2) }}
      </dd>
      <dt>{{ t("bay") }}</dt>
      <dd>
        {{ vehicle.bay?.place ?? "—" }} {{ t(vehicle.bay?.status ?? "") }}
      </dd>
      <dt>{{ t("position") }}</dt>
      <dd>
        {{ measurement(vehicle.xM, " m", 3) }},
        {{ measurement(vehicle.yM, " m", 3) }}
      </dd>
      <dt>{{ t("reportedSpeed") }}</dt>
      <dd>{{ measurement(vehicle.speedMps, " m/s", 3) }}</dd>
      <dt>{{ t("reportedYaw") }}</dt>
      <dd>{{ measurement(vehicle.yawRad, " rad", 3) }}</dd>
    </dl>
    <details>
      <summary>{{ t("moreDetails") }}</summary>
      <dl class="details">
        <template v-if="ride">
          <dt>{{ t("assignmentId") }}</dt>
          <dd>#{{ ride.id }} · {{ ride.dispatchId ?? "—" }}</dd>
          <dt>{{ t("allocated") }}</dt>
          <dd>{{ timeOf(ride.assignedAt) }}</dd>
        </template>
        <dt>{{ t("dispatch") }}</dt>
        <dd>
          {{
            vehicle.dispatchEnabled == null
              ? "—"
              : t(vehicle.dispatchEnabled ? "enabled" : "disabled")
          }}
        </dd>
        <dt>{{ t("physical") }}</dt>
        <dd>{{ t(vehicle.reportedState) }}</dd>
        <dt>{{ t("stateSince") }}</dt>
        <dd>{{ t(vehicle.status) }} · {{ timeOf(vehicle.stateSince) }}</dd>
        <dt>{{ t("sampled") }}</dt>
        <dd>{{ timeOf(vehicle.positionAt) }}</dd>
        <template v-if="vehicle.bay">
          <dt>{{ t("dockAt") }}</dt>
          <dd>{{ timeOf(vehicle.bay.enteredAt) }}</dd>
        </template>
      </dl>
    </details>
    <EventTimeline :events="recent" :title="t('recentLogs')" />
  </dialog>
</template>
