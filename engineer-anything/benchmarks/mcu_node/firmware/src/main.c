/* EA-ENV-01 environmental monitor firmware (bare-metal CMSIS, STM32F411CEU6 @ 16 MHz HSI).
 *
 * Board pin map (see ../design.json):
 *   PA2/PA3  USART2 TX/RX (AF7)  -> J3 UART header, 115200 8N1 JSON telemetry
 *   PB6/PB7  I2C1 SCL/SDA (AF4)  -> SHT45 @ 0x44, external 4.7k pull-ups, 100 kHz
 *   PC13     status LED, active LOW (PC13 may only sink ~3 mA: 1k series -> ~1.3 mA)
 *   PB0      alarm LED, active HIGH (fail-safe indicator: ALARM or FAULT)
 *   PA0      ACK button to GND, internal pull-up, 30 ms debounce
 *   IWDG     ~2.0 s timeout (LSI 32 kHz / 32 / 2000), refreshed once per main-loop pass
 * UART commands (line based): "WDTTEST" stops refreshing the watchdog (field self-test of reset path).
 */
#include <stdbool.h>
#include <stdint.h>

#include "stm32f4xx.h"
#include "monitor.h"
#include "sht45.h"

#ifndef FW_VERSION
#define FW_VERSION "dev"
#endif

#define HSI_HZ 16000000u
#define UART_BAUD 115200u
#define SAMPLE_PERIOD_MS 1000u
#define I2C_TIMEOUT_LOOPS 20000u

static volatile uint32_t g_ms;

void SysTick_Handler(void) { g_ms++; }

static uint32_t millis(void) { return g_ms; }

static void delay_ms(uint32_t ms)
{
    uint32_t start = millis();
    while ((millis() - start) < ms) {
        __WFI();
    }
}

/* ---------------------------------------------------------------- GPIO helpers */
static void gpio_mode(GPIO_TypeDef *port, uint32_t pin, uint32_t mode, uint32_t af)
{
    port->MODER = (port->MODER & ~(3u << (pin * 2u))) | (mode << (pin * 2u));
    if (mode == 2u) {
        volatile uint32_t *afr = &port->AFR[pin >> 3];
        uint32_t shift = (pin & 7u) * 4u;
        *afr = (*afr & ~(0xFu << shift)) | (af << shift);
    }
}

static void gpio_pull(GPIO_TypeDef *port, uint32_t pin, uint32_t pupd)
{
    port->PUPDR = (port->PUPDR & ~(3u << (pin * 2u))) | (pupd << (pin * 2u));
}

static void led_status(bool on) { GPIOC->BSRR = on ? (1u << (13u + 16u)) : (1u << 13u); } /* active low */
static void led_alarm(bool on) { GPIOB->BSRR = on ? (1u << 0u) : (1u << (0u + 16u)); }
static bool button_pressed(void) { return (GPIOA->IDR & (1u << 0u)) == 0u; }

/* ---------------------------------------------------------------- USART2 */
static void uart_init(void)
{
    gpio_mode(GPIOA, 2u, 2u, 7u);
    gpio_mode(GPIOA, 3u, 2u, 7u);
    gpio_pull(GPIOA, 3u, 1u); /* idle-high RX when the header is unplugged */
    USART2->BRR = (HSI_HZ + UART_BAUD / 2u) / UART_BAUD; /* 139 -> 115108 baud, -0.08 % */
    USART2->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

static void uart_write(const char *s)
{
    while (*s) {
        while ((USART2->SR & USART_SR_TXE) == 0u) {
        }
        USART2->DR = (uint8_t)*s++;
    }
    while ((USART2->SR & USART_SR_TC) == 0u) {
    }
}

/* Non-blocking line reader; returns true when a full line is available in buf. */
static bool uart_poll_line(char *buf, uint32_t cap, uint32_t *len)
{
    while (USART2->SR & USART_SR_RXNE) {
        char c = (char)(USART2->DR & 0xFFu);
        if (c == '\r' || c == '\n') {
            if (*len > 0u) {
                buf[*len] = '\0';
                return true;
            }
        } else if (*len + 1u < cap) {
            buf[(*len)++] = c;
        } else {
            *len = 0u; /* overlong garbage: drop */
        }
    }
    return false;
}

/* ---------------------------------------------------------------- I2C1 (RM0383 sec. 18, polling) */
typedef enum { I2C_OK = 0, I2C_TIMEOUT, I2C_NACK } i2c_status_t;

static void i2c_init(void)
{
    gpio_mode(GPIOB, 6u, 2u, 4u);
    gpio_mode(GPIOB, 7u, 2u, 4u);
    GPIOB->OTYPER |= (1u << 6u) | (1u << 7u); /* open drain; pull-ups are on the board */
    I2C1->CR1 = I2C_CR1_SWRST;
    I2C1->CR1 = 0u;
    I2C1->CR2 = HSI_HZ / 1000000u;       /* FREQ = 16 MHz (APB1 = HSI, no prescaler) */
    I2C1->CCR = HSI_HZ / (2u * 100000u); /* standard mode 100 kHz -> 80 */
    I2C1->TRISE = HSI_HZ / 1000000u + 1u; /* 1000 ns max rise time -> 17 */
    I2C1->CR1 = I2C_CR1_PE;
}

static i2c_status_t i2c_wait(uint32_t flag)
{
    for (uint32_t n = 0; n < I2C_TIMEOUT_LOOPS; n++) {
        uint32_t sr1 = I2C1->SR1;
        if (sr1 & I2C_SR1_AF) {
            I2C1->SR1 = ~I2C_SR1_AF;
            I2C1->CR1 |= I2C_CR1_STOP;
            return I2C_NACK;
        }
        if (sr1 & flag) {
            return I2C_OK;
        }
    }
    I2C1->CR1 |= I2C_CR1_STOP;
    return I2C_TIMEOUT;
}

static i2c_status_t i2c_start(uint8_t addr_rw)
{
    I2C1->CR1 |= I2C_CR1_START;
    i2c_status_t st = i2c_wait(I2C_SR1_SB);
    if (st != I2C_OK) {
        return st;
    }
    I2C1->DR = addr_rw;
    st = i2c_wait(I2C_SR1_ADDR);
    if (st != I2C_OK) {
        return st;
    }
    (void)I2C1->SR1;
    (void)I2C1->SR2; /* clears ADDR */
    return I2C_OK;
}

static i2c_status_t i2c_write(uint8_t addr, const uint8_t *data, uint32_t n)
{
    i2c_status_t st = i2c_start((uint8_t)(addr << 1));
    for (uint32_t i = 0; st == I2C_OK && i < n; i++) {
        I2C1->DR = data[i];
        st = i2c_wait(I2C_SR1_TXE);
    }
    if (st == I2C_OK) {
        st = i2c_wait(I2C_SR1_BTF);
        I2C1->CR1 |= I2C_CR1_STOP;
    }
    return st;
}

static i2c_status_t i2c_read(uint8_t addr, uint8_t *data, uint32_t n)
{
    I2C1->CR1 |= I2C_CR1_ACK;
    i2c_status_t st = i2c_start((uint8_t)((addr << 1) | 1u));
    for (uint32_t i = 0; st == I2C_OK && i < n; i++) {
        if (i == n - 1u) {
            I2C1->CR1 &= ~I2C_CR1_ACK; /* NACK the final byte, then STOP */
            I2C1->CR1 |= I2C_CR1_STOP;
        }
        st = i2c_wait(I2C_SR1_RXNE);
        if (st == I2C_OK) {
            data[i] = (uint8_t)I2C1->DR;
        }
    }
    return st;
}

static bool sht45_measure(sht45_sample_t *out)
{
    const uint8_t cmd = SHT45_CMD_MEASURE_HIGH;
    uint8_t frame[6];
    if (i2c_write(SHT45_ADDR, &cmd, 1u) != I2C_OK) {
        return false;
    }
    delay_ms(SHT45_MEASURE_WAIT_MS);
    if (i2c_read(SHT45_ADDR, frame, sizeof frame) != I2C_OK) {
        return false;
    }
    return sht45_decode(frame, out);
}

/* ---------------------------------------------------------------- watchdog */
static void iwdg_init(void)
{
    IWDG->KR = 0x5555u; /* unlock PR/RLR */
    IWDG->PR = 3u;      /* /32 -> 1 kHz tick from 32 kHz LSI */
    IWDG->RLR = 2000u;  /* ~2.0 s (LSI tolerance applies) */
    IWDG->KR = 0xAAAAu;
    IWDG->KR = 0xCCCCu; /* start; cannot be stopped until reset */
}

static void iwdg_kick(void) { IWDG->KR = 0xAAAAu; }

static const char *reset_reason(void)
{
    uint32_t csr = RCC->CSR;
    RCC->CSR |= RCC_CSR_RMVF;
    if (csr & RCC_CSR_IWDGRSTF) return "iwdg";
    if (csr & RCC_CSR_SFTRSTF) return "software";
    if (csr & RCC_CSR_PORRSTF) return "power-on";
    if (csr & RCC_CSR_PINRSTF) return "pin";
    return "unknown";
}

/* ---------------------------------------------------------------- main */
int main(void)
{
    RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_GPIOBEN | RCC_AHB1ENR_GPIOCEN;
    RCC->APB1ENR |= RCC_APB1ENR_USART2EN | RCC_APB1ENR_I2C1EN;
    (void)RCC->APB1ENR;

    SysTick_Config(HSI_HZ / 1000u);
    gpio_mode(GPIOC, 13u, 1u, 0u);
    gpio_mode(GPIOB, 0u, 1u, 0u);
    gpio_mode(GPIOA, 0u, 0u, 0u);
    gpio_pull(GPIOA, 0u, 1u);
    led_status(false);
    led_alarm(false);
    uart_init();
    i2c_init();
    const char *why = reset_reason();
    iwdg_init();

    uart_write("{\"evt\":\"boot\",\"fw\":\"" FW_VERSION "\",\"board\":\"EA-ENV-01\",\"reset\":\"");
    uart_write(why);
    uart_write("\"}\n");

    const mon_config_t cfg = { .alarm_on_centi = 3000, .alarm_off_centi = 2900, .fault_limit = 3u };
    monitor_t mon;
    monitor_init(&mon, &cfg);

    char line[96];
    char rx[16];
    uint32_t rx_len = 0, seq = 0;
    uint32_t next_sample = millis(), last_blink = millis(), btn_since = 0;
    bool blink = false, btn_latched = false, wdt_test = false;

    for (;;) {
        uint32_t now = millis();

        if ((int32_t)(now - next_sample) >= 0) {
            next_sample += SAMPLE_PERIOD_MS;
            sht45_sample_t s;
            if (sht45_measure(&s)) {
                monitor_on_sample(&mon, &s);
            } else {
                monitor_on_failure(&mon);
                i2c_init(); /* recover a wedged peripheral before the next attempt */
            }
            if (monitor_format(&mon, seq++, line, sizeof line)) {
                uart_write(line);
            }
        }

        /* Debounced ACK button: one event per press */
        if (button_pressed()) {
            if (btn_since == 0u) {
                btn_since = now | 1u;
            } else if (!btn_latched && (now - btn_since) >= 30u) {
                btn_latched = true;
                monitor_ack(&mon);
                uart_write("{\"evt\":\"ack\"}\n");
            }
        } else {
            btn_since = 0u;
            btn_latched = false;
        }

        if (uart_poll_line(rx, sizeof rx, &rx_len)) {
            rx_len = 0;
            if (rx[0] == 'W' && rx[1] == 'D' && rx[2] == 'T' && rx[3] == 'T' && rx[4] == 'E' &&
                rx[5] == 'S' && rx[6] == 'T' && rx[7] == '\0') {
                uart_write("{\"evt\":\"wdt_test\",\"expect\":\"reset<=2.1s\"}\n");
                wdt_test = true;
            }
        }

        /* LEDs: status heartbeat 1 Hz (OK), solid (ALARM), 5 Hz (FAULT); alarm LED is fail-safe */
        uint32_t period = mon.state == MON_FAULT ? 100u : 500u;
        if ((now - last_blink) >= period) {
            last_blink = now;
            blink = !blink;
        }
        led_status(mon.state == MON_ALARM ? true : blink);
        led_alarm(monitor_alarm_output(&mon));

        if (!wdt_test) {
            iwdg_kick();
        }
        __WFI(); /* SysTick wakes us every 1 ms */
    }
}
