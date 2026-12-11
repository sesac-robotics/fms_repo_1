# IF-05. One observed event, with a stable key for retries in this epoch.
string event_key
int64 vehicle_id
int64 dispatch_id
int64 command_id  # Required for ARRIVED and DEPARTED. Zero for independent facts.
string epoch
uint64 seq
string type
string state_from
string state_to
int32 revision_no
string place_key  # Required on arrival.
string intersection_key
string stop_reason "NONE"
builtin_interfaces/Time occurred_at  # Source UTC time.
