// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"
#include <thread>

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
        ++ranges_;
        if (trace_ == RangeTrace::no_echo) return std::nullopt;
        if (trace_ == RangeTrace::blocked || (trace_ == RangeTrace::second_blocked && ranges_ >= 2))
            return 12.0;
        if (trace_ == RangeTrace::demo_obstacle && first_frame_ &&
            Clock::now() - *first_frame_ >= std::chrono::seconds(5)) return 12.0;
        return 42.0;
    }
    unsigned battery_adc() override { return 0x0c80; }
    std::uint8_t imu_id() override { return 0x61; }
    ImuPacket imu_sample() override { return {0x00, 0xc0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}; }
    std::optional<EarPacket> ears() override { return EarPacket{0, 0, 0, 0, 0x96, 0}; }
    MotionResult act(Action action) override
    {
        if (action == Action::gait_frame) {
            if (!first_frame_) first_frame_ = Clock::now();
            std::this_thread::sleep_for(std::chrono::milliseconds(60));
        }
        return MotionResult::completed;
    }
    void pause(std::chrono::milliseconds) override {}
private:
    RangeTrace trace_;
    std::optional<Clock::time_point> first_frame_;
    unsigned ranges_ = 0;
    unsigned touch_index_ = 0;
};
} // namespace
std::unique_ptr<Board> sim_board(RangeTrace trace) { return std::make_unique<SimBoard>(trace); }
} // namespace dog
