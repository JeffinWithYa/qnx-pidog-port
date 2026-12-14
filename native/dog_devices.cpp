// SPDX-License-Identifier: MIT
#include "dog_devices.hpp"
#include <algorithm>
#include <stdexcept>

namespace dog {
using namespace std::chrono_literals;

int signed_axis(const ImuPacket& packet, unsigned axis)
{
    int word = packet.at(2 * axis) | (packet.at(2 * axis + 1) << 8);
    return word >= 0x8000 ? word - 0x10000 : word;
}

void initialize_imu(Board& board)
{
    if (board.imu_id() != 0x61) throw std::runtime_error("unexpected SH3001 identity");
    auto set = [&](std::uint8_t reg, std::uint8_t value) {
        const std::uint8_t data[]{reg, value};
        board.write(0x36, data, sizeof(data));
    };
    auto get = [&](std::uint8_t reg) {
        std::uint8_t value{};
        board.read_register(0x36, reg, &value, 1);
        return value;
    };
    // Match the kit's SH3001 initialization and the scale used by pidog.conf.
    set(0x36, 0x73);
    board.pause(50ms);
    for (auto value : {0x02, 0xc1, 0xc2, 0x00, 0x18, 0x00}) set(0x36, value);
    board.pause(10ms);
    set(0x22, get(0x22) | 1);
    set(0x23, 1); // 500 Hz
    set(0x25, 5); // +/-2 g
    set(0x26, (get(0x26) & 0x17) | 0x20);
    set(0x28, get(0x28) | 1);
    set(0x29, 1);
    for (auto reg : {0x8f, 0x9f, 0xaf}) set(reg, 6); // +/-2000 degrees/s
    set(0x2b, get(0x2b) & 0xe3);
    set(0x20, (get(0x20) & 0x4f) | 0xb0);
    board.pause(20ms);
    if ((get(0x25) & 7) != 5) throw std::runtime_error("SH3001 range setup failed");
}

std::optional<double> i2c_range_cm(Board& board)
{
    const std::uint8_t trigger = 1;
    board.write(0x57, &trigger, 1);
    board.pause(200ms);
    std::uint8_t bytes[3]{};
    board.read_register(0x57, 0, bytes, 3);
    const unsigned raw = (bytes[0] << 16) | (bytes[1] << 8) | bytes[2];
    if (!raw) return std::nullopt;
    return raw / 10000.0;
}

Plane led_plane(Color color, unsigned plane)
{
    Plane packet{};
    packet[0] = 0x20 + 0x10 * plane;
    // Two empty matrix columns precede the eleven brightness values.
    std::fill(packet.begin() + 3, packet.end(), color.at(plane));
    return packet;
}

void show_color(Board& board, Color color)
{
    const std::uint8_t page[]{0xfd, 0};
    board.write(0x74, page, sizeof(page));
    for (unsigned plane = 0; plane < color.size(); ++plane) {
        const auto packet = led_plane(color, plane);
        board.write(0x74, packet.data(), packet.size());
    }
}

void initialize_lights(Board& board)
{
    auto set = [&](std::uint8_t reg, std::uint8_t value) {
        const std::uint8_t data[]{reg, value};
        board.write(0x74, data, sizeof(data));
    };
    // SLED1735 Type 3 wiring. Keep the display off until both pages are clear.
    set(0xfd, 0x0b);
    set(0x0a, 0);
    set(0x01, 0x10);
    set(0x0d, 0xe4);
    set(0x0e, 1);
    set(0x14, 0x44);
    set(0x15, 0x84);
    set(0x0f, 0x99);
    for (auto page : {0, 1}) {
        set(0xfd, page);
        for (unsigned reg = 0; reg < 0xb3; ++reg) set(reg, 0);
    }
    set(0xfd, 0x0d);
    constexpr std::array<std::uint8_t, 64> vaf{
        0x50,0x55,0x55,0x55, 0,0,0,0, 0,0,0,0, 0x15,0x54,0x55,0x55,
        0,0,0,0, 0,0,0,0, 0x55,0x05,0x55,0x55, 0,0,0,0,
        0,0,0,0, 0x55,0x55,0x41,0x55, 0,0,0,0, 0,0,0,0,
        0x55,0x55,0x55,0x50
    };
    for (unsigned reg = 0; reg < vaf.size(); ++reg) set(reg, vaf[reg]);
    set(0xfd, 0x0b);
    set(0x0a, 1);
    // Follow the kit's wake-up sequence on both frame pages. Enable the
    // channels in normal mode, then start with every PWM value at zero.
    for (auto page : {0, 1}) {
        set(0xfd, page);
        for (unsigned reg = 0; reg < 0x10; ++reg) set(reg, 0xff);
        for (unsigned reg = 0x20; reg < 0xa0; ++reg) set(reg, 0);
    }
}
} // namespace dog
