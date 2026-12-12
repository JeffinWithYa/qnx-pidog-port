import errno
import os
from pathlib import Path
import tempfile
from threading import Event, Lock, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from qnx_pidog.__main__ import diagnostic
from qnx_pidog.codelab_motion import frame_hold
from qnx_pidog.compat import read_distance_fresh
from qnx_pidog.ears import SoundDirection
from qnx_pidog.hat import Servo, configure, fileDB, get_battery_voltage, pulse_ticks
from qnx_pidog.media import tone
from qnx_pidog.motion import Motion
from qnx_pidog.sim import SimTransport
from qnx_pidog.transport import QnxTransport, measure_echo


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.bus = SimTransport()
        configure(self.bus)

    def test_fresh_sonar_triggers_one_locked_read_even_with_a_cached_echo(self):
        captured = []
        def sonar():
            self.assertTrue(dog.sensory_lock.locked())
            captured.append(True)
            return 127.46

        dog = SimpleNamespace(sensory_lock=Lock(), _sonar_stop=Event(), distance=SimpleNamespace(value=135),
                              ultrasonic=SimpleNamespace(read=sonar))
        self.assertEqual(read_distance_fresh(dog), 127.46)
        self.assertEqual(dog.distance.value, 127.46)
        self.assertEqual(captured, [True])
        dog._sonar_stop.set()
        self.assertEqual(read_distance_fresh(dog), -1)
        self.assertEqual(captured, [True])

    def test_gait_requires_a_fresh_calibrated_tilt(self):
        dog = SimpleNamespace(imu_thread=SimpleNamespace(is_alive=lambda: True), imu_fail_count=0)
        self.assertEqual(frame_hold(dog), b"I")
        with patch("qnx_pidog.codelab_motion.monotonic", return_value=1):
            for sample, expected in [
                ((0.74, -16384, 0, 0), b"I"), ((1, -16384, float("nan"), 0), b"I"),
                ((1, 16384, 0, 0), b"T"), ((1, -16384, -25.1, 0), b"T"), ((1, -16384, 0, 25), None)
            ]:
                dog.imu_tilt_sample = sample
                self.assertEqual(frame_hold(dog), expected)
            dog.imu_fail_count = 1
            self.assertEqual(frame_hold(dog), b"I")

    def test_servo_registers_and_shared_timer(self):
        first, second = Servo("P4"), Servo(5)
        first.angle(0)
        second.angle(90)
        first.disable()
        self.assertEqual([entry[2].hex() for entry in self.bus.transactions],
                         ["450fff", "41015f", "240133", "2501ff", "240000"])
        self.assertEqual(pulse_ticks(-100), 102)
        with self.assertRaises(ValueError):
            pulse_ticks(float("nan"))

    def test_battery_uses_two_single_byte_transactions(self):
        self.assertAlmostEqual(get_battery_voltage(), 7.736, places=3)
        self.assertEqual(list(self.bus.transactions), [
            ("send", 0x14, bytes.fromhex("130000")),
            ("receive", 0x14, 1, None),
            ("receive", 0x14, 1, None),
        ])

    def test_hat_falls_through_nack_but_reports_permission_errors(self):
        qnx = QnxTransport()
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(qnx, "send", side_effect=[OSError(errno.ENXIO, "NACK"), None]) as send:
                self.assertEqual(qnx.hat_address(), 0x15)
                self.assertEqual(qnx.hat_address(), 0x15)
                self.assertEqual(send.call_count, 2)
            qnx = QnxTransport()
            with patch.object(qnx, "send", side_effect=PermissionError(errno.EACCES, "denied")):
                with self.assertRaises(PermissionError):
                    qnx.hat_address()

    def test_sound_bearing_and_invalid_packet(self):
        ears = SoundDirection()
        self.assertFalse(ears.isdetected())
        self.bus.write_pin(6, False)
        self.assertTrue(ears.isdetected())
        self.assertEqual(ears.read(), 0)
        with patch.object(self.bus, "spi_exchange", return_value=bytes.fromhex("00000000ffff")):
            self.assertEqual(ears.read(), -1)
        ears.close()
        self.assertNotIn(6, self.bus.pins)

    def test_doctor_emits_no_servo_commands(self):
        self.assertEqual(diagnostic(self.bus)["imu_id"], "0x61")
        self.assertEqual([data for operation, *data in self.bus.transactions if operation == "send"],
                         [[0x14, b"\x13\x00\x00"]])

    def test_echo_distance_and_timeout(self):
        class Time:
            now = 0

            def clock(self):
                self.now += 0.00001
                return self.now

        class Pin:
            def __init__(self, response):
                self.response = iter(response)
                self.writes = []

            def value(self, value=None):
                if value is None:
                    return next(self.response, 0)
                self.writes.append(value)

        trigger = Pin([])
        echo = Pin([0, 0, 1] + [1] * 100 + [0])
        distance = measure_echo(trigger, echo, 0.017, clock=Time().clock, delay=lambda _: None)
        self.assertAlmostEqual(distance, 17.322, places=2)
        self.assertEqual(trigger.writes, [1, 0])
        self.assertEqual(measure_echo(Pin([]), Pin([]), 0.001, clock=Time().clock,
                                      delay=lambda _: None), -1.0)

    def test_calibration_atomic_update_preserves_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pidog.conf"
            path.write_text("# calibration\nleg = [1, 2]\n", encoding="utf-8")
            db = fileDB(path)
            threads = [Thread(target=db.set, args=(f"test{number}", number)) for number in range(8)]
            for worker in threads:
                worker.start()
            for worker in threads:
                worker.join()
            self.assertEqual(db.get("leg"), "[1, 2]")
            self.assertEqual([db.get(f"test{number}") for number in range(8)], list(map(str, range(8))))
            self.assertIn("# calibration", path.read_text(encoding="utf-8"))

    def test_original_test_tone_has_valid_wave_header(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tone.wav"
            tone(path)
            with wave.open(str(path), "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getnframes()),
                                 (1, 16_000, 3200))


class QueueTests(unittest.TestCase):
    class Robot:
        servos = [None]

        def __init__(self):
            self.holding = Event()
            self.release = Event()
            self.observed = []

        def _angles(self, frame, _length):
            return list(frame)

        def servo_move(self, frame, speed):
            self.observed.append((frame, speed))
            if frame == [1]:
                self.holding.set()
                if not self.release.wait(3):
                    raise TimeoutError("test failed to release held frame")
            if frame == [-1]:
                raise OSError("lost motor controller")

    def test_replacing_queue_cannot_drop_new_frames_or_change_active_speed(self):
        robot = self.Robot()
        jobs = Motion(robot, lambda _: None, "test")
        try:
            jobs.enqueue([[1], [2]], 30, False)
            self.assertTrue(robot.holding.wait(2))
            self.assertFalse(jobs.done())
            jobs.enqueue([[3]], 90, True)
            robot.release.set()
            jobs.wait()
            self.assertEqual(robot.observed, [([1], 30), ([3], 90)])
            self.assertEqual(jobs.completed, 2)
        finally:
            robot.release.set()
            jobs.close()

    def test_worker_io_error_propagates_to_caller(self):
        jobs = Motion(self.Robot(), lambda _: None, "test")
        try:
            jobs.enqueue([[-1]], 90, False)
            with self.assertRaisesRegex(OSError, "motion failed"):
                jobs.wait()
        finally:
            jobs.close()
