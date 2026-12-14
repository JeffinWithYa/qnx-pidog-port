// SPDX-License-Identifier: MIT
#include "dog_motion.hpp"
#include "dog_devices.hpp"

#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>

namespace dog {
using namespace std::chrono_literals;
namespace {
constexpr double pi = 3.141592653589793;
constexpr double degrees = 180.0 / pi;
constexpr Pose rest{45, -45, -45, 45, 45, -45, -45, 45, 0, 0, 45, 0};

void read_list(std::istream& row, double* output, unsigned count, double limit)
{
    char token;
    if (!(row >> token) || (token != '[' && token != '(')) throw std::runtime_error("expected offsets");
    const char end = token == '[' ? ']' : ')';
    for (unsigned i = 0; i < count; ++i) {
        double value;
        if (!(row >> value) || !std::isfinite(value) || std::abs(value) > limit ||
            !(row >> token) || token != (i + 1 == count ? end : ','))
            throw std::runtime_error("invalid calibration list");
        output[i] = value;
    }
    if (row >> token && token != '#') throw std::runtime_error("unexpected calibration suffix");
}

Accel acceleration(const ImuPacket& sample)
{
    return {double(signed_axis(sample, 0)), double(signed_axis(sample, 1)), double(signed_axis(sample, 2))};
}
Calibration read_calibration(std::istream& input, bool tail_only)
{
    Calibration result;
    bool legs = false, head = false, tail = false;
    std::string line;
    while (std::getline(input, line)) {
        const auto split = line.find('=');
        if (split == std::string::npos) continue;
        std::istringstream name(line.substr(0, split)), row(line.substr(split + 1));
        std::string key, extra;
        if (!(name >> key) || name >> extra) continue;
        if (tail_only && key != "tail_servo_offset_list") continue;
        if (key == "imu_acc_offset") {
            if ((row >> std::ws).eof()) continue;
            if (result.bias) throw std::runtime_error("duplicate IMU calibration");
            read_list(row, result.bias.emplace().data(), 3, 65536);
            continue;
        }
        auto group = [&](bool& seen, unsigned first, unsigned count) {
            if (seen) throw std::runtime_error("duplicate " + key);
            read_list(row, result.offsets.data() + first, count, 90);
            seen = true;
        };
        if (key == "legs_servo_offset_list") group(legs, 0, 8);
        if (key == "head_servo_offset_list") group(head, 8, 3);
        if (key == "tail_servo_offset_list") group(tail, 11, 1);
    }
    if (input.bad() || !input.eof()) throw std::runtime_error("cannot read pidog.conf");
    if (tail_only && !tail) throw std::runtime_error("missing tail_servo_offset_list in pidog.conf");
    if (!tail || (!tail_only && (!legs || !head)))
        throw std::runtime_error("pidog.conf requires calibrated legs, head and tail offsets");
    return result;
}

std::ifstream calibration_file(bool allow_missing_default)
{
    const char* path = std::getenv("PIDOG_CONFIG");
    const char* home = std::getenv("HOME");
    if (!path && !home) throw std::runtime_error("set PIDOG_CONFIG to this dog's pidog.conf");
    const std::string file = path ? path : std::string(home) + "/.config/pidog/pidog.conf";
    errno = 0;
    std::ifstream input(file);
    if (!input && !(allow_missing_default && !path && errno == ENOENT))
        throw std::runtime_error("cannot read calibration: " + file);
    return input;
}

void write_word(Board& board, unsigned address, unsigned reg, unsigned value)
{
    const std::uint8_t packet[]{static_cast<std::uint8_t>(reg),
        static_cast<std::uint8_t>(value >> 8), static_cast<std::uint8_t>(value)};
    board.write(address, packet, sizeof(packet));
}
} // namespace

Calibration parse_calibration(std::istream& input)
{
    return read_calibration(input, false);
}

Calibration load_calibration()
{
    auto input = calibration_file(false);
    return parse_calibration(input);
}

double load_tail_offset()
{
    auto input = calibration_file(true);
    return input ? read_calibration(input, true).offsets.back() : 0.0;
}

unsigned load_wag_count()
{
    const char* path = std::getenv("PIDOG_WAG_COUNT_FILE");
    if (!path) path = "/data/pidog/wag-count";
    if (!*path) throw std::runtime_error("empty PIDOG_WAG_COUNT_FILE");
    errno = 0;
    std::ifstream input(path, std::ios::binary);
    if (!input) {
        if (errno == ENOENT) return 3;
        throw std::runtime_error(std::string("cannot open wag count: ") + path);
    }
    // A fourth byte always means extra data, even with a Windows line ending.
    char bytes[4]{};
    input.read(bytes, sizeof bytes);
    const auto size = input.gcount();
    const bool valid_line = size == 1 || (size == 2 && bytes[1] == '\n') ||
                            (size == 3 && bytes[1] == '\r' && bytes[2] == '\n');
    if (input.bad() || !input.eof() || !valid_line || bytes[0] < '1' || bytes[0] > '5')
        throw std::runtime_error(std::string("expected a wag count of 1 to 5 in ") + path);
    return bytes[0] - '0';
}

int pulse_ticks(double angle)
{
    if (!std::isfinite(angle)) throw std::runtime_error("non-finite servo angle");
    angle = std::clamp(angle, -90.0, 90.0);
    const double pulse_us = 500.0 + (angle + 90) * 2000.0 / 180;
    return static_cast<int>(pulse_us * period / 20000.0);
}

void wag_tail(Board& board, double offset, unsigned count, bool (*stopped)())
{
    // P9 shares timer 2 with three leg channels. Leave their pulse widths alone.
    constexpr unsigned tail = channels.back();
    constexpr unsigned timer = tail / 4;
    if (count < 1 || count > 5) throw std::runtime_error("wag count must be 1 to 5");
    if (!std::isfinite(offset) || std::abs(offset) + 30 > 90)
        throw std::runtime_error("tail offset leaves too little room for a wag");
    if (stopped()) return;
    const auto address = board.hat_address();
    write_word(board, address, 0x44 + timer, period);
    write_word(board, address, 0x40 + timer, prescaler);
    auto point = [&](double angle) {
        write_word(board, address, 0x20 + tail, pulse_ticks(angle + offset));
    };
    auto hold = [&](double angle) {
        point(angle);
        board.pause(300ms);
    };
    try {
        if (!stopped()) {
            hold(0);
            for (unsigned wag = 0; wag < count && !stopped(); ++wag) {
                hold(-30);
                if (stopped()) break;
                hold(30);
            }
        }
    } catch (...) {
        try { point(0); } catch (...) {} // Preserve the original transfer failure.
        throw;
    }
    point(0);
}

std::array<double, 2> leg_angles(double y, double z)
{
    // Planar two-link inverse kinematics. Foot coordinates are in millimetres.
    constexpr double thigh = 42, shin = 76;
    const double r = std::hypot(y, z);
    if (!std::isfinite(r) || r < shin - thigh || r > shin + thigh)
        throw std::domain_error("unreachable foot target");
    const double hip_cos = (thigh * thigh + r * r - shin * shin) / (2 * thigh * r);
    const double knee_cos = (thigh * thigh + shin * shin - r * r) / (2 * thigh * shin);
    const double hip = std::atan2(y, z) + std::acos(std::clamp(hip_cos, -1.0, 1.0));
    const double knee = std::acos(std::clamp(knee_cos, -1.0, 1.0));
    return {hip * degrees, knee * degrees - 90.0};
}

Gait forward_gait()
{
    // PiDog straight walk: four swings, each followed by a support phase.
    constexpr int swing[] = {0, -1, 3, -1, 1, -1, 2, -1};
    constexpr double origin[] = {15, 15, 45, 45};
    constexpr int phase[] = {0, 2, 3, 1};
    constexpr double stride = 80, lift = 20, height = 80;
    constexpr double travel = stride / 7;
    Gait gait{};
    for (int leg = 0; leg < 4; ++leg) {
        const int sign = leg % 2 ? -1 : 1;
        const double start = origin[leg] - phase[leg] * 2 * travel;
        double y = start;
        for (unsigned frame = 0; frame < gait.size(); ++frame) {
            double z = height;
            if (frame == gait.size() - 1) {
                y = start;
            } else if (swing[frame / 6] == leg) {
                const double t = (frame % 6) / 5.0;
                y = origin[leg] + stride * (std::cos(pi * t) - 1) / 2;
                z -= lift * t;
            } else {
                y += travel / 6;
            }
            const auto joint = leg_angles(y, z);
            gait[frame][2 * leg] = sign * joint[0];
            gait[frame][2 * leg + 1] = sign * joint[1];
        }
    }
    return gait;
}

MotionResult check_tilt(const ImuPacket& sample, const Accel& bias)
{
    auto a = acceleration(sample);
    if (a == Accel{}) return MotionResult::imu_unavailable;
    for (unsigned i = 0; i < 3; ++i) a[i] += bias[i];
    const auto [x, y, z] = a;
    const double pitch = std::atan2(y, std::hypot(x, z)) * degrees;
    const double roll = std::atan2(z, std::hypot(x, y)) * degrees;
    if (!std::isfinite(pitch) || !std::isfinite(roll)) return MotionResult::imu_unavailable;
    if (x >= 0 || std::max(std::abs(pitch), std::abs(roll)) > 25) return MotionResult::tilted;
    return MotionResult::completed;
}

Accel level_bias(Board& board)
{
    Accel bias{-16384, 0, 0};
    for (int i = 0; i < 10; ++i) {
        const auto sample = board.imu_sample();
        if (check_tilt(sample, {}) != MotionResult::completed)
            throw std::runtime_error("invalid IMU baseline, keep PiDog still and level");
        const auto a = acceleration(sample);
        for (int axis = 0; axis < 3; ++axis) bias[axis] -= a[axis] / 10;
        board.pause(100ms);
    }
    return bias;
}

Motion::Motion(Board& board, const Calibration& calibration)
    : board_(board), offsets_(calibration.offsets), gait_(forward_gait()), previous_(rest) {}

Motion::~Motion()
{
    try { settle(); } catch (...) {} // Best effort while unwinding an I/O failure.
}

void Motion::begin(bool (*stopped)())
{
    if (stopped && stopped()) return;
    address_ = board_.hat_address();
    for (unsigned timer = 0; timer < 3; ++timer) {
        write_word(board_, address_, 0x44 + timer, period);
        write_word(board_, address_, 0x40 + timer, prescaler);
    }
    // Stagger initial loads, hips first, then knees, head and tail.
    for (unsigned i : {0, 2, 4, 6, 1, 3, 5, 7, 8, 9, 10, 11}) {
        if (stopped && stopped()) return;
        write_word(board_, address_, 0x20 + channels[i], pulse_ticks(rest[i] + offsets_[i]));
        board_.pause(150ms);
    }
    active_ = true;
}

void Motion::move(unsigned first, const double* angles, unsigned count, unsigned speed, unsigned dps)
{
    if (!active_) throw std::logic_error("motion session inactive");
    const auto start = Clock::now();
    double dwell = 1 - 0.0099 * speed;
    for (unsigned i = first; i < first + count; ++i) {
        const double target = angles[i - first];
        dwell = std::max(dwell, std::abs(target - previous_[i]) / dps);
        write_word(board_, address_, 0x20 + channels[i], pulse_ticks(target + offsets_[i]));
        previous_[i] = target;
    }
    const auto remaining = std::chrono::duration<double>(dwell) - (Clock::now() - start);
    if (remaining.count() > 0) board_.pause(std::chrono::ceil<std::chrono::milliseconds>(remaining));
}

void Motion::legs(const Legs& angles, unsigned speed)
{
    move(0, angles.data(), angles.size(), speed, 428);
}

static Legs standing_pose()
{
    const auto [hip, knee] = leg_angles(-15, 95);
    const auto [rear, ankle] = leg_angles(5, 90);
    return {hip, knee, -hip, -knee, rear, ankle, -rear, -ankle};
}

void Motion::stand()
{
    legs(standing_pose(), 75);
}

bool Motion::ramp_legs(const Legs& target, bool (*stopped)(), unsigned speed)
{
    // Speed in move() sets a dwell after the write. Limit the actual commanded
    // angle change too, especially the 115-degree transition from lie to ready.
    Legs start{}, frame{};
    std::copy_n(previous_.begin(), start.size(), start.begin());
    double travel = 0;
    for (unsigned i = 0; i < target.size(); ++i)
        travel = std::max(travel, std::abs(target[i] - start[i]));
    if (travel == 0) return true;
    const unsigned count = std::max(10u, static_cast<unsigned>(std::ceil(travel / 5.0)));
    for (unsigned step = 1; step <= count; ++step) {
        if (stopped && stopped()) return false;
        for (unsigned i = 0; i < frame.size(); ++i)
            frame[i] = start[i] + (target[i] - start[i]) * step / count;
        legs(frame, speed);
    }
    return true;
}

bool Motion::push_ups(bool (*stopped)(), void (*phase)(const char*),
                      void (*rep_done)(unsigned), bool stand_after)
{
    smooth_settle_ = true;
    auto pose = [&](const char* name, const Legs& angles, unsigned speed = 95) {
        if (stopped()) return false;
        phase(name);
        return ramp_legs(angles, stopped, speed);
    };
    // Set the hind legs first. The front knees are still bent at this point.
    if (!pose("ready", {45, -25, -45, 25, 80, 70, -80, -70})) return false;
    constexpr Legs top{45, 35, -45, -35, 80, 70, -80, -70};
    constexpr Legs bottom{90, -30, -90, 30, 80, 70, -80, -70};
    auto hold = [&](std::chrono::milliseconds left) {
        while (left > 0ms) {
            if (stopped()) return false;
            const auto slice = std::min(left, 50ms);
            board_.pause(slice);
            left -= slice;
        }
        return !stopped();
    };
    // Separate the initial lift and final settle from the five dips.
    if (!pose("top", top) || !hold(500ms)) return false;
    constexpr unsigned rep_speed = 96; // ~50 ms per frame, still at most 5 degrees.
    for (unsigned rep = 1; rep <= push_up_count; ++rep) {
        if (!pose("lower", bottom, rep_speed) || !hold(350ms)) return false;
        if (!pose("raise", top, rep_speed) || stopped()) return false;
        rep_done(rep);
        if (!hold(rep == push_up_count ? 500ms : 350ms)) return false;
    }
    if (stand_after && !pose("stand", standing_pose())) return false;
    return !stopped();
}

void Motion::forward_frame()
{
    legs(gait_[frame_], 95);
    frame_ = (frame_ + 1) % gait_.size();
}

void Motion::look()
{
    for (double yaw : {-15, 15, 0}) {
        const double head[]{yaw, 0, 45};
        move(8, head, 3, 70, 300);
    }
    for (double tail : {-30, 30}) move(11, &tail, 1, 70, 500);
}

void Motion::settle()
{
    if (!active_) return;
    if (smooth_settle_) {
        Legs lying{};
        std::copy_n(rest.begin(), lying.size(), lying.begin());
        ramp_legs(lying, nullptr);
    } else {
        move(0, rest.data(), 8, 85, 428);
    }
    move(8, rest.data() + 8, 3, 85, 300);
    move(11, rest.data() + 11, 1, 85, 500);
    active_ = false;
}
} // namespace dog
