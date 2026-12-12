"""QNX lifecycle, motion, and pose adapters for the pinned upstream class."""

from functools import partialmethod
from math import cos, sin
import os
from pathlib import Path
from threading import Event, Thread

from .hat import I2CUltrasonic, Pin, Ultrasonic, transport
from .media import sound_file
from .motion import Motion

GROUPS = {"legs": "leg_current_angles", "head": "head_current_angles",
          "tail": "tail_current_angles"}


def start_motion(dog):
    dog._motion = {}
    for group, position in GROUPS.items():
        queue = Motion(getattr(dog, group), lambda angles, attr=position: setattr(dog, attr, angles),
                       group)
        dog._motion[group] = queue
        setattr(dog, f"{group}_action_buffer", queue.pending)
        setattr(dog, f"{group}_thread", queue.thread)
    for sensor in ("imu", "rgb"):
        if sensor in dog.thread_list:
            name = "rgb_strip" if sensor == "rgb" else sensor
            thread = Thread(target=getattr(dog, f"_{name}_thread"), name=f"pidog-{name}", daemon=True)
            setattr(dog, f"{name}_thread", thread)
            thread.start()


def read_distance_fresh(dog):
    """Trigger one physical measurement, serialized with the background sampler."""
    with dog.sensory_lock:
        if getattr(dog, "ultrasonic", None) is None or dog._sonar_stop.is_set():
            return -1.0
        try:
            dog.distance.value = float(dog.ultrasonic.read())
            dog.sonar_error = None
        except OSError as exc:
            dog.sonar_error = str(exc)
            dog.distance.value = -1.0
        return round(dog.distance.value, 2)


def start_sonar(dog):
    old = getattr(dog, "_sonar_stop", None)
    if old is not None:
        old.set()
        dog.sensory_process.join()
    dog._sonar_stop = Event()
    if os.environ.get("PIDOG_SONAR") == "i2c":
        dog.ultrasonic = I2CUltrasonic()
    else:
        # A 300 cm round trip produces an echo pulse of about 17.5 ms.
        dog.ultrasonic = Ultrasonic(Pin("D1"), Pin("D0"), timeout=0.020)

    def sample():
        try:
            while not dog._sonar_stop.is_set():
                read_distance_fresh(dog)
                dog._sonar_stop.wait(0.060)
        finally:
            with dog.sensory_lock:
                dog.ultrasonic.close()

    dog.sensory_process = Thread(target=sample, name="pidog-sonar", daemon=True)
    dog.sensory_process.start()


def queue_move(dog, group, frames, immediately=True, speed=50):
    dog._motion[group].enqueue(frames, speed, immediately)


def head_raw(dog, frames, immediately=True, speed=50):
    def bounded(frame):
        values = dog.head._angles(frame, 3)
        limits = ((dog.HEAD_YAW_MIN, dog.HEAD_YAW_MAX),
                  (dog.HEAD_ROLL_MIN, dog.HEAD_ROLL_MAX),
                  (dog.HEAD_PITCH_MIN, dog.HEAD_PITCH_MAX))
        clipped = [max(low, min(high, angle)) for angle, (low, high) in zip(values, limits)]
        clipped[2] += dog.HEAD_PITCH_OFFSET
        return clipped
    queue_move(dog, "head", (bounded(frame) for frame in frames), immediately, speed)


def head_move(dog, frames, roll_comp=0, pitch_comp=0, immediately=True, speed=50):
    head_raw(dog, (dog.head_rpy_to_angle(frame, roll_comp, pitch_comp) for frame in frames),
             immediately, speed)


def motion_operation(dog, group, operation):
    return getattr(dog._motion[group], operation)()


def stop_and_lie(dog, speed=85):
    dog.body_stop()
    dog.legs_move(dog.actions_dict["lie"][0], speed=speed)
    dog.head_move_raw([[0, 0, 0]], speed=speed)
    dog.tail_move([[0]], speed=speed)
    dog.wait_all_done()


def close(dog):
    if getattr(dog, "_closed", False):
        return
    dog._closed = True
    error = None
    try:
        dog.stop_and_lie()
    except (OSError, RuntimeError) as exc:
        error = exc
    finally:
        dog.exit_flag = True
        dog.rgb_thread_run = False
        for group in dog._motion.values():
            group.close()
        if hasattr(dog, "_sonar_stop"):
            dog._sonar_stop.set()
            dog.sensory_process.join()
        for name in ("imu_thread", "rgb_strip_thread"):
            if hasattr(dog, name):
                getattr(dog, name).join()
        for name in ("dual_touch", "ears", "rgb_strip", "music"):
            if hasattr(dog, name):
                try:
                    getattr(dog, name).close()
                except OSError as exc:
                    error = error or exc
        transport().close()
    if error is not None:
        raise error


def audio(dog, name, volume=100, *, blocking=False):
    try:
        path = sound_file(name)
    except FileNotFoundError:
        return False
    if blocking:
        dog.music.sound_play(path, volume)
    else:
        dog.music.sound_play_threading(path, volume)
    return True


def pose(dog, x=None, y=None, z=None):
    for index, coordinate in enumerate((x, y, z)):
        if coordinate is not None:
            dog.pose[index] = float(coordinate)


def set_legs(dog, coordinates):
    if len(coordinates) != 4 or any(len(leg) != 2 for leg in coordinates):
        raise ValueError("expected four (forward, height) foot coordinates")
    dog.legpoint_struc = [(x, y + offset, dog.body_height - height)
                          for (x, y, _), (offset, height) in zip(dog.BODY_STRUCT, coordinates)]


def pose2coords(dog):
    roll, pitch, yaw = dog.rpy
    sr, cr, sp, cp, sy, cy = sin(roll), cos(roll), sin(pitch), cos(pitch), sin(yaw), cos(yaw)
    body = []
    for x, y, z in dog.BODY_STRUCT:
        # World transform uses yaw first, then negative pitch, then roll.
        yaw_x, yaw_y = cy * x - sy * y, sy * x + cy * y
        pitch_y, pitch_z = cp * yaw_y + sp * z, -sp * yaw_y + cp * z
        rotation = (cr * yaw_x - sr * pitch_z, pitch_y, sr * yaw_x + cr * pitch_z)
        body.append([position + offset for position, offset in zip(dog.pose, rotation)])
    return {"body": body, "leg": [list(point) for point in dog.legpoint_struc]}


def do_action(dog, action_name, step_count=1, speed=50, pitch_comp=0):
    if not isinstance(step_count, int) or not 1 <= step_count <= 100:
        raise ValueError("step_count must be an integer from 1 to 100")
    frames, group = dog.actions_dict[action_name]
    move = getattr(dog, f"{group}_move")
    extra = {"pitch_comp": pitch_comp} if group == "head" else {}
    move(frames * step_count, immediately=False, speed=speed, **extra)


def action_names(action_type):
    return sorted(name for name, value in vars(action_type).items()
                  if not name.startswith("_") and isinstance(value, property))


def action_lookup(actions, key):
    name = key.replace(" ", "_")
    if name not in action_names(type(actions)):
        raise KeyError(key)
    return getattr(actions, name)


def setup_class(cls):
    cls.SOUND_DIR = os.fspath(Path(os.environ.get("PIDOG_SOUNDS",
                                                  Path(__file__).resolve().parent.parent / "sounds"))) + "/"
    cls.action_threads_start = start_motion
    cls.sensory_process_start = start_sonar
    cls.read_distance_fresh = read_distance_fresh
    cls.stop_and_lie = stop_and_lie
    cls.close = close
    cls.head_move = head_move
    cls.head_move_raw = head_raw
    cls.speak = audio
    cls.speak_block = partialmethod(audio, blocking=True)
    cls.set_pose = pose
    cls.set_legs = set_legs
    cls.pose2coords = pose2coords
    cls.do_action = do_action
    for group in GROUPS:
        if group != "head":
            setattr(cls, f"{group}_move", partialmethod(queue_move, group))
        setattr(cls, f"{group}_stop", partialmethod(motion_operation, group, "stop"))
        setattr(cls, f"wait_{group}_done", partialmethod(motion_operation, group, "wait"))
        setattr(cls, f"is_{group}_done", partialmethod(motion_operation, group, "done"))
