import test from "node:test";
import assert from "node:assert/strict";
import { liveArrival } from "../src/arrival.js";

const at = Date.parse("2026-12-11T05:00:00Z");
function assigned(overrides = {}, vehicle = {}) {
  return {
    vehicleNo: "PINKY-01",
    connection: "CONNECTED",
    status: "TO_PICKUP",
    reportedState: "TO_PICKUP",
    speedMps: 0.09,
    ride: {
      vehicleNo: "PINKY-01",
      serviceType: "ONE_WAY",
      servicePhase: "TO_PICKUP",
      status: "ASSIGNED",
      pickup: "S1",
      destination: "S2",
      arrivalEtaS: 8,
      arrivalTarget: "PICKUP",
      arrivalReportedAt: new Date(at).toISOString(),
      ...overrides,
    },
    ...vehicle,
  };
}

test("the pickup clock stays fixed while the countdown ages, then expires without a new poll", () => {
  const car = assigned();
  assert.deepEqual(liveArrival(car, at + 1200), {
    place: "S1",
    target: "pickup",
    at: at + 8000,
    seconds: 7,
    nextUpdate: at + 2000,
  });
  assert.equal(liveArrival(car, at + 2999).seconds, 6);
  assert.equal(liveArrival(car, at + 3000), null);
  assert.equal(liveArrival(car, at - 1), null);
  assert.equal(liveArrival(assigned({ arrivalEtaS: 2 }), at + 2000), null);
});

test("taxi, rental and cargo arrivals refer to the actual destination leg", () => {
  for (const serviceType of ["ONE_WAY", "RENT", "CARGO"]) {
    const car = assigned(
      {
        serviceType,
        status: "IN_PROGRESS",
        servicePhase: serviceType === "CARGO" ? "IN_TRANSIT" : "TO_DEST",
        arrivalTarget: "DESTINATION",
      },
      { status: "TO_DEST", reportedState: "TO_DEST" },
    );
    assert.equal(liveArrival(car, at).place, "S2");
    car.ride.destination = null;
    assert.equal(liveArrival(car, at), null);
  }
});

test("no estimate survives link loss, a stop, reassignment, arrival, or terminal status", () => {
  for (const change of [
    { speedMps: 0 },
    { speedMps: null },
    { connection: "DISCONNECTED" },
    { stopReason: "INTERSECTION_WAIT" },
    { reportedState: "WAIT_BOARDING" },
    { needsOperator: true },
    { status: "IDLE" },
    { vehicleNo: "PINKY-02" },
  ])
    assert.equal(liveArrival(assigned({}, change), at), null);
  for (const change of [
    { status: "CANCELLED" },
    { status: "COMPLETED" },
    { servicePhase: "WAIT_BOARDING" },
    { arrivalTarget: "DESTINATION" },
    { arrivalReportedAt: "invalid" },
    { arrivalReportedAt: "2026-12-11T05:00:00" },
    { arrivalEtaS: 0 },
    { arrivalEtaS: 1.1 },
    { arrivalEtaS: undefined, pickupEtaS: 80 },
    { arrivalEtaS: "8" },
    { arrivalEtaS: Number.MAX_SAFE_INTEGER },
  ])
    assert.equal(liveArrival(assigned(change), at), null);
});
