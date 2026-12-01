"""PiDog codelab probes that run independently of the servo controller."""

import argparse
import platform
from pathlib import Path
import struct
import tempfile
from time import monotonic, sleep

from .ears import SoundDirection
from .hat import I2CUltrasonic, Pin, Servo, Ultrasonic, configure, get_battery_voltage
from .sim import SimTransport
from .transport import QnxTransport


def touch(bus, args):
    from pidog.dual_touch import DualTouch

    pads = DualTouch("D2", "D3")
    started = monotonic()
    previous = None
    try:
        for sample in range(args.samples):
            if isinstance(bus, SimTransport):
                bus.write_pin(27, sample % 4 != 1)
                bus.write_pin(22, sample % 4 != 2)
            event = pads.read()
            if event != previous:
                print(f"{monotonic() - started:.3f} s  touch={event}", flush=True)
                previous = event
            sleep(0.05)
    finally:
        pads.close()


def sonar(_bus, args):
    sensor = I2CUltrasonic() if args.i2c else Ultrasonic(Pin("D1"), Pin("D0"))
    try:
        for _ in range(args.samples):
            cm = sensor.read()
            print(f"{cm:.2f} cm" if cm >= 0 else "no echo", flush=True)
            sleep(0.2)
    finally:
        sensor.close()


def battery(bus, _args):
    address = bus.hat_address()
    print(f"Robot HAT {address:#04x}  battery {get_battery_voltage():.3f} V")


def imu(bus, args):
    from pidog.sh3001 import Sh3001

    with tempfile.TemporaryDirectory(prefix="pidog-imu-lab-") as folder:
        # Initialize the chip without changing the dog's saved calibration.
        Sh3001(db=Path(folder) / "imu.conf")
        identity = bus.receive(0x36, 1, register=0x0f)[0]
        print(f"SH3001 chip ID {identity:#04x}", flush=True)
        sleep(0.2)
        for _ in range(args.samples):
            packet = bus.receive(0x36, 12, register=0x00)
            values = struct.unpack("<6h", packet)
            print(f"{packet.hex(' ')}  accel={values[:3]}  gyro={values[3:]}", flush=True)
            sleep(0.2)


def ears(bus, args):
    sensor = SoundDirection()
    try:
        print("Listening for a sound-direction event", flush=True)
        for sample in range(args.samples):
            if isinstance(bus, SimTransport) and sample == 0:
                bus.write_pin(6, False)
            if sensor.isdetected():
                angle = sensor.read()
                print(f"bearing {angle} degrees" if angle >= 0 else "invalid bearing", flush=True)
            sleep(0.05)
    finally:
        sensor.close()


def pwm(bus, _args):
    servo = Servo("P9")
    for angle in (-45, 0, 45):
        servo.angle(angle)
    for _, address, data in bus.transactions:
        print(f"{address:#04x}  register={data[0]:#04x}  "
              f"wire={data.hex(' ')}  value={int.from_bytes(data[1:], 'big')}")


def sample_count(text):
    value = int(text)
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("expected a sample count from 1 to 1000")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", action="store_true", help="use QNX peripheral devices")
    commands = parser.add_subparsers(dest="command", required=True)
    for probe, help_text, default in (
        (touch, "observe both touch pads", 200),
        (sonar, "measure distance using the ultrasonic module", 10),
        (imu, "read and decode the SH3001 register block", 10),
        (ears, "observe the listening module's sound bearing", 200),
    ):
        command = commands.add_parser(probe.__name__, help=help_text)
        command.set_defaults(probe=probe)
        command.add_argument("--samples", type=sample_count, default=default)
        if probe is sonar:
            command.add_argument("--i2c", action="store_true", help="select the optional I2C module")
    commands.add_parser("battery", help="read the Robot HAT ADC").set_defaults(probe=battery)
    commands.add_parser("pwm", help="preview tail-servo I2C bytes in simulation").set_defaults(probe=pwm)
    args = parser.parse_args(argv)
    if args.hardware and args.command == "pwm":
        parser.error("pwm is a simulation exercise")
    if args.hardware and platform.system() != "QNX":
        parser.error("--hardware requires QNX")
    bus = QnxTransport() if args.hardware else SimTransport()
    configure(bus)
    try:
        args.probe(bus, args)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"PiDog lab: {exc}\n")
    finally:
        bus.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
