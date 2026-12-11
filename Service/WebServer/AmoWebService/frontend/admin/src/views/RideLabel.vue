<script setup>
import { t } from "../i18n";
import { measurement } from "../records";
defineProps({ ride: { type: Object, required: true } });
</script>

<template>
  <article class="ride">
    <div class="line">
      <strong
        >{{ t(ride.serviceType) }} · {{ ride.passengerName || "—" }}</strong
      >
      <span>{{ ride.vehicleNo || "—" }}</span>
    </div>
    <p>{{ t(ride.pickup) }} → {{ t(ride.destination ?? "afterHandover") }}</p>
    <strong>{{ t(ride.servicePhase || ride.status) }}</strong>
    <p v-if="ride.serviceType === 'RENT'">
      {{ t("duration") }} {{ measurement(ride.rentalDurationS, " s") }}
      <template v-if="ride.rentalRemainingS != null">
        · {{ t("remaining") }} {{ measurement(ride.rentalRemainingS, " s") }}
      </template>
    </p>
  </article>
</template>
