"""Audio and capture adapters for the multimedia services on QNX images."""

import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from threading import Lock
import wave

from .hat import Pin, transport
from .transport import ROOT

SOUNDS = Path(os.environ.get("PIDOG_SOUNDS", ROOT / "sounds"))


def sound_file(name):
    path = Path(name).expanduser()
    if path.is_file():
        return path
    for extension in (".wav", ".aac", ".mp3"):
        path = SOUNDS / f"{name}{extension}"
        if path.is_file():
            return path
    raise FileNotFoundError(f"sound {name!r} was not found in {SOUNDS}")


def tone(path, hz=523):
    """Write a short, original PCM tone with a fade at either end."""
    rate, samples = 16_000, 3_200
    values = (int(6000 * min(1, n / 160, (samples - n) / 160)
                  * math.sin(math.tau * hz * n / rate)) for n in range(samples))
    with wave.open(os.fspath(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(struct.pack(f"<{samples}h", *values))


class Music:
    def __init__(self):
        self._lock = Lock()
        self._player = None
        self._temporary = None
        self._speaker = None

    def _close_playback(self):
        if self._player is not None and self._player.poll() is None:
            self._player.terminate()
            try:
                self._player.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._player.kill()
                self._player.wait()
        self._player = None
        if self._temporary:
            self._temporary.cleanup()
            self._temporary = None

    def sound_play_threading(self, path, volume=100):
        volume = float(volume)
        if not 0 <= volume <= 100:
            raise ValueError("volume must be between 0 and 100")
        if getattr(transport(), "simulated", False):
            return None
        with self._lock:
            self._close_playback()
            try:
                path = Path(path).resolve()
                if path.suffix.lower() == ".mp3" or volume != 100:
                    converter = shutil.which("ffmpeg")
                    if not converter:
                        raise OSError("ffmpeg is required for MP3 or software volume. "
                                      "Prepare WAV files on the host or use volume=100.")
                    self._temporary = tempfile.TemporaryDirectory(prefix="pidog-audio-")
                    wav = Path(self._temporary.name) / "play.wav"
                    subprocess.run([converter, "-nostdin", "-loglevel", "error",
                                    "-i", str(path), "-af", f"volume={volume / 100}",
                                    str(wav)], check=True, timeout=30)
                    path = wav
                speaker = os.environ.get("PIDOG_SPEAKER_GPIO")
                if speaker is not None and self._speaker is None:
                    pin = Pin(int(speaker))
                    pin.setup(Pin.OUT, initial=True)
                    self._speaker = pin
                command = [os.environ.get("PIDOG_PLAYER", "mmrplay")]
                device = os.environ.get("PIDOG_AUDIO_OUT")
                if device:
                    command.extend(["-a", device])
                self._player = subprocess.Popen([*command, str(path)])
                return self._player
            except BaseException:
                self._close_playback()
                raise

    def sound_play(self, path, volume=100):
        player = self.sound_play_threading(path, volume)
        if player is not None:
            try:
                status = player.wait()
                if status:
                    raise subprocess.CalledProcessError(status, player.args)
            finally:
                with self._lock:
                    if self._player is player:
                        self._close_playback()

    def close(self):
        with self._lock:
            self._close_playback()
            if self._speaker:
                self._speaker.value(0)
                self._speaker.close()
                self._speaker = None


def record_wav(output, seconds=3):
    """Capture a WAV using the QNX arecord utility."""
    if not 0 < seconds <= 300:
        raise ValueError("recording duration must be between 0 and 300 seconds")
    output = Path(output).resolve()
    command = [os.environ.get("PIDOG_RECORDER", "arecord"),
               "-d", str(seconds)]
    device = os.environ.get("PIDOG_AUDIO_IN")
    if device:
        command.extend(["-D", device])
    subprocess.run([*command, str(output)], check=True, timeout=seconds + 10)
    with wave.open(os.fspath(output), "rb") as wav:
        if not wav.getnframes():
            raise OSError("the recorder produced an empty WAV file")
    return output


def physical_camera_unit():
    """Select the first registered Pi 5 CSI connector, in Quick Start unit order."""
    for unit in (3, 4):
        if Path(f"/dev/sensor/camera{unit}").exists():
            return unit
    raise FileNotFoundError("No CSI camera registered at /dev/sensor/camera3 or camera4")


def snapshot(output, unit=None):
    """Capture one PPM frame from the optional QNX Camera API helper."""
    if unit is None:
        unit = physical_camera_unit()
    output = Path(output).resolve()
    default = ROOT / "pidog-snapshot"
    helper = os.environ.get("PIDOG_CAMERA", os.fspath(default))
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".pidog-camera-") as directory:
        temporary = Path(directory) / "snapshot.ppm"
        subprocess.run([helper, str(unit), str(temporary)], check=True, timeout=15)
        with temporary.open("rb") as frame:
            if frame.read(3) != b"P6\n":
                raise OSError("camera helper did not write a P6 PPM frame")
        os.replace(temporary, output)
    return output
