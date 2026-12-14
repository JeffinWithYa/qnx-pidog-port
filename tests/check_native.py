"""Exercise the same C++17 CLI that ships on the target, using host fixtures."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


def main():
    executable = str(Path(sys.argv[1]).resolve())

    def run(*args, status=0, timeout=5, env=None):
        result = subprocess.run([executable, *args], capture_output=True, text=True, timeout=timeout, env=env)
        if result.returncode != status:
            raise AssertionError((args, result.returncode, result.stderr))
        return result.stdout

    assert "rear=1 front=0" in run("touch")
    assert "gesture=LS" in run("touch", "--gestures")
    assert "hat=0x15" in run("doctor")
    assert "42 cm" in run("sonar", "--i2c")
    assert "chip_id=0x61" in run("imu", "--init")
    assert len(run("gait").splitlines()) == 50
    for color, levels in (("magenta", ("60", "00", "60")), ("cyan", ("00", "60", "60"))):
        preview = run("lights", color)
        for register, level in zip(("20", "30", "40"), levels):
            assert f"wire={register} 00 00" + f" {level}" * 11 in preview
        assert f"Preview only. To light the chest, run ./pidog-native --hardware lights {color}" in preview
    run("--hardware", "gait", status=2)
    run("lights", "unknown", status=2)
    assert "42 cm" in run("sonar")
    assert run("battery").splitlines() == ["high=0x0c low=0x80", "adc=12*256+128=3200",
                                           "pin=3200/4095*3.3=2.5788 V", "battery=3*2.5788=7.736 V"]
    assert "accel=-16384,0,0 gyro=0,0,0" in run("imu")
    assert "raw=150 bearing=10 degrees" in run("ears")
    assert "ticks=307 wire=29 01 33" in run("pwm")
    with TemporaryDirectory() as home:
        count = Path(home) / "wag-count"
        env = dict(os.environ, HOME=home, PIDOG_WAG_COUNT_FILE=str(count))
        env.pop("PIDOG_CONFIG", None)
        assert run("wag", env=env).splitlines() == ["simulated tail=P9 offset=0", "wags=3 center_ticks=307"]
        run("calibration", env=env, status=1)
        path = Path(home) / "tail.conf"
        env["PIDOG_CONFIG"] = str(path)
        run("wag", env=env, status=1)
        path.write_text("tail_servo_offset_list=[2]\n", encoding="utf-8")
        assert "wags=3 center_ticks=311" in run("wag", env=env)
        # Re-read the installed policy across an update and rollback, keeping calibration.
        for value, expected in [(b"3", 3), (b"5\n", 5), (b"3\r\n", 3), (b"1", 1)]:
            count.write_bytes(value)
            assert run("wag", env=env).splitlines() == [
                "simulated tail=P9 offset=2", f"wags={expected} center_ticks=311"]
        for invalid in (b"", b"0", b"6", b"05", b"-1", b" five", b" 5", b"5 ", b"5\r",
                        b"3\n\n", b"3\r\nx", b"5\x00", b"\xff", b"1" * 1024):
            count.write_bytes(invalid)
            assert run("wag", env=env, status=1) == ""
        count.unlink()
        assert "wags=3 center_ticks=311" in run("wag", env=env)
        assert run("wag", env=dict(env, PIDOG_WAG_COUNT_FILE=home), status=1) == ""
        assert run("wag", env=dict(env, PIDOG_WAG_COUNT_FILE=""), status=1) == ""
        run("calibration", env=env, status=1)
        for invalid in ("", "[nan]", "[80]", "[1,2]", "[0]\ntail_servo_offset_list=[1]"):
            path.write_text("tail_servo_offset_list=" + invalid, encoding="utf-8")
            run("wag", env=env, status=1)
    run("wag", "--hardware", status=2)
    run("wag", "--blocked", status=2)
    assert run("lights") == run("lights", "cyan")
    for args, expected in [
        ([], ["push_up", "forward", "forward", "look", "settle"]),
        (["--blocked"], ["push_up", "forward", "settle"]),
        (["--push-up-only"], ["push_up", "settle"]),
    ]:
        lines = run("capstone", *args).splitlines()
        completed = [line.split("=")[1] for line in lines if line.startswith("completed=")]
        assert completed == expected, lines
        stages = [line for line in lines if line.startswith(("stage=", "rep="))]
        finish = "settling" if "--push-up-only" in args else "stand"
        sequence = ["stage=touch_received", "stage=initial_pose", "stage=ready", "stage=top"]
        for rep in range(1, 6):
            sequence.extend(["stage=lower", "stage=raise", f"rep={rep}/5"])
        assert stages == [*sequence, f"stage={finish}"], lines
        assert lines.index("rep=5/5") < lines.index("completed=push_up")
        if "--push-up-only" in args:
            assert lines[0] == "5 push-ups, then settle. No walking."
            assert not any("clearance" in line or line.startswith("hold:") for line in lines)
        if "--blocked" in args:
            assert lines[-2:] == ["hold: 12 cm", "completed=settle"], lines
    run("capstone", "--push-up-only", "--blocked", status=2)
    run("guarded-forward", "--push-up-only", status=2)
    run("--hardware", "capstone", "--push-up-only", "--blocked", status=2)
    run("--hardware", "pwm", status=2)
    run("--hardware", "lights", status=2)
    run("--hardware", "capstone", "--blocked", status=2)
    run("sonar", "--blocked", status=2)
    run("unknown", status=2)
    for scenario, reason, status in [("blocked", "obstacle", 0), ("no-echo", "no_echo", 1),
                                     ("tilt", "tilt", 1), ("imu-failure", "imu_unavailable", 1)]:
        output = run("guarded-forward", "--scenario", scenario, status=status)
        assert "event=moving" not in output and "frames=0" in output, output
        assert f"event=stopped reason={reason} " in output, output
    run("--hardware", "guarded-forward", "--scenario", "demo-obstacle", status=2)
    for scenario, seconds, reason in [("demo-obstacle", 5, "obstacle"), ("clear", 30, "deadline")]:
        started = time.monotonic()
        lines = run("guarded-forward", "--scenario", scenario, timeout=seconds + 5).splitlines()
        moving, stopped = (dict(field.split("=") for field in line.split()) for line in lines)
        # The guarded walk reserves its final 500 ms for the last frame.
        assert time.monotonic() - started >= (seconds - 0.5 if reason == "deadline" else seconds)
        assert moving["event"] == "moving" and float(moving["range_cm"]) > 30
        assert stopped["event"] == "stopped" and stopped["reason"] == reason
        assert int(stopped["sample_ns"]) > int(moving["sample_ns"]) and int(stopped["frames"]) > 1
        if reason == "obstacle":
            assert float(stopped["range_cm"]) <= 30
    print("C++ peripheral probes, capstone, guarded walk and CLI checks passed")


if __name__ == "__main__":
    main()
