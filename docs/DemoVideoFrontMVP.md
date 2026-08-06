# Demo Video Front MVP

This workflow produces the current front-half demo footage from the existing
`all.usdc` runtime. It deliberately does not implement path planning or the
later road/parcel/building-generation sequence.

## Included footage

1. A five-second high-to-low city establishing shot.
2. A five-second Go2 onboard RGB shot with the current people, traffic, and
   static public-space placements enabled.
3. A six-second full-screen `RGB` → `DEPTH` → `SURFACE NORMAL` sequence from
   the same synchronized camera frames.

All final clips are H.264 MP4, 1280×720, 25 FPS, without Isaac editor UI.
The two formal takes keep RTX LiDAR capture off by default; this avoids paying
its render cost when the video only needs RGB, depth, and surface normals.
LiDAR remains part of the same rig and is enabled by the sensor-check mode.

## Preflight

```bash
scripts/run_demo_video_front.sh --check-only
```

The command checks the scene, placement plan, dynamic routes, Go2 policy/USD,
Isaac People assets, and the local vehicle asset without starting Isaac Sim.

## Record the two source takes

```bash
scripts/run_demo_video_front.sh --record-establishing-shot
scripts/run_demo_video_front.sh --record-robot-shot
```

The establishing mode runs scene-only but keeps pedestrians and traffic. The
robot mode loads Go2 and writes synchronized `rgb/`, `depth/`, and `normal/`
PNG sequences plus a `manifest.json` containing timestamps and camera poses.

The shorter sensor smoke mode also records native RTX LiDAR returns. Each
capture index contains synchronized `rgb/`, `depth/`, `normal/`, and `lidar/`
files; LiDAR is stored as compressed `.npz` arrays in both sensor and world
coordinates. It is collected in the background while `multimodal_view` remains
the active viewport camera:

```bash
scripts/run_demo_video_front.sh --record-sensor-check
```

For a one-frame full-runtime integration check before a long recording:

```bash
SENSOR_RECORD_OUTPUT_DIR=outputs/demo_video/full_runtime_check \
SENSOR_RECORD_FPS=1 \
SENSOR_RECORD_MAX_FRAMES=1 \
scripts/run_demo_video_front.sh --record-sensor-check
```

A successful run writes `manifest.json` with `complete: true`, matching camera
and LiDAR timestamps, and a non-zero LiDAR `point_counts` entry.

For a fast functional check without the memory cost of `all.usdc`, use the
checked-in lightweight scene:

```bash
SENSOR_RECORD_OUTPUT_DIR=outputs/demo_video/multimodal_lidar_check \
SENSOR_RECORD_MAX_FRAMES=3 \
SENSOR_RECORD_LIDAR=true \
scripts/run_multimodal_sensor_demo.sh
```

## Build edit-ready clips

```bash
scripts/compose_demo_sensor_clip.sh \
  --input outputs/demo_video/front_establishing_shot \
  --output outputs/demo_video/front_establishing_shot/establishing_16x9.mp4 \
  --mode rgb

scripts/compose_demo_sensor_clip.sh \
  --input outputs/demo_video/front_robot_shot \
  --output outputs/demo_video/front_robot_shot/go2_onboard_rgb_16x9.mp4 \
  --mode rgb

scripts/compose_demo_sensor_clip.sh \
  --input outputs/demo_video/front_robot_shot \
  --output outputs/demo_video/front_robot_shot/sensor_cycle_16x9.mp4 \
  --mode sensor-cycle \
  --frames-per-modality 50

scripts/compose_demo_sensor_clip.sh \
  --input outputs/demo_video/multimodal_lidar_check \
  --output outputs/demo_video/multimodal_lidar_check/lidar_preview.mp4 \
  --mode lidar

scripts/compose_demo_sensor_clip.sh \
  --input outputs/demo_video/multimodal_lidar_check \
  --output outputs/demo_video/multimodal_lidar_check/multimodal_cycle.mp4 \
  --mode multimodal-cycle
```

Optional review reel:

```bash
scripts/concat_demo_clips.sh \
  outputs/demo_video/front_establishing_shot/establishing_16x9.mp4 \
  outputs/demo_video/front_robot_shot/go2_onboard_rgb_16x9.mp4 \
  outputs/demo_video/front_robot_shot/sensor_cycle_16x9.mp4 \
  --output outputs/demo_video/front_review_reel_16x9.mp4
```

## Replace later, without changing runtime code

- Scene: `DEMO_VIDEO_SCENE_USD=/path/to/new_scene.usd`
- Placement plan: `DEMO_VIDEO_PLACEMENT_PLAN=/path/to/placement_output.json`
- Dynamic routes: `DEMO_VIDEO_DYNAMIC_ROUTES_JSON=/path/to/routes.json`
- Establishing camera: `DEMO_VIDEO_CAMERA_SHOT_TIMELINE=/path/to/camera.json`
- Go2 timed take: `ROBOT_COMMAND_TIMELINE_JSON=/path/to/commands.json`

The checked-in temporary shot definitions are:

- `configs/demo_video/all_usdc_establishing_camera.json`
- `configs/demo_video/go2_demo_take_commands.json`

They are simple demo keyframes/timed velocity commands, not route planning.

## Current validation boundary

The runtime has been exercised in increasing load tiers: base `all.usdc`, 69
static public-space placements, 10 animated pedestrians and 2 vehicles, Go2,
then the same stack with synchronized native RTX LiDAR. Final camera framing
and movement paths intentionally remain JSON overrides so they can be replaced
without changing runtime code.
