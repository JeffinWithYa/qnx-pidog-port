# Build and control PiDog with C++ on QNX

Flash QNX onto a Raspberry Pi 5, deploy a C++ controller and follow a touch on PiDog’s head all the way to a walking gait. Then build an IMU driver, give the dog a local language-model mission and hand off a survey from PiCar over ROS 2.

Use a SunFounder PiDog V2, Robot HAT and battery, microSD card and reader, and a Windows or Linux development computer with QNX SDP 8.0. A display, keyboard and Ethernet cable let you recover access during first boot. Use the calibrated, assembled dog for movement. USB audio and a second robot are optional. [Kit revisions and assembly](https://docs.sunfounder.com/projects/pidog/en/latest/faq.html)

**Working through the course** The workstation builds the programs. The Pi runs the QNX resource managers. Each peripheral chapter pairs a repeatable input or byte-level exercise with a target observation. With only a workstation, use a C++17 compiler on Linux, macOS or WSL for the simulated controller, IMU decoder and survey worker. The hardware commands are labeled wherever they first appear.

Keep a lab notebook with the command, input, device or service, and the observation that would change your diagnosis. In the last two chapters, use the same method to tell apart a model decision, a message delivered by DDS, and a motion completed by PiDog.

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

## 2. Connect over SSH and deploy a first C++ program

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

**On your computer** Clone the port or extract the source archive from the overview. Open an SDP shell. On Linux run `source ~/qnx800/qnxsdp-env.sh`. On Windows use Command Prompt and run `call "%USERPROFILE%\qnx800\qnxsdp-env.bat"`. Adjust the installation path if needed.

```sh
git clone https://github.com/JeffinWithYa/qnx-pidog-port.git
cd qnx-pidog-port
q++ -Vgcc_ntoaarch64le -std=c++17 lab/hello_qnx.cpp -o hello-pidog
ssh pidog-qnx "mkdir -p pidog-lab"
scp hello-pidog lab/hello_qnx.py pidog-qnx:pidog-lab/
ssh pidog-qnx
```

**On the Pi** Run the executable and the companion script with the same account.

```sh
cd ~/pidog-lab
chmod u+x hello-pidog
./hello-pidog
python3 hello_qnx.py
id
```

```cpp lab/hello_qnx.cpp
utsname target{};
if (uname(&target) == -1) {
    std::cerr << "uname failed\n";
    return 1;
}
```

The C++ program asks the running kernel for its identity. `q++ -Vgcc_ntoaarch64le` selected the target compiler, headers and libraries on your workstation. The executable on the bench prints `QNX 8.0.0 RaspberryPi5`. `target.machine` reports the board identifier on this image. An executable-format error is a reason to check the selected ABI. A permission error is a reason to check the execute bit. The companion script shows the target Python installation used later by the motion adapter. [First script](../lab/hello_qnx.py)

**Checkpoint** Save the C++ output and the groups reported by `id`. On the bench user, `gpio`, `spi`, `i2c` and `sensor` gave access to separate resource managers.

## 3. Find the drivers that own the devices

**On the Pi** Match each device node to its group and server process.

```sh
ls -ld /dev/gpio /dev/gpio/27 /dev/i2c1 /dev/io-spi/spi0/dev0 /dev/sensor
sudo pidin ar | grep -E 'procnto|rpi_gpio|i2c|spi|io-snd|sensor'
```

When the C++ controller opens `/dev/i2c1`, the QNX pathname space routes the request to a user-space server. A file descriptor identifies that open connection. The next `devctl()` carries the slave address, operation and byte count. The I²C server programs the controller and replies with a status. This split lets you test the same server with the OS utilities and with your own client. [QNX resource managers and IPC](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.qpg/topic/sysarch_IPC_and_resmgr.html)

| What you observe | Next experiment |
| --- | --- |
| No device node | Inspect the image configuration and `pidin ar` for the server. |
| The node exists and `open()` fails with `EACCES` | Compare `ls -l` with the current user's `id` output. |
| The file opens and the I²C request fails | Check slave address, cabling and HAT power. Record the status returned by `devctl()`. |
| The IMU replies with an unexpected ID | Check the register and compare the reply to the chip's identity before decoding samples. |

**Exercise** Trace the SPI node in the table you are building. Record the path for controller 0 chip-select 0, its owning group, and the server shown by `pidin`. Later, the sound-direction chapter uses that exact path.

## 4. Cross-compile and transfer the port

**On the workstation** In a Linux SDP shell from the repository root, build the C++ controller and the compatibility library. GNU Make works from an initialized Windows Command Prompt as well, with `make PYTHON=python native all` and `python` for the script below.

```sh
make native all
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --archive build/pidog-qnx.tar
scp build/pidog-qnx.tar pidog-qnx:pidog-lab/
```

The Makefile compiles the C and C++ parts for the same AArch64 QNX ABI. The controller's `Board` interface accepts a physical or simulated backend. Its sensor probes run as a standalone native executable. The port bundle adds the calibrated upstream motion, animation and media adapters. The preparation script stages a specific SunFounder revision and includes its license. Use a fresh `--output` directory when rebuilding. With a local checkout containing that revision, supply `--upstream /path/to/pidog`. [Build rules](../Makefile) · [Bundle preparation](../scripts/prepare.py) · [C++ board interface](../native/dog_lab.hpp)

**On the Pi** Deploy into the writable home directory. Keep the native executable next to the unpacked motion package for the hardware capstone.

```sh
cd ~/pidog-lab
tar -xf pidog-qnx.tar
cd pidog-qnx
chmod u+x pidog-native
./pidog-native battery
./pidog-native --hardware battery
```

The first battery command selects an in-memory ADC sample of 3200. The second opens the real HAT. A working target can report a different voltage every time. If the hardware request fails, return to chapter 3. Compare the status before changing wiring or code.

**Workstation alternative** On Linux, macOS or WSL with a C++17 compiler and GNU Make, run `make host-native test-native`, then `./build/pidog-native-host battery`. For the exercises below use that executable in place of `./pidog-native` and omit `--hardware`. The QNX board and the workstation use the same decision code.

**Checkpoint** Save both voltage readings and identify the line in the controller that chooses the backend. You are ready to change a sensor input without changing the consumer.

## 5. Trace the low-speed peripherals

Start in `~/pidog-lab/pidog-qnx` on the board. Run each sensor command first with simulated input, then with `--hardware`. Use one hardware client at a time when experimenting with a shared device. For example, the battery command and its two reads form one application-level operation even though the bus driver receives three messages.

### 5.1 Head touch pads through GPIO

```sh
./pidog-native touch
./pidog-native --hardware touch
```

The fixture prints four samples in order (neither pad, rear, front, neither). For the physical trial, hold the rear pad while starting the command, then release it. The program samples four times at 250 ms intervals. GPIO 27 and 22 use pull-ups. Touching a pad makes its controller pull the line low. The native probe converts that raw zero to a pressed pad.

```cpp native/dog_qnx.cpp
if (!used_[rear]) input(rear, 2); // BCM pull-up, both pads active low
if (!used_[front]) input(front, 2);
return {!gpio(read_level, rear), !gpio(read_level, front)};
```

Follow `gpio()` in the same file. It fills an `_IO_MSG` with the Pi GPIO server's manager ID, operation, BCM pin number and value. `MsgSend()` blocks for the reply from `/dev/gpio/msg`. The reply provides the pin level. Other QNX resource managers can define different message formats. [QNX Raspberry Pi GPIO samples](https://github.com/qnx/Raspberry-Pi-Hardware-Component-Samples/blob/main/common/rpi_gpio/rpi_gpio.c)

**Exercise** Hold a pad for the entire sample window, then try a very quick tap. Explain why four idle samples do not establish that the signal stayed high for the whole second. For slide detection, run `python3 -m qnx_pidog.lab --hardware touch --samples 80` and compare the raw pad states with the upstream `L`, `R`, `LS` and `RS` events. [Gesture probe](../qnx_pidog/lab.py)

### 5.2 Ultrasonic ranging through GPIO

```sh
./pidog-native sonar
./pidog-native --hardware sonar
```

Stand a flat card 30 cm from the front transducers. GPIO 4 sends a trigger pulse and GPIO 17 carries the echo. In `range_cm()`, the program first waits for idle, drives the trigger high for at least 10 µs, drives it low and waits for the rising and falling edges. A short busy wait keeps the trigger thread running during the requested pulse; QNX scheduling and GPIO server round trips still affect its duration.

```cpp native/dog_qnx.cpp
const auto rise = wait_echo(true);
const auto fall = rise ? wait_echo(false) : std::nullopt;
next_ping_ = Clock::now() + 60ms;
if (!rise || !fall) return std::nullopt;
return std::chrono::duration<double>(*fall - *rise).count() * 17'150;
```

`wait_echo()` gives each edge a 17 ms monotonic deadline. The coefficient converts round-trip seconds to one-way centimeters at approximately 343 m/s. Two milliseconds high gives about 34.3 cm. A missing edge propagates as an empty `std::optional` through to the gait decision. Use a logic analyzer to separate the electrical pulse from timestamps taken after two synchronous IPC replies.

**Exercise** Collect five readings with the card at 30 cm and five at 60 cm. Turn the transducers towards an open space and record the outcome. A timeout and a transport error lead to different diagnostic paths. For the optional I²C ranger at `0x57`, the module times the echo internally. Run `python3 -m qnx_pidog.lab sonar --i2c --samples 1` for its fixture. [I²C ranger adapter](../qnx_pidog/hat.py)

### 5.3 Battery ADC through I²C

```sh
./pidog-native battery
./pidog-native --hardware battery
```

The HAT measures the pack through ADC channel A4. Its seven-bit slave address on the bench was `0x15`. Command byte `0x13` selects the battery channel inside that device. The C++ backend opens `/dev/i2c1` and requests 100 kHz before issuing the command and two distinct single-byte reads.

```cpp native/dog_qnx.cpp
std::uint8_t high, low;
bound_transfer();
check(pidog_i2c_recv(fd, address, &high, 1), "battery high byte");
bound_transfer();
check(pidog_i2c_recv(fd, address, &low, 1), "battery low byte");
return (high << 8) | low;
```

Open `bound_transfer()` in the same source. `TimerTimeout()` arms the next send/reply wait using `CLOCK_MONOTONIC`. The I²C wrapper returns the status from `devctl()` directly. Once both bytes succeed, `battery()` rejects counts above 4095 and computes `raw × 9.9 / 4095`. The 12-bit fixture `0c 80` should read 7.736 V. The native hardware probe on the bench read 3464 counts, or 8.375 V. [I²C message definitions](../native/transport.c) · [QNX timeout states](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)

**Exercise** Predict the effect of swapping the two fixture bytes. Which check would fire? A single-process lock can serialize callers in one program. Explain why two independent programs polling this same ADC would still need one owner or coordination across processes.

### 5.4 SH3001 accelerometer and gyroscope through I²C

```sh
./pidog-native imu
./pidog-native --hardware imu
isendrecv -n /dev/i2c1 -a 0x36 -l 1 0x0f
```

`imu_id()` reads register `0x0f` on device `0x36` and returns its byte. The caller, `imu()`, checks for `0x61`. `imu_sample()` selects register `0x00` and reads 12 bytes. In `pidog_i2c_read_register` the C transport packs the register and the QNX `i2c_sendrecv_t` header together. `DCMD_I2C_SENDRECV` asks the bus server to perform register selection and readback as one request. The standalone probe reads the sensor's current configuration. The upstream adapter also supplies initialization and calibration. [QNX bus request](../native/transport.c) · [Initialization probe](../qnx_pidog/lab.py)

```cpp native/dog_lab.cpp
int word = packet.at(2 * axis) | (packet.at(2 * axis + 1) << 8);
return word >= 0x8000 ? word - 0x10000 : word;
```

Consecutive byte pairs carry signed, little-endian raw counts for three acceleration and three angular-rate axes. In the fixture the first pair is `00 c0`. Predict the printed value before running the probe. Physical units depend on the configured full-scale range.

**Exercise** Support the stationary body with the servos idle, then gently change its angle and sample again. Identify the acceleration axis that changes while tilted. A gyro reports angular rate during the turn. Use the later driver lesson to expose all six readings to a second process.

### 5.5 Eleven RGB chest LEDs through I²C

```sh
./pidog-native lights
python3 -m qnx_pidog --hardware light breath cyan --seconds 2
```

The C++ exercise prints the payload for one dim cyan frame. In `lights()` each of the three passes selects a color plane. The first byte selects the register, the next two slots skip unused matrix columns, and eleven values address the eleven LEDs. `std::hex` makes decimal brightness 32 appear as `20`. Look for starting registers `20`, `30` and `40`.

```cpp native/dog_lab.cpp
constexpr std::array<unsigned, 3> cyan{0, 32, 32};
```

The physical animation uses the kit's existing renderer. In the unpacked bundle, open `pidog/rgb_strip.py` and follow `display()` to `write_i2c_block_data()`. The adapter prefixes the register to the brightness bytes and sends the buffer to slave `0x74`. The QNX driver handles the bus transaction. The renderer controls the interval between frames and clears the display on exit. [I²C block adapter](../qnx_pidog/hat.py) · [Animation loop and cleanup](../qnx_pidog/__main__.py)

**Exercise** Change the preview to dim magenta `{32, 0, 32}`. Predict which register blocks change, rebuild and compare them, then try `light monochromatic magenta --seconds 2` through the same physical CLI. A correct byte preview tests your mapping. Watching all eleven emit the color also tests the powered board.

### 5.6 Sound direction through GPIO and SPI

```sh
./pidog-native ears
./pidog-native --hardware ears
```

Clap beside the stationary dog during the two-second hardware listening window. The direction board asserts its active-low ready line on GPIO 6. The native backend requests an 8-bit MSB-first transfer at 10 MHz on `/dev/io-spi/spi0/dev0`, then clocks six bytes over chip-select 0. `DCMD_SPI_DATA_XCHNG` carries the byte count and the buffer in one transfer. The code re-arms the ready line for the next event. [SPI wrapper](../native/transport.c) · [QNX full-duplex SPI exchange](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.devctl/topic/spi/dcmd_spi_data_xchng.html)

```cpp native/dog_lab.cpp
const int raw = (*packet)[4] | ((*packet)[5] << 8);
if (raw >= 360) throw std::runtime_error("invalid SPI bearing");
std::cout << "raw=" << raw << " bearing=" << (520 - raw) % 360 << " degrees\n";
```

For `00 00 00 00 96 00` the raw bearing is 150° and the body-frame bearing is 10°. MSB-first on the wire describes individual bits in a byte. The module sends the low byte of the angle first. An idle ready line gives `no sound event`. A valid event gives a bearing; voice recording requires the PCM capture route in multimedia.

**Exercise** Repeat with the same sound on either side and note the spread. If the transcript always reports no event, check ready-line activity before changing the angle formula.

## 6. Follow a servo command from angle to pulse

```sh
./pidog-native pwm
```

Move the slider above to 0°. The PiDog tail uses P9; the preview should show `29 01 33`. The HAT generates the 50 Hz electrical waveform once its timer is programmed. C++ computes a new width when the desired angle changes.

```cpp native/dog_lab.cpp
const double pulse_us = 500.0 + (angle + 90) * 2000.0 / 180;
const int ticks = static_cast<int>(pulse_us * period / 20000.0);
```

At 0°, 1500 µs of a 20,000 µs period gives 307 ticks on the 4095-count scale. The channel register is `0x20 + 9` and the width is big-endian. Timer group 2 also serves P8, P10 and P11, so changing its prescaler affects several outputs. The preview above computes wire bytes without energizing a servo. [Robot HAT PWM registers](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/onboard_mcu.html)

| Group | PWM channels in the motion runtime | What to trace |
| --- | --- | --- |
| Four legs | P2, P3, P7, P8, P0, P1, P10, P11 | Eight hip and knee angles in each gait frame |
| Head | P4, P6, P5 | Yaw, roll and pitch with axis limits |
| Tail | P9 | One angle and its calibration offset |

The hardware motion runtime adds each servo’s saved offset in `servo_write_all()` before generating a pulse. `servo_move()` accounts for travel from the previous frame. This software dwell and the HAT's electrical PWM period are different timing measurements. Keep the calibration file paired with its robot. The hardware path uses `~/.config/pidog/pidog.conf` or `PIDOG_CONFIG`. [Calibration and PWM conversion](../qnx_pidog/hat.py) · [SunFounder assembly and calibration](https://docs.sunfounder.com/projects/pidog/en/latest/)

**Exercise** Predict the bytes for +45° and confirm with the preview. Locate P4 in the table and work out which register would change for a head yaw move at the same calibrated angle.

## 7. Discover the speaker, microphone and camera paths

The sound-direction board, a PCM microphone and a camera deliver three different data types. Verify each path independently. A bearing proves the SPI pipeline saw an event. A recorded waveform proves the capture endpoint delivered samples. A generated test pattern exercises the QNX camera service and client.

### 7.1 Speaker and microphone

#### Generate a known signal in C++

Build the chime on the workstation in your SDP shell. The source uses standard C++ and can also be compiled with a host C++17 compiler. Copy the QNX binary to the robot.

```sh
q++ -Vgcc_ntoaarch64le -std=c++17 lab/pidog_chime.cpp -o build/pidog-chime
scp build/pidog-chime pidog-qnx:pidog-lab/
```

On the Pi, create a calibration tone with fixed amplitude and duration. Then enumerate the audio routes separately.

```sh
cd ~/pidog-lab
chmod u+x pidog-chime
./pidog-chime cue.wav
wc -c cue.wav
aplay -l
arecord -l
sudo pidin ar | grep -E 'io-snd|mm-renderer'
```

```cpp lab/pidog_chime.cpp
const double envelope = std::sin(pi * i / (frames - 1));
const double wave = std::sin(2 * pi * 660 * i / rate);
const auto pcm = static_cast<std::int16_t>(6000 * envelope * wave);
little_endian(out, static_cast<std::uint16_t>(pcm), 2);
```

The sample index `i` sets the phase of a 660 Hz tone; the envelope softens its edges. `write_chime()` emits a RIFF/WAVE header and signed, little-endian mono PCM. At 16 kHz for 0.2 s, expect 3200 frames, 6400 bytes of samples and 44 bytes of header. The PiDog generated exactly 6444 bytes. This exercise works on a board with empty audio device lists.

#### Select the route and close the loop

With a playback device listed, run `mmrplay "$PWD/cue.wav"`. The player submits a media source to the QNX multimedia renderer, which routes it to the configured audio output. On a supported USB microphone with a capture endpoint, record three seconds of quiet and then speech. To select USB playback on the Quick Start image, try `mmrplay -a "alsa:USB" "$PWD/cue.wav"`. For capture, use `arecord -L` to list PCM names and add `-D PCM_NAME` to the commands below, substituting the listed capture device.

```sh
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 quiet.wav
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 voice.wav
mmrplay "$PWD/voice.wav"
```

When a device requires a different sample rate, select one that it advertises. Compare the signed sample peaks on the Pi. The two files use the mono 16-bit format requested above.

```sh
python3 -c "import wave,struct; w=wave.open('voice.wav'); print(w.getparams()); print(max((abs(s[0]) for s in struct.iter_unpack('<h',w.readframes(w.getnframes()))),default=0))"
```

Repeat with `quiet.wav`. A successful file open proves very little about the microphone. A changing nonzero waveform and intelligible playback test the acoustic path. The port's `record_wav()` additionally puts a timeout on the capture process. `Music` passes the selected output to `mmrplay` and can toggle the HAT amplifier-enable line for a configured speaker route. [Media adapter](../qnx_pidog/media.py) · [QNX Quick Start audio setup](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#audio)

**Checkpoint** The PiDog used here had `io-snd` and the utilities, and its playback and capture hardware lists were empty. Label the endpoint and device you used for a physical test. If yours also lists none, copy `cue.wav` to the workstation and listen there; record “file generation verified” for the dog.

### 7.2 Camera, buffers and QNX pulses

#### Identify a frame source

On the Pi run the inventory command. It prints its units before asking which one to open.

```sh
ls /dev/sensor
camera_example2_events
camera_example2_events -u 1
```

On this PiDog, Sensor Framework exposed unit 1 (generated pattern) and unit 2 (playback). Exit the sample after seeing a viewfinder event. Map any additional units to `/etc/config/sensor/sensor_rpi5.conf` before selecting one. The published PiCar OV5647 port includes the shared CSI driver and configuration steps for that sensor on a Pi 5. Confirm the sensor, ribbon connector and driver registration on your own dog before selecting a physical unit. [PiCar OV5647 implementation](https://github.com/JeffinWithYa/qnx-picar-port/tree/8f1aa4970e4c3d8296b2f59dd890853456da32ac/native) · [QNX Quick Start camera configuration](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#camera)

#### Capture through the native API

Install the Sensor Framework and Camera API development headers and target libraries in the workstation SDP for this build. The included snapshot client uses the QNX C ABI that a C++ application can call. The program requests RGB8888 and writes a P6 PPM image. Use the OS event sample above if your SDK lacks the optional packages.

```sh
make camera
scp build/pidog-snapshot pidog-qnx:pidog-lab/
ssh pidog-qnx
```

**On the Pi**

```sh
cd ~/pidog-lab
chmod u+x pidog-snapshot
./pidog-snapshot 1 pattern.ppm
head -n 3 pattern.ppm
wc -c pattern.ppm
```

```c native/snapshot.c
struct sigevent event;
camera_eventkey_t key;
SIGEV_PULSE_INIT(&event, connection, -1, _PULSE_CODE_MINAVAIL, 0);
int result = camera_enable_viewfinder_event(camera, CAMERA_EVENTMODE_READONLY, &key, &event);
```

`ChannelCreate()` creates a private receive channel. `ConnectAttach()` supplies the destination connection. The registered pulse tells the waiting client when to look for a frame; the pixels live in a separate buffer. Before receiving, the code calls `TimerTimeout()` with `_NTO_TIMEOUT_RECEIVE` and a five-second monotonic deadline. A stopped producer can otherwise leave the receiving thread blocked. [QNX MsgReceivePulse](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgreceivepulse.html)

```c native/snapshot.c
result = camera_get_viewfinder_buffers(camera, key, &frame, NULL);
if (result == CAMERA_EOK) {
    result = save_frame(&frame, path);
    int returned = camera_return_buffer(camera, &frame);
    if (result == 0) {
        result = returned;
    }
}
```

`save_frame()` advances one source row by its stride, consumes four bytes per pixel, and writes three RGB bytes. Read the cleanup path: a write error still returns the borrowed buffer, then the client stops the viewfinder, disables the event and destroys its IPC objects. A client that keeps borrowing buffers without returning them can exhaust the producer’s pool. [Snapshot client](../native/snapshot.c)

**Exercise** On this PiDog the header was `P6`, `1280 720`, `255`. Calculate `1280 × 720 × 3` and add the 16-byte header. Compare with `2764816` bytes and open the image after `scp pidog-qnx:pidog-lab/pattern.ppm .` on your workstation. For a configured physical RGB8888 source, repeat on its unit and cover/uncover the lens between shots. For a CSI driver delivering NV12, use the companion port's NV12-capable client. Record the source and format alongside the evidence.

## 8. Combine input, motion and timing

Give the dog one bounded task. After a fresh touch it should do a push-up, take up to two forward gait cycles, look around and settle. Before each forward cycle it must obtain at least 30 cm of clearance. Begin with both fixture paths in `~/pidog-lab/pidog-qnx`.

```sh
./pidog-native capstone
./pidog-native capstone --blocked
```

```cpp native/dog_lab.cpp
if (!cm || !std::isfinite(*cm) || *cm < 30.0) {
    std::cout << "hold: ";
    if (cm) std::cout << *cm << " cm\n";
    else std::cout << "no echo\n";
    step(board, Action::settle, "settle");
    return;
}
```

The touch loop requires a release followed by a press and gives up after 20 s. The success trace reports two forward completions, `look` and `settle`. The blocked fixture returns 42 cm, then 12 cm. Expect one forward completion before `hold` and `settle`. A null echo takes the same hold branch. Each new range sample guards the **next** cycle. An obstacle appearing during an active gait remains a limitation of this exercise.

| Follow the command | What happens at the boundary |
| --- | --- |
| `capstone()` and `step()` | C++ decides the next action and issues one fixed command. [Controller](../native/dog_lab.cpp) |
| `MotionWorker` on QNX | A local socket pair carries one request to the calibrated helper. The worker replies after the phase finishes. [Native backend](../native/dog_qnx.cpp) |
| Upstream servo runtime | The gait expands into calibrated angle frames. The HAT generates PWM between I²C updates. [Servo conversion](../qnx_pidog/hat.py) · [Motion queues](../qnx_pidog/motion.py) |

**Physical run** On a calibrated PiDog, use a clear level floor, a reachable HAT power switch and one operator. Launch from the unpacked bundle and touch the head once after the prompt. Establish the clear-path behavior before attempting a second trial. The full motion runtime can command a pose when it initializes.

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native --hardware capstone
```

The original kit showcase is also available as `python3 -m qnx_pidog --hardware demo --once`. That longer routine produced five push-ups, three gait cycles, a head sweep and tail wag after a real touch in the earlier bench run. The two C++ fixture traces above were run on this PiDog. Record a physical C++ run separately if you perform one.

**Final exercise** Change the simulated second range from 12 cm to exactly 30 cm in `dog_sim.cpp`. Predict which actions complete, rebuild the host controller, compare the trace, then restore the fixture and rerun `make test-native`. Explain what independent measurement you would need to determine a safe stopping distance for a loaded robot. [Simulator](../native/dog_sim.cpp)
