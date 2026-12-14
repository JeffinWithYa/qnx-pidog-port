// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"
#include <algorithm>
#include <stdexcept>

namespace dog {
namespace {
class SimBoard final : public Board {
public:
    explicit SimBoard(RangeTrace trace) : trace_(trace) {}
    Pads touch() override
    {
        // Electrical sequence after converting the two active-low inputs.
        constexpr Pads trace[] = {{false, false}, {true, false}, {false, true}, {false, false}};
        return trace[touch_index_++ % 4];
    }
    std::optional<double> range_cm() override
    {
        if (!first_ping_) first_ping_ = Clock::now();
        ++ranges_;
        if (trace_ == RangeTrace::no_echo) return std::nullopt;
        if (trace_ == RangeTrace::blocked || (trace_ == RangeTrace::second_blocked && ranges_ >= 2))
            return 12.0;
        if (trace_ == RangeTrace::demo_obstacle &&
            Clock::now() - *first_ping_ >= std::chrono::seconds(5)) return 12.0;
        return 42.0;
    }
    unsigned battery_adc() override { return 0x0c80; }
    std::uint8_t imu_id() override { return 0x61; }
    ImuPacket imu_sample() override
    {
        if (ranges_ && trace_ == RangeTrace::tilt) return {0, 0xe0, 0, 0x38};
        if (ranges_ && trace_ == RangeTrace::imu_failure) return {};
        return {0, 0xc0};
    }
    std::optional<EarPacket> ears() override { return EarPacket{0, 0, 0, 0, 0x96, 0}; }
    unsigned hat_address() override { return 0x15; }
    void write(unsigned address, const std::uint8_t* data, unsigned size) override
    {
        if (address == hat_address() && size == 3) {
            hat_.at(data[0]) = (data[1] << 8) | data[2];
        } else if ((address == 0x36 || address == 0x74) && size >= 2) {
            auto& registers = address == 0x36 ? imu_ : lights_;
            for (unsigned i = 1; i < size; ++i) registers.at(data[0] + i - 1) = data[i];
        } else if (address != 0x57 || size != 1 || data[0] != 1) {
            throw std::runtime_error("unexpected simulated I2C write");
        }
    }
    void read_register(unsigned address, std::uint8_t reg, std::uint8_t* data, unsigned size) override
    {
        if (address == 0x57 && reg == 0 && size == 3) {
            constexpr std::uint8_t distance[] = {0x06, 0x68, 0xa0}; // 420000
            std::copy_n(distance, 3, data);
            return;
        }
        const auto& registers = address == 0x36 ? imu_ : lights_;
        for (unsigned i = 0; i < size; ++i) data[i] = registers.at(reg + i);
    }
    void pause(std::chrono::milliseconds) override {}
private:
    std::array<std::uint16_t, 256> hat_{};
    std::array<std::uint8_t, 256> imu_{}, lights_{};
    RangeTrace trace_;
    std::optional<Clock::time_point> first_ping_;
    unsigned ranges_ = 0;
    unsigned touch_index_ = 0;
};
} // namespace
std::unique_ptr<Board> sim_board(RangeTrace trace) { return std::make_unique<SimBoard>(trace); }
} // namespace dog
