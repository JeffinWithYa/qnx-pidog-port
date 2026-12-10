"""Exercise the same C++17 CLI that ships on the target, using host fixtures."""

from pathlib import Path
import subprocess
import sys


def main():
    executable = str(Path(sys.argv[1]).resolve())

    def run(*args, status=0):
        result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=5)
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
    print("C++ peripheral probes, clear/blocked missions and CLI checks passed")


if __name__ == "__main__":
    main()
