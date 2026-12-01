// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"

namespace dog {
namespace {
class SimBoard final : public Board {
public:
    explicit SimBoard(bool blocked) : blocked_(blocked) {}
    Pads touch() override
    {
        // Electrical sequence after converting the two active-low inputs.
        constexpr Pads trace[] = {{false, false}, {true, false}, {false, true}, {false, false}};
        return trace[touch_index_++ % 4];
    }
    std::optional<double> range_cm() override
    {
        ++ranges_;
        return blocked_ && ranges_ >= 2 ? 12.0 : 42.0;
    }
    unsigned battery_adc() override { return 0x0c80; }
    std::uint8_t imu_id() override { return 0x61; }
    ImuPacket imu_sample() override { return {0x00, 0xc0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0}; }
    std::optional<EarPacket> ears() override { return EarPacket{0, 0, 0, 0, 0x96, 0}; }
    void act(Action) override {} // The CLI emits the same ordered action trace on each backend.
    void pause(std::chrono::milliseconds) override {}
private:
    bool blocked_;
    unsigned ranges_ = 0;
    unsigned touch_index_ = 0;
};
} // namespace
std::unique_ptr<Board> sim_board(bool blocked) { return std::make_unique<SimBoard>(blocked); }
} // namespace dog
