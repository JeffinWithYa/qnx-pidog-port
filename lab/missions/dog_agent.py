"""Give PiDog a typed task. A local Qwen model calls PiDog tools one at a time on QNX."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import re
import signal
import sys
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

COLORS = ["white", "red", "yellow", "green", "blue", "cyan", "magenta", "pink"]
TOOLS = {
    "set_posture": ("Stand up, sit down or lie down.",
                    {"posture": {"type": "string", "enum": ["stand", "sit", "lie"]}}),
    "walk": ("Walk forward or backward for a few gait cycles, only when asked to walk. "
             "Forward steps need a clear path.",
             {"direction": {"type": "string", "enum": ["forward", "backward"]},
              "steps": {"type": "integer", "minimum": 1, "maximum": 4}}),
    "turn": ("Turn the body left or right on the spot for a few gait cycles, only when asked to turn.",
             {"direction": {"type": "string", "enum": ["left", "right"]},
              "steps": {"type": "integer", "minimum": 1, "maximum": 4}}),
    "look": ("Turn the head to look left, right, up, down or straight ahead.",
             {"direction": {"type": "string", "enum": ["left", "right", "up", "down", "ahead"]}}),
    "look_around": ("Sweep the head left, right and ahead, measuring the distance in each direction.", {}),
    "head_gesture": ("Nod yes, shake the head no, or tilt the head curiously.",
                     {"gesture": {"type": "string", "enum": ["nod", "shake", "tilt"]}}),
    "wag_tail": ("Wag the tail a number of times.",
                 {"times": {"type": "integer", "minimum": 1, "maximum": 6}}),
    "trick": ("Perform a trick.",
              {"name": {"type": "string", "enum": ["push_up", "stretch", "bark", "howl",
                                                   "handshake", "high_five", "scratch"]}}),
    "set_lights": ("Set the chest light pattern and color. Use style off to turn them off.",
                   {"style": {"type": "string", "enum": ["breath", "boom", "bark", "solid", "off"]},
                    "color": {"type": "string", "enum": COLORS}}),
    "read_sensors": ("Read the distance ahead, the head touch pads, the battery voltage and body tilt.", {}),
    "wait_for_touch": ("Wait for someone to pet the touch pads on the head.",
                       {"seconds": {"type": "integer", "minimum": 1, "maximum": 20}}),
    "listen_for_sound": ("Wait for a loud sound such as a clap and report which side it came from.",
                         {"seconds": {"type": "integer", "minimum": 1, "maximum": 10}}),
    "finish": ("End the task. In reply, tell the person in the first person what you did, "
               "or why you could not do it.",
               {"reply": {"type": "string", "maxLength": 160}}),
}
LOCOMOTION = {"walk", "turn"}
SYSTEM = ("You are PiDog, a small four-legged robot dog. Carry out the person's request by calling "
          "only the tools it needs, one per turn, in the order asked. Read each tool result before "
          "the next call. Call finish with a short reply when the request is done or the tools "
          "cannot do it.")


def tool_schema(name):
    description, properties = TOOLS[name]
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": list(properties)}}}


def check_arguments(name, arguments):
    properties = TOOLS[name][1]
    if not isinstance(arguments, dict) or set(arguments) != set(properties):
        raise ValueError(f"{name}() expects arguments {sorted(properties)}")
    checked = {}
    for key, rule in properties.items():
        value = arguments[key]
        if rule["type"] == "integer":
            # Some chat templates deliver every parameter as text.
            if isinstance(value, str) and re.fullmatch(r"\d{1,3}", value.strip()):
                value = int(value)
            if type(value) is not int or not rule["minimum"] <= value <= rule["maximum"]:
                raise ValueError(f"{name}() {key} must be {rule['minimum']} to {rule['maximum']}")
        elif "enum" in rule:
            if value not in rule["enum"]:
                raise ValueError(f"{name}() {key} must be one of {rule['enum']}")
        elif isinstance(value, str):
            value = " ".join(value.split())[:rule["maxLength"]]
        else:
            raise ValueError(f"{name}() {key} must be text")
        checked[key] = value
    return checked


def chat(port, messages, timeout, **options):
    request = Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                      json.dumps(dict(messages=messages, temperature=0, **options)).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        data = response.read(131073)
    if len(data) > 131072:
        raise ValueError("model response exceeds 128 KiB")
    data = json.loads(data)
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("model server returned no choice")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ValueError("model server returned no message")
    return message


def parse_call(answer):
    calls = answer.get("tool_calls") or []
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("expected one tool call for this turn")
    call = calls[0]
    fn = call.get("function", {})
    if (call.get("type") != "function" or not isinstance(call.get("id"), str) or not call["id"]
            or not isinstance(fn, dict) or fn.get("name") not in TOOLS
            or not isinstance(fn.get("arguments"), str)):
        raise ValueError("invalid or unknown tool call")
    arguments = check_arguments(fn["name"], json.loads(fn["arguments"] or "{}"))
    return {"role": "assistant", "content": "", "tool_calls": [call]}, fn["name"], arguments, call["id"]


def model(port):
    # Every request offers the same tools. Qwen3.5 keeps recurrent state, so llama-server can
    # only reuse a cached prompt from a saved checkpoint near the end; a different tool list
    # would change the prompt early and force the whole prompt to be processed again.
    tools = [tool_schema(name) for name in TOOLS]
    system = {"role": "system", "content": SYSTEM}

    def decide(messages, timeout):
        answer = chat(port, messages, timeout, tools=tools, tool_choice="required",
                      parallel_tool_calls=False, max_tokens=128)
        return parse_call(answer)

    def warm():
        chat(port, [system, {"role": "user", "content": "Hello."}], 180, tools=tools, max_tokens=1)
    decide.source = "Qwen"
    decide.warm = warm
    return decide


def replay(calls):
    """Feed recorded calls through the same validation as live model output."""
    calls = iter(calls)

    def decide(_messages, _timeout):
        try:
            name, arguments = next(calls)
        except StopIteration:
            name, arguments = "finish", {"reply": "Replay complete."}
        call = {"id": f"replay-{time.monotonic_ns()}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)}}
        return parse_call({"tool_calls": [call]})
    decide.source = "Replay"
    return decide


def motion_requested(task):
    # Walking and turning need an affirmative movement instruction.
    words = task.lower().replace("’", "'")
    return (bool(re.search(r"\b(walk|step|steps|come|forward|backward|backwards|back up|"
                           r"turn(?! (your |the )?head)|spin|trot|approach|explore|patrol)\b", words))
            and not re.search(r"\b(don't|dont|do not|never|stay|stationary|parked)\b|^stop\b", words))


def refusal(task, name, steps_left):
    """Explain why a tool is held for this task, or return None when it may run."""
    reason = None
    if name in LOCOMOTION:
        if not motion_requested(task):
            reason = "walk and turn need a request to walk or turn, so PiDog stayed in place"
        elif steps_left <= 0:
            reason = "this task has used all of its gait cycles, so PiDog stayed in place"
    elif name == "wait_for_touch" and not re.search(
            r"\b(pet|pets|petting|touch|touches|touched|stroke|pat)\b", task, re.I):
        reason = "wait for touch only when the person asks to be petted"
    elif name == "listen_for_sound" and not re.search(
            r"\b(clap|claps|clapping|sound|noise|hear|listen|loud)\b", task, re.I):
        reason = "listen for a sound only when the person asks you to listen"
    return reason and f"Not done: {reason}. Use another tool, or call finish to explain."


def describe(name, arguments):
    return f"{name}(" + ", ".join(f"{key}={json.dumps(value)}" for key, value in arguments.items()) + ")"


def count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def run_task(task, decide, body, *, budget=150, max_calls=8, max_steps=8):
    task = task.strip()
    if not task or len(task) > 320 or not any(ch.isalpha() for ch in task):
        raise ValueError("expected a short instruction")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]
    deadline = time.monotonic() + budget
    steps_left = max_steps
    previous, repeats = None, 0
    for _ in range(max_calls):
        left = deadline - time.monotonic()
        if left <= 0:
            break
        body.indicate("thinking")
        started = time.monotonic()
        answer, name, arguments, call_id = decide(messages, min(60, left))
        print(f"{getattr(decide, 'source', 'Model')} called {describe(name, arguments)} "
              f"({time.monotonic() - started:.2f}s)", flush=True)
        messages.append(answer)
        if name == "finish":
            return arguments["reply"] or "Done."
        repeats = repeats + 1 if (name, arguments) == previous else 0
        previous = (name, arguments)
        if repeats >= 2:
            return "Stopped: the model repeated the same call three times."
        result = refusal(task, name, steps_left)
        if result is None:
            if name in LOCOMOTION:
                arguments = dict(arguments, steps=min(arguments["steps"], steps_left))
                steps_left -= arguments["steps"]
            result = getattr(body, name)(**arguments)
        if repeats:
            result += " That repeated your previous call. Call finish if the request is done."
        print(f"Tool result: {result}", flush=True)
        messages.append({"role": "tool", "tool_call_id": call_id, "content": result})
    return "Stopped at the task's call or time limit."


class PidogBody:
    """PiDog tools built on the upstream Pidog API and its preset actions."""

    SIT_PITCH = -35
    HEAD = {"left": [40, 0, 0], "right": [-40, 0, 0], "up": [0, 0, 20],
            "down": [0, 0, -25], "ahead": [0, 0, 0]}
    WORDS = {"stand": "standing", "sit": "sitting", "lie": "lying down"}

    def __init__(self, dog, presets, *, clearance=30.0, settle=0.2, tilt_limit=25.0):
        self.dog = dog
        self.presets = presets
        self.clearance = clearance
        self.settle = settle
        self.tilt_limit = tilt_limit
        self.posture = "lie"  # Pidog() starts in its lying pose.
        self.user_lights = False
        self.sound_error = None
        speak = dog.speak

        def quiet_speak(name, volume=100):
            # The PiDog image may have no playback route; motions continue without sound.
            try:
                return speak(name, volume)
            except OSError as error:
                self.sound_error = str(error)
                return False
        dog.speak = quiet_speak

    def _state(self):
        return f"PiDog is {self.WORDS.get(self.posture, self.posture)}."

    def _pitch(self):
        return self.SIT_PITCH if self.posture == "sit" else 0

    def _head(self, yrp, speed=80):
        self.dog.head_move([yrp], pitch_comp=self._pitch(), immediately=True, speed=speed)
        self.dog.wait_head_done()

    def _distance(self):
        time.sleep(self.settle)
        cm = self.dog.read_distance()
        return cm if cm > 0 else None

    def _change_posture(self, posture):
        if posture == self.posture:
            return False
        if posture == "stand":
            self.presets.sit_2_stand(self.dog, speed=75)
        else:
            self.dog.do_action(posture, speed=70)
        self.posture = posture
        self._head(self.HEAD["ahead"])
        self.dog.wait_all_done()
        return True

    def _lights(self, style, color, brightness=0.5):
        if hasattr(self.dog, "rgb_strip"):
            self.dog.rgb_strip.set_mode(style, color, bps=1, brightness=brightness)

    def indicate(self, state):
        if not self.user_lights:
            self._lights(*{"thinking": ("listen", "yellow"), "idle": ("breath", "cyan")}[state])

    def set_posture(self, posture):
        if not self._change_posture(posture):
            return f"Already {self.WORDS[posture]}."
        return f"Now {self.WORDS[posture]}."

    def walk(self, direction, steps):
        stood = self._change_posture("stand")
        tilt = max(abs(self.dog.pitch), abs(self.dog.roll))
        if tilt > self.tilt_limit:
            return f"Refused: body tilted {tilt:.0f} degrees. {self._state()}"
        done = 0
        for _ in range(steps):
            if direction == "forward":
                cm = self._distance()
                if cm is None or cm < self.clearance:
                    seen = "no echo" if cm is None else f"obstacle at {cm:.0f} cm"
                    return f"Stopped after {done} of {count(steps, 'step')}: {seen}. {self._state()}"
            self.dog.do_action(direction, step_count=1, speed=98)
            self.dog.wait_all_done()
            done += 1
        return ("Stood up, then w" if stood else "W") + f"alked {direction} {count(done, 'step')}. {self._state()}"

    def turn(self, direction, steps):
        stood = self._change_posture("stand")
        self.dog.do_action(f"turn_{direction}", step_count=steps, speed=98)
        self.dog.wait_all_done()
        return ("Stood up, then t" if stood else "T") + f"urned {direction} {count(steps, 'step')}. {self._state()}"

    def look(self, direction):
        self._head(self.HEAD[direction])
        cm = self._distance() if direction in ("left", "right", "ahead") else None
        seen = f" Distance that way: {cm:.0f} cm." if cm else ""
        return f"Looking {direction}.{seen} {self._state()}"

    def look_around(self):
        seen = []
        for side in ("left", "right", "ahead"):
            self._head(self.HEAD[side], speed=70)
            cm = self._distance()
            seen.append(f"{side} {cm:.0f} cm" if cm else f"{side} no echo")
        return "Looked around: " + ", ".join(seen) + f". {self._state()}"

    def head_gesture(self, gesture):
        if gesture == "nod":
            self.presets.nod(self.dog, pitch_comp=self._pitch(), amplitude=20, step=2, speed=90)
        elif gesture == "shake":
            self.presets.shake_head_smooth(self.dog, pitch_comp=self._pitch(), amplitude=35, speed=90)
        else:
            self.dog.do_action("tilting_head", speed=80, pitch_comp=self._pitch())
        self.dog.wait_all_done()
        self._head(self.HEAD["ahead"])
        return f"Did a head {gesture}. {self._state()}"

    def wag_tail(self, times):
        self.dog.do_action("wag_tail", step_count=times, speed=100)
        self.dog.wait_all_done()
        self.dog.tail_move([[0]], speed=80)
        self.dog.wait_all_done()
        return f"Wagged the tail {count(times, 'time')}. {self._state()}"

    def trick(self, name):
        dog, presets = self.dog, self.presets
        self.sound_error = None
        if name == "push_up":
            self._change_posture("stand")
            presets.push_up(dog, speed=80)
            dog.do_action("stand", speed=80)
        elif name == "bark":
            presets.bark(dog, [0, 0, 0], pitch_comp=self._pitch())
        elif name in ("handshake", "high_five"):
            self._change_posture("sit")
            (presets.hand_shake if name == "handshake" else presets.high_five)(dog)
        else:
            {"stretch": presets.stretch, "howl": presets.howling, "scratch": presets.scratch}[name](dog)
            self.posture = "sit"
        dog.wait_all_done()
        self._head(self.HEAD["ahead"])
        quiet = " (no sound: no audio route)" if self.sound_error else ""
        return f"Did the {name.replace('_', ' ')} trick{quiet}. {self._state()}"

    def set_lights(self, style, color):
        if not hasattr(self.dog, "rgb_strip"):
            return "The chest lights are unavailable."
        self.user_lights = style != "off"
        if style == "off":
            self._lights("breath", "black")
            return "Chest lights off."
        self._lights({"solid": "monochromatic"}.get(style, style), color, brightness=0.6)
        return f"Chest lights set to {color} {style}."

    def _touch(self):
        reading = self.dog.dual_touch.read() if hasattr(self.dog, "dual_touch") else "N"
        return {"N": None, "L": "rear pad", "R": "front pad",
                "LS": "a slide from rear to front", "RS": "a slide from front to rear"}.get(reading)

    def read_sensors(self):
        cm = self._distance()
        touch = self._touch()
        parts = [f"Distance ahead {cm:.0f} cm." if cm else "No echo ahead.",
                 f"Head touch: {touch}." if touch else "Head pads not touched."]
        try:
            parts.append(f"Battery {self.dog.get_battery_voltage():.2f} V.")
        except OSError as error:
            parts.append(f"Battery unavailable ({error}).")
        parts.append(f"Body pitch {round(self.dog.pitch)} degrees, roll {round(self.dog.roll)} degrees.")
        return " ".join(parts) + f" {self._state()}"

    def wait_for_touch(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            touch = self._touch()
            if touch:
                return f"Petted on the {touch}." if "pad" in touch else f"Petted with {touch}."
            time.sleep(0.02)
        return f"Nobody touched the head pads within {seconds} s. {self._state()}"

    def listen_for_sound(self, seconds):
        ears = getattr(self.dog, "ears", None)
        if ears is None:
            return "The sound direction sensor is unavailable."
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ears.isdetected():
                bearing = ears.read()
                if bearing < 0:
                    continue
                side = ("ahead" if bearing <= 20 or bearing >= 340 else "right" if bearing < 160
                        else "behind" if bearing <= 200 else "left")
                return f"Heard a sound {side} (bearing {bearing} degrees). {self._state()}"
            time.sleep(0.02)
        return f"No loud sound within {seconds} s. {self._state()}"


@contextmanager
def pidog_body(hardware, clearance):
    from qnx_pidog.hat import configure
    if hardware:
        from qnx_pidog.transport import QnxTransport
        bus = QnxTransport()
    else:
        from qnx_pidog.sim import SimTransport
        bus = SimTransport()
    configure(bus)
    from pidog import Pidog
    from pidog import preset_actions
    dog = Pidog()
    try:
        body = PidogBody(dog, preset_actions, clearance=clearance, settle=0.2 if hardware else 0)
        body.indicate("idle")
        yield body
    finally:
        dog.close()


def load_replay(text):
    data = json.loads(Path(text).read_text(encoding="utf-8") if text.endswith(".json") else text)
    if not isinstance(data, list) or not all(isinstance(item, list) and len(item) == 2 for item in data):
        raise ValueError('replay expects [["tool", {arguments}], ...]')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", action="store_true", help="move the physical PiDog")
    parser.add_argument("--config", type=Path, help="servo calibration file (default ~/.config/pidog/pidog.conf)")
    parser.add_argument("--model-port", type=int, default=8085)
    parser.add_argument("--fault-demo-agent", choices=("live", "replay"),
                        help="request the guarded-forward demo tool through the supervisor")
    parser.add_argument("--task", help="run one task and exit")
    parser.add_argument("--replay", help='JSON list of tool calls, or a .json file, used instead of the model')
    parser.add_argument("--budget", type=int, choices=range(10, 301), default=150, metavar="SECONDS")
    parser.add_argument("--max-calls", type=int, choices=range(1, 17), default=8, metavar="N")
    parser.add_argument("--max-steps", type=int, choices=range(0, 17), default=8, metavar="N",
                        help="gait cycles allowed per task")
    parser.add_argument("--clearance", type=float, default=30.0, help="minimum echo before a forward step, cm")
    args = parser.parse_args()
    if args.fault_demo_agent:
        from lab.missions.fault_demo import agent_request
        try:
            return agent_request(chat, args.model_port, args.fault_demo_agent)
        except (OSError, ValueError) as error:
            raise SystemExit(f"Agent held: {error}") from None
    if not 1 <= args.model_port <= 65535 or not 15 <= args.clearance <= 200:
        parser.error("use a valid model port and a clearance of 15 to 200 cm")
    if args.hardware and platform.system() != "QNX":
        parser.error("--hardware runs on the QNX PiDog")
    if args.replay and not args.task:
        parser.error("--replay needs a --task to record")
    if args.config:
        os.environ["PIDOG_CONFIG"] = str(args.config.resolve(strict=True))
    decide = replay(load_replay(args.replay)) if args.replay else model(args.model_port)

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        if hasattr(decide, "warm"):
            print("Loading the tool prompt into the model cache...", flush=True)
            started = time.monotonic()
            decide.warm()
            print(f"Model ready ({time.monotonic() - started:.0f}s).", flush=True)
        with pidog_body(args.hardware, args.clearance) as body:
            print("PiDog is ready" + (" (hardware)." if args.hardware else " (simulated Robot HAT)."), flush=True)
            while True:
                task = args.task if args.task is not None else input("PiDog task> ")
                try:
                    print(f"Task: {task.strip()}", flush=True)
                    print("PiDog: " + run_task(task, decide, body, budget=args.budget,
                                               max_calls=args.max_calls, max_steps=args.max_steps),
                          flush=True)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    if args.task is not None:
                        raise
                    print(f"Hold: {error}", flush=True)
                finally:
                    body.dog.body_stop()
                    body.indicate("idle")
                if args.task is not None:
                    return 0
    except (KeyboardInterrupt, EOFError):
        print("\nPiDog is lying down.", flush=True)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Hold: {error}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
