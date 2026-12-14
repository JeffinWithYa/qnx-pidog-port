// SPDX-License-Identifier: MIT
#pragma once
#include "dog_lab.hpp"
#include <iosfwd>

namespace dog {
using Legs = std::array<double, 8>;
using Pose = std::array<double, 12>;
using Accel = std::array<double, 3>;
constexpr unsigned gait_frames = 8 * 6 + 1;
constexpr unsigned push_up_count = 5;
using Gait = std::array<Legs, gait_frames>;
constexpr std::array<unsigned, 12> channels{2, 3, 7, 8, 0, 1, 10, 11, 4, 6, 5, 9};
constexpr unsigned period = 4095;
constexpr unsigned prescaler = 351;

struct Calibration {
    Pose offsets{};
    std::optional<Accel> bias;
};
Calibration parse_calibration(std::istream& input);
Calibration load_calibration();
double load_tail_offset();
unsigned load_wag_count();
void wag_tail(Board& board, double offset, unsigned count, bool (*stopped)());
int pulse_ticks(double angle);
std::array<double, 2> leg_angles(double y, double z);
Gait forward_gait();
Accel level_bias(Board& board);
MotionResult check_tilt(const ImuPacket& sample, const Accel& bias);

// One owner for all twelve PWM outputs. No commands are queued ahead of the guard.
class Motion {
public:
    Motion(Board& board, const Calibration& calibration);
    Motion(const Motion&) = delete;
    Motion& operator=(const Motion&) = delete;
    ~Motion();
    void begin(bool (*stopped)() = nullptr);
    bool push_ups(bool (*stopped)(), void (*phase)(const char*),
                  void (*rep_done)(unsigned), bool stand_after);
    void stand();
    void forward_frame();
    void look();
    void settle();

private:
    void move(unsigned first, const double* angles, unsigned count, unsigned speed, unsigned dps);
    void legs(const Legs& angles, unsigned speed);
    bool ramp_legs(const Legs& target, bool (*stopped)(), unsigned speed = 95);
    Board& board_;
    const Pose offsets_;
    const Gait gait_;
    unsigned address_ = 0;
    Pose previous_{};
    unsigned frame_ = 0;
    bool active_ = false;
    bool smooth_settle_ = false;
};
} // namespace dog
