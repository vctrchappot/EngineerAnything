/* Environmental monitor state machine (pure, host-testable).
 *  OK    -> ALARM  when T >= alarm_on
 *  ALARM -> OK     when T <= alarm_off (hysteresis)
 *  any   -> FAULT  after `fault_limit` consecutive sensor failures (latched)
 *  FAULT -> OK/ALARM only after an operator ACK *and* a subsequent valid sample. */
#ifndef EA_MONITOR_H
#define EA_MONITOR_H
#include <stdbool.h>
#include <stdint.h>
#include "sht45.h"

typedef enum { MON_OK = 0, MON_ALARM = 1, MON_FAULT = 2 } mon_state_t;

typedef struct {
    int32_t alarm_on_centi;
    int32_t alarm_off_centi;
    uint32_t fault_limit;
} mon_config_t;

typedef struct {
    mon_config_t cfg;
    mon_state_t state;
    uint32_t consecutive_failures;
    uint32_t total_failures;
    bool ack_pending;
    bool have_sample;
    sht45_sample_t last;
} monitor_t;

void monitor_init(monitor_t *m, const mon_config_t *cfg);
void monitor_on_sample(monitor_t *m, const sht45_sample_t *s);
void monitor_on_failure(monitor_t *m);
void monitor_ack(monitor_t *m);
const char *monitor_state_name(mon_state_t s);
/* Outputs: alarm LED is the fail-safe indicator (on in ALARM and FAULT). */
bool monitor_alarm_output(const monitor_t *m);

/* Format one JSON telemetry line ("...\n") without floating point. Returns length, or 0 if it does not fit. */
uint32_t monitor_format(const monitor_t *m, uint32_t seq, char *buf, uint32_t cap);

#endif
