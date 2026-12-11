<script setup>
import { t } from "../i18n";
const groups = {
  map: __AMODE_MAP__.places.map(({ id }) => id),
  service: ["ONE_WAY", "RENT", "CARGO"],
  status: [
    "WAITING_DISPATCH",
    "ASSIGNED",
    "IN_PROGRESS",
    "COMPLETED",
    "CANCELLED",
  ],
  vehicles: [
    "IDLE",
    "CHARGING",
    "TO_PICKUP",
    "WAIT_BOARDING",
    "TO_DEST",
    "STOPPED_WAIT",
    "RETURN_WAIT",
    "TO_DEPOT",
    "TO_CARGO_DEPOT",
    "COUPLE_WAIT",
    "WAIT_HANDOFF",
    "IN_TRANSIT",
    "DELIVERING",
    "TO_DECOUPLE",
    "DECOUPLE_WAIT",
  ],
};
</script>
<template>
  <section v-for="(keys, heading) in groups" :key="heading" class="panel">
    <h2>{{ t(heading) }}</h2>
    <dl class="details">
      <template v-for="key in keys" :key="key">
        <dt>{{ key }}</dt>
        <dd>{{ t(key) }}</dd>
      </template>
    </dl>
  </section>
</template>
