/* Host unit tests for lib/app (no hardware). Build: cc -std=c11 -Wall -Wextra -Werror -Ilib/app ... */
#include <stdio.h>
#include <string.h>
#include "monitor.h"
#include "sht45.h"

static int failures, checks;
#define CHECK(cond) do { checks++; if (!(cond)) { failures++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); } } while (0)

static void frame_for(uint16_t st, uint16_t srh, uint8_t f[6])
{
    f[0] = (uint8_t)(st >> 8); f[1] = (uint8_t)st; f[2] = sht45_crc8(f, 2);
    f[3] = (uint8_t)(srh >> 8); f[4] = (uint8_t)srh; f[5] = sht45_crc8(&f[3], 2);
}

static void test_crc(void)
{
    const uint8_t ex[2] = {0xBE, 0xEF};          /* Sensirion datasheet CRC example */
    CHECK(sht45_crc8(ex, 2) == 0x92);
}

static void test_decode(void)
{
    uint8_t f[6];
    sht45_sample_t s;
    frame_for(0x6666, 0x8000, f);                 /* 26214 -> exactly 25.00 C; 32768 -> 56.50 %RH */
    CHECK(sht45_decode(f, &s));
    CHECK(s.t_centi_c == 2500);
    CHECK(s.rh_centi_pct == 5650);
    frame_for(0x0000, 0x0000, f);                 /* -45.00 C; RH -6 % clamps to 0 */
    CHECK(sht45_decode(f, &s) && s.t_centi_c == -4500 && s.rh_centi_pct == 0);
    frame_for(0xFFFF, 0xFFFF, f);                 /* 130.00 C; RH 119 % clamps to 100 */
    CHECK(sht45_decode(f, &s) && s.t_centi_c == 13000 && s.rh_centi_pct == 10000);
    frame_for(0x6666, 0x8000, f);
    f[2] ^= 0x01;                                 /* corrupted temperature CRC */
    CHECK(!sht45_decode(f, &s));
    frame_for(0x6666, 0x8000, f);
    f[4] ^= 0x80;                                 /* corrupted humidity payload */
    CHECK(!sht45_decode(f, &s));
}

static const mon_config_t CFG = { 3000, 2900, 3 };

static sht45_sample_t at(int32_t t) { sht45_sample_t s = { t, 4000 }; return s; }

static void test_alarm_hysteresis(void)
{
    monitor_t m;
    monitor_init(&m, &CFG);
    sht45_sample_t s = at(2999); monitor_on_sample(&m, &s);
    CHECK(m.state == MON_OK && !monitor_alarm_output(&m));
    s = at(3000); monitor_on_sample(&m, &s);
    CHECK(m.state == MON_ALARM && monitor_alarm_output(&m));
    s = at(2950); monitor_on_sample(&m, &s);      /* inside hysteresis band: stays in ALARM */
    CHECK(m.state == MON_ALARM);
    s = at(2900); monitor_on_sample(&m, &s);
    CHECK(m.state == MON_OK);
}

static void test_fault_latch_and_ack(void)
{
    monitor_t m;
    monitor_init(&m, &CFG);
    monitor_on_failure(&m); monitor_on_failure(&m);
    CHECK(m.state == MON_OK);                     /* 2 < fault_limit */
    sht45_sample_t s = at(2500); monitor_on_sample(&m, &s);
    CHECK(m.consecutive_failures == 0);           /* a good sample resets the streak */
    monitor_on_failure(&m); monitor_on_failure(&m); monitor_on_failure(&m);
    CHECK(m.state == MON_FAULT && monitor_alarm_output(&m) && m.total_failures == 5);
    monitor_on_sample(&m, &s);
    CHECK(m.state == MON_FAULT);                  /* latched: good data alone does not clear */
    monitor_ack(&m);
    CHECK(m.state == MON_FAULT);                  /* ACK alone does not clear */
    s = at(3100); monitor_on_sample(&m, &s);
    CHECK(m.state == MON_ALARM);                  /* ACK + valid hot sample -> ALARM, not OK */
    monitor_ack(&m);
    CHECK(m.state == MON_ALARM && !m.ack_pending); /* ACK outside FAULT is ignored */
}

static void test_format(void)
{
    monitor_t m;
    char buf[128];
    monitor_init(&m, &CFG);
    CHECK(monitor_format(&m, 0, buf, sizeof buf) > 0);
    CHECK(strcmp(buf, "{\"seq\":0,\"t_c\":null,\"rh\":null,\"state\":\"OK\",\"faults\":0}\n") == 0);
    sht45_sample_t s = { -525, 4507 };
    monitor_on_sample(&m, &s);
    monitor_format(&m, 42, buf, sizeof buf);
    CHECK(strcmp(buf, "{\"seq\":42,\"t_c\":-5.25,\"rh\":45.07,\"state\":\"OK\",\"faults\":0}\n") == 0);
    s.t_centi_c = -5; monitor_on_sample(&m, &s);  /* -0.05 must keep its sign */
    monitor_format(&m, 1, buf, sizeof buf);
    CHECK(strstr(buf, "\"t_c\":-0.05,") != NULL);
    CHECK(monitor_format(&m, 1, buf, 16) == 0 && buf[0] == '\0'); /* truncation is reported, never partial */
}

int main(void)
{
    test_crc();
    test_decode();
    test_alarm_hysteresis();
    test_fault_latch_and_ack();
    test_format();
    printf("{\"checks\": %d, \"failures\": %d}\n", checks, failures);
    return failures ? 1 : 0;
}
