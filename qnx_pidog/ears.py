"""PiDog's SPI sound direction board."""

from time import sleep

from .hat import Pin, transport


class SoundDirection:
    def __init__(self, busy_pin=6):
        self._bus = transport()
        self._bus.spi_setup(10_000_000)
        self._busy = Pin(busy_pin)
        self.busy_reset()

    def busy_reset(self):
        self._busy.setup(Pin.OUT, initial=True)
        sleep(0.010)
        self._busy.setup(Pin.IN)

    def isdetected(self):
        return not self._busy.value()

    def read(self):
        try:
            data = self._bus.spi_exchange(bytes(6))
            if len(data) != 6:
                raise OSError("sound direction module returned a short SPI reply")
            angle = int.from_bytes(data[4:], "little")
            return (160 - angle) % 360 if 0 <= angle < 360 else -1
        finally:
            self.busy_reset()

    def close(self):
        self._busy.close()
