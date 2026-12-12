// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"

#include <cmath>
#include <csignal>
#include <ctime>
#include <exception>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
using namespace std::chrono_literals;
using dog::Action;
using dog::Board;

int signed_axis(const dog::ImuPacket& packet, unsigned axis)
{
    int word = packet.at(2 * axis) | (packet.at(2 * axis + 1) << 8);
    return word >= 0x8000 ? word - 0x10000 : word;
}

void battery(Board& board)
{
    const auto raw = board.battery_adc();
    if (raw > 4095) throw std::runtime_error("invalid 12-bit battery ADC sample");
    const unsigned high = raw >> 8, low = raw & 0xff;
    const double pin = raw * 3.3 / 4095;
    std::cout << "high=0x" << std::hex << std::setfill('0') << std::setw(2) << high
              << " low=0x" << std::setw(2) << low << std::dec << std::setfill(' ') << '\n'
              << "adc=" << high << "*256+" << low << '=' << raw << '\n' << std::fixed
              << "pin=" << raw << "/4095*3.3=" << std::setprecision(4) << pin << " V\n"
              << "battery=3*" << pin << '=' << std::setprecision(3) << pin * 3 << " V\n";
}

void imu(Board& board)
{
    const auto id = board.imu_id();
    std::cout << "chip_id=0x" << std::hex << unsigned(id) << std::dec << '\n';
    if (id != 0x61) throw std::runtime_error("unexpected SH3001 identity");
    const auto packet = board.imu_sample();
    for (unsigned axis = 0; axis < 6; ++axis) {
        if (axis == 0) std::cout << "accel=";
        if (axis == 3) std::cout << " gyro=";
        std::cout << signed_axis(packet, axis) << (axis % 3 == 2 ? "" : ",");
    }
    std::cout << '\n';
}

void ears(Board& board)
{
    const auto packet = board.ears();
    if (!packet) {
        std::cout << "no sound event\n";
        return;
    }
    const int raw = (*packet)[4] | ((*packet)[5] << 8);
    if (raw >= 360) throw std::runtime_error("invalid SPI bearing");
    std::cout << "raw=" << raw << " bearing=" << (520 - raw) % 360 << " degrees\n";
}

void pwm()
{
    constexpr int channel = 9; // tail, timer group 2
    constexpr int period = 4095;
    std::cout << "timer_period=0x0fff prescaler=0x015f\n";
    for (int angle : {-45, 0, 45}) {
        const double pulse_us = 500.0 + (angle + 90) * 2000.0 / 180;
        const int ticks = static_cast<int>(pulse_us * period / 20000.0);
        std::cout << "angle=" << angle << " ticks=" << ticks << " wire=" << std::hex
                  << (0x20 + channel) << ' ' << std::setfill('0') << std::setw(2)
                  << (ticks >> 8) << ' ' << std::setw(2) << (ticks & 255) << std::dec << '\n';
    }
}

void lights()
{
    // Eleven dim cyan pixels, two vacant matrix columns at the start of each plane.
    constexpr std::array<unsigned, 3> cyan{0, 32, 32};
    std::cout << "address=0x74 page=0x00\n";
    for (unsigned plane = 0; plane < cyan.size(); ++plane) {
        std::cout << "wire=" << std::hex << (0x20 + 0x10 * plane) << " 00 00";
        for (unsigned led = 0; led < 11; ++led) {
            std::cout << ' ' << std::setfill('0') << std::setw(2) << cyan[plane];
        }
        std::cout << std::dec << '\n';
    }
}

bool await_touch(Board& board)
{
    bool released = false;
    const auto end = dog::Clock::now() + 20s;
    while (dog::Clock::now() < end) {
        const auto pads = board.touch();
        const bool pressed = pads.rear || pads.front;
        if (released && pressed) return true;
        if (!pressed) released = true;
        board.pause(20ms);
    }
    return false;
}

void step(Board& board, Action action, const char* name)
{
    board.act(action);
    std::cout << "completed=" << name << std::endl;
}

void capstone(Board& board)
{
    std::cout << "waiting for release and touch (20 s)" << std::endl;
    if (!await_touch(board)) throw std::runtime_error("no fresh touch before deadline");
    step(board, Action::push_up, "push_up");
    for (int cycle = 0; cycle < 2; ++cycle) {
        const auto cm = board.range_cm();
        if (!cm || !std::isfinite(*cm) || *cm < 30.0) {
            std::cout << "hold: ";
            if (cm) std::cout << *cm << " cm\n";
            else std::cout << "no echo\n";
            step(board, Action::settle, "settle");
            return;
        }
        std::cout << "clearance=" << *cm << " cm\n";
        step(board, Action::forward, "forward");
    }
    step(board, Action::look, "look");
    step(board, Action::settle, "settle");
}

volatile std::sig_atomic_t interrupted = 0;
void request_stop(int) { interrupted = 1; }

std::int64_t monotonic_ns()
{
#ifdef _WIN32
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        dog::Clock::now().time_since_epoch()).count();
#else
    // The Python fault injector timestamps waitpid() on this same OS clock.
    timespec ts{};
    if (clock_gettime(CLOCK_MONOTONIC, &ts) == -1)
        throw std::runtime_error("clock_gettime(CLOCK_MONOTONIC) failed");
    return ts.tv_sec * INT64_C(1000000000) + ts.tv_nsec;
#endif
}

int guarded_forward(Board& board)
{
    std::signal(SIGINT, request_stop);
    std::signal(SIGTERM, request_stop);
    board.act(Action::stand_ready); // Center the head-mounted sonar before taking a reading.
    std::optional<dog::Clock::time_point> deadline;
    std::optional<double> cm;
    std::int64_t sample_ns = 0;
    const char* reason = "interrupted";
    unsigned frames = 0;
    try {
        while (!interrupted) {
            if (deadline && dog::Clock::now() >= *deadline) { reason = "deadline"; break; }
            // Timestamp the beginning of the read, so a sample overlapping agent death
            // cannot be counted as proof of a range check started after that death.
            sample_ns = monotonic_ns();
            cm = board.range_cm();
            if (deadline && dog::Clock::now() >= *deadline) { reason = "deadline"; break; }
            if (!cm || !std::isfinite(*cm) || *cm <= 0) { reason = "no_echo"; break; }
            if (*cm <= 30.0) { reason = "obstacle"; break; }
            if (monotonic_ns() - sample_ns > 250'000'000) { reason = "stale_range"; break; }
            if (interrupted) break;
            const auto now = dog::Clock::now();
            if (!deadline) deadline = now + 30s;
            if (now + dog::frame_timeout >= *deadline) { reason = "deadline"; break; }
            const auto result = board.act(Action::gait_frame);
            if (result == dog::MotionResult::tilted) { reason = "tilt"; break; }
            if (result == dog::MotionResult::imu_unavailable) { reason = "imu_unavailable"; break; }
            if (++frames == 1) {
                std::cout << "event=moving sample_ns=" << sample_ns << " range_cm=" << *cm << std::endl;
            }
        }
    } catch (const std::exception& error) {
        reason = "io_error";
        std::cerr << "PiDog guard: " << error.what() << '\n';
    }
    board.act(Action::settle); // The worker acknowledges only after settling and closing.
    std::cout << "event=stopped reason=" << reason << " sample_ns=" << sample_ns;
    if (cm && std::isfinite(*cm) && *cm > 0) std::cout << " range_cm=" << *cm;
    std::cout << " frames=" << frames << std::endl;
    const std::string outcome(reason);
    return outcome == "obstacle" || outcome == "deadline" ? 0 : 1;
}
} // namespace

int main(int argc, char** argv)
{
    int index = 1;
    const bool hardware = index < argc && std::string(argv[index]) == "--hardware";
    if (hardware) ++index;
    const std::string command = index < argc ? argv[index++] : "";
    auto trace = dog::RangeTrace::clear;
    if (!hardware && command == "guarded-forward" && index + 2 == argc &&
        std::string(argv[index]) == "--scenario") {
        const std::string scenario = argv[index + 1];
        if (scenario == "demo-obstacle") trace = dog::RangeTrace::demo_obstacle;
        else if (scenario == "blocked") trace = dog::RangeTrace::blocked;
        else if (scenario == "no-echo") trace = dog::RangeTrace::no_echo;
        else if (scenario != "clear") { std::cerr << "unknown range scenario\n"; return 2; }
        index += 2;
    }
    const bool blocked = index < argc && std::string(argv[index]) == "--blocked";
    if (blocked) ++index;
    if (index != argc || (blocked && (hardware || command != "capstone")) ||
        (hardware && (command == "pwm" || command == "lights"))) {
        std::cerr << "unsupported option for this command\n";
        return 2;
    }
    try {
        std::unique_ptr<Board> board;
        if (hardware) {
#ifdef __QNXNTO__
            board = dog::qnx_board();
#else
            throw std::runtime_error("--hardware requires a QNX target");
#endif
        } else {
            board = dog::sim_board(blocked ? dog::RangeTrace::second_blocked : trace);
        }
        if (command == "battery") battery(*board);
        else if (command == "imu") imu(*board);
        else if (command == "ears") ears(*board);
        else if (command == "pwm") pwm();
        else if (command == "lights") lights();
        else if (command == "capstone") capstone(*board);
        else if (command == "guarded-forward") return guarded_forward(*board);
        else if (command == "touch") {
            for (int sample = 0; sample < 4; ++sample) {
                const auto pads = board->touch();
                std::cout << "rear=" << pads.rear << " front=" << pads.front << std::endl;
                board->pause(250ms);
            }
        } else if (command == "sonar") {
            const auto cm = board->range_cm();
            if (cm) std::cout << *cm << " cm\n";
            else std::cout << "no echo\n";
        } else {
            std::cerr << "usage: pidog-native [--hardware] "
                      << "touch|sonar|battery|imu|ears|pwm|lights|capstone [--blocked]\n"
                      << "       pidog-native [--hardware] guarded-forward\n"
                      << "       pidog-native guarded-forward --scenario clear|demo-obstacle|blocked|no-echo\n";
            return 2;
        }
    } catch (const std::exception& error) {
        std::cerr << "PiDog: " << error.what() << '\n';
        return 1;
    }
}
