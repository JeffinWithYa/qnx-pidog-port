"""Exercise the model boundary and the local C++ survey without robot hardware."""

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab.missions import agent


class PlannerTest(unittest.TestCase):
    def test_local_grammar_and_answer(self):
        def respond(request, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:8085/completion")
            self.assertEqual(json.loads(request.data)["grammar"], 'root ::= "2" | "3"')
            self.assertGreater(timeout, 0)
            return io.BytesIO(b'{"content":" 2"}')

        with patch.object(agent, "urlopen", side_effect=respond):
            self.assertEqual(agent.choose_intent(8085, "Look left and right."), "LOOK")

    def test_survey_defaults_to_the_tool_server(self):
        with patch.object(sys, "argv", ["agent.py"]), patch.object(agent.signal, "signal"), \
                patch.object(agent, "choose_intent", return_value="HOLD") as choose, \
                patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(agent.main(), 2)
        choose.assert_called_once_with(8085, "Look left and right in place.")

    def test_malformed_outputs_hold(self):
        for body in (b'{"content":"turn 45"}', b'{"content":2}', b'[]', b'{}', b'x' * 65537):
            with self.subTest(body=body[:40]), patch.object(agent, "urlopen", return_value=io.BytesIO(body)):
                with self.assertRaises(ValueError):
                    agent.choose_intent(8085, "Look around.")

    def test_calibration_must_cover_whole_sweep(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = Path(temporary) / "head.conf"
            for offsets in ("None", "[1, 2]", "[76, 0, 0]", "[0, 0, 46]"):
                with self.subTest(offsets=offsets):
                    config.write_text("head_servo_offset_list = " + offsets)
                    with self.assertRaises(ValueError):
                        agent.check_calibration(config)
            config.write_text("head_servo_offset_list = [-2, 1, 4]")
            agent.check_calibration(config)

    def test_replay_cannot_arm(self):
        result = subprocess.run([sys.executable, str(Path(agent.__file__)), "--replay", "LOOK",
                                 "--hardware", "--arm"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("survey yaw=", result.stdout)


@unittest.skipUnless(os.name == "posix" and shutil.which("c++"), "requires a POSIX C++17 host compiler")
class SurveyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.skill = Path(temporary.name) / "survey"
        subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(agent.ROOT / "lab/missions/survey.cpp"), "-o", str(cls.skill)], check=True)

    def test_simulated_sweep(self):
        result = subprocess.run([sys.executable, agent.__file__, "--skill", str(self.skill),
                                 "--replay", "LOOK"], capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["intent=LOOK source=replay", "survey yaw=-15",
                                                     "survey yaw=15", "survey yaw=0"])

    def test_rejects_other_tasks(self):
        for intent in ("HOLD", "WALK"):
            result = subprocess.run([self.skill, intent], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")

    def test_failure_stops_before_next_frame(self):
        for receipt in ("!", ""):
            with self.subTest(receipt=receipt):
                result = subprocess.run([self.skill, "--frames", "LOOK"], input=receipt,
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "-15\n")

    def test_unresponsive_adapter(self):
        with subprocess.Popen([self.skill, "--frames", "LOOK"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as skill:
            self.assertEqual(skill.stdout.readline(), "-15\n")
            self.assertEqual(skill.wait(timeout=5), 2)
            self.assertEqual(skill.stdout.read(), "")


if __name__ == "__main__":
    unittest.main()
