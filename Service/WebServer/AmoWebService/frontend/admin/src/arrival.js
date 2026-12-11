/**
 * Read a live IF-03 estimate for one moving, assigned vehicle.
 * The server reports travel seconds at a UTC sample time. Return null at a stop,
 * when the sample is three seconds old, or when the estimate has elapsed.
 * nowMs and the returned clock values are Unix milliseconds.
 */
export function liveArrival(vehicle, nowMs) {
  const ride = vehicle?.ride;
  if (
    !ride ||
    !vehicle.vehicleNo ||
    ride.vehicleNo !== vehicle.vehicleNo ||
    vehicle.connection !== "CONNECTED" ||
    vehicle.stopReason ||
    vehicle.needsOperator ||
    !Number.isFinite(vehicle.speedMps) ||
    vehicle.speedMps <= 0
  )
    return null;
  const pickup = ride.arrivalTarget === "PICKUP";
  if (!pickup && ride.arrivalTarget !== "DESTINATION") return null;
  const state = pickup ? "TO_PICKUP" : "TO_DEST";
  const place = pickup ? ride.pickup : ride.destination;
  const phase = pickup
    ? "TO_PICKUP"
    : ride.serviceType === "CARGO"
      ? "IN_TRANSIT"
      : "TO_DEST";
  if (
    !place ||
    vehicle.status !== state ||
    vehicle.reportedState !== state ||
    ride.status !== (pickup ? "ASSIGNED" : "IN_PROGRESS") ||
    ride.servicePhase !== phase
  )
    return null;
  const { arrivalEtaS, arrivalReportedAt } = ride;
  if (
    !Number.isSafeInteger(arrivalEtaS) ||
    arrivalEtaS <= 0 ||
    typeof arrivalReportedAt !== "string" ||
    !/T.*(?:Z|\+00:00)$/.test(arrivalReportedAt)
  )
    return null;
  const sampled = Date.parse(arrivalReportedAt);
  const at = sampled + 1000 * arrivalEtaS;
  const age = nowMs - sampled;
  if (
    !Number.isFinite(age) ||
    age < 0 ||
    age >= 3000 ||
    at <= nowMs ||
    at > 8.64e15
  )
    return null;
  const seconds = Math.ceil((at - nowMs) / 1000);
  return {
    place,
    at,
    seconds,
    target: pickup ? "pickup" : "destination",
    nextUpdate: at - (seconds - 1) * 1000,
  };
}
