// SPDX-License-Identifier: MIT
// ROS 2 is real. All observations and motion below are simulated.
#include <rclcpp/rclcpp.hpp>
#include <std_srvs/srv/trigger.hpp>

#include <algorithm>
#include <chrono>
#include <iostream>
#include <optional>
#include <sstream>
#include <string>
#include <thread>

namespace {
using namespace std::chrono_literals;
using Trigger = std_srvs::srv::Trigger;
constexpr char service[] = "/qnx_robot_training/sim/inspect_orchard";

struct Scene {
    bool deer = true;
    std::optional<int> echo_cm = 135;
};

void inspect(const Scene& scene, Trigger::Response& reply)
{
    reply.success = false;
    auto hold = [&](const char* reason) {
        reply.message = reason;
        std::cout << "HOLD: " << reason << std::endl;
    };
    std::cout << "PiDog received inspect_orchard" << std::endl;
    if (!scene.deer) return hold("deer not confirmed");
    std::cout << "camera=REINDEER" << std::endl;
    if (!scene.echo_cm) return hold("no sonar echo");
    const int range_cm = *scene.echo_cm;
    std::cout << "seated sonar=" << range_cm << " cm" << std::endl;
    if (range_cm < 10 || range_cm > 300) return hold("range outside 10-300 cm");

    constexpr int gap_cm = 10;
    constexpr int gait_cm = 10;
    const int travel_cm = range_cm - gap_cm;
    std::cout << "travel_forward(distance_cm=" << travel_cm << ")" << std::endl;
    int walked = 0;
    if (travel_cm > 2) {
        std::cout << "stand" << std::endl;
        while (walked < travel_cm) {
            if (!rclcpp::ok()) return hold("interrupted");
            const int stride = std::min(gait_cm, travel_cm - walked);
            std::this_thread::sleep_for(250ms);
            walked += stride;
            std::cout << "gait=" << stride << " cm, estimated gap=" << range_cm - walked
                      << " cm" << std::endl;
        }
    } else {
        std::cout << "within 2 cm tolerance, skip walking" << std::endl;
    }
    if (!rclcpp::ok()) return hold("interrupted");
    std::cout << "sit" << std::endl;
    std::this_thread::sleep_for(300ms);
    if (!rclcpp::ok()) return hold("interrupted");
    std::cout << "howl=1" << std::endl;
    reply.message = "PiDog walked " + std::to_string(walked) + " cm (estimated), sat and howled once";
    reply.success = true;
}

int patrol(const rclcpp::Node::SharedPtr& node)
{
    auto client = node->create_client<Trigger>(service);
    std::cout << "PiCar patrolling (4x simulated time)" << std::endl;
    int elapsed = 0;
    for (const auto turn : {"straight", "left", "straight", "right"}) {
        std::cout << "t=" << elapsed << "s patrol=" << turn << std::endl;
        rclcpp::sleep_for(1250ms);
        if (!rclcpp::ok()) return 1;
        elapsed += 5;
    }
    if (!client->wait_for_service(3s)) {
        std::cerr << "HOLD: PiDog service unavailable, no request sent\n";
        return 2;
    }
    std::cout << "t=20s call_pidog()" << std::endl;
    auto future = client->async_send_request(std::make_shared<Trigger::Request>());
    if (rclcpp::spin_until_future_complete(node, future, 15s) != rclcpp::FutureReturnCode::SUCCESS) {
        std::cerr << "HOLD: no reply, outcome unknown, no retry\n";
        return 2;
    }
    const auto reply = future.get();
    std::cout << (reply->success ? "SUCCESS: " : "HOLD: ") << reply->message << std::endl;
    return reply->success ? 0 : 2;
}
} // namespace

int main(int argc, char** argv)
{
    const auto args = rclcpp::remove_ros_arguments(argc, argv);
    const bool car = args.size() == 2 && args[1] == "picar";
    const bool dog = args.size() >= 2 && args[1] == "pidog";
    Scene scene;
    if (dog && args.size() == 3 && args[2] == "--no-deer") scene.deer = false;
    else if (dog && args.size() == 3 && args[2] == "--no-echo") scene.echo_cm.reset();
    else if (dog && args.size() == 4 && args[2] == "--range-cm") {
        std::istringstream number(args[3]);
        int cm;
        if (!(number >> cm) || !number.eof()) {
            std::cerr << "Expected a whole number of centimeters\n";
            return 1;
        }
        scene.echo_cm = cm;
    } else if (!car && !(dog && args.size() == 2)) {
        std::cerr << "usage: patrol_sim picar | pidog [--range-cm CM | --no-echo | --no-deer]\n";
        return 1;
    }

    rclcpp::init(argc, argv);
    auto node = std::make_shared<rclcpp::Node>(car ? "picar_patrol_sim" : "pidog_inspection_sim");
    int result = 0;
    if (car) {
        result = patrol(node);
    } else {
        auto server = node->create_service<Trigger>(service,
            [scene](const Trigger::Request::SharedPtr, Trigger::Response::SharedPtr reply) {
                inspect(scene, *reply);
            });
        std::cout << "PiDog seated, waiting on " << service << std::endl;
        rclcpp::spin(node);
    }
    if (rclcpp::ok()) rclcpp::shutdown();
    return result;
}
