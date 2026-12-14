"""Regression checks for packaging a PiDog kit on Windows."""

from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from scripts import prepare


def sharing_violation():
    error = PermissionError("temporary Git directory is in use")
    error.winerror = 32
    return error


class PrepareTest(unittest.TestCase):
    def test_retry_locked_checkout(self):
        with patch.object(prepare.tempfile, "TemporaryDirectory") as temporary, \
                patch.object(prepare.time, "sleep"):
            temporary.return_value.name = "work"
            cleanup = temporary.return_value.cleanup
            cleanup.side_effect = [sharing_violation(), None]
            with prepare.build_workspace(Path("build")) as work:
                self.assertEqual(work, Path("work"))
            self.assertEqual(cleanup.call_count, 2)

    def test_locked_checkout_does_not_hide_build_failure(self):
        with patch.object(prepare.tempfile, "TemporaryDirectory") as temporary, \
                patch.object(prepare.time, "sleep"):
            temporary.return_value.name = "work"
            temporary.return_value.cleanup.side_effect = sharing_violation()
            with self.assertWarnsRegex(RuntimeWarning, "Temporary build files"), \
                    self.assertRaisesRegex(ValueError, "build failed"):
                with prepare.build_workspace(Path("build")):
                    raise ValueError("build failed")

    def test_repackage_completed_kit(self):
        with tempfile.TemporaryDirectory() as folder:
            kit = Path(folder) / "mission-kit"
            agent = kit / "lab/missions/dog_agent.py"
            agent.parent.mkdir(parents=True)
            agent.write_bytes(b"# agent")
            (kit / "pidog-native").write_bytes(b"controller")
            archive = Path(folder) / "pidog-qnx.tar"
            archive.write_bytes(b"stale")
            prepare.write_archive(kit, archive)
            with tarfile.open(archive) as bundle:
                self.assertEqual(bundle.extractfile("pidog-qnx/lab/missions/dog_agent.py").read(), b"# agent")
                self.assertEqual(bundle.getmember("pidog-qnx/pidog-native").mode, 0o755)
