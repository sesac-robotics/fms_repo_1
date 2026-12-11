# IF-05. Acknowledgment or final result, never proof of arrival.
int64 command_id
int64 vehicle_id
string epoch
uint64 seq
string result  # ACCEPTED, REJECTED, COMPLETED or FAILED.
int32 applied_revision_no -1
string reason_code
builtin_interfaces/Time stamp  # Source UTC time.
