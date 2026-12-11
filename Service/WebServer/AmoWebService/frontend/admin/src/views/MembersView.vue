<script setup>
import { computed } from "vue";
import { t, timeOf } from "../i18n";
import { customers } from "../records";
const props = defineProps({ requests: { type: Array, required: true } });
const rows = computed(() => customers(props.requests));
</script>
<template>
  <section class="panel stack">
    <p class="muted">{{ t("byName") }}</p>
    <p v-if="!rows.length">{{ t("empty") }}</p>
    <div v-else class="table-scroll">
      <table>
        <thead>
          <tr>
            <th
              v-for="key in ['name', 'count', 'service', 'lastTrip', 'route']"
              :key="key"
            >
              {{ t(key) }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="{ latest, total, services } in rows"
            :key="latest.passengerName"
          >
            <td>
              <strong>{{ latest.passengerName }}</strong>
            </td>
            <td>{{ total }}</td>
            <td>{{ [...services].map(t).join(" · ") }}</td>
            <td>{{ timeOf(latest.receivedAt) }}</td>
            <td>
              {{ t(latest.pickup) }} →
              {{ t(latest.destination ?? "afterHandover") }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
