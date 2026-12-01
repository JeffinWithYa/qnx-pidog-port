// SPDX-License-Identifier: MIT
#include "fixture.hpp"
#include "protocol.hpp"

#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>

#include <cstdio>
#include <cstring>
#include <type_traits>

extern "C" int pidog_i2c_read_register(int fd, unsigned address, std::uint8_t reg,
                                       std::uint8_t* bytes, unsigned size);

struct ImuDevice {
    iofunc_attr_t attr;
    int bus_fd;
};
static_assert(std::is_standard_layout_v<ImuDevice>);

int sample_devctl(resmgr_context_t* ctp, io_devctl_t* msg, iofunc_ocb_t* ocb) {
    const int standard = iofunc_devctl_default(ctp, msg, ocb);
    if (standard != _RESMGR_DEFAULT) return standard;
    if (msg->i.dcmd != get_sample) return ENOTTY;
    if (!(ocb->ioflag & _IO_FLAG_RD)) return EBADF;

    constexpr ssize_t reply_size = sizeof(msg->o) + sizeof(ImuSample);
    if (!ctp->rcvid || msg->i.nbytes != sizeof(ImuSample) ||
        ctp->info.dstmsglen < reply_size) return EMSGSIZE;

    const auto* device = reinterpret_cast<const ImuDevice*>(ocb->attr);
    auto read_register = [&](std::uint8_t reg, std::uint8_t* data, unsigned count) {
        if (device->bus_fd == -1) return fixture_read(reg, data, count);
        return pidog_i2c_read_register(device->bus_fd, 0x36, reg, data, count);
    };
    ImuSample sample{};
    const int status = read_sample(read_register, sample);
    if (status != 0) return status;

    auto* reply = reinterpret_cast<struct _io_devctl_reply*>(ctp->msg);
    *reply = {};
    reply->nbytes = sizeof(sample);
    std::memcpy(reply + 1, &sample, sizeof(sample));
    return _RESMGR_PTR(ctp, reply, reply_size);
}

int serve(ImuDevice& device) {
    dispatch_t* dispatch = dispatch_create();
    if (!dispatch) {
        std::perror("dispatch_create");
        return 1;
    }
    resmgr_connect_funcs_t connect{};
    resmgr_io_funcs_t io{};
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.devctl = sample_devctl;
    iofunc_attr_init(&device.attr, S_IFCHR | 0444, nullptr, nullptr);
    const int link = resmgr_attach(dispatch, nullptr, imu_path, _FTYPE_ANY, 0,
                                   &connect, &io, &device.attr);
    if (link == -1) {
        std::perror("resmgr_attach");
        dispatch_destroy(dispatch);
        return 1;
    }

    dispatch_context_t* context = dispatch_context_alloc(dispatch);
    if (context) {
        std::printf("Serving %s (%s)\n", imu_path, device.bus_fd == -1 ? "fixture" : "/dev/i2c1");
        std::fflush(stdout);
        for (;;) {
            auto* message = dispatch_block(context);
            if (!message && errno == EINTR) continue;
            if (!message) {
                std::perror("dispatch_block");
                break;
            }
            context = message;
            if (dispatch_handler(context) == -1) {
                std::perror("dispatch_handler");
                break;
            }
        }
        dispatch_context_free(context);
    } else {
        std::perror("dispatch_context_alloc");
    }
    resmgr_detach(dispatch, link, _RESMGR_DETACH_ALL);
    dispatch_destroy(dispatch);
    return 1;
}

int main(int argc, char** argv) {
    if (argc != 2 || (std::strcmp(argv[1], "--fixture") && std::strcmp(argv[1], "--hardware"))) {
        std::fprintf(stderr, "usage: imu-service --fixture | --hardware\n");
        return 2;
    }
    ImuDevice device{};
    device.bus_fd = -1;
    if (std::strcmp(argv[1], "--hardware") == 0) {
        device.bus_fd = open("/dev/i2c1", O_RDWR);
        if (device.bus_fd == -1) {
            std::perror("open /dev/i2c1");
            return 1;
        }
    }
    const int status = serve(device);
    if (device.bus_fd != -1) close(device.bus_fd);
    return status;
}
