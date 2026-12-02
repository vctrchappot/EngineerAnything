---
name: robotics-mechatronics
description: Engineer robotic mechanisms, actuators, powertrains, sensor suites, kinematic/dynamic models (URDF/SDF/MJCF), motion control loops, ROS 2 software stacks, and electromechanical safety envelopes.
compatibility: Local shell with Python 3.10+ and applicable robotics/mechatronics tools (build123d, SciPy, MuJoCo, Gazebo, ROS 2, PlatformIO/Zephyr). Energizing actuators requires explicit user authorization.
metadata:
  version: "1.0.0"
---

# Robotics & Mechatronics Engineering

Unify mechanical kinematics, actuator sizing, power electronics, sensors, embedded real-time control, and high-level autonomy into a single coherent system.

## Workflow

1. **Define mission envelope & kinematics.** Specify degrees of freedom (DOF), payload mass/inertia, workspace reach, speed/acceleration targets, repeatability, duty cycle, power source/runtime, and environmental rating.
2. **Size actuators, transmissions, and power.**
   - Calculate worst-case static + dynamic joint torques ($\tau = \tau_{gravity} + I\alpha + \tau_{friction} + \tau_{payload}$) with safety margin (`>= 1.5x–2.0x`).
   - Match motor torque-speed curves, gear ratios, backlash, backdrivability, driver peak/continuous current ratings, regenerative braking/clamp protection, and battery C-rate/BMS limits.
3. **Maintain one kinematic & interface model.** Generate or synchronize `URDF` / `SDF` / `MJCF` joint frames, mass/inertia tensors (exported from CAD), joint limits, and electrical/firmware channel maps in `interfaces.json`. Ensure frame conventions follow REP-103 / right-handed SI units (`m`, `rad`, `kg`, `N·m`).
4. **Verify control loops & dynamics digitally.**
   - Simulate closed-loop joint/trajectory control (`scripts/checks.py control-sim`, `MuJoCo`, `PyBullet`, or `Gazebo`) including actuator saturation, sensor noise, transport delay, and disturbance rejection.
   - Verify collision/self-collision envelopes and cable-routing bend radii across full joint travel.
5. **Engineer fail-safe motion safety.**
   - Include hardware emergency stop (E-stop removing actuator power independently of software), hardware/software joint limits, communication watchdog timeout to safe state, current/thermal cutoffs, and pinch-point guarding.
   - Require explicit operator authorization and unobstructed physical workspace checks before energizing any real actuator.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).
