# PiDog on QNX 8

Run SunFounder PiDog on a Raspberry Pi with QNX 8.0. The port preserves the
upstream Python entry point, `from pidog import Pidog`, and its 21 motion
presets. QNX resource managers handle I²C and SPI. The target image's
`rpi_gpio` module handles the touch pads, ultrasonic trigger and echo, and the
sound module's ready line.

The [browser codelab](https://jeffinwithya.github.io/qnx-pidog-port/) starts with
flashing QNX and deploying a first script, then follows each peripheral to its
QNX driver. GitHub Pages builds it from the [Markdown source](docs/codelab.md).
The [hardware compatibility matrix](docs/compatibility.md) tracks target coverage.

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
python3 scripts/prepare.py --native build/libpidog-qnx.so --archive build/pidog-qnx.tar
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

Open `http://localhost:8765`. Edit the [lesson text](docs/codelab.md)
and run the build again to see your changes.

## License

The QNX port is [MIT licensed](LICENSE), copyright JeffinWithYa 2026. The
build downloads SunFounder's PiDog code and media separately and includes the
upstream license in local bundles as `LICENSE.sunfounder`. Review the
upstream terms before redistributing a bundle containing upstream material.
