/* SPDX-License-Identifier: MIT */
#include <camera/camera_api.h>
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/neutrino.h>
#include <time.h>

static int save_frame(camera_buffer_t *frame, const char *path)
{
    if (!frame->framebuf || frame->frametype != CAMERA_FRAMETYPE_RGB8888) {
        return EINVAL;
    }
    unsigned width = frame->framedesc.rgb8888.width;
    unsigned height = frame->framedesc.rgb8888.height;
    unsigned stride = frame->framedesc.rgb8888.stride;
    if (!width || !height || width > 8192 || height > 8192 || stride < 4 * width) {
        return EINVAL;
    }
    uint8_t *row = malloc(3 * width);
    if (!row) {
        return ENOMEM;
    }
    FILE *output = fopen(path, "wb");
    if (!output) {
        int saved = errno;
        free(row);
        return saved;
    }
    int result = fprintf(output, "P6\n%u %u\n255\n", width, height) < 0 ? EIO : 0;
    for (unsigned y = 0; y < height && result == 0; ++y) {
        const uint8_t *source = frame->framebuf + (size_t)y * stride;
        for (unsigned x = 0; x < width; ++x) {
            row[3 * x] = source[4 * x];
            row[3 * x + 1] = source[4 * x + 1];
            row[3 * x + 2] = source[4 * x + 2];
        }
        if (fwrite(row, 3, width, output) != width) {
            result = EIO;
        }
    }
    if (fclose(output) != 0 && result == 0) {
        result = errno;
    }
    free(row);
    return result;
}

static int capture(camera_handle_t camera, const char *path)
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
            struct _pulse pulse;
            uint64_t timeout = UINT64_C(5000000000);
            if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, &timeout, NULL) < 0
                || MsgReceivePulse(channel, &pulse, sizeof(pulse), NULL) < 0) {
                result = errno;
            } else {
                camera_buffer_t frame;
                result = camera_get_viewfinder_buffers(camera, key, &frame, NULL);
                if (result == CAMERA_EOK) {
                    result = save_frame(&frame, path);
                    int returned = camera_return_buffer(camera, &frame);
                    if (result == 0) {
                        result = returned;
                    }
                }
            }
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
        fprintf(stderr, "usage: pidog-snapshot CAMERA_UNIT OUTPUT.ppm\n");
        return EXIT_FAILURE;
    }
    long unit = strtol(argv[1], &end, 10);
    if (end == argv[1] || *end || unit < 1 || unit >= CAMERA_UNIT_NUM_UNITS) {
        fprintf(stderr, "invalid camera unit: %s\n", argv[1]);
        return EXIT_FAILURE;
    }
    camera_handle_t camera;
    int result = camera_open((camera_unit_t)unit,
                             CAMERA_MODE_DREAD | CAMERA_MODE_PREAD | CAMERA_MODE_PWRITE,
                             &camera);
    if (result == CAMERA_EOK) {
        result = camera_set_vf_property(camera,
                                        CAMERA_IMGPROP_FORMAT, CAMERA_FRAMETYPE_RGB8888,
                                        CAMERA_IMGPROP_CREATEWINDOW, 0);
        if (result == CAMERA_EOK) {
            result = capture(camera, argv[2]);
        }
        camera_close(camera);
    }
    if (result != 0) {
        fprintf(stderr, "camera unit %ld capture failed (status %d)\n", unit, result);
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
