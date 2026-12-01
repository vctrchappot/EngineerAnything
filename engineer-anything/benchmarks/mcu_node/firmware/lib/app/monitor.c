#include "monitor.h"

void monitor_init(monitor_t *m, const mon_config_t *cfg)
{
    m->cfg = *cfg;
    m->state = MON_OK;
    m->consecutive_failures = 0;
    m->total_failures = 0;
    m->ack_pending = false;
    m->have_sample = false;
    m->last.t_centi_c = 0;
    m->last.rh_centi_pct = 0;
}

void monitor_on_sample(monitor_t *m, const sht45_sample_t *s)
{
    m->last = *s;
    m->have_sample = true;
    m->consecutive_failures = 0;
    if (m->state == MON_FAULT) {
        if (!m->ack_pending) {
            return; /* latched until acknowledged */
        }
        m->ack_pending = false;
        m->state = s->t_centi_c >= m->cfg.alarm_on_centi ? MON_ALARM : MON_OK;
        return;
    }
    if (m->state == MON_OK && s->t_centi_c >= m->cfg.alarm_on_centi) {
        m->state = MON_ALARM;
    } else if (m->state == MON_ALARM && s->t_centi_c <= m->cfg.alarm_off_centi) {
        m->state = MON_OK;
    }
}

void monitor_on_failure(monitor_t *m)
{
    m->total_failures++;
    m->consecutive_failures++;
    if (m->consecutive_failures >= m->cfg.fault_limit) {
        m->state = MON_FAULT;
        m->ack_pending = false;
    }
}

void monitor_ack(monitor_t *m)
{
    if (m->state == MON_FAULT) {
        m->ack_pending = true;
    }
}

const char *monitor_state_name(mon_state_t s)
{
    switch (s) {
    case MON_OK: return "OK";
    case MON_ALARM: return "ALARM";
    default: return "FAULT";
    }
}

bool monitor_alarm_output(const monitor_t *m)
{
    return m->state != MON_OK;
}

/* --- tiny allocation-free formatter ------------------------------------------------------- */
typedef struct { char *buf; uint32_t cap; uint32_t len; bool overflow; } out_t;

static void put_c(out_t *o, char c)
{
    if (o->len + 1u < o->cap) { o->buf[o->len++] = c; } else { o->overflow = true; }
}
static void put_s(out_t *o, const char *s)
{
    while (*s) { put_c(o, *s++); }
}
static void put_u(out_t *o, uint32_t v)
{
    char tmp[10];
    int n = 0;
    do { tmp[n++] = (char)('0' + (v % 10u)); v /= 10u; } while (v);
    while (n) { put_c(o, tmp[--n]); }
}
static void put_centi(out_t *o, int32_t v)
{
    uint32_t a;
    if (v < 0) { put_c(o, '-'); a = (uint32_t)(-(int64_t)v); } else { a = (uint32_t)v; }
    put_u(o, a / 100u);
    put_c(o, '.');
    put_c(o, (char)('0' + (a / 10u) % 10u));
    put_c(o, (char)('0' + a % 10u));
}

uint32_t monitor_format(const monitor_t *m, uint32_t seq, char *buf, uint32_t cap)
{
    out_t o = { buf, cap, 0, false };
    put_s(&o, "{\"seq\":");
    put_u(&o, seq);
    if (m->have_sample) {
        put_s(&o, ",\"t_c\":");
        put_centi(&o, m->last.t_centi_c);
        put_s(&o, ",\"rh\":");
        put_centi(&o, m->last.rh_centi_pct);
    } else {
        put_s(&o, ",\"t_c\":null,\"rh\":null");
    }
    put_s(&o, ",\"state\":\"");
    put_s(&o, monitor_state_name(m->state));
    put_s(&o, "\",\"faults\":");
    put_u(&o, m->total_failures);
    put_s(&o, "}\n");
    if (o.overflow || cap == 0u) { if (cap) { buf[0] = '\0'; } return 0; }
    buf[o.len] = '\0';
    return o.len;
}
