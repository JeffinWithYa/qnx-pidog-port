// SPDX-License-Identifier: MIT
// Copyright JeffinWithYa 2026
#ifndef _QNX_SOURCE
#define _QNX_SOURCE 1
#endif
#include "ov5647_link.hpp"
#include "ov5647_sensor.h"

#include <cerrno>
#include <cstdio>
#include <cstring>
#include <sys/mman.h>
#include <sys/utsname.h>
#include <time.h>

namespace {
using Register = volatile std::uint32_t;

// RP1 PCIe BAR1 and clock/CSI blocks on the Raspberry Pi 5 QNX BSP.
// Peripheral addresses: Raspberry Pi's rp1.dtsi, rp1_csi0/rp1_csi1.
constexpr std::uint64_t rp1 = 0x1f00000000ULL;
constexpr std::size_t register_span = 0x100;
constexpr unsigned ch0_control = 0x28, ch0_frame_size = 0x40;
constexpr unsigned phy_version = 0x00, lanes = 0x04, shutdownz = 0x40, resetz = 0x44;
constexpr unsigned test0 = 0x50, test1 = 0x54;
constexpr unsigned test_clock = 2, test_clear = 1, test_enable = 1 << 16, test_data = 0xff;
// Synopsys D-PHY test register 0x44, HSFREQRANGE field in bits [6:1].
// The RP1 D-PHY rate table assigns 400..449 Mb/s to code 6 and 900..949 to 10.
constexpr unsigned range_address = 0x44, sensor_range = 6 << 1, stock_range = 10 << 1;

std::uint32_t read_reg(Register* base, unsigned offset) { return base[offset / 4]; }
void write_reg(Register* base, unsigned offset, std::uint32_t value)
{
    base[offset / 4] = value;
    // Complete each device write before the next test-clock edge.
    __asm__ volatile("dsb sy" ::: "memory");
}

void set_bits(Register* base, unsigned offset, unsigned mask, unsigned value)
{
    write_reg(base, offset, (read_reg(base, offset) & ~mask) | (value & mask));
}

void delay_us(long micros)
{
    struct timespec delay{0, micros * 1000};
    while (nanosleep(&delay, &delay) == -1 && errno == EINTR) {}
}

Register* map_block(std::uint64_t offset, int protection)
{
    void* p = mmap(nullptr, register_span, protection | PROT_NOCACHE,
                   MAP_SHARED | MAP_PHYS, -1, static_cast<off_t>(rp1 + offset));
    return p == MAP_FAILED ? nullptr : static_cast<Register*>(p);
}
} // namespace

int Ov5647Link::open(const char* i2c_path)
{
    if (phy_) return EBUSY;
    struct utsname board{};
    if (uname(&board) < 0) return errno;
    if (std::strcmp(board.machine, "RaspberryPi5") || !i2c_path) return ENOTSUP;
    std::uint64_t csi_base;
    if (std::strcmp(i2c_path, "/dev/i2c4") == 0) csi_base = 0x128000; // CAM1
    else if (std::strcmp(i2c_path, "/dev/i2c6") == 0) csi_base = 0x110000; // CAM0
    else return ENOTSUP;
    receiver_ = map_block(csi_base, PROT_READ);
    if (!receiver_) return errno;
    phy_ = map_block(csi_base + 0x4000, PROT_READ | PROT_WRITE);
    if (!phy_) {
        const int error = errno;
        close();
        return error;
    }
    return 0;
}

bool Ov5647Link::capture_active() const
{
    const unsigned channel = read_reg(receiver_, ch0_control);
    const unsigned geometry = (OV5647_FRAME_HEIGHT << 16) | OV5647_FRAME_WIDTH;
    return (read_reg(phy_, lanes) & 3) == 1 && (read_reg(phy_, shutdownz) & 1) &&
           (read_reg(phy_, resetz) & 1) && (channel & 1) &&
           ((channel >> 5) & 3) == 0 && ((channel >> 7) & 0x3f) == 0x2b &&
           read_reg(receiver_, ch0_frame_size) == geometry;
}

void Ov5647Link::select_range(std::uint8_t range)
{
    const unsigned reset = read_reg(phy_, resetz), enable = read_reg(phy_, shutdownz);
    write_reg(phy_, resetz, 0);
    write_reg(phy_, shutdownz, 0);

    // Latch the register address on a falling clock edge with TESTEN high.
    // Latch the new value on a rising edge after releasing TESTEN.
    set_bits(phy_, test0, test_clock, test_clock);
    set_bits(phy_, test1, test_enable, 0);
    set_bits(phy_, test0, test_clear, test_clear);
    delay_us(20);
    set_bits(phy_, test0, test_clear, 0);
    delay_us(20);
    set_bits(phy_, test1, test_data, range_address);
    set_bits(phy_, test1, test_enable, test_enable);
    set_bits(phy_, test0, test_clock, 0);
    set_bits(phy_, test1, test_enable, 0);
    set_bits(phy_, test1, test_data, range);
    set_bits(phy_, test0, test_clock, test_clock);
    delay_us(10);
    write_reg(phy_, shutdownz, enable);
    delay_us(10);
    write_reg(phy_, resetz, reset);
    delay_us(30);
}

int Ov5647Link::start()
{
    if (!phy_) return ENODEV;
    const unsigned version = read_reg(phy_, phy_version);
    const unsigned major = version >> 24, minor = (version >> 16) & 255, patch = (version >> 8) & 255;
    if (major != '1' || minor < '0' || minor > '9' || patch < '0' || patch > '9') return ENOTSUP;
    // The service calls start_preview before it arms the platform's CSI channel.
    if (!capture_active()) return EAGAIN;
    const unsigned data = read_reg(phy_, test1) & (test_enable | test_data);
    if (data != sensor_range && data != stock_range) {
        std::fprintf(stderr, "OV5647 receiver unavailable (CSI control 0x%x, frame size 0x%x, PHY test 0x%x)\n",
                     read_reg(receiver_, ch0_control), read_reg(receiver_, ch0_frame_size), data);
        return ENOTSUP;
    }
    // The platform loads the stock range whenever it arms the receiver. The
    // sensor range without our adjustment is left from a service that exited
    // mid-stream, so wait for this stream's arming.
    if (data == sensor_range && !adjusted_) return EAGAIN;
    if (data == stock_range) {
        select_range(sensor_range);
        adjusted_ = true;
    }
    return 0;
}

int Ov5647Link::stop()
{
    if (adjusted_ && capture_active() &&
        (read_reg(phy_, test1) & (test_enable | test_data)) == sensor_range) {
        select_range(stock_range);
    }
    // When the service has already stopped the PHY, its next start loads the range.
    adjusted_ = false;
    return 0;
}

void Ov5647Link::close()
{
    stop();
    if (phy_) munmap(const_cast<std::uint32_t*>(phy_), register_span);
    if (receiver_) munmap(const_cast<std::uint32_t*>(receiver_), register_span);
    receiver_ = nullptr;
    phy_ = nullptr;
}
