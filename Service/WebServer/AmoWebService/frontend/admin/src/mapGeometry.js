/** Validate the shared export once at build time. Never substitute a local frame. */
export function readMap(metadata) {
  const { map_id: id, version, frame, places } = metadata;
  const [width, height] = frame?.board_m ?? [];
  if (
    !id ||
    !version ||
    !Array.isArray(places) ||
    ![width, height].every((value) => Number.isFinite(value) && value > 0) ||
    (frame.units && frame.units !== "m")
  )
    throw new Error("Invalid shared map metadata");
  const board = { id, version, width, height, places };
  if (
    places.some(
      ({ point }) => !onBoard({ xM: point?.[0], yM: point?.[1] }, board),
    )
  )
    throw new Error("Map place outside the shared frame");
  return board;
}

/** Check a metre sample against the inclusive boundaries of the shared course. */
export function onBoard(point, { width, height }) {
  return (
    Number.isFinite(point?.xM) &&
    Number.isFinite(point.yM) &&
    point.xM >= 0 &&
    point.xM <= width &&
    point.yM >= 0 &&
    point.yM <= height
  );
}

// One SVG coordinate space allows styles to keep their proportions as the board changes.
export const viewWidth = 1000;

/** Convert lower-left metre coordinates to a top-left point in the overview SVG. */
export function projectPoint([x, y], board) {
  const scale = viewWidth / board.width;
  return [x * scale, (board.height - y) * scale];
}

/** Label passenger stops and the depot only. The pin always stays at the reported point. */
export function overviewSites(board) {
  return board.places
    .filter(({ kind }) => kind === "stop" || kind === "depot")
    .map(({ id, kind, point }) => {
      const [x, y] = projectPoint(point, board);
      return { id, kind, x, y, labelY: point[1] > board.height / 2 ? -39 : 39 };
    });
}

/** Preserve gaps in telemetry and keep disjoint assignments on separate lines. */
export function projectTraces(segments, board) {
  const paths = [];
  for (const segment of segments) {
    let run;
    for (const point of segment) {
      if (!onBoard(point, board)) {
        run = null;
        continue;
      }
      if (!run) {
        run = [];
        paths.push(run);
      }
      run.push(projectPoint([point.xM, point.yM], board));
    }
  }
  return paths;
}
