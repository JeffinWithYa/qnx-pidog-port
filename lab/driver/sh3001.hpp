// SPDX-License-Identifier: MIT
#pragma once

#include <decode.hpp>

#include <array>
#include <cerrno>
#include <cstdint>

struct ImuSample {
    std::uint16_t chip_id;
    std::int16_t accel[3];
    std::int16_t gyro[3];
};
static_assert(sizeof(ImuSample) == 14, "Keep the client and driver ABI in sync");

// read_register(reg, buffer, count) returns zero or a positive errno value.
template <typename ReadRegister>
int read_sample(ReadRegister read_register, ImuSample& result) {
    std::uint8_t id{};
    int status = read_register(0x0f, &id, 1);
    if (status != 0) return status;
    if (id != 0x61) return ENODEV;

    std::array<std::uint8_t, 12> bytes{};
    status = read_register(0x00, bytes.data(), bytes.size());
    if (status != 0) return status;

    result.chip_id = id;
    for (unsigned axis = 0; axis < 3; ++axis) {
        result.accel[axis] = signed_le16(&bytes[2 * axis]);
        result.gyro[axis] = signed_le16(&bytes[6 + 2 * axis]);
    }
    return 0;
}
