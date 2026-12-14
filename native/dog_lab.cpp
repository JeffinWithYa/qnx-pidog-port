// SPDX-License-Identifier: MIT
#include "dog_lab.hpp"
#include "dog_motion.hpp"
#include "dog_devices.hpp"

#include <thread>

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
using dog::Board;
using dog::signed_axis;

volatile std::sig_atomic_t interrupted = 0;
void request_stop(int) { interrupted = 1; }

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
    constexpr unsigned channel = dog::channels.back(); // tail, timer group 2
    std::cout << "timer_period=0x" << std::hex << std::setfill('0') << std::setw(4) << dog::period
              << " prescaler=0x" << std::setw(4) << dog::prescaler << std::dec << '\n';
    for (int angle : {-45, 0, 45}) {
        const int ticks = dog::pulse_ticks(angle);
        std::cout << "angle=" << angle << " ticks=" << ticks << " wire=" << std::hex
                  << (0x20 + channel) << ' ' << std::setfill('0') << std::setw(2)
                  << (ticks >> 8) << ' ' << std::setw(2) << (ticks & 255) << std::dec << '\n';
    }
}

void lights(Board& board, bool hardware, bool magenta)
{
    constexpr dog::Color cyan{0, 96, 96};
    const dog::Color color = magenta ? dog::Color{96, 0, 96} : cyan;
    std::cout << "address=0x74 page=0x00\n";
    for (unsigned plane = 0; plane < color.size(); ++plane) {
        const auto packet = dog::led_plane(color, plane);
        std::cout << "wire=" << std::hex;
        for (unsigned i = 0; i < packet.size(); ++i)
            std::cout << (i ? " " : "") << std::setfill('0') << std::setw(2) << unsigned(packet[i]);
        std::cout << std::dec << '\n';
    }
    if (!hardware) {
        std::cout << "Preview only. To light the chest, run ./pidog-native --hardware lights "
                  << (magenta ? "magenta" : "cyan") << '\n';
        return;
    }
#ifdef SIGHUP
    std::signal(SIGHUP, request_stop); // Clear the LEDs if the SSH session closes.
#endif
    try {
        dog::initialize_lights(board);
        std::cout << "Showing " << (magenta ? "steady magenta" : "pulsing cyan")
                  << " for 8 seconds. Ctrl+C clears the LEDs." << std::endl;
        const auto start = dog::Clock::now();
        for (int frame = 0; frame < 160 && !interrupted; ++frame) {
            if (frame == 0) {
                dog::show_color(board, color);
            } else if (!magenta) {
                const double scale = (1 + std::cos(frame * 3.141592653589793 / 20)) / 2;
                const auto level = static_cast<std::uint8_t>(cyan[1] * scale);
                dog::show_color(board, {0, level, level});
            }
            std::this_thread::sleep_until(start + (frame + 1) * 50ms);
        }
    } catch (...) {
        try { dog::show_color(board, {}); } catch (...) {}
        throw;
    }
    dog::show_color(board, {});
}

void touch(Board& board, bool gestures)
{
    char previous = 'N';
    dog::Clock::time_point last{};
    for (int sample = 0; sample < (gestures ? 80 : 4) && !interrupted; ++sample) {
        const auto pads = board.touch();
        std::cout << "rear=" << pads.rear << " front=" << pads.front;
        if (gestures) {
            const auto now = dog::Clock::now();
            const char pad = pads.rear ? 'L' : pads.front ? 'R' : 'N';
            std::cout << " gesture=";
            if (pad != 'N' && previous != 'N' && pad != previous && now - last <= 500ms)
                std::cout << previous << 'S';
            else std::cout << pad;
            if (pad != 'N') { previous = pad; last = now; }
        }
        std::cout << std::endl;
        board.pause(gestures ? 50ms : 250ms);
    }
}

void doctor(Board& board)
{
    const auto address = board.hat_address();
    std::uint8_t light{};
    board.read_register(0x74, 0, &light, 1);
    const auto pads = board.touch();
    std::cout << "hat=0x" << std::hex << address << " rgb_register_0=0x" << unsigned(light)
              << std::dec << " rear=" << pads.rear << " front=" << pads.front << '\n';
    battery(board);
    imu(board);
}

void preview_gait()
{
    std::cout << "frame,lf_hip,lf_knee,rf_hip,rf_knee,lh_hip,lh_knee,rh_hip,rh_knee\n";
    unsigned index = 0;
    for (const auto& frame : dog::forward_gait()) {
        std::cout << index++ << std::fixed << std::setprecision(6);
        for (double angle : frame) std::cout << ',' << angle;
        std::cout << '\n';
    }
}

bool await_touch(Board& board)
{
    bool released = false;
    const auto end = dog::Clock::now() + 20s;
    while (!interrupted && dog::Clock::now() < end) {
        const auto pads = board.touch();
        const bool pressed = pads.rear || pads.front;
        if (released && pressed) return true;
        if (!pressed) released = true;
        board.pause(20ms);
    }
    return false;
}

void capstone(Board& board, const dog::Calibration& calibration, bool push_up_only)
{
    dog::Motion motion(board, calibration);
    auto stopped = [] { return interrupted != 0; };
    auto phase = [](const char* name) { std::cout << "stage=" << name << std::endl; };
    if (push_up_only)
        std::cout << dog::push_up_count << " push-ups, then settle. No walking." << std::endl;
    std::cout << "waiting for release and touch (20 s)" << std::endl;
    if (!await_touch(board)) {
        if (interrupted) return;
        throw std::runtime_error("no fresh touch before deadline");
    }
    phase("touch_received");
    phase("initial_pose");
    motion.begin(stopped);
    if (interrupted) return;
    auto rep_done = [](unsigned rep) {
        std::cout << "rep=" << rep << '/' << dog::push_up_count << std::endl;
    };
    if (!motion.push_ups(stopped, phase, rep_done, !push_up_only)) return;
    std::cout << "completed=push_up" << std::endl;
    if (push_up_only) {
        phase("settling");
        motion.settle();
        std::cout << "completed=settle" << std::endl;
        return;
    }
    for (int cycle = 0; cycle < 2 && !interrupted; ++cycle) {
        const auto cm = board.range_cm();
        if (!cm || !std::isfinite(*cm) || *cm < 30.0) {
            std::cout << "hold: ";
            if (cm) std::cout << *cm << " cm\n";
            else std::cout << "no echo\n";
            motion.settle();
            std::cout << "completed=settle" << std::endl;
            return;
        }
        std::cout << "clearance=" << *cm << " cm\n";
        for (unsigned frame = 0; frame < dog::gait_frames; ++frame) {
            if (interrupted) return;
            motion.forward_frame();
        }
        std::cout << "completed=forward" << std::endl;
    }
    if (interrupted) return;
    motion.look();
    std::cout << "completed=look" << std::endl;
    motion.settle();
    std::cout << "completed=settle" << std::endl;
}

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

int guarded_forward(Board& board, const dog::Calibration& calibration, bool hardware)
{
    dog::Motion motion(board, calibration);
    dog::initialize_imu(board);
    motion.begin(); // Start lying down, with the head-mounted sonar centered.
    const auto bias = calibration.bias ? *calibration.bias : dog::level_bias(board);
    if (!interrupted) motion.stand();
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
            const auto result = dog::check_tilt(board.imu_sample(), bias);
            if (result == dog::MotionResult::tilted) { reason = "tilt"; break; }
            if (result == dog::MotionResult::imu_unavailable) { reason = "imu_unavailable"; break; }
            if (monotonic_ns() - sample_ns > 250'000'000) { reason = "stale_range"; break; }
            if (interrupted) break;
            const auto now = dog::Clock::now();
            if (!deadline) deadline = now + 30s;
            if (now + dog::frame_timeout >= *deadline) { reason = "deadline"; break; }
            motion.forward_frame();
            if (!hardware) std::this_thread::sleep_for(60ms); // Pace the fault-injection demo.
            if (dog::Clock::now() - now >= dog::frame_timeout) { reason = "frame_timeout"; break; }
            if (++frames == 1) {
                std::cout << "event=moving sample_ns=" << sample_ns << " range_cm=" << *cm << std::endl;
            }
        }
    } catch (const std::exception& error) {
        reason = "io_error";
        std::cerr << "PiDog guard: " << error.what() << '\n';
    }
    motion.settle();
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
        else if (scenario == "tilt") trace = dog::RangeTrace::tilt;
        else if (scenario == "imu-failure") trace = dog::RangeTrace::imu_failure;
        else if (scenario != "clear") { std::cerr << "unknown range scenario\n"; return 2; }
        index += 2;
    }
    const std::string option = index < argc ? argv[index++] : "";
    const bool blocked = command == "capstone" && !hardware && option == "--blocked";
    const bool push_up_only = command == "capstone" && option == "--push-up-only";
    if (index != argc || (hardware && (command == "pwm" || command == "gait" || command == "calibration")) ||
        (hardware && command == "lights" && option.empty()) ||
        !(option.empty() || blocked || push_up_only || (command == "touch" && option == "--gestures") ||
          (command == "sonar" && option == "--i2c") || (command == "imu" && option == "--init") ||
          (command == "lights" && (option == "cyan" || option == "magenta")))) {
        std::cerr << "unsupported option for this command\n";
        return 2;
    }
    try {
        std::signal(SIGINT, request_stop);
        std::signal(SIGTERM, request_stop);
#ifdef SIGHUP
        if (command == "capstone") std::signal(SIGHUP, request_stop);
#endif
        const unsigned wags = command == "wag" ? dog::load_wag_count() : 0;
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
        else if (command == "doctor") doctor(*board);
        else if (command == "imu") {
            if (option == "--init") dog::initialize_imu(*board);
            imu(*board);
        } else if (command == "ears") ears(*board);
        else if (command == "pwm") pwm();
        else if (command == "wag") {
            const double offset = dog::load_tail_offset();
            std::cout << (hardware ? "hardware" : "simulated") << " tail=P9 offset=" << offset << std::endl;
            dog::wag_tail(*board, offset, wags, [] { return interrupted != 0; });
            if (interrupted) return 1;
            std::cout << "wags=" << wags << " center_ticks=" << dog::pulse_ticks(offset) << '\n';
        }
        else if (command == "gait") preview_gait();
        else if (command == "calibration") {
            const auto calibration = dog::load_calibration();
            for (unsigned i = 0; i < dog::channels.size(); ++i)
                std::cout << "P" << dog::channels[i] << " offset=" << calibration.offsets[i] << '\n';
        } else if (command == "lights") lights(*board, hardware, option == "magenta");
        else if (command == "capstone" || command == "guarded-forward") {
            const auto calibration = hardware ? dog::load_calibration() : dog::Calibration{};
            if (command == "guarded-forward") return guarded_forward(*board, calibration, hardware);
            capstone(*board, calibration, push_up_only);
            if (interrupted) return 1;
        } else if (command == "touch") touch(*board, option == "--gestures");
        else if (command == "sonar") {
            const auto cm = option == "--i2c" ? dog::i2c_range_cm(*board) : board->range_cm();
            if (cm) std::cout << *cm << " cm\n";
            else std::cout << "no echo\n";
        } else {
            std::cerr << "usage: pidog-native [--hardware] "
                      << "touch [--gestures]|sonar [--i2c]|battery|imu [--init]|ears|doctor\n"
                      << "       pidog-native [--hardware] wag\n"
                      << "       pidog-native [--hardware] lights cyan|magenta\n"
                      << "       pidog-native pwm|gait|calibration|lights\n"
                      << "       pidog-native capstone [--blocked|--push-up-only]\n"
                      << "       pidog-native --hardware capstone [--push-up-only]\n"
                      << "       pidog-native [--hardware] guarded-forward\n"
                      << "       pidog-native guarded-forward --scenario clear|demo-obstacle|blocked|no-echo|tilt|imu-failure\n";
            return 2;
        }
    } catch (const std::exception& error) {
        std::cerr << "PiDog: " << error.what() << '\n';
        return 1;
    }
}
