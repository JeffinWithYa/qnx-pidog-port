/* SPDX-License-Identifier: MIT */
#include <camera/camera_api.h>
#include <errno.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <time.h>

static volatile sig_atomic_t interrupted;

static void stop_stream(int signal_number)
{
    (void)signal_number;
    interrupted = 1;
}

static uint8_t clip_rgb(int scaled)
{
    if (scaled <= 0) return 0;
    if (scaled >= 255 * 256) return 255;
    return (uint8_t)((scaled + 128) / 256);
}

/* The Pi 5 image processor writes full-range BT.601 (JPEG) YCbCr. */
static void nv12_row(uint8_t *row, const uint8_t *luma, const uint8_t *uv, unsigned width)
{
    for (unsigned x = 0; x < width; ++x) {
        const int y = 256 * (int)luma[x];
        const int u = (int)uv[x & ~1u] - 128;
        const int v = (int)uv[(x & ~1u) + 1] - 128;
        row[3 * x] = clip_rgb(y + 359 * v);
        row[3 * x + 1] = clip_rgb(y - 88 * u - 183 * v);
        row[3 * x + 2] = clip_rgb(y + 454 * u);
    }
}

static int write_frame(camera_buffer_t *frame, FILE *output)
{
    const bool nv12 = frame->frametype == CAMERA_FRAMETYPE_NV12;
    if (!frame->framebuf || (!nv12 && frame->frametype != CAMERA_FRAMETYPE_RGB8888)) {
        return EINVAL;
    }
    const camera_frame_nv12_t *planes = &frame->framedesc.nv12;
    unsigned width = nv12 ? planes->width : frame->framedesc.rgb8888.width;
    unsigned height = nv12 ? planes->height : frame->framedesc.rgb8888.height;
    unsigned stride = nv12 ? planes->stride : frame->framedesc.rgb8888.stride;
    if (!width || !height || width > 8192 || height > 8192 ||
        stride < (nv12 ? width : 4 * width)) {
        return EINVAL;
    }
    if (nv12 && ((width | height) & 1u || planes->uv_stride < width ||
                 planes->uv_offset < (int64_t)(height - 1) * stride + width ||
                 planes->uv_stride > (INT64_MAX - planes->uv_offset - width) / height)) {
        return EINVAL;
    }
    uint8_t *row = malloc(3 * width);
    if (!row) {
        return ENOMEM;
    }
    int result = fprintf(output, "P6\n%u %u\n255\n", width, height) < 0 ? EIO : 0;
    for (unsigned y = 0; y < height && result == 0; ++y) {
        const uint8_t *source = frame->framebuf + (size_t)y * stride;
        if (nv12) {
            const uint8_t *uv = frame->framebuf + planes->uv_offset + (y / 2) * planes->uv_stride;
            nv12_row(row, source, uv, width);
        } else {
            for (unsigned x = 0; x < width; ++x) {
                row[3 * x] = source[4 * x];
                row[3 * x + 1] = source[4 * x + 1];
                row[3 * x + 2] = source[4 * x + 2];
            }
        }
        if (fwrite(row, 3, width, output) != width) {
            result = EIO;
        }
    }
    free(row);
    return result;
}

static int save_frame(camera_buffer_t *frame, const char *path)
{
    const bool stream = strcmp(path, "-") == 0;
    FILE *output = stream ? stdout : fopen(path, "wb");
    if (!output) {
        return errno;
    }
    int result = write_frame(frame, output);
    int finished = stream ? fflush(output) : fclose(output);
    return finished != 0 && result == 0 ? errno : result;
}

static int capture(camera_handle_t camera, const char *path, unsigned settle_frames)
{
    const int channel = ChannelCreate(_NTO_CHF_PRIVATE);
    if (channel < 0) {
        return errno;
    }
    const int connection = ConnectAttach(0, 0, channel, _NTO_SIDE_CHANNEL, 0);
    if (connection < 0) {
        int result = errno;
        ChannelDestroy(channel);
        return result;
    }
    struct sigevent event;
    camera_eventkey_t key;
    SIGEV_PULSE_INIT(&event, connection, -1, _PULSE_CODE_MINAVAIL, 0);
    int result = camera_enable_viewfinder_event(camera, CAMERA_EVENTMODE_READONLY, &key, &event);
    if (result == CAMERA_EOK) {
        result = camera_start_viewfinder(camera, NULL, NULL, NULL);
        if (result == CAMERA_EOK) {
            bool saved_photo = false;
            do {
                struct _pulse pulse;
                uint64_t timeout = UINT64_C(5000000000);
                if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, &timeout, NULL) < 0
                    || MsgReceivePulse(channel, &pulse, sizeof(pulse), NULL) < 0) {
                    result = errno;
                } else {
                    camera_buffer_t frame;
                    result = camera_get_viewfinder_buffers(camera, key, &frame, NULL);
                    if (result == CAMERA_EOK) {
                        if (settle_frames > 0) {
                            --settle_frames;
                        } else {
                            result = save_frame(&frame, path);
                            saved_photo = result == 0 && strcmp(path, "-") != 0;
                        }
                        int returned = camera_return_buffer(camera, &frame);
                        if (result == 0) {
                            result = returned;
                        }
                    }
                }
            } while (!interrupted && !saved_photo && result == 0);
            camera_stop_viewfinder(camera);
        }
        camera_disable_event(camera, key);
    }
    ConnectDetach(connection);
    ChannelDestroy(channel);
    return result;
}

int main(int argc, char **argv)
{
    char *end = NULL;
    if (argc != 3) {
        fprintf(stderr, "usage: pidog-snapshot CAMERA_UNIT OUTPUT.ppm|-\n");
        return EXIT_FAILURE;
    }
    long unit = strtol(argv[1], &end, 10);
    if (end == argv[1] || *end || unit < 1 || unit >= CAMERA_UNIT_NUM_UNITS) {
        fprintf(stderr, "invalid camera unit: %s\n", argv[1]);
        return EXIT_FAILURE;
    }
    struct sigaction action = {.sa_handler = stop_stream};
    sigemptyset(&action.sa_mask);
    sigaction(SIGINT, &action, NULL);
    sigaction(SIGTERM, &action, NULL);
    signal(SIGPIPE, SIG_IGN);
    camera_handle_t camera;
    int result = camera_open((camera_unit_t)unit,
                             CAMERA_MODE_DREAD | CAMERA_MODE_PREAD | CAMERA_MODE_PWRITE,
                             &camera);
    if (result == CAMERA_EOK) {
        camera_frametype_t format = CAMERA_FRAMETYPE_UNSPECIFIED;
        result = camera_get_vf_property(camera, CAMERA_IMGPROP_FORMAT, &format);
        if (result != CAMERA_EOK || format != CAMERA_FRAMETYPE_NV12) {
            format = CAMERA_FRAMETYPE_RGB8888;
        }
        result = camera_set_vf_property(camera,
                                        CAMERA_IMGPROP_FORMAT, format,
                                        CAMERA_IMGPROP_CREATEWINDOW, 0);
        if (result == CAMERA_EOK) {
            // The Pi 5 CSI pipeline queues buffers before exposure settles.
            result = capture(camera, argv[2], format == CAMERA_FRAMETYPE_NV12 ? 12u : 0u);
        }
        camera_close(camera);
    }
    if (result != 0 && !interrupted) {
        fprintf(stderr, "camera unit %ld capture failed (status %d)\n", unit, result);
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
