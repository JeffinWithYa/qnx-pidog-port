"""Exercise the local agent handshake and the ordering required for a fault-demo pass."""

from contextlib import redirect_stdout
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from lab.missions import fault_demo


class FaultDemoTest(unittest.TestCase):
    def test_agent_offers_only_bounded_forward_and_hold(self):
        for name in ("guarded_forward", "hold"):
            call = {"type": "function", "id": "42",
                    "function": {"name": name, "arguments": "{}"}}
            chat = Mock(return_value={"tool_calls": [call]})
            output = io.StringIO()
            with redirect_stdout(output), patch("sys.stdin", io.StringIO("stopped\n")):
                fault_demo.agent_request(chat, 8085, "live")
            self.assertEqual(output.getvalue().strip(), "tool=" + name)
            menu = chat.call_args.kwargs["tools"]
            self.assertEqual({tool["function"]["name"] for tool in menu}, {"guarded_forward", "hold"})
            call["function"]["arguments"] = json.dumps({"seconds": 999})
            with self.assertRaises(ValueError):
                fault_demo.agent_request(chat, 8085, "live")

    def test_refused_request_never_starts_guard(self):
        declined = [sys.executable, "-c", "print('tool=hold')"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(fault_demo.supervise(declined, ["nonexistent-controller"], "test"), 2)

    def test_buffered_pre_crash_obstacle_is_inconclusive(self):
        # The controller's stdout can be read after waitpid even for an older sonar sample.
        guard = [sys.executable, "-c", (
            "import time\n"
            "old = time.monotonic_ns()\n"
            "print('event=moving', flush=True)\n"
            "time.sleep(1.6)\n"
            "print(f'event=stopped reason=obstacle sample_ns={old} range_cm=10')"
        )]
        agent = [sys.executable, "-m", fault_demo.AGENT, "--fault-demo-agent", "replay"]
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(fault_demo.supervise(agent, guard, "replay"), 2)
        self.assertIn("event=agent_exit", out.getvalue())
        self.assertIn("result=INCONCLUSIVE stop=obstacle", out.getvalue())

    def test_replay_cannot_arm_hardware(self):
        run = subprocess.run([sys.executable, "-m", fault_demo.__name__, "--replay",
                              "--hardware", "--arm"], cwd=fault_demo.ROOT,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertNotIn("event=guard_started", run.stdout)
