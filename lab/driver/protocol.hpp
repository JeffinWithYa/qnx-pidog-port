// SPDX-License-Identifier: MIT
#pragma once

#include <devctl.h>
#include "sh3001.hpp"

constexpr char imu_path[] = "/dev/pidog-imu";
constexpr int get_sample = __DIOF(_DCMD_MISC, 0x81, ImuSample);
