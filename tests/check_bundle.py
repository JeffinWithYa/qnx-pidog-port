"""Integration checks against a staged copy of the real upstream package."""

import json
from pathlib import Path
import os
import socket
import subprocess
import sys
import tempfile
from time import monotonic, sleep


def main():
    bundle = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(bundle))
    with tempfile.TemporaryDirectory() as directory:
        os.environ["PIDOG_CONFIG"] = str(Path(directory) / "pidog.conf")
        from pidog import Pidog
        from pidog.actions_dictionary import ActionDict
        from qnx_pidog.compat import action_names
        from qnx_pidog.codelab_motion import motion_dog, serve
        from qnx_pidog.hat import configure, pulse_ticks
        from qnx_pidog.sim import SimTransport
        from qnx_pidog.transport import ROOT

        assert ROOT == bundle, "the integration test must import the staged port"
        assert (bundle / "LICENSE.sunfounder").is_file()
        # Compare the standalone controller with the pinned kit when both are built.
        controller = Path(__file__).resolve().parents[1] / "build/pidog-native-host"
        if controller.is_file() and sys.platform == "linux":
            output = subprocess.check_output([controller, "gait"], text=True, timeout=5)
            frames, group = ActionDict().forward
            rows = output.splitlines()[1:]
            assert group == "legs" and len(rows) == len(frames) == 49
            for index, (row, expected) in enumerate(zip(rows, frames)):
                number, *angles = row.split(",")
                assert int(number) == index and len(angles) == len(expected) == 8
                for angle, target in zip(angles, expected):
                    assert abs(float(angle) - target) < 1e-6, (index, angle, target)
                    assert pulse_ticks(float(angle)) == pulse_ticks(target)
        missions = bundle / "lab/missions"
        for name in ("agent.py", "dog_agent.py", "fault_demo.py", "survey.cpp", "zero.conf",
                     "ros2/fastdds-qnx.xml", "ros2/UPSTREAM", "ros2/LICENSE", "ros2/qnx_robot_mission/CMakeLists.txt",
                     "ros2/check_patrol.py", "ros2/qnx_robot_mission/msg/MissionStatus.msg",
                     "ros2/qnx_robot_mission/src/mission_peer.cpp",
                     "ros2/qnx_robot_mission/src/patrol_sim.cpp"):
            assert (missions / name).is_file(), name
        assert not any(part in {"__pycache__", "build", "log", "install"}
                       for path in missions.rglob("*") for part in path.relative_to(missions).parts)
        Path(os.environ["PIDOG_CONFIG"]).write_text("tail_servo_offset_list = [2]\n", encoding="utf-8")
        bus = SimTransport()
        configure(bus)
        dog = Pidog()
        try:
            assert dog.tail.offset == [2.0]
            actions = action_names(ActionDict)
            assert len(actions) == 21, actions
            widths = {"legs": 8, "head": 3, "tail": 1}
            for name in actions:
                frames, group = dog.actions_dict[name]
                assert frames and all(len(frame) == widths[group] for frame in frames), name
            dog.do_action("turn_left", speed=100)
            dog.head_move([[25, 0, 10]], speed=90)
            dog.do_action("wag tail", speed=90)
            dog.wait_all_done()
            for register in (0x22, 0x24, 0x29):
                assert any(op == "send" and args[0] == 0x14 and args[1][0] == register
                           for op, *args in bus.transactions), hex(register)
            dog.set_legs([(-15, 95), (-15, 95), (5, 90), (5, 90)])
            dog.set_rpy(roll=3, pitch=2, yaw=-2)
            original_roll = dog.rpy[0]
            dog.set_rpy(yaw=0)
            assert dog.rpy[0] == original_roll
            assert len(dog.pose2legs_angle()) == 8
            dog.set_tail_offset([3])
            assert dog.tail.offset == [3.0]
            assert dog.tail.db.get("tail_servo_offset_list") == "[3.0]"
            assert dog.imu._sh3001_getimudata()[0][0] == -16384
            assert dog.read_distance() == 42
            bus.write_pin(27, False)
            assert dog.dual_touch.read() == "L"
            bus.write_pin(27, True)
            bus.write_pin(22, False)
            assert dog.dual_touch.read() == "LS"
            dog.rgb_strip.set_mode("monochromatic", "cyan", 1, 0.25)
            until = monotonic() + 1
            while monotonic() < until:
                if any(op == "send" and args[0] == 0x74 and len(args[1]) > 2
                       for op, *args in bus.transactions):
                    break
                sleep(0.02)
            else:
                raise AssertionError("RGB frame was not sent")
            assert dog.speak_block("angry")
        finally:
            dog.close()
            dog.close()
        assert not any(group.thread.is_alive() for group in dog._motion.values())
        # Older controller bundles use a one-byte socket protocol. Keep that adapter working.
        configure(SimTransport())
        controller, worker = socket.socketpair()
        with controller, worker:
            controller.settimeout(2)
            requests = b"PFFLWGGGS"
            controller.sendall(requests)
            staged_dog = motion_dog()
            assert not hasattr(staged_dog, "_sonar_stop")
            serve(worker, staged_dog)
            assert b"".join(controller.recv(1) for _ in requests) == requests
            assert staged_dog._closed
        # Raw level fixture + this saved accelerometer offset gives a calibrated
        # pitch over 25 degrees. The motion worker must withhold the gait frame.
        config = Path(os.environ["PIDOG_CONFIG"])
        original = config.read_text(encoding="utf-8")
        config.write_text(original + "\nimu_acc_offset = [0, 17000, 0]\nimu_gyro_offset = [0, 0, 0]\n",
                          encoding="utf-8")
        configure(SimTransport())
        controller, worker = socket.socketpair()
        with controller, worker:
            controller.settimeout(2)
            controller.sendall(b"WGS")
            serve(worker, motion_dog())
            assert b"".join(controller.recv(1) for _ in range(3)) == b"WTS"
        config.write_text(original, encoding="utf-8")
        # Recorded tool calls drive the agent's PiDog tools through upstream Pidog.
        calls = [["set_posture", {"posture": "sit"}], ["wag_tail", {"times": 2}], ["look_around", {}],
                 ["head_gesture", {"gesture": "nod"}], ["set_lights", {"style": "breath", "color": "blue"}],
                 ["trick", {"name": "bark"}], ["read_sensors", {}],
                 ["walk", {"direction": "forward", "steps": 1}], ["finish", {"reply": "Done."}]]
        result = subprocess.run(
            [sys.executable, str(missions / "dog_agent.py"), "--max-calls", "9", "--replay", json.dumps(calls),
             "--task", "Sit, wag, look around, nod, blue lights, bark, read sensors, walk forward one step."],
            capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr
        for expected in ("Tool result: Now sitting.", "Looked around: left 42 cm, right 42 cm, ahead 42 cm.",
                         "Battery 7.74 V.", "Stood up, then walked forward 1 step.", "PiDog: Done."):
            assert expected in result.stdout, (expected, result.stdout)
    print("Validated upstream motion, pose, calibration, touch, sonar, IMU, RGB, audio routing and agent tools.")


if __name__ == "__main__":
    main()
