// SPDX-License-Identifier: MIT
// Copyright JeffinWithYa 2026
#include "ov5647_sensor.h"

#include <assert.h>
#include <errno.h>
#include <math.h>
#include <stdio.h>

struct fake_camera {
    uint8_t regs[65536];
    unsigned writes;
    int failed_read;
    int failed_write;
};

static int read_reg(void *context, uint16_t reg, uint8_t *value)
{
    struct fake_camera *sensor = context;
    if (reg == sensor->failed_read) return EIO;
    *value = sensor->regs[reg];
    return 0;
}

static int write_reg(void *context, uint16_t reg, uint8_t value)
{
    struct fake_camera *sensor = context;
    ++sensor->writes;
    if (reg == sensor->failed_write) return EIO;
    /* Group hold drops a queued exposure group when a gain group follows. */
    assert(reg != 0x3208);
    sensor->regs[reg] = value;
    return 0;
}

static unsigned word(const struct fake_camera *sensor, uint16_t reg)
{
    return ((unsigned)sensor->regs[reg] << 8) | sensor->regs[reg + 1];
}

int main(void)
{
    struct fake_camera sensor = {.failed_read = -1, .failed_write = -1};
    struct ov5647_bus bus = {&sensor, read_reg, write_reg};

    assert(ov5647_configure(&bus) == ENODEV);
    assert(sensor.writes == 0);
    sensor.regs[0x300a] = 0x56;
    sensor.regs[0x300b] = 0x47;
    sensor.failed_read = 0x300b;
    assert(ov5647_configure(&bus) == EIO);
    assert(sensor.writes == 0);
    sensor.failed_read = -1;

    /* Fail partway through mode setup, then retry on the same sensor. */
    sensor.failed_write = 0x380f;
    assert(ov5647_configure(&bus) == EIO);
    assert(sensor.regs[0x4800] == 0x25 && sensor.regs[0x0100] == 0);
    sensor.failed_write = -1;
    assert(ov5647_configure(&bus) == 0);
    assert(word(&sensor, 0x3808) == OV5647_FRAME_WIDTH);
    assert(word(&sensor, 0x380a) == OV5647_FRAME_HEIGHT);
    assert(word(&sensor, 0x3804) - word(&sensor, 0x3800) + 1 == OV5647_FRAME_WIDTH + 8);
    assert(word(&sensor, 0x3806) - word(&sensor, 0x3802) + 1 == OV5647_FRAME_HEIGHT + 8);
    assert(sensor.regs[0x3811] == 5 && sensor.regs[0x3813] == 2);  /* ISP BGGR phase */
    assert(sensor.regs[0x503d] == 0);  /* Test-pattern generator is off. */
    assert(sensor.regs[0x4800] == 0x25 && sensor.regs[0x0100] == 0);

    assert(ov5647_start(&bus) == 0);
    assert(sensor.regs[0x4800] == 0x24 && sensor.regs[0x0100] == 1);
    assert(sensor.regs[0x3503] == 0);

    /* A failed update must not switch off the existing automatic control.
     * Preserve the VTS and gain delay bits through every transition.
     */
    sensor.regs[0x3503] = 0x24;
    sensor.failed_write = 0x3502;
    assert(ov5647_set_exposure_us(&bus, 10000) == EIO);
    assert(sensor.regs[0x3503] == 0x24);
    sensor.failed_write = -1;
    assert(ov5647_set_exposure_us(&bus, OV5647_EXPOSURE_MIN_US) == 0);
    assert(word(&sensor, 0x3501) == (4 << 4));
    assert(ov5647_set_exposure_us(&bus, 10000) == 0);
    assert(word(&sensor, 0x3501) == (360 << 4));
    assert(ov5647_set_exposure_us(&bus, OV5647_EXPOSURE_MAX_US) == 0);
    assert(word(&sensor, 0x3501) == (1195 << 4) && sensor.regs[0x3503] == 0x25);
    assert(ov5647_set_gain16(&bus, OV5647_GAIN_MAX16) == 0);
    assert(word(&sensor, 0x350a) == 1023 && sensor.regs[0x3503] == 0x27);
    assert(word(&sensor, 0x3501) == (1195 << 4));
    assert(ov5647_set_manual_controls(&bus, false, true) == 0 && sensor.regs[0x3503] == 0x26);
    assert(ov5647_set_manual_controls(&bus, false, false) == 0 && sensor.regs[0x3503] == 0x24);
    unsigned writes = sensor.writes;
    assert(ov5647_set_gain16(&bus, 15) == ERANGE && ov5647_set_gain16(&bus, 1024) == ERANGE);
    assert(ov5647_set_exposure_us(&bus, 0) == ERANGE);
    assert(ov5647_set_total_exposure(&bus, OV5647_EXPOSURE_MIN_US - 1) == ERANGE);
    assert(ov5647_set_total_exposure(&bus, OV5647_TOTAL_EXPOSURE_MAX_US * 1.01) == ERANGE);
    assert(ov5647_set_total_exposure(&bus, NAN) == ERANGE);
    assert(ov5647_set_exposure_us(&bus, UINT32_MAX) == ERANGE && sensor.writes == writes);

    /* Integration time covers the total before analogue gain rises. */
    assert(ov5647_set_total_exposure(&bus, OV5647_EXPOSURE_MIN_US) == 0);
    assert(word(&sensor, 0x3501) == (4 << 4) && word(&sensor, 0x350a) == 16);
    assert(ov5647_set_total_exposure(&bus, 10000) == 0);
    assert(word(&sensor, 0x3501) == (360 << 4) && word(&sensor, 0x350a) == 16);
    assert(ov5647_set_total_exposure(&bus, 50000) == 0);
    assert(word(&sensor, 0x3501) == (1151 << 4) && word(&sensor, 0x350a) == 25);
    assert(ov5647_set_total_exposure(&bus, OV5647_TOTAL_EXPOSURE_MAX_US) == 0);
    assert(word(&sensor, 0x3501) == (1195 << 4) && word(&sensor, 0x350a) == OV5647_AUTO_GAIN_MAX16);

    /* Apply a correction, then wait four frames for the ISP to measure it. */
    struct ov5647_exposure loop = {20000, 0};
    assert(!ov5647_exposure_step(&loop, 1.02) && loop.total_us == 20000);
    assert(ov5647_exposure_step(&loop, 2.0) && loop.total_us == 40000);
    ov5647_exposure_applied(&loop);
    for (int frame = 0; frame < 4; ++frame) assert(!ov5647_exposure_step(&loop, 2.0));
    assert(ov5647_exposure_step(&loop, 0.25) && loop.total_us == 10000);
    assert(!ov5647_exposure_step(&loop, 0.0) && !ov5647_exposure_step(&loop, NAN));
    assert(ov5647_exposure_step(&loop, 1e9) && loop.total_us == OV5647_TOTAL_EXPOSURE_MAX_US);
    assert(!ov5647_exposure_step(&loop, 2.0));
    assert(ov5647_exposure_step(&loop, 1e-9) && loop.total_us == OV5647_EXPOSURE_MIN_US);
    /* The standby command must still run if disabling the clock fails. */
    sensor.failed_write = 0x4800;
    assert(ov5647_stop(&bus) == EIO);
    assert(sensor.regs[0x0100] == 0);
    sensor.failed_write = -1;
    assert(ov5647_stop(&bus) == 0);
    assert(sensor.regs[0x4800] == 0x25);
    puts("OV5647 sensor register tests passed");
    return 0;
}
