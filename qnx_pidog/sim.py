"""Deterministic fake at the I2C, GPIO, and SPI boundary."""

from collections import deque
from threading import RLock


class SimTransport:
    simulated = True
    simulated_distance = 42.0

    def __init__(self):
        self.lock = RLock()
        self.transactions = deque(maxlen=4096)
        self.pins = {}
        self._battery = deque()
        self._hat = 0x14

    def hat_address(self):
        return self._hat

    def send(self, address, data):
        with self.lock:
            self.transactions.append(("send", address, bytes(data)))
            if address == self._hat and data == b"\x13\x00\x00":
                self._battery = deque((0x0c, 0x80))

    def receive(self, address, length, register=None):
        with self.lock:
            self.transactions.append(("receive", address, length, register))
            if (address, length, register) == (self._hat, 1, None) and self._battery:
                return bytes([self._battery.popleft()])
            if (address, length, register) == (0x36, 1, 0x0f):
                return b"\x61"
            if (address, length, register) == (0x36, 12, 0):
                return bytes.fromhex("00 c0 00 00 00 00 00 00 00 00 00 00")
            if (address, length, register) == (0x57, 3, 0):
                return (420_000).to_bytes(3, "big")
            return bytes(length)

    def setup(self, pin, output=False, pull_up=False, initial=False):
        self.pins[pin] = initial if output else (pull_up or pin == 6)

    def read_pin(self, pin):
        return self.pins[pin]

    def write_pin(self, pin, value):
        self.pins[pin] = bool(value)

    def release(self, pin):
        self.pins.pop(pin, None)

    def spi_setup(self, hz):
        self.transactions.append(("spi", hz))

    def spi_exchange(self, data):
        self.transactions.append(("exchange", bytes(data)))
        return bytes.fromhex("00 00 00 00 a0 00")

    def close(self):
        self.pins.clear()
