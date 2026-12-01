// SPDX-License-Identifier: MIT
#include "protocol.hpp"

#include <fcntl.h>
#include <unistd.h>
#include <cstdio>
#include <cstring>

int main(int argc, char** argv) {
    const bool short_reply = argc == 2 && std::strcmp(argv[1], "--short") == 0;
    if (argc > 1 && !short_reply) {
        std::fprintf(stderr, "usage: imu-client [--short]\n");
        return 2;
    }
    const int fd = open(imu_path, O_RDONLY);
    if (fd == -1) {
        std::perror(imu_path);
        return 1;
    }
    ImuSample sample{};
    const auto capacity = short_reply ? sizeof(sample) - 1 : sizeof(sample);
    const int status = devctl(fd, get_sample, &sample, capacity, nullptr);
    close(fd);
    if (status != 0) {
        std::fprintf(stderr, "get_sample: %s (%d)\n", std::strerror(status), status);
        return 1;
    }
    std::printf("chip=0x%02x accel_counts=(%d, %d, %d) gyro_counts=(%d, %d, %d)\n",
                unsigned(sample.chip_id), sample.accel[0], sample.accel[1], sample.accel[2],
                sample.gyro[0], sample.gyro[1], sample.gyro[2]);
}
