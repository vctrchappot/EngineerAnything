---
name: software-interfaces
description: Design, build, test, and document control software, CLI tools, desktop/web dashboards, telemetry pipelines, digital twins, and device communication bridges (Serial, USB, BLE, MQTT, WebSocket, REST, gRPC) for technical and physical systems.
compatibility: Local shell with Python 3.10+, Node.js/TypeScript, or Rust toolchains and automated test runners. Live hardware connections and external deployments require explicit user authorization.
metadata:
  version: "1.0.0"
---

# Software & Control Interfaces

Build reliable, testable software layers that monitor, control, visualize, or integrate with hardware devices, simulations, and engineering pipelines.

## Workflow

1. **Lock the software-hardware Interface Control Document (ICD).** Define message framing, units, field schemas (JSON Schema / Protobuf / OpenAPI), transport (`UART/Serial`, `USB-CDC`, `BLE GATT`, `MQTT`, `WebSocket`, `REST`), sample rates, heartbeat/timeout behavior, and explicit fault codes in `interfaces.json`.
2. **Choose boring, maintainable stacks.** Prefer clean separation between:
   - **Protocol / domain core:** Pure, deterministic parsing, validation, state-machine, and unit-conversion logic testable without live hardware.
   - **Transport adapter:** Swappable live serial/BLE/network adapter + deterministic mock/replay simulator adapter.
   - **User interface:** CLI, local web dashboard (HTML/CSS/JS or TypeScript + Three.js/Canvas for 3D telemetry), or desktop app with clear safety states, connection indicators, and unit labels.
3. **Engineer safety & observability in from day one.**
   - Validate all incoming telemetry and outgoing command bounds (min/max clamps, NaN/Inf rejection, checksums/CRCs).
   - Provide explicit emergency-stop / safe-idle controls and automatic timeout fallback when heartbeats drop.
   - Keep credentials, tokens, and Wi-Fi secrets out of committed code and logs; bind local control servers to `127.0.0.1` by default unless authenticated remote access is explicitly requested.
4. **Verify automatically.**
   - Run contract/schema tests against golden payload fixtures (valid frames, malformed frames, out-of-range commands, disconnect recovery).
   - Run unit and integration tests against the mock device/simulator and verify zero unhandled errors.
   - For web UIs, verify rendering, responsive layout, and interactive command flows via headless tests (e.g., Playwright) where available.
5. **Hand over.** Deliver editable source, pinned lockfiles, schema specs, automated test results, startup/deployment instructions, and operator manual.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).
