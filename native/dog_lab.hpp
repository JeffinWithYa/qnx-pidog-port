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

enum class Action : char { push_up = 'P', forward = 'F', look = 'L', settle = 'S' };

class Board {
public:
    virtual ~Board() = default;
    virtual Pads touch() = 0;
    virtual std::optional<double> range_cm() = 0;
    virtual unsigned battery_adc() = 0;
    virtual std::uint8_t imu_id() = 0;
    virtual ImuPacket imu_sample() = 0;
    virtual std::optional<EarPacket> ears() = 0;
    virtual void act(Action command) = 0;
    virtual void pause(std::chrono::milliseconds duration) = 0;
};

std::unique_ptr<Board> sim_board(bool blocked);
#ifdef __QNXNTO__
std::unique_ptr<Board> qnx_board();
#endif
} // namespace dog
