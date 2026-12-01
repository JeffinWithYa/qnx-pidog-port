# Hardware compatibility

The target used for bring-up is a Raspberry Pi 5 running QNX 8.0.0 and Python
3.14 from the Raspberry Pi Quick Start Target Image. The host toolchain is QNX
SDP 8.0 with the GCC 12.2 AArch64 target.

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
| Camera | Optional QNX Sensor Framework PPM snapshot client | The cross-built client captured a 1280×720 RGB test pattern (unit 1) on the PiDog. Unit 2 was playback. The physical OV5647 camera was verified separately on PiCar. |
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
uses OV5647. QNX documents the IMX708 Camera Module 3 and supported USB camera
configurations for the Pi. Stock OV5647 capture requires a compatible QNX camera
driver for the Raspberry Pi CSI and Sensor Framework stack. The [companion PiCar port](https://github.com/JeffinWithYa/qnx-picar-port/tree/8f1aa4970e4c3d8296b2f59dd890853456da32ac/native) implements that driver for a Pi 5. The PiDog bench image enumerated its pattern and playback units. See the
[QNX Quick Start image camera and audio documentation](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html).

With the SDP Sensor Framework development package installed, build the
optional client with `make camera`. Add `--camera build/pidog-snapshot` to
the preparation command, then run
`python3 -m qnx_pidog --hardware snapshot frame.ppm --unit 3` on a target
with a configured Camera Module 3. The client requests RGB8888 and writes a
binary PPM image. Use the appropriate unit for another configured camera.

For audio, enumerate devices with `aplay -l` and `arecord -l`. The QNX
Quick Start documentation shows USB audio configuration. The Robot HAT
speaker's I²S route and microphone still need driver and device validation.
For upstream sound names, add `--ffmpeg ffmpeg` on the build host to
prepare WAV copies of the original MP3 assets.
