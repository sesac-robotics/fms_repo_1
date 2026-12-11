# IF-04. Execute at most once in the assigned epoch, before the UTC deadline.
int64 command_id
int64 vehicle_id
int64 dispatch_id  # Zero for a command outside a ride.
string epoch
string type
string target_kind
string target_place_key  # Key in the agreed map version, never a pixel coordinate.
string wait_mode
int64 route_revision_id
int32 revision_no
string intersection_key
string drive_profile
string reason_code
builtin_interfaces/Time valid_until
