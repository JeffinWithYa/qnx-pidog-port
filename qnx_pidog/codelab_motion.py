"""Compatibility worker for older bundles. Current pidog-native drives PWM in C++."""

import platform
import signal
import socket
import sys
from itertools import cycle
from math import isfinite
from time import monotonic, sleep


def frame_hold(dog):
    """Return a negative acknowledgment when the calibrated IMU cannot allow a frame."""
    sample = getattr(dog, "imu_tilt_sample", None)
    if not sample or dog.imu_fail_count or not dog.imu_thread.is_alive():
        return b"I"
    sampled_at, x, pitch, roll = sample
    if not all(isfinite(value) for value in sample) or not 0 <= monotonic() - sampled_at <= 0.25:
        return b"I"
    if x >= 0 or max(abs(pitch), abs(roll)) > 25:
        return b"T"
    return None


def serve(peer, dog):
    walk = None
    try:
        while request := peer.recv(1):
            if request == b"P":
                dog.do_action("push_up", step_count=1, speed=85)
                dog.wait_all_done()
                dog.do_action("stand", speed=85)
            elif request == b"F":
                dog.do_action("forward", step_count=1, speed=95)
            elif request == b"W":
                # At startup PiDog loads its IMU offsets or samples them while still.
                until = monotonic() + 3
                while (not hasattr(dog, "imu_tilt_sample") and hasattr(dog, "imu_thread")
                       and dog.imu_thread.is_alive() and monotonic() < until):
                    sleep(0.02)
                dog.do_action("stand", speed=75)
                dog.head_move([[0, 0, 0]], speed=75)
                frames, group = dog.actions_dict["forward"]
                if not frames or group != "legs":
                    raise ValueError("missing forward gait frames")
                walk = cycle(frames)
            elif request == b"G" and walk is not None:
                hold = frame_hold(dog)
                if hold:
                    peer.sendall(hold)
                    continue
                # Exactly one calibrated frame per fresh clearance from the supervisor.
                dog.legs_move([next(walk)], speed=95)
            elif request == b"L":
                dog.head_move([[-15, 0, 0], [15, 0, 0], [0, 0, 0]], speed=70)
                dog.do_action("wag_tail", speed=70)
            elif request == b"S":
                dog.close()  # settles and joins its workers before the acknowledgment
                peer.sendall(request)
                return
            else:
                raise ValueError("unknown codelab motion")
            dog.wait_all_done()
            peer.sendall(request)
    finally:
        dog.close()  # idempotent, including on peer disconnect


def motion_dog():
    from pidog import Pidog

    class CodelabDog(Pidog):
        def sensory_process_start(self):
            # The C++ supervisor owns the trigger and echo pins for this session.
            pass

    return CodelabDog()


def main():
    if platform.system() != "QNX":
        raise SystemExit("physical codelab motion requires QNX")
    # Open the supervisor's bidirectional local socket before initializing any servos.
    with socket.socket(fileno=sys.stdin.fileno()) as peer:
        if peer.family != socket.AF_UNIX or peer.type != socket.SOCK_STREAM:
            raise SystemExit("launch through pidog-native")
        peer.getpeername()
        def interrupt(_signal, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, interrupt)
        serve(peer, motion_dog())


if __name__ == "__main__":
    main()
