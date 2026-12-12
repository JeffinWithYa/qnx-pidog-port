"""Exercise the same C++17 CLI that ships on the target, using host fixtures."""

from pathlib import Path
import subprocess
import sys
import time


def main():
    executable = str(Path(sys.argv[1]).resolve())

    def run(*args, status=0, timeout=5):
        result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=timeout)
        if result.returncode != status:
            raise AssertionError((args, result.returncode, result.stderr))
        return result.stdout

    assert "rear=1 front=0" in run("touch")
    assert "42 cm" in run("sonar")
    assert run("battery").splitlines() == ["high=0x0c low=0x80", "adc=12*256+128=3200",
                                           "pin=3200/4095*3.3=2.5788 V", "battery=3*2.5788=7.736 V"]
    assert "accel=-16384,0,0 gyro=0,0,0" in run("imu")
    assert "raw=150 bearing=10 degrees" in run("ears")
    assert "ticks=307 wire=29 01 33" in run("pwm")
    assert "wire=30 00 00" + " 20" * 11 in run("lights")
    for args, expected in [
        ([], ["push_up", "forward", "forward", "look", "settle"]),
        (["--blocked"], ["push_up", "forward", "settle"]),
    ]:
        lines = run("capstone", *args).splitlines()
        completed = [line.split("=")[1] for line in lines if line.startswith("completed=")]
        assert completed == expected, lines
    run("--hardware", "pwm", status=2)
    run("--hardware", "lights", status=2)
    run("--hardware", "capstone", "--blocked", status=2)
    run("sonar", "--blocked", status=2)
    run("unknown", status=2)
    for scenario, reason, status in [("blocked", "obstacle", 0), ("no-echo", "no_echo", 1)]:
        output = run("guarded-forward", "--scenario", scenario, status=status)
        assert "event=moving" not in output and "frames=0" in output, output
        assert f"event=stopped reason={reason} " in output, output
    run("--hardware", "guarded-forward", "--scenario", "demo-obstacle", status=2)
    for scenario, seconds, reason in [("demo-obstacle", 5, "obstacle"), ("clear", 30, "deadline")]:
        started = time.monotonic()
        lines = run("guarded-forward", "--scenario", scenario, timeout=seconds + 5).splitlines()
        moving, stopped = (dict(field.split("=") for field in line.split()) for line in lines)
        # The guarded walk reserves its final 500 ms for the last frame's acknowledgement.
        assert time.monotonic() - started >= (seconds - 0.5 if reason == "deadline" else seconds)
        assert moving["event"] == "moving" and float(moving["range_cm"]) > 30
        assert stopped["event"] == "stopped" and stopped["reason"] == reason
        assert int(stopped["sample_ns"]) > int(moving["sample_ns"]) and int(stopped["frames"]) > 1
        if reason == "obstacle":
            assert float(stopped["range_cm"]) <= 30
    print("C++ peripheral probes, capstone, guarded walk and CLI checks passed")


if __name__ == "__main__":
    main()
