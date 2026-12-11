<script setup>
import { computed } from "vue";
import { useScenarioReview } from "../scenarioReview";
import { offeredSteps } from "../scenarioSteps";
import { reviewText as label, t } from "../i18n";
import OperationMap from "./OperationMap.vue";
import ScenarioReviewEvidence from "./ScenarioReviewEvidence.vue";
import ScenarioReviewHistory from "./ScenarioReviewHistory.vue";

const props = defineProps({ refreshKey: Number });
const {
  plans,
  selected,
  plan,
  id,
  startAt,
  saved,
  history,
  busy,
  notice,
  failed,
  start,
  advance,
  close,
  showHistory,
  inspect,
  clear,
  reload,
} = useScenarioReview(() => props.refreshKey);
const choices = computed(() =>
  saved.value ? [] : offeredSteps(selected.value),
);
</script>

<template>
  <p class="muted">{{ label("exerciseHint") }}</p>
  <section class="panel stack" :aria-busy="busy">
    <div class="actions">
      <label
        >{{ label("reviewPlan") }}
        <select v-model="id" :disabled="busy">
          <option v-for="item in plans" :key="item.id" :value="item.id">
            {{ label(item.id) }}
          </option>
        </select>
      </label>
      <label
        >{{ label("exerciseStep") }}
        <select v-model="startAt" :disabled="busy || !plan">
          <option value="">{{ label("startFromBeginning") }}</option>
          <option v-for="step in plan?.steps" :key="step" :value="step">
            {{ label(step) }}
          </option>
        </select>
      </label>
      <button
        :disabled="busy || !plan"
        :class="{ primary: !selected }"
        @click="start"
      >
        {{ label(startAt ? "reviewPrepare" : "reviewStart") }}
      </button>
      <button :disabled="busy" @click="showHistory">
        {{ label("reviewHistory") }}
      </button>
    </div>
    <p v-if="failed" role="alert">
      {{ label(failed) }}
      <button :disabled="busy" @click="reload">{{ t("refresh") }}</button>
    </p>
    <p v-if="busy || notice" role="status">
      {{ label(busy ? "busy" : notice) }}
    </p>
    <ScenarioReviewHistory
      v-if="history"
      :runs="history"
      :busy="busy"
      @open="inspect"
      @clear="clear"
    />
  </section>
  <div class="operation-grid exercise-grid">
    <OperationMap
      :title="label('exerciseMap')"
      :segments="selected ? [[selected]] : []"
    >
      <p v-if="selected" class="muted">
        {{ selected.vehicleNo }} · {{ label("effectiveDestination") }} ·
        {{ t(selected.destination) }}
      </p>
    </OperationMap>
    <div class="stack">
      <section class="panel stack">
        <p v-if="!selected">{{ label("noRecord") }}</p>
        <template v-else>
          <div class="line">
            <strong>{{ label(saved ? "savedOnly" : "runActive") }}</strong>
            <span
              class="state"
              :class="{
                warning: ['STOPPED', 'FAILED', 'AWAITING_APPROVAL'].includes(
                  selected.status,
                ),
              }"
              >{{
                label(
                  selected.completed
                    ? "COMPLETED"
                    : selected.closed
                      ? "closed"
                      : selected.status,
                )
              }}</span
            >
          </div>
          <h2>{{ label(selected.plan) }}</h2>
          <p>{{ label("progress") }} · {{ selected.events.length }}</p>
          <button v-if="saved" :disabled="busy" @click="saved = null">
            {{ label("runActive") }}
          </button>
          <template v-else-if="choices.length">
            <strong>{{ label("advance") }}</strong>
            <button
              v-for="(step, index) in choices"
              :key="step"
              :disabled="busy || Boolean(failed)"
              :class="{ primary: index === 0 }"
              @click="advance(step)"
            >
              {{ label(step) }}
            </button>
            <button :disabled="busy" class="quiet" @click="close">
              {{ label("reviewCloseCurrent") }}
            </button>
          </template>
        </template>
      </section>
      <ScenarioReviewEvidence
        v-if="selected?.events?.length"
        :events="selected.events"
      />
    </div>
  </div>
</template>
<style scoped>
.actions {
  align-items: end;
}
select {
  max-width: 100%;
  min-width: 0;
}
label {
  min-width: 0;
}
@media (min-width: 1091px) {
  .exercise-grid {
    grid-template-columns: minmax(0, 1fr) minmax(22rem, 1fr);
  }
}
</style>
