import { computed, onBeforeUnmount, ref, watch } from "vue";
import { api } from "./api";
import { advanceRun, prepareRun } from "./scenarioSteps";
import { reviewText } from "./i18n";

const root = "/admin/demo/scenarios";

/** Keep the mutable exercise separate from saved, inspect-only runs. */
export function useScenarioReview(refreshKey) {
  const plans = ref([]);
  const active = ref(null);
  const saved = ref(null);
  const history = ref(null);
  const busy = ref(false);
  const notice = ref("");
  const failed = ref("");
  const id = ref("");
  const startAt = ref("");
  const selected = computed(() => saved.value ?? active.value);
  const plan = computed(() => plans.value.find((item) => item.id === id.value));
  const controller = new AbortController();
  let uncertainStart;
  onBeforeUnmount(() => controller.abort());
  const get = (path) => api(root + path, { signal: controller.signal });
  const post = (path, body) =>
    api(root + path, { method: "POST", body, signal: controller.signal });

  async function perform(action) {
    if (busy.value || controller.signal.aborted) return;
    busy.value = true;
    failed.value = "";
    notice.value = "";
    try {
      await action();
    } catch (error) {
      if (!controller.signal.aborted)
        failed.value =
          error.status === 409 ? "exerciseConflict" : "reviewError";
    } finally {
      busy.value = false;
    }
  }

  async function load() {
    const data = await get("");
    plans.value = data.plans;
    active.value = data.latest;
    saved.value = null;
    if (!plan.value) id.value = data.latest?.plan ?? plans.value[0]?.id ?? "";
    if (history.value) history.value = (await get("/history")).runs;
    uncertainStart = undefined;
  }
  watch(refreshKey, () => perform(load), { immediate: true });
  watch(id, () => {
    startAt.value = "";
  });

  function start() {
    return perform(async () => {
      const key = id.value + "/" + startAt.value;
      if (uncertainStart?.key !== key)
        uncertainStart = { key, id: crypto.randomUUID() };
      active.value = await prepareRun(
        plan.value,
        uncertainStart.id,
        startAt.value,
        post,
      );
      uncertainStart = undefined;
      saved.value = null;
      history.value = null;
    });
  }

  function advance(step) {
    if (saved.value) return;
    return perform(async () => {
      active.value = await advanceRun(active.value, step, post);
      history.value = null;
    });
  }

  function close() {
    if (
      saved.value ||
      !active.value ||
      !window.confirm(reviewText("reviewCloseConfirm"))
    )
      return;
    return perform(async () => {
      active.value = await post(
        "/runs/" + encodeURIComponent(active.value.id) + "/reset",
        {},
      );
      history.value = null;
    });
  }

  function showHistory() {
    return perform(async () => {
      history.value = (await get("/history")).runs;
    });
  }

  function inspect(runId) {
    if (!history.value?.some((run) => run.id === runId)) return;
    return perform(async () => {
      saved.value = await get("/runs/" + encodeURIComponent(runId));
    });
  }

  function clear() {
    return perform(async () => {
      const { history: counts } = await get("");
      const summary =
        reviewText("reviewRun") +
        " · " +
        counts.runs +
        "\n" +
        reviewText("resetCount") +
        " · " +
        counts.steps;
      if (
        !counts.runs ||
        !window.confirm(reviewText("reviewResetConfirm") + "\n" + summary)
      )
        return;
      await post("/history/reset", { runs: counts.runs, steps: counts.steps });
      active.value = null;
      saved.value = null;
      history.value = [];
      notice.value = "reviewResetDone";
    });
  }

  return {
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
    reload: () => perform(load),
  };
}
