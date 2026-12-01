*** Comments ***
EA-ENV-01 firmware-in-the-loop tests (Renode virtual time; no hardware, no network).
Each expectation is checked on the USART2 byte stream or on modelled GPIO/LED state.

*** Variables ***
${UART}       sysbus.usart2
${ELF}        %{EA_FW_ELF}
${SIM}        %{EA_SIM_DIR}

*** Keywords ***
Create Board
    Execute Command            include @${SIM}/EA_SHT4x.cs
    Execute Command            mach create "ea-env-01"
    Execute Command            machine LoadPlatformDescription @${SIM}/ea_env_01.repl
    Execute Command            sysbus LoadELF @${ELF}
    Execute Command            sysbus.i2c1.sht45 Temperature 22.0
    Execute Command            sysbus.i2c1.sht45 Humidity 45.0
    Create Terminal Tester     ${UART}    defaultPauseEmulation=true
    Create LED Tester          sysbus.gpioPortB.led_alarm    defaultTimeout=0
    Start Emulation

Alarm LED Should Be
    [Arguments]    ${state}
    # The UART line is printed before the LEDs are refreshed in the same main-loop pass, and the
    # terminal tester pauses exactly at the line: allow one loop period (<= 50 ms virtual).
    Assert LED State           ${state}    timeout=0.05    testerId=0

*** Test Cases ***
Boots And Reports Telemetry
    Create Board
    Wait For Line On Uart      {"evt":"boot","fw":"1.0.0","board":"EA-ENV-01","reset":    timeout=0.2
    Wait For Line On Uart      {"seq":0,"t_c":22.00,"rh":45.00,"state":"OK","faults":0}    timeout=1.2
    Wait For Line On Uart      {"seq":1,"t_c":22.00,"rh":45.00,"state":"OK","faults":0}    timeout=1.2
    Alarm LED Should Be        false
    Provides                   booted

Over Temperature Alarm With Hysteresis
    Requires                   booted
    Execute Command            sysbus.i2c1.sht45 Temperature 31.5
    Wait For Line On Uart      "t_c":31.50,"rh":45.00,"state":"ALARM"    timeout=1.2
    Alarm LED Should Be        true
    Execute Command            sysbus.i2c1.sht45 Temperature 29.5
    Wait For Line On Uart      "t_c":29.50,"rh":45.00,"state":"ALARM"    timeout=1.2
    Execute Command            sysbus.i2c1.sht45 Temperature 28.5
    Wait For Line On Uart      "t_c":28.50,"rh":45.00,"state":"OK"    timeout=1.2
    Alarm LED Should Be        false
    Provides                   alarm-cleared

Sensor Loss Latches Fault Until Acknowledged
    Requires                   alarm-cleared
    Execute Command            sysbus.i2c1.sht45 Disconnected true
    Wait For Line On Uart      "state":"OK","faults":1}    timeout=1.2
    Wait For Line On Uart      "state":"OK","faults":2}    timeout=1.2
    Wait For Line On Uart      "state":"FAULT","faults":3}    timeout=1.2
    Alarm LED Should Be        true
    # Sensor reseated: valid data alone must NOT clear the latched fault
    Execute Command            sysbus.i2c1.sht45 Temperature 23.0
    Execute Command            sysbus.i2c1.sht45 Humidity 40.0
    Execute Command            sysbus.i2c1.sht45 Disconnected false
    Wait For Line On Uart      "t_c":23.00,"rh":40.00,"state":"FAULT"    timeout=1.2
    Alarm LED Should Be        true
    Execute Command            sysbus.gpioPortA.button_ack Press
    Wait For Line On Uart      {"evt":"ack"}    timeout=0.2
    Execute Command            sysbus.gpioPortA.button_ack Release
    Wait For Line On Uart      "t_c":23.00,"rh":40.00,"state":"OK","faults":3}    timeout=1.2
    Alarm LED Should Be        false

Corrupted CRC Is Rejected And Never Published
    Create Board
    Wait For Line On Uart      {"seq":0,"t_c":22.00,"rh":45.00,"state":"OK","faults":0}    timeout=1.2
    Execute Command            sysbus.i2c1.sht45 Temperature 99.0
    Execute Command            sysbus.i2c1.sht45 CorruptCrc true
    Wait For Line On Uart      {"seq":1,"t_c":22.00,"rh":45.00,"state":"OK","faults":1}    timeout=1.2
    Wait For Line On Uart      {"seq":3,"t_c":22.00,"rh":45.00,"state":"FAULT","faults":3}    timeout=2.2
    Should Not Be On Uart      99.00    timeout=0

Watchdog Resets A Hung Main Loop
    Create Board
    Wait For Line On Uart      {"seq":0,    timeout=1.2
    Write Line To Uart         WDTTEST    waitForEcho=false
    Wait For Line On Uart      {"evt":"wdt_test","expect":"reset<=2.1s"}    timeout=0.2
    # IWDG: LSI 32 kHz / 32 / 2000 = 2.0 s. No boot may occur early; a reboot must follow by 2.3 s.
    # Renode's RCC model does not implement RCC_CSR.IWDGRSTF, so the reported reset *reason* is
    # verified on hardware (test plan TP-FW-04), not here.
    Should Not Be On Uart      {"evt":"boot"    timeout=1.85
    Wait For Line On Uart      {"evt":"boot","fw":"1.0.0","board":"EA-ENV-01","reset":    timeout=0.45
    Wait For Line On Uart      {"seq":0,"t_c":22.00,"rh":45.00,"state":"OK","faults":0}    timeout=1.2
