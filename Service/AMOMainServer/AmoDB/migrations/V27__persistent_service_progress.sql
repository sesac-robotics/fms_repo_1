-- Nullable progress preserves pre-existing requests. An older rental or cargo
-- booking without controller state remains history, never an implicit dispatch.
ALTER TABLE public.service_requests
    ADD COLUMN rental_deadline timestamptz,
    ADD COLUMN rental_remaining_s double precision CHECK (rental_remaining_s >= 0),
    ADD COLUMN rental_return_requested boolean NOT NULL DEFAULT false,
    ADD COLUMN cargo_step text,
    ADD COLUMN cargo_cart_ref text,
    ADD COLUMN cargo_arrival_command_id bigint,
    ADD COLUMN cargo_evidence_from timestamptz,
    ADD COLUMN service_managed boolean NOT NULL DEFAULT false;

COMMENT ON COLUMN public.service_requests.rental_deadline IS
    'UTC expiry of a live rental. Null before handover and after return.';
COMMENT ON COLUMN public.service_requests.rental_remaining_s IS
    'Seconds at handover, simulated time tick or return. Live countdown uses rental_deadline.';
COMMENT ON COLUMN public.service_requests.cargo_step IS
    'Next required cargo observation. Null for a completed job.';
COMMENT ON COLUMN public.service_requests.cargo_arrival_command_id IS
    'Last accepted arrival at a cargo stop. Evidence must match this drive.';
