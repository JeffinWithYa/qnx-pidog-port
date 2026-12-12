# PiDog on QNX 8

Run SunFounder PiDog on a Raspberry Pi with QNX 8.0. The port preserves the
upstream Python entry point, `from pidog import Pidog`, and its 21 motion
presets. QNX resource managers handle I²C and SPI. The target image's
`rpi_gpio` module handles the touch pads, ultrasonic trigger and echo, and the
sound module's ready line.

The C++ codelab starts with flashing QNX and deploying an AArch64 executable.
Each peripheral gets its own lesson, from wire bytes to a QNX client. You then
build an IMU resource manager and combine touch, range and calibrated motion.
The Local LLM Integration lessons serve Qwen2.5 with llama.cpp on the Pi, give
PiDog a tool-calling agent, and coordinate a handoff with PiCar over ROS 2 Jazzy.
The [fault tolerance lesson](docs/codelab-missions.md#19-stop-pidog-after-the-agent-crashes)
starts a 30-second walk, kills the agent and tests the ultrasonic stop.
The [setup and peripheral lessons](docs/codelab.md), [driver workshop](docs/codelab-driver.md)
and [local LLM lessons](docs/codelab-missions.md) build into one browser course.
The [hardware compatibility matrix](docs/compatibility.md) records what ran
on the board. See [Preview the codelab](#preview-the-codelab) to open it offline.

## Build

Use QNX SDP 8.0 with the AArch64 toolchain, Git, GNU Make and Python 3.11 or
later on the development host. Use a QNX 8.0 Raspberry Pi Quick Start Target
Image with Python and Raspberry Pi GPIO support on the target. Development
and target bring-up have used Raspberry Pi 5.

```sh
git clone https://github.com/JeffinWithYa/qnx-pidog-port.git
cd qnx-pidog-port
source ~/qnx800/qnxsdp-env.sh
make
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --archive build/pidog-qnx.tar
```

On Windows, run `%USERPROFILE%\qnx800\qnxsdp-env.bat` from Command Prompt.
Use `make PYTHON=python` and pass `python` to run the preparation script.
The native build uses `qcc -Vgcc_ntoaarch64le`. The preparation script
fetches the [pinned SunFounder upstream revision](https://github.com/sunfounder/pidog/tree/cee4bff0874641143c1dad101a40ba88897a4c20)
and applies the port at build time. To work offline, pass
`--upstream /path/to/pidog` for a checkout containing that commit.
Use a fresh `--output` directory to rebuild the bundle.

## Run

```sh
scp build/pidog-qnx.tar qnxuser@qnxpi.local:
ssh qnxuser@qnxpi.local
tar -xf pidog-qnx.tar
cd pidog-qnx
./pidog-native capstone --blocked
./pidog-native --hardware imu
python3 -m qnx_pidog --hardware doctor
python3 -m qnx_pidog action
```

`doctor` reads the Robot HAT, battery, IMU identity, light-board register
and both touch inputs with the servos idle. The PiDog on the bench reported
Robot HAT `0x15` and SH3001 ID `0x61`. Input state depends on whether you
are touching the pads. If the device permission checks fail, check the
QNX image's `gpio`, `spi` and `i2c` groups and the corresponding device nodes.

Before launching a motion command, put the calibrated dog on a clear, level
floor. The hardware demo moves into its initial pose during startup.

```sh
python3 -m qnx_pidog --hardware demo --once
```

Touch either head pad to start five push-ups, three forward gait cycles, a head
sweep and a tail wag. The demo returns to its lying pose and prints a per-group
frame count and the longest observed frame time. Those measurements include
movement dwell time. Press Ctrl+C to stop the sequence and return to the resting
pose. Keep the HAT power switch accessible during physical testing.

The following commands exercise accessories separately:

```sh
python3 -m qnx_pidog --hardware light breath cyan
python3 -m qnx_pidog --hardware play
python3 -m qnx_pidog --hardware record voice.wav --seconds 3
```

The last two commands require a working QNX playback or capture endpoint.
See the [media notes](docs/compatibility.md#camera-and-audio) for the available
camera and audio paths.

## Camera

PiDog's OV5647 camera module plugs into the Pi 5 CSI connector marked
CAM/DISP1, which the Quick Start image maps to Sensor Framework unit 4 and
`/dev/i2c4`. The stock image configures that connector for the IMX708 Camera
Module 3. The port's Sensor Framework plugin drives the OV5647 instead, with
tuning for the Pi 5 image processor. Install the QNX Sensor Framework Base and
Camera API SDK packages on the host, then build a camera-enabled bundle:

```sh
make all camera camera-plugin
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --camera build/pidog-snapshot \
  --camera-plugin build/libov5647_external_camera.so --archive build/pidog-qnx.tar
```

In the extracted `pidog-qnx` directory on the Pi, preview and apply the
camera settings, then reboot the idle robot to reload the Sensor service.
For CAM/DISP0 use unit 3. The installer saves the original configuration.

```sh
python3 configure_ov5647.py --unit 4
sudo python3 configure_ov5647.py --unit 4 --apply
sudo shutdown -S reboot
```

Reconnect and capture a frame in the deployed directory. The CLI selects a
registered CSI camera by default. Pass `--unit 4` to select the tested
connector explicitly.

```sh
python3 -m qnx_pidog --hardware snapshot scene.ppm
```

To restore the original camera configuration, run
`sudo python3 configure_ov5647.py --unit 4 --rollback --apply` and reboot.
The [camera notes](docs/compatibility.md#camera-and-audio) record the
measured exposure and color.

## Give PiDog a typed task

[`lab/missions/dog_agent.py`](lab/missions/dog_agent.py) lets a local model
choose PiDog tools such as `set_posture`, `walk`, `look_around`, `wag_tail`,
`trick`, `set_lights` and `read_sensors`. Python checks each call before it
runs. Walking needs a request to move and a clear sonar reading. Each task
has a call, time and gait-cycle budget. With `llama-server` serving
Qwen3.5-0.8B on port 8085 on the Pi, start the agent from the bundle:

```sh
python3 -u lab/missions/dog_agent.py
python3 -u lab/missions/dog_agent.py --hardware --max-steps 0
```

The first command uses the simulated Robot HAT. The second moves the head,
tail and posture of the real dog while holding every gait cycle. `--replay`
runs recorded tool calls without a model. Chapter 17 of the codelab covers the
model download, server options and measured timings.

## Test without a robot

```sh
python3 -m unittest discover -s tests -v
python3 scripts/prepare.py --output build/sim
python3 tests/check_bundle.py build/sim
cd build/sim
python3 -m qnx_pidog demo
```

Simulation uses the same upstream actions and port code and records the
transactions through a simulated hardware transport. The hosted workflow
runs unit tests and integration tests on the pinned upstream.
The [QNX cross-build workflow](.github/workflows/qnx.yml) is manually
triggered on a maintainer-owned runner with QNX SDP 8.0 installed.

## Preview the codelab

```sh
python3 -m pip install -r codelab/requirements.txt
python3 scripts/build_codelab.py
python3 -m http.server 8765 --directory build/codelab
```

Open `http://localhost:8765`, or open `build/codelab/index.html` directly.
Share `build/pidog-cpp-codelab.zip` for offline use. Extract it before opening
`index.html`. It includes the source, editable driver starter, simulator and
ROS 2 package. The QNX SDP, upstream motion bundle, target packages and model
weights are separate prerequisites for the exercises that use them.

## License

The QNX port is [MIT licensed](LICENSE), copyright JeffinWithYa 2026. The
build downloads SunFounder's PiDog code and media separately and includes the
upstream license in local bundles as `LICENSE.sunfounder`. Review the
upstream terms before redistributing a bundle containing upstream material.
