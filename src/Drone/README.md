# Drone

Crazyflie PID keyboard flight demo built on the Isaac Lab quadcopter task.

This folder reuses Isaac Lab's built-in Crazyflie asset and direct quadcopter
environment:

- model: `isaaclab_assets.CRAZYFLIE_CFG`
- environment: `isaaclab_tasks.direct.quadcopter.quadcopter_env.QuadcopterEnv`

The demo follows the control structure used by Bitcraze's open-source
Crazyflie firmware:

- keyboard input is treated as body-yaw-aligned velocity command
- when keys are released, the current position becomes the hover-hold target
- a position loop generates hold velocities, then a velocity loop generates
  acceleration commands
- `Q` / `E` adjust a virtual command heading by default. This keeps keyboard
  flight and the follow camera stable without exciting Crazyflie yaw torque
  oscillations. In this default mode, the command heading is kept as a
  continuous angle, the body is locked level at that heading, and angular
  velocity is cleared after each step. This avoids the `pi` / `-pi` branch jump
  that can flip the simulated vehicle after holding `Q` / `E` for several
  seconds.
  Use `--physical-yaw` only when you explicitly want body yaw torque.

References:

- Bitcraze Crazyflie firmware `controller_pid.c`
- Bitcraze Crazyflie firmware `position_controller_pid.c`

## Run

From the repository root:

```bash
./Drone/launch_crazyflie_pid_keyboard.sh
```

Common options:

```bash
./Drone/launch_crazyflie_pid_keyboard.sh --num-envs 1 --hover-height 1.0
./Drone/launch_crazyflie_pid_keyboard.sh --max-height 6.0 --target-bound 8.0
./Drone/launch_crazyflie_pid_keyboard.sh --headless --scripted-test --stop-after 35
```

Keyboard teleoperation requires an Isaac viewport. In headless mode the script
can still run, but it will only hold the hover target because no keyboard device
is available.

## Controls

- `W` / `S`: forward / backward
- `A` / `D`: strafe left / right
- `R` / `F`: up / down
- `Q` / `E`: rotate command heading left / right
- `SPACE`: stop commands and hold current pose
- `C`: toggle follow camera
- `ENTER` or `BACKSPACE`: reset
- `ESC`: quit

Click inside the Isaac viewport before using the keyboard.
