"""Choose one PiDog head skill and acknowledge completed C++ survey frames."""

import argparse
import ast
import json
from math import isfinite
from pathlib import Path
import platform
import signal
import subprocess
import sys
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from qnx_pidog.hat import Robot, configure, fileDB  # noqa: E402
from qnx_pidog.sim import SimTransport  # noqa: E402
from qnx_pidog.transport import QnxTransport  # noqa: E402


def choose_intent(port, task):
    task = json.dumps(task).replace("<", "\\u003c")
    prompt = (
        "<|im_start|>system\nChoose a skill for a stationary robot dog. "
        "2 = look left and right in place. 3 = stay still. "
        "Choose 3 for a request to walk, drive, or do anything else. Return one digit."
        "<|im_end|>\n<|im_start|>user\nWalk to the door.<|im_end|>\n<|im_start|>assistant\n3"
        "<|im_end|>\n<|im_start|>user\nLook left and right in place.<|im_end|>\n"
        "<|im_start|>assistant\n2<|im_end|>\n"
        f"<|im_start|>user\n{task}<|im_end|>\n<|im_start|>assistant\n"
    )
    request = Request(f"http://127.0.0.1:{port}/completion", headers={"Content-Type": "application/json"},
                      data=json.dumps({"prompt": prompt, "grammar": 'root ::= "2" | "3"',
                                       "temperature": 0, "n_predict": 2}).encode())
    with urlopen(request, timeout=45) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise ValueError("model response exceeds 64 KiB")
    result = json.loads(data)
    content = result.get("content") if isinstance(result, dict) else None
    if not isinstance(content, str) or content.strip() not in ("2", "3"):
        raise ValueError("model returned an unknown skill")
    return {"2": "LOOK", "3": "HOLD"}[content.strip()]


def check_calibration(config):
    if config is None or not config.is_file():
        raise ValueError("physical survey requires an existing head calibration file")
    offsets = ast.literal_eval(fileDB(config).get("head_servo_offset_list", "None"))
    if (not isinstance(offsets, (list, tuple)) or len(offsets) != 3
            or any(type(offset) not in (int, float) or not isfinite(offset)
                   for offset in offsets)):
        raise ValueError("head_servo_offset_list requires three finite offsets")
    if abs(offsets[0]) + 15 > 90 or abs(offsets[1]) > 90 or abs(offsets[2] + 45) > 90:
        raise ValueError("survey would exceed calibrated servo travel")


def survey(executable, hardware, config):
    bus = QnxTransport() if hardware else SimTransport()
    configure(bus)
    head = None
    try:
        head = Robot([4, 6, 5], "head", [0, 0, 45], config or ROOT / "lab/missions/zero.conf")
        with subprocess.Popen([str(executable), "--frames", "LOOK"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as skill:
            try:
                for line in skill.stdout:
                    yaw = int(line)
                    if not -15 <= yaw <= 15:
                        raise ValueError("yaw outside survey envelope")
                    head.servo_move([yaw, 0, 45], speed=70)
                    skill.stdin.write("+")
                    skill.stdin.flush()
                    print(f"survey yaw={yaw}", flush=True)
                return skill.wait()
            finally:
                if skill.poll() is None:
                    skill.terminate()
    finally:
        try:
            if head is not None:
                head.servo_write_all([0, 0, 45])
        finally:
            bus.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, default=ROOT / "pidog-survey")
    parser.add_argument("--task", default="Look left and right in place.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--replay", choices=("LOOK", "HOLD"))
    source.add_argument("--model-port", type=int, default=8081)
    parser.add_argument("--hardware", action="store_true")
    parser.add_argument("--arm", action="store_true")
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    if not 1 <= args.model_port <= 65535 or not 1 <= len(args.task) <= 512:
        parser.error("use a valid model port and a task of 1 to 512 characters")
    if args.hardware and (not args.arm or args.replay or platform.system() != "QNX"):
        parser.error("physical motion requires QNX, a live model, --arm, and --config")

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        if args.hardware:
            check_calibration(args.config)
        intent = args.replay or choose_intent(args.model_port, args.task)
        print(f"intent={intent} source={'replay' if args.replay else 'llama-server'}", flush=True)
        if intent == "HOLD":
            return 2
        return survey(args.skill.resolve(strict=True), args.hardware, args.config)
    except KeyboardInterrupt:
        print("hold: interrupted", file=sys.stderr)
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as error:
        print(f"hold: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
