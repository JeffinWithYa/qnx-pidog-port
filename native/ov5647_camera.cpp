// SPDX-License-Identifier: MIT
// Copyright JeffinWithYa 2026
#define EXTERNAL_CAMERA_API_IMPLEMENT
#include <camera/external_camera_api.h>
#include <devctl.h>
#include <hw/i2c.h>

#include <cerrno>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <fcntl.h>
#include <mutex>
#include <new>
#include <string_view>
#include <system_error>
#include <thread>
#include <unistd.h>

#include "ov5647_sensor.h"
#include "ov5647_link.hpp"

namespace {

constexpr camera_res_t sensor_size{OV5647_FRAME_WIDTH, OV5647_FRAME_HEIGHT};
constexpr uint32_t fps_q16 = OV5647_FRAME_RATE << 16;

// The RPi platform uses the manual shutter and ISO hooks as an internal link
// to the sensor. Its IPA always applies the IMX708 mode limits: it counts
// integration in 7824-pixel lines at 585.6 MHz and keeps gain codes within
// 112..960. configure_ov5647.py selects the IPA's imx708 camera helper, so a
// code means an analogue gain of 1024 / (1024 - code).
//
// The IPA learns the applied exposure only from IMX708 embedded data, which
// this sensor does not send, so it measures every frame as if it had the
// IMX708 driver defaults: 1600 lines of 7056 pixels and gain code 112. Its
// request divided by that exposure is the correction the measured frame
// needs, and the plugin applies it to the exposure it actually set. The
// tuning sets AGC speed 1 so that each request reflects one frame. This
// opt-in ABI is specific to the IPA in QNX 8.0 librpi_camera_ipa.so.0.5.1.
constexpr double ipa_line_us = 7824.0 / 585.6;
constexpr double ipa_assumed_us = 1600 * 7056.0 / 585.6 * 1024.0 / (1024 - 112);

struct Camera {
    // Serialize start/stop while the receiver worker releases lock to wait.
    std::mutex lifecycle;
    // The Pi 5 platform's IPA worker can call sensor controls concurrently
    // with a viewfinder transition. Serialize register transactions and fd use.
    std::mutex lock;
    std::condition_variable changed;
    std::thread starter;
    Ov5647Link link;
    const char* device = "/dev/i2c4";
    int fd = -1;
    bool configured = false;
    bool requested = false;
    bool streaming = false;
    ov5647_bus bus{};
    // The platform calls the shutter hook only when the line count changes,
    // starting from the same 1600-line default.
    double ipa_exposure_us = 1600 * ipa_line_us;
    ov5647_exposure exposure{ipa_assumed_us, 0};
    bool exposure_stale = true;
};

int read_register(void* context, uint16_t reg, uint8_t* value)
{
    auto& camera = *static_cast<Camera*>(context);
    struct {
        i2c_sendrecv_t header;
        uint8_t bytes[2];
    } message{};
    message.header.slave.addr = OV5647_I2C_ADDRESS;
    message.header.slave.fmt = I2C_ADDRFMT_7BIT;
    message.header.send_len = 2;
    message.header.recv_len = 1;
    message.header.stop = 1;
    message.bytes[0] = static_cast<uint8_t>(reg >> 8);
    message.bytes[1] = static_cast<uint8_t>(reg);
    const int result = devctl(camera.fd, DCMD_I2C_SENDRECV, &message,
                              sizeof(message.header) + sizeof(message.bytes), nullptr);
    if (result == EOK) *value = message.bytes[0];
    return result;
}

int write_register(void* context, uint16_t reg, uint8_t value)
{
    auto& camera = *static_cast<Camera*>(context);
    struct {
        i2c_send_t header;
        uint8_t bytes[3];
    } message{};
    message.header.slave.addr = OV5647_I2C_ADDRESS;
    message.header.slave.fmt = I2C_ADDRFMT_7BIT;
    message.header.len = 3;
    message.header.stop = 1;
    message.bytes[0] = static_cast<uint8_t>(reg >> 8);
    message.bytes[1] = static_cast<uint8_t>(reg);
    message.bytes[2] = value;
    return devctl(camera.fd, DCMD_I2C_SEND, &message,
                  sizeof(message.header) + sizeof(message.bytes), nullptr);
}

void* open_camera(uint32_t)
{
    Camera* camera = new (std::nothrow) Camera;
    if (camera) camera->bus = {camera, read_register, write_register};
    return camera;
}

int parse_camera_config(void* handle, char* key, char* value)
{
    if (!handle || !key || !value) return EINVAL;
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> lock(camera.lock);
    if (std::string_view(key) != "i2c_path") return ENOTSUP;
    if (camera.fd >= 0) return EBUSY;
    constexpr std::string_view whitespace = " \t\n\r\f\v";
    std::string_view path(value);
    const auto first = path.find_first_not_of(whitespace);
    if (first == path.npos) return EINVAL;
    path = path.substr(first, path.find_last_not_of(whitespace) - first + 1);
    // Only the two Pi 5 camera connectors can host this plugin.
    if (path == "/dev/i2c4") camera.device = "/dev/i2c4";
    else if (path == "/dev/i2c6") camera.device = "/dev/i2c6";
    else return EINVAL;
    return EOK;
}

int init_camera(void* handle)
{
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> operation(camera.lifecycle);
    std::lock_guard<std::mutex> lock(camera.lock);
    if (camera.fd >= 0) return EOK;
    camera.fd = open(camera.device, O_RDWR | O_CLOEXEC);
    if (camera.fd < 0) return errno;
    int result = ov5647_probe(&camera.bus);
    if (result == EOK) result = camera.link.open(camera.device);
    if (result != EOK) {
        close(camera.fd);
        camera.fd = -1;
        std::fprintf(stderr, "OV5647 initialization on %s failed: %d\n", camera.device, result);
    }
    return result;
}

int stop_locked(Camera& camera)
{
    const int result = camera.streaming ? ov5647_stop(&camera.bus) : EOK;
    const int link_result = camera.link.stop();
    if (result == EOK) camera.streaming = false;
    return result == EOK ? link_result : result;
}

// Called with lifecycle held. The worker acquires lock before checking
// cancellation or touching either the receiver or the sensor.
void join_starter(Camera& camera)
{
    {
        std::lock_guard<std::mutex> lock(camera.lock);
        camera.requested = false;
    }
    camera.changed.notify_one();
    if (camera.starter.joinable()) camera.starter.join();
}

int stop_camera(void* handle)
{
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> operation(camera.lifecycle);
    join_starter(camera);
    std::lock_guard<std::mutex> lock(camera.lock);
    return stop_locked(camera);
}

int deinit_camera(void* handle)
{
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> operation(camera.lifecycle);
    join_starter(camera);
    std::lock_guard<std::mutex> lock(camera.lock);
    const int result = stop_locked(camera);
    camera.link.close();
    if (camera.fd >= 0) close(camera.fd);
    camera.fd = -1;
    camera.configured = false;
    camera.streaming = false;
    return result;
}

void close_camera(void* handle)
{
    deinit_camera(handle);
    delete static_cast<Camera*>(handle);
}

bool supported_size(camera_res_t size)
{
    return size.width == sensor_size.width && size.height == sensor_size.height;
}

int configure_locked(Camera& camera, camera_res_t size)
{
    if (!supported_size(size)) return ENOTSUP;
    if (camera.fd < 0) return ENODEV;
    if (camera.configured) return EOK;
    const int result = ov5647_configure(&camera.bus);
    camera.configured = (result == EOK);
    // Configuration restores sensor AEC; the next frame restores this loop.
    camera.exposure_stale = true;
    if (result != EOK) std::fprintf(stderr, "OV5647 configure on %s failed: %d\n", camera.device, result);
    return result;
}

int configure_camera(void* handle, camera_unit_t, camera_res_t size, camera_frametype_t)
{
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> lock(camera.lock);
    return configure_locked(camera, size);
}

// The QNX RP1 driver arms CSI after start_preview returns. Until then
// leave the sensor in LP-11 so the receiver can acquire its clock lane.
void start_when_armed(Camera& camera)
{
    using namespace std::chrono_literals;
    std::unique_lock<std::mutex> lock(camera.lock);
    const auto deadline = std::chrono::steady_clock::now() + 2s;
    int result;
    while (camera.requested) {
        result = camera.link.start();
        if (result != EAGAIN) break;
        if (std::chrono::steady_clock::now() >= deadline) {
            result = ETIMEDOUT;
            break;
        }
        camera.changed.wait_for(lock, 5ms, [&camera] { return !camera.requested; });
    }
    if (!camera.requested) return;
    if (result == EOK) result = ov5647_start(&camera.bus);
    if (result != EOK) {
        ov5647_stop(&camera.bus);
        camera.link.stop();
        camera.configured = false;
        camera.requested = false;
        std::fprintf(stderr, "OV5647 stream on %s failed: %d\n", camera.device, result);
        return;
    }
    camera.streaming = true;
    // The IPA measures the first frame of every stream as underexposed, so
    // hold the loop until the frames it measures were set by this stream.
    camera.exposure_stale = true;
}

int start_camera(void* handle, camera_preview_params_t* params, camera_buffer_list_t*)
{
    if (!handle || !params) return EINVAL;
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> operation(camera.lifecycle);
    std::unique_lock<std::mutex> lock(camera.lock);
    if (camera.requested) return EOK;
    // Reap a previous failed start before allowing a retry.
    if (camera.starter.joinable()) {
        lock.unlock();
        camera.starter.join();
        lock.lock();
    }
    const int result = configure_locked(camera, {params->preview_width, params->preview_height});
    if (result != EOK) return result;
    camera.requested = true;
    try {
        camera.starter = std::thread(start_when_armed, std::ref(camera));
    } catch (const std::system_error& error) {
        camera.requested = false;
        return error.code().value();
    }
    return EOK;
}

int set_ipa_exposure(void* handle, double lines)
{
    if (!handle || !std::isfinite(lines) || lines < 0) return EINVAL;
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> lock(camera.lock);
    camera.ipa_exposure_us = lines * ipa_line_us;
    return EOK;
}

// The platform calls this once for every frame the IPA processes.
int set_ipa_gain(void* handle, unsigned code)
{
    if (!handle || code >= 1024) return EINVAL;
    auto& camera = *static_cast<Camera*>(handle);
    std::lock_guard<std::mutex> lock(camera.lock);
    if (!camera.configured) return EAGAIN;
    const double request_us = camera.ipa_exposure_us * 1024.0 / (1024 - code);
    if (!camera.exposure_stale
        && !ov5647_exposure_step(&camera.exposure, request_us / ipa_assumed_us)) {
        return EOK;
    }
    const int result = ov5647_set_total_exposure(&camera.bus, camera.exposure.total_us);
    camera.exposure_stale = result != EOK;
    if (result == EOK) ov5647_exposure_applied(&camera.exposure);
    return result;
}

int frame_types(void*, int* count, camera_frametype_t* types)
{
    if (!count) return EINVAL;
    *count = 1;
    if (types) types[0] = CAMERA_FRAMETYPE_NV12;
    return EOK;
}

int resolutions(void*, camera_frametype_t type, int* count, const camera_res_t** sizes)
{
    if (!count || !sizes) return EINVAL;
    *count = type == CAMERA_FRAMETYPE_NV12 ? 1 : 0;
    *sizes = *count ? &sensor_size : nullptr;
    return EOK;
}

int frame_rates(void*, camera_res_t* size, camera_frametype_t type, int* count,
                bool* range, float* rates)
{
    if (!count || !range || !size) return EINVAL;
    *range = false;
    *count = type == CAMERA_FRAMETYPE_NV12 && supported_size(*size) ? 1 : 0;
    if (rates && *count) rates[0] = OV5647_FRAME_RATE;
    return EOK;
}

// The RP1 platform driver owns DMA buffers and timestamps with
// use_hardware_capture=true. Never supply synthetic frames on a config error.
int no_software_capture(void*, void*, camera_preview_frame_flags_t*, void**,
                        int64_t*, void*, uint64_t*)
{
    return ENOTSUP;
}

constexpr camera_external_camera_t camera_interface()
{
    camera_external_camera_t api{};
    api.open = open_camera;
    api.close = close_camera;
    api.init = init_camera;
    api.deinit = deinit_camera;
    api.parse_config = parse_camera_config;
    api.configure_preview = configure_camera;
    api.start_preview = start_camera;
    api.stop_preview = stop_camera;
    api.get_preview_frame = no_software_capture;
    api.get_preview_num_buffers = [](void*) { return 0; };
    api.get_supported_vf_frametype = frame_types;
    api.get_supported_vf_resolution = resolutions;
    api.get_supported_vf_framerates = frame_rates;
    api.get_framerate = [](void*, uint32_t* rate) {
        if (!rate) return EINVAL;
        *rate = fps_q16;
        return 0;
    };
    api.set_framerate = [](void*, uint32_t rate) { return rate == fps_q16 ? 0 : ENOTSUP; };
    api.set_manual_shutter_speed = set_ipa_exposure;
    api.set_manual_ISO_value = set_ipa_gain;
    return api;
}
} // namespace

extern "C" {
camera_external_camera_t external_camera_defs = camera_interface();
}
