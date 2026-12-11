# IF-10. Source UTC time must be later than the allocation.
string event_key
string place_key
int64 vehicle_id
string type  # OCCUPIED, CHARGE_STARTED, CHARGE_ENDED, CHARGE_ERROR, RELEASED.
builtin_interfaces/Time occurred_at
