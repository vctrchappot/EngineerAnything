"""Flagship Benchmark #14: Rust Robotics Actuator Safety Supervisor (cargo test) + BOM Quote & PCB DFM Audit."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

CARGO_TOML = """[package]
name = "actuator_safety"
version = "1.0.0"
edition = "2021"
"""

LIB_RS = """#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SafetyState {
    Nominal,
    FaultEstop,
    FaultOverCurrent,
    FaultWatchdog,
    FaultNonFinite,
}

#[derive(Debug, Clone, Copy)]
pub struct ActuatorLimits {
    pub min_angle_deg: f64,
    pub max_angle_deg: f64,
    pub max_torque_nm: f64,
    pub max_current_a: f64,
    pub watchdog_timeout_ms: u64,
}

pub struct SafetySupervisor {
    limits: ActuatorLimits,
    state: SafetyState,
}

impl SafetySupervisor {
    pub fn new(limits: ActuatorLimits) -> Self {
        Self { limits, state: SafetyState::Nominal }
    }

    pub fn state(&self) -> SafetyState {
        self.state
    }

    pub fn evaluate(
        &mut self,
        target_angle_deg: f64,
        requested_torque_nm: f64,
        measured_current_a: f64,
        estop_active: bool,
        ms_since_heartbeat: u64,
    ) -> (f64, f64) {
        if estop_active {
            self.state = SafetyState::FaultEstop;
            return (0.0, 0.0);
        }
        if !target_angle_deg.is_finite() || !requested_torque_nm.is_finite() || !measured_current_a.is_finite() {
            self.state = SafetyState::FaultNonFinite;
            return (0.0, 0.0);
        }
        if ms_since_heartbeat > self.limits.watchdog_timeout_ms {
            self.state = SafetyState::FaultWatchdog;
            return (0.0, 0.0);
        }
        if measured_current_a.abs() > self.limits.max_current_a {
            self.state = SafetyState::FaultOverCurrent;
            return (0.0, 0.0);
        }
        if self.state != SafetyState::Nominal {
            return (0.0, 0.0); // Latched until explicit operator reset
        }
        let clamped_angle = target_angle_deg.clamp(self.limits.min_angle_deg, self.limits.max_angle_deg);
        let clamped_torque = requested_torque_nm.clamp(-self.limits.max_torque_nm, self.limits.max_torque_nm);
        (clamped_angle, clamped_torque)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn default_limits() -> ActuatorLimits {
        ActuatorLimits {
            min_angle_deg: -90.0,
            max_angle_deg: 90.0,
            max_torque_nm: 6.0,
            max_current_a: 12.0,
            watchdog_timeout_ms: 250,
        }
    }

    #[test]
    fn clamps_nominal_angle_and_torque() {
        let mut sup = SafetySupervisor::new(default_limits());
        let (ang, trq) = sup.evaluate(135.0, 9.5, 4.0, false, 50);
        assert_eq!(sup.state(), SafetyState::Nominal);
        assert_eq!(ang, 90.0);
        assert_eq!(trq, 6.0);
    }

    #[test]
    fn latches_overcurrent_and_estop_to_zero() {
        let mut sup = SafetySupervisor::new(default_limits());
        let (_, trq) = sup.evaluate(10.0, 3.0, 15.0, false, 20);
        assert_eq!(trq, 0.0);
        assert_eq!(sup.state(), SafetyState::FaultOverCurrent);
        // Remains latched even after current drops
        let (_, trq2) = sup.evaluate(10.0, 3.0, 1.0, false, 20);
        assert_eq!(trq2, 0.0);

        let mut sup2 = SafetySupervisor::new(default_limits());
        let (_, trq3) = sup2.evaluate(10.0, 3.0, 1.0, true, 20);
        assert_eq!(trq3, 0.0);
        assert_eq!(sup2.state(), SafetyState::FaultEstop);
    }

    #[test]
    fn trips_on_watchdog_and_nan() {
        let mut sup = SafetySupervisor::new(default_limits());
        let (_, trq) = sup.evaluate(0.0, 2.0, 1.0, false, 300);
        assert_eq!(trq, 0.0);
        assert_eq!(sup.state(), SafetyState::FaultWatchdog);

        let mut sup2 = SafetySupervisor::new(default_limits());
        let (_, trq2) = sup2.evaluate(f64::NAN, 2.0, 1.0, false, 10);
        assert_eq!(trq2, 0.0);
        assert_eq!(sup2.state(), SafetyState::FaultNonFinite);
    }
}
"""


def build_and_test(project_dir):
    root = Path(project_dir)
    crate = root / "src" / "actuator_safety"
    (crate / "src").mkdir(parents=True, exist_ok=True)
    (crate / "Cargo.toml").write_text(CARGO_TOML, encoding="utf-8")
    (crate / "src" / "lib.rs").write_text(LIB_RS, encoding="utf-8")

    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("cargo executable not found on PATH")
    ver = subprocess.run([cargo, "--version"], stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
    proc = subprocess.run(
        [cargo, "test", "--offline"], cwd=crate,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cargo test failed:\n{proc.stdout}\n{proc.stderr}")
    passed_tests = proc.stdout.count("... ok")
    return {
        "cargo_version": ver,
        "crate": "actuator_safety",
        "tests_passed": passed_tests,
        "pass": passed_tests >= 3,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(build_and_test(args.project_dir), indent=2))


if __name__ == "__main__":
    main()
