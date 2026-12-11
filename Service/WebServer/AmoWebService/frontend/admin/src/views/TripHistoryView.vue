<script setup>
import { ref } from "vue";
import ScenarioReview from "./ScenarioReview.vue";
import ArchiveBrowser from "./ArchiveBrowser.vue";
import TripTable from "./TripTable.vue";
import { t, reviewText } from "../i18n";

defineProps({ data: Object, refreshKey: Number, review: Boolean });
const exercise = ref(false);
</script>
<template>
  <div class="actions" v-if="review">
    <button
      v-for="mode in [false, true]"
      :key="String(mode)"
      :aria-pressed="exercise === mode"
      :class="{ primary: exercise === mode }"
      @click="exercise = mode"
    >
      {{ reviewText(mode ? "exercise" : "observedTrips") }}
    </button>
  </div>
  <ScenarioReview v-if="review && exercise" :refresh-key="refreshKey" />
  <template v-else>
    <p v-if="review" class="muted">{{ t("reviewHelp") }}</p>
    <ArchiveBrowser
      resource="requests"
      :newest-id="review ? undefined : data.requests[0]?.id"
      :refresh-key="refreshKey"
      v-slot="{ rows, busy }"
    >
      <TripTable
        :rows="rows"
        :data="data"
        :busy="busy"
        :refresh-key="refreshKey"
        :review="review"
      />
    </ArchiveBrowser>
  </template>
</template>
