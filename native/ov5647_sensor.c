// SPDX-License-Identifier: MIT AND Apache-2.0
// Copyright JeffinWithYa 2026
#define _POSIX_C_SOURCE 200809L
#include "ov5647_sensor.h"

#include <errno.h>
#include <stddef.h>
#include <time.h>

struct setting {
    uint16_t reg;
    uint8_t value;
};

/*
 * Register data adapted from Espressif's 2-lane RAW10 1080p mode.
 * Copyright 2025 Espressif Systems (Shanghai) CO LTD, Apache-2.0.
 * https://github.com/espressif/esp-video-components/blob/8dd52950bfcb8767aeebdb86d49e5dae73bb0ba6/esp_cam_sensor/sensors/ov5647/private_include/ov5647_mipi_2lane_24Minput_1920x1080_raw10_30fps.h
 *
 * The Pi 5 receiver exposes a 1536x864 mode. Remove 192 columns per
 * side and 108 rows per edge from the original sensor window. Both
 * offsets are even. Shift the output one more column to align the first
 * photosite with the Pi 5 ISP's BGGR order without mirroring the scene.
 * Keep the line and frame periods unchanged and leave the clock lane in
 * LP-11 until start().
 *
 * The Pi 5 ISP owns white balance and always subtracts a 10-bit black
 * level of 64. Disable the sensor's AWB, lens correction and debug
 * outputs, and raise its black-level target to the same 64 counts.
 */
static const struct setting mode[] = {
    /* PLL and two-lane RAW10 serializer */
    {0x3034, 0x1a}, {0x3035, 0x21}, {0x3036, 0x62}, {0x303c, 0x11},
    {0x3106, 0xf5}, {0x3821, 0x02}, {0x3820, 0x00}, {0x3827, 0xec},
    {0x370c, 0x03}, {0x3612, 0x5b}, {0x3618, 0x04}, {0x5000, 0x06},
    {0x5001, 0x00}, {0x5003, 0x08}, {0x5a00, 0x08},
    {0x3000, 0x00}, {0x3001, 0x00}, {0x3002, 0x00}, {0x3016, 0x08},
    {0x3017, 0xe0}, {0x3018, 0x44}, {0x301c, 0xf8}, {0x301d, 0xf0},
    {0x3a18, 0x03}, {0x3a19, 0xff}, {0x3c00, 0x40}, {0x3b07, 0x0c},

    /* HTS = 2271 pixel clocks; VTS = 1199 lines. Use unit sampling. */
    {0x380c, 0x08}, {0x380d, 0xdf}, {0x380e, 0x04}, {0x380f, 0xaf},
    {0x3814, 0x11}, {0x3815, 0x11}, {0x3708, 0x64}, {0x3709, 0x12},
    /* Active sensor window (540,542)..(2083,1413), output 1536x864. */
    {0x3808, 0x06}, {0x3809, 0x00}, {0x380a, 0x03}, {0x380b, 0x60},
    {0x3800, 0x02}, {0x3801, 0x1c}, {0x3802, 0x02}, {0x3803, 0x1e},
    {0x3804, 0x08}, {0x3805, 0x23}, {0x3806, 0x05}, {0x3807, 0x85},
    {0x3811, 0x05}, {0x3813, 0x02},

    /* Analog readout and black-level compensation */
    {0x3630, 0x2e}, {0x3632, 0xe2}, {0x3633, 0x23}, {0x3634, 0x44},
    {0x3636, 0x06}, {0x3620, 0x64}, {0x3621, 0xe0}, {0x3600, 0x37},
    {0x3704, 0xa0}, {0x3703, 0x5a}, {0x3715, 0x78}, {0x3717, 0x01},
    {0x3731, 0x02}, {0x370b, 0x60}, {0x3705, 0x1a}, {0x3f05, 0x02},
    {0x3f06, 0x10}, {0x3f01, 0x0a},
    /* Auto exposure and gain. 50/60 Hz steps for 81.67 MHz and HTS 2271. */
    {0x3a08, 0x01}, {0x3a09, 0x67}, {0x3a0a, 0x01}, {0x3a0b, 0x2b},
    {0x3a0d, 0x03}, {0x3a0e, 0x03}, {0x3a0f, 0x58}, {0x3a10, 0x50},
    {0x3a1b, 0x58}, {0x3a1e, 0x50}, {0x3a11, 0x60}, {0x3a1f, 0x28},
    {0x4001, 0x02}, {0x4004, 0x04}, {0x4000, 0x09}, {0x4009, 0x40},
    {0x4837, 0x19},
    {0x3503, 0x00}, {0x503d, 0x00},  /* automatic AEC/AGC, real photosites */
    {0x4800, 0x25}
};

int ov5647_probe(const struct ov5647_bus *bus)
{
    uint8_t high, low;
    if (!bus || !bus->read_reg) return EINVAL;
    int rc = bus->read_reg(bus->context, 0x300a, &high);
    if (rc) return rc;
    rc = bus->read_reg(bus->context, 0x300b, &low);
    if (rc) return rc;
    return high == 0x56 && low == 0x47 ? 0 : ENODEV;
}

int ov5647_stop(const struct ov5647_bus *bus)
{
    if (!bus || !bus->write_reg) return EINVAL;
    /* Attempt standby even if disabling the MIPI clock failed. */
    int clock_rc = bus->write_reg(bus->context, 0x4800, 0x25);
    int standby_rc = bus->write_reg(bus->context, 0x0100, 0x00);
    return clock_rc ? clock_rc : standby_rc;
}

int ov5647_configure(const struct ov5647_bus *bus)
{
    if (!bus || !bus->write_reg) return EINVAL;
    int rc = ov5647_probe(bus);
    if (rc) return rc;
    rc = ov5647_stop(bus);
    if (rc) return rc;
    rc = bus->write_reg(bus->context, 0x0103, 0x01);
    if (rc) return rc;
    struct timespec delay = {0, 10000000L};
    while (nanosleep(&delay, &delay) < 0) {
        if (errno != EINTR) return errno;
    }
    for (size_t i = 0; i < sizeof(mode) / sizeof(mode[0]); ++i) {
        rc = bus->write_reg(bus->context, mode[i].reg, mode[i].value);
        if (rc) {
            ov5647_stop(bus);
            return rc;
        }
    }
    return 0;
}

int ov5647_start(const struct ov5647_bus *bus)
{
    if (!bus || !bus->write_reg) return EINVAL;
    int rc = bus->write_reg(bus->context, 0x4800, 0x24);
    if (!rc) rc = bus->write_reg(bus->context, 0x0100, 0x01);
    if (rc) ov5647_stop(bus);
    return rc;
}

enum {
    MANUAL_CONTROL = 0x3503,
    MANUAL_EXPOSURE = 1,
    MANUAL_GAIN = 2
};

int ov5647_set_manual_controls(const struct ov5647_bus *bus,
                               bool manual_exposure, bool manual_gain)
{
    if (!bus || !bus->read_reg || !bus->write_reg) return EINVAL;
    uint8_t current;
    int rc = bus->read_reg(bus->context, MANUAL_CONTROL, &current);
    if (rc) return rc;
    uint8_t next = current & ~(MANUAL_EXPOSURE | MANUAL_GAIN);
    if (manual_exposure) next |= MANUAL_EXPOSURE;
    if (manual_gain) next |= MANUAL_GAIN;
    return next == current ? 0 : bus->write_reg(bus->context, MANUAL_CONTROL, next);
}

/* Write the live registers; the sensor applies them from the next frame.
 * Do not use group hold (0x3208): while streaming, launching a second group
 * before the sensor applies the first discards the first, so a gain update
 * sent right after an exposure update loses the exposure. Only select manual
 * operation after every value register is written.
 */
static int set_manual_value(const struct ov5647_bus *bus, uint8_t flag,
                            const struct setting *values, size_t count)
{
    if (!bus || !bus->read_reg || !bus->write_reg) return EINVAL;
    uint8_t current;
    int rc = bus->read_reg(bus->context, MANUAL_CONTROL, &current);
    if (rc) return rc;
    for (size_t i = 0; i < count; ++i) {
        rc = bus->write_reg(bus->context, values[i].reg, values[i].value);
        if (rc) return rc;
    }
    return current & flag ? 0 : bus->write_reg(bus->context, MANUAL_CONTROL, current | flag);
}

int ov5647_set_exposure_us(const struct ov5647_bus *bus, uint32_t microseconds)
{
    if (microseconds < OV5647_EXPOSURE_MIN_US || microseconds > OV5647_EXPOSURE_MAX_US)
        return ERANGE;
    /* Sensor integration in whole lines, with the four fractional bits zero.
     * HTS 2271, pixel clock 81 2/3 MHz, integration 4..VTS-4 lines.
     */
    const uint32_t lines = (microseconds * 245U + (3U * 2271U) / 2) / (3U * 2271U);
    const struct setting exposure[] = {
        {0x3500, (uint8_t)(lines >> 12)},
        {0x3501, (uint8_t)(lines >> 4)},
        {0x3502, (uint8_t)(lines << 4)}
    };
    return set_manual_value(bus, MANUAL_EXPOSURE, exposure, 3);
}

int ov5647_set_gain16(const struct ov5647_bus *bus, uint16_t gain16)
{
    if (gain16 < OV5647_GAIN_MIN16 || gain16 > OV5647_GAIN_MAX16) return ERANGE;
    const struct setting gain[] = {
        {0x350a, (uint8_t)(gain16 >> 8)},
        {0x350b, (uint8_t)gain16}
    };
    return set_manual_value(bus, MANUAL_GAIN, gain, 2);
}

int ov5647_set_total_exposure(const struct ov5647_bus *bus, double total_us)
{
    if (!(total_us >= OV5647_EXPOSURE_MIN_US && total_us <= OV5647_TOTAL_EXPOSURE_MAX_US))
        return ERANGE;
    /* Gain steps are 1/16; integration time in 27.8 us lines takes the rest. */
    uint32_t gain16 = (uint32_t)(total_us * OV5647_GAIN_MIN16 / OV5647_EXPOSURE_MAX_US);
    if ((double)gain16 * OV5647_EXPOSURE_MAX_US < total_us * OV5647_GAIN_MIN16) ++gain16;
    if (gain16 < OV5647_GAIN_MIN16) gain16 = OV5647_GAIN_MIN16;
    uint32_t microseconds = (uint32_t)(total_us * OV5647_GAIN_MIN16 / gain16 + 0.5);
    if (microseconds < OV5647_EXPOSURE_MIN_US) microseconds = OV5647_EXPOSURE_MIN_US;
    int rc = ov5647_set_exposure_us(bus, microseconds);
    return rc ? rc : ov5647_set_gain16(bus, (uint16_t)gain16);
}

/* A new exposure reaches the ISP's statistics within four frames. */
enum { EXPOSURE_PERIOD_FRAMES = 5 };

void ov5647_exposure_applied(struct ov5647_exposure *loop)
{
    loop->wait = EXPOSURE_PERIOD_FRAMES - 1;
}

bool ov5647_exposure_step(struct ov5647_exposure *loop, double correction)
{
    if (loop->wait > 0) {
        --loop->wait;
        return false;
    }
    /* The Raspberry Pi AGC holds its request within 2% of the previous one. */
    if (!(correction > 0) || (correction > 1 / 1.03 && correction < 1.03)) return false;
    double total = loop->total_us * correction;
    if (total < OV5647_EXPOSURE_MIN_US) total = OV5647_EXPOSURE_MIN_US;
    if (total > OV5647_TOTAL_EXPOSURE_MAX_US) total = OV5647_TOTAL_EXPOSURE_MAX_US;
    if (total == loop->total_us) return false;
    loop->total_us = total;
    return true;
}
