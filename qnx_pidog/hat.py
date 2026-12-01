"""Robot HAT protocol and the subset of its Python API that PiDog uses."""

import ast
from math import isfinite
import os
from pathlib import Path
import tempfile
from threading import RLock
from time import monotonic, sleep

from .transport import PINS, QnxTransport, measure_echo

_transport = None
_config_lock = RLock()
_timers = set()
PERIOD = 4095
PRESCALER = round(72_000_000 / 50 / PERIOD) - 1


def transport():
    global _transport
    if _transport is None:
        _transport = QnxTransport()
    return _transport


def configure(backend):
    """Select a backend before constructing a PiDog instance."""
    global _transport
    _transport = backend
    _timers.clear()


def _write16(bus, address, register, value):
    bus.send(address, bytes((register,)) + value.to_bytes(2, "big"))


def pulse_ticks(degrees):
    if not isfinite(degrees):
        raise ValueError("servo angle must be finite")
    degrees = max(-90, min(90, degrees))
    return int((500 + (degrees + 90) * 2000 / 180) * PERIOD / 20_000)


class Pin:
    IN = "in"
    OUT = "out"
    PULL_UP = "up"

    def __init__(self, pin, mode=None, pull=None):
        self.number = PINS[pin] if isinstance(pin, str) else int(pin)
        self._bus = transport()
        self._configured = False
        if mode is not None:
            self.setup(mode, pull=pull)

    def setup(self, mode, pull=None, initial=False):
        self._bus.setup(self.number, output=mode == self.OUT,
                        pull_up=pull == self.PULL_UP, initial=initial)
        self._configured = True

    def value(self, value=None):
        if value is None:
            return int(self._bus.read_pin(self.number))
        self._bus.write_pin(self.number, bool(value))

    def close(self):
        if self._configured:
            self._bus.release(self.number)
            self._configured = False


class Servo:
    def __init__(self, pin):
        self.channel = int(pin.removeprefix("P")) if isinstance(pin, str) else int(pin)
        if not 0 <= self.channel < 12:
            raise ValueError("PWM channel must be between 0 and 11")
        self._bus = transport()
        with self._bus.lock:
            self._address = self._bus.hat_address()
            timer = self.channel // 4
            if timer not in _timers:
                _write16(self._bus, self._address, 0x44 + timer, PERIOD)
                _write16(self._bus, self._address, 0x40 + timer, PRESCALER)
                _timers.add(timer)

    def angle(self, degrees):
        _write16(self._bus, self._address, 0x20 + self.channel, pulse_ticks(degrees))

    def disable(self):
        _write16(self._bus, self._address, 0x20 + self.channel, 0)


class fileDB:
    """Read and update Robot HAT's key=value calibration format."""

    def __init__(self, db):
        self.path = Path(db).expanduser()

    def _read(self):
        try:
            return self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def get(self, name, default=None):
        with _config_lock:
            for line in self._read():
                key, separator, value = line.partition("=")
                if separator and key.strip() == name:
                    return value.strip()
        return default

    def set(self, name, value):
        with _config_lock:
            lines = [line for line in self._read() if line.partition("=")[0].strip() != name]
            lines.append(f"{name} = {value}")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    file.write("\n".join(lines) + "\n")
                os.replace(temporary, self.path)
            finally:
                Path(temporary).unlink(missing_ok=True)


class Robot:
    def __init__(self, pin_list, name, init_angles, db, init_order=None):
        self.name = name
        self.db = fileDB(db)
        self.offset_value_name = f"{name}_servo_offset_list"
        self.max_dps = 428
        self._lock = RLock()
        self.servo_positions = self._angles(init_angles, len(pin_list))
        saved = self.db.get(self.offset_value_name, "None")
        try:
            values = ast.literal_eval(saved)
            self.offset = self._angles(values, len(pin_list))
        except (ValueError, TypeError, SyntaxError) as exc:
            if saved != "None":
                raise ValueError(f"invalid {self.offset_value_name} in {db}") from exc
            self.offset = [0.0] * len(pin_list)
        order = list(range(len(pin_list))) if init_order is None else list(init_order)
        if sorted(order) != list(range(len(pin_list))):
            raise ValueError("init_order must be a permutation of the servo indexes")
        self.servos = [Servo(pin) for pin in pin_list]
        self.servo_list = self.servos
        stagger = not getattr(transport(), "simulated", False)
        for index in order:
            self.servos[index].angle(self.servo_positions[index] + self.offset[index])
            if stagger:
                sleep(0.15)

    @staticmethod
    def _angles(angles, length):
        values = [float(value) for value in angles]
        if len(values) != length or not all(isfinite(value) for value in values):
            raise ValueError(f"expected {length} finite servo angles")
        return values

    def servo_write_raw(self, angles):
        values = self._angles(angles, len(self.servos))
        with self._lock, transport().lock:
            for servo, value in zip(self.servos, values):
                servo.angle(value)

    def servo_write_all(self, angles):
        values = self._angles(angles, len(self.servos))
        with self._lock:
            self.servo_write_raw([value + offset for value, offset in zip(values, self.offset)])
            self.servo_positions = values

    def servo_move(self, angles, speed):
        target = self._angles(angles, len(self.servos))
        speed = float(speed)
        if not isfinite(speed) or not 0 <= speed <= 100:
            raise ValueError("speed must be between 0 and 100")
        with self._lock:
            start = monotonic()
            delta = max(abs(prev - next_) for prev, next_ in zip(self.servo_positions, target))
            duration = max(1 - 0.0099 * speed, delta / self.max_dps)
            self.servo_write_all(target)
            sleep(max(0, start + duration - monotonic()))

    def set_offset(self, angles):
        offsets = self._angles(angles, len(self.servos))
        with self._lock:
            self.db.set(self.offset_value_name, str(offsets))
            self.offset = offsets

    def reset(self):
        self.servo_write_all([0] * len(self.servos))


class I2C:
    def __init__(self, address):
        self.address = address
        self.bus = transport()

    def is_avaliable(self):
        try:
            self.bus.receive(self.address, 1, 0x0F)
        except OSError:
            return False
        return True

    def mem_read(self, length, register):
        return list(self.bus.receive(self.address, length, register))

    def mem_write(self, data, register):
        payload = [data] if isinstance(data, int) else data
        self.bus.send(self.address, bytes([register, *map(int, payload)]))


class SMBus:
    def __init__(self, bus_number):
        if bus_number != 1:
            raise ValueError("select another QNX I2C controller with PIDOG_I2C")
        self.bus = transport()

    def write_byte_data(self, address, register, value):
        self.bus.send(address, bytes((register, int(value))))

    def write_i2c_block_data(self, address, register, values):
        data = bytes(max(0, min(255, int(value))) for value in values)
        self.bus.send(address, bytes((register,)) + data)


class Ultrasonic:
    def __init__(self, trig, echo, timeout=0.017):
        self.trigger = trig
        self.echo = echo
        self.timeout = float(timeout)
        if not 0 < self.timeout <= 1:
            raise ValueError("ultrasonic timeout must be between 0 and 1 second")
        trig.setup(Pin.OUT)
        try:
            echo.setup(Pin.IN)
        except BaseException:
            trig.close()
            raise
        self._ready_at = 0

    def read(self):
        bus = self.trigger._bus
        if hasattr(bus, "simulated_distance"):
            return bus.simulated_distance
        sleep(max(0, self._ready_at - monotonic()))
        try:
            return measure_echo(self.trigger, self.echo, self.timeout)
        finally:
            self._ready_at = monotonic() + 0.060

    def close(self):
        self.trigger.close()
        self.echo.close()


class I2CUltrasonic:
    """Optional three-byte ranging module used in SunFounder's I2C example."""

    def __init__(self, address=0x57):
        self.bus = transport()
        self.address = address

    def read(self):
        self.bus.send(self.address, b"\x01")
        sleep(0.2)
        raw = int.from_bytes(self.bus.receive(self.address, 3, 0), "big")
        return raw / 10_000 if raw else -1.0

    def close(self):
        pass


def reset_mcu():
    bus = transport()
    with bus.lock:
        pin = Pin("MCURST")
        pin.setup(Pin.OUT, initial=True)
        try:
            pin.value(0)
            sleep(0.010)
        finally:
            pin.value(1)
            _timers.clear()
        sleep(0.010)


def get_battery_voltage():
    bus = transport()
    with bus.lock:
        address = bus.hat_address()
        bus.send(address, b"\x13\x00\x00")
        raw = int.from_bytes(bus.receive(address, 1) + bus.receive(address, 1), "big")
    if raw > 4095:
        raise OSError(f"Robot HAT battery ADC returned invalid 12-bit value {raw}")
    return raw * 9.9 / 4095
