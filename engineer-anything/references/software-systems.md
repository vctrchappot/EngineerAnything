# Control Software, Device Bridges & Web Interfaces

Apply when a project requires companion software, CLI control tools, telemetry dashboards, device bridges (Serial/USB/BLE/MQTT/WebSocket/REST), or digital twins.

## Architecture pattern

Keep three clean layers so core logic is testable offline without connected hardware:

1. **Contract & domain core:** Typed schemas (JSON Schema / OpenAPI / Protobuf), unit conversion, command validation/clamping, CRC/framing codecs, and finite state machines.
2. **Transport & hardware adapter:** Pluggable serial/USB/BLE/MQTT/WebSocket driver paired with a deterministic **mock / software-in-the-loop (SIL) simulator** sharing the exact same interface.
3. **Operator UI / CLI:** Minimal-latency visualization, clear physical units (`°C`, `V`, `A`, `rpm`, `mm`), explicit connection & fault status, and prominent safe-idle / E-stop controls.

## Interface Control Document (`interfaces.json`) requirements

Record under `software`:
- Transport protocol, baud/rate/port defaults, framing, and encoding (UTF-8 JSON lines, CBOR, COBS binary, MQTT topics, REST endpoints).
- Canonical field names, units, valid ranges, and precision.
- Heartbeat interval, watchdog timeout duration, and automatic safe-state transition on communication loss.
- Error/fault code table synchronized with firmware definitions.

## Security & operational hygiene

- Bind local hardware bridges and dashboards to `127.0.0.1` by default; require explicit authentication and TLS before exposing any control endpoint on LAN or internet.
- Reject NaN, Infinity, malformed frames, and out-of-range actuator setpoints at both the software boundary and the firmware boundary (defense in depth).
- Never commit API keys, Wi-Fi passwords, certificates, or bearer tokens.
- Pin dependencies with lockfiles (`package-lock.json`, `uv.lock`, `Cargo.lock`) and include automated contract/unit tests verifying both nominal and fault/disconnect scenarios.
