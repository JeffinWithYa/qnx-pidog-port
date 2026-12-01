# Boot QNX 8.0 and trace PiDog's peripherals

Use a SunFounder PiDog V2 and Raspberry Pi 5 to learn how an application reaches
hardware on QNX. You'll flash the Quick Start Target Image, transfer a Python
script over SSH, cross-compile an AArch64 library, and follow real GPIO, I²C,
SPI, audio and camera paths. The final exercise combines those lessons in a
touch-triggered motion program.

For the hands-on exercises, use a PiDog V2 with Raspberry Pi 5, its Robot HAT and
battery, a microSD card and reader, and a Windows or Linux development computer.
Use Ethernet for the first boot if you can. A micro-HDMI display and USB keyboard
give you a local console if networking is unavailable. A USB audio device with
input and output is optional for the audio exercise. The camera exercise can use
the QNX test-pattern source with the kit as shipped. SunFounder lists the Pi 5
as compatible with V2. [SunFounder kit revisions](https://docs.sunfounder.com/projects/pidog/en/latest/faq.html)

- [Flash and boot QNX](#1-flash-the-qnx-image-and-boot-the-pi)
- [Connect and deploy your first script](#2-connect-over-ssh-and-copy-a-python-script)
- [Find the QNX device drivers](#3-find-the-drivers-that-own-the-devices)
- [Trace GPIO, I²C and SPI peripherals](#5-trace-the-low-speed-peripherals)
- [Follow a servo command](#6-follow-a-servo-command-from-angle-to-pulse)
- [Explore audio and the camera service](#7-discover-the-speaker-microphone-and-camera-paths)

## 1. Flash the QNX image and boot the Pi

1. Get a QNX Everywhere license through myQNX, deploy it, and install the
   QNX Software Center on your computer.
2. In Software Center, install **QNX SDP 8.0** (`com.qnx.qnx800`) and
   **Quick Start Target Image for Raspberry Pi 5**
   (`com.qnx.qnx800.quickstart.rpi5`). The SDP provides the compiler and
   target headers. The Quick Start package provides the operating system image
   that the Pi will boot.
3. Open the SDP installation's `images` directory. If your package contains
   split archives, follow the included README. The package used on the bench
   put the parts under `images/rpi5`. From that directory, run
   `sh ./unpack_rpi5_image.sh` in a Linux shell or Git Bash on Windows.
   That package writes `rpi5/rpi5.img`. Check that you have the Pi 5 image.
4. Open Raspberry Pi Imager. Select **Raspberry Pi 5**, choose **Use custom**
   for the operating system and select the extracted QNX `.img`. Choose your
   microSD card and verify its capacity and drive name. Writing the image erases
   that card. Decline Raspberry Pi Imager's OS customization prompt.
5. Once the write and verification finish, eject the card and insert it in the
   powered-off Pi. Connect Ethernet to the same network as your computer.
   Power the PiDog and wait for the QNX welcome screen or the network to come up.

For Wi-Fi, configure `wpa_supplicant.conf` on the card's boot partition before
booting. The same partition contains the `network` file where the hostname is
set. Use the QNX instructions for your image build. [Installing the QNX Quick Start Target Image](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/install.html)

**Two robots on Wi-Fi** Run `ifconfig bcm0` on each board's console and
compare the `ether` lines. Some Pi 5 Quick Start images ship with the same
Wi-Fi MAC address. An access point can then treat both robots as one station
and disconnect the first when the second joins, even if their IP addresses
differ. QNX tracks this as QNXE-2016. [QNX Everywhere release notes](https://qnx.com/developers/docs/qnxeverywhere/rel_notes.html)

If the addresses match, use the console or SSH over Ethernet
(`ifconfig cgem0` shows the wired address). On each affected board, save a
backup and open its Wi-Fi firmware settings.

```sh
wifi_cfg='/etc/wifi/firmware/brcmfmac43455-sdio.raspberrypi,5-model-b.txt'
grep '^macaddr=' "$wifi_cfg"
test -f "$HOME/wifi-nvram.original" || cp "$wifi_cfg" "$HOME/wifi-nvram.original"
sudo vim "$wifi_cfg"
```

Set the `macaddr=` line to a locally administered unicast address assigned
to that robot. For example, a lab could reserve `02:00:00:00:10:01` for
PiCar and `02:00:00:00:10:02` for PiDog. Check both are unused on your LAN.
Save and reboot. On each console run `ifconfig bcm0` again and record the
new `ether` and `inet` values. DHCP may assign a new IP. With both robots
powered on, ping each numeric IP from your workstation. To recover, use the
console or Ethernet to copy `$HOME/wifi-nvram.original` back to the firmware
settings file with `sudo cp`, then reboot.

**Checkpoint** The Pi reaches the QNX welcome screen or appears on your
network. The card has a FAT boot partition for Pi firmware and QNX
configuration. The OS image filesystem loads early in boot, and your account's
home directory is on the writable data partition. [QNX filesystem layout on Raspberry Pi](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/qnxos_on_rpi.html)

## 2. Connect over SSH and copy a Python script

On a fresh image, the documented console login is `qnxuser` with the initial
password `qnxuser`. Change it with `passwd`. Use the `qnxuser` account
for this lab. Replace `PIDOG_IP` below with the PiDog's numeric IP from
`ifconfig` so the alias reaches the intended board even if two robots
advertise the default name `qnxpi.local`.
Windows OpenSSH can use the MAC setting shown here.
[QNX console and SSH instructions](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/interacting-with-the-system.html)

Add this entry to your computer's SSH config, `~/.ssh/config` on Linux or
`%USERPROFILE%\.ssh\config` on Windows. The alias keeps the settings the
same for `ssh` and `scp`.

```sshconfig
Host pidog-qnx
    HostName PIDOG_IP
    User qnxuser
    MACs hmac-sha2-256
```

If Windows OpenSSH still reports a MAC error, add `Ciphers aes128-ctr`
to this host entry. That pair worked with the lab's Windows client and
quick-start image.

**On your computer**

```sh
git clone https://github.com/JeffinWithYa/qnx-pidog-port.git
cd qnx-pidog-port
ssh pidog-qnx
```

**On the Pi**

```sh
uname -a
id
pwd
mkdir -p "$HOME/pidog-lab"
exit
```

Check for `QNX`, `8.0.0`, `RaspberryPi5` and `aarch64le` in
`uname -a`. `id` reports the account and supplementary groups you'll use
to access devices. The bench image reported `gpio`, `i2c`, `spi` and
`sensor` among the user's groups.

**On your computer**

```sh
scp lab/hello_qnx.py pidog-qnx:pidog-lab/
ssh pidog-qnx
```

**On the Pi**

```sh
cd "$HOME/pidog-lab"
python3 hello_qnx.py
```

Read [`lab/hello_qnx.py`](../lab/hello_qnx.py). `platform.system()`
reports the OS of the running interpreter. `Path.home()` shows which
account owns the directory you used for deployment. `find_spec("rpi_gpio")`
checks whether Python can find the image's GPIO extension without opening a
GPIO line. The same script runs on your computer, so try it in both shells
and compare the reported OS, CPU, home directory and module availability.

**Checkpoint** The copy on the Pi reports QNX and finds `rpi_gpio`. You can
now change the file on your computer, copy it over again, and see the result
on the target. [QNX Python deployment guide](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.interfacing/topic/rpi/rpi_GPIO_with_python.html)

## 3. Find the drivers that own the devices

**On the Pi**

```sh
ls -ld /dev/gpio
ls -l /dev/i2c1 /dev/io-spi/spi0/dev0
sudo pidin ar | grep -E 'procnto|rpi_gpio|i2c|spi|io-snd|sensor'
```

Use `id` and `ls -l` together. On the bench, `/dev/i2c1` belonged to
the `i2c` group and `/dev/io-spi/spi0/dev0` belonged to `spi`. The
privileged process listing showed `rpi_gpio`, `i2c-dwc-rpi5`,
`spi-dwc`, `io-snd` and the `sensor` service. Running the lab as
`qnxuser` lets the device permissions tell you where access fails.

In QNX, a resource manager is a server that registers a pathname such as
`/dev/i2c1`. The client obtains a file descriptor with `open()` and sends
an operation with `devctl()`. The kernel mediates the message exchange.
The resource manager and its driver do the hardware work and reply to the client.
This is why a device node, the account's permission to open it and a responding
peripheral are three different checkpoints. [QNX IPC and resource managers](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.qpg/topic/sysarch_IPC_and_resmgr.html)

```text
PiDog Python code
  |-- rpi_gpio extension --> QNX GPIO server --> Raspberry Pi GPIO
  |-- ctypes + native library --> devctl --> QNX I2C or SPI resource manager
  |-- mmrplay / arecord --> QNX multimedia and audio services
  `-- native snapshot client --> QNX Sensor Framework --> configured camera source
```

**Exercise** Choose `/dev/i2c1` and identify the client, device path, server
and bus from the listing. A permission error points to the client/device
boundary. A no-acknowledgment error after a successful open points to the
transaction on the bus.

## 4. Cross-compile and transfer the port

**On your computer**, leave the SSH session with `exit`. In the clone,
load your QNX SDP environment. The examples assume an installation named
`qnx800` in your home directory. Substitute the path selected in Software Center.

**Linux shell**

```sh
source ~/qnx800/qnxsdp-env.sh
qcc -V
make
python3 scripts/prepare.py --native build/libpidog-qnx.so --archive build/pidog-qnx.tar
```

**Windows Command Prompt**

```bat
call "%USERPROFILE%\qnx800\qnxsdp-env.bat"
qcc -V
make PYTHON=python
python scripts\prepare.py --native build/libpidog-qnx.so --archive build/pidog-qnx.tar
```

Read the build rule in [`Makefile`](../Makefile). The target
`gcc_ntoaarch64le` matches the Pi's architecture and QNX ABI. `-fPIC -shared`
produces a library that Python loads on the target with `ctypes.CDLL()`.
Follow `_call()` in [`transport.py`](../qnx_pidog/transport.py) to see how
the port declares the C arguments and turns a driver status code into a Python
`OSError`.

Then open [`scripts/prepare.py`](../scripts/prepare.py). It fetches the pinned
SunFounder commit, applies the QNX adapters, and stages the resulting Python
files with the newly built library and upstream license. You can point
`--upstream` at a local Git checkout containing the pinned commit. On repeated
builds use a fresh `--output` directory.

**On your computer**

```sh
scp build/pidog-qnx.tar pidog-qnx:pidog-lab/
ssh pidog-qnx
```

**On the Pi**

```sh
cd "$HOME/pidog-lab"
tar -xf pidog-qnx.tar
cd pidog-qnx
python3 -m qnx_pidog --hardware doctor
```

Read `diagnostic()` in [`qnx_pidog/__main__.py`](../qnx_pidog/__main__.py).
It checks the HAT address, battery ADC, IMU ID, LED board register and touch
inputs without writing servo pulse widths. The PiDog used for this lab
reported a HAT at `0x15` and an IMU ID of `0x61`. Use those readings
to establish a baseline before adding motion.

**Checkpoint** Python on the Pi can load the AArch64 library and read the
attached hardware. If the library fails to load, confirm that it is present in
the unpacked directory and was built with the QNX AArch64 toolchain. If a
device read fails, check the device path and permissions from step 3, then HAT
power and the cable for that peripheral.

## 5. Trace the low-speed peripherals

Run these commands from the unpacked bundle on the Pi. The teaching probes in
[`qnx_pidog/lab.py`](../qnx_pidog/lab.py) initialize one peripheral at a time
with the servos idle. Run one hardware program at a time. Each probe has a
bounded sample count and restores its GPIO inputs when it finishes.

### 5.1 Head touch pads through GPIO

```sh
python3 -m qnx_pidog.lab --hardware touch --samples 400
```

Press and release the rear pad, then the front pad. Slide between them within
about half a second. The event codes are `N` for idle, `L` for rear,
`R` for front, `LS` for rear-to-front, and `RS` for front-to-rear.

**Follow a touch from the pin to the terminal.**

1. `DualTouch("D2", "D3")` opens the two inputs through `Pin`. The port
   uses BCM numbering and maps the HAT labels to GPIO 27 and 22. The pull-up
   keeps a line high at rest. A touch pulls it low, so the upstream
   `DualTouch.read()` treats zero as an active pad.
2. In the code below, the input branch selects the direction and pull-up
   through the QNX `rpi_gpio` Python extension. `gpio.input(pin)` reads the
   level through the GPIO resource manager. In the process listing it appears
   as the `rpi_gpio` server. The QNX server drives the Pi header on behalf of
   the application. [QNX GPIO server and Python API](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.interfacing/topic/rpi/rpi_GPIO_python_qnx.html)

```python qnx_pidog/transport.py
def setup(self, pin, output=False, pull_up=False, initial=False):
    with self.lock:
        gpio = self.gpio
        if output:
            gpio.setup(pin, gpio.OUT)
            gpio.output(pin, gpio.HIGH if initial else gpio.LOW)
        else:
            gpio.setup(pin, gpio.IN, gpio.PUD_UP if pull_up else gpio.PUD_OFF)

def read_pin(self, pin):
    return bool(self.gpio.input(pin))
```

3. The upstream code compares pad order and monotonic timestamps to distinguish
   a slide from a single press. The teaching loop checks `pads.read()` every
   50 ms and prints the event only when it changes. If you skip straight from
   no touch to a very fast tap and back, the program can miss it between
   observations. The `finally` block releases both inputs when the probe ends.

```python qnx_pidog/lab.py
        event = pads.read()
        if event != previous:
            print(f"{monotonic() - started:.3f} s  touch={event}", flush=True)
            previous = event
        sleep(0.05)
finally:
    pads.close()
```

Run `python3 -m qnx_pidog.lab touch --samples 4` without `--hardware` to
see the programmed sequence `N → L → LS → N`. On the Pi, a stuck active
value with both pads released points to the signal level or wiring. An
error opening GPIO points to the QNX extension, server or permissions.

**Exercise** In your clone, change the final `sleep(0.05)` in `touch()`
to `sleep(0.2)`. Use a fresh bundle, or copy just the changed module from
your computer with
`scp qnx_pidog/lab.py pidog-qnx:pidog-lab/pidog-qnx/qnx_pidog/`.
Compare how many quick taps you catch. Restore the original interval for the
remaining lessons. This experiment measures what a polling loop can observe.

### 5.2 Ultrasonic ranging through GPIO

```sh
python3 -m qnx_pidog.lab --hardware sonar --samples 25
```

Hold a flat object in front of the transducers and try two measured distances,
such as 30 and 60 cm. Record several readings at each distance, then point
toward an open area and look for `no echo`.

**Trace the trigger and echo.** In `sonar()`, notice the constructor order
`Ultrasonic(Pin("D1"), Pin("D0"))`. D1 (BCM 4) is the trigger output and
D0 (BCM 17) is the echo input. Both use the same QNX GPIO server as the touch
pads. The port first waits for an idle echo line, then asks the module to fire.

```python qnx_pidog/transport.py
def measure_echo(trigger, echo, timeout, *, clock=monotonic, delay=sleep):
    """Return distance in cm or -1 when the sensor times out."""
    deadline = clock() + timeout
    while echo.value():
        if clock() >= deadline:
            return -1.0
    trigger.value(1)
    try:
        # Busy-wait for the short trigger pulse. A scheduler sleep can overrun it.
        start = clock()
        while clock() - start < 0.000_010:
            pass
    finally:
        trigger.value(0)
    deadline = clock() + timeout
    while not echo.value():
        if clock() >= deadline:
            return -1.0
        delay(0)
    start = clock()
    while echo.value():
        if clock() - start >= timeout:
            return -1.0
    return (clock() - start) * 17_150
```

1. The short busy-wait requests at least 10 μs high, and the `finally`
   block pulls the trigger low. Python and the GPIO calls add timing overhead.
2. `while not echo.value()` waits for the rising edge. The next timestamp
   starts the high-time measurement, which ends when the input reads low.
   A monotonic clock measures elapsed time across wall-clock changes.
3. The echo covers two trips. At roughly 343 m/s, the one-way distance in cm
   is the high time in seconds multiplied by 17,150. A 2 ms echo gives about
   34 cm. A timeout returns `-1.0`, which the probe prints as `no echo`.
   An I/O exception instead points to the device interface.

**Exercise** Compare variation against your tape measure. The data is timed in
the application from GPIO reads and can vary with scheduling and reflections.
Compare an echo on an oscilloscope or logic analyzer if you have one. The
test separates time observed by the application from the electrical pulse.

If you have the optional I²C ultrasonic module, use `sonar --i2c`. The
module times the echo itself. The app sends `0x01` to device `0x57`,
waits for conversion, then issues a combined I²C read for the result.

```python qnx_pidog/hat.py
def read(self):
    self.bus.send(self.address, b"\x01")
    sleep(0.2)
    raw = int.from_bytes(self.bus.receive(self.address, 3, 0), "big")
    return raw / 10_000 if raw else -1.0
```

The GPIO probe was exercised on the bench. You can exercise this I²C path
in simulation with `python3 -m qnx_pidog.lab sonar --i2c --samples 1`.

### 5.3 Battery ADC through I²C

```sh
python3 -m qnx_pidog.lab --hardware battery
```

**Read the command and response.** The ADC is on the HAT's microcontroller.
The port opens `/dev/i2c1`, sets 100 kHz with
`DCMD_I2C_SET_BUS_SPEED` and supplies the HAT's seven-bit address in each
request. The bench HAT answered at `0x15`. Keep its address distinct from
command byte `0x13`, which selects battery channel A4.

```python qnx_pidog/hat.py
def get_battery_voltage():
    bus = transport()
    with bus.lock:
        address = bus.hat_address()
        bus.send(address, b"\x13\x00\x00")
        raw = int.from_bytes(bus.receive(address, 1) + bus.receive(address, 1), "big")
    if raw > 4095:
        raise OSError(f"Robot HAT battery ADC returned invalid 12-bit value {raw}")
    return raw * 9.9 / 4095
```

1. `bus.send()` uses `DCMD_I2C_SEND` for `13 00 00`.
2. Each `receive(address, 1)` omits the register argument and selects
   `DCMD_I2C_RECV`. The HAT returns the high byte first. One Python lock
   covers the command and both reads so another in-process sensor request
   cannot slip between them.
3. The two bytes `0c 80` form `0x0c80`, or 3200 counts. A 12-bit
   maximum of 4095 corresponds to the ADC's 3.3 V reference. Multiply by
   three to restore the voltage before the HAT's divider.
   [SunFounder battery ADC reference](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/onboard_mcu.html)

**Exercise** With the formula, predict the voltage for ADC count 3200.
The simulator returns that count and prints about 7.736 V. Compare that
control result with the live voltage, which varies with charge and load.

### 5.4 SH3001 accelerometer and gyroscope through I²C

```sh
python3 -m qnx_pidog.lab --hardware imu --samples 30
```

Start with the dog still. Then tilt it gently with the motors idle and compare
the axes. Gravity affects the accelerometer while the dog is held at an angle.
The gyroscope responds to rotation while you change that angle.

**Follow a 12-byte read through QNX.** The upstream `Sh3001` driver
initializes the chip. The probe reads register `0x0f` at address `0x36`
and expects chip ID `0x61`. Each sample then reads the block at register
`0x00` and interprets it in the order the sensor sends it.

```python qnx_pidog/lab.py
packet = bus.receive(0x36, 12, register=0x00)
values = struct.unpack("<6h", packet)
print(f"{packet.hex(' ')}  accel={values[:3]}  gyro={values[3:]}", flush=True)
```

In `QnxTransport.receive()`, passing a register selects
`pidog_i2c_read_register` through `ctypes`. The C function places a QNX SDK
header and byte area together in memory and passes their address to
`devctl()`. This is the request that reaches the I²C resource manager.

```c native/transport.c
message.header = (i2c_sendrecv_t){ .slave = {address, I2C_ADDRFMT_7BIT},
                                  .send_len = 1, .recv_len = size, .stop = 1 };
message.data[0] = reg;
int status = devctl(fd, DCMD_I2C_SENDRECV, &message, sizeof(message.header) + size, NULL);
if (status == 0) {
    memcpy(bytes, message.data, size);
}
return status;
```

1. The file descriptor comes from opening `/dev/i2c1`. The header says to
   send one byte of register selection to a seven-bit address and receive
   `size` bytes. The driver handles the write followed by the read in one
   request. `.stop = 1` asks for STOP at the end of the operation.
2. The same message buffer carries the reply. QNX `devctl()` returns
   `EOK` (zero) on success or an error code. The wrapper copies reply
   bytes only on success. The Python boundary raises `OSError` with the
   returned code so a failed transfer does not become a fake sensor value.
   [Combined transfer](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.custom_bsp/topic/i2c/i2c_framework_DCMD_I2C_SENDRECV.html) · [devctl return values](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/d/devctl.html)
3. In `<6h`, `<` means little-endian and `h` means a signed 16-bit
   number. The first three numbers are acceleration counts, the last three
   angular-rate counts. On the bench a packet started with `b1 a1`, or
   `0xa1b1`, which decodes to −24,143. Calibration and orientation
   affect interpretation. The probe saves no calibration changes.

**Exercise** Stop the Python probe and read the same register block using a
QNX command-line client. `isendrecv` sends the same `DCMD_I2C_SENDRECV` to
the device node. The first command should report `Data recvd: 61h`. The
second returns 12 bytes with values that vary with the robot's position.
If the utility can read the block and Python fails, trace the Python
library path and argument definitions next.
[QNX isendrecv reference](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/i/isendrecv.html)

```sh
isendrecv -n /dev/i2c1 -a 0x36 -l 1 0x0f
isendrecv -n /dev/i2c1 -a 0x36 -l 12 0x00
```

### 5.5 Eleven RGB chest LEDs through I²C

```sh
python3 -m qnx_pidog --hardware light monochromatic red --seconds 2
python3 -m qnx_pidog --hardware light breath cyan --seconds 3
```

**Follow one frame to the LED board.** The CLI chooses an effect, a
brightness, and a deadline. The upstream `show()` calculates or advances
frames while the loop runs. The `finally` block clears the board on exit.

```python qnx_pidog/__main__.py
light = RGBStrip(nums=11)
try:
    light.set_mode(args.style, args.color, bps=1, brightness=0.25)
    end = monotonic() + args.seconds
    while monotonic() < end:
        light.show()
finally:
    light.close()
```

Open `pidog/rgb_strip.py` in the deployed bundle and find `display()`.
The upstream driver writes the page-select register `0xfd` on device
`0x74`, then sends brightness values in blocks. For the 11-pixel PiDog
frame, the first color payload starts at `0x20`. The driver then advances
the start register by `0x10` for the next color block.

```python qnx_pidog/hat.py
def write_i2c_block_data(self, address, register, values):
    data = bytes(max(0, min(255, int(value))) for value in values)
    self.bus.send(address, bytes((register,)) + data)
```

The adapter clamps each channel value to one byte and prefixes it with the
register. For a frame, `bus.send()` passes that buffer through
`pidog_i2c_send()` and `DCMD_I2C_SEND` on `/dev/i2c1`. The seven-bit
address goes in the QNX header. The first payload byte is a register on the
LED chip. The RGB protocol and the QNX transport meet at that boundary.
[QNX send-only I²C transfer](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.custom_bsp/topic/i2c/i2c_framework_DCMD_I2C_SEND.html)

**Exercise** Compare a steady color with a breathing pattern. They use the
same bus and address. The Python renderer changes the values that it sends
over time.

### 5.6 Sound direction through GPIO and SPI

```sh
python3 -m qnx_pidog.lab --hardware ears --samples 300
```

Make a sharp sound on one side of the stationary dog and repeat on the other
side. Compare the reported bearings over several trials. If it is quiet
throughout the sample window, the script prints only its listening prompt.

**Follow one detection across two interfaces.** First the GPIO server reads
BCM 6. When the ready line goes low, the probe calls `read()`. It exchanges
bytes on the already-open SPI device and interprets a packet from the
bearing module.

```python qnx_pidog/ears.py
def isdetected(self):
    return not self._busy.value()

def read(self):
    try:
        data = self._bus.spi_exchange(bytes(6))
        if len(data) != 6:
            raise OSError("sound direction module returned a short SPI reply")
        angle = int.from_bytes(data[4:], "little")
        return (160 - angle) % 360 if 0 <= angle < 360 else -1
    finally:
        self.busy_reset()
```

On the Pi 5 bench image, `/dev/io-spi/spi0/dev0` selects SPI0 and chip
select 0. `pidog_spi_configure()` sends `DCMD_SPI_SET_CONFIG` to set an
eight-bit, MSB-first word at 10 MHz. A legacy image can use the GPIO
extension's SPI adapter when that device node is absent.

```c native/transport.c
spi_xchng_t *message = (spi_xchng_t *)storage;
message->nbytes = size;
memcpy(message->data, bytes, size);
int status = devctl(fd, DCMD_SPI_DATA_XCHNG, message, sizeof(*message) + size, NULL);
if (status == 0) {
    memcpy(bytes, message->data, size);
}
```

Each clock moves transmit and receive bits at the same time. Six zero bytes
give the module 48 clocks to respond. The module sends the least significant
byte of the bearing first, even though the bits within each byte are sent
MSB-first. The bench packet `00 00 00 00 96 00` yields `0x0096` (150°),
which the app reports as 10°. The `finally` block re-arms the board by
driving BCM 6 high briefly, then returning it to input. A ready line that
never asserts and a failed SPI exchange are different failure points.
The bearing module returns angles. The separate audio capture path returns
PCM samples.
[QNX symmetric SPI transfer](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.devctl/topic/spi/dcmd_spi_data_xchng.html)

## 6. Follow a servo command from angle to pulse

```sh
python3 -m qnx_pidog.lab pwm
```

This probe shows the wire bytes using the simulated transport. Expect these
five writes for the three tail angles.

```text
0x14  register=0x46  wire=46 0f ff  value=4095
0x14  register=0x42  wire=42 01 5f  value=351
0x14  register=0x29  wire=29 00 cc  value=204
0x14  register=0x29  wire=29 01 33  value=307
0x14  register=0x29  wire=29 01 99  value=409
```

**Follow `Servo.angle(0)` from Python to the HAT.** The lab calls the same
servo API as the real robot. Its simulated transport records the writes,
while the hardware transport sends them using `DCMD_I2C_SEND`.

```python qnx_pidog/hat.py
def _write16(bus, address, register, value):
    bus.send(address, bytes((register,)) + value.to_bytes(2, "big"))


def pulse_ticks(degrees):
    if not isfinite(degrees):
        raise ValueError("servo angle must be finite")
    degrees = max(-90, min(90, degrees))
    return int((500 + (degrees + 90) * 2000 / 180) * PERIOD / 20_000)
```

1. P9 is the tail. The initializer computes `channel // 4`, so P9 uses
   timer 2 along with P8, P10 and P11. The first two writes set the
   period (`0x44 + 2`) and prescaler (`0x40 + 2`) for that timer.
2. `pulse_ticks()` maps the angle range to pulses of 500–2500 μs. At 50 Hz
   the full period is 20,000 μs. A 0° command maps to 1500 μs, then to
   `int(1500 * 4095 / 20000)`, or 307 ticks.
3. The channel register is `0x20 + 9`. `_write16()` puts the register
   first, then the high and low bytes of 307. The wire bytes are
   `29 01 33`. QNX's driver handles the I²C message. The HAT generates
   the repeating PWM waveform between updates.
[Robot HAT PWM register map](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/onboard_mcu.html)

| Servo group | Robot HAT PWM channels | Input to the motion code |
| --- | --- | --- |
| Legs | P2, P3, P7, P8, P0, P1, P10, P11 | Four hip and knee pairs |
| Head | P4, P6, P5 | Yaw, roll, pitch with limits and pitch offset |
| Tail | P9 | One angle |

The angle passed to `Servo.angle()` in normal motion includes the
per-servo calibration offset. This is the command for a frame of angles.

```python qnx_pidog/hat.py
def servo_write_all(self, angles):
    values = self._angles(angles, len(self.servos))
    with self._lock:
        self.servo_write_raw([value + offset for value, offset in zip(values, self.offset)])
        self.servo_positions = values
```

`Robot.servo_move()` compares this frame with the previous commanded frame
and waits long enough for the requested speed and angle change. That software
dwell is measured in the capstone. The PWM period belongs to the HAT timer.
The upstream configuration keys are `legs_servo_offset_list`,
`head_servo_offset_list` and `tail_servo_offset_list` in
`~/.config/pidog/pidog.conf`. You can point `PIDOG_CONFIG` at a
compatible file from another installation of the **same robot**. Complete
the [SunFounder assembly and calibration procedure](https://docs.sunfounder.com/projects/pidog/en/latest/)
before applying motion to an uncalibrated kit.

**Exercise** Predict the last two bytes for 0° and identify which register
would change if you previewed a head yaw servo on P4. Check by changing
`Servo("P9")` to `Servo("P4")` in the simulation probe and running it
again. Expect the channel register to move from `0x29` to `0x24`, plus
a different timer group.

## 7. Discover the speaker, microphone and camera paths

### 7.1 Speaker and microphone

#### Find the QNX audio route

First check the audio server and see which hardware endpoints it can use.

```sh
sudo pidin ar | grep -E 'io-snd|mm-renderer'
aplay -l
arecord -l
```

On the Pi 5 bench image, `io-snd` was running and both device lists were
empty with just the PiDog connected. A running service and an installed
player are two checkpoints. A detected output and input device are the
next two. Connect a QNX-supported USB audio device with playback and capture
for the physical exercise. If it fails to appear, use the Quick Start
image's audio instructions. The stock HAT speaker route and microphone
still require driver and device validation.
[QNX Quick Start audio setup](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#audio)

#### Generate samples and package them as WAV

The generation exercise runs on the Pi even with an empty audio device list.

```sh
python3 -c "from qnx_pidog.media import tone; tone('lab-tone.wav')"
python3 -c "import wave; w=wave.open('lab-tone.wav','rb'); print(w.getparams()); w.close()"
```

The function generates a sine wave in software. It uses a short fade at
the start and end, then writes the sample data with Python's `wave` module.

```python qnx_pidog/media.py
with wave.open(os.fspath(path), "wb") as wav:
    wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
    wav.writeframes(struct.pack(f"<{samples}h", *values))
```

The header describes one channel, two bytes per sample and a 16 kHz sample
rate. `struct.pack()` writes signed little-endian samples. On the Pi the
probe reported 3,200 frames, or 0.2 seconds. Copy `lab-tone.wav` back with
`scp` if you want to listen through your computer's audio device.

#### Send playback to the multimedia renderer

With a playback and capture route present, try the three entry points.

```sh
python3 -m qnx_pidog --hardware play ./lab-tone.wav
python3 -m qnx_pidog --hardware record voice.wav --seconds 3
python3 -m qnx_pidog --hardware play ./voice.wav
```

In `Music.sound_play_threading()`, the subprocess is the boundary between
the port and the QNX multimedia stack. The port passes an input file to
`mmrplay`. The utility uses the multimedia renderer service, which
opens the configured QNX audio output route.

```python qnx_pidog/media.py
command = [os.environ.get("PIDOG_PLAYER", "mmrplay")]
device = os.environ.get("PIDOG_AUDIO_OUT")
if device:
    command.extend(["-a", device])
self._player = subprocess.Popen([*command, str(path)])
return self._player
```

With `PIDOG_AUDIO_OUT` unset, the renderer picks its default. If you
configure the variable, its value becomes the device argument after
`mmrplay -a`. The blocking wrapper waits for the child and checks the
exit status. On the Pi, running `mmrplay "$PWD/lab-tone.wav"` directly
isolates the renderer and device route from the Python wrapper.

On a Robot HAT with a working speaker route, the amplifier-enable line is a
separate control. In `Music.sound_play_threading()`, `PIDOG_SPEAKER_GPIO`
lets the port assert the board's enable line before launching the player. The
audio service still needs a device that can carry the PCM stream.

#### Capture audio and validate the frames

`record_wav()` passes a duration and output file to the QNX `arecord`
utility. Add `PIDOG_AUDIO_IN` to choose a capture PCM name with `-D`.
Use `arecord -L` to list the available PCM names on the image.

```python qnx_pidog/media.py
command = [os.environ.get("PIDOG_RECORDER", "arecord"),
           "-d", str(seconds)]
device = os.environ.get("PIDOG_AUDIO_IN")
if device:
    command.extend(["-D", device])
subprocess.run([*command, str(output)], check=True, timeout=seconds + 10)
with wave.open(os.fspath(output), "rb") as wav:
    if not wav.getnframes():
        raise OSError("the recorder produced an empty WAV file")
```

The subprocess timeout bounds the wait. `check=True` exposes a nonzero
exit from the utility. Opening the WAV checks that it contains frames.
To verify that sound reached the microphone, speak or clap while recording
and listen back. A valid file can still contain silence.

**Exercise** Run the following from your computer after recording. Compare
the capture parameters with the tone's 16 kHz, one-channel PCM.

```sh
scp pidog-qnx:pidog-lab/pidog-qnx/voice.wav .
python3 -c "import wave; w=wave.open('voice.wav','rb'); print(w.getparams()); w.close()"
```

### 7.2 Camera, buffers and QNX pulses

#### Discover the camera units

The booted QNX `sensor` service loads configured sources. The Pi 5
Quick Start configuration lives at `/etc/config/sensor/sensor_rpi5.conf`.
The camera sample lists the units visible to an application.

```sh
sudo pidin ar | grep -E '[s]ensor '
camera_example2_events
camera_example2_events -u 1
```

Use the second command if the inventory lists the test-pattern unit 1.
It starts a QNX-supplied event-mode sample. Wait for
`CAMERA_STATUS_VIEWFINDER_ACTIVE` and the channel averages, then press a
key in the SSH session to exit. This ran on the bench even though the image
did not enumerate a physical camera.

```text
CAMERA_STATUS_VIEWFINDER_ACTIVE
Channel averages: 105.000, 128.000, 127.875 took 5.107 ms
```

Those averages are calculated from a frame. The sample prints its processing
time for the averages. The output confirms that the service delivered a
buffer from the test-pattern source.

The PiDog kit ships with an OV5647 camera that sends pixels over CSI. A
configured driver initializes the sensor and supplies images to the Sensor
Framework. The Quick Start configuration documents the IMX708 Camera
Module 3 and supported USB options. The OV5647 needs a compatible QNX
sensor and CSI driver to produce physical frames. The test pattern lets
you exercise the application API while the physical path is unavailable.
[SunFounder camera hardware](https://docs.sunfounder.com/projects/pidog/en/latest/_shared/component/cpn_camera_module.html) · [QNX camera configurations](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#camera)

#### Register for a QNX pulse

Open [`native/snapshot.c`](../native/snapshot.c) for the port's optional
snapshot client. `main()` opens a numbered camera unit and requests
`CAMERA_FRAMETYPE_RGB8888` before calling `capture()`. In that function,
`ChannelCreate(_NTO_CHF_PRIVATE)` allocates a private receive channel.
`ConnectAttach()` returns the connection ID used as the pulse destination.

```c native/snapshot.c
struct sigevent event;
camera_eventkey_t key;
SIGEV_PULSE_INIT(&event, connection, -1, _PULSE_CODE_MINAVAIL, 0);
int result = camera_enable_viewfinder_event(camera, CAMERA_EVENTMODE_READONLY, &key, &event);
```

`SIGEV_PULSE_INIT()` fills the event with a destination and code. The
camera API registers it along with a key for retrieving the buffer.
After `camera_start_viewfinder()`, the app can block until the server
delivers a pulse. The touch lesson sampled the input periodically. Here a
server event wakes a waiting application thread.
[QNX event-mode camera example source](https://gitlab.com/qnx/projects/camera-projects/applications/camera_example2_events)

#### Wait, read and release the buffer

```c native/snapshot.c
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
```

1. `TimerTimeout()` attaches a five-second monotonic deadline to the
   receive-blocked state. `MsgReceivePulse()` waits and fills the pulse
   struct. On a timeout it returns `-1` and sets `errno` to `ETIMEDOUT`.
   This differs from `devctl()`, which returns the error code directly.
   [QNX receive timeout](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html) · [QNX MsgReceivePulse](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgreceivepulse.html)
2. The pulse announces data availability. The camera API hands the app
   the actual `camera_buffer_t` in the next call. The code processes the
   data while it holds the buffer, then returns it even when saving fails.
3. On exit, the client stops the viewfinder and disables the event. It
   detaches the connection and destroys the channel after the producer is
   stopped.

#### Convert the frame and verify its layout

```c native/snapshot.c
const uint8_t *source = frame->framebuf + (size_t)y * stride;
for (unsigned x = 0; x < width; ++x) {
    row[3 * x] = source[4 * x];
    row[3 * x + 1] = source[4 * x + 1];
    row[3 * x + 2] = source[4 * x + 2];
}
```

In `save_frame()`, `stride` is the number of bytes between the starts
of two rows. The code uses four bytes per input pixel and writes three
bytes of RGB per output pixel. For a 640-pixel row with a stride of 2,688
bytes, the input has 2,560 bytes of pixels and 128 padding bytes. The
output PPM row has 1,920 bytes.

If you have the Sensor Framework development headers and libraries for SDP
8.0, build the port's optional client with `make camera` and add
`--camera build/pidog-snapshot` when preparing the bundle. Try
`python3 -m qnx_pidog --hardware snapshot frame.ppm --unit 3` with a
configured Camera Module 3. The bench SDK lacked those headers, so the
camera checkpoint above uses the image's QNX-supplied binary.

**Exercise** Match each stage to a symptom. An absent unit points to the
sensor configuration or driver. A unit that opens but never produces a
pulse points to viewfinder start, event delivery or frame production. If
the event sample receives frames but the snapshot fails, check the
requested pixel format and the output path.

## 8. Combine input, motion and timing

Set the calibrated dog on a clear, level floor and keep the HAT power switch
accessible. The full `Pidog()` constructor commands a resting pose at startup.
Run the demo from the bundle in an interactive SSH session.

```sh
python3 -m qnx_pidog --hardware demo --once
```

Wait for the touch prompt and tap one head pad. The demo performs five push-ups
and three forward gait cycles, sweeps the head, wags the tail and returns to
rest. Ctrl+C clears the queued motion and requests the resting pose after the
active frames finish.

Follow the control flow from GPIO to the Robot HAT.

| Step | Code to read | What crosses the boundary |
| --- | --- | --- |
| Wait for a press | `run_demo()` in [`__main__.py`](../qnx_pidog/__main__.py) | A GPIO reading becomes a touch event. The loop re-arms after release. |
| Compose the behavior | `demonstration()` in [`__main__.py`](../qnx_pidog/__main__.py) and `do_action()` in [`compat.py`](../qnx_pidog/compat.py) | An upstream preset becomes angle frames queued for a servo group. `wait_all_done()` separates phases. |
| Execute a frame | `Motion._run()` in [`motion.py`](../qnx_pidog/motion.py) and `Robot.servo_move()` in [`hat.py`](../qnx_pidog/hat.py) | A worker applies calibration, writes PWM counts over I²C and waits for the commanded frame duration. |

The bench run triggered from the rear pad reported 160 leg frames, six head
frames and three tail frames in about 6.5 seconds. `longest_frame_ms`
includes the program's dwell time for physical motion. The HAT's separate
20 ms PWM period determines the electrical control signal. Use a logic
analyzer at a PWM output if you want to measure that signal directly.

**Final exercise** Change the head-pan angles in `demonstration()` and
build a fresh simulated bundle. Run the demo without `--hardware`, compare
the JSON frame counts and timing, then deploy the change when you're ready
for a physical run. Write down the sensor or actuator you changed, the QNX
device or service it uses, the expected observation and what you measured.

```sh
# On your computer, from the clone
python3 scripts/prepare.py --output build/lab-sim
python3 tests/check_bundle.py build/lab-sim
cd build/lab-sim
python3 -m qnx_pidog.lab touch --samples 4
python3 -m qnx_pidog.lab pwm
python3 -m qnx_pidog demo
```

The [compatibility matrix](compatibility.md) tracks tested kit functions,
board-specific configuration and open work, including the stock mobile app,
camera tracking and voice integrations that depend on additional services.
