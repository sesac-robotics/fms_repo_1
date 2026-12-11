# IF-05. Pose in the agreed map frame, yaw counterclockwise from +x.
int64 vehicle_id
int64 dispatch_id
string epoch
uint64 seq
string state
string stop_reason "NONE"
float64 x_m
float64 y_m
float64 yaw_rad
float64 speed_mps
float64 battery_pct  # 0..100 percent, not volts.
builtin_interfaces/Time observed_at  # Source UTC time.
