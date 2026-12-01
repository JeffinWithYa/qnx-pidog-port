// SPDX-License-Identifier: MIT
// Local head skill. In frames mode stdout carries yaw and stdin acknowledges
// each completed frame. The adapter owns servo calibration and the I2C bus.
#include <array>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <iostream>
#include <poll.h>
#include <string_view>
#include <unistd.h>

using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;

bool acknowledged(int descriptor, Clock::time_point deadline)
{
    pollfd input{descriptor, POLLIN, 0};
    while (true) {
        const auto remaining = std::chrono::ceil<std::chrono::milliseconds>(deadline - Clock::now());
        if (remaining.count() <= 0) {
            return false;
        }
        const int ready = ::poll(&input, 1, static_cast<int>(remaining.count()));
        if (ready < 0 && errno == EINTR) {
            continue;
        }
        if (ready <= 0 || !(input.revents & POLLIN)) {
            return false;
        }
        char receipt = 0;
        const auto count = ::read(descriptor, &receipt, 1);
        if (count < 0 && errno == EINTR) {
            continue;
        }
        return Clock::now() <= deadline && count == 1 && receipt == '+';
    }
}

int main(int argc, char** argv)
{
    const bool frames = argc == 3 && std::string_view(argv[1]) == "--frames";
    if ((!frames && argc != 2) || std::string_view(argv[argc - 1]) != "LOOK") {
        std::cerr << "hold: this skill accepts LOOK only\n";
        return 2;
    }
    std::signal(SIGPIPE, SIG_IGN);
    constexpr std::array<int, 3> yaw_degrees{-15, 15, 0};
    for (int yaw : yaw_degrees) {
        if (frames) {
            std::cout << yaw << std::endl;
            if (!std::cout || !acknowledged(STDIN_FILENO, Clock::now() + 1500ms)) {
                std::cerr << "hold: head frame unacknowledged\n";
                return 2;
            }
        } else {
            std::cout << "simulated survey yaw=" << yaw << '\n';
        }
    }
    return 0;
}
