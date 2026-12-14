// SPDX-License-Identifier: MIT
#pragma once
#include <array>
#include <chrono>
#include <cstdint>
#include <memory>
#include <optional>

namespace dog {
using Clock = std::chrono::steady_clock;
using ImuPacket = std::array<std::uint8_t, 12>;
using EarPacket = std::array<std::uint8_t, 6>;

struct Pads {
    bool rear;
    bool front;
};

enum class RangeTrace { clear, second_blocked, demo_obstacle, blocked, no_echo, tilt, imu_failure };
enum class MotionResult { completed, tilted, imu_unavailable };
constexpr std::chrono::milliseconds frame_timeout{500};

class Board {
public:
    virtual ~Board() = default;
    virtual Pads touch() = 0;
    virtual std::optional<double> range_cm() = 0;
    virtual unsigned battery_adc() = 0;
    virtual std::uint8_t imu_id() = 0;
    virtual ImuPacket imu_sample() = 0;
    virtual std::optional<EarPacket> ears() = 0;
    virtual unsigned hat_address() = 0;
    virtual void write(unsigned address, const std::uint8_t* data, unsigned size) = 0;
    virtual void read_register(unsigned address, std::uint8_t reg, std::uint8_t* data, unsigned size) = 0;
    virtual void pause(std::chrono::milliseconds duration) = 0;
};

std::unique_ptr<Board> sim_board(RangeTrace trace);
#ifdef __QNXNTO__
std::unique_ptr<Board> qnx_board();
#endif
} // namespace dog
