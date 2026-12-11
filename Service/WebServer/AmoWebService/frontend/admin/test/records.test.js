import { fleetRows } from "../src/records.js";
import test from "node:test";
import assert from "node:assert/strict";
import {
  activeRequests,
  customers,
  matching,
  measurement,
  newest,
} from "../src/records.js";

const records = ["ONE_WAY", "RENT", "CARGO"].map((serviceType, i) => ({
  id: i + 1,
  serviceType,
  passengerName: "김민지",
  pickup: "S1",
  destination: i === 1 ? null : "S3",
  vehicleNo: i === 1 ? "PINKY-03" : null,
  status: ["COMPLETED", "ASSIGNED", "CANCELLED"][i],
  receivedAt: "2026-12-11T04:30:0" + i + "Z",
}));

test("history combines the independent service and name, vehicle or stop filters", () => {
  const translate = (key) => (key === "S3" ? "학교" : key);
  assert.deepEqual(matching(records, "RENT", "pinky-03", translate), [
    records[1],
  ]);
  assert.deepEqual(matching(records, "CARGO", " 김민지 ", translate), [
    records[2],
  ]);
  assert.deepEqual(matching(records, "", "학교", translate), [
    records[2],
    records[0],
  ]);
  assert.deepEqual(matching(records, "RENT", "학교", translate), []);
});

test("only open requests feed vehicle details", () => {
  assert.deepEqual(activeRequests(records), [records[1]]);
  assert.equal(measurement(0, " m/s", 2), "0.00 m/s");
  assert.equal(measurement(null, "%"), "—");
});

test("recent events are ordered without mutating the snapshot", () => {
  const events = [
    { id: 4, time: "2026-12-11T04:29:00Z" },
    { id: 5, time: "2026-12-11T04:29:00Z" },
  ];
  assert.deepEqual(
    newest(events).map((e) => e.id),
    [5, 4],
  );
  assert.equal(events[0].id, 4);
});

test("activity groups by name and never invents an account for missing names", () => {
  const rows = customers([...records, { ...records[2], passengerName: null }]);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].total, 3);
  assert.equal(rows[0].latest.id, 3);
  assert.deepEqual([...rows[0].services], ["CARGO", "RENT", "ONE_WAY"]);
});

test("cargo handoff replaces boarding text and retains the physical state", () => {
  const loaded = { vehicleNo: "PINKY-02", status: "WAIT_BOARDING" };
  const available = { vehicleNo: "PINKY-01", status: "IDLE" };
  const [cargo, idle] = fleetRows(
    [loaded, available],
    [{ vehicleNo: "PINKY-02", servicePhase: "WAIT_HANDOFF" }],
  );
  assert.equal(cargo.phase, "WAIT_HANDOFF");
  assert.equal(cargo.status, "WAIT_BOARDING");
  assert.equal(idle.phase, "IDLE");
});
