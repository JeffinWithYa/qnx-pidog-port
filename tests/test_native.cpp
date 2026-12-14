// SPDX-License-Identifier: MIT
#include "dog_devices.hpp"
#include "dog_motion.hpp"
#include <cassert>
#include <cmath>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace {
using namespace dog;

template <typename F> void must_fail(F run)
{
    try { run(); } catch (const std::exception&) { return; }
    throw std::runtime_error("invalid input accepted");
}

class Recorder final : public Board {
public:
    Pads touch() override { return {}; }
    std::optional<double> range_cm() override { return {}; }
    unsigned battery_adc() override { return 0; }
    std::uint8_t imu_id() override { return 0x61; }
    ImuPacket imu_sample() override { return {0, 0xc0}; }
    std::optional<EarPacket> ears() override { return {}; }
    unsigned hat_address() override { ++probes; return 0x15; }
    void pause(std::chrono::milliseconds duration) override
    {
        pauses.push_back(duration);
        if (!dwell.empty()) dwell.back() += duration;
    }
    void read_register(unsigned, std::uint8_t, std::uint8_t*, unsigned) override
    {
        throw std::logic_error("unexpected register read");
    }
    void write(unsigned address, const std::uint8_t* bytes, unsigned size) override
    {
        if (fail_next || (fail_at && writes.size() == *fail_at)) {
            fail_next = false;
            fail_at.reset();
            throw std::runtime_error("simulated I2C error");
        }
        if (address == 0x74 && size == 2) {
            light_writes.push_back({bytes[0], bytes[1]});
            return;
        }
        assert(address == 0x15 && size == 3);
        writes.push_back({bytes[0], bytes[1], bytes[2]});
        dwell.emplace_back();
    }
    unsigned probes = 0;
    bool fail_next = false;
    std::optional<unsigned> fail_at;
    std::vector<std::chrono::milliseconds> pauses;
    std::vector<std::chrono::milliseconds> dwell; // Time requested after each HAT write.
    std::vector<std::array<std::uint8_t, 3>> writes;
    std::vector<std::array<std::uint8_t, 2>> light_writes;
};

void test_tail()
{
    using Word = std::array<std::uint8_t, 3>;
    auto running = [] { return false; };
    for (unsigned count = 1; count <= 5; ++count) {
        for (double offset : {0, -2}) {
            Recorder bus;
            wag_tail(bus, offset, count, running);
            const unsigned tail_writes = 2 * count + 2; // Start and finish at center.
            assert(bus.writes.size() == 2 + tail_writes);
            assert(bus.writes[0] == (Word{0x46, 0x0f, 0xff}));
            assert(bus.writes[1] == (Word{0x42, 0x01, 0x5f}));
            for (unsigned i = 0; i < tail_writes; ++i) {
                const auto packet = bus.writes[i + 2];
                const bool center = i == 0 || i == tail_writes - 1;
                const int angle = center ? 0 : (i % 2 ? -30 : 30);
                assert(packet[0] == 0x29);
                assert(((packet[1] << 8) | packet[2]) == pulse_ticks(angle + offset));
            }
            assert(bus.pauses.size() == tail_writes - 1);
            for (auto pause : bus.pauses) assert(pause == std::chrono::milliseconds(300));
        }
    }
    Recorder bus;
    must_fail([&] { wag_tail(bus, 61, 3, running); });
    must_fail([&] { wag_tail(bus, NAN, 3, running); });
    must_fail([&] { wag_tail(bus, 0, 0, running); });
    must_fail([&] { wag_tail(bus, 0, 6, running); });
    wag_tail(bus, 0, 3, [] { return true; });
    assert(bus.probes == 0 && bus.writes.empty());
    bus.fail_at = 4; // Fail after the first excursion. Attempt to center before returning the error.
    must_fail([&] { wag_tail(bus, 0, 5, running); });
    assert(bus.writes.size() == 5 && bus.writes.back() == (Word{0x29, 0x01, 0x33}));
    Recorder interrupted;
    wag_tail(interrupted, 0, 5, [] { static int checks = 0; return ++checks == 4; });
    assert(interrupted.writes.size() == 5 && interrupted.writes.back() == (Word{0x29, 0x01, 0x33}));
}

void test_motion()
{
    const std::string groups = "legs_servo_offset_list = [1,0,0,0,0,0,0,0]\n"
                               "head_servo_offset_list = [0,-1,2]\n";
    for (auto tail : {"", "[]", "[nan]", "[inf]", "[1,2]", "[1]extra", "[100]"}) {
        std::istringstream bad(groups + "tail_servo_offset_list=" + tail);
        must_fail([&] { parse_calibration(bad); });
    }
    std::istringstream input(groups + "tail_servo_offset_list=[-2]\nimu_acc_offset=[3.5,0,0]\n");
    const auto cal = parse_calibration(input);
    assert(cal.offsets[11] == -2 && cal.bias && (*cal.bias)[0] == 3.5);
    assert(pulse_ticks(-100) == 102 && pulse_ticks(0) == 307 && pulse_ticks(100) == 511);
    must_fail([] { pulse_ticks(NAN); });
    must_fail([] { leg_angles(0, 119); });
    must_fail([] { leg_angles(0, 33); });
    const auto gait = forward_gait();
    assert(gait.size() == 49 && std::abs(gait[0][0] - 78.150915) < 1e-6);
    assert(std::abs(gait[5][0] - 11.835432) < 1e-6);
    assert(std::abs(gait.back()[7] - 5.841052) < 1e-6);
    Recorder bus;
    {
        Motion motion(bus, cal);
        assert(bus.writes.empty());
        motion.begin();
        assert(bus.writes.size() == 18);
        using Word = std::array<std::uint8_t, 3>;
        assert(bus.writes[0] == (Word{0x44, 0x0f, 0xff}));
        assert(bus.writes[1] == (Word{0x40, 0x01, 0x5f}));
        assert(bus.writes[6][0] == 0x22 && bus.writes[7][0] == 0x27);
        for (unsigned i = 0; i < 50; ++i) {
            const auto start = bus.writes.size();
            motion.forward_frame();
            assert(bus.writes.size() == start + 8);
            for (unsigned joint = 0; joint < 8; ++joint) {
                const auto packet = bus.writes[start + joint];
                assert(packet[0] == 0x20 + channels[joint]);
                assert(((packet[1] << 8) | packet[2]) ==
                       pulse_ticks(gait[i % 49][joint] + cal.offsets[joint]));
            }
        }
        bus.fail_next = true;
        must_fail([&] { motion.forward_frame(); });
    }
    // Error cleanup returns all twelve channels to the calibrated rest pose.
    assert(bus.writes.size() == 18 + 50 * 8 + 12);
    const auto tail = bus.writes.back();
    assert(tail[0] == 0x29 && ((tail[1] << 8) | tail[2]) == pulse_ticks(-2));
}

void test_push_ups()
{
    using namespace std::chrono_literals;
    auto quiet = [](const char*) {};
    auto running = [] { return false; };
    auto no_rep = [](unsigned) { assert(false && "unexpected completed push-up"); };
    const Legs lying{45, -45, -45, 45, 45, -45, -45, 45};
    const Legs ready{45, -25, -45, 25, 80, 70, -80, -70};
    const Legs down{90, -30, -90, 30, 80, 70, -80, -70};
    const Legs up{45, 35, -45, -35, 80, 70, -80, -70};
    for (bool stand_after : {false, true}) {
        Recorder bus;
        Calibration calibration;
        calibration.offsets[0] = -2;
        Motion motion(bus, calibration);
        motion.begin();
        const auto start = bus.writes.size();
        static unsigned completed;
        completed = 0;
        assert(motion.push_ups(running, quiet, [](unsigned rep) {
            ++completed;
            assert(rep == completed);
        }, stand_after));
        assert(completed == 5);
        motion.settle();
        // Only head and tail follow the last eight leg packets.
        const auto end = bus.writes.size() - 4;
        assert((end - start) % 8 == 0);
        std::array<int, 8> last{};
        for (unsigned i = 0; i < last.size(); ++i)
            last[i] = pulse_ticks(lying[i] + calibration.offsets[i]);
        std::vector<Legs> expected{ready, up};
        for (unsigned rep = 0; rep < 5; ++rep) {
            expected.push_back(down);
            expected.push_back(up);
        }
        expected.push_back(lying);
        unsigned pose = 0, holds = 0;
        for (auto frame = start; frame < end; frame += 8) {
            bool match = pose < expected.size();
            for (unsigned i = 0; i < last.size(); ++i) {
                const auto packet = bus.writes[frame + i];
                assert(packet[0] == 0x20 + channels[i]);
                const int ticks = packet[1] * 256 + packet[2];
                assert(std::abs(ticks - last[i]) <= 12); // 5 degrees, including rounding.
                last[i] = ticks;
                if (match && ticks != pulse_ticks(expected[pose][i] + calibration.offsets[i]))
                    match = false;
            }
            const auto dwell = bus.dwell[frame + 7];
            if (dwell >= 100ms) ++holds;
            if (match) {
                if (pose == 1 || pose == expected.size() - 2) assert(dwell >= 500ms);
                else if (pose > 1 && pose < expected.size() - 1)
                    assert(dwell >= 350ms && dwell <= 400ms);
                ++pose;
            }
        }
        assert(pose == expected.size() && holds == 11);
    }
    Recorder interrupted;
    Motion motion(interrupted, {});
    motion.begin();
    assert(!motion.push_ups([] { static int polls = 0; return ++polls == 5; }, quiet, no_rep, true));
    assert(interrupted.writes.size() == 18 + 3 * 8);
    motion.settle();
    // A stop during the first hold must prevent the descent.
    static Recorder holding;
    Motion paused(holding, {});
    paused.begin();
    assert(!paused.push_ups([] {
        return holding.writes.size() > 18 && holding.dwell.back() >= 100ms;
    }, quiet, no_rep, true));
    assert(holding.dwell.back() < 150ms);
    const auto knee = holding.writes[holding.writes.size() - 7];
    assert(knee[1] * 256 + knee[2] == pulse_ticks(up[1]));
    paused.settle();
    // Stopping between repetitions must not start another dip or the walk.
    static unsigned reps = 0;
    Recorder partial;
    Motion partial_set(partial, {});
    partial_set.begin();
    assert(!partial_set.push_ups([] { return reps == 2; }, quiet,
                                [](unsigned rep) { reps = rep; }, true));
    assert(reps == 2);
    partial_set.settle();
    Recorder cancelled;
    Motion pending(cancelled, {});
    pending.begin([] { return true; });
    assert(cancelled.writes.empty());
}

void test_light_startup()
{
    Recorder board;
    initialize_lights(board);
    bool awake = false;
    unsigned page = 0xff;
    unsigned enabled[2]{};
    for (auto [reg, value] : board.light_writes) {
        if (reg == 0xfd) page = value;
        else if (page == 0x0b && reg == 0x0a) awake = value == 1;
        else if (page <= 1) {
            if (awake && reg < 16) {
                assert(value == 0xff);
                enabled[page] |= 1u << reg;
            } else {
                assert(value == 0);
            }
        }
    }
    assert(awake && enabled[0] == 0xffff && enabled[1] == 0xffff);
}

void test_devices()
{
    auto board = sim_board(RangeTrace::clear);
    initialize_imu(*board);
    const auto bias = level_bias(*board);
    assert(check_tilt(board->imu_sample(), bias) == MotionResult::completed);
    assert(check_tilt({}, {}) == MotionResult::imu_unavailable);
    assert(check_tilt({0, 0x40}, {}) == MotionResult::tilted);
    assert(check_tilt({0, 0xc0, 0, 0x30}, {}) == MotionResult::tilted);
    assert(check_tilt({0, 0xc0, 0, 0, 0, 0x30}, {}) == MotionResult::tilted);
    assert(check_tilt({0, 0xc0, 0, 0x30}, {0, -12288, 0}) == MotionResult::completed);
    assert(i2c_range_cm(*board) == 42.0);
    initialize_lights(*board);
    show_color(*board, {96, 0, 96});
    std::uint8_t brightness{};
    board->read_register(0x74, 0x2c, &brightness, 1);
    assert(brightness == 96);
    show_color(*board, {});
    board->read_register(0x74, 0x2c, &brightness, 1);
    assert(brightness == 0);
}
} // namespace

int main()
{
    test_tail();
    test_motion();
    test_push_ups();
    test_light_startup();
    test_devices();
    std::cout << "PASS tail wag, kinematics, calibrated PWM, recovery, IMU, range and LEDs\n";
}
