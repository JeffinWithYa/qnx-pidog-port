cmake_minimum_required(VERSION 3.16)
project(qnx_robot_mission LANGUAGES C CXX)

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(rosidl_default_generators REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME} "msg/MissionStatus.msg")
rosidl_get_typesupport_target(mission_typesupport ${PROJECT_NAME} rosidl_typesupport_cpp)

add_executable(mission_peer src/mission_peer.cpp)
target_compile_features(mission_peer PRIVATE cxx_std_17)
target_link_libraries(mission_peer PRIVATE rclcpp::rclcpp "${mission_typesupport}")
install(TARGETS mission_peer DESTINATION lib/${PROJECT_NAME})
ament_export_dependencies(rosidl_default_runtime)
ament_package()
