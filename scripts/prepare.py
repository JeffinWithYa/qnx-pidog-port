"""Materialize a QNX bundle from the exact, separately licensed upstream source."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import time
import warnings
import zipfile

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_URL = "https://github.com/sunfounder/pidog.git"
UPSTREAM_REV = "cee4bff0874641143c1dad101a40ba88897a4c20"


def git(repository, *args):
    return subprocess.run(["git", "-c", f"safe.directory={repository.as_posix()}",
                           "-C", str(repository), *args], check=True,
                          stdout=subprocess.PIPE).stdout


def fetch(repository):
    git(repository, "init", "--quiet")
    git(repository, "fetch", "--quiet", "--no-auto-maintenance", "--depth=1", UPSTREAM_URL, UPSTREAM_REV)


def replace(source, old, new, count=1):
    if source.count(old) != count:
        raise ValueError(f"upstream source does not match pinned context: {old[:80]!r}")
    return source.replace(old, new)


def edit(path, changes):
    source = path.read_text(encoding="utf-8")
    for old, new, *count in changes:
        source = replace(source, old, new, *count)
    path.write_text(source, encoding="utf-8", newline="\n")


def integrate(stage):
    upstream = stage / "pidog"
    edit(upstream / "__init__.py", [
        ("from robot_hat import utils", "from qnx_pidog import hat as utils"),
    ])
    edit(upstream / "pidog.py", [
        ("from time import sleep, time", "from time import monotonic, sleep, time"),
        ("from multiprocessing import Process, Value, Lock",
         "from threading import Lock\nfrom types import SimpleNamespace\nfrom pathlib import Path"),
        ("import numpy as np\n", ""),
        ("from robot_hat import Robot, Pin, Ultrasonic, utils, Music, I2C",
         "from qnx_pidog.hat import Robot, Pin, Ultrasonic, I2C\n"
         "from qnx_pidog import hat as utils\nfrom qnx_pidog.media import Music\n"
         "from qnx_pidog.compat import setup_class"),
        ("User = os.popen('echo ${SUDO_USER:-$LOGNAME}').readline().strip()\n"
         "UserHome = os.popen('getent passwd %s | cut -d: -f 6' %User).readline().strip()\n"
         "config_file = '%s/.config/pidog/pidog.conf' % UserHome",
         "UserHome = str(Path.home())\n"
         "config_file = os.environ.get('PIDOG_CONFIG', str(Path.home() / '.config/pidog/pidog.conf'))"),
        ("os.geteuid() == 0", "getattr(os, 'geteuid', lambda: -1)() == 0"),
        ("warnings.filterwarnings", "# warnings.filterwarnings"),
        ("    BODY_STRUCT = numpy_mat([", "    BODY_STRUCT = ("),
        ("        [BODY_WIDTH / 2,  BODY_LENGTH / 2,  0]]).T",
         "        [BODY_WIDTH / 2,  BODY_LENGTH / 2,  0])"),
        ("numpy_mat([0.0,  0.0,  self.body_height]).T", "[0.0, 0.0, self.body_height]"),
        ("np.array([0.0,  0.0,  0.0]) * pi / 180", "[0.0, 0.0, 0.0]"),
        ("        self.leg_point_struc = numpy_mat([\n"
         "            [-self.BODY_WIDTH / 2, -self.BODY_LENGTH / 2,  0],\n"
         "            [self.BODY_WIDTH / 2, -self.BODY_LENGTH / 2,  0],\n"
         "            [-self.BODY_WIDTH / 2,  self.BODY_LENGTH / 2,  0],\n"
         "            [self.BODY_WIDTH / 2,  self.BODY_LENGTH / 2,  0]\n"
         "        ]).T", "        self.legpoint_struc = [point[:] for point in self.BODY_STRUCT]"),
        ("self.distance = Value('f', -1.0)", "self.distance = SimpleNamespace(value=-1.0)"),
        ("return (or_v >= or_v)", "return (or_v >= ob_v)"),
        ("if compare_version(np.__version__, '2.0.0'):\n"
         "    def numpy_mat(data):\n        return np.asmatrix(data)\nelse:\n"
         "    def numpy_mat(data):\n        return numpy_mat(data)\n",
         ""),
        ("self.pitch = atan(ay/sqrt(ax*ax+az*az))*57.2957795",
         "self.pitch = atan2(ay, sqrt(ax*ax+az*az))*57.2957795"),
        ("        if not self.load_imu_offsets():",
         "        calibration_valid = True\n        if not self.load_imu_offsets():"),
        ("                if data == False:\n                    break\n\n"
         "                self.accData, self.gyroData = data",
         "                if data == False:\n                    calibration_valid = False\n                    break\n\n"
         "                self.accData, self.gyroData = data\n"
         "                calibration_valid = calibration_valid and any(self.accData)"),
        ("while not self.exit_flag:\n            try:\n                data = self.imu._sh3001_getimudata()",
         "while not self.exit_flag:\n            try:\n                sampled_at = monotonic()\n"
         "                data = self.imu._sh3001_getimudata()"),
        ("                self.accData[0] += self.imu_acc_offset[0]",
         "                valid_accel = calibration_valid and any(self.accData)\n"
         "                self.accData[0] += self.imu_acc_offset[0]"),
        ("self.roll = atan(az/sqrt(ax*ax+ay*ay))*57.2957795",
         "self.roll = atan2(az, sqrt(ax*ax+ay*ay))*57.2957795\n"
         "                self.imu_tilt_sample = (sampled_at, ax, self.pitch, self.roll) if valid_accel else None"),
        ("roll = self.rpy[0]\n        if pitch is None:",
         "roll = self.rpy[0] * 180 / pi\n        if pitch is None:"),
        ("pitch = self.rpy[1]\n        if yaw is None:",
         "pitch = self.rpy[1] * 180 / pi\n        if yaw is None:"),
        ("yaw = self.rpy[2]\n\n        if pid:",
         "yaw = self.rpy[2] * 180 / pi\n\n        if pid:"),
        ("                    self.exit_flag = True\n                    break",
         "                    break"),
        ("            head_init_angles[2] += self.HEAD_PITCH_OFFSET",
         "            head_init_angles = list(head_init_angles)\n"
         "            head_init_angles[2] += self.HEAD_PITCH_OFFSET"),
        ("        self.sensory_process_start()",
         "        try:\n            self.sensory_process_start()\n"
         "        except OSError as exc:\n            self.sonar_error = str(exc)"),
    ])
    # Remove only the original implementations that the compatibility layer replaces.
    remove_overridden_methods(upstream / "pidog.py")
    edit(upstream / "rgb_strip.py", [
        ("from smbus import SMBus", "from qnx_pidog.hat import SMBus"),
        ("import numpy as np\n", ""),
        ("np.exp(", "math.exp("),
    ])
    edit(upstream / "dual_touch.py", [
        ("from robot_hat import Pin", "from qnx_pidog.hat import Pin"),
        ("time.time()", "time.monotonic()", 4),
    ])
    edit(upstream / "trot.py", [
        ("import readchar\n", ""),
        ("def test():\n", "def test():\n    import readchar\n"),
    ])
    edit(upstream / "actions_dictionary.py", [
        ("from math import sin", "from math import sin\nfrom qnx_pidog.compat import action_lookup"),
        ('return eval("self.%s" % item.replace(" ", "_"))', "return action_lookup(self, item)"),
    ])
    edit(upstream / "sh3001.py", [
        ("from robot_hat import I2C, fileDB", "from qnx_pidog.hat import I2C, fileDB"),
        ("return -(((msb ^ 255) << 8) | (lsb ^ 255) + 1)",
         "return (msb << 8 | lsb) - 65536"),
        ("        self.sh3001_init()", "        if not self.sh3001_init():\n"
         "            raise OSError('SH3001 chip ID did not match')"),
    ])
    (upstream / "sound_direction.py").write_text(
        "from qnx_pidog.ears import SoundDirection as SoundDirection\n", encoding="utf-8")
    edit(stage / "examples/servo_zeroing.py", [
        ("from robot_hat import Servo", "from qnx_pidog.hat import Servo"),
        ("from robot_hat.utils import reset_mcu", "from qnx_pidog.hat import reset_mcu"),
    ])


def remove_overridden_methods(path):
    import ast

    methods = {
        "action_threads_start", "sensory_process_start", "sensory_process_work",
        "_ultrasonic_thread", "_legs_action_thread", "_head_action_thread", "_tail_action_thread",
        "stop_and_lie", "close", "head_move", "head_move_raw", "legs_move", "tail_move",
        "speak", "speak_block", "set_pose", "set_legs", "pose2coords", "do_action",
    }
    for group in ("legs", "head", "tail"):
        methods.update((f"{group}_stop", f"wait_{group}_done", f"is_{group}_done"))
    source = path.read_text(encoding="utf-8")
    dog = next(node for node in ast.parse(source).body
               if isinstance(node, ast.ClassDef) and node.name == "Pidog")
    spans = {node.name: (node.lineno - 1, node.end_lineno) for node in dog.body
             if isinstance(node, ast.FunctionDef) and node.name in methods}
    if spans.keys() != methods:
        raise ValueError(f"unexpected upstream method layout: {methods - spans.keys()}")
    lines = source.splitlines(keepends=True)
    for start, end in sorted(spans.values(), reverse=True):
        del lines[start:end]
    path.write_text("".join(lines).rstrip() + "\n\n\nsetup_class(Pidog)\n",
                    encoding="utf-8", newline="\n")


def add_camera_plugin(stage, plugin):
    """Stage the OV5647 Sensor Framework plugin with its installer, tuning and licenses."""
    shutil.copy2(plugin, stage / "libov5647_external_camera.so")
    shutil.copy2(ROOT / "scripts/configure_ov5647.py", stage / "configure_ov5647.py")
    shutil.copy2(ROOT / "config/rpi5_algorithm_ov5647.json", stage / "rpi5_algorithm_ov5647.json")
    shutil.copytree(ROOT / "LICENSES", stage / "LICENSES")


@contextmanager
def build_workspace(parent):
    """Allow Windows a moment to release handles on the temporary Git checkout."""
    temporary = tempfile.TemporaryDirectory(dir=parent, prefix=".pidog-build-")
    try:
        yield Path(temporary.name)
    finally:
        for delay in (0, 0.1, 0.3, 0.6, 1.0):
            if delay:
                time.sleep(delay)
            try:
                temporary.cleanup()
                break
            except PermissionError as error:
                if getattr(error, "winerror", None) != 32:
                    raise
        else:
            warnings.warn(f"Windows still has a file open in {temporary.name}. "
                          "Temporary build files were left there.", RuntimeWarning)


def prepare(output, upstream=None, native=None, archive=None, ffmpeg=None, camera=None,
            controller=None, camera_plugin=None):
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with build_workspace(output.parent) as work:
        if upstream is None:
            upstream = work / "upstream"
            upstream.mkdir()
            fetch(upstream)
        source = work / "upstream.zip"
        source.write_bytes(git(upstream.resolve(), "archive", "--format=zip", UPSTREAM_REV,
                               "pidog", "basic_examples", "examples", "sounds", "LICENSE"))
        stage = work / "pidog-qnx"
        with zipfile.ZipFile(source) as package:
            package.extractall(stage)
        (stage / "LICENSE").rename(stage / "LICENSE.sunfounder")
        shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
        shutil.copytree(ROOT / "qnx_pidog", stage / "qnx_pidog",
                        ignore=shutil.ignore_patterns("__pycache__"))
        missions = ROOT / "lab" / "missions"
        for source in missions.rglob("*"):
            relative = source.relative_to(missions)
            if any(part in {"__pycache__", "build", "install", "log"} for part in relative.parts):
                continue
            if not source.is_file() or not (source.suffix in {".py", ".cpp", ".conf", ".xml", ".msg"}
                                             or source.name in {"CMakeLists.txt", "UPSTREAM", "LICENSE"}):
                continue
            target = stage / "lab" / "missions" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        (stage / "UPSTREAM").write_text(f"{UPSTREAM_URL}\n{UPSTREAM_REV}\n", encoding="utf-8")
        integrate(stage)
        if native:
            shutil.copy2(native, stage / "libpidog-qnx.so")
        if controller:
            target = stage / "pidog-native"
            shutil.copy2(controller, target)
            target.chmod(0o755)
        if camera:
            shutil.copy2(camera, stage / "pidog-snapshot")
        if camera_plugin:
            add_camera_plugin(stage, camera_plugin)
        if ffmpeg:
            for mp3 in (stage / "sounds").glob("*.mp3"):
                subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", str(mp3),
                                str(mp3.with_suffix(".wav"))], check=True, timeout=30)
        stage.rename(output)
    if archive:
        write_archive(output, archive)
    return output


def write_archive(output, archive):
    """Publish a completed bundle atomically, with executable bits for QNX."""
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=archive.parent, delete=False) as file:
        temporary_archive = Path(file.name)
    try:
        def executable_mode(entry):
            # Windows cannot represent Unix execute bits in the staging directory.
            if entry.name in {"pidog-qnx/pidog-native", "pidog-qnx/pidog-snapshot"}:
                entry.mode = 0o755
            return entry

        with tarfile.open(temporary_archive, "w") as bundle:
            bundle.add(output, arcname="pidog-qnx", filter=executable_mode)
        os.replace(temporary_archive, archive)
    finally:
        temporary_archive.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="existing Git checkout containing the pinned commit")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/pidog-qnx")
    parser.add_argument("--native", type=Path, help="QNX libpidog-qnx.so to include")
    parser.add_argument("--archive", type=Path, help="write an uncompressed deployment tar")
    parser.add_argument("--ffmpeg", help="convert the upstream MP3 sounds to WAV on the host")
    parser.add_argument("--camera", type=Path, help="QNX pidog-snapshot executable to include")
    parser.add_argument("--controller", type=Path, help="QNX pidog-native codelab executable")
    parser.add_argument("--camera-plugin", type=Path,
                        help="include the OV5647 Sensor Framework plugin, its installer and licenses")
    args = parser.parse_args()
    print(prepare(args.output, args.upstream, args.native, args.archive, args.ffmpeg, args.camera,
                  args.controller, args.camera_plugin))


if __name__ == "__main__":
    main()
