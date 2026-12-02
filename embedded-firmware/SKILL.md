---
name: embedded-firmware
description: Architect, build, test, and verify embedded firmware for microcontrollers and electromechanical products. Use for pinout/interface alignment, PlatformIO/ESP-IDF/Zephyr/Pico SDK builds, host unit tests, Wokwi/Renode simulation, and safe hardware bring-up plans.
compatibility: Local shell with the target embedded toolchain (PlatformIO, ESP-IDF, Zephyr/west, CMake/arm-none-eabi-gcc) and optional simulators (Wokwi, Renode). Flashing hardware requires explicit user authorization.
metadata:
  version: "1.0.0"
---

# Embedded firmware engineering

Produce reproducible, pinned firmware builds with clear hardware-interface contracts, automated host/simulator test evidence, and safe bring-up and recovery procedures.

## Workflow

1. **Lock the hardware contract.** Cross-check MCU part number, clock source, flash/RAM budget, pin muxing, boot-strapping pins, pull-up/pull-down states, bus addresses (I2C/SPI/UART/CAN), interrupt polarity, and active-high/low actuator safe states directly against the schematic netlist and MCU datasheet.
2. **Pin the toolchain and dependencies.** Lock SDK/framework versions (`platformio.ini` pinned platform & library versions, `west.yml`, `idf_component.yml`, or exact git tags), compiler toolchain version, linker script, and partition/memory map.
3. **Structure for testability.** Separate hardware-independent control logic, state machines, protocol parsers, and safety limiters from HAL/peripheral drivers so core logic runs directly in host unit tests (`pio test -e native`, `west build -b native_sim`, or `ctest`).
4. **Verify digitally before hardware.**
   - Run a clean release build in a fresh build directory and record exact compiler flags, flash/RAM usage, and output binary SHA-256 hashes (`.elf`, `.bin`, `.hex`, `.uf2`).
   - Execute host unit tests covering nominal operation, fault injection, sensor timeouts, watchdog recovery, and safe-state transitions.
   - Where supported, run peripheral/system simulation in `Renode` or `Wokwi` and record simulator coverage limitations explicitly (simulators do not replace bench timing or analog verification). Reference: `engineer-anything/benchmarks/mcu_node/firmware/` (PlatformIO + host tests + Renode Robot suite with a custom fault-injecting I2C sensor model).
5. **Define bring-up, flashing, and recovery procedures.**
   - Specify debugger/programmer interface (SWD/JTAG/USB DFU/UART bootloader), exact flash command, power-supply current limit, and rollback/factory-recovery method.
   - Define bench tests verifying boot banner/telemetry, peripheral bus ACKs, actuator safe states on reset/fault, watchdog reset, and brown-out behavior.

## Safety and authorization boundary

Building and simulating firmware are offline digital actions. **Require explicit user authorization before flashing, erasing, locking fuses/eFuses, or operating connected actuators/hardware.** Never bypass watchdog, current-limit, thermal, or hardware safety interlocks.

**Gates:** finish with the master gates `engineer.py validate PROJECT` and `engineer.py manifest` (see `engineer-anything`, section 5).
