/** Recent IF-03 events are listed newest first, including equal-time event IDs. */
export function newest(items) {
  return [...items].sort(
    (a, b) =>
      Date.parse(b.time ?? b.receivedAt) - Date.parse(a.time ?? a.receivedAt) ||
      b.id - a.id,
  );
}

/** Find current assignments only. Never attach an old rider to an idle vehicle. */
export function activeRequests(requests) {
  return requests.filter(
    ({ status }) => !["COMPLETED", "CANCELLED"].includes(status),
  );
}

/** Filter the current snapshot using localized names and station labels. */
export function matching(requests, service, query, translate) {
  const needle = query.trim().toLowerCase();
  return newest(requests).filter(
    (ride) =>
      (!service || ride.serviceType === service) &&
      [
        ride.passengerName,
        ride.id,
        ride.vehicleNo,
        translate(ride.pickup),
        translate(ride.destination),
      ].some((value) =>
        String(value ?? "")
          .toLowerCase()
          .includes(needle),
      ),
  );
}

/** Show usage by display name without inferring account identities or permissions. */
export function customers(requests) {
  const groups = new Map();
  for (const ride of newest(requests)) {
    if (!ride.passengerName) continue;
    const group = groups.get(ride.passengerName) ?? {
      latest: ride,
      total: 0,
      services: new Set(),
    };
    group.total++;
    group.services.add(ride.serviceType);
    groups.set(ride.passengerName, group);
  }
  return [...groups.values()];
}

/** Format only reported finite values, preserving zero. */
export function measurement(value, unit, digits = 0) {
  return Number.isFinite(value) ? value.toFixed(digits) + unit : "—";
}

/** Present the assigned service step alongside the controller's physical state. */
export function fleetRows(vehicles, active) {
  return vehicles.map((vehicle) => {
    const ride = active.find((r) => r.vehicleNo === vehicle.vehicleNo);
    return { ...vehicle, ride, phase: ride?.servicePhase || vehicle.status };
  });
}
