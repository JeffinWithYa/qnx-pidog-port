# Hardware compatibility

The target used for bring-up is a Raspberry Pi 5 running QNX 8.0.0 and Python
3.14 from the Raspberry Pi Quick Start Target Image. The host toolchain is QNX
SDP 8.0 with the GCC 12.2 AArch64 target.

## Native codelab controller

`pidog-native` links the C transport directly into the C++17 program. Host
tests cover the gait, offsets, PWM packets, IMU checks, LEDs and obstacle stop.
The 49-frame forward cycle matches the pinned kit’s 392 pulse widths with
zero offsets. The new C++ motion and IMU setup paths have been
cross-compiled for QNX and still need verification on a physical PiDog.

On PiDog, the steady magenta check at RGB (96, 0, 96) visibly lit all eleven
chest LEDs. The eight-second C++ commands ran on QNX. I²C reads at `0x74`
confirmed steady red and blue values for magenta, changing green and blue
values for cyan and zero brightness after each run. See the
[chest LED exercise](codelab.md#8-light-the-eleven-chest-leds-over-i²c).

## Mender OTA exercise

The [OTA chapter](codelab-mender.md) changes only the native `wag` count.
Host tests check all five permitted counts, invalid input, PWM timing and
centering. Artifacts built with `mender-artifact` 4.4.2 were signed and checked
locally with a temporary key. The C++ simulator read both payloads. Installation,
signature rejection and rollback on a physical PiDog remain unverified.

## Original port and bench results

The motion and LED observations below refer to the Python compatibility
bundle. The native controller has its own [C++ motion implementation](../native/dog_motion.cpp).
Use `./pidog-native --hardware sonar --i2c` for the optional I²C module
with the native controller.

| Feature | QNX implementation | Verification |
| --- | --- | --- |
| Legs, head and tail | Robot HAT 50 Hz PWM over `DCMD_I2C_SEND`, upstream presets, per-group motion queues | Host integration validates all 21 presets. A live rear-pad touch on QNX triggered 160 leg, six head and three tail frames in 6.50 seconds. |
| Servo calibration | Upstream offsets stored in the Robot HAT key/value format and updated atomically | Host tests exercise persisted offsets. |
| Pose and balance | Body transform and upstream inverse kinematics and IMU feedback | Host integration exercises the body pose calculation. Live balance needs a physical test. |
| Dual head touch | Active-low BCM GPIO 27 and 22, including slide detection | Both idle inputs read on QNX. Slide events verified in simulation. |
| Ultrasonic | BCM GPIO 4 trigger and GPIO 17 echo with bounded waits. Select `PIDOG_SONAR=i2c` for SunFounder's optional `0x57` I²C example. | Five GPIO measurements returned distances on QNX. Accuracy and the I²C variant need a physical test. |
| Six-axis IMU | SH3001 at `0x36`, upstream initialization, raw values and calibration over QNX I²C | QNX returned chip ID `0x61` and multi-axis samples. |
| Eleven chest LEDs | Upstream RGB driver and animations through QNX I²C at `0x74` | A two-second animation completed successfully on QNX. |
| Sound direction | Six-byte SPI transfer on CE0 and ready/reset on BCM GPIO 6 | QNX read a ready event and a bearing payload of `000000009600`, which decodes to 10°. Physical direction accuracy needs a controlled test. |
| Battery | Robot HAT A4 ADC, including two single-byte reads | QNX measured approximately 8.37 V during bring-up. |
| Speaker, sound effects, microphone | `mmrplay` for WAV/AAC, optional FFmpeg for MP3 and volume, `arecord` for WAV capture | C++ chime generated 3200 mono PCM frames on the PiDog. Both playback and capture hardware lists were empty during the course check. |
| Camera | OV5647 Sensor Framework plugin with Pi 5 image-processor tuning, and a PPM snapshot client | On the CAM/DISP1 connector (unit 4), the client saved 1536×864 frames after exposure settled. A white door read 0.97 red and 1.04 blue relative to green, and six consecutive snapshots had the same mean level. The client also captured the 1280×720 test pattern on unit 1. |
| Typed tool-calling agent | Qwen3.5-0.8B Q4_K_M in `llama-server` 0.0.9006-r1 on the Pi 5 CPU. Python checks 13 PiDog tools before they run. | On the PiDog with gait cycles held, sit, tail wag, head sweep with sonar, nod, chest lights and sensor reads completed in 7–16 s per decision after a 61 s start-up. Walking and turning were exercised with the simulated HAT. |
| Face and ball tracking, stock mobile app, voice assistants | External Vilib, SunFounder Controller and Robot HAT voice examples | These upstream integrations remain open on QNX. |

## Device selection

| Environment variable | Default or purpose |
| --- | --- |
| `PIDOG_I2C` | `/dev/i2c1` |
| `PIDOG_HAT_ADDRESS` | Probe the documented kit range `0x14` to `0x16`. Set the address if multiple controllers share a bus. |
| `PIDOG_SPI` | Pi 5 CE0 at `/dev/io-spi/spi0/dev0` when present. Uses the image's `rpi_gpio` SPI adapter otherwise. |
| `PIDOG_CONFIG` | `~/.config/pidog/pidog.conf`. Set a separate file for each robot. |
| `PIDOG_SONAR` | GPIO, or `i2c` for the optional I²C module. |
| `PIDOG_NATIVE_LIB` | Native library inside the bundle. |
| `PIDOG_SPEAKER_GPIO` | Set only for an attached amplifier and a proven QNX audio route. SunFounder identifies BCM 12 for Robot HAT 5 and BCM 20 for v4. |
| `PIDOG_AUDIO_OUT`, `PIDOG_AUDIO_IN` | Device overrides for `mmrplay -a` and `arecord -D`. |
| `PIDOG_SOUNDS` | The downloaded `sounds` directory. |
| `PIDOG_CAMERA` | Path to a capture program taking camera unit and output PPM path. |

## Camera and audio

The [SunFounder camera module](https://docs.sunfounder.com/projects/pidog/en/latest/_shared/component/cpn_camera_module.html)
uses an OV5647 sensor. The QNX Quick Start image configures its CSI connectors
for the IMX708 Camera Module 3, so the port supplies a Sensor Framework plugin
for the OV5647. `configure_ov5647.py` switches one connector to that plugin
and installs its tuning. The [README](../README.md#camera) lists the build and
installation steps. See the
[QNX Quick Start image camera and audio documentation](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html).

The plugin streams 1536×864 NV12 at 30 frames per second. The tuning, derived
from Raspberry Pi's libcamera OV5647 calibration, drives the image processor's
automatic exposure and white balance. The QNX image processor reads the
applied exposure only from IMX708 embedded data, which the OV5647 does not
send, so the plugin applies the image processor's corrections to the exposure
it set. `pidog-snapshot` keeps a unit's NV12 output and requests RGB8888 from
other units. For NV12 it discards the first 12 frames while exposure settles,
then writes a binary PPM image.

Measured indoors on the PiDog, the sensor ran at 32.4 ms and 1.75× analogue
gain. White surfaces read about 3% low in red and 4% high in blue relative to
green. The first capture after a Sensor service restart starts from the image
processor's default exposure and can still be converging. The image processor
logs "Embedded data buffer parsing failed" for every frame. The message is
harmless. The exposure control depends on the QNX 8.0 image processor library
`librpi_camera_ipa.so.0.5.1`, so check it again after a QNX update.

For audio, enumerate devices with `aplay -l` and `arecord -l`. The QNX
Quick Start documentation shows USB audio configuration. The Robot HAT
speaker's I²S route and microphone still need driver and device validation.
For upstream sound names, add `--ffmpeg ffmpeg` on the build host to
prepare WAV copies of the original MP3 assets.
