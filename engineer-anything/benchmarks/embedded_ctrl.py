"""Embedded C11 PID thermal controller + native host unit tests + Node.js telemetry ICD contract test."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

PID_H = """#ifndef PID_CONTROLLER_H
#define PID_CONTROLLER_H

#include <stdbool.h>

typedef enum {
    CTRL_OK = 0,
    CTRL_FAULT_OVERTEMP = 1,
    CTRL_FAULT_SENSOR_NAN = 2
} ctrl_status_t;

typedef struct {
    double kp;
    double ki;
    double kd;
    double u_min;
    double u_max;
    double overtemp_limit_c;
    double integral;
    double prev_err;
    bool initialized;
    ctrl_status_t status;
} pid_controller_t;

void pid_init(pid_controller_t *c, double kp, double ki, double kd,
              double u_min, double u_max, double overtemp_limit_c);
double pid_step(pid_controller_t *c, double setpoint_c, double measured_c, double dt_s);

#endif
"""

PID_C = """#include "pid_controller.h"
#include <math.h>

void pid_init(pid_controller_t *c, double kp, double ki, double kd,
              double u_min, double u_max, double overtemp_limit_c) {
    c->kp = kp;
    c->ki = ki;
    c->kd = kd;
    c->u_min = u_min;
    c->u_max = u_max;
    c->overtemp_limit_c = overtemp_limit_c;
    c->integral = 0.0;
    c->prev_err = 0.0;
    c->initialized = false;
    c->status = CTRL_OK;
}

double pid_step(pid_controller_t *c, double setpoint_c, double measured_c, double dt_s) {
    if (!isfinite(setpoint_c) || !isfinite(measured_c) || !isfinite(dt_s) || dt_s <= 0.0) {
        c->status = CTRL_FAULT_SENSOR_NAN;
        return 0.0;
    }
    if (measured_c >= c->overtemp_limit_c) {
        c->status = CTRL_FAULT_OVERTEMP;
        return 0.0;
    }
    if (c->status != CTRL_OK) {
        return 0.0; /* Latch safety trip until explicit reset */
    }
    double err = setpoint_c - measured_c;
    double deriv = c->initialized ? ((err - c->prev_err) / dt_s) : 0.0;
    double u_raw = c->kp * err + c->ki * c->integral + c->kd * deriv;
    double u = u_raw;
    if (u > c->u_max) u = c->u_max;
    if (u < c->u_min) u = c->u_min;

    /* Conditional anti-windup */
    if (u == u_raw || (u == c->u_max && err < 0.0) || (u == c->u_min && err > 0.0)) {
        c->integral += err * dt_s;
    }
    c->prev_err = err;
    c->initialized = true;
    return u;
}
"""

TEST_PID_C = """#include "pid_controller.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

int main(void) {
    pid_controller_t ctrl;
    pid_init(&ctrl, 2.2, 0.8, 0.05, 0.0, 100.0, 95.0);

    /* 1. Closed-loop thermal step from 25 C to 65 C (tau = 2.5 s, gain = 0.8 C/%) */
    double temp = 25.0;
    double peak = temp;
    double dt = 0.05;
    for (int i = 0; i < 300; ++i) {
        double duty = pid_step(&ctrl, 65.0, temp, dt);
        assert(ctrl.status == CTRL_OK);
        assert(duty >= 0.0 && duty <= 100.0);
        double dtemp = ((0.8 * duty) - (temp - 25.0)) / 2.5;
        temp += dtemp * dt;
        if (temp > peak) peak = temp;
    }
    assert(fabs(temp - 65.0) < 0.5);
    assert(peak < 68.0);

    /* 2. Over-temperature safety cutoff latches output to 0% */
    double u_trip = pid_step(&ctrl, 65.0, 96.0, dt);
    assert(u_trip == 0.0);
    assert(ctrl.status == CTRL_FAULT_OVERTEMP);
    double u_latched = pid_step(&ctrl, 65.0, 50.0, dt);
    assert(u_latched == 0.0);
    assert(ctrl.status == CTRL_FAULT_OVERTEMP);

    /* 3. NaN sensor fault trips safely */
    pid_init(&ctrl, 2.2, 0.8, 0.05, 0.0, 100.0, 95.0);
    double u_nan = pid_step(&ctrl, 65.0, NAN, dt);
    assert(u_nan == 0.0);
    assert(ctrl.status == CTRL_FAULT_SENSOR_NAN);

    printf("{\\"final_temp_c\\": %.4f, \\"peak_temp_c\\": %.4f, \\"tests_passed\\": 3}\\n", temp, peak);
    return 0;
}
"""

TELEMETRY_MJS = """export const LIMITS = Object.freeze({
  minSetpointC: 20.0,
  maxSetpointC: 85.0,
  heartbeatTimeoutMs: 2000,
});

export function validateCommand(cmd) {
  if (!cmd || typeof cmd !== 'object') {
    return { ok: false, error: 'INVALID_OBJECT' };
  }
  if (cmd.type === 'ESTOP') {
    return { ok: true, normalized: { type: 'ESTOP', dutyPct: 0 } };
  }
  if (cmd.type === 'SET_TEMP') {
    const sp = cmd.setpoint_c;
    if (typeof sp !== 'number' || !Number.isFinite(sp)) {
      return { ok: false, error: 'NON_FINITE_SETPOINT' };
    }
    if (sp < LIMITS.minSetpointC || sp > LIMITS.maxSetpointC) {
      return { ok: false, error: 'SETPOINT_OUT_OF_RANGE' };
    }
    return { ok: true, normalized: { type: 'SET_TEMP', setpoint_c: sp } };
  }
  return { ok: false, error: 'UNKNOWN_COMMAND' };
}

export function evaluateTelemetry(frame, nowMs) {
  if (!frame || typeof frame !== 'object') {
    return { safeState: 'FAULT_FRAME', heaterAllowed: false };
  }
  if (!Number.isFinite(frame.temp_c) || !Number.isFinite(frame.duty_pct) || !Number.isFinite(frame.ts_ms)) {
    return { safeState: 'FAULT_NAN', heaterAllowed: false };
  }
  if (nowMs - frame.ts_ms > LIMITS.heartbeatTimeoutMs) {
    return { safeState: 'FAULT_HEARTBEAT_TIMEOUT', heaterAllowed: false };
  }
  if (frame.fault_code && frame.fault_code !== 'OK') {
    return { safeState: `DEVICE_${frame.fault_code}`, heaterAllowed: false };
  }
  return { safeState: 'NOMINAL', heaterAllowed: true };
}
"""

TELEMETRY_TEST_MJS = """import test from 'node:test';
import assert from 'node:assert/strict';
import { validateCommand, evaluateTelemetry } from './telemetry_bridge.mjs';

test('accepts valid temperature setpoint and ESTOP', () => {
  const ok = validateCommand({ type: 'SET_TEMP', setpoint_c: 65.0 });
  assert.equal(ok.ok, true);
  assert.equal(ok.normalized.setpoint_c, 65.0);
  const estop = validateCommand({ type: 'ESTOP' });
  assert.equal(estop.ok, true);
  assert.equal(estop.normalized.dutyPct, 0);
});

test('rejects NaN and out-of-range setpoints', () => {
  assert.equal(validateCommand({ type: 'SET_TEMP', setpoint_c: Number.NaN }).ok, false);
  assert.equal(validateCommand({ type: 'SET_TEMP', setpoint_c: 120.0 }).ok, false);
  assert.equal(validateCommand({ type: 'SET_TEMP', setpoint_c: 5.0 }).ok, false);
});

test('enforces heartbeat timeout and device fault propagation', () => {
  assert.equal(
    evaluateTelemetry({ temp_c: 65.0, duty_pct: 48.0, ts_ms: 1000, fault_code: 'OK' }, 1500).heaterAllowed,
    true,
  );
  assert.equal(
    evaluateTelemetry({ temp_c: 65.0, duty_pct: 48.0, ts_ms: 1000, fault_code: 'OK' }, 4500).safeState,
    'FAULT_HEARTBEAT_TIMEOUT',
  );
  assert.equal(
    evaluateTelemetry({ temp_c: 96.0, duty_pct: 0.0, ts_ms: 4000, fault_code: 'OVERTEMP' }, 4100).heaterAllowed,
    false,
  );
});
"""


def generate_and_test(project_dir):
    root = Path(project_dir)
    src = root / "src"
    build = root / "exports"
    src.mkdir(parents=True, exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)

    (src / "pid_controller.h").write_text(PID_H, encoding="utf-8")
    (src / "pid_controller.c").write_text(PID_C, encoding="utf-8")
    (src / "test_pid.c").write_text(TEST_PID_C, encoding="utf-8")
    (src / "telemetry_bridge.mjs").write_text(TELEMETRY_MJS, encoding="utf-8")
    (src / "telemetry_bridge.test.mjs").write_text(TELEMETRY_TEST_MJS, encoding="utf-8")

    compiler = shutil.which("clang") or shutil.which("gcc")
    if not compiler:
        raise RuntimeError("No C compiler (clang or gcc) found on PATH")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("No Node.js runtime found on PATH")

    bin_path = build / ("test_pid.exe" if sys.platform.startswith("win") else "test_pid")
    comp = subprocess.run(
        [compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
         str(src / "pid_controller.c"), str(src / "test_pid.c"), "-lm", "-o", str(bin_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if comp.returncode != 0:
        raise RuntimeError(f"C compile failed:\n{comp.stderr}")

    run_c = subprocess.run([str(bin_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if run_c.returncode != 0:
        raise RuntimeError(f"C host unit test failed:\n{run_c.stderr}")
    c_metrics = json.loads(run_c.stdout.strip())
    bin_sha = hashlib.sha256(bin_path.read_bytes()).hexdigest()

    run_node = subprocess.run(
        [node, "--test", str(src / "telemetry_bridge.test.mjs")],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    if run_node.returncode != 0:
        raise RuntimeError(f"Node.js contract test failed:\n{run_node.stdout}\n{run_node.stderr}")

    comp_ver = subprocess.run([compiler, "--version"], stdout=subprocess.PIPE, text=True).stdout.splitlines()[0]
    node_ver = subprocess.run([node, "--version"], stdout=subprocess.PIPE, text=True).stdout.strip()
    return {
        "compiler": comp_ver,
        "node_version": node_ver,
        "firmware_binary": bin_path.name,
        "firmware_binary_sha256": bin_sha,
        "c_host_tests": c_metrics,
        "node_contract_tests_passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(generate_and_test(args.project_dir), indent=2))


if __name__ == "__main__":
    main()
