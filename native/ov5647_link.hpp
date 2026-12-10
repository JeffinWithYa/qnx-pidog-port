// SPDX-License-Identifier: MIT
// Copyright JeffinWithYa 2026
#pragma once

#include <cstdint>

// Raspberry Pi 5 Quick Start camera platform, two-lane RAW10 capture.
// The camera service owns CSI, image processing, interrupts and DMA.
class Ov5647Link {
public:
    Ov5647Link() = default;
    ~Ov5647Link() { close(); }
    Ov5647Link(const Ov5647Link&) = delete;
    Ov5647Link& operator=(const Ov5647Link&) = delete;

    int open(const char* i2c_path);
    int start();
    int stop();
    void close();

private:
    bool capture_active() const;
    void select_range(std::uint8_t range);
    volatile std::uint32_t* receiver_ = nullptr;
    volatile std::uint32_t* phy_ = nullptr;
    bool adjusted_ = false;
};
