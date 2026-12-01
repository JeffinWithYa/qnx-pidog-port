// SPDX-License-Identifier: MIT
#pragma once

#include <cstdint>

inline std::int16_t signed_le16(const std::uint8_t* bytes) {
    const int word = bytes[0] | (static_cast<int>(bytes[1]) << 8);
    return static_cast<std::int16_t>(word >= 0x8000 ? word - 0x10000 : word);
}
