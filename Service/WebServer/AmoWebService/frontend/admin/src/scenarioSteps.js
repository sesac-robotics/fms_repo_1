/** Put the server's suggested action first. Closed or completed runs are read-only. */
export function offeredSteps(run) {
  if (!run?.nextStep || run.closed || run.completed) return [];
  const allowed = run.availableSteps ?? [run.nextStep];
  if (!allowed.includes(run.nextStep)) return [];
  return [run.nextStep, ...allowed.filter((step) => step !== run.nextStep)];
}

/** Exercise actions are simulated. They never submit passenger or vehicle reports. */
export function advanceRun(run, step, post) {
  if (!offeredSteps(run).includes(step)) throw new Error("Step is unavailable");
  return post(
    "/runs/" +
      encodeURIComponent(run.id) +
      "/steps/" +
      encodeURIComponent(step),
    { manual: false },
  );
}

/**
 * Prepare a new simulation up to, but excluding, a selected catalog step.
 * Verify each reply before issuing another request. An unexpected branch needs a refresh.
 */
export async function prepareRun(plan, id, target, post) {
  const end = target ? plan.steps.indexOf(target) : 0;
  if (end < 0) throw new Error("Unknown exercise step");
  let run = await post("/runs", { id, plan: plan.id });
  for (let index = 0; index <= end; index++) {
    if (
      run.id !== id ||
      run.plan !== plan.id ||
      run.nextStep !== plan.steps[index]
    )
      throw new Error("Unexpected exercise progress");
    if (index === end) return run;
    run = await advanceRun(run, run.nextStep, post);
  }
}
