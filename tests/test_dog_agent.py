"""Exercise the PiDog tool-calling loop with a scripted model server and a fake dog."""

from contextlib import redirect_stdout
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab.missions import dog_agent


def scripted_model(test, calls):
    """Answer each chat request with the next scripted tool call and keep the requests."""
    requests = []
    calls = iter(calls)

    def respond(request, timeout):
        test.assertEqual(request.full_url, "http://127.0.0.1:8085/v1/chat/completions")
        test.assertGreater(timeout, 0)
        requests.append(json.loads(request.data))
        name, arguments = next(calls)
        call = {"id": f"call-{len(requests)}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)}}
        return io.BytesIO(json.dumps({"choices": [{"message": {"tool_calls": [call]}}]}).encode())
    return respond, requests


class FakeBody:
    def __init__(self):
        self.calls = []

    def indicate(self, _state):
        pass

    def __getattr__(self, name):
        if name not in dog_agent.TOOLS:
            raise AttributeError(name)

        def tool(**arguments):
            self.calls.append((name, arguments))
            return f"{name} done."
        return tool


class LoopTest(unittest.TestCase):
    def run_script(self, task, calls, **limits):
        respond, requests = scripted_model(self, calls)
        body = FakeBody()
        with patch.object(dog_agent, "urlopen", side_effect=respond), redirect_stdout(io.StringIO()):
            reply = dog_agent.run_task(task, dog_agent.model(8085), body, **limits)
        return reply, body.calls, requests

    def test_calls_tools_in_order_with_results(self):
        reply, calls, requests = self.run_script("Sit down and wag your tail three times.", [
            ("set_posture", {"posture": "sit"}), ("wag_tail", {"times": "3"}),
            ("finish", {"reply": "  I sat   and wagged. "})])
        self.assertEqual(reply, "I sat and wagged.")
        self.assertEqual(calls, [("set_posture", {"posture": "sit"}), ("wag_tail", {"times": 3})])
        for request in requests:
            self.assertEqual([tool["function"]["name"] for tool in request["tools"]], list(dog_agent.TOOLS))
            self.assertEqual(request["tool_choice"], "required")
            self.assertFalse(request["parallel_tool_calls"])
        self.assertEqual(requests[2]["messages"][-1],
                         {"role": "tool", "tool_call_id": "call-2", "content": "wag_tail done."})

    def test_walking_needs_a_request(self):
        reply, calls, requests = self.run_script("Fetch my slippers.", [
            ("walk", {"direction": "forward", "steps": 1}), ("finish", {"reply": "I cannot fetch."})])
        self.assertEqual(reply, "I cannot fetch.")
        self.assertEqual(calls, [])
        self.assertTrue(requests[1]["messages"][-1]["content"].startswith("Not done: walk and turn"))

    def test_motion_words(self):
        for task, expected in (("Walk forward two steps.", True), ("Turn left.", True),
                               ("Turn your head left.", False), ("Don't walk, just bark.", False),
                               ("Stay here and turn around.", False), ("Stop walking.", False),
                               ("Look around.", False)):
            with self.subTest(task=task):
                self.assertEqual(dog_agent.motion_requested(task), expected)

    def test_waiting_tools_need_a_request(self):
        self.assertIsNone(dog_agent.refusal("Wag when I pet you.", "wait_for_touch", 8))
        self.assertIn("petted", dog_agent.refusal("Wag your tail.", "wait_for_touch", 8))
        self.assertIsNone(dog_agent.refusal("Turn toward a clap.", "listen_for_sound", 8))
        self.assertIn("listen", dog_agent.refusal("Nod.", "listen_for_sound", 8))

    def test_gait_budget_is_per_task(self):
        reply, calls, requests = self.run_script("Walk forward, then keep walking.", [
            ("walk", {"direction": "forward", "steps": 2}), ("walk", {"direction": "forward", "steps": 4}),
            ("walk", {"direction": "backward", "steps": 1}), ("finish", {"reply": "Done."})], max_steps=3)
        self.assertEqual(reply, "Done.")
        self.assertEqual(calls, [("walk", {"direction": "forward", "steps": 2}),
                                 ("walk", {"direction": "forward", "steps": 1})])
        self.assertIn("gait cycles", requests[3]["messages"][-1]["content"])

    def test_repeated_call_stops(self):
        reply, calls, requests = self.run_script("Look left.", [("look", {"direction": "left"})] * 3)
        self.assertTrue(reply.startswith("Stopped: the model repeated"))
        self.assertEqual(len(calls), 2)
        self.assertIn("repeated your previous call", requests[2]["messages"][-1]["content"])

    def test_call_limit(self):
        reply, calls, _ = self.run_script("Nod and wag.", [
            ("head_gesture", {"gesture": "nod"}), ("wag_tail", {"times": 2})], max_calls=2)
        self.assertEqual(reply, "Stopped at the task's call or time limit.")
        self.assertEqual(len(calls), 2)

    def test_malformed_calls_hold(self):
        call = {"id": "call-1", "type": "function", "function": {"name": "wag_tail", "arguments": '{"times": 2}'}}
        bad = [
            {"tool_calls": []},
            {"tool_calls": [call, call]},
            {"tool_calls": [dict(call, function={"name": "bite", "arguments": "{}"})]},
            {"tool_calls": [dict(call, id="")]},
            {"tool_calls": [dict(call, function={"name": "wag_tail", "arguments": '{"times": 9}'})]},
            {"tool_calls": [dict(call, function={"name": "wag_tail", "arguments": '{"times": true}'})]},
            {"tool_calls": [dict(call, function={"name": "wag_tail", "arguments": '{"times": 2, "x": 1}'})]},
            {"tool_calls": [dict(call, function={"name": "look", "arguments": '{"direction": "behind"}'})]},
        ]
        for answer in bad:
            with self.subTest(answer=answer):
                with self.assertRaises(ValueError):
                    dog_agent.parse_call(answer)

    def test_oversized_or_empty_server_reply_holds(self):
        for body in (b"x" * 131073, b"{}", b'{"choices": []}', b'{"choices": [{"message": 3}]}'):
            with self.subTest(body=body[:30]), patch.object(dog_agent, "urlopen", return_value=io.BytesIO(body)):
                with self.assertRaises(ValueError):
                    dog_agent.chat(8085, [], 5)

    def test_replay_uses_the_same_checks(self):
        with redirect_stdout(io.StringIO()):
            reply = dog_agent.run_task("Wag.", dog_agent.replay([["wag_tail", {"times": 1}]]), FakeBody())
            self.assertEqual(reply, "Replay complete.")
            with self.assertRaises(ValueError):
                dog_agent.run_task("Wag.", dog_agent.replay([["wag_tail", {"times": 0}]]), FakeBody())
        with self.assertRaises(ValueError):
            dog_agent.load_replay('{"wag_tail": 1}')


class FakeDog:
    def __init__(self, distances=(80,), pitch=0.0, speak_error=None, touch="N", bearings=()):
        self.calls = []
        self.distances = list(distances)
        self.pitch, self.roll = pitch, 0.0
        self.speak_error = speak_error
        self.rgb_strip = SimpleNamespace(set_mode=lambda *a, **k: self.calls.append(("lights",) + a))
        self.dual_touch = SimpleNamespace(read=lambda: touch)
        bearings = list(bearings)
        self.ears = SimpleNamespace(isdetected=lambda: bool(bearings), read=lambda: bearings.pop(0))

    def speak(self, name, volume=100):
        if self.speak_error:
            raise OSError(self.speak_error)
        self.calls.append(("speak", name))

    def head_move(self, targets, pitch_comp=0, immediately=True, speed=50):
        self.calls.append(("head", targets[0], pitch_comp))

    def read_distance(self):
        return self.distances.pop(0) if len(self.distances) > 1 else self.distances[0]

    def do_action(self, name, step_count=1, speed=50, pitch_comp=0):
        self.calls.append(("action", name, step_count))

    def tail_move(self, targets, speed=50):
        self.calls.append(("tail", targets))

    def get_battery_voltage(self):
        return 7.9

    def wait_head_done(self):
        pass

    def wait_all_done(self):
        pass


def fake_presets():
    def preset(name):
        def run(dog, *_args, **_kwargs):
            dog.calls.append(("preset", name))
            if name == "bark":
                dog.speak("single_bark_1")
        return run
    names = ("sit_2_stand", "nod", "shake_head_smooth", "push_up", "bark", "hand_shake",
             "high_five", "stretch", "howling", "scratch")
    return SimpleNamespace(**{name: preset(name) for name in names})


class BodyTest(unittest.TestCase):
    def body(self, **dog):
        dog = FakeDog(**dog)
        return dog_agent.PidogBody(dog, fake_presets(), settle=0), dog

    def actions(self, dog):
        return [call[1] for call in dog.calls if call[0] in ("action", "preset")]

    def test_walk_stands_then_stops_at_an_obstacle(self):
        body, dog = self.body(distances=(80, 20))
        self.assertEqual(body.walk("forward", 3),
                         "Stopped after 1 of 3 steps: obstacle at 20 cm. PiDog is standing.")
        self.assertEqual(self.actions(dog), ["sit_2_stand", "forward"])

    def test_missing_echo_stops_forward_steps_only(self):
        body, dog = self.body(distances=(-1,))
        self.assertIn("no echo", body.walk("forward", 2))
        self.assertNotIn("forward", self.actions(dog))
        self.assertTrue(body.walk("backward", 2).startswith("Walked backward 2 steps."))

    def test_tilted_body_refuses_to_walk(self):
        body, dog = self.body(pitch=30.0)
        self.assertTrue(body.walk("forward", 1).startswith("Refused: body tilted 30 degrees."))
        self.assertNotIn("forward", self.actions(dog))

    def test_silent_trick_is_reported(self):
        body, _ = self.body(speak_error="no playback route")
        self.assertIn("(no sound: no audio route)", body.trick("bark"))
        body.dog.speak_error = None
        self.assertNotIn("no sound", body.trick("bark"))

    def test_handshake_sits_first(self):
        body, dog = self.body()
        body.trick("handshake")
        self.assertEqual(self.actions(dog), ["sit", "hand_shake"])
        self.assertEqual(body.posture, "sit")

    def test_sitting_head_compensates_pitch(self):
        body, dog = self.body()
        body.set_posture("sit")
        body.look("up")
        self.assertEqual(dog.calls[-1], ("head", [0, 0, 20], dog_agent.PidogBody.SIT_PITCH))

    def test_lights_and_status_colors(self):
        body, dog = self.body()
        body.set_lights("solid", "green")
        self.assertEqual(dog.calls[-1][:3], ("lights", "monochromatic", "green"))
        body.indicate("thinking")
        self.assertEqual(dog.calls[-1][:3], ("lights", "monochromatic", "green"))
        body.set_lights("off", "white")
        self.assertEqual(dog.calls[-1][:3], ("lights", "breath", "black"))
        body.indicate("thinking")
        self.assertEqual(dog.calls[-1][:3], ("lights", "listen", "yellow"))

    def test_touch_and_sound_direction(self):
        body, _ = self.body(touch="LS")
        self.assertEqual(body.wait_for_touch(1), "Petted with a slide from rear to front.")
        for bearing, side in ((0, "ahead"), (90, "right"), (180, "behind"), (270, "left")):
            with self.subTest(bearing=bearing):
                body, _ = self.body(bearings=[bearing])
                self.assertIn(f"Heard a sound {side}", body.listen_for_sound(1))

    def test_sensor_report(self):
        body, _ = self.body(distances=(42.4,))
        self.assertEqual(body.read_sensors(), "Distance ahead 42 cm. Head pads not touched. Battery 7.90 V. "
                         "Body pitch 0 degrees, roll 0 degrees. PiDog is lying down.")


if __name__ == "__main__":
    unittest.main()
