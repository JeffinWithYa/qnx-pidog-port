# Build and control PiDog with C++ on QNX

> ## Learning outcomes
>
> - Deploy a C++ program to PiDog and trace each of its sensors to the QNX service that reads it.
> - Follow a servo command from an angle to the bytes that move one of PiDog’s twelve joints.
> - Write a QNX resource manager that serves PiDog’s IMU to other programs.
> - Give PiDog a typed task that a local language model carries out with PiDog-specific tool calls.
> - Verify that PiCar and PiDog complete a shared mission over ROS 2.
> - Verify that the ultrasonic controller stops PiDog after the local AI agent crashes.

We ported the motion, sensor and media code from SunFounder’s original PiDog kit libraries to QNX 8. On Raspberry Pi OS, the **pidog** Python library provides dog commands such as `do_action("sit")`. It uses SunFounder’s **Robot HAT** library to send each servo angle through the add-on board. Our port keeps the upstream Python calls and their 21 motion presets, and implements the hardware access through QNX device services. A C++ controller reads the same peripherals directly.

- [PiDog on QNX](https://github.com/JeffinWithYa/qnx-pidog-port) **(full codelab source)**
- [QNX Robot HAT layer](../qnx_pidog/hat.py)
- [Original SunFounder PiDog library](https://github.com/sunfounder/pidog)
- [Original SunFounder Robot HAT library](https://github.com/sunfounder/robot-hat)

The lessons link to the source files they use for the sensors, servos, audio, camera, local models and robot coordination.

### Prerequisites

- An assembled PiDog V2: a Raspberry Pi 5, Robot HAT with its battery pack installed, and the kit’s twelve servos, head touch pads, ultrasonic module, sound-direction board, chest light board and camera mounted and wired. SunFounder’s [assembly guide and kit revisions](https://docs.sunfounder.com/projects/pidog/en/latest/) describe each part.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-front.jpg" alt="Front view of the assembled PiDog standing on a clear bin. The ultrasonic transducers are on the face, a yellow camera ribbon crosses the neck, and the chest LEDs run along the front of the body.">
<figcaption>Front view, with the ultrasonic module and chest LEDs</figcaption>
</figure>
<figure>
<img src="../production/media/pidog-top.jpg" alt="Top view of the assembled PiDog. The Robot HAT sits in the middle of the body, a servo is mounted at each leg, and the head with the ultrasonic module is at the front.">
<figcaption>Robot HAT and a servo at each leg</figcaption>
</figure>
</div>

- Optionally, verify the dog on Raspberry Pi OS with the original [SunFounder PiDog](https://github.com/sunfounder/pidog) and [Robot HAT](https://github.com/sunfounder/robot-hat) libraries before you flash this QNX version onto the same board. SunFounder’s calibration saves this dog’s servo offsets in `~/.config/pidog/pidog.conf`. Keep a copy: the QNX port reads the same file.
- A microSD card you can overwrite and a Windows or Linux workstation.
- Python 3.11 or later, GNU Make, Git, OpenSSH, and Raspberry Pi Imager on the workstation. Chapter 1 activates a QNX Everywhere license and installs SDP 8.0 with the Raspberry Pi 5 Quick Start image. The workstation-only exercises also use a host C++17 compiler. On Windows, follow the blocks labeled WSL (Windows Subsystem for Linux).
- A clear, level floor and a reachable HAT power switch for the lessons that move the legs. Keep PiDog lying down until a lesson asks it to move.
- For later lessons: a USB speaker or microphone if you record audio, about 1 GB of free storage on the Pi for the local models, and a second QNX target running the [PiCar port](https://github.com/JeffinWithYa/qnx-picar-port) for the two-robot exercise.

## 1. Flash QNX on the Raspberry Pi

> ### Learning outcomes
>
> - Boot the Raspberry Pi 5 in PiDog from a QNX microSD card.
> - Confirm QNX is running and find PiDog’s network address.
> - Give each robot its own Wi-Fi identity when PiDog and PiCar share an access point.

These QNX Everywhere videos follow the same setup: [get a license](https://youtu.be/iX4iWnKJRaA), [install SDP 8 on the workstation](https://youtu.be/JJ8kQssB6TU), and [flash and boot the Raspberry Pi 5 Quick Start image](https://youtu.be/zrk8L-q_fCU).

1. Activate a QNX Everywhere license through myQNX and install the QNX Software Center on your workstation.
2. In Software Center, install **QNX SDP 8.0** (`com.qnx.qnx800`) and the **Quick Start Target Image for Raspberry Pi 5** (`com.qnx.qnx800.quickstart.rpi5`). The Software Development Platform (SDP) provides the compiler and target headers. The Quick Start package provides the operating system image that the Pi will boot.
3. Open the SDP installation's `images` directory. If your package contains split archives, follow the included README. The package used on the bench put the parts under `images/rpi5`. Run the unpacker from that directory.

   ```git-bash tab=windows
   sh ./unpack_rpi5_image.sh
   ```

   ```sh tab=linux
   sh ./unpack_rpi5_image.sh
   ```

   That package writes `rpi5/rpi5.img`. Check that you have the Pi 5 image.
4. Open Raspberry Pi Imager. Select **Raspberry Pi 5**, choose **Use custom** for the operating system and select the extracted QNX `.img`. Choose your microSD card and verify its capacity and drive name. Writing the image erases that card. Decline Raspberry Pi Imager's OS customization prompt.
5. Once the write and verification finish, eject the card and insert it in the powered-off Pi. Connect Ethernet to the same network as your workstation, or configure Wi-Fi first in `wpa_supplicant.conf` on the card's boot partition. The same partition contains the `network` file where the hostname is set. Power the PiDog and wait for the QNX welcome screen or the network to come up.[^1]

The Pi firmware reads the boot partition on the card. QNX startup code for this board records details such as available memory in a **system page** and hands it to `procnto`, the program that contains the microkernel and the process manager. The boot script then launches services such as the GPIO, I²C and SPI drivers that the peripheral lessons use.[^2]

On the **Pi console**, find the early image filesystem, a set of files packaged with QNX so it can start before mounting writable storage.

```sh
pidin syspage=asinfo | grep imagefs
ls /proc/boot
df
```

The first line asks QNX’s inspection tool, `pidin`, for the system page’s address-space information. Look for the memory range labeled `imagefs`. The second command lists files from that image. `df` shows the separately mounted writable partitions. On the bench PiDog, `/` was the 19 MB image filesystem and your home directory was on `/data`.[^3][^4]

**Two robots on Wi-Fi** As of the September 16, 2026 QNX Everywhere release notes, duplicate Wi-Fi MAC addresses are a known issue on the Raspberry Pi 5 Quick Start image (QNXE-2016). That update’s image package is `com.qnx.qnx800.quickstart.rpi5` version 0.5.0, and it supports SDP 8.0.5.[^5] Run `ifconfig bcm0` on each board and compare the `ether` lines. Some Pi 5 Quick Start images ship with the same Wi-Fi MAC address. An access point can then treat both robots as one station and disconnect the first when the second joins, even if their IP addresses differ.

The Quick Start SSH server accepts the `hmac-sha2-256` algorithm, and the first password is `qnxuser`. If Wi-Fi has already dropped a board, read its Ethernet address on the console with `ifconfig cgem0` and use that address.

**On the workstation** Accept the host key when SSH asks.

```bat tab=windows
ssh -o MACs=hmac-sha2-256 qnxuser@PIDOG_IP "ifconfig bcm0"
ssh -o MACs=hmac-sha2-256 qnxuser@PICAR_IP "ifconfig bcm0"
```

```sh tab=linux
ssh -o MACs=hmac-sha2-256 qnxuser@PIDOG_IP 'ifconfig bcm0'
ssh -o MACs=hmac-sha2-256 qnxuser@PICAR_IP 'ifconfig bcm0'
```

If the `ether` values match, give each board a locally administered unicast address. For example, a lab could reserve `02:00:00:00:10:01` for PiCar and `02:00:00:00:10:02` for PiDog. Check both are unused on your LAN. Connect to the board you are changing, save a backup and open its Wi-Fi firmware settings.

```sh
wifi_cfg='/etc/wifi/firmware/brcmfmac43455-sdio.raspberrypi,5-model-b.txt'
grep '^macaddr=' "$wifi_cfg"
test -f "$HOME/wifi-nvram.original" || cp "$wifi_cfg" "$HOME/wifi-nvram.original"
sudo vim "$wifi_cfg"
```

Set the `macaddr=` line to the address you reserved for this robot. Save the file, then reboot with `sudo shutdown -S reboot`. Reconnect and record the new `ether` and `inet` values from `ifconfig bcm0`. DHCP may assign a new IP. With both robots powered on, ping each numeric IP from your workstation. To recover, use the console or Ethernet to copy `$HOME/wifi-nvram.original` back to the firmware settings file with `sudo cp`, then reboot.

**Checkpoint** Run `uname -a` and `ifconfig` on the QNX console and note PiDog’s address. The bench PiDog printed `QNX qnxpi 8.0.0 … RaspberryPi5 aarch64le`.

[^1]: [Installing the QNX Quick Start Target Image](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/install.html)
[^2]: [QNX startup tasks](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/startup/startup_tasks.html)
[^3]: [QNX pidin](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/p/pidin.html)
[^4]: [Pi Quick Start filesystem layout](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/qnxos_on_rpi.html)
[^5]: [QNX Everywhere release notes](https://qnx.com/developers/docs/qnxeverywhere/rel_notes.html)

## 2. Connect and deploy a first C++ executable

> ### Learning outcomes
>
> - Build a C++ program on your workstation for the Raspberry Pi.
> - Copy the program to PiDog, run it, and verify from its output that it ran on QNX.
> - Record which device groups your account belongs to.

On a fresh image, the documented console login is `qnxuser` with the initial password `qnxuser`. Change it with `passwd`. Use the `qnxuser` account for this lab. Replace `PIDOG_IP` below with PiDog's numeric IP from `ifconfig` so the alias reaches the intended board even if two robots advertise the default name `qnxpi.local`.[^1]

Open your workstation's SSH configuration file.

```bat tab=windows
if not exist "%USERPROFILE%\.ssh" mkdir "%USERPROFILE%\.ssh"
if not exist "%USERPROFILE%\.ssh\config" (type nul > "%USERPROFILE%\.ssh\config")
notepad "%USERPROFILE%\.ssh\config"
```

```sh tab=linux
mkdir -p ~/.ssh
vi ~/.ssh/config
```

Add this entry. The alias keeps the settings the same for `ssh` and `scp`.

```sshconfig
Host pidog-qnx
    HostName PIDOG_IP
    User qnxuser
    MACs hmac-sha2-256
```

If OpenSSH still fails to negotiate with the Quick Start image, try adding `Ciphers aes128-ctr` to this host entry.

**On the workstation** Clone the [PiDog QNX repository](https://github.com/JeffinWithYa/qnx-pidog-port), or open the source directory from the archive on the overview.

```sh
git clone https://github.com/JeffinWithYa/qnx-pidog-port.git
cd qnx-pidog-port
```

From that directory, activate the SDP, build the executable and connect to PiDog. Adjust the SDP path if you installed it elsewhere.

**Source** [`lab/hello_qnx.cpp`](../lab/hello_qnx.cpp). QNX supplies the environment script with the installed SDP.[^2]

```bat tab=windows
call "%USERPROFILE%\qnx800\qnxsdp-env.bat"
q++ -Vgcc_ntoaarch64le -std=c++17 lab/hello_qnx.cpp -o hello-pidog
ssh pidog-qnx "mkdir -p pidog-lab"
scp hello-pidog lab/hello_qnx.py pidog-qnx:pidog-lab/
ssh pidog-qnx
```

```sh tab=linux
source ~/qnx800/qnxsdp-env.sh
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

The C++ program asks the running kernel for its identity. `q++ -Vgcc_ntoaarch64le` selected the target compiler, headers and libraries on your workstation, so the program runs on the Pi’s 64-bit Arm processor under QNX’s rules for loading and linking programs.[^3] The executable on the bench prints `QNX 8.0.0 RaspberryPi5`. `target.machine` reports the board identifier on this image. An executable-format error is a reason to check the selected ABI. A permission error is a reason to check the execute bit. The companion script shows the target Python installation used later by the motion adapter.[^4]

You can also build and debug from an IDE. The QNX Toolkit for Visual Studio Code is the SDP 8 extension for editing, building, running, and debugging a program on the Pi. Watch the toolkit video for a Hello World session, then use the guide and the Marketplace page to install the extension.[^5][^6][^7]

**Checkpoint** Save the C++ output and the groups reported by `id`. On the bench user, `gpio`, `spi`, `i2c` and `sensor` gave access to separate resource managers.

[^1]: [QNX console and SSH instructions](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/interacting-with-the-system.html)
[^2]: [QNX environment setup](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/devel_OS_version.html)
[^3]: [QNX compiler driver](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html)
[^4]: [First script](../lab/hello_qnx.py)
[^5]: [How to build, run, and debug QNX apps in VS Code](https://youtu.be/MKWECQRyKpE)
[^6]: [QNX Toolkit for VS Code](https://www.qnx.com/developers/docs/qnxtoolkit/)
[^7]: [QNX Toolkit on the Visual Studio Marketplace](https://marketplace.visualstudio.com/items?itemName=qnx.qnx-vscode)

## 3. Find the drivers that own the devices

> ### Learning outcomes
>
> - Match each PiDog device node to its group and the QNX server process that owns it.
> - Explain how `open()` and `devctl()` reach a driver that runs as an ordinary process.
> - Choose the next experiment from the first step that fails.

**On the Pi** Match each device node to its group and server process.

```sh
ls -ld /dev/gpio /dev/gpio/27 /dev/i2c1 /dev/io-spi/spi0/dev0 /dev/sensor
sudo pidin ar | grep -E 'procnto|rpi_gpio|i2c|spi|io-snd|sensor'
```

A QNX **resource manager** is an ordinary program that registers a name in the pathname space and serves POSIX calls on it. When the C++ controller opens `/dev/i2c1`, the process manager routes the request to the I²C server. A file descriptor identifies that open connection. The next `devctl()` carries the slave address, operation and byte count. The I²C server programs the controller and replies with a status. This split lets you test the same server with the OS utilities and with your own client.[^1]

| What you observe | Next experiment |
| --- | --- |
| No device node | Inspect the image configuration and `pidin ar` for the server. |
| The node exists and `open()` fails with `EACCES` | Compare `ls -l` with the current user's `id` output. |
| The file opens and the I²C request fails | Check slave address, cabling and HAT power. Record the status returned by `devctl()`. |
| The IMU replies with an unexpected ID | Check the register and compare the reply to the chip's identity before decoding samples. |

PiDog uses all three bus types. The head touch pads, ultrasonic trigger and echo, and the sound board’s ready line are GPIO pins served by `rpi_gpio`. The Robot HAT, IMU and chest light board share the I²C bus. The sound-direction board sends its bearing over SPI.[^2]

**Exercise** Trace the SPI node in the table you are building. Record the path for controller 0 chip-select 0, its owning group, and the server shown by `pidin`. The sound-direction chapter uses that exact path.

[^1]: [QNX resource managers and IPC](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.qpg/topic/sysarch_IPC_and_resmgr.html)
[^2]: [Device selection on the port](compatibility.md#device-selection)

## 4. Build and deploy the PiDog port

> ### Learning outcomes
>
> - Cross-compile the C++ controller and the QNX compatibility library.
> - Deploy the PiDog bundle and read the battery through both the simulated and the real Robot HAT.
> - Run the same decision code on the workstation.

**On the workstation** Use the SDP shell from chapter 2. Build the C++ controller and the compatibility library, then transfer the bundle.

**Sources** [`Makefile`](../Makefile) · [`scripts/prepare.py`](../scripts/prepare.py)

```bat tab=windows
make PYTHON=python native all
python scripts\prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --archive build/pidog-qnx.tar
scp build/pidog-qnx.tar pidog-qnx:pidog-lab/
```

```sh tab=linux
make native all
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --archive build/pidog-qnx.tar
scp build/pidog-qnx.tar pidog-qnx:pidog-lab/
```

The Makefile compiles the C and C++ parts for the same AArch64 QNX ABI. The controller's `Board` interface accepts a physical or simulated backend. Its sensor probes run as a standalone native executable.[^1] The port bundle adds the calibrated upstream motion, animation and media adapters. The preparation script stages a pinned SunFounder revision and includes its license.[^2] Use a fresh `--output` directory when rebuilding. With a local checkout containing that revision, supply `--upstream /path/to/pidog`.

**On the Pi** Deploy into the writable home directory. Keep the native executable next to the unpacked motion package for the feedback chapter.

**Source** [`pidog-native` command-line program](../native/dog_lab.cpp)

```sh
cd ~/pidog-lab
tar -xf pidog-qnx.tar
cd pidog-qnx
chmod u+x pidog-native
./pidog-native battery
./pidog-native --hardware battery
python3 -m qnx_pidog --hardware doctor
```

The first battery command uses a built-in test reading and ends with `battery=3*2.5788=7.736 V`. The second opens the real HAT. A working target can report a slightly different voltage every time. Chapter 7 explains each printed line. `doctor` reads the Robot HAT, battery, IMU identity, light-board register and both touch inputs with the servos idle. The bench PiDog reported Robot HAT `0x15` and IMU ID `0x61`. If a hardware request fails, return to chapter 3 and compare the status before changing wiring or code.[^3]

**Workstation alternative** With a host C++17 compiler and GNU Make, build and run the simulator from the repository root.

```wsl tab=windows
make host-native test-native
./build/pidog-native-host battery
```

```sh tab=linux
make host-native test-native
./build/pidog-native-host battery
```

For the peripheral lessons, use `./build/pidog-native-host` and omit `--hardware` to run the same decision code on the workstation.

**Checkpoint** Save both voltage readings and identify the line in the controller that chooses the backend. You are ready to change a sensor input without changing the code that uses it.

[^1]: [C++ board interface](../native/dog_lab.hpp)
[^2]: [Pinned SunFounder PiDog revision](https://github.com/sunfounder/pidog/tree/cee4bff0874641143c1dad101a40ba88897a4c20)
[^3]: [Port diagnostics](../qnx_pidog/__main__.py)

## 5. Read the head touch pads through GPIO

> ### Learning outcomes
>
> - Read PiDog’s two head touch pads through the QNX GPIO resource manager.
> - Explain why a touched pad reads as a low level.
> - Tell a quick tap from a slide using the upstream gesture events.

The two pads on top of PiDog’s head sense touch at the rear and front.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-touch.jpg" alt="Close-up of the Touch Switch V1.0 board on the back of PiDog's head. Two black touch pads sit on the white board, beside the ultrasonic module.">
<figcaption>Touch Switch V1.0, the rear and front pads</figcaption>
</figure>
</div>

Start in `~/pidog-lab/pidog-qnx` on the board. Run each sensor command in chapters 5 through 10 first with simulated input, then with `--hardware`. Use one hardware program at a time when experimenting with a shared device.

**Sources** [`pidog-native` touch command](../native/dog_lab.cpp) · [QNX GPIO backend](../native/dog_qnx.cpp)

```sh
./pidog-native touch
./pidog-native --hardware touch
```

```text
rear=0 front=0
rear=1 front=0
rear=0 front=1
rear=0 front=0
```

The simulated run prints four samples in order: neither pad, rear, front, neither. For the physical trial, hold the rear pad while starting the command, then release it. The program samples four times at 250 ms intervals.

### Follow a GPIO read through QNX

GPIO 27 and 22 use pull-ups, so an idle pad reads high. Touching a pad makes its controller pull the line low. The native probe converts that raw zero to a pressed pad.

```cpp native/dog_qnx.cpp
if (!used_[rear]) input(rear, 2); // BCM pull-up, both pads active low
if (!used_[front]) input(front, 2);
return {!gpio(read_level, rear), !gpio(read_level, front)};
```

Follow `gpio()` in the same file. It fills an `_IO_MSG` with the Pi GPIO server's manager ID, operation, BCM pin number and value. `MsgSend()` blocks for the reply from `/dev/gpio/msg`. The reply provides the pin level. Other QNX resource managers can define different message formats.[^1]

### Tell a tap from a slide

Hold a pad for the entire sample window, then try a very quick tap. Four samples a second can miss a short tap, and four idle samples do not show that the line stayed high between them. The upstream library samples faster and reports gestures. Run the gesture probe, then slide a finger from rear to front.

```sh
python3 -m qnx_pidog.lab --hardware touch --samples 80
```

Compare the raw pad states with the upstream `L`, `R`, `LS` and `RS` events. A slide shows one pad then the other within a short interval.[^2]

[^1]: [QNX Raspberry Pi GPIO samples](https://github.com/qnx/Raspberry-Pi-Hardware-Component-Samples/blob/main/common/rpi_gpio/rpi_gpio.c)
[^2]: [Gesture probe](../qnx_pidog/lab.py)

## 6. Time an ultrasonic echo with QNX GPIO

> ### Learning outcomes
>
> - Trigger PiDog’s ultrasonic module and time its echo through the QNX GPIO server.
> - Convert an echo time into a distance.
> - Tell a missing echo from a transport error.

The two round transducers on PiDog’s face send a short burst of sound and listen for its reflection. GPIO 4 sends the trigger pulse and GPIO 17 carries the echo.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-ultrasonic.jpg" alt="Close-up of the two round ultrasonic transducers side by side on the front of PiDog's head.">
<figcaption>Trigger and echo transducers on the face</figcaption>
</figure>
</div>

**Sources** [`pidog-native` sonar command](../native/dog_lab.cpp) · [Echo timing](../native/dog_qnx.cpp)

```sh
./pidog-native sonar
./pidog-native --hardware sonar
```

The simulated run prints `42 cm`. Stand a flat card 30 cm from the front transducers for the hardware run. On the bench, with an object close to the face, the hardware command printed `14.7099 cm`.

### Time the echo

In `range_cm()`, the program first waits for idle, drives the trigger high for at least 10 µs, drives it low and waits for the rising and falling edges. A short busy wait keeps the trigger thread running during the requested pulse. QNX scheduling and GPIO server round trips still affect its duration.

```cpp native/dog_qnx.cpp
const auto rise = wait_echo(true);
const auto fall = rise ? wait_echo(false) : std::nullopt;
next_ping_ = Clock::now() + 60ms;
if (!rise || !fall) return std::nullopt;
return std::chrono::duration<double>(*fall - *rise).count() * 17'150;
```

`wait_echo()` gives each edge a 17 ms monotonic deadline. The coefficient converts round-trip seconds to one-way centimeters at approximately 343 m/s. Two milliseconds high gives about 34.3 cm. A missing edge propagates as an empty `std::optional` through to the gait decision in chapter 12. Use a logic analyzer to separate the electrical pulse from timestamps taken after two synchronous IPC replies.

### Compare known distances

Collect five readings with the card at 30 cm and five at 60 cm, then turn the transducers towards open space. A timeout prints `no echo`, while a transport error ends the command with the failed request, so the two lead to different diagnostic paths. Soft or angled surfaces can also return no echo.

For SunFounder’s optional I²C ranger at `0x57`, the module times the echo internally. Run `python3 -m qnx_pidog.lab sonar --i2c --samples 1` for its simulated reading.[^1]

[^1]: [I²C ranger adapter](../qnx_pidog/hat.py)

## 7. Read the Robot HAT battery ADC

> ### Learning outcomes
>
> - Explain how PiDog turns two bytes from the Robot HAT into battery voltage.
> - Check the calculation using a simulated reading.
> - Measure the live voltage on QNX.

The battery pack sits in PiDog’s body and powers the Pi and the twelve servos. It is two 18650 cells in series, nominally 7.4 V, on a 3-pin plug.[^1] Assembly fastens the pack under the body and covers it with the belly plate, so a photo of the finished dog shows the plate rather than the cells.[^2]

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-battery-plate.jpg" alt="Underside of PiDog, held in one hand. A flat metal plate covers the battery compartment between the four legs.">
<figcaption>The belly plate covers the battery pack</figcaption>
</figure>
</div>

The Robot HAT measures the pack through an input labeled **A4**. An **analog-to-digital converter (ADC)** turns the voltage at that input into a whole number called a **count**, from 0 to 4095. A divider presents one third of the pack voltage at that pin.[^3]

![From the pack to the printed voltage. Two 18650 cells in series feed a divider, input A4 sees one third of the pack, a 12-bit ADC returns a high byte and a low byte, and the program prints adc, pin, and battery.](../production/diagrams/pidog-battery-adc.svg)

### Check the number with a known input

Run the battery command in simulation first. In this mode the program uses a built-in test reading of 3200 counts and prints each step of the conversion.

**Sources** [`pidog-native` battery command](../native/dog_lab.cpp) · [Simulated readings](../native/dog_sim.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native battery
```

```text
high=0x0c low=0x80
adc=12*256+128=3200
pin=3200/4095*3.3=2.5788 V
battery=3*2.5788=7.736 V
```

Read the lines in order. `high` and `low` are the two bytes the HAT returns. `adc` puts them back together: the high byte counts groups of 256. `pin` is the voltage at A4, `counts / 4095 × 3.3`. A **voltage divider** feeds A4 one third of the pack, so `battery` multiplies that pin voltage by three.

### Read the live battery

With the dog lying still, run the same command with `--hardware`. The lines are the same shape, filled in from the bytes the HAT returns.

```sh
./pidog-native --hardware battery
```

The bench PiDog printed the following.

```text
high=0x0d low=0x83
adc=13*256+131=3459
pin=3459/4095*3.3=2.7875 V
battery=3*2.7875=8.362 V
```

The voltage drops while servos draw current, so compare readings taken with the dog at rest.

### Follow the reading through QNX

The HAT’s seven-bit I²C address on the bench was `0x15`. The QNX backend probes the documented range `0x14` to `0x16`. Command byte `0x13` selects A4 inside that device. The C++ backend opens `/dev/i2c1` and requests 100 kHz, then sends the command and issues two separate single-byte reads.

```cpp native/dog_qnx.cpp
std::uint8_t high, low;
bound_transfer();
check(pidog_i2c_recv(fd, address, &high, 1), "battery high byte");
bound_transfer();
check(pidog_i2c_recv(fd, address, &low, 1), "battery low byte");
return (high << 8) | low;
```

In C++, `high << 8` moves the high byte into position, like multiplying it by 256, and `|` inserts the low byte. That is the `adc` line. Open `bound_transfer()` in the same source. `TimerTimeout()` arms the next send/reply wait using `CLOCK_MONOTONIC`, so a stalled bus server cannot hold the controller forever. The I²C wrapper returns the status from `devctl()` directly.[^4][^5]

Once both bytes succeed, `battery()` rejects counts above 4095. If the two bytes arrived in the opposite order, `80 0c` would assemble to 32,780 and the program would stop with `invalid 12-bit battery ADC sample` instead of printing a voltage.

Pause other programs that use the HAT for the live check. If the battery program selects A4 and a second program selects another input before the two reads, every QNX request can succeed and the count can still describe the wrong input. A lock inside one program cannot prevent that; the programs need one owner of the HAT or coordination between processes.

[^1]: [PiDog 3-pin battery pack](https://docs.sunfounder.com/projects/pidog/en/latest/_shared/component/cpn_battery_3pin.html)
[^2]: [PiDog assembly drawings](https://raw.githubusercontent.com/sunfounder/sf-pdf/master/assembly_file/z0111v11-a0000966-pidog.pdf)
[^3]: [Robot HAT battery input and conversion](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/hardware_introduction.html#adc)
[^4]: [I²C message definitions](../native/transport.c)
[^5]: [QNX timeout states](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)

## 8. Read the SH3001 accelerometer and gyroscope

> ### Learning outcomes
>
> - Identify PiDog’s SH3001 IMU on the I²C bus by its chip ID.
> - Decode six signed little-endian axis readings from a 12-byte block.
> - Observe which axes change when PiDog tilts or turns.

The SH3001 inertial measurement unit (IMU) in PiDog’s body combines an accelerometer, which senses gravity and acceleration, with a gyroscope, which senses rotation rate. The agent in chapter 17 uses it to report the body’s pitch and roll.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-imu.jpg" alt="The 6-DOF IMU board mounted on PiDog's body, with axis labels, a lit red LED, and the Raspberry Pi 5 ports visible above it.">
<figcaption>6-DOF IMU board on the body. Its SH3001 answers at 0x36</figcaption>
</figure>
</div>

**Sources** [`pidog-native` imu command](../native/dog_lab.cpp) · [Register access](../native/dog_qnx.cpp)

```sh
./pidog-native imu
./pidog-native --hardware imu
isendrecv -n /dev/i2c1 -a 0x36 -l 1 0x0f
```

```text
chip_id=0x61
accel=-16384,0,0 gyro=0,0,0
```

That is the simulated reading. With the bench dog lying down, the hardware command printed `accel=-23945,-1146,787 gyro=-44,-201,19`, and the QNX utility `isendrecv` printed `Data recvd: 61h`.

### Read the identity and one sample

`imu_id()` reads register `0x0f` on device `0x36` and returns its byte. The caller, `imu()`, checks for `0x61`. `imu_sample()` selects register `0x00` and reads 12 bytes. In `pidog_i2c_read_register` the C transport packs the register and the QNX `i2c_sendrecv_t` header together. `DCMD_I2C_SENDRECV` asks the bus server to perform register selection and readback as one request.[^1] The standalone probe reads the sensor's current configuration. The upstream adapter also supplies initialization and calibration.[^2]

```cpp native/dog_lab.cpp
int word = packet.at(2 * axis) | (packet.at(2 * axis + 1) << 8);
return word >= 0x8000 ? word - 0x10000 : word;
```

Consecutive byte pairs carry signed, little-endian raw counts for three acceleration and three angular-rate axes. In the simulated block the first pair is `00 c0`. The second byte is the high byte, so the word is `0xc000`, or 49,152. That is at least `0x8000`, so the function subtracts 65,536 and prints −16384. Physical units depend on the configured full-scale range.

### Tilt and turn the body

Support the stationary body with the servos idle, then gently change its angle and sample again. One acceleration axis changes while tilted because gravity now points along a different part of the sensor. The gyro reports angular rate only while the body is turning, so sample during the movement. Chapter 15 exposes all six readings to a second process.

[^1]: [QNX bus request](../native/transport.c)
[^2]: [Initialization probe](../qnx_pidog/lab.py)

## 9. Light the eleven chest LEDs over I²C

> ### Learning outcomes
>
> - Predict the I²C payload that sets all eleven chest LEDs to one color.
> - Follow an upstream light animation from its renderer to a QNX I²C block write.

The light board on PiDog’s chest has eleven RGB LEDs driven by a controller at I²C address `0x74`. The C++ exercise prints the payload for one dim cyan frame without writing it.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-leds.jpg" alt="Eleven square RGB LEDs in a row on the metal plate across PiDog's chest, between the front leg servos.">
<figcaption>Eleven chest LEDs, at I²C address 0x74</figcaption>
</figure>
</div>

**Sources** [`pidog-native` lights preview](../native/dog_lab.cpp) · [I²C block adapter](../qnx_pidog/hat.py)

```sh
./pidog-native lights
python3 -m qnx_pidog --hardware light breath cyan --seconds 2
```

```text
address=0x74 page=0x00
wire=20 00 00 00 00 00 00 00 00 00 00 00 00 00
wire=30 00 00 20 20 20 20 20 20 20 20 20 20 20
wire=40 00 00 20 20 20 20 20 20 20 20 20 20 20
```

### Predict the payload

In `lights()` each of the three passes selects a color plane: `20` red, `30` green and `40` blue. The first byte selects the register, the next two slots skip unused matrix columns, and eleven values address the eleven LEDs. `std::hex` makes decimal brightness 32 appear as `20`.

```cpp native/dog_lab.cpp
constexpr std::array<unsigned, 3> cyan{0, 32, 32};
```

For dim magenta, `{32, 0, 32}`, the red and blue blocks would carry `20` and the green block would carry zeros. On the dog, `python3 -m qnx_pidog --hardware light monochromatic magenta --seconds 2` shows that color. A correct byte preview tests your mapping. Watching all eleven LEDs emit the color also tests the powered board.

### Follow an animation

The physical animation uses the kit's existing renderer. In the unpacked bundle, open `pidog/rgb_strip.py` and follow `display()` to `write_i2c_block_data()`. The adapter prefixes the register to the brightness bytes and sends the buffer to slave `0x74`. The QNX driver handles the bus transaction. The renderer controls the interval between frames and clears the display on exit.[^1]

[^1]: [Animation loop and cleanup](../qnx_pidog/__main__.py)

## 10. Locate a sound through GPIO and SPI

> ### Learning outcomes
>
> - Wait for the sound-direction board’s ready signal on GPIO and read its bearing over SPI.
> - Convert the module’s raw angle to a bearing in PiDog’s body frame.

The sound-direction board has three microphones and a TR16F064B that reports where a loud sound came from, in steps of 20 degrees.[^1] SunFounder's assembly mounts that board on the body plate and fastens the Raspberry Pi on top of it, so the Pi and the Robot HAT hide the module once the dog is built.[^2] It signals a new event on a GPIO line and sends the angle over SPI.

![The sound module has three microphones and sits on the body plate under the Raspberry Pi. Zero degrees is ahead of the dog, 90 is to its right, and the bearing comes from six SPI bytes after BUSY on GPIO 6 goes low.](../production/diagrams/pidog-sound-direction.svg)

**Sources** [`pidog-native` ears command](../native/dog_lab.cpp) · [SPI and GPIO backend](../native/dog_qnx.cpp)

```sh
./pidog-native ears
./pidog-native --hardware ears
```

The simulated run prints `raw=150 bearing=10 degrees`. Clap beside the stationary dog during the two-second hardware listening window. On the bench, one hardware run printed `raw=91 bearing=69 degrees`.

### Read the bearing

The direction board asserts its active-low ready line on GPIO 6. The native backend requests an 8-bit MSB-first transfer at 10 MHz on `/dev/io-spi/spi0/dev0`, then clocks six bytes over chip-select 0. `DCMD_SPI_DATA_XCHNG` carries the byte count and the buffer in one transfer. The code re-arms the ready line for the next event.[^3][^4]

```cpp native/dog_lab.cpp
const int raw = (*packet)[4] | ((*packet)[5] << 8);
if (raw >= 360) throw std::runtime_error("invalid SPI bearing");
std::cout << "raw=" << raw << " bearing=" << (520 - raw) % 360 << " degrees\n";
```

For `00 00 00 00 96 00` the raw bearing is 150° and the body-frame bearing is 10°. MSB-first on the wire describes individual bits in a byte. The module sends the low byte of the angle first. An idle ready line gives `no sound event`.

Repeat with the same sound on either side and note the spread. If the probe always reports `no sound event`, check ready-line activity before changing the angle formula. The agent’s `listen_for_sound` tool in chapter 17 reads the same board through the upstream library and reports left, right, ahead or behind.

[^1]: [Sound direction sensor](https://docs.sunfounder.com/projects/pidog/en/latest/hardware/cpn_sound_direction.html)
[^2]: [PiDog assembly drawings](https://raw.githubusercontent.com/sunfounder/sf-pdf/master/assembly_file/z0111v11-a0000966-pidog.pdf)
[^3]: [SPI wrapper](../native/transport.c)
[^4]: [QNX full-duplex SPI exchange](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.devctl/topic/spi/dcmd_spi_data_xchng.html)

## 11. Follow a servo command from angle to pulse

> ### Learning outcomes
>
> - Convert a servo angle into a pulse width, timer ticks and the bytes sent to the Robot HAT.
> - Map PiDog’s twelve servos to their PWM channels.
> - Explain how saved calibration offsets change each pulse.

A servo drives each hip and knee, and three more aim the head. The tail is the twelfth.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-side.jpg" alt="Side view of PiDog. Servos are mounted along the legs, the ultrasonic module is on the head, and the Robot HAT is visible inside the body.">
<figcaption>A servo at the hip and knee of each leg</figcaption>
</figure>
</div>

Move the slider above to 0°. The PiDog tail uses P9, so the preview should show `29 01 33`. The HAT generates the 50 Hz electrical waveform once its timer is programmed. C++ computes a new width when the desired angle changes.

**Source** [`pidog-native` pwm command](../native/dog_lab.cpp)

```sh
./pidog-native pwm
```

```text
timer_period=0x0fff prescaler=0x015f
angle=-45 ticks=204 wire=29 00 cc
angle=0 ticks=307 wire=29 01 33
angle=45 ticks=409 wire=29 01 99
```

### Compute the pulse

```cpp native/dog_lab.cpp
const double pulse_us = 500.0 + (angle + 90) * 2000.0 / 180;
const int ticks = static_cast<int>(pulse_us * period / 20000.0);
```

At 0°, 1500 µs of a 20,000 µs period gives 307 ticks on the 4095-count scale. The channel register is `0x20 + 9` and the width is big-endian, so 307 becomes `01 33`. At +45°, 1750 µs gives 409 ticks, or `01 99`. Timer group 2 also serves P8, P10 and P11, so changing its prescaler affects several outputs. The preview computes wire bytes without energizing a servo.[^1]

| Group | PWM channels in the motion runtime | What to trace |
| --- | --- | --- |
| Four legs | P2, P3, P7, P8, P0, P1, P10, P11 | Eight hip and knee angles in each gait frame |
| Head | P4, P6, P5 | Yaw, roll and pitch with axis limits |
| Tail | P9 | One angle and its calibration offset |

A head yaw move on P4 would use register `0x20 + 4`, which is `0x24`, with the same width bytes for the same calibrated angle.

### Apply calibration offsets

The hardware motion runtime adds each servo’s saved offset in `servo_write_all()` before generating a pulse. `servo_move()` accounts for travel from the previous frame. This software dwell and the HAT's electrical PWM period are different timing measurements.[^2]

Keep the calibration file paired with its robot. The hardware path uses `~/.config/pidog/pidog.conf` or `PIDOG_CONFIG`, the same path SunFounder’s calibration writes on Raspberry Pi OS. Copy that file to the same path on QNX to reuse your offsets.[^3]

[^1]: [Robot HAT PWM registers](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/onboard_mcu.html)
[^2]: [Calibration and PWM conversion](../qnx_pidog/hat.py)
[^3]: [SunFounder assembly and calibration](https://docs.sunfounder.com/projects/pidog/en/latest/)

## 12. Combine touch, range and gait into one task

> ### Learning outcomes
>
> - Trace a bounded task from a touch to a sequence of gait commands.
> - Explain how a fresh range sample guards each forward gait cycle.
> - Run the task on the simulated board and on a clear floor.

Give the dog one bounded task. After a fresh touch it should do a push-up, take up to two forward gait cycles, look around and settle. Before each forward cycle it must obtain at least 30 cm of clearance. Begin with both simulated paths in `~/pidog-lab/pidog-qnx`.

**Sources** [`pidog-native` capstone command](../native/dog_lab.cpp) · [Simulated readings](../native/dog_sim.cpp)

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

The touch loop requires a release followed by a press and gives up after 20 s. The clear run reports `push_up`, two `forward` completions, each after `clearance 42`, then `look` and `settle`. The blocked run returns 42 cm, then 12 cm, so it prints one `forward` before `hold: 12 cm` and `settle`. A missing echo takes the same hold branch. Each new range sample guards the **next** cycle. An obstacle appearing during an active gait remains a limitation of this exercise.

### Follow the command to the servos

| Follow the command | What happens at the boundary |
| --- | --- |
| `capstone()` and `step()` | C++ decides the next action and issues one fixed command.[^1] |
| `MotionWorker` on QNX | A local socket pair carries one request to the calibrated helper. The worker replies after the phase finishes.[^2] |
| Upstream servo runtime | The gait expands into calibrated angle frames. The HAT generates PWM between I²C updates.[^3][^4] |

### Run it on the floor

On a calibrated PiDog, use a clear level floor, a reachable HAT power switch and one operator. Launch from the unpacked bundle and touch the head once after the prompt. Establish the clear-path behavior before attempting a second trial. The full motion runtime can command a pose when it initializes.

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native --hardware capstone
```

The original kit showcase is also available as `python3 -m qnx_pidog --hardware demo --once`. After a real touch in an earlier bench run, that routine produced five push-ups, three gait cycles, a head sweep and a tail wag. The two simulated C++ traces above were run on this PiDog.

### Move the stopping point

In `dog_sim.cpp`, change the simulated second range from 12 cm to exactly 30 cm. The check is `*cm < 30.0`, so 30 cm passes and the blocked run should now complete both forward cycles. Rebuild the host controller with `make host-native`, compare the trace, then restore the value and rerun `make test-native`.[^5] A safe stopping distance for a loaded robot needs an independent measurement of how far it travels after the last range sample.

[^1]: [Controller](../native/dog_lab.cpp)
[^2]: [Native backend](../native/dog_qnx.cpp)
[^3]: [Servo conversion](../qnx_pidog/hat.py)
[^4]: [Motion queues](../qnx_pidog/motion.py)
[^5]: [Simulator](../native/dog_sim.cpp)

## 13. Follow audio through QNX services

> ### Learning outcomes
>
> - Generate a known audio signal in C++ and check its size.
> - Find the playback and capture routes on your image.
> - Record quiet and speech samples and compare their peaks.

The sound-direction board, a PCM microphone and a camera deliver three different kinds of data. Verify each path independently. A bearing proves the SPI pipeline saw an event. A recorded waveform proves the capture endpoint delivered samples. A generated test pattern in chapter 14 exercises the QNX camera service and client.

### Generate a known signal in C++

Build the chime on the workstation in your SDP shell. The source uses standard C++ and can also be compiled with a host C++17 compiler. Copy the QNX binary to the robot.

**Source** [`lab/pidog_chime.cpp`](../lab/pidog_chime.cpp)

```bat tab=windows
if not exist build mkdir build
q++ -Vgcc_ntoaarch64le -std=c++17 lab/pidog_chime.cpp -o build/pidog-chime
scp build/pidog-chime pidog-qnx:pidog-lab/
```

```sh tab=linux
mkdir -p build
q++ -Vgcc_ntoaarch64le -std=c++17 lab/pidog_chime.cpp -o build/pidog-chime
scp build/pidog-chime pidog-qnx:pidog-lab/
```

On the Pi, create a calibration tone with fixed amplitude and duration. Then list the audio routes separately.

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

The sample index `i` sets the phase of a 660 Hz tone; the envelope softens its edges. `write_chime()` emits a RIFF/WAVE header and signed, little-endian mono PCM. At 16 kHz for 0.2 s, expect 3200 frames, 6400 bytes of samples and 44 bytes of header. The PiDog generated exactly 6444 bytes. This step works on a board with empty audio device lists.

### Select the route and close the loop

With a playback device listed, run `mmrplay "$PWD/cue.wav"`. The player submits a media source to the QNX multimedia renderer, which routes it to the configured audio output. To select USB playback on the Quick Start image, try `mmrplay -a "alsa:USB" "$PWD/cue.wav"`.[^1]

On a supported USB microphone with a capture endpoint, record three seconds of quiet and then speech. Use `arecord -L` to list PCM names and add `-D PCM_NAME` to the commands below, substituting the listed capture device.

```sh
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 quiet.wav
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 voice.wav
mmrplay "$PWD/voice.wav"
```

When a device requires a different sample rate, select one that it advertises. Compare the signed sample peaks on the Pi. The two files use the mono 16-bit format requested above.

```sh
python3 -c "import wave,struct; w=wave.open('voice.wav'); print(w.getparams()); print(max((abs(s[0]) for s in struct.iter_unpack('<h',w.readframes(w.getnframes()))),default=0))"
```

Repeat with `quiet.wav`. A successful file open proves very little about the microphone. A changing nonzero waveform and intelligible playback test the acoustic path. The port's `record_wav()` additionally puts a timeout on the capture process. `Music` passes the selected output to `mmrplay` and can toggle the HAT amplifier-enable line for a configured speaker route.[^2]

The PiDog used here had `io-snd` and the utilities, but its playback and capture hardware lists were empty. If yours also lists none, copy `cue.wav` to the workstation with `scp pidog-qnx:pidog-lab/cue.wav .` and listen there.

[^1]: [QNX Quick Start audio setup](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#audio)
[^2]: [Media adapter](../qnx_pidog/media.py)

## 14. Follow camera data through QNX pulses

> ### Learning outcomes
>
> - Identify the camera units that the QNX Sensor Framework exposes on PiDog.
> - Capture one frame through the Camera API, using a QNX pulse to learn when it is ready.
> - Explain how a client borrows and returns frame buffers.

### Identify a frame source

On the Pi run the inventory command. It prints its units before asking which one to open.

```sh
ls /dev/sensor
camera_example2_events
camera_example2_events -u 1
```

On this PiDog, Sensor Framework exposed unit 1 (generated pattern) and unit 2 (playback). Exit the sample after seeing a viewfinder event. Map any additional units to `/etc/config/sensor/sensor_rpi5.conf` before selecting one.[^1] PiDog’s camera is an OV5647, which the stock image does not drive. This port’s Sensor Framework plugin and installer register it as unit 4. The README’s camera section lists the steps.[^2] Confirm the sensor, ribbon connector and driver registration on your own dog before selecting a physical unit.

### Capture through the native API

Install the Sensor Framework and Camera API development headers and target libraries in the workstation SDP for this build. The included snapshot client uses the QNX C ABI that a C++ application can call. The program keeps a unit’s NV12 output, which the OV5647 plugin delivers, and requests RGB8888 from other units. It writes a P6 PPM image. Use the OS event sample above if your SDK lacks the optional packages.

**Sources** [`Makefile`](../Makefile) · [Snapshot client](../native/snapshot.c)

```bat tab=windows
make PYTHON=python camera
scp build/pidog-snapshot pidog-qnx:pidog-lab/
ssh pidog-qnx
```

```sh tab=linux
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

`ChannelCreate()` creates a private receive channel. `ConnectAttach()` supplies the destination connection. A **pulse** is a short, non-blocking kernel notification. The registered pulse tells the waiting client when to look for a frame; the pixels live in a separate buffer. Before receiving, the code calls `TimerTimeout()` with `_NTO_TIMEOUT_RECEIVE` and a five-second monotonic deadline. A stopped producer could otherwise leave the receiving thread blocked.[^3]

### Return each borrowed buffer

```c native/snapshot.c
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
```

For NV12 the client returns its first 12 buffers unsaved while exposure settles. `write_frame()` advances one source row by its stride. It keeps three of each four bytes of an RGB8888 row, and converts an NV12 row from its luma bytes and the chroma row it shares with its neighbor. Read the cleanup path: a write error still returns the borrowed buffer, then the client stops the viewfinder, disables the event and destroys its IPC objects. A client that keeps borrowing buffers without returning them can exhaust the producer’s pool.

On this PiDog the header was `P6`, `1280 720`, `255`. The pixel data is `1280 × 720 × 3` = 2,764,800 bytes, and the header adds 16, so `wc -c` printed `2764816`. Open the image on your workstation after `scp pidog-qnx:pidog-lab/pattern.ppm .`. After installing the OV5647 plugin, repeat on unit 4 and cover and uncover the lens between shots. That unit writes 1536×864 images of 3,981,328 bytes.

[^1]: [QNX Quick Start camera configuration](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#camera)
[^2]: [PiDog camera setup](../README.md#camera)
[^3]: [QNX MsgReceivePulse](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgreceivepulse.html)
