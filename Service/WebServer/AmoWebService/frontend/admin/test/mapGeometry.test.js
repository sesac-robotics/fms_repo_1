import test from "node:test";
import assert from "node:assert/strict";
import { readMap, overviewSites, projectTraces } from "../src/mapGeometry.js";

const metadata = {
  map_id: "test-track",
  version: "test-revision",
  frame: { board_m: [4, 3], units: "m" },
  places: [
    { id: "FIRST", kind: "stop", point: [1, 2] },
    { id: "HOME", kind: "depot", point: [2, 1] },
    { id: "DOCK", kind: "cargo_load", point: [3, 2] },
    { id: "YARD", kind: "cargo_unload", point: [1, 1] },
  ],
};
const board = readMap(metadata);

test("the overview only names stops and depot, with shared positions on any board", () => {
  const sites = overviewSites(board);
  assert.deepEqual(
    sites.map(({ id, x, y }) => [id, x, y]),
    [
      ["FIRST", 250, 250],
      ["HOME", 500, 500],
    ],
  );
  const changed = readMap({ ...metadata, frame: { board_m: [8, 6] } });
  assert.equal(overviewSites(changed)[0].x, 125);
  assert.equal(overviewSites(changed)[0].y, 500);
});
test("invalid dimensions, units and places fail the map build", () => {
  for (const change of [
    { map_id: "" },
    { version: "" },
    { frame: { board_m: [0, 1] } },
    { frame: { board_m: [4, 3], units: "ft" } },
    { places: [{ id: "OUT", kind: "stop", point: [8, 8] }] },
  ])
    assert.throws(() => readMap({ ...metadata, ...change }));
});
test("route and exercise projection preserves gaps and assignment boundaries", () => {
  const top = { xM: 0, yM: 3 },
    bottom = { xM: 4, yM: 0 };
  assert.deepEqual(projectTraces([[top, null, bottom], [top]], board), [
    [[0, 0]],
    [[1000, 750]],
    [[0, 0]],
  ]);
  assert.deepEqual(projectTraces([[{ xM: 5, yM: 1 }]], board), []);
});
