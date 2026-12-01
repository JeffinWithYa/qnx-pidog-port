// SPDX-License-Identifier: MIT
#include "fixture.hpp"
#include "sh3001.hpp"

#include <cstdio>
#include <cstdlib>

void check(bool condition, const char* name) {
    if (!condition) {
        std::fprintf(stderr, "FAIL %s\n", name);
        std::exit(1);
    }
}

int main() {
    ImuSample sample{};
    check(read_sample(fixture_read, sample) == 0, "fixture register reads");
    check(sample.chip_id == 0x61, "identity");
    check(sample.accel[0] == -32768, "00 80 must decode to -32768");
    check(sample.accel[1] == 32767 && sample.accel[2] == -1, "positive maximum and minus one");
    check(sample.gyro[0] == 1 && sample.gyro[1] == -256 && sample.gyro[2] == 0, "gyro order");

    unsigned reads = 0;
    auto wrong_id = [&](std::uint8_t reg, std::uint8_t* data, unsigned count) {
        ++reads;
        check(reg == 0x0f && count == 1, "identity before data");
        *data = 0;
        return 0;
    };
    check(read_sample(wrong_id, sample) == ENODEV && reads == 1, "unknown sensor");

    for (int fail_on : {0x0f, 0x00}) {
        auto bus_error = [=](std::uint8_t reg, std::uint8_t* data, unsigned count) {
            return reg == fail_on ? EIO : fixture_read(reg, data, count);
        };
        sample.chip_id = 0xffff;
        check(read_sample(bus_error, sample) == EIO && sample.chip_id == 0xffff,
              "propagate bus error without publishing a sample");
    }
    std::puts("PASS identity, signed axes, bus errors, and rejected chip ID");
}
