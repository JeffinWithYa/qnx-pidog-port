"""Calibrated motion worker for the native C++ codelab supervisor."""

import platform
import signal
import socket
import sys


def serve(peer, dog):
    try:
        while request := peer.recv(1):
            if request == b"P":
                dog.do_action("push_up", step_count=1, speed=85)
                dog.wait_all_done()
                dog.do_action("stand", speed=85)
            elif request == b"F":
                dog.do_action("forward", step_count=1, speed=95)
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
            raise SystemExit("launch through pidog-native --hardware capstone")
        peer.getpeername()
        def interrupt(_signal, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, interrupt)
        serve(peer, motion_dog())


if __name__ == "__main__":
    main()
