"""Check the camera bundle contents and CSI camera selection."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from qnx_pidog import media
from scripts.prepare import ROOT, add_camera_plugin


class CameraTests(unittest.TestCase):
    def test_plugin_ships_with_its_installer_tuning_and_licenses(self):
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory)
            plugin = stage / "camera.so"
            plugin.write_bytes(b"test plugin")
            add_camera_plugin(stage, plugin)
            self.assertEqual((stage / "libov5647_external_camera.so").read_bytes(), b"test plugin")
            for staged, source in (("configure_ov5647.py", "scripts/configure_ov5647.py"),
                                   ("rpi5_algorithm_ov5647.json", "config/rpi5_algorithm_ov5647.json"),
                                   ("LICENSES/Apache-2.0.txt", "LICENSES/Apache-2.0.txt"),
                                   ("LICENSES/BSD-2-Clause.txt", "LICENSES/BSD-2-Clause.txt"),
                                   ("LICENSES/OV5647-NOTICE.txt", "LICENSES/OV5647-NOTICE.txt")):
                self.assertEqual((stage / staged).read_bytes(), (ROOT / source).read_bytes(), staged)

    def test_csi_autodetection_uses_registered_physical_connector(self):
        with patch.object(Path, "exists", autospec=True, side_effect=lambda p: p.name == "camera4"):
            self.assertEqual(media.physical_camera_unit(), 4)
        with patch.object(Path, "exists", return_value=False):
            with self.assertRaises(FileNotFoundError):
                media.physical_camera_unit()

    def test_snapshot_passes_the_detected_unit_to_the_helper(self):
        def capture(command, **_):
            Path(command[2]).write_bytes(b"P6\n1 1\n255\n\x00\x00\x00")

        with tempfile.TemporaryDirectory() as directory, \
             patch.object(media, "physical_camera_unit", return_value=4), \
             patch.object(media.subprocess, "run", side_effect=capture) as run:
            frame = media.snapshot(Path(directory) / "frame.ppm")
            self.assertEqual(run.call_args.args[0][1], "4")
            self.assertEqual(frame.read_bytes()[:3], b"P6\n")


if __name__ == "__main__":
    unittest.main()
