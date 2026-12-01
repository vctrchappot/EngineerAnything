# Verified Reference Circuit Blocks

Reusable, datasheet-backed sub-circuit specifications and SPICE verification decks for `pcb-electronics` and `engineer-anything`. Always verify exact stock, pinout, and thermal margins against primary manufacturer datasheets before PCB release.

| Block | File | Function | Key MPNs / Parameters |
| --- | --- | --- | --- |
| 1 kHz RC Anti-Aliasing Filter | [`rc_lowpass_1khz.cir`](rc_lowpass_1khz.cir) · [`rc_lowpass_1khz.spec.json`](rc_lowpass_1khz.spec.json) | Analog anti-aliasing low-pass filter verified via `ngspice` (`fc = 1001 Hz`, -3 dB) | 1.59 kΩ 1% + 100 nF C0G/NP0 |
| USB-C 5V / 3A Power + ESD Entry | [`usbc_5v_esd.json`](usbc_5v_esd.json) | Safe USB-C sink power entry with 5.1 kΩ CC1/CC2 resistors, ESD & overcurrent fuse | `USB4105-GF-A`, `USBLC6-2SC6`, 5.1 kΩ 1% |
| 5V → 3.3V Low-Noise LDO | [`ldo_3v3_reg.json`](ldo_3v3_reg.json) | Regulated 3.3 V / 500–600 mA logic rail with ceramic decoupling & thermal limits | `AP2112K-3.3TRG1` / `TLV75533PDBVR` |
| 1S LiPo Charger + Protection | [`lipo_charger_mcp73831.json`](lipo_charger_mcp73831.json) | Single-cell 4.2 V LiPo charging (programmable 100–500 mA) + cell protection checklist | `MCP73831T-2ACI/OT` + protected cell / `DW01A` |
