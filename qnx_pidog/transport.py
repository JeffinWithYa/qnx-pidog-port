"""QNX 8 resource-manager bindings and GPIO access."""

import ctypes
import errno
import importlib
import os
from pathlib import Path
from threading import RLock
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parent.parent
HAT_ADDRESSES = (0x14, 0x15, 0x16)
PINS = {"D0": 17, "D1": 4, "D2": 27, "D3": 22, "MCURST": 5}
BYTE_PTR = ctypes.POINTER(ctypes.c_uint8)
SIGNATURES = {
    "i2c_speed": (ctypes.c_int, ctypes.c_uint),
    "i2c_send": (ctypes.c_int, ctypes.c_uint, BYTE_PTR, ctypes.c_uint),
    "i2c_recv": (ctypes.c_int, ctypes.c_uint, BYTE_PTR, ctypes.c_uint),
    "i2c_read_register": (
        ctypes.c_int, ctypes.c_uint, ctypes.c_uint8, BYTE_PTR, ctypes.c_uint
    ),
    "spi_configure": (ctypes.c_int, ctypes.c_uint),
    "spi_exchange": (ctypes.c_int, BYTE_PTR, ctypes.c_uint),
}


class QnxTransport:
    def __init__(self, i2c=None, spi=None, library=None):
        defaults = (ROOT / "libpidog-qnx.so", ROOT / "build/libpidog-qnx.so")
        self.library = Path(library or os.environ.get("PIDOG_NATIVE_LIB") or
                            next((path for path in defaults if path.is_file()), defaults[0]))
        self.i2c_path = i2c or os.environ.get("PIDOG_I2C", "/dev/i2c1")
        default_spi = "/dev/io-spi/spi0/dev0"
        self.spi_path = (spi or os.environ.get("PIDOG_SPI")
                         or (default_spi if Path(default_spi).exists() else None))
        self.lock = RLock()
        self._native = None
        self._gpio = None
        self._i2c = None
        self._spi = None
        self._spi_hz = None
        self._hat = None

    @property
    def gpio(self):
        if self._gpio is None:
            try:
                module = importlib.import_module("rpi_gpio")
            except ImportError as exc:
                raise OSError("QNX rpi_gpio module is required for GPIO") from exc
            if hasattr(module, "setmode"):
                module.setmode(module.BCM)
            self._gpio = module
        return self._gpio

    def _call(self, name, *args):
        if self._native is None:
            lib = ctypes.CDLL(str(self.library))
            for operation, argtypes in SIGNATURES.items():
                function = getattr(lib, f"pidog_{operation}")
                function.argtypes = argtypes
                function.restype = ctypes.c_int
            self._native = lib
        status = getattr(self._native, f"pidog_{name}")(*args)
        if status:
            raise OSError(status, f"{name}: {os.strerror(status)}")

    def _open_i2c(self):
        if self._i2c is None:
            fd = os.open(self.i2c_path, os.O_RDWR)
            try:
                self._call("i2c_speed", fd, 100_000)
            except BaseException:
                os.close(fd)
                raise
            self._i2c = fd
        return self._i2c

    @staticmethod
    def _validate(address, length):
        if not 0 <= address <= 0x7f or not 1 <= length <= 256:
            raise ValueError("expected a 7-bit address and 1 to 256 transfer bytes")

    def send(self, address, data):
        self._validate(address, len(data))
        buffer = (ctypes.c_uint8 * len(data)).from_buffer_copy(bytes(data))
        with self.lock:
            self._call("i2c_send", self._open_i2c(), address, buffer, len(data))

    def receive(self, address, length, register=None):
        self._validate(address, length)
        buffer = (ctypes.c_uint8 * length)()
        with self.lock:
            fd = self._open_i2c()
            if register is None:
                self._call("i2c_recv", fd, address, buffer, length)
            else:
                if not 0 <= register <= 255:
                    raise ValueError("register must be one byte")
                self._call("i2c_read_register", fd, address, register, buffer, length)
        return bytes(buffer)

    def hat_address(self):
        with self.lock:
            if self._hat is None:
                requested = os.environ.get("PIDOG_HAT_ADDRESS")
                candidates = (int(requested, 0),) if requested else HAT_ADDRESSES
                for address in candidates:
                    try:
                        self.send(address, b"\x00")
                    except OSError as exc:
                        if exc.errno not in (errno.EIO, errno.ENXIO, errno.ENODEV,
                                             errno.EREMOTEIO if hasattr(errno, "EREMOTEIO")
                                             else errno.EIO):
                            raise
                    else:
                        self._hat = address
                        break
                if self._hat is None:
                    raise OSError(errno.ENXIO, f"Robot HAT did not respond on {self.i2c_path}")
            return self._hat

    def setup(self, pin, output=False, pull_up=False, initial=False):
        with self.lock:
            gpio = self.gpio
            if output:
                gpio.setup(pin, gpio.OUT)
                gpio.output(pin, gpio.HIGH if initial else gpio.LOW)
            else:
                gpio.setup(pin, gpio.IN, gpio.PUD_UP if pull_up else gpio.PUD_OFF)

    def read_pin(self, pin):
        return bool(self.gpio.input(pin))

    def write_pin(self, pin, value):
        self.gpio.output(pin, self.gpio.HIGH if value else self.gpio.LOW)

    def release(self, pin):
        with self.lock:
            # cleanup(channel) invalidates the shared driver connection on
            # the Pi 5 quick-start image. Return this line to high impedance.
            self.gpio.setup(pin, self.gpio.IN, self.gpio.PUD_OFF)

    def spi_setup(self, hz):
        with self.lock:
            if self._spi_hz == hz:
                return
            if self.spi_path:
                fd = os.open(self.spi_path, os.O_RDWR)
                try:
                    self._call("spi_configure", fd, hz)
                except BaseException:
                    os.close(fd)
                    raise
                if self._spi is not None:
                    os.close(self._spi)
                self._spi = fd
            else:
                try:
                    self.gpio.init_spi(round(500_000_000 / hz))
                except AttributeError as exc:
                    raise OSError("set PIDOG_SPI to the io-spi device for CE0") from exc
            self._spi_hz = hz

    def spi_exchange(self, data):
        with self.lock:
            if self._spi is None:
                received = [0] * len(data)
                response = self.gpio.write_read_spi(0, list(data), received)
                return bytes(received if response is None else response)
            buffer = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
            self._call("spi_exchange", self._spi, buffer, len(data))
            return bytes(buffer)

    def close(self):
        with self.lock:
            for attribute in ("_i2c", "_spi"):
                fd = getattr(self, attribute)
                if fd is not None:
                    os.close(fd)
                    setattr(self, attribute, None)
            self._spi_hz = None
            self._hat = None


def measure_echo(trigger, echo, timeout, *, clock=monotonic, delay=sleep):
    """Return distance in cm or -1 when the sensor times out."""
    deadline = clock() + timeout
    while echo.value():
        if clock() >= deadline:
            return -1.0
    trigger.value(1)
    try:
        # Busy-wait for the short trigger pulse. A scheduler sleep can overrun it.
        start = clock()
        while clock() - start < 0.000_010:
            pass
    finally:
        trigger.value(0)
    deadline = clock() + timeout
    while not echo.value():
        if clock() >= deadline:
            return -1.0
        delay(0)
    start = clock()
    while echo.value():
        if clock() - start >= timeout:
            return -1.0
    return (clock() - start) * 17_150
