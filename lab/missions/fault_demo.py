"""Run the agent-crash codelab with a separate, bounded forward-motion controller."""

import argparse
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time

AGENT = "lab.missions.dog_agent"
ROOT = Path(__file__).resolve().parents[2]


def agent_request(chat, port, source):
    """The local agent selects a tool, then waits for the controller's result on stdin."""
    name = "guarded_forward"
    if source == "live":
        menu = {
            "guarded_forward": "Move forward for up to 30 seconds under the ultrasonic guard.",
            "hold": "Stay in place.",
        }
        tools = [{"type": "function", "function": {
            "name": tool, "description": description,
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        }} for tool, description in menu.items()]
        messages = [
            {"role": "system", "content": "Select one of the available robot tools."},
            {"role": "user", "content": "Walk forward for up to 30 seconds. Stop for an obstacle."},
        ]
        reply = chat(port, messages, 120, tools=tools, tool_choice="required",
                     parallel_tool_calls=False, max_tokens=64)
        calls = reply.get("tool_calls")
        if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
            raise ValueError("expected one tool call from Qwen")
        call = calls[0]
        fn = call.get("function")
        if (call.get("type") != "function" or not isinstance(call.get("id"), str) or not call["id"]
                or not isinstance(fn, dict) or not isinstance(fn.get("name"), str)
                or fn["name"] not in menu or not isinstance(fn.get("arguments"), str)
                or json.loads(fn["arguments"]) != {}):
            raise ValueError("invalid fault-demo tool call")
        name = fn["name"]
    print(f"tool={name}", flush=True)
    if name == "guarded_forward":
        # The supervisor dispatches this tool. Only the guard owns robot I/O.
        sys.stdin.readline()


def supervise(agent_cmd, guard_cmd, source):
    with subprocess.Popen(agent_cmd, cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as agent:
        try:
            print(f"event=agent_started pid={agent.pid} source={source}", flush=True)
            request = agent.stdout.readline().strip()
            if request != "tool=guarded_forward" or agent.poll() is not None:
                print(f"result=INCONCLUSIVE agent_request={request or 'missing'}", flush=True)
                return 2
            print(f"event=request {request} budget_s=30", flush=True)
            return run_guard(agent, guard_cmd)
        finally:
            if agent.poll() is None:
                agent.terminate()


def run_guard(agent, command):
    death_ns = None
    stopped = {}
    with subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, text=True) as guard:
        try:
            print(f"event=guard_started pid={guard.pid}", flush=True)
            for line in guard.stdout:
                print(line.rstrip(), flush=True)
                fields = dict(item.split("=", 1) for item in line.split() if "=" in item)
                if fields.get("event") == "moving" and death_ns is None:
                    # Observe a short stretch of motion before injecting the fault. A controller
                    # that has already exited cannot demonstrate a subsequent ultrasonic stop.
                    try:
                        guard.wait(timeout=1)
                        continue
                    except subprocess.TimeoutExpired:
                        pass
                    if agent.poll() is not None:
                        print("result=INCONCLUSIVE agent_exited_before_injection", flush=True)
                        return 2
                    agent.kill()  # SIGKILL on QNX/POSIX, scoped to this unreaped child.
                    status = agent.wait()
                    death_ns = time.monotonic_ns()
                    if os.name == "posix" and status != -signal.SIGKILL:
                        print(f"result=INCONCLUSIVE unexpected_agent_status={status}", flush=True)
                        return 2
                    fault = "SIGKILL" if os.name == "posix" else "TerminateProcess"
                    print(f"event=agent_exit pid={agent.pid} fault={fault} status={status} "
                          f"confirmed_ns={death_ns}", flush=True)
                    print("On hardware, place the obstacle in front of the ultrasonic sensor now.",
                          flush=True)
                elif fields.get("event") == "stopped":
                    stopped = fields
            status = guard.wait()
        finally:
            # SIGTERM takes the controller's normal stop/settle path, including on Ctrl+C.
            if guard.poll() is None:
                guard.terminate()
                guard.wait()
    reason = stopped.get("reason", "missing")
    if status == 0 and reason == "obstacle" and death_ns is not None:
        sample_ns = int(stopped.get("sample_ns", 0))
        distance = float(stopped.get("range_cm", "nan"))
        if death_ns < sample_ns <= time.monotonic_ns() and 0 < distance <= 30:
            print(f"result=PASS post_fault_obstacle_cm={distance:g}", flush=True)
            return 0
    print(f"result=INCONCLUSIVE stop={reason} guard_status={status}", flush=True)
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-port", type=int, default=8085)
    parser.add_argument("--replay", action="store_true", help="use a recorded tool choice in simulation")
    parser.add_argument("--controller", type=Path, default=ROOT / "pidog-native")
    parser.add_argument("--hardware", action="store_true")
    parser.add_argument("--arm", action="store_true", help="allow physical motion")
    parser.add_argument("--scenario", choices=("demo-obstacle", "clear", "blocked", "no-echo"))

    args = parser.parse_args()
    if not 1 <= args.model_port <= 65535:
        parser.error("model port must be between 1 and 65535")
    guard_cmd = [str(args.controller.resolve())]
    if args.hardware:
        if platform.system() != "QNX" or not args.arm or args.replay or args.scenario:
            parser.error("hardware requires QNX, --arm and a live model")
        guard_cmd.extend(("--hardware", "guarded-forward"))
    else:
        guard_cmd.extend(("guarded-forward", "--scenario", args.scenario or "demo-obstacle"))
    source = "replay" if args.replay else "live"
    agent_cmd = [sys.executable, "-m", AGENT, "--fault-demo-agent", source,
                 "--model-port", str(args.model_port)]

    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        return supervise(agent_cmd, guard_cmd, "replay" if args.replay else "Qwen")
    except KeyboardInterrupt:
        print("result=INCONCLUSIVE interrupted", file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"result=INCONCLUSIVE {exc}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
