#include "sht45.h"

uint8_t sht45_crc8(const uint8_t *data, uint32_t len)
{
    uint8_t crc = 0xFFu;
    for (uint32_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; bit++) {
            uint32_t shifted = (uint32_t)crc << 1;
            crc = (uint8_t)((crc & 0x80u) ? (shifted ^ 0x31u) : shifted);
        }
    }
    return crc;
}

static int32_t scale_round(uint32_t raw, int32_t span_centi)
{
    /* span * raw / 65535 with round-half-up; all terms fit in 64 bits */
    return (int32_t)(((int64_t)span_centi * (int64_t)raw + 32767) / 65535);
}

bool sht45_decode(const uint8_t frame[6], sht45_sample_t *out)
{
    if (sht45_crc8(&frame[0], 2) != frame[2] || sht45_crc8(&frame[3], 2) != frame[5]) {
        return false;
    }
    uint32_t st = ((uint32_t)frame[0] << 8) | frame[1];
    uint32_t srh = ((uint32_t)frame[3] << 8) | frame[4];
    out->t_centi_c = -4500 + scale_round(st, 17500);   /* T = -45 + 175 * S/65535 */
    int32_t rh = -600 + scale_round(srh, 12500);        /* RH = -6 + 125 * S/65535 */
    out->rh_centi_pct = rh < 0 ? 0 : (rh > 10000 ? 10000 : rh);
    return true;
}
