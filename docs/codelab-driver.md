## 14. Write a QNX resource manager for the SH3001 IMU

> ### Learning outcomes
>
> - Turn PiDog’s IMU into a QNX pathname, `/dev/pidog-imu`, that any program can open.
> - Implement the sensor’s signed axis decoding and pass the host tests.
> - Serve simulated and live samples through real QNX message passing, and explain which errors stay with one client.

Build a C++ device service that turns one PiDog sensor into a QNX pathname. At the end, a separate program will open `/dev/pidog-imu`, request one sample and print six signed axis readings. You can complete the protocol and decoding exercises with a simulated sensor on any QNX 8 AArch64 target. Step 6 reads the real sensor. If you only have the fixture, go straight from step 5 to step 7.

### Step 1. Identify the three processes in a sample request

<!-- video:imu -->

Follow a request down the table, then trace the reply back to the client.

| Process | Owns | What crosses the boundary |
| --- | --- | --- |
| `imu-client` | Presentation of the result | A `get_sample` request on `/dev/pidog-imu` |
| `imu-service` | SH3001 identity, registers, byte order and sample format | A combined register transaction on `/dev/i2c1` |
| BSP I²C resource manager | Controller registers, bus arbitration and bus timing | An I²C transfer to seven-bit address `0x36` |

Opening the sensor pathname connects the client to the service. A synchronous `devctl()` sends a request and waits for the service's reply. The service acts as a client of the underlying I²C resource manager. Keeping the SH3001 protocol in its own process lets you replace its register reader with a fixture while exercising the same QNX pathname, message dispatch and client binary.[^1]

### Step 2. Implement and test the signed axis decoder

On the workstation, open the checkout root or the extracted course source archive. Use a host C++17 compiler and GNU Make to run the tests against the incomplete decoder.

**Sources** [Makefile](../Makefile) · [Starter decoder](../lab/driver/starter/decode.hpp)

```wsl tab=windows
make test-imu STARTER=1
```

```sh tab=linux
make test-imu STARTER=1
```

The first failing check is `FAIL 00 80 must decode to -32768`. Open [the starter decoder](../lab/driver/starter/decode.hpp). Implement `signed_le16` there. In each byte pair, the first byte supplies bits 0–7. Shift the second byte left by eight positions and combine them. If bit 15 is set, subtract 65,536 before returning the signed result. Work through `01 00`, `ff 7f` and `00 ff` on paper. The answers should be 1, 32,767 and −256.

Run the test again. The successful line starts with `PASS identity, signed axes, bus errors, and rejected chip ID`. Inspect the host tests to see what else had to pass. They interrupt each of the two register operations separately and check that a failed operation leaves the output untouched. Compare your implementation with the reference decoder.[^2][^3]

### Step 3. Trace one sample from the chip to the client

The service checks register `0x0f` for identity `0x61`. For a matching chip it reads a 12-byte block at `0x00`. A second process cannot change the register pointer between the send and receive phases of a single `DCMD_I2C_SENDRECV` request. The identity check and the data block are two separate requests. Follow the construction of the SDK header and the copy of the returned bytes in the port's I²C transport.[^4][^5]

```cpp lab/driver/sh3001.hpp
std::uint8_t id{};
int status = read_register(0x0f, &id, 1);
if (status != 0) return status;
if (id != 0x61) return ENODEV;

std::array<std::uint8_t, 12> bytes{};
status = read_register(0x00, bytes.data(), bytes.size());
if (status != 0) return status;
```

```cpp lab/driver/sh3001.hpp
result.chip_id = id;
for (unsigned axis = 0; axis < 3; ++axis) {
    result.accel[axis] = signed_le16(&bytes[2 * axis]);
    result.gyro[axis] = signed_le16(&bytes[6 + 2 * axis]);
}
```

The internal data block follows the sensor's wire byte order. The public reply uses a 14-byte structure with fixed-width integer fields on this QNX target. The command in the shared protocol header uses `__DIOF` to identify a device-to-client transfer and encode the expected type size. Changing that layout requires updating both ends or defining a new command. The values are raw counts. Converting to g or degrees per second also requires the range settings and calibration.[^6]

### Step 4. Find where the QNX handler accepts or rejects a request

In `imu_service.cpp`, find the assignment that routes `devctl()` calls to `sample_devctl`. Follow it to the checks that run before a register read.

```cpp lab/driver/imu_service.cpp
iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
io.devctl = sample_devctl;
iofunc_attr_init(&device.attr, S_IFCHR | 0444, nullptr, nullptr);
```

`iofunc_func_init()` installs standard behavior for operations such as `open()` and `stat()`. The assignment installs the service's custom handler for device controls. `resmgr_attach()` associates these tables and the device attribute with `/dev/pidog-imu`. A dispatch thread waits in `dispatch_block()` until a request or pulse arrives. `dispatch_handler()` routes it to the appropriate handler. This single-threaded design serializes requests. A slow bus transfer occupies the service thread and delays the next client.[^1]

```cpp lab/driver/imu_service.cpp
const int standard = iofunc_devctl_default(ctp, msg, ocb);
if (standard != _RESMGR_DEFAULT) return standard;
if (msg->i.dcmd != get_sample) return ENOTTY;
if (!(ocb->ioflag & _IO_FLAG_RD)) return EBADF;
```

Read the rest of the service handler. The open control block records how this client opened the device. The handler checks read access, the size declared in the request, and the reply space reported by the kernel in `ctp->info.dstmsglen`. It performs those checks before either backend touches a register. After a successful read it writes the reply header and sample into the dispatch context's message buffer. `_RESMGR_PTR` tells the library which bytes to return. An error travels back as the result of `devctl()`.[^7][^8]

### Step 5. Build the driver and test the fixture over QNX IPC

In your workstation's SDP shell, build the completed starter. The Makefile invokes `qcc` for the existing C transport and `q++` for the two new C++17 executables. Omitting `STARTER=1` builds the reference code into `build/imu-driver/`.

```bat tab=windows
make imu-driver STARTER=1
ssh pidog-qnx "mkdir -p pidog-lab/imu-driver"
scp build/imu-driver/starter/imu-service build/imu-driver/starter/imu-client pidog-qnx:pidog-lab/imu-driver/
```

```sh tab=linux
make imu-driver STARTER=1
ssh pidog-qnx "mkdir -p pidog-lab/imu-driver"
scp build/imu-driver/starter/imu-service build/imu-driver/starter/imu-client pidog-qnx:pidog-lab/imu-driver/
```

In the first PiDog SSH session, start the service in the foreground. On the development image, `sudo` allows it to register the pathname. A product security policy can grant its process the pathspace ability and access to the particular I²C device. The published sample device grants read access to clients.[^9]

```sh
cd "$HOME/pidog-lab/imu-driver"
chmod +x imu-service imu-client
sudo ./imu-service --fixture
```

When the first terminal prints `Serving /dev/pidog-imu (fixture)`, open a second SSH session. The client needs only read access to the sample node.

```sh
cd "$HOME/pidog-lab/imu-driver"
ls -l /dev/pidog-imu
./imu-client
./imu-client --short
./imu-client
```

The first and third samples should both read `chip=0x61 accel_counts=(-32768, 32767, -1) gyro_counts=(1, -256, 0)`. The middle invocation supplies 13 bytes for the 14-byte reply. Expect a nonzero exit and a message-size error. That caller's request failed while the driver continued serving the next request. Stop the service with Ctrl+C in its terminal. Try `./imu-client` again and identify which call now fails in the client.[^10]

### Step 6. Read the live IMU on PiDog

Return to the first PiDog SSH session. After a cold boot, use the C++ controller from chapter 3 to initialize the SH3001 once. The probe exits after one sample. The lab service reads registers and leaves power, range and calibration settings to that initialization step. Keep the PiDog supported and its servos idle.

```sh
cd "$HOME/pidog-lab/pidog-qnx"
./pidog-native --hardware imu --init
cd "$HOME/pidog-lab/imu-driver"
sudo ./imu-service --hardware
```

In the client terminal, run `./imu-client`. During the PiDog bench check, the hardware backend returned the sample below. Use your own first reading as a baseline, tilt the supported body gently and request another sample. The chip ID should remain `0x61`. The acceleration axes should change with orientation, and gyro counts respond while the body is rotating. Stop the service with Ctrl+C when you finish.

```text
chip=0x61 accel_counts=(-3018, -114, 128) gyro_counts=(-41, -198, 19)
```

On that same QNX image, the fixture's short-buffer check printed `get_sample: Message too long (240)`. Programs should use the symbolic error `EMSGSIZE` when handling it.

| Observation | Check next |
| --- | --- |
| `open /dev/i2c1` fails during startup | In the target shell, check the controller pathname and the service process's bus access. |
| `resmgr_attach` reports a permission error | Check the identity and pathspace ability of the service on this image. |
| `get_sample` returns a device or I/O error | Check the address and chip identity independently with `isendrecv -n /dev/i2c1 -a 0x36 -l 1 0x0f`. |
| Fixture passes, live values stay flat | Check sensor initialization and range settings. Compare a 12-byte block from chapter 7 with the client's signed axes. |

### Step 7. Diagnose three failed sample requests

**Checkpoint** Trace a single request through both resource managers. Identify the code that rejects the wrong chip, the code that rejects a short client buffer, and the first line reached only by the hardware backend. Explain which behavior the host unit tests cover and which requires QNX IPC.

<!-- codelab:imu-traces -->

[^1]: [QNX resource-manager attachment](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/r/resmgr_attach.html)
[^2]: [Host tests](../lab/driver/test_sensor.cpp)
[^3]: [Reference decoder](../lab/driver/decode.hpp)
[^4]: [Port's I²C transport](../native/transport.c)
[^5]: [QNX combined I²C transaction](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.custom_bsp/topic/i2c/i2c_framework_DCMD_I2C_SENDRECV.html)
[^6]: [Shared protocol header](../lab/driver/protocol.hpp)
[^7]: [Service handler](../lab/driver/imu_service.cpp)
[^8]: [QNX device-control handler example](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.getting_started/topic/s1_resmgr_devctl_simple.html)
[^9]: [QNX resource-manager permissions](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.security.system/topic/manual/write_resource_manager.html)
[^10]: [Client](../lab/driver/imu_client.cpp)
