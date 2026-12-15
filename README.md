# PiDog on QNX 8

Run a SunFounder PiDog on a Raspberry Pi 5 with a standalone C++17 controller.
The same code runs against a simulated board on Linux and the QNX I²C, SPI
and GPIO resource managers on the Pi.

**[Start the PiDog codelab](https://jeffinwithya.github.io/qnx-pidog-port/)** · [Watch the hackathon submission on YouTube (2:55)](https://youtu.be/13ix7YNEkto) · [PiCar-X README](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/README.md)

<p align="center">
  <a href="https://jeffinwithya.github.io/qnx-pidog-port/"><img src="production/media/pidog-overview.gif" width="49%" alt="PiDog walks across a rug toward a wooden reindeer. Open the PiDog codelab."></a>
  <a href="https://youtu.be/13ix7YNEkto"><img src="codelab/videos/overview.jpg" width="49%" alt="Watch PiDog and PiCar-X in the QNX Global Hackathon submission on YouTube."></a>
</p>

The [motion controller](native/dog_motion.cpp) turns foot coordinates into hip
and knee angles, applies the robot’s calibration and sends PWM commands to all
twelve servos. A guarded walk checks sonar and body tilt before each forward frame.

The [PiDog codelab](https://jeffinwithya.github.io/qnx-pidog-port/) starts with flashing QNX and deploying an AArch64 executable.
Chapters 1–14 cover sensors, gait generation, multimedia and a C++ IMU
resource manager. The core exercises run without Python or the upstream kit.
[Chapter 15](docs/codelab-missions.md#15-run-a-local-llm-on-pidog)
uses the QNX port of llama.cpp to serve Qwen3.5 0.8B on the Pi 5 CPU.
Ask PiDog to sit and wag its tail three times, then check the two tool results.
Chapter 16 simulates the orchard patrol with the [PiCar codelab](https://jeffinwithya.github.io/qnx-picar-port/). Replay it in the browser or run the
PiCar client and PiDog inspection service on one or two QNX boards over ROS 2.
PiDog measures the simulated range, walks to a 10 cm gap, sits and howls.
For a supervised run on the physical robots, follow [chapter 16, steps 7 and 8](docs/codelab-missions.md#16-multi-robot-collaboration-over-ros-2).
Use **Pause both robots** when PiDog finishes. PiCar can keep driving.
The [fault tolerance lesson](docs/codelab-missions.md#17-stop-pidog-after-the-agent-crashes)
starts a 30-second walk, kills the agent and tests the ultrasonic stop.
The [web app lesson](docs/codelab-missions.md#18-deploy-pidog--picar-patrol)
shows how to run PiDog + PiCar Patrol from the PiCar checkout and
check PiDog’s camera feed over SSH with the robot paused.
In [chapter 19, Mender OTA updates](docs/codelab-mender.md), sign a setting
that changes the C++ tail command from three wags to five. Test rejection of
unsigned and untrusted updates, then roll back to three. You can rehearse
the decisions in the browser without a robot.
The [setup and peripheral lessons](docs/codelab.md), [driver workshop](docs/codelab-driver.md),
[mission lessons](docs/codelab-missions.md) and [Mender lab](docs/codelab-mender.md)
build into one browser course.
The [hardware compatibility matrix](docs/compatibility.md) records what ran
on the board. See [Preview the codelab](#preview-the-codelab) to open it offline.

## Run the C++ codelab

From the checkout root on Linux or WSL, use GNU Make and a C++17 compiler.
The simulator accepts the same commands as the board. It never opens hardware.

```sh
make test-native test-imu
./build/pidog-native-host gait
./build/pidog-native-host capstone --blocked
./build/pidog-native-host guarded-forward --scenario tilt
```

`gait` prints 49 CSV rows of eight joint angles. The blocked task completes
one cycle before settling. The tilt trial deliberately exits with a nonzero
status and `frames=0`. [Chapter 11](docs/codelab.md#11-combine-touch-range-and-gait-into-one-task)
walks through the inverse kinematics and a change to the foot trajectory.

## Build

Activate QNX SDP 8.0 in the checkout root. On Linux, use
`source ~/qnx800/qnxsdp-env.sh`. In Windows Command Prompt, use
`call "%USERPROFILE%\qnx800\qnxsdp-env.bat"`. The commands below use the
`pidog-qnx` SSH alias from [chapter 1](docs/codelab.md#ssh-alias).

```sh
make native
ssh pidog-qnx "mkdir -p pidog-lab/pidog-qnx"
scp -O build/pidog-native pidog-qnx:pidog-lab/pidog-qnx/
ssh pidog-qnx
```

On PiDog, compare the simulated battery reading with a stationary hardware check.

```sh
cd ~/pidog-lab/pidog-qnx
chmod u+x pidog-native
./pidog-native battery
./pidog-native --hardware doctor
./pidog-native gait
./pidog-native capstone --blocked
```

Simulation is the default. Run `./pidog-native wag` to rehearse the tail
sequence. Each run reads `/data/pidog/wag-count`, which accepts one digit
from 1 to 5 and defaults to 3 if missing. Use `PIDOG_WAG_COUNT_FILE`
for a local test file. For the physical demo, follow [Servo PWM, step 6](docs/codelab.md#step-6-wag-pidogs-tail-three-times).
The command sets timer 2 and writes pulse widths only to P9. It uses this
dog’s tail offset or zero if the default file is absent.

For the C++ hardware commands `capstone` and
`guarded-forward`, first run `./pidog-native calibration`
and verify all twelve offsets against this dog’s `~/.config/pidog/pidog.conf`
or `PIDOG_CONFIG`. Follow the [servo calibration](docs/codelab.md#10-follow-a-servo-command-from-angle-to-pulse)
and floor setup in the codelab. Keep the HAT switch accessible. Run one HAT
controller at a time.

## Optional mission and Python compatibility bundle

The model client, tool agent, crash runner and shared dashboard use Python.
The kit API (`from pidog import Pidog`) and all 21 upstream presets remain
available separately. The C++ controller needs only its executable for motion.
To include the Python API, use Python 3.11 or later on the workstation and
the Quick Start image with Python and Raspberry Pi GPIO support on PiDog.

```sh
make all
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --archive build/pidog-qnx.tar
```

On Windows use `python` for the preparation command.
The preparation script fetches the [pinned SunFounder upstream revision](https://github.com/sunfounder/pidog/tree/cee4bff0874641143c1dad101a40ba88897a4c20)
and applies the port at build time. To work offline, pass
`--upstream /path/to/pidog` for a checkout containing that commit.
Use a fresh `--output` directory to rebuild the bundle.

### Run the compatibility bundle

```sh
scp -O build/pidog-qnx.tar pidog-qnx:pidog-lab/
ssh pidog-qnx
cd ~/pidog-lab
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
tail and posture of the real dog while holding every gait cycle. The Python
agent applies zero correction for missing offsets. Verify this dog’s alignment
before running on hardware, especially if a previous calibration was lost. `--replay`
runs recorded tool calls without a model. Chapter 15 of the codelab covers the
model download, server setup and a complete simulated run.

## Test the optional bundle without a robot

```sh
make test-cli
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
File links open on GitHub. For local copies, choose **Download lab sources**.
Share `build/pidog-cpp-codelab.zip` for offline use. Extract it before opening
`index.html`. It includes the source, editable driver starter, simulator and
ROS 2 package, plus the Mender packaging, signing and installation scripts.
The QNX SDP, optional mission bundle, target packages, `mender-artifact` and
model weights are separate prerequisites for the exercises that use them.

### Walkthrough videos

The builder looks for the finished MP4s in
`../PiDog-Walkthrough`. Set `CODELAB_VIDEO_DIR` to use another folder with
the same filenames. Keep the original recordings outside Git. Local videos
are copied into the ignored `build/codelab/videos` folder and included in
the offline course ZIP.

GitHub Pages uses the YouTube IDs in [videos.json](codelab/videos.json).
PiCar and PiDog share the flash, SSH, boot and Orchard Patrol videos.
The player loads YouTube only when you select a video. A local build uses
the MP4 when available and keeps a **Watch on YouTube** link in the player.
To preview the hosted version, build into a fresh output folder with
`CODELAB_VIDEO_DIR` set to an empty directory. When replacing a video,
upload any matching [WebVTT file](codelab/videos) as English captions.

## License

The QNX port is [MIT licensed](LICENSE), copyright JeffinWithYa 2026. The
build downloads SunFounder's PiDog code and media separately and includes the
upstream license in local bundles as `LICENSE.sunfounder`. Review the
upstream terms before redistributing a bundle containing upstream material.
