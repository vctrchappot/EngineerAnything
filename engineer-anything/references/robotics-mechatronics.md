# Robotics & Mechatronics Engineering

Apply when designing motorized mechanisms, mobile robots, manipulators, drones, gimbals, automated test rigs, or sensor-driven electromechanical systems.

## Sizing & kinematics checklist

1. **Kinematics & coordinate frames:** Follow right-handed SI frames (`m`, `rad`, `kg`, `N·m`; REP-103 `X` forward, `Y` left, `Z` up for mobile robotics). Synchronize joint origins, axes, limits, and CAD-computed inertia tensors into `URDF`/`SDF`/`MJCF` and `interfaces.json`.
2. **Actuator & transmission sizing:**
   - Compute worst-case torque (`gravity + inertia * alpha + external payload + friction`) and peak angular velocity.
   - Verify continuous vs. peak motor torque, gearbox efficiency/backlash, thermal duty cycle, and motor driver current & regenerative energy clamping.
   - Verify battery/PSU peak burst current, voltage sag under stall, fusing, and BMS protection.
3. **Sensing & control loops:**
   - Verify encoder/sensor resolution, sampling frequency (`>= 10x` desired closed-loop bandwidth), latency, and anti-aliasing/filtering.
   - Simulate PID/state-space/MPC controllers digitally (`scripts/checks.py control-sim`, `MuJoCo`, `Gazebo`) with realistic saturation, noise, and disturbances before energizing hardware.
4. **Harness & motion clearance:** Check full-range joint motion for mechanical self-collision, cable drag-chain / bend-radius limits, and strain relief.
5. **Motion safety:** Provide independent hardware E-stop (cutting actuator bus power), mechanical end-stops, software limits, watchdog timeout to safe/braked state, and explicit operator clearance before any real actuation.
