import { onBoard } from "./mapGeometry.js";

/** Keep distinct assignments separate and refuse samples from another map or trip. */
export function tripSegments(detail, requestId, board) {
  if (
    !requestId ||
    String(detail?.requestId) !== String(requestId) ||
    detail.mapVersion !== board.version ||
    detail.frameId !== board.id
  )
    return [];
  const segments = detail.segments ?? [detail.points];
  if (!Array.isArray(segments)) return [];
  return segments.filter(
    (segment) =>
      Array.isArray(segment) &&
      segment.length >= 2 &&
      segment.every((point) => onBoard(point, board)),
  );
}

/** Reveal exactly the first count samples without connecting gaps in the recording. */
export function visibleSegments(segments, count) {
  const shown = [];
  let rest = count;
  for (const line of segments) {
    if (rest <= 0) break;
    shown.push(line.slice(0, rest));
    rest -= line.length;
  }
  return shown;
}
