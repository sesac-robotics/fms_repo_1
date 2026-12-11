import test from "node:test";
import assert from "node:assert/strict";
import { advanceRun, offeredSteps, prepareRun } from "../src/scenarioSteps.js";

const plan = {
  id: "TAXI_APPLY_FAILED",
  steps: ["CALL", "ROUTE_ACK", "ROUTE_FAILED"],
};
const run = {
  id: "exercise",
  plan: plan.id,
  nextStep: "ROUTE_FAILED",
  availableSteps: ["ROUTE_APPLIED", "ROUTE_FAILED"],
};

test("the server's recommended step comes first, and an ended review cannot advance", () => {
  assert.deepEqual(offeredSteps(run), ["ROUTE_FAILED", "ROUTE_APPLIED"]);
  assert.deepEqual(offeredSteps({ ...run, closed: true }), []);
  assert.deepEqual(offeredSteps({ ...run, completed: true }), []);
  assert.throws(
    () => advanceRun(run, "CALL", () => assert.fail()),
    /unavailable/,
  );
});

test("preparation stops before the selected step and never claims an Android observation", async () => {
  const sent = [];
  const post = async (path, body) => {
    sent.push([path, body]);
    const nextStep = plan.steps[sent.length - 1];
    return { ...run, nextStep, availableSteps: [nextStep] };
  };
  const result = await prepareRun(plan, run.id, "ROUTE_FAILED", post);
  assert.equal(result.nextStep, "ROUTE_FAILED");
  assert.deepEqual(sent, [
    ["/runs", { plan: plan.id, id: run.id }],
    ["/runs/exercise/steps/CALL", { manual: false }],
    ["/runs/exercise/steps/ROUTE_ACK", { manual: false }],
  ]);
});

test("invalid steps and conflicting responses never replay a different exercise", async () => {
  await assert.rejects(
    prepareRun(plan, run.id, "UNKNOWN", () => assert.fail()),
    /Unknown/,
  );
  let calls = 0;
  await assert.rejects(
    prepareRun(plan, run.id, "ROUTE_FAILED", async () => {
      calls++;
      return { ...run, id: "other" };
    }),
    /Unexpected/,
  );
  assert.equal(calls, 1);
});
