## 19. Update PiDog’s tail wag over the air with Mender

> ### Learning outcomes
>
> - Package and sign a setting for the Mender client on QNX.
> - Show how PiDog distinguishes a trusted release from unsigned and differently signed copies.
> - Check the new behavior in C++ before committing an update, then prove that rollback restores the previous behavior.

### Step 1. Follow one setting from the network to the tail

Run `./pidog-native wag` today and PiDog simulates three wags. Can you make the **same executable** produce five tomorrow, and get back to three if the change fails a test?

The workstation packages a single digit and a newline in a Mender **Artifact**, a versioned update package. PiDog downloads it over the network, verifies it and replaces `/data/pidog/wag-count`. This is an over-the-air (OTA) update to the C++ controller’s configuration. The controller reads the file once per `wag` invocation. Installing the file leaves PiDog still. The next invocation picks up the change without a reboot.[^1]

<!-- codelab:mender -->

**Exercise** Start with three committed wags. Try sending five with no signature, with another signer and with the trusted key. Which attempt changes the next command? Roll back while the update is pending. Then try committing it instead. In the browser you can rehearse these decisions offline.

**Sources** [C++ command dispatch](../native/dog_lab.cpp) · [Count validation and tail control](../native/dog_motion.cpp)

```cpp native/dog_motion.cpp
for (unsigned wag = 0; wag < count && !stopped(); ++wag) {
    hold(-30);
    if (stopped()) break;
    hold(30);
}
```

Each side lasts 300 ms. The count changes how many times the loop repeats. The tail still returns to its calibrated center. A missing file selects three. A present file must contain one digit from `1` to `5` with an optional line ending. A bad value stops the command before it opens the HAT. The setting applies only to the native `wag` command. The agent’s tail tool and the walking routine have their own sequences.

### Step 2. Check the QNX client and storage

Use a **standalone lab board** with no managed deployment service running or unfinished update. This exercise changes the client’s trusted signer for future updates. If your board already belongs to a fleet or has another signing key, keep its existing deployment process.[^2]

Open two terminals. Keep the **workstation** in the `qnx-pidog-port` repository. In the **PiDog** terminal, connect with `ssh pidog-qnx`. Use the [current C++ build from chapter 3](#3-build-and-deploy-the-pidog-port-step-1). Stop other HAT programs. You can complete the lab using simulated I/O on the QNX board.

**On PiDog**, check the client, device type, Update Module and storage. The enrollment helper uses Python 3 and the OpenSSL command-line tool.

```sh
sudo apk update
sudo apk add mender mender-doc
mender-update --version
cat /var/lib/mender/device_type
ls -l /usr/share/mender/modules/v3/single-file
df -P /var/lib/mender /data
python3 --version
openssl version
```

Look for an executable `single-file` module and persistent storage for both Mender’s state and the application setting. On a Quick Start image, `/var/lib/mender` may need to point to persistent storage under `/data`. Follow the installed instructions in `/usr/share/doc/mender/README_setup.md` or the [QNX Raspberry Pi 5 Mender guide](https://qnx.github.io/codelabs/mender-installation-and-setup-rpi5/index.html) if setup is incomplete. Stay in standalone mode.[^2]

Record the device type. For `device_type=qnx-aarch64le` the value to pass to the builder is `qnx-aarch64le`. Use the value reported by your own board.

### Step 3. Measure three wags on PiDog

The module backs up an existing file during installation. Give it a real file to restore even when the controller has been using its built-in default. On **PiDog**, create the file only if absent. Leave any existing setting in place.

```sh
cd ~/pidog-lab/pidog-qnx
unset PIDOG_WAG_COUNT_FILE
if [ ! -e /data/pidog/wag-count ]; then
    sudo mkdir -p /data/pidog &&
        sudo sh -c 'set -C; umask 022; echo 3 > /data/pidog/wag-count'
fi
check_wag() {
    cat /data/pidog/wag-count &&
        ./pidog-native wag
}
check_wag
```

With a zero tail offset the expected output is

```text
3
simulated tail=P9 offset=0
wags=3 center_ticks=307
```

**Checkpoint** Continue with a three-wag baseline. If there is a different existing setting, preserve it and use a fresh lab board for this sequence. A calibrated dog can report a different `center_ticks` value. Record it so you can check that it stays constant. Keep this shell open for `check_wag`.

### Step 4. Build two compatible Artifacts

**On the workstation**, install [Mender’s Artifact tool](https://docs.mender.io/downloads/workstation-tools) alongside Python 3, Bash and OpenSSL in Linux or Ubuntu under WSL. On Windows, run the Windows blocks from Command Prompt. The `wsl` commands use the same checkout. Substitute the device type from step 2 in both builds.

**Source** [PiDog Artifact builder](../scripts/build_wag_artifact.py)

```bat tab=windows
wsl python3 scripts/build_wag_artifact.py --device-type qnx-aarch64le --count 3 --output build/ota/pidog-wag-3.mender
wsl python3 scripts/build_wag_artifact.py --device-type qnx-aarch64le --count 5 --output build/ota/pidog-wag-5.mender
wsl mender-artifact read build/ota/pidog-wag-5.mender
```

```sh tab=linux
python3 scripts/build_wag_artifact.py --device-type qnx-aarch64le --count 3 --output build/ota/pidog-wag-3.mender
python3 scripts/build_wag_artifact.py --device-type qnx-aarch64le --count 5 --output build/ota/pidog-wag-5.mender
mender-artifact read build/ota/pidog-wag-5.mender
```

Look for `pidog-wag-5`, the compatible device type, `single-file` and `rootfs-image.pidog-wag-count.version: 5`. Mender uses `rootfs-image` as its default software version namespace. The payload contains the destination directory, filename, permissions and the two bytes `5` and a newline in `wag-count`.[^3]

<details class="setup-note">
<summary>Try the C++ check on Linux or WSL without a board</summary>

From the checkout root, use a local file to try both settings. This checks the controller independently of Mender.

```sh
make host-native
mkdir -p build/ota
for count in 3 5 3; do
    echo "$count" > build/ota/preview-count
    PIDOG_WAG_COUNT_FILE=build/ota/preview-count ./build/pidog-native-host wag
done
```

Look for `wags=3`, `wags=5` and `wags=3` with the same center value.

</details>

### Step 5. Sign on the workstation and enroll the public key

A signature lets PiDog check that the release came from a holder of the trusted private key. That key signs the **manifest**, a list of cryptographic hashes for the Artifact’s files. The public key lets the client verify the signature. The hashes let it detect a changed file.[^4]

![Release signing on the workstation and verification on PiDog. Enroll the public key once. For each update, verify the signature and file hashes before replacing the wag count.](../production/diagrams/pidog-mender-release-signing.svg)

The signing helper creates a P-256 private key on first use in `~/.local/share/pidog-mender/release-v1.pem` in your Linux home and reuses it on later runs. Keep it private, outside the repository and off the robot. The helper signs both Artifacts and makes a third copy of the five-wag package with a disposable key. It verifies each signature with the matching public key.

**Source** [Signing and verification helper](../scripts/sign_wag_artifacts.sh)

```bat tab=windows
wsl bash scripts/sign_wag_artifacts.sh
```

```sh tab=linux
bash scripts/sign_wag_artifacts.sh
```

These two lines in the helper call `mender-artifact` to sign each release and check it locally before transfer.

```bash scripts/sign_wag_artifacts.sh
"$tool" sign -k "$private" -o "$base-signed.mender" "$base.mender"
"$tool" validate -k "$scratch/release.pub" "$base-signed.mender"
```

Copy the **64 hexadecimal characters** printed beside `pidog-release-public.pem`. That SHA-256 fingerprint identifies the public key file you intend to enroll. Check that `pidog-qnx` is the [SSH host you verified in chapter 1](#ssh-alias). The following commands and the installer use an account authorized to run the indicated commands with noninteractive `sudo -n`. The Windows installer also needs Python 3 in Command Prompt.

**On the workstation**, send only the public key and run the enrollment helper over SSH. Paste the fingerprint from the signing step when prompted.

**Source** [QNX public key enrollment](../scripts/provision_release_key.py)

```bat tab=windows
scp -O build/ota/pidog-release-public.pem pidog-qnx:pidog-release-public.pem
set /p "RELEASE_SHA256=Paste the public key fingerprint and press Enter "
ssh pidog-qnx "sudo -n python3 - pidog-release-public.pem %RELEASE_SHA256%" < scripts\provision_release_key.py
```

```sh tab=linux
scp -O build/ota/pidog-release-public.pem pidog-qnx:pidog-release-public.pem
read -r -p "Paste the public key fingerprint and press Enter " release_sha256
ssh pidog-qnx "sudo -n python3 - pidog-release-public.pem $release_sha256" < scripts/provision_release_key.py
```

The helper checks the fingerprint and public key format. It sets `ArtifactVerifyKey` in `/var/lib/mender/mender.conf` and preserves unrelated settings. It stops on a conflicting trust configuration. Confirm the printed fingerprint matches. Enrollment persists after rollback and applies to other Mender updates on this board.

### Step 6. Install and commit the signed baseline

**On the workstation**, send the signed three-wag release. The installer serves only the selected file on loopback. SSH forwards PiDog’s local port `18785` to that temporary server. The QNX client runs `mender-update install` and fetches the file through the tunnel. SSH protects the transfer. Mender verifies the signed manifest and checks the package contents before invoking the Update Module.

**Source** [Workstation installer and SSH tunnel](../scripts/install_wag_artifact.py)

```bat tab=windows
python scripts\install_wag_artifact.py pidog-qnx build/ota/pidog-wag-3-signed.mender
```

```sh tab=linux
python3 scripts/install_wag_artifact.py pidog-qnx build/ota/pidog-wag-3-signed.mender
```

When Mender reports a pending installation, run `check_wag` **on PiDog**. The file should still read `3` and C++ should still report `wags=3` with the same center. If a pending install fails a check, run `sudo mender-update rollback`, repeat `check_wag` and stop to investigate.

If both checks pass, accept the baseline **on PiDog**.

```sh
sudo mender-update commit
sudo mender-update show-provides
```

Look for `artifact_name=pidog-wag-3` and `rootfs-image.pidog-wag-count.version=3`. You now have a known, signed release to compare against the next three attempts.

### Step 7. Test two releases PiDog should reject

**On the workstation**, send the unsigned five-wag package.

```bat tab=windows
python scripts\install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5.mender
```

```sh tab=linux
python3 scripts/install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5.mender
```

Expect a nonzero exit with a **missing signature** error. On **PiDog** check the file, the controller and the committed release.

```sh
check_wag
sudo mender-update show-provides
```

Now send the same package signed by the **other key** from the workstation.

```bat tab=windows
python scripts\install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5-other-signer.mender
```

```sh tab=linux
python3 scripts/install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5-other-signer.mender
```

**Checkpoint** Expect a signature verification or wrong key error. Repeat both PiDog checks. Each rejection must leave the file at `3`, the command at `wags=3` and the committed release at `pidog-wag-3`. A tunnel failure proves nothing about the signature. An HTTP 200 only confirms delivery. If either update becomes pending, roll it back immediately and check the enrolled key before continuing.

### Step 8. Install five wags and prove rollback

**On the workstation**, send the copy signed by the enrolled key. Leave this one pending.

```bat tab=windows
python scripts\install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5-signed.mender
```

```sh tab=linux
python3 scripts/install_wag_artifact.py pidog-qnx build/ota/pidog-wag-5-signed.mender
```

**On PiDog**, run the same checks while the new file is active.

```sh
check_wag
sudo mender-update show-provides
```

**Checkpoint** Look for `5` and `wags=5` with the original center value. The committed name should still be `pidog-wag-3`. If the file reads `5` but the program says `3`, roll back and check that you deployed the current executable and cleared `PIDOG_WAG_COUNT_FILE`.

<details class="setup-note">
<summary>Optional · Count the physical wags</summary>

This command moves the tail. Follow the [tail alignment and clearance checks in chapter 10](#10-follow-a-servo-command-from-angle-to-pulse-step-6). Stop other HAT programs, place PiDog on a level surface with the tail free and keep the power switch within reach. Only run this after simulation passes.

```sh
./pidog-native --hardware wag
```

Count five complete side-to-side cycles and watch for a return to center. The terminal reports commanded motion. Only observation confirms the servo moved.

</details>

**On PiDog**, reverse the pending change and check again.

```sh
sudo mender-update rollback
check_wag
sudo mender-update show-provides
```

| Stage | File | Next C++ command | Committed release |
| --- | --- | --- | --- |
| Signed baseline | 3 | `wags=3` | `pidog-wag-3` |
| Either rejection | 3 | `wags=3` | `pidog-wag-3` |
| Trusted update pending | 5 | `wags=5` | `pidog-wag-3` |
| After rollback | 3 | `wags=3` | `pidog-wag-3` |

**What QNX does during replacement.** Mender’s `single-file` module copies the new setting to a temporary file alongside its destination, synchronizes storage, renames the temporary file into place and synchronizes again. The QNX branch calls `sync` system-wide because the QNX utility takes no filename. A fresh `wag` opens the old or the new file. The backup lets Mender restore the previous setting while the update is pending.[^5]

**Final exercise** To keep five wags, deploy the signed five-wag release again, verify it and commit. After a commit, returning to three requires another deployment of the signed three-wag release. For a mixed PiCar and PiDog fleet, check the robot model and controller version before assigning updates. Both boards can report the same CPU and operating system type.

[^1]: [Mender standalone deployments](https://docs.mender.io/artifact-creation/standalone-deployment)
[^2]: [Mender’s QNX port and current limitations](https://github.com/mendersoftware/mender#qnx) · [Raspberry Pi 5 QNX package and persistent storage notes](https://hub.mender.io/t/raspberry-pi-5-qnx-8-cti-preview/8395)
[^3]: [Mender component software versions](https://docs.mender.io/artifact-creation/software-versioning)
[^4]: [Mender Artifact signing and signature verification](https://docs.mender.io/artifact-creation/sign-and-verify)
[^5]: [Mender 5.2.0 single-file Update Module, including the QNX sync implementation and rollback](https://github.com/mendersoftware/mender/blob/5.2.0/support/modules/single-file)
