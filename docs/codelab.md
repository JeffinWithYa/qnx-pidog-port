# Build and control PiDog with C++ on QNX

> ## Learning outcomes
>
> - Deploy a C++ program to PiDog and trace each of its sensors to the QNX service that reads it.
> - Calculate hip and knee angles from a foot path, apply calibration and send twelve servo outputs through the Robot HAT.
> - Write a QNX resource manager that serves PiDog’s IMU to other programs.
> - Integrate a local LLM agent onto a QNX-powered PiDog and have it carry out a typed task with PiDog-specific tool calls.
> - Simulate the [ROS 2 orchard patrol](#16-multi-robot-collaboration-over-ros-2) on one or two QNX boards. See how PiCar requests an inspection in the [PiCar codelab](https://jeffinwithya.github.io/qnx-picar-port/).
> - Demonstrate and test fault tolerance on a QNX system by verifying that the ultrasonic controller stops PiDog even after the local agent crashes.
> - Deploy PiDog + PiCar Patrol on your workstation and verify PiDog’s camera feed while the dog stays paused.
> - Deliver a signed tail-wag setting over the air with Mender, verify the change in C++ and roll it back.

<!-- video:overview -->

<h3 id="overview-step-1">How PiDog works on QNX</h3>

Build one C++17 controller for two environments. On your workstation, a simulated board supplies repeatable sensor samples and accepts the servo commands. On PiDog, the same code reads the sensors, solves the leg geometry and writes calibrated PWM through QNX resource managers. You can follow one foot from a target in millimetres to two joint angles and then to an I²C packet.

- [PiDog on QNX](https://github.com/JeffinWithYa/qnx-pidog-port) **(full codelab source)**
- [C++ controller and feedback loop](../native/dog_lab.cpp)
- [Gait, inverse kinematics and calibrated PWM](../native/dog_motion.cpp)
- [Simulated board](../native/dog_sim.cpp) and [QNX device access](../native/dog_qnx.cpp)
- [Original SunFounder PiDog library](https://github.com/sunfounder/pidog)
- [Original SunFounder Robot HAT library](https://github.com/sunfounder/robot-hat)

The lessons link to the source files they use for the sensors, servos, audio, camera, local models, robot coordination and updates.

<h3 id="overview-step-2">PiDog hardware and servo calibration</h3>

Check that your PiDog V2 has a Raspberry Pi 5 and a Robot HAT with its battery pack installed. Confirm that the kit’s twelve servos, head touch pads, ultrasonic module, sound-direction board, chest light board and camera are mounted and wired. SunFounder’s [assembly guide and kit revisions](https://docs.sunfounder.com/projects/pidog/en/latest/) describe each part.

<div class="photo-pair portrait-pair">
<figure>
<img src="../production/media/pidog-bench-front.jpg" alt="Front view of PiDog standing on a desk. The ultrasonic transducers face forward, a row of chest LEDs runs along the body, and the camera ribbon crosses the neck.">
<figcaption>Front view, with the ultrasonic module and chest LEDs</figcaption>
</figure>
<figure>
<img src="../production/media/pidog-bench-side.jpg" alt="Side view of PiDog on a desk by a window. The Robot HAT and Raspberry Pi sit in the body, servo cables loop overhead, and a servo is mounted at each leg.">
<figcaption>Side view, with the Robot HAT and leg servos</figcaption>
</figure>
</div>

If you still have Raspberry Pi OS, you can verify the dog with the original [SunFounder PiDog](https://github.com/sunfounder/pidog) and [Robot HAT](https://github.com/sunfounder/robot-hat) libraries before you flash this QNX version onto the same board. SunFounder’s calibration saves this dog’s servo offsets in `~/.config/pidog/pidog.conf`. Keep a copy on your workstation so you can reuse it with the QNX port.

<h3 id="overview-step-3">Prerequisites</h3>

- An assembled **PiDog V2 with a Raspberry Pi 5**, a microSD card you can overwrite and a card reader.
- A **Windows or Linux workstation** with GNU Make, Git, OpenSSH and Raspberry Pi Imager.
- A **QNX Everywhere license**, QNX SDP 8.0 and the Raspberry Pi 5 Quick Start image. Chapter 1 covers activation and installation.
- For **local builds**, a C++17 compiler on your workstation. On Windows, run commands marked WSL in Windows Subsystem for Linux.
- For **C++ walking on real hardware** in chapters 11 and 17, [check this dog’s saved offsets](#10-follow-a-servo-command-from-angle-to-pulse-step-5).
- For **model and dashboard integration**, Python 3.11 or later on the workstation and Python 3 on the Quick Start image. The C++ controller runs independently.
- For **two-robot missions**, a second QNX board set up with the [PiCar port codelab](https://jeffinwithya.github.io/qnx-picar-port/).
- For **[Mender OTA updates](#19-update-pidogs-tail-wag-over-the-air-with-mender)**, a standalone PiDog, Python 3 and OpenSSL on both systems, and `mender-artifact` on Linux or WSL. You can try the browser exercise without a board.

## 1. Flash QNX, preload Wi-Fi and set up SSH

> ### Learning outcomes
>
> - [Preload Wi-Fi on the microSD card](#preload-wi-fi-on-the-microsd-card) before the first boot.
> - Boot the Raspberry Pi 5 in PiDog from a QNX microSD card.
> - [Sign in as qnxuser](#first-ssh-login) from your workstation and find PiDog’s network address.
> - [Save the SSH name `pidog-qnx`](#ssh-alias) for later commands and file transfers.
> - Locate the boot image in the memory map that startup gives QNX.

### Step 1. Install the QNX tools and unpack the Pi 5 image

<!-- video:flash -->

Follow the QNX Everywhere videos to get a QNX Everywhere license and setup the QNX SDP on your workstation:

- [Get a license](https://youtu.be/iX4iWnKJRaA)
- [Install SDP 8 on the workstation](https://youtu.be/JJ8kQssB6TU)
- [Flash and boot the Raspberry Pi 5 Quick Start image](https://youtu.be/zrk8L-q_fCU)

Activate a QNX Everywhere license through myQNX and install the QNX Software Center on your workstation.

In Software Center, install **QNX SDP 8.0** (`com.qnx.qnx800`) and the **Quick Start Target Image for Raspberry Pi 5** (`com.qnx.qnx800.quickstart.rpi5`). The Software Development Platform (SDP) provides the compiler and target headers. The Quick Start package provides the operating system image that the Pi will boot.

Open the SDP installation's `images` directory. If your package contains split archives, follow the included README. The package used on the bench put the parts under `images/rpi5`. Run the unpacker from that directory.

```git-bash tab=windows
sh ./unpack_rpi5_image.sh
```

```sh tab=linux
sh ./unpack_rpi5_image.sh
```

That package writes `rpi5/rpi5.img`. Check that you have the Pi 5 image.

### Step 2. Write and verify the microSD card

Insert the microSD card into your workstation and open **Raspberry Pi Imager**. **Writing erases the selected drive.** Back up anything you need and check the card’s name and capacity before you write. Skip OS customisation if prompted. You’ll set up Wi-Fi on the card in step 3.

<div class="imager-guide">
<figure class="setup-shot">
<figcaption><span>Select <strong>Raspberry Pi 5</strong>, then <strong>Next</strong>.</span></figcaption>
<img src="../production/media/imager-device.png" width="866" height="612" alt="Raspberry Pi 5 highlighted in the Device list.">
</figure>
<figure class="setup-shot">
<figcaption><span>Scroll to the bottom of <strong>OS</strong> and choose <strong>Use custom</strong>.</span></figcaption>
<img src="../production/media/imager-use-custom.png" width="862" height="610" alt="Use custom appears below Erase in the operating system list.">
</figure>
<figure class="setup-shot">
<figcaption><span>Open the unpacked <strong>rpi5.img</strong> file.</span></figcaption>
<img src="../production/media/imager-qnx-image.png" width="907" height="616" alt="The Windows file picker shows rpi5 selected under qnx800, images, rpi5, rpi5.">
</figure>
<figure class="setup-shot">
<figcaption><span>Choose your <strong>microSD card</strong>, then <strong>Next</strong>.</span></figcaption>
<img src="../production/media/imager-storage.png" width="862" height="607" alt="Storage shows a 127.9 GB SDXC card in this example. Exclude system drives is checked.">
</figure>
<figure class="setup-shot">
<figcaption><span>Check the device, image and card. Select <strong>Write</strong>.</span></figcaption>
<img src="../production/media/imager-write.png" width="857" height="610" alt="The Write image summary lists Raspberry Pi 5, rpi5.img and the selected SDXC card.">
</figure>
<figure class="setup-shot">
<figcaption><span>After verification, select <strong>Finish</strong> on the <strong>Write complete!</strong> screen.</span></figcaption>
<img src="../production/media/imager-complete.png" width="862" height="607" alt="Imager reports that it ejected the card automatically.">
</figure>
</div>

- For **Wi-Fi**, keep the card at your workstation. If Imager ejected it, remove it and reinsert it before continuing.
- For **Ethernet**, skip to step 4.

<h3 id="preload-wi-fi-on-the-microsd-card">Step 3. Preload Wi-Fi on the microSD card</h3>

Open the card’s **FAT32 boot partition** in File Explorer or your Linux file manager. Look for `qnx_sdp.ifs` at the top level. If Windows offers to format another partition, cancel.

<figure class="setup-shot">
<figcaption><span>Open <strong>wpa_supplicant.conf</strong> in a plain-text editor.</span></figcaption>
<img src="../production/media/wifi-boot-partition.png" width="917" height="637" alt="File Explorer highlights wpa_supplicant.conf between qnx_sdp.ifs and wpa_supplicant.conf.verbose.">
</figure>

If the file is missing, create it beside `qnx_sdp.ifs`. In Windows Notepad, choose **Save as type → All files** to avoid adding `.txt`. The separate `wpa_supplicant.conf.verbose` file describes the available settings.[^1]

For **WPA2-Personal**, find the `network={...}` block. Keep the quotes and replace just the two placeholders. The line numbers below match the screenshot.

- **Line 9** — Replace `YOUR_NETWORK_SSID` with your exact Wi-Fi network name, including capital letters.
- **Line 11** — Replace `YOUR_PASSWORD` with the Wi-Fi password.

<figure class="setup-shot">
<figcaption><span>Edit <strong>ssid</strong> and <strong>psk</strong> in the same network block.</span></figcaption>
<img src="../production/media/wifi-config.png" width="877" height="312" alt="The editor shows wpa_supplicant.conf with the SSID on line 9, key_mgmt=WPA-PSK on line 10 and the password on line 11.">
</figure>

<details class="wifi-note">
<summary>Which settings should I leave unchanged?</summary>
<figure class="setup-shot">
<figcaption><span>Keep the settings above <strong>network={...}</strong> and leave <strong>key_mgmt=WPA-PSK</strong> in place.</span></figcaption>
<img src="../production/media/wifi-network-block.png" width="737" height="287" alt="The example file starts with ctrl_interface, eapol_version, ap_scan and fast_reauth before the network block.">
</figure>
</details>

If your file has no sample block, copy this one into the file and replace both placeholders.

```wpa_supplicant.conf
network={
    ssid="YOUR_NETWORK_SSID"
    key_mgmt=WPA-PSK
    psk="YOUR_PASSWORD"
}
```

Save `wpa_supplicant.conf` on the card. It contains your password in plain text, so keep it out of screenshots and Git. The separate [`network` file](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/cti/boot.html) controls settings such as the hostname.

<h3 id="first-ssh-login">Step 4. Boot PiDog and sign in over SSH as qnxuser</h3>

<!-- video:ssh -->

Safely eject the card. Insert it with PiDog powered off, connect Ethernet if you’re using it, then power on. Give QNX time to boot. Put your workstation on the same network. **You can do the rest from your workstation.** Secure Shell (SSH) lets you type commands on your computer and run them on PiDog.

Open **PowerShell** on Windows or a terminal on Linux. Choose **one** of the two login methods below. On a [fresh Quick Start image](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/interacting-with-the-system.html), the username and initial password are both `qnxuser`. On a configured board, use your existing password or key.

**One new board** — If this is the only Pi on the network and you haven’t used this name for another board, connect by hostname.

```sh
ssh -o MACs=hmac-sha2-256 qnxuser@qnxpi.local
```

**Two robots or hostname not found** — Both images can advertise `qnxpi.local`. If another Pi has used that name, connect by IP instead. Find PiDog in your router’s connected devices or DHCP leases. Power up one robot at a time to identify it. Run the block below and enter its numeric IPv4 address when prompted. If Wi-Fi hasn’t connected, check the filename and credentials in step 3 or use the Ethernet lease.

```powershell tab=windows
$boardIP = Read-Host 'PiDog IPv4 address'
ssh -o MACs=hmac-sha2-256 "qnxuser@$boardIP"
```

```sh tab=linux
read -rp 'PiDog IPv4 address: ' board_ip
ssh -o MACs=hmac-sha2-256 "qnxuser@$board_ip"
```

At the first connection, verify the host key fingerprint for this Pi before typing `yes`. Stop if SSH warns that the host key changed unexpectedly. If prompted for a password, type it and press Enter. It won’t appear as you type.

**Checkpoint** A prompt like `qnxuser@qnxpi:~$` means you’re in a QNX shell on PiDog. Keep that window open for step 5.

<h3 id="check-qnx-connection">Step 5. Change the initial password and check the connection</h3>

**Inside the SSH session** — If the account still uses its initial password, change it now. Skip this command if you’ve already changed it.

```sh
passwd
```

Confirm the operating system and account, then check the interface you used.

```sh
uname -a
id
```

**Wi-Fi**

```sh
ifconfig bcm0
```

**Ethernet**

```sh
ifconfig cgem0
```

**Checkpoint** Look for `QNX`, `RaspberryPi5` and `qnxuser`. Write down the IPv4 address beside `inet` on the connected interface. Keep the `ether` value for the two-robot check in step 9. If you see only `inet6` or no carrier, check the connection before continuing.

Return to **your workstation prompt** before editing the SSH configuration.

```sh
exit
```

<h3 id="ssh-alias">Step 6. Save PiDog as pidog-qnx on your workstation</h3>

Open the OpenSSH client configuration on your computer. The name `pidog-qnx` lets both `ssh` and `scp` reuse this board’s address, username and connection settings.

```powershell tab=windows
$sshDir = Join-Path $HOME '.ssh'
New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
$config = Join-Path $sshDir 'config'
if (-not (Test-Path -LiteralPath $config)) { New-Item -ItemType File -Path $config | Out-Null }
notepad.exe $config
```

```sh tab=linux
mkdir -p ~/.ssh
chmod 700 ~/.ssh
vi ~/.ssh/config
```

Add the following block above any `Host *` defaults. Replace `PIDOG_IP` with the `inet` address from step 5. If the entry already exists, update it in place. Preserve the other entries and save the file as `config` with no `.txt` extension.

```sshconfig
Host pidog-qnx
    HostName PIDOG_IP
    User qnxuser
    MACs hmac-sha2-256
```

**On your workstation** — Test the saved name. The numeric address may prompt you to verify the same board’s fingerprint again. Use your new password if prompted.

```sh
ssh pidog-qnx "uname -srm"
```

**Checkpoint** Expect a line such as `QNX 8.0.0 RaspberryPi5` followed by your workstation prompt. A command after the SSH name runs once on PiDog and exits. Running `ssh pidog-qnx` alone opens an interactive QNX shell. If the router changes the lease, update `HostName` in this file.

<h3 id="ssh-keys">Step 7. Set up SSH keys for Patrol and unattended commands</h3>

For the first C++ program you can keep using a password and skip to step 8. **PiDog + PiCar Patrol** needs a login without a password prompt. From the workstation, try this first.

```sh
ssh -o BatchMode=yes pidog-qnx "pidin info"
```

If you see processor and memory information, key access already works. Skip to step 8. If you get `Permission denied` and step 6 worked, use your existing SSH key or create one on the workstation. The example uses the default Ed25519 key. Keep the private key on this computer.

**Only if you need a new key**, run this command. Accept the default file location, choose a passphrase and never overwrite an existing key. If you already use a different key, use its public `.pub` file in the next block.

```sh
ssh-keygen -t ed25519
```

**Install the public key once** on PiDog. Enter the board password if asked. This appends the public key to the account’s existing list.

```powershell tab=windows
Get-Content -LiteralPath "$HOME\.ssh\id_ed25519.pub" -ErrorAction Stop | ssh -T pidog-qnx "umask 077; mkdir -p .ssh && chmod 700 .ssh && tr -d '\r' >> .ssh/authorized_keys && chmod 600 .ssh/authorized_keys"
```

```sh tab=linux
ssh -T pidog-qnx 'umask 077; mkdir -p .ssh && chmod 700 .ssh && cat >> .ssh/authorized_keys && chmod 600 .ssh/authorized_keys' < ~/.ssh/id_ed25519.pub
```

If the key has a passphrase, load it into your workstation’s SSH agent with `ssh-add`. See [Microsoft’s OpenSSH key guide](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement) for the Windows agent setup. Repeat the `BatchMode=yes` check above before using Patrol. For two robots, install the same public key on each account separately.

### Step 8. Locate the QNX boot image in memory

<!-- video:boot -->

The Pi firmware reads the boot partition on the card. QNX then runs startup code written for this board. It records such details as available memory and timer hardware in a **system page** that it hands to `procnto`. That program contains the microkernel, which schedules work, and the process manager, which starts programs. The boot script can now launch services such as the GPIO, I²C and SPI drivers that the peripheral lessons use.[^2]

On a PC, startup is often reached from the BIOS or a small initial program loader. On this Pi, the board firmware is that earlier step.

![Boot sequence on the Raspberry Pi 5 Quick Start image. Pi firmware reads the card, QNX startup fills the system page, procnto starts the microkernel and process manager, the boot script launches drivers, and your program runs later from writable storage.](../production/diagrams/pidog-qnx-boot.svg)

**On your workstation** — Use the saved name to inspect the boot image and mounted filesystems. The quoted commands run together on PiDog.

```sh
ssh pidog-qnx "pidin syspage=asinfo | grep imagefs; ls /proc/boot; df"
```

The first command asks QNX’s inspection tool, `pidin`, for the system page’s address-space information. Look for the memory range labeled `imagefs`. The second command lists files from that image. `df` shows the separately mounted writable partitions. On the bench PiDog, `/` was the image filesystem and the home directory was on `/data`.[^3][^4]

**Checkpoint** Identify the `imagefs` entry and the mount containing your home directory. You can now inspect the running system without a keyboard attached to the Pi.

### Step 9. Check for duplicate Wi-Fi addresses on two robots

If you have one robot or use Ethernet, continue to chapter 2. For two Wi-Fi robots, complete steps 4–6 on each board in its own codelab first. From the workstation, compare the two `ether` lines. You can also compare the values you recorded in step 5 if only one board stays connected at a time.

```sh
ssh picar-qnx "ifconfig bcm0"
ssh pidog-qnx "ifconfig bcm0"
```

**Different values** — Leave the firmware settings alone. You’re ready for chapter 2.

**Identical values** — Some Raspberry Pi 5 Quick Start images share a Wi-Fi MAC address. QNX tracks this as QNXE-2016 in the September 16, 2026 release notes for image package 0.5.0 and SDP 8.0.5.[^5] The access point can drop one robot when the other joins, even with different IPs. The `MACs` option in your SSH configuration is unrelated to the interface’s `ether` address.

#### Correct a confirmed duplicate

Work on **one robot at a time** over Ethernet. Find the wired lease in the router, temporarily update that robot’s `HostName` in step 6 and verify the connection. The commands below are for PiDog.

```sh
ssh pidog-qnx
```

**Inside the SSH session** — Check the current value and save the original file. Stop if the backup fails.

```sh
wifi_cfg='/etc/wifi/firmware/brcmfmac43455-sdio.raspberrypi,5-model-b.txt'
grep '^macaddr=' "$wifi_cfg"
test -f "$HOME/wifi-nvram.original" || cp "$wifi_cfg" "$HOME/wifi-nvram.original"
```

Reserve a unique, locally administered unicast address for each affected board. Examples are `02:00:00:00:10:01` for PiCar and `02:00:00:00:10:02` for PiDog. Check that the addresses are unused on your LAN. Edit just the `macaddr=` line, save and quit.

```sh
sudo vim "$wifi_cfg"
```

Reboot the idle robot. This closes the SSH session.

```sh
sudo shutdown -S reboot
```

**Back on your workstation** — After startup, use the wired connection to check the new Wi-Fi `ether` and `inet` values.

```sh
ssh pidog-qnx "ifconfig bcm0"
```

Update `HostName` with the new Wi-Fi IPv4 address. Disconnect the Ethernet cable and repeat the two SSH checks at the top of this step. Confirm both boards respond with distinct Wi-Fi addresses.

#### Restore the backup if needed

Only to undo this change, reconnect over Ethernet and point `pidog-qnx` back to the wired address. Run this from the workstation. It restores the backup on PiDog and reboots it. Recheck its lease before restoring the Wi-Fi alias.

```sh
ssh -t pidog-qnx "sudo cp ~/wifi-nvram.original /etc/wifi/firmware/brcmfmac43455-sdio.raspberrypi,5-model-b.txt && sudo shutdown -S reboot"
```

[^1]: [Installing the QNX Quick Start Target Image](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/install.html)
[^2]: [QNX startup tasks](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/startup/startup_tasks.html)
[^3]: [QNX pidin](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/p/pidin.html)
[^4]: [Pi Quick Start filesystem layout](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/qnxos_on_rpi.html)
[^5]: [QNX Everywhere release notes](https://qnx.com/developers/docs/qnxeverywhere/rel_notes.html)

## 2. Build and deploy your first C++ executable

> ### Learning outcomes
>
> - Build a C++ program on your workstation for the Raspberry Pi.
> - Copy the program to PiDog, run it, and verify from its output that it ran on QNX.
> - Record which device groups your account belongs to.

### Step 1. Open the PiDog source on your workstation

<!-- video:hello -->

This chapter uses the [`pidog-qnx` SSH name](#ssh-alias) from chapter 1 for both file transfers and remote commands. If you skipped setup, [sign in as qnxuser](#first-ssh-login) and verify the alias before building.[^1]

**On the workstation** Clone the [PiDog QNX repository](https://github.com/JeffinWithYa/qnx-pidog-port), or open the source directory from the archive on the overview.

```sh
git clone https://github.com/JeffinWithYa/qnx-pidog-port.git
cd qnx-pidog-port
```

### Step 2. Build the Arm executable and copy it to PiDog

**On Windows**, if your prompt starts with `PS`, type `cmd.exe` and press Enter **before pasting the build commands**. Wait for the prompt to change from `PS C:\...\qnx-pidog-port>` to `C:\...\qnx-pidog-port>`. The `call` command loads the QNX tools into that Command Prompt. Keep it open for chapter 3.

From the repository root, activate the SDP and compile `hello-pidog`. Adjust the SDP path if you installed it elsewhere.

**Source** [`lab/hello_qnx.cpp`](../lab/hello_qnx.cpp). QNX supplies the environment script with the installed SDP.[^2]

```bat tab=windows
call "%USERPROFILE%\qnx800\qnxsdp-env.bat"
q++ -Vgcc_ntoaarch64le -std=c++17 lab/hello_qnx.cpp -o hello-pidog
```

```sh tab=linux
source ~/qnx800/qnxsdp-env.sh
q++ -Vgcc_ntoaarch64le -std=c++17 lab/hello_qnx.cpp -o hello-pidog
```

After the build succeeds, copy the executable to PiDog. If `call` or `q++` fails, fix that error first. The compiler creates the `hello-pidog` file that `scp` needs.

```sh
ssh pidog-qnx "mkdir -p pidog-lab"
scp -O hello-pidog pidog-qnx:pidog-lab/
```

### Step 3. Run the executable and verify the QNX target

**On your workstation** Run the executable on PiDog with one SSH command.

```sh
ssh pidog-qnx "cd ~/pidog-lab && chmod u+x hello-pidog && ./hello-pidog && id"
```

```cpp lab/hello_qnx.cpp
utsname target{};
if (uname(&target) == -1) {
    std::cerr << "uname failed\n";
    return 1;
}
```

The C++ program asks the running kernel for its identity. `q++ -Vgcc_ntoaarch64le` selected the target compiler, headers and libraries on your workstation, so the program runs on the Pi’s 64-bit Arm processor under QNX’s rules for loading and linking programs.[^3] The executable on the bench prints `QNX 8.0.0 RaspberryPi5`. `target.machine` reports the board identifier on this image. An executable-format error is a reason to check the selected ABI. A permission error is a reason to check the execute bit.

**Checkpoint** Save the C++ output and the groups reported by `id`. On the bench user, `gpio`, `spi`, `i2c` and `sensor` gave access to separate resource managers.

#### Optional IDE setup

You can also build and debug from an IDE. The QNX Toolkit for Visual Studio Code is the SDP 8 extension for editing, building, running, and debugging a program on the Pi. Watch the toolkit video for a Hello World session, then use the guide and the Marketplace page to install the extension.[^4][^5][^6] QNX Momentics is the other development environment. If you use either IDE to inspect the target, its target agent, `qconn`, provides debugging and system information. It plays a different role from the SSH server used here.[^7]

[^1]: [QNX console and SSH instructions](https://qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/interacting-with-the-system.html)
[^2]: [QNX environment setup](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/devel_OS_version.html)
[^3]: [QNX compiler driver](https://qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qcc.html)
[^4]: [How to build, run, and debug QNX apps in VS Code](https://youtu.be/MKWECQRyKpE)
[^5]: [QNX Toolkit for VS Code](https://www.qnx.com/developers/docs/qnxtoolkit/)
[^6]: [QNX Toolkit on the Visual Studio Marketplace](https://marketplace.visualstudio.com/items?itemName=qnx.qnx-vscode)
[^7]: [QNX target agent](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/q/qconn.html)

## 3. Deploy and verify with the simulator

> ### Learning outcomes
>
> - Deploy the PiDog QNX port and compare simulated and live battery readings with the dog stationary.
> - Identify the QNX services that connect the program to the Robot HAT, the Pi’s pins and the sound-direction board.
> - Use the SEND and REPLY thread states to tell which part of a request is still waiting.

### Step 1. Build and copy the C++ controller

<!-- video:deploy -->

**On the workstation** Start at the repository root in the SDP shell from chapter 2. If you’re connected to PiDog, type `exit` first. The [Makefile](../Makefile) uses `qcc` for the C transport and `q++` for the C++17 controller. Both target the same AArch64 QNX ABI.

```bat tab=windows
make native
ssh pidog-qnx "mkdir -p pidog-lab/pidog-qnx"
scp -O build/pidog-native pidog-qnx:pidog-lab/pidog-qnx/
```

```sh tab=linux
make native
ssh pidog-qnx "mkdir -p pidog-lab/pidog-qnx"
scp -O build/pidog-native pidog-qnx:pidog-lab/pidog-qnx/
```

The controller links the device transport directly. This one executable covers the sensor probes, LED animation, gait and obstacle stop. `Board` supplies a common interface for simulated and physical I/O.[^1] The motion code implements the kit’s forward trajectory in C++.[^2] Chapter 15 introduces the extra files for model integration.

### Step 2. Compare the simulated and live battery readings

From the workstation, reconnect with `ssh pidog-qnx`. Run the simulated and hardware probes with the dog stationary.

**Source** [`pidog-native` command-line program](../native/dog_lab.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
chmod u+x pidog-native
./pidog-native battery
./pidog-native --hardware battery
./pidog-native --hardware doctor
```

The first battery command uses a built-in test reading and ends with `battery=3*2.5788=7.736 V`. The second opens the real HAT. A working target can report a slightly different voltage every time. Chapter 6 explains each printed line. `doctor` reads the Robot HAT, battery, IMU identity, light-board register and both touch inputs with the servos idle. The bench PiDog reported Robot HAT `0x15` and IMU ID `0x61`. If a hardware request fails, use the table in Step 5 before changing wiring or code.[^10]

### Step 3. Match each device to its QNX resource manager

The Robot HAT is the add-on board that reaches PiDog’s sensors and the twelve leg, head and tail servos. It talks to the Pi over **I²C** (Inter-Integrated Circuit), a two-wire bus. The head touch pads, ultrasonic trigger and echo, and the sound board’s ready line are **GPIO** (general-purpose input/output) pins. The sound-direction board sends its bearing over **SPI**.

A QNX **resource manager** is an ordinary program that behaves like part of the operating system. It registers a name in the pathname space, which the process manager maintains, and then serves POSIX calls such as `open()` and `devctl()` on that name. The manager can front real hardware, which is what the I²C, GPIO and SPI services do, or it can be a software service with no pins behind it. The dog program and each manager are separate processes, each with its own memory. The microkernel carries each request and reply between them. The process manager resolves `open()` to the longest matching name, so `/dev/i2c1` reaches the I²C manager rather than a manager registered only at `/dev`.

Running `./pidog-native` is the step before any of those calls. The shell asks `procnto` for a new process. The process manager reads the ELF, builds that process’s address space, and starts a thread. That thread is the controller. Its device calls leave the process as messages.

![How pidog-native executes on QNX. The workstation builds an ELF, scp copies it to the Pi, procnto loads it as a process, and the process messages the I²C and GPIO resource managers.](../production/diagrams/pidog-qnx-program-execution.svg)

On PiDog, check the account, the device paths and the running managers. The sound-direction lesson uses controller 0 chip-select 0, which is `/dev/io-spi/spi0/dev0` on this image.

```sh
id
ls -l /dev/i2c1 /dev/gpio/msg /dev/io-spi/spi0/dev0 /dev/sensor
sudo pidin ar | grep -E 'i2c|rpi_gpio|spi|io-snd|sensor'
```

### Step 4. Trace a battery request through the I²C manager

**Read the C++ source on your workstation.** There’s nothing to enter at the SSH prompt for this step. When you ran `./pidog-native --hardware battery` in step 2, the controller executed these lines inside `QnxBoard::i2c()` in [`native/dog_qnx.cpp`](../native/dog_qnx.cpp).

```cpp native/dog_qnx.cpp
bound_transfer();
check(pidog_i2c_speed(fd, 100'000), "DCMD_I2C_SET_BUS_SPEED");
```

`bound_transfer()` requests a 20 ms timeout for the next message exchange. `pidog_i2c_speed()` asks the I²C manager to set the bus clock to 100 kHz. The apostrophe in `100'000` separates digits in C++. `check()` reports an error if the request fails.

In [`native/transport.c`](../native/transport.c), find the `devctl()` call inside `pidog_i2c_speed()`. Then return to `battery_adc()` in the C++ file and locate the two reads that fetch the high and low bytes of the battery measurement.

Follow one battery request across the process boundary. First, `open("/dev/i2c1", O_RDWR)` resolves the name and asks the manager to open it for reading and writing. The returned **file descriptor** is a number the controller keeps for that connection. Next, `devctl()` sends a device-control message on the connection. The manager receives the message, carries out the bus transfer and replies. Only the payload specified for the HAT goes out on the wires. On Linux the comparable device is `/dev/i2c-N`, where the request goes through the kernel’s I²C driver.[^3][^4][^5]

![I²C access on QNX and Linux. On QNX the PiDog controller and the I²C resource manager are separate user processes, and the microkernel carries the request and reply. On Linux the application enters the kernel through ioctl.](../production/diagrams/pidog-i2c-qnx-linux.svg)

### Step 5. Diagnose a slow or failed device request

If the call is slow, ask **who is waiting for whom?** A controller thread shown as `SEND` is waiting for a server thread to accept its request. In `REPLY`, the server has accepted the request and the controller is waiting for the result. If the server was already waiting, the controller can go straight to `REPLY`. QNX can temporarily give a serving thread the caller’s scheduling priority so it can finish work the caller depends on. The bus still takes time to transfer the bytes.[^6][^7]

`bound_transfer()` calls `TimerTimeout()` just before the operation. It asks QNX to interrupt a send or reply wait after 20 milliseconds. If a server has already accepted the message and requested control of unblocking, the kernel notifies that server to finish the request. A timeout therefore cannot promise when the servo hardware will respond. On an error, the GPIO path checks `errno` when `MsgSend()` returns −1.[^8][^9]

| What you observe | Next experiment |
| --- | --- |
| No device node | Inspect the image configuration and `pidin ar` for the server. |
| The node exists and `open()` fails with `EACCES` | Compare `ls -l` with the current user's `id` output. |
| The file opens and the I²C request fails | Check slave address, cabling and HAT power. Record the status returned by `devctl()`. |
| The IMU replies with an unexpected ID | Check the register and compare the reply to the chip's identity before decoding samples. |

**Checkpoint** Save both voltage readings and identify the line in the controller that chooses the backend. Set `PIDOG_I2C`, `PIDOG_GPIO` or `PIDOG_SPI` if a device node is not at the path above.

### Step 6. Try the simulator on the workstation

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

[^1]: [C++ board interface](../native/dog_lab.hpp)
[^2]: [Pinned SunFounder PiDog revision](https://github.com/sunfounder/pidog/tree/cee4bff0874641143c1dad101a40ba88897a4c20)
[^3]: [How QNX opens a resource](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.resmgr/topic/skeleton_ClientSide.html)
[^4]: [QNX I²C send](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.custom_bsp/topic/i2c/i2c_framework_DCMD_I2C_SEND.html)
[^5]: [Linux I²C device interface](https://docs.kernel.org/i2c/dev-interface.html)
[^6]: [QNX message states](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgsend.html)
[^7]: [Message-driven priority inheritance](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ipc_Priority_inheritance_messages.html)
[^8]: [Port’s timeout and GPIO send](../native/dog_qnx.cpp)
[^9]: [QNX kernel timeout rules](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)
[^10]: [C++ diagnostics](../native/dog_lab.cpp)

## 4. Read the head touch pads through GPIO

> ### Learning outcomes
>
> - Read PiDog’s two head touch pads through the QNX GPIO resource manager.
> - Explain why a touched pad reads as a low level.
> - Tell a quick tap from a slide using the interval between pad readings.

### Step 1. Locate the touch pads and run the simulated probe

<!-- video:touch -->

The two pads on top of PiDog’s head sense touch at the rear and front.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-touch.jpg" alt="Close-up of the Touch Switch V1.0 board on the back of PiDog's head. Two black touch pads sit on the white board, beside the ultrasonic module.">
<figcaption>Touch Switch V1.0, the rear and front pads</figcaption>
</figure>
</div>

Start in `~/pidog-lab/pidog-qnx` on the board. Run the simulated command first. In chapters 5 through 10, use the same directory and preview each reading or command before trying the hardware. Use one hardware program at a time when experimenting with a shared device.

**Sources** [`pidog-native` touch command](../native/dog_lab.cpp) · [QNX GPIO backend](../native/dog_qnx.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native touch
```

```text
rear=0 front=0
rear=1 front=0
rear=0 front=1
rear=0 front=0
```

The four simulated samples show neither pad, rear only, front only and neither pad again.

### Step 2. Check the rear pad on PiDog

Hold the rear pad while starting the hardware command, then release it. The program samples four times at 250 ms intervals. Look for `rear` to change from `1` to `0`.

```sh
./pidog-native --hardware touch
```

### Step 3. Trace a pressed pad through the QNX GPIO server

GPIO 27 and 22 use pull-ups, so an idle pad reads high. Touching a pad makes its controller pull the line low. The native probe converts that raw zero to a pressed pad.

```cpp native/dog_qnx.cpp
if (!used_[rear]) input(rear, 2); // BCM pull-up, both pads active low
if (!used_[front]) input(front, 2);
return {!gpio(read_level, rear), !gpio(read_level, front)};
```

Follow `gpio()` in the same file. It fills an `_IO_MSG` with the Pi GPIO server's manager ID, operation, BCM pin number and value. `MsgSend()` blocks for the reply from `/dev/gpio/msg`. The reply provides the pin level. Other QNX resource managers can define different message formats.[^1]

### Step 4. Compare a tap with a slide

Repeat the hardware probe while holding a pad for the entire sample window, then try a very quick tap. Four samples a second can miss a short tap, and four idle samples do not show that the line stayed high between them. Use the faster C++ probe to take 80 readings, 50 ms apart. Slide a finger from rear to front.

```sh
./pidog-native --hardware touch --gestures
```

Look for `L` on the rear pad and `R` on the front. When the second pad appears within 500 ms of the first, `touch()` prints `LS` for rear to front or `RS` for front to rear. Compare those events with the two raw inputs.[^2]

[^1]: [QNX Raspberry Pi GPIO samples](https://github.com/qnx/Raspberry-Pi-Hardware-Component-Samples/blob/main/common/rpi_gpio/rpi_gpio.c)
[^2]: [Gesture probe](../native/dog_lab.cpp)

## 5. Time an ultrasonic echo with QNX GPIO

> ### Learning outcomes
>
> - Trigger PiDog’s ultrasonic module and time its echo through the QNX GPIO server.
> - Convert an echo time into a distance.
> - Tell a missing echo from a transport error.

### Step 1. Identify the transducers and run the sonar simulation

<!-- video:sonar -->

The two round transducers on PiDog’s face send a short burst of sound and listen for its reflection. GPIO 4 sends the trigger pulse and GPIO 17 carries the echo.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-ultrasonic.jpg" alt="Close-up of the two round ultrasonic transducers side by side on the front of PiDog's head.">
<figcaption>Trigger and echo transducers on the face</figcaption>
</figure>
</div>

On PiDog, run the simulated probe from `~/pidog-lab/pidog-qnx`.

**Sources** [`pidog-native` sonar command](../native/dog_lab.cpp) · [Echo timing](../native/dog_qnx.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native sonar
```

Check for `42 cm` in the simulated output.

### Step 2. Measure the distance to a flat card

Stand a flat card 30 cm from the front transducers, then take a reading on PiDog.

```sh
./pidog-native --hardware sonar
```

Compare the result with the measured distance. On the bench, with an object close to the face, the hardware command printed `14.7099 cm`.

### Step 3. Convert echo time to centimeters

In `range_cm()`, the program first waits for idle, drives the trigger high for at least 10 µs, drives it low and waits for the rising and falling edges. A short busy wait keeps the trigger thread running during the requested pulse. QNX scheduling and GPIO server round trips still affect its duration.

```cpp native/dog_qnx.cpp
const auto rise = wait_echo(true);
const auto fall = rise ? wait_echo(false) : std::nullopt;
next_ping_ = Clock::now() + 60ms;
if (!rise || !fall) return std::nullopt;
return std::chrono::duration<double>(*fall - *rise).count() * 17'150;
```

`wait_echo()` gives each edge a 17 ms monotonic deadline. The coefficient converts round-trip seconds to one-way centimeters at approximately 343 m/s. Two milliseconds high gives about 34.3 cm. A missing edge propagates as an empty `std::optional` through to the gait decision in chapter 11. Use a logic analyzer to separate the electrical pulse from timestamps taken after two synchronous IPC replies.

### Step 4. Compare repeated readings and check for missing echoes

Repeat the hardware command to collect five readings with the card at 30 cm and five at 60 cm, then turn the transducers towards open space. A timeout prints `no echo`, while a transport error ends the command with the failed request, so the two lead to different diagnostic paths. Soft or angled surfaces can also return no echo.

For SunFounder’s optional I²C ranger at `0x57`, the module times the echo internally. Run `./pidog-native sonar --i2c` for its simulated reading.[^1]

[^1]: [Three-byte range conversion](../native/dog_devices.cpp)

## 6. Read the Robot HAT battery ADC

> ### Learning outcomes
>
> - Explain how PiDog turns two bytes from the Robot HAT into battery voltage.
> - Check the calculation using a simulated reading.
> - Measure the live voltage on QNX.

### Step 1. Trace the battery voltage to input A4

<!-- video:battery -->

The battery pack sits in PiDog’s body and powers the Pi and the twelve servos. It is two 18650 cells in series, nominally 7.4 V, on a 3-pin plug.[^1] Assembly fastens the pack under the body and covers it with the belly plate, so a photo of the finished dog shows the plate rather than the cells.[^2]

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-battery-plate.jpg" alt="Underside of PiDog, held in one hand. A flat metal plate covers the battery compartment between the four legs.">
<figcaption>The belly plate covers the battery pack</figcaption>
</figure>
</div>

The Robot HAT measures the pack through an input labeled **A4**. An **analog-to-digital converter (ADC)** turns the voltage at that input into a whole number called a **count**, from 0 to 4095. A divider presents one third of the pack voltage at that pin.[^3]

![From the pack to the printed voltage. Two 18650 cells in series feed a divider, input A4 sees one third of the pack, a 12-bit ADC returns a high byte and a low byte, and the program prints adc, pin, and battery.](../production/diagrams/pidog-battery-adc.svg)

### Step 2. Check the conversion with a simulated reading

On PiDog, run the battery command in simulation first. In this mode the program uses a built-in test reading of 3200 counts and prints each step of the conversion.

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

**Why are there two bytes?** The ADC makes one 12-bit measurement. A byte holds eight bits, so the HAT sends the upper four bits in the **high byte** and the remaining eight in the **low byte**. The `0x` prefix means hexadecimal. In decimal, `0x0c` is 12 and `0x80` is 128.

**Why multiply by 256 and then add?** The low byte has 256 possible values, from 0 to 255. At count 256, the low byte rolls back to 0 and the high byte becomes 1. So the high byte counts complete groups of 256, and the low byte counts the remainder. Put the two parts together to get `12 × 256 + 128 = 3,200` counts.

**Why divide by 4,095?** A 12-bit ADC has `2¹² = 4,096` possible readings. Counting starts at 0, so the highest reading is 4,095. Dividing `3,200 ÷ 4,095` gives about **78.1% of the ADC’s range**. This percentage tells you where the voltage falls on the measurement scale. It doesn’t tell you how much battery charge is left.

**Why multiply by 3.3 volts?** On this HAT, 0 counts represents 0 V and 4,095 counts represents 3.3 V. Multiply the fraction of the range by 3.3 V to get the voltage at A4. Here, `(3,200 ÷ 4,095) × 3.3 V ≈ 2.58 V`.

**Why multiply by 3 again?** The battery voltage exceeds A4’s 3.3 V range. A circuit called a **voltage divider** reduces the battery voltage to one third before it reaches A4. Multiplying by 3 undoes that reduction. The result is about `2.58 V × 3 = 7.74 V` at the battery.

### Step 3. Measure the battery with the servos idle

Pause other programs that use the HAT. With the dog lying still, run the same command with `--hardware`. The lines are the same shape, filled in from the bytes the HAT returns.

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

### Step 4. Trace the two battery bytes through QNX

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

The live check needs exclusive access to the HAT. If the battery program selects A4 and a second program selects another input before the two reads, every QNX request can succeed and the count can still describe the wrong input. A lock inside one program cannot prevent that. The programs need one owner of the HAT or coordination between processes.

[^1]: [PiDog 3-pin battery pack](https://docs.sunfounder.com/projects/pidog/en/latest/_shared/component/cpn_battery_3pin.html)
[^2]: [PiDog assembly drawings](https://raw.githubusercontent.com/sunfounder/sf-pdf/master/assembly_file/z0111v11-a0000966-pidog.pdf)
[^3]: [Robot HAT battery input and conversion](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/hardware_introduction.html#adc)
[^4]: [I²C message definitions](../native/transport.c)
[^5]: [QNX timeout states](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)

## 7. Read the SH3001 accelerometer and gyroscope

> ### Learning outcomes
>
> - Identify PiDog’s SH3001 IMU on the I²C bus by its chip ID.
> - Decode six signed little-endian axis readings from a 12-byte block.
> - Observe which axes change when PiDog tilts or turns.

### Step 1. Locate the IMU and read a simulated sample

<!-- video:gyro -->

The SH3001 inertial measurement unit (IMU) in PiDog’s body combines an accelerometer, which senses gravity and acceleration, with a gyroscope, which senses rotation rate. The agent in chapter 15 uses it to report the body’s pitch and roll.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-imu.jpg" alt="The 6-DOF IMU board mounted on PiDog's body, with axis labels, a lit red LED, and the Raspberry Pi 5 ports visible above it.">
<figcaption>6-DOF IMU board on the body. Its SH3001 answers at 0x36</figcaption>
</figure>
</div>

On PiDog, start in `~/pidog-lab/pidog-qnx` and record the simulated chip ID and six axis readings.

**Sources** [`pidog-native` imu command](../native/dog_lab.cpp) · [Register access](../native/dog_qnx.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native imu
```

```text
chip_id=0x61
accel=-16384,0,0 gyro=0,0,0
```

### Step 2. Verify the chip ID on the I²C bus

With PiDog lying still, run the hardware probe. Use `isendrecv` to check the identity register independently.

```sh
./pidog-native --hardware imu
isendrecv -n /dev/i2c1 -a 0x36 -l 1 0x0f
```

On the bench dog, the hardware command printed `accel=-23945,-1146,787 gyro=-44,-201,19`, and the QNX utility `isendrecv` printed `Data recvd: 61h`.

### Step 3. Decode a signed axis reading from two bytes

`imu_id()` reads register `0x0f` on device `0x36` and returns its byte. The caller, `imu()`, checks for `0x61`. `imu_sample()` selects register `0x00` and reads 12 bytes. In `pidog_i2c_read_register` the C transport packs the register and the QNX `i2c_sendrecv_t` header together. `DCMD_I2C_SENDRECV` asks the bus server to perform register selection and readback as one request.[^1] The standalone probe reads the sensor's current configuration. Use `./pidog-native --hardware imu --init` after a cold boot to configure both sensors at 500 Hz and select the ±2 g accelerometer range. Stop any other IMU users first.[^2]

```cpp native/dog_devices.cpp
int word = packet.at(2 * axis) | (packet.at(2 * axis + 1) << 8);
return word >= 0x8000 ? word - 0x10000 : word;
```

Consecutive byte pairs carry signed, little-endian raw counts for three acceleration and three angular-rate axes. In the simulated block the first pair is `00 c0`. The second byte is the high byte, so the word is `0xc000`, or 49,152. That is at least `0x8000`, so the function subtracts 65,536 and prints −16384. Physical units depend on the configured full-scale range.

### Step 4. Compare the readings as you tilt and turn PiDog

Support the stationary body with the servos idle, then gently change its angle and run `./pidog-native --hardware imu` again. One acceleration axis changes while tilted because gravity now points along a different part of the sensor. The gyro reports angular rate only while the body is turning, so sample during the movement. Chapter 14 exposes all six readings to a second process.

[^1]: [QNX bus request](../native/transport.c)
[^2]: [SH3001 initialization](../native/dog_devices.cpp)

## 8. Light the eleven chest LEDs over I²C

> ### Learning outcomes
>
> - Predict the I²C payload that sets all eleven chest LEDs to one color.
> - Follow a C++ light animation from its renderer to a QNX I²C block write.

### Step 1. Preview a cyan frame for all eleven LEDs

<!-- video:led -->

The light board on PiDog’s chest has eleven RGB LEDs driven by a controller at I²C address `0x74`. This first command only prints the bytes for a cyan frame. The LEDs stay off until you run the [hardware commands in step 3](#8-light-the-eleven-chest-leds-over-i²c-step-3).

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-leds.jpg" alt="Eleven square RGB LEDs in a row on the metal plate across PiDog's chest, between the front leg servos.">
<figcaption>Eleven chest LEDs, at I²C address 0x74</figcaption>
</figure>
</div>

In `~/pidog-lab/pidog-qnx` on PiDog, print the three color planes.

**Sources** [`pidog-native` lights preview](../native/dog_lab.cpp) · [LED driver](../native/dog_devices.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native lights
```

```text
address=0x74 page=0x00
wire=20 00 00 00 00 00 00 00 00 00 00 00 00 00
wire=30 00 00 60 60 60 60 60 60 60 60 60 60 60
wire=40 00 00 60 60 60 60 60 60 60 60 60 60 60
Preview only. To light the chest, run ./pidog-native --hardware lights cyan
```

### Step 2. Predict which bytes change for magenta

The first byte selects the color register. In `lights()`, `20` selects red, `30` green and `40` blue. Two zeros skip unused matrix columns. The next eleven values set the brightness of the eleven LEDs. The program prints in hexadecimal, so a brightness of 96 appears as `60`.

```cpp native/dog_lab.cpp
constexpr dog::Color cyan{0, 96, 96};
```

For magenta, `{96, 0, 96}`, the red and blue blocks carry `60` and the green block carries zeros.

### Step 3. Run both colors on the chest LEDs

On PiDog, stop any other program controlling the chest LEDs. Face the row of lights and run this command first. All eleven should hold **steady magenta for eight seconds**, then switch off. Press Ctrl+C to clear them early.

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native --hardware lights magenta
```

Next, run the cyan animation. It starts lit and fades down and back up four times over eight seconds.

```sh
./pidog-native --hardware lights cyan
```

**Checkpoint** Look for `Showing steady magenta` or `Showing pulsing cyan` in the terminal. If you see `Preview only`, include `--hardware` before `lights`. If the preview still shows eleven `20` values on each active color plane, [rebuild and copy the updated controller](#3-build-and-deploy-the-pidog-port-step-1). The previous demo ran for only two seconds at a lower brightness.

### Step 4. Follow an animation from the renderer to the I²C bus

The controller configures the LED matrix at `0x74` and selects page zero. Both the preview and the physical animation use `led_plane()`. Find the two zero bytes between the register and the first LED. Which array index changes the last LED?[^1]

```cpp native/dog_devices.cpp
Plane packet{};
packet[0] = 0x20 + 0x10 * plane;
// Two empty matrix columns precede the eleven brightness values.
std::fill(packet.begin() + 3, packet.end(), color.at(plane));
return packet;
```

During initialization the driver clears both frame pages, wakes the chip and enables the LED channels. For magenta it writes a single steady frame. For cyan it uses a cosine to update the brightness every 50 ms. After eight seconds, `show_color(board, {})` writes zero to all three planes. Repeat the preview with `./pidog-native lights magenta` to compare the packets.

[^1]: [LED initialization and I²C frame writes](../native/dog_devices.cpp)

## 9. Locate a sound through GPIO and SPI

> ### Learning outcomes
>
> - Wait for the sound-direction board’s ready signal on GPIO and read its bearing over SPI.
> - Convert the module’s raw angle to a bearing in PiDog’s body frame.

### Step 1. Locate the sound module and check the simulated bearing

<!-- video:direction -->

The sound-direction board has three microphones and a TR16F064B that reports where a loud sound came from, in steps of 20 degrees.[^1] SunFounder's assembly mounts that board on the body plate and fastens the Raspberry Pi on top of it, so the Pi and the Robot HAT hide the module once the dog is built.[^2] It signals a new event on a GPIO line and sends the angle over SPI.

![The sound module has three microphones and sits on the body plate under the Raspberry Pi. Zero degrees is ahead of the dog, 90 is to its right, and the bearing comes from six SPI bytes after BUSY on GPIO 6 goes low.](../production/diagrams/pidog-sound-direction.svg)

On PiDog, run the simulated command in `~/pidog-lab/pidog-qnx`.

**Sources** [`pidog-native` ears command](../native/dog_lab.cpp) · [SPI and GPIO backend](../native/dog_qnx.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native ears
```

Check for `raw=150 bearing=10 degrees`.

### Step 2. Capture a sound event on PiDog

Start the hardware command and clap beside the stationary dog during its two-second listening window.

```sh
./pidog-native --hardware ears
```

On the bench, one hardware run printed `raw=91 bearing=69 degrees`.

### Step 3. Convert the SPI packet to a bearing

The direction board asserts its active-low ready line on GPIO 6. The native backend requests an 8-bit MSB-first transfer at 10 MHz on `/dev/io-spi/spi0/dev0`, then clocks six bytes over chip-select 0. `DCMD_SPI_DATA_XCHNG` carries the byte count and the buffer in one transfer. The code re-arms the ready line for the next event.[^3][^4]

```cpp native/dog_lab.cpp
const int raw = (*packet)[4] | ((*packet)[5] << 8);
if (raw >= 360) throw std::runtime_error("invalid SPI bearing");
std::cout << "raw=" << raw << " bearing=" << (520 - raw) % 360 << " degrees\n";
```

For `00 00 00 00 96 00` the raw bearing is 150° and the body-frame bearing is 10°. MSB-first on the wire describes individual bits in a byte. The module sends the low byte of the angle first. An idle ready line gives `no sound event`.

### Step 4. Compare sounds on PiDog’s left and right

Repeat with the same sound on either side and note the spread. If the probe always reports `no sound event`, check ready-line activity before changing the angle formula. The agent’s `listen_for_sound` tool in chapter 15 reads the same board through the upstream library and reports left, right, ahead or behind.

[^1]: [Sound direction sensor](https://docs.sunfounder.com/projects/pidog/en/latest/hardware/cpn_sound_direction.html)
[^2]: [PiDog assembly drawings](https://raw.githubusercontent.com/sunfounder/sf-pdf/master/assembly_file/z0111v11-a0000966-pidog.pdf)
[^3]: [SPI wrapper](../native/transport.c)
[^4]: [QNX full-duplex SPI exchange](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.devctl/topic/spi/dcmd_spi_data_xchng.html)

## 10. Follow a servo command from angle to pulse

> ### Learning outcomes
>
> - Convert a servo angle into a pulse width, timer ticks and the bytes sent to the Robot HAT.
> - Map PiDog’s twelve servos to their PWM channels.
> - Explain how saved calibration offsets change each pulse.
> - Send three wags to PiDog’s tail and check its return to center.

### Step 1. Preview the tail servo signal at zero degrees

<!-- video:pwm -->

A servo drives each hip and knee, and three more aim the head. The tail is the twelfth.

<div class="photo-pair">
<figure>
<img src="../production/media/pidog-side.jpg" alt="Side view of PiDog. Servos are mounted along the legs, the ultrasonic module is on the head, and the Robot HAT is visible inside the body.">
<figcaption>A servo at the hip and knee of each leg</figcaption>
</figure>
</div>

In the browser codelab, set **Target angle** to 0°. If you are reading the Markdown, use the `angle=0` row in Step 2. The tail uses P9, so the preview should show `29 01 33`. The HAT generates the 50 Hz electrical waveform once its timer is programmed. C++ computes a new width when the desired angle changes.

<!-- codelab:pwm -->

### Step 2. Compare the preview with the C++ output

In your **PiDog SSH session**, run both lines together. The first enters the controller folder. The `./` in the second line tells the shell to look there for `pidog-native`. Compare the zero-degree row with the slider, then try −45° and +45°.

**Source** [`pidog-native` pwm command](../native/dog_lab.cpp)

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native pwm
```

```text
timer_period=0x0fff prescaler=0x015f
angle=-45 ticks=204 wire=29 00 cc
angle=0 ticks=307 wire=29 01 33
angle=45 ticks=409 wire=29 01 99
```

### Step 3. Compute the pulse width and timer ticks

```cpp native/dog_motion.cpp
const double pulse_us = 500.0 + (angle + 90) * 2000.0 / 180;
return static_cast<int>(pulse_us * period / 20000.0);
```

At 0°, 1500 µs of a 20,000 µs period gives 307 ticks on the 4095-count scale. The channel register is `0x20 + 9` and the width is big-endian, so 307 becomes `01 33`. At +45°, 2000 µs gives 409 ticks, or `01 99`. Timer group 2 also serves P8, P10 and P11, so changing its prescaler affects several outputs. The preview computes wire bytes without energizing a servo.[^1]

### Step 4. Map the twelve servos to PWM channels

| Group | PWM channels in the motion runtime | What to trace |
| --- | --- | --- |
| Four legs | P2, P3, P7, P8, P0, P1, P10, P11 | Eight hip and knee angles in each gait frame |
| Head | P4, P6, P5 | Yaw, roll and pitch with a 45° pitch offset |
| Tail | P9 | One angle and its calibration offset |

A head yaw move on P4 would use register `0x20 + 4`, which is `0x24`, with the same width bytes for the same calibrated angle.

### Step 5. See how an offset changes a servo command

**You can finish Servo PWM without a calibration file.** A servo arm can sit a few degrees off center after assembly. If a joint needs a +2° correction, the controller sends 32° for a 30° target. A zero offset sends the original 30°.[^2]

```cpp native/dog_motion.cpp
const double target = angles[i - first];
dwell = std::max(dwell, std::abs(target - previous_[i]) / dps);
write_word(board_, address_, 0x20 + channels[i], pulse_ticks(target + offsets_[i]));
previous_[i] = target;
```

For each joint, `move()` adds the saved offset and `pulse_ticks()` clamps the result to ±90°. The largest travel time in each group sets a lower bound on its software dwell. The HAT keeps generating a 50 Hz pulse between writes. A finished dwell tells you when the program advances. Measuring the joint position requires feedback.

**When do I need `pidog.conf`?** For the tail wag below, continue to step 6 if the tail is aligned with the default settings. The [Python demo in chapter 15](#15-run-a-local-llm-on-pidog-step-6) also works with verified default alignment. The C++ walks on real hardware in chapters 11 and 17 require all 12 saved offsets.

<details class="setup-note">
<summary>Check or set up offsets for physical motion</summary>

**Check first.** In a PiDog SSH session, run this read-only check. It prints the eight leg, three head and one tail offsets from `~/.config/pidog/pidog.conf` without moving the servos. If they match this dog’s measurements, you’re done.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native calibration
```

If you need to restore or measure offsets, choose **one** option and repeat the check.

**Restore a backup.** Only use a file saved from this dog. Run this block on your **workstation** in the folder containing `pidog.conf`. In PowerShell, `Test-Path .\pidog.conf` should print `True`. Copying the file replaces any existing copy on PiDog.

```sh
ssh pidog-qnx "mkdir -p .config/pidog"
scp -O pidog.conf pidog-qnx:.config/pidog/
```

**Measure the offsets on QNX.** If you have no backup, use the kit’s ruler and [SunFounder’s alignment photos](https://docs.sunfounder.com/projects/pidog/en/latest/python/py_0_calibrate.html). The utility comes with the [chapter 15, step 1](#15-run-a-local-llm-on-pidog-step-1) bundle. You can skip the model download.

1. **The servos can move at startup.** Stop other HAT programs, place PiDog on a flat surface, clear the joints and keep the switch within reach.
2. In `~/pidog-lab/pidog-qnx` on PiDog, run `TERM=xterm-256color PYTHONPATH="$PWD" python3 examples/0_calibration.py`.
3. Select your 60° or 90° ruler with the arrows and Enter. Select legs with `1`–`8`, head axes with `9`, `0` or `-`, and tail with `=`. Adjust with `W` and `S`.
4. Press Space, then `Y`. After `Offsets saved.`, press Ctrl+C. The file is already on PiDog.

</details>

### Step 6. Wag PiDog’s tail three times

In your **PiDog SSH session**, try the sequence in simulation first. The tail stays still.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native wag
```

Look for `simulated tail=P9` and `wags=3`. Three is the default. If you already tried [Mender OTA updates](#19-update-pidogs-tail-wag-over-the-air-with-mender), expect the count in `/data/pidog/wag-count`. The command uses the saved tail offset or zero if there’s no calibration file. If you see a usage message, [rebuild and copy the latest controller](#3-build-and-deploy-the-pidog-port-step-1), reconnect and retry.

**This next command moves the tail.** Stop other HAT programs. Rest PiDog on a level surface, check that the tail is aligned and free to swing, and keep the power switch within reach.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native --hardware wag
```

**Checkpoint** Watch for three side-to-side wags and a return to center. The [C++ routine](../native/dog_motion.cpp) alternates −30° and +30° every 300 ms, then holds 0°. Only P9 gets new pulse widths. With zero offset, `center_ticks=307` matches the `29 01 33` packet from step 2. The output confirms the commands were sent. Watch the tail to verify the motion.

[^1]: [Robot HAT PWM registers](https://docs.sunfounder.com/projects/robot-hat-v4/en/stable/onboard_mcu.html)
[^2]: [Calibration and PWM conversion](../native/dog_motion.cpp)

## 11. Combine touch, range and gait into one task

> ### Learning outcomes
>
> - Solve the two-link inverse kinematics for each foot and inspect a complete gait cycle.
> - Explain how a fresh range sample guards each forward gait cycle.
> - Run the task on the simulated board and on a clear floor.

### Step 1. Run the clear and blocked simulations

<!-- video:feedback -->

Give the dog one bounded task. After a fresh touch it should do five push-ups, take up to two forward gait cycles, look around and settle. Before each forward cycle it must obtain at least 30 cm of clearance. On PiDog, run both simulated paths from `~/pidog-lab/pidog-qnx`.

**Sources** [`pidog-native` capstone command](../native/dog_lab.cpp) · [Simulated readings](../native/dog_sim.cpp)

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native capstone
./pidog-native capstone --blocked
```

To isolate the five push-ups in simulation, run `./pidog-native capstone --push-up-only`. After `stage=top`, look for five pairs of `stage=lower` and `stage=raise`. The counter advances from `rep=1/5` to `rep=5/5`. Then `completed=push_up` marks the whole set and `completed=settle` ends the run. If the option is unknown or the counter is missing, [build and copy the current controller](#3-build-and-deploy-the-pidog-port-step-1).

### Step 2. Identify the check before each gait cycle

Compare the two runs. Find the last `clearance` line before each `forward` action and match the point where the paths diverge to this condition.

```cpp native/dog_lab.cpp
if (!cm || !std::isfinite(*cm) || *cm < 30.0) {
    std::cout << "hold: ";
    if (cm) std::cout << *cm << " cm\n";
    else std::cout << "no echo\n";
    motion.settle();
    std::cout << "completed=settle" << std::endl;
    return;
}
```

The touch loop requires a release followed by a press and gives up after 20 s. The clear run reports `push_up`, two `forward` completions, each after `clearance=42`, then `look` and `settle`. The blocked run returns 42 cm, then 12 cm, so it prints one `forward` before `hold: 12 cm` and `settle`. A missing echo takes the same hold branch. Each new range sample guards the **next** cycle. An obstacle appearing during an active gait remains a limitation of this exercise.

### Step 3. Solve the leg geometry and inspect one cycle

Print the target angles in degrees. This command runs entirely in memory. On a workstation substitute `./build/pidog-native-host`.[^1]

```sh
./pidog-native gait
```

The CSV has 49 frames, each with four hip and knee pairs in the channel order from chapter 10. `forward_gait()` divides the stride into eight phases of six frames and returns to the starting foot coordinates in frame 48. The front left, rear right, front right and rear left feet swing in that order. A support phase follows each swing.

**Work through the first foot.** In frame 0 the front left foot is at `y = 15` mm and `z = 80` mm relative to its hip. The two links are 42 and 76 mm long. Find their straight-line reach with `hypot(y, z)`. The leg can reach a radius from 34 to 118 mm. Outside that interval `leg_angles()` rejects the target before issuing any PWM.[^3]

```cpp native/dog_motion.cpp
const double hip_cos = (thigh * thigh + r * r - shin * shin) / (2 * thigh * r);
const double knee_cos = (thigh * thigh + shin * shin - r * r) / (2 * thigh * shin);
const double hip = std::atan2(y, z) + std::acos(std::clamp(hip_cos, -1.0, 1.0));
const double knee = std::acos(std::clamp(knee_cos, -1.0, 1.0));
return {hip * degrees, knee * degrees - 90.0};
```

The law of cosines gives the triangle’s internal angles. `atan2` rotates the hip toward the target and subtracting 90° expresses the knee relative to servo zero. The first pair should read `78.150915,-8.240415`. Compare it with frame 5 at the top of the 20 mm lift. Find the sign reversal for the mirrored right legs.

**Experiment on the workstation.** Change `lift` from 20 to 15 in `forward_gait()`. Rebuild with `make host-native` and compare frames 0, 5 and 48. Predict which joints will change. Restore 20 and run `make test-native` to check the reference angles, channel packets and recovery from an injected I²C error.[^4]

### Step 4. Run the task on a clear floor

**Check the offsets before moving.** In your PiDog SSH session, run this command first. It reads the same file the walk uses and leaves the servos still.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native calibration
```

**Checkpoint** You should see 12 lines. The first starts with `P2` and the last starts with `P9`. Compare the eight leg, three head and one tail offsets with this dog’s settings. An offset of zero means the controller applies no correction to that servo. The simulator can run without this file. The physical walk checks all 12 values before it waits for a touch.

If you see `PiDog: cannot read calibration`, check the path printed in the error. The default is `~/.config/pidog/pidog.conf`. If you set `PIDOG_CONFIG`, the controller uses that path instead. Open [chapter 10, step 5](#10-follow-a-servo-command-from-angle-to-pulse-step-5) and expand **Check or set up offsets for physical motion** to restore this dog’s file or measure and save the offsets. Repeat the check above before continuing.

**Before a physical run**, stop other programs using the HAT. Start with a charged battery, a clear level floor and the power switch in reach. If the dog went offline during a previous movement, check power and mechanical alignment before another test. A resting battery reading alone cannot show whether the Pi stayed powered through a movement.[^6]

**First try five push-ups without walking.** This command moves the servos. Wait for `waiting for release and touch (20 s)`, leave both pads clear for a moment, then tap one head pad and lift your hand away. If you see `no fresh touch before deadline`, the task never started.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native --hardware capstone --push-up-only
```

**Checkpoint** Watch the chest from the side. After `stage=touch_received`, PiDog starts lying down and braces its hind legs at `stage=ready`.

1. At `stage=top`, the front legs lift the chest into the starting position. The count is still zero.
2. At `stage=lower`, the front legs bend and the chest dips.
3. At `stage=raise`, the chest returns to its starting height. The counter advances once. PiDog repeats the dip and rise until `rep=5/5`, then lies down.

Compare your run with the [push-up video in step 1](#11-combine-touch-range-and-gait-into-one-task-step-1). Each dip and rise on the graph should match one `stage=lower` and `stage=raise` pair in your log.

[The C++ controller](../native/dog_motion.cpp) keeps the hind leg targets fixed through all five reps. Each dip and rise takes about two seconds together. The controller changes the front leg targets by at most 5° every 50 ms, pauses 350 ms at the bottom and between reps, and holds the first and last raised positions for 500 ms.

If the controller stops responding, the dog strains in place or the board loses power, stop the test. Keep clear of the joints and switch off the HAT if it’s still powered. Record the last stage and check power and alignment before continuing. Losing SSH alone doesn’t establish the cause.

**Run the full task only after the dog completes all five push-ups and settles.** Keep the entire path clear and give the same fresh touch at the prompt.

```sh
cd ~/pidog-lab/pidog-qnx &&
./pidog-native --hardware capstone
```

The full task adds `stage=stand` and a clearance check before each gait cycle. For example, `hold: 28.6 cm` after `completed=push_up` means the sonar reported less than 30 cm ahead. PiDog skips the walk and settles. Check the path and move your hand away from the sonar after tapping. If readings still seem off, repeat [the stationary sonar test](#5-time-an-ultrasonic-echo-with-qnx-gpio-step-4).

Each forward frame sends eight calibrated widths through the QNX I²C backend.[^2] Compare the action log with Step 1. Chapter 17 checks range and tilt before **each frame** and includes simulated faults.

### Step 5. Test the 30 cm threshold in the simulator

Back on the workstation, in `native/dog_sim.cpp`, change the `return 12.0` on the `second_blocked` branch to `return 30.0`. The check is `*cm < 30.0`, so 30 cm passes and the blocked run should now complete both forward cycles. Rebuild the host controller with `make host-native`, run `./build/pidog-native-host capstone --blocked` and compare the trace. Restore the value, rebuild and verify that the second cycle is held again.[^5] A safe stopping distance for a loaded robot needs an independent measurement of how far it travels after the last range sample.

[^1]: [Controller](../native/dog_lab.cpp)
[^2]: [Native backend](../native/dog_qnx.cpp)
[^3]: [Gait generation and joint conversion](../native/dog_motion.cpp)
[^4]: [C++ motion tests](../tests/test_native.cpp)
[^5]: [Simulator](../native/dog_sim.cpp)
[^6]: [SunFounder PiDog battery and power indicators](https://docs.sunfounder.com/projects/pidog/en/latest/_shared/pi_start/power_supply_robot_hat.html) · [PiDog servo alignment and troubleshooting](https://docs.sunfounder.com/projects/pidog/en/latest/faq.html)

## 12. Follow audio through QNX services

> ### Learning outcomes
>
> - Generate a known audio signal in C++ and check its size.
> - Find the playback and capture routes on your image.
> - Record quiet and speech samples and compare their peaks.

### Step 1. Build the chime program and copy it to PiDog

The sound-direction board, a PCM microphone and a camera deliver three different kinds of data. Verify each path independently. A bearing proves the SPI pipeline saw an event. A recorded waveform proves the capture endpoint delivered samples. A generated test pattern in chapter 13 exercises the QNX camera service and client.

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

### Step 2. Generate a calibration tone and check its file size

In an `ssh pidog-qnx` session, create a calibration tone with fixed amplitude and duration.

```sh
cd ~/pidog-lab
chmod u+x pidog-chime
./pidog-chime cue.wav
wc -c cue.wav
```

```cpp lab/pidog_chime.cpp
const double envelope = std::sin(pi * i / (frames - 1));
const double wave = std::sin(2 * pi * 660 * i / rate);
const auto pcm = static_cast<std::int16_t>(6000 * envelope * wave);
little_endian(out, static_cast<std::uint16_t>(pcm), 2);
```

The sample index `i` sets the phase of a 660 Hz tone. The envelope softens its edges. `write_chime()` emits a RIFF/WAVE header and signed, little-endian mono PCM. At 16 kHz for 0.2 s, expect 3200 frames, 6400 bytes of samples and 44 bytes of header. The PiDog generated exactly 6444 bytes. This step works on a board with empty audio device lists.

### Step 3. List the audio routes and play the tone

On PiDog, check the playback and capture devices separately. Confirm which audio services are running.

```sh
aplay -l
arecord -l
sudo pidin ar | grep -E 'io-snd|mm-renderer'
```

The PiDog used here had `io-snd` and the utilities, but its playback and capture hardware lists were empty. If yours also lists none, skip the on-board audio tests. Run `scp pidog-qnx:pidog-lab/cue.wav .` on the workstation and listen to `cue.wav` there.

With a playback device listed, run `mmrplay "$PWD/cue.wav"`. The player submits a media source to the QNX multimedia renderer, which routes it to the configured audio output. To select USB playback on the Quick Start image, try `mmrplay -a "alsa:USB" "$PWD/cue.wav"`.[^1]

### Step 4. Record quiet and speech on the same microphone

If PiDog lists a capture endpoint for a supported USB microphone, run the two recordings one at a time. Stay quiet for the first three seconds, then speak for the second recording. Use `arecord -L` to list PCM names and add `-D PCM_NAME` to both `arecord` commands, substituting the listed capture device. When a device requires a different sample rate, select one that it advertises. Run the last command only if you have a playback route.

```sh
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 quiet.wav
arecord -d 3 -t wav -f S16_LE -r 16000 -c 1 voice.wav
mmrplay "$PWD/voice.wav"
```

### Step 5. Compare the sample peaks

Compare the signed sample peaks on the Pi. The two files use the mono 16-bit format requested above.

```sh
./pidog-chime --peak quiet.wav
./pidog-chime --peak voice.wav
```

`peak()` locates the WAV data chunk, decodes each signed sample and keeps the largest absolute value. The signed conversion is the same one you used for the IMU.[^2]

```cpp lab/pidog_chime.cpp
const int word = read_le(in, 2);
const int sample = word >= 0x8000 ? word - 0x10000 : word;
maximum = std::max(maximum, std::abs(sample));
```

Compare the two peaks with `./pidog-chime --peak cue.wav`. A changing nonzero waveform and intelligible playback test the acoustic path. Repeated peaks at 32767 or 32768 suggest clipping.

[^1]: [QNX Quick Start audio setup](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#audio)
[^2]: [C++ tone generator and peak reader](../lab/pidog_chime.cpp)

## 13. Follow camera data through QNX pulses

> ### Learning outcomes
>
> - Identify the camera units that the QNX Sensor Framework exposes on PiDog.
> - Capture one frame through the Camera API, using a QNX pulse to learn when it is ready.
> - Explain how a client borrows and returns frame buffers.

### Step 1. Identify the available camera units

On PiDog, run these commands one at a time. `camera_example2_events` lists the units before asking which one to open. Exit the interactive sample before trying the last command with unit 1.

```sh
ls /dev/sensor
camera_example2_events
camera_example2_events -u 1
```

On this PiDog, Sensor Framework exposed unit 1 (generated pattern) and unit 2 (playback). Exit the sample after seeing a viewfinder event. Map any additional units to `/etc/config/sensor/sensor_rpi5.conf` before selecting one.[^1] PiDog’s camera is an OV5647, which the stock image does not drive. This port’s Sensor Framework plugin and installer register it as unit 4. The README’s camera section lists the steps.[^2] Confirm the sensor, ribbon connector and driver registration on your own dog before selecting a physical unit.

### Step 2. Build the snapshot client and transfer it to PiDog

On the workstation, install the Sensor Framework and Camera API development headers and target libraries in the SDP. The included snapshot client uses the QNX C ABI that a C++ application can call. The program keeps a unit’s NV12 output, which the OV5647 plugin delivers, and requests RGB8888 from other units. It writes a P6 PPM image. If your SDK lacks the optional packages, use the OS event sample above and follow the source excerpts in Steps 4 and 5. Otherwise, build in the repository root with the SDP shell and copy the client to PiDog.

**Sources** [`Makefile`](../Makefile) · [Snapshot client](../native/snapshot.c)

```bat tab=windows
make camera
scp build/pidog-snapshot pidog-qnx:pidog-lab/
ssh pidog-qnx
```

```sh tab=linux
make camera
scp build/pidog-snapshot pidog-qnx:pidog-lab/
ssh pidog-qnx
```

### Step 3. Capture and check a test pattern

**On the Pi** In the SSH session, capture a frame from the generated pattern on unit 1. Inspect its PPM header and byte count.

```sh
cd ~/pidog-lab
chmod u+x pidog-snapshot
./pidog-snapshot 1 pattern.ppm
head -n 3 pattern.ppm
wc -c pattern.ppm
```

On this PiDog the header was `P6`, `1280 720`, `255`. The pixel data is `1280 × 720 × 3` = 2,764,800 bytes, and the header adds 16, so `wc -c` printed `2764816`.

### Step 4. Find the pulse that signals a new frame

```c native/snapshot.c
struct sigevent event;
camera_eventkey_t key;
SIGEV_PULSE_INIT(&event, connection, -1, _PULSE_CODE_MINAVAIL, 0);
int result = camera_enable_viewfinder_event(camera, CAMERA_EVENTMODE_READONLY, &key, &event);
```

`ChannelCreate()` creates a private receive channel. `ConnectAttach()` supplies the destination connection. A **pulse** is a short, non-blocking kernel notification. The registered pulse tells the waiting client when to look for a frame; the pixels live in a separate buffer. Before receiving, the code calls `TimerTimeout()` with `_NTO_TIMEOUT_RECEIVE` and a five-second monotonic deadline. A stopped producer could otherwise leave the receiving thread blocked.[^3]

### Step 5. Trace each borrowed buffer back to the camera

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

### Step 6. Inspect the image and try the physical camera

**On the workstation** Run `scp pidog-qnx:pidog-lab/pattern.ppm .` and open the image. Confirm that it shows the test pattern.

**On PiDog** After installing the OV5647 plugin, repeat the capture with unit 4. Cover and uncover the lens between shots. That unit writes 1536×864 images of 3,981,328 bytes.

[^1]: [QNX Quick Start camera configuration](https://www.qnx.com/developers/docs/qnxeverywhere/com.qnx.doc.target_images/topic/qsti/next-steps.html#camera)
[^2]: [PiDog camera setup](../README.md#camera)
[^3]: [QNX MsgReceivePulse](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgreceivepulse.html)
