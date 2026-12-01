// SPDX-License-Identifier: MIT
#pragma once

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstdint>

inline int fixture_read(std::uint8_t reg, std::uint8_t* data, unsigned count) {
    if (reg == 0x0f && count == 1) {
        data[0] = 0x61;
        return 0;
    }
    if (reg == 0x00 && count == 12) {
        constexpr std::array<std::uint8_t, 12> frame{
            0x00, 0x80, 0xff, 0x7f, 0xff, 0xff, 0x01, 0x00, 0x00, 0xff, 0x00, 0x00
        };
        std::copy(frame.begin(), frame.end(), data);
        return 0;
    }
    return EINVAL;
}
