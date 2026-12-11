"""Read-only FMS snapshot queries. Keep active assignments beyond recent history."""

VEHICLES = """
SELECT v.id, v.vehicle_no, v.dispatch_enabled, state.state_to, fms.details AS fms,
       t.battery_pct, t.x_m, t.y_m, t.yaw_rad, t.speed_mps, t.received_at,
       (fms.details->>'stateSince')::timestamptz AS state_since,
       greatest(t.received_at, (fms.details->>'lastReportAt')::timestamptz,
                report.received_at) AS last_report_at,
       bay.place_key, bay.reason_code, bay.status AS bay_status,
       bay.allocated_at, bay.entered_at,
       EXISTS (SELECT 1 FROM dispatches d
               WHERE d.vehicle_id = v.id AND d.status = 'ASSIGNED') AS busy
FROM vehicles v
LEFT JOIN LATERAL (
    SELECT state_to FROM operation_events
    WHERE vehicle_id = v.id AND state_scope = 'VEHICLE' ORDER BY id DESC LIMIT 1
) state ON TRUE
LEFT JOIN LATERAL (
    SELECT details FROM operation_events
    WHERE vehicle_id = v.id AND state_scope = 'FMS' ORDER BY id DESC LIMIT 1
) fms ON TRUE
LEFT JOIN LATERAL (
    SELECT battery_pct, x_m, y_m, yaw_rad, speed_mps, received_at
    FROM telemetry_samples
    WHERE vehicle_id = v.id AND source_epoch = fms.details->>'epoch'
    ORDER BY received_at DESC, id DESC LIMIT 1
) t ON TRUE
LEFT JOIN LATERAL (
    SELECT max(received_at) AS received_at FROM operation_events
    WHERE vehicle_id = v.id AND state_epoch = fms.details->>'epoch'
      AND state_scope IN ('VEHICLE', 'EVENT', 'RESULT') AND state_sequence IS NOT NULL
      AND result_code = 'APPLIED'
) report ON TRUE
LEFT JOIN LATERAL (
    SELECT p.place_key, u.reason_code, u.status, u.allocated_at, u.entered_at
    FROM facility_uses u JOIN places p ON p.id = u.place_id
    WHERE u.vehicle_id = v.id AND u.released_at IS NULL
    ORDER BY u.allocated_at DESC, u.id DESC LIMIT 1
) bay ON TRUE
ORDER BY v.vehicle_no
"""
VISIBLE = """
WITH visible AS (
    (SELECT id FROM service_requests ORDER BY received_at DESC, id DESC LIMIT %s)
    UNION SELECT request_id FROM dispatches WHERE status = 'ASSIGNED'
)
"""
REQUEST_SELECT = """
SELECT r.id, p.place_key AS pickup, CASE WHEN r.service_managed AND r.service_type = 'RENT'
       AND r.rental_remaining_s IS NULL THEN NULL ELSE d.place_key END AS destination,
       r.status,
       CASE WHEN r.status = 'IN_PROGRESS' AND r.rental_deadline IS NOT NULL
            THEN greatest(0, extract(epoch FROM r.rental_deadline - CURRENT_TIMESTAMP)::float8)
            ELSE r.rental_remaining_s END AS rental_remaining_s,
       coalesce(a.name, u.name) AS passenger_name, v.vehicle_no, r.service_type,
       r.received_at, r.rental_duration_s, active.id AS dispatch_id, active.assigned_at,
       extract(epoch FROM active.pickup_eta_at - active.assigned_at)::float8 AS pickup_eta_s
FROM service_requests r
LEFT JOIN users u ON u.id = r.user_id
LEFT JOIN amo_accounts a ON a.profile_user_id = r.user_id AND a.role = 'PASSENGER'
LEFT JOIN dispatches active ON active.request_id = r.id AND active.status = 'ASSIGNED'
LEFT JOIN vehicles v ON v.id = active.vehicle_id
JOIN places p ON p.id = r.pickup_place_id
LEFT JOIN places d ON d.id = r.destination_place_id
"""
REQUESTS = (
    VISIBLE
    + REQUEST_SELECT
    + """
JOIN visible ON r.id=visible.id
ORDER BY r.received_at DESC, r.id DESC
"""
)
EVENT_SELECT = """
SELECT e.id, e.received_at, e.event_type, v.vehicle_no,
       coalesce(e.request_id, d.request_id) AS request_id,
       coalesce(e.details->>'message', e.details->>'cause', e.result_code,
                e.cause_code, e.producer) AS detail
FROM operation_events e LEFT JOIN vehicles v ON v.id = e.vehicle_id
LEFT JOIN vehicle_commands c ON c.id = e.command_id AND c.vehicle_id = e.vehicle_id
LEFT JOIN dispatches d ON d.id = coalesce(e.dispatch_id, c.dispatch_id)
    AND d.vehicle_id = e.vehicle_id AND coalesce(e.result_code, 'APPLIED') = 'APPLIED'
WHERE e.state_scope IS DISTINCT FROM 'FMS'
"""
EVENTS = EVENT_SELECT + ' ORDER BY e.received_at DESC, e.id DESC LIMIT %s'
COMMAND_SELECT = """
SELECT c.id, v.vehicle_no, c.command_type, coalesce(c.params, '{}') AS params,
       c.status, c.outcome_code, c.issued_at, c.settled_at
FROM vehicle_commands c LEFT JOIN vehicles v ON v.id = c.vehicle_id
"""
COMMANDS = COMMAND_SELECT + ' ORDER BY c.id DESC LIMIT %s'
