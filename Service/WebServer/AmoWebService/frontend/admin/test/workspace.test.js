import test from "node:test";
import assert from "node:assert/strict";
import { navigation } from "../src/navigation.js";
import { tripSegments, visibleSegments } from "../src/routeHistory.js";

test("menu labels and visibility cannot grant roles or lock staff out of settings", () => {
  const menus = [
    { key: "overview", visible: false },
    { key: "trips", labelEn: "All journeys", position: 0 },
    { key: "settings", visible: false },
    { key: "menu", visible: false },
    { key: "members", visible: true },
  ];
  const visible = (role, demo = false) =>
    navigation({ role, demo }, menus, "en", (k) => k).map((row) => row.label);
  assert.deepEqual(visible("OPERATOR", true), [
    "All journeys",
    "customers",
    "logs",
    "tests",
    "codes",
    "settings",
  ]);
  assert.ok(visible("ADMIN").includes("menu"));
  assert.ok(visible("ADMIN").includes("members"));
  assert.ok(!visible("ADMIN").includes("scenarioReview"));
  assert.ok(visible("ADMIN", true).includes("scenarioReview"));
});

test("trip playback preserves assignment boundaries and requires matching frame, version and request", () => {
  const board = { id: "new-campus", version: "rev-2", width: 4, height: 3 };
  const read = (row, id) => tripSegments(row, id, board);
  const segment = [
    { xM: 0, yM: 3 },
    { xM: 4, yM: 0 },
  ];
  const detail = {
    requestId: 8,
    mapVersion: board.version,
    frameId: board.id,
    segments: [segment, segment],
  };
  assert.deepEqual(read(detail, 8), detail.segments);
  assert.deepEqual(read(detail, 9), []);
  assert.deepEqual(read({ ...detail, frameId: "other" }, 8), []);
  assert.deepEqual(read({ ...detail, mapVersion: "old" }, 8), []);
  const bad = [segment[0], { xM: 4.01, yM: 0 }];
  assert.deepEqual(read({ ...detail, segments: [bad, segment] }, 8), [segment]);
  assert.deepEqual(visibleSegments(detail.segments, 3), [
    segment,
    [segment[0]],
  ]);
  assert.deepEqual(visibleSegments(detail.segments, 0), []);
});
