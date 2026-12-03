# Validation

The recording and lap statistics were produced from a fresh, closed-loop MuJoCo run on 2026-12-03. The experiment uses four simulator-local ROS 2 nodes for the sensor bridge, camera and wheel localization, route tracking, and map UI. The control loop consumes a fused pose on each paired camera and wheel timestamp. It uses the registered atlas to initialize from the camera and aligns subsequent ground paint observations with the map.

## Regenerate a live lap

Use the existing AMoDE Vision development workspace with its final-map MuJoCo scene assets and ROS 2 Jazzy. The two source snapshots under `source/mujoco_lap_patch_sources.zip` are relative to `amode_vision_sim`. Set the repository variable to the FMS checkout if using its packaged atlas.

```sh
source /opt/ros/jazzy/setup.bash
ROS_DOMAIN_ID=147 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  QT_QPA_PLATFORM=offscreen MUJOCO_GL=egl \
  /usr/bin/python3 amode_vision_sim/scripts/run_visual_goal_navigation.py \
  --domain 147 --outer-lap \
  --atlas "$FMS_CHECKOUT/experiments/vision_self_position/fixtures/atlas/course.yaml" \
  --out amode_vision_sim/outputs/visual_localization_outer_lap_rerun
```

The simulation starts on the north straight and issues one map click at that point. The lap planner uses the outer route and the tracker continues through the loop without intermediate goals. Pose truth is read after the controller makes each decision. The acceptance checks cover four corners, a heading change within 5° of a full clockwise revolution, stopping within 3 cm of the start, and zero sampled footprint violations.

## Evidence files

- `results/summary.json` and `results/observations.jsonl` describe the live lap. `results/whole_course_routes.yaml` contains the geometry it used.
- `results/tracking_summary.json` and `results/tracking_frames.jsonl` describe the separate, prerecorded 1,261-frame replay. `results/cold_start_summary.json` and `results/cold_start_samples.jsonl` describe the 74 stationary queries. These reference results were generated with OpenCV 5.1.0, SciPy 1.16.3, and NumPy 2.5.4.
- The included camera calibration and left/straight/right combinations are specific to the rendered map and camera. The lap report describes simulation performance.

The Dockerfile built from the checked-in fixtures reproduced all four replay result files byte for byte with networking disabled at runtime. FFmpeg decoded all 999 frames of the H.264 lap video at 1216 × 620 and 12 FPS. The six existing route planning tests passed in the AMoDE Vision workspace.
