// SPDX-License-Identifier: MIT
#pragma once
#include "dog_lab.hpp"

namespace dog {
using Color = std::array<std::uint8_t, 3>;
using Plane = std::array<std::uint8_t, 14>;

int signed_axis(const ImuPacket& packet, unsigned axis);
void initialize_imu(Board& board);
std::optional<double> i2c_range_cm(Board& board);
Plane led_plane(Color color, unsigned plane);
void initialize_lights(Board& board);
void show_color(Board& board, Color color);
} // namespace dog
