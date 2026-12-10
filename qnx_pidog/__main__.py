"""Command-line entry point for bring-up, diagnostics, and the touch demo."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import tempfile
from time import monotonic, sleep

from .hat import Pin, configure, get_battery_voltage
from .media import Music, record_wav, snapshot, sound_file, tone
from .sim import SimTransport
from .transport import QnxTransport


@contextmanager
def dog_session():
    from pidog import Pidog

    dog = Pidog()
    try:
        yield dog
    finally:
        dog.close()


def diagnostic(bus):
    """Read the HAT, battery, IMU identity and touch inputs without PWM writes."""
    result = {"platform": platform.system(), "release": platform.release(),
              "simulated": getattr(bus, "simulated", False)}

    def probe(name, operation):
        try:
            result[name] = operation()
        except (OSError, RuntimeError, ValueError) as exc:
            result[name] = {"error": str(exc)}

    def touch():
        pins = [Pin("D2"), Pin("D3")]
        try:
            for pin in pins:
                pin.setup(Pin.IN, pull=Pin.PULL_UP)
            return {name: not pin.value() for name, pin in zip(("rear", "front"), pins)}
        finally:
            for pin in pins:
                pin.close()

    probe("hat_address", lambda: hex(bus.hat_address()))
    probe("battery_volts", lambda: round(get_battery_voltage(), 3))
    probe("imu_id", lambda: hex(bus.receive(0x36, 1, 0x0f)[0]))
    probe("touch", touch)
    probe("rgb_register_0", lambda: hex(bus.receive(0x74, 1, 0)[0]))
    result["media_tools"] = {name: shutil.which(name) for name in ("mmrplay", "arecord")}
    return result


def demonstration(dog):
    began = monotonic()
    print("Five push-ups", flush=True)
    dog.legs_move([[45, -25, -45, 25, 80, 70, -80, -70]], speed=90)
    dog.head_move([[0, 0, -20]], speed=85)
    dog.wait_all_done()
    dog.do_action("push_up", step_count=5, speed=95)
    dog.wait_all_done()
    print("Three forward gait cycles", flush=True)
    dog.do_action("stand", speed=90)
    dog.do_action("forward", step_count=3, speed=100)
    dog.wait_all_done()
    print("Look around and wag", flush=True)
    dog.head_move([[50, 0, 0], [-50, 0, 0], [0, 0, 15], [0, 0, 0]], speed=85)
    dog.do_action("wag_tail", speed=90)
    dog.wait_all_done()
    dog.stop_and_lie()
    print(json.dumps({"demo_seconds": round(monotonic() - began, 3),
                      "groups": {name: {"completed_frames": queue.completed,
                                        "longest_frame_ms": round(queue.longest_frame_ms, 2)}
                                 for name, queue in dog._motion.items()}}), flush=True)


def run_demo(args):
    with dog_session() as dog:
        if args.now or not args.hardware:
            demonstration(dog)
            return
        if not hasattr(dog, "dual_touch"):
            raise OSError("dual touch failed to initialize")
        print("Touch the head to start. Ctrl+C stops the demo.", flush=True)
        armed = True
        while True:
            event = dog.dual_touch.read()
            if event == "N":
                armed = True
            elif armed:
                print(f"Touch {event}", flush=True)
                armed = False
                demonstration(dog)
                if args.once:
                    return
            sleep(0.02)


def run_action(args):
    from pidog.actions_dictionary import ActionDict
    from .compat import action_names

    if args.name is None:
        print("\n".join(action_names(ActionDict)))
        return
    with dog_session() as dog:
        dog.do_action(args.name, step_count=args.count, speed=args.speed)
        dog.wait_all_done()


def run_sensors(args):
    with dog_session() as dog:
        for _ in range(args.samples):
            reading = {"distance_cm": dog.read_distance(),
                       "distance_error": getattr(dog, "sonar_error", None),
                       "accel_raw": getattr(dog, "accData", None),
                       "gyro_raw": getattr(dog, "gyroData", None),
                       "touch": dog.dual_touch.read() if hasattr(dog, "dual_touch") else None,
                       "sound_bearing": (dog.ears.read() if hasattr(dog, "ears")
                                         and dog.ears.isdetected() else None)}
            print(json.dumps(reading), flush=True)
            sleep(0.2)


def run_light(args):
    from pidog.rgb_strip import RGBStrip

    light = RGBStrip(nums=11)
    try:
        light.set_mode(args.style, args.color, bps=1, brightness=0.25)
        end = monotonic() + args.seconds
        while monotonic() < end:
            light.show()
    finally:
        light.close()


def run_audio(args):
    player = Music()
    try:
        if args.name:
            player.sound_play(sound_file(args.name))
        else:
            with tempfile.TemporaryDirectory(prefix="pidog-tone-") as temp:
                path = Path(temp) / "tone.wav"
                tone(path)
                player.sound_play(path)
    finally:
        player.close()


def bounded_int(low, high):
    def parse(value):
        result = int(value)
        if not low <= result <= high:
            raise argparse.ArgumentTypeError(f"expected a number from {low} to {high}")
        return result
    return parse


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", action="store_true", help="use attached hardware")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("doctor", help="check hardware without issuing servo commands").set_defaults(
        handler=None)
    demo = commands.add_parser("demo", help="run the showcase on touch")
    demo.add_argument("--now", action="store_true", help="start immediately")
    demo.add_argument("--once", action="store_true", help="exit after one touch sequence")
    demo.set_defaults(handler=run_demo)
    action = commands.add_parser("action", help="list or run an upstream preset")
    action.add_argument("name", nargs="?")
    action.add_argument("--count", type=bounded_int(1, 100), default=1)
    action.add_argument("--speed", type=bounded_int(0, 100), default=70)
    action.set_defaults(handler=run_action)
    sensors = commands.add_parser("sensors", help="sample sensors after initializing the dog")
    sensors.add_argument("--samples", type=bounded_int(1, 10_000), default=10)
    sensors.set_defaults(handler=run_sensors)
    light = commands.add_parser("light", help="run a chest light animation")
    light.add_argument("style", choices=("monochromatic", "breath", "boom", "bark", "speak", "listen"))
    light.add_argument("color")
    light.add_argument("--seconds", type=bounded_int(1, 300), default=3)
    light.set_defaults(handler=run_light)
    audio = commands.add_parser("play", help="play a test tone or sound")
    audio.add_argument("name", nargs="?")
    audio.set_defaults(handler=run_audio)
    record = commands.add_parser("record", help="capture audio to a WAV file")
    record.add_argument("path", type=Path)
    record.add_argument("--seconds", type=bounded_int(1, 300), default=3)
    record.set_defaults(handler=lambda args: print(record_wav(args.path, args.seconds)),
                        requires_hardware=True)
    camera = commands.add_parser("snapshot", help="save a frame as a PPM file")
    camera.add_argument("path", type=Path)
    camera.add_argument("--unit", type=bounded_int(1, 64), help="camera unit (default: detected CSI camera)")
    camera.set_defaults(handler=lambda args: print(snapshot(args.path, args.unit)),
                        requires_hardware=True)
    args = parser.parse_args(argv)
    if args.hardware and platform.system() != "QNX":
        parser.error("--hardware requires QNX")
    if not args.hardware and getattr(args, "requires_hardware", False):
        parser.error("this command requires --hardware")
    bus = QnxTransport() if args.hardware else SimTransport()
    configure(bus)

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupt)
    try:
        if args.handler is None:
            results = diagnostic(bus)
            print(json.dumps(results, indent=2))
            return int(any(isinstance(value, dict) and "error" in value for value in results.values()))
        args.handler(args)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"PiDog: {exc}\n")
    finally:
        signal.signal(signal.SIGTERM, previous)
        bus.close()


if __name__ == "__main__":
    raise SystemExit(main())
