/* SHT45 protocol helpers (pure functions, host-testable). Sensirion SHT4x datasheet:
 * I2C address 0x44, measure T&RH high precision = 0xFD (max 8.3 ms), CRC-8 poly 0x31, init 0xFF. */
#ifndef EA_SHT45_H
#define EA_SHT45_H
#include <stdbool.h>
#include <stdint.h>

#define SHT45_ADDR 0x44u
#define SHT45_CMD_MEASURE_HIGH 0xFDu
#define SHT45_CMD_SOFT_RESET 0x94u
#define SHT45_MEASURE_WAIT_MS 10u

uint8_t sht45_crc8(const uint8_t *data, uint32_t len);

typedef struct {
    int32_t t_centi_c;    /* temperature in 0.01 degC */
    int32_t rh_centi_pct; /* relative humidity in 0.01 %RH, clamped to [0, 10000] */
} sht45_sample_t;

/* Decode a 6-byte measurement frame (T msb, T lsb, CRC, RH msb, RH lsb, CRC).
 * Returns false when either CRC does not match. */
bool sht45_decode(const uint8_t frame[6], sht45_sample_t *out);

#endif
