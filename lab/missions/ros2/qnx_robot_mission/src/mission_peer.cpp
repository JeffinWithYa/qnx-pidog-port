// SPDX-License-Identifier: MIT
#include "qnx_robot_mission/msg/mission_status.hpp"

#include <algorithm>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <iostream>
#include <rclcpp/rclcpp.hpp>
#include <spawn.h>
#include <stdexcept>
#include <string>
#include <system_error>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <utility>
#include <vector>

extern char** environ;

namespace {
using Status = qnx_robot_mission::msg::MissionStatus;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;
constexpr auto lease = 800ms;

const char* state_name(unsigned state)
{
    switch (state) {
    case Status::WAITING: return "waiting";
    case Status::READY: return "ready";
    case Status::WORKING: return "working";
    case Status::STANDOFF: return "stand-off";
    case Status::SURVEYED: return "surveyed";
    case Status::HOLD: return "hold";
    default: return "invalid";
    }
}

class Worker {
public:
    explicit Worker(std::vector<std::string> command) : command_(std::move(command)) {}
    ~Worker() { cancel(); }
    Worker(const Worker&) = delete;
    Worker& operator=(const Worker&) = delete;

    void start()
    {
        if (command_.empty()) {
            simulated_ = true;
            return;
        }
        std::vector<char*> args;
        for (auto& word : command_) {
            args.push_back(word.data());
        }
        args.push_back(nullptr);
        posix_spawnattr_t attributes;
        int error = posix_spawnattr_init(&attributes);
        if (error) {
            throw std::system_error(error, std::generic_category(), "posix_spawnattr_init");
        }
        error = posix_spawnattr_setpgroup(&attributes, 0);
        if (error == 0) { error = posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETPGROUP); }
        if (error == 0) {
            error = posix_spawnp(&pid_, args[0], nullptr, &attributes, args.data(), environ);
        }
        posix_spawnattr_destroy(&attributes);
        if (error) {
            pid_ = -1;
            throw std::system_error(error, std::generic_category(), "spawn local mission worker");
        }
        expires_ = Clock::now() + 65s;
    }

    int poll()
    {
        if (simulated_) { return 0; }
        int status = 0;
        const auto finished = waitpid(pid_, &status, WNOHANG);
        if (finished == 0 && Clock::now() < expires_) {
            return -1;
        }
        if (finished == 0) {
            cancel();
            return 2;
        }
        pid_ = -1;
        return finished > 0 && WIFEXITED(status) ? WEXITSTATUS(status) : 2;
    }

    void cancel()
    {
        if (pid_ <= 0) { return; }
        const pid_t group = pid_;
        ::kill(-group, SIGTERM);
        const auto until = Clock::now() + 750ms;
        int status = 0;
        while (Clock::now() < until) {
            const auto result = waitpid(group, &status, WNOHANG);
            if (result == group || (result == -1 && errno == ECHILD)) {
                pid_ = -1;
                return;
            }
            std::this_thread::sleep_for(10ms);
        }
        ::kill(-group, SIGKILL);
        while (waitpid(group, &status, 0) == -1 && errno == EINTR) {}
        pid_ = -1;
    }

private:
    std::vector<std::string> command_;
    pid_t pid_ = -1;
    bool simulated_ = false;
    Clock::time_point expires_{};
};

class MissionPeer final : public rclcpp::Node {
public:
    MissionPeer(bool car, const std::string& mission, std::vector<std::string> command)
        : Node(car ? "picar_mission" : "pidog_mission"), car_(car), worker_(std::move(command))
    {
        local_.mission_id = mission;
        local_.robot = car ? Status::PICAR : Status::PIDOG;
        local_.state = car ? Status::WAITING : Status::READY;

        auto qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile()
                       .deadline(400ms).lifespan(lease);
        const std::string prefix = "/qnx_robot_training/mission/";
        publisher_ = create_publisher<Status>(prefix + (car ? "picar" : "pidog"), qos);
        subscription_ = create_subscription<Status>(prefix + (car ? "pidog" : "picar"), qos,
            [this](const Status& status) { receive(status); });
        heartbeat_ = create_wall_timer(200ms, [this] { tick(); });
    }

private:
    void receive(const Status& status)
    {
        const auto peer_role = car_ ? Status::PIDOG : Status::PICAR;
        if (status.robot != peer_role || status.mission_id != local_.mission_id
            || status.sequence <= peer_sequence_ || status.state > Status::HOLD) {
            return;
        }
        peer_sequence_ = status.sequence;
        peer_seen_ = Clock::now();
        if (peer_state_ != status.state) {
            RCLCPP_INFO(get_logger(), "peer %s (sequence %u)", state_name(status.state),
                        status.sequence);
        }
        peer_state_ = status.state;
    }

    void transition(unsigned state)
    {
        local_.state = static_cast<std::uint8_t>(state);
        RCLCPP_INFO(get_logger(), "local %s", state_name(state));
    }

    void tick()
    {
        const bool peer_fresh = peer_sequence_ && Clock::now() - peer_seen_ <= lease;
        if (local_.state == Status::WORKING) {
            if (!peer_fresh || peer_state_ == Status::HOLD) {
                RCLCPP_WARN(get_logger(), "peer lease expired or peer is holding");
                worker_.cancel();
                transition(Status::HOLD);
            } else if (const auto result = worker_.poll(); result != -1) {
                transition(result ? Status::HOLD : car_ ? Status::STANDOFF : Status::SURVEYED);
            }
        } else if (peer_fresh && ((car_ && local_.state == Status::WAITING
                                  && peer_state_ == Status::READY)
                          || (!car_ && local_.state == Status::READY
                              && peer_state_ == Status::STANDOFF))) {
            try {
                worker_.start();
                transition(Status::WORKING);
            } catch (const std::exception& error) {
                RCLCPP_ERROR(get_logger(), "%s", error.what());
                transition(Status::HOLD);
            }
        }
        ++local_.sequence;
        publisher_->publish(local_);
    }

    bool car_;
    Worker worker_;
    Status local_;
    std::uint32_t peer_sequence_ = 0;
    unsigned peer_state_ = Status::WAITING;
    Clock::time_point peer_seen_{};
    rclcpp::Publisher<Status>::SharedPtr publisher_;
    rclcpp::Subscription<Status>::SharedPtr subscription_;
    rclcpp::TimerBase::SharedPtr heartbeat_;
};
} // namespace

int main(int argc, char** argv)
{
    const auto args = rclcpp::remove_ros_arguments(argc, argv);
    if (args.size() < 3 || (args[1] != "picar" && args[1] != "pidog") || args[2].empty()
        || args[2].size() > 32 || args[2].find_first_not_of(
            "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_") != std::string::npos) {
        std::cerr << "usage: mission_peer picar|pidog MISSION_ID [LOCAL_COMMAND ARG ...]\n";
        return EXIT_FAILURE;
    }
    rclcpp::init(argc, argv);
    try {
        auto node = std::make_shared<MissionPeer>(args[1] == "picar", args[2],
                                                  std::vector(args.begin() + 3, args.end()));
        rclcpp::spin(node);
        rclcpp::shutdown();
        return EXIT_SUCCESS;
    } catch (const std::exception& error) {
        std::cerr << "mission_peer: " << error.what() << "\n";
        rclcpp::shutdown();
        return EXIT_FAILURE;
    }
}
