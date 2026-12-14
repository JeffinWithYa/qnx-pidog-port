"""Check the orchard simulation on a dedicated domain after sourcing both setup files."""
from pathlib import Path
import os
import signal
import subprocess
import tempfile

COMMAND = ["ros2", "run", "qnx_robot_mission", "patrol_sim"]


def exercise(scene, expected, success):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dog.log"
        with path.open("w") as log:
            server = subprocess.Popen(["./install/lib/qnx_robot_mission/patrol_sim", "pidog", *scene],
                                      stdout=log, stderr=subprocess.STDOUT)
            try:
                car = subprocess.run([*COMMAND, "picar"], text=True, timeout=34,
                                     capture_output=True)
            finally:
                server.send_signal(signal.SIGINT)
                server.wait(timeout=6)
        dog = path.read_text()
        transcript = car.stdout + car.stderr + dog
        print(scene or ["default"], car.stdout.strip(), sep="\n", flush=True)
        assert "SHM Transport" not in transcript, "Check the Fast DDS profile"
        assert car.stdout.count("t=20s call_pidog()") == 1
        assert dog.count("PiDog received inspect_orchard") == 1
        assert (car.returncode == 0) == success
        assert expected in car.stdout, transcript
        if success:
            assert dog.count("howl=1") == 1 and dog.index("sit\n") < dog.index("howl=1")
            assert dog.count("travel_forward(") == 1
            if not scene:
                assert "seated sonar=135 cm" in dog and "travel_forward(distance_cm=125)" in dog
                assert dog.count("gait=10 cm") == 12
                assert "gait=5 cm, estimated gap=10 cm" in dog
            if scene == ["--range-cm", "12"]:
                assert "skip walking" in dog and "gait=" not in dog
        else:
            assert all(line not in dog for line in ("travel_forward(", "gait=", "howl=1"))


if __name__ == "__main__":
    profile = Path(__file__).resolve().parent / "fastdds-qnx.xml"
    os.environ["FASTRTPS_DEFAULT_PROFILES_FILE"] = str(profile)
    os.environ["RMW_IMPLEMENTATION"] = "rmw_fastrtps_cpp"
    os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "SUBNET"
    os.environ.pop("ROS_STATIC_PEERS", None)
    os.environ["ROS_DOMAIN_ID"] = os.environ.get("PATROL_TEST_DOMAIN", "73")
    exercise([], "SUCCESS: PiDog walked 125 cm", True)
    exercise(["--range-cm", "85"], "SUCCESS: PiDog walked 75 cm", True)
    exercise(["--range-cm", "12"], "SUCCESS: PiDog walked 0 cm", True)
    exercise(["--no-echo"], "HOLD: no sonar echo", False)
    exercise(["--no-deer"], "HOLD: deer not confirmed", False)
    exercise(["--range-cm", "301"], "HOLD: range outside", False)
    print("PASS ROS 2 patrol, handoff, travel, response and hold scenarios")
