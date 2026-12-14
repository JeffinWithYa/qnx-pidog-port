"""Check the PiDog single-file Mender workflow without a robot or persistent keys."""

import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_wag_artifact, install_wag_artifact, provision_release_key


class SignedReleaseTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "signing uses Linux or WSL")
    def test_sign_and_validate_with_disposable_keys(self):
        tool = shutil.which(os.environ.get("MENDER_ARTIFACT", "mender-artifact"))
        if not tool or not shutil.which("openssl"):
            self.skipTest("install mender-artifact and OpenSSL for the signing test")
        tool = str(Path(tool).resolve())
        helper = Path(__file__).resolve().parents[1] / "scripts/sign_wag_artifacts.sh"
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, MENDER_ARTIFACT=tool)
            ota = Path(home) / "build/ota"
            for count in (3, 5):
                build_wag_artifact.build(count, "qnx-aarch64le", ota / f"pidog-wag-{count}.mender", tool)
            subprocess.run(["bash", helper], cwd=home, env=env, check=True, capture_output=True)
            public = ota / "pidog-release-public.pem"
            for suffix, valid in (("3-signed", True), ("5-signed", True),
                                  ("5", False), ("5-other-signer", False)):
                with self.subTest(suffix=suffix):
                    artifact = ota / f"pidog-wag-{suffix}.mender"
                    self.assertTrue(artifact.is_file())
                    result = subprocess.run([tool, "validate", "-k", public, artifact],
                                            env=env, capture_output=True)
                    self.assertEqual(result.returncode == 0, valid, result.stderr)


class WagUpdateTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.artifact = self.root / "pidog-wag-5.mender"
        self.run_command = self.enterContext(patch("subprocess.run"))

    def test_build_validates_before_replacing_output(self):
        self.artifact.write_bytes(b"previous")

        def tool(command, *, check):
            self.assertTrue(check)
            if command[1] == "validate":
                self.assertEqual(Path(command[2]).read_bytes(), b"new")
                self.assertEqual(self.artifact.read_bytes(), b"previous")
                return
            self.assertEqual(command[:5], ["tool", "write", "module-image", "--type", "single-file"])
            args = list(zip(command[3::2], command[4::2]))
            options = dict(args)
            self.assertEqual(options["--compatible-types"], "qnx-aarch64le")
            self.assertEqual(options["--artifact-name"], "pidog-wag-5")
            self.assertEqual(options["--software-name"], "pidog-wag-count")
            self.assertEqual(options["--software-version"], "5")
            files = [Path(path) for option, path in args if option == "--file"]
            self.assertEqual({p.name: p.read_bytes() for p in files}, {
                "dest_dir": b"/data/pidog\n", "filename": b"wag-count\n",
                "permissions": b"644\n", "wag-count": b"5\n"})
            Path(options["--output-path"]).write_bytes(b"new")

        self.run_command.side_effect = tool
        build_wag_artifact.build(5, "qnx-aarch64le", self.artifact, "tool")
        self.assertEqual(self.run_command.call_count, 2)
        self.assertEqual(self.artifact.read_bytes(), b"new")

    def test_invalid_counts_do_not_build(self):
        for count in (-1, 0, 6, 2.5, True, "3"):
            with self.subTest(count=count), self.assertRaises(ValueError):
                build_wag_artifact.build(count, "qnx-aarch64le", self.artifact, "tool")
        self.run_command.assert_not_called()

    def test_installer_serves_one_file_and_propagates_rejection(self):
        self.artifact.write_bytes(b"candidate")

        def ssh(command, *, check):
            self.assertTrue(check)
            forward = command[command.index("-R") + 1]
            self.assertTrue(forward.startswith("127.0.0.1:18785:127.0.0.1:"))
            self.assertEqual(command[-6:], ["pidog-qnx", "sudo", "-n", "mender-update",
                                          "install", "http://127.0.0.1:18785/update.mender"])
            client = HTTPConnection("127.0.0.1", int(forward.rsplit(":", 1)[1]), timeout=3)
            try:
                client.request("GET", "/update.mender")
                self.assertEqual(client.getresponse().read(), b"candidate")
                client.request("GET", "/other")
                self.assertEqual(client.getresponse().status, 404)
            finally:
                client.close()
            raise subprocess.CalledProcessError(1, command)

        self.run_command.side_effect = ssh
        with self.assertRaises(subprocess.CalledProcessError):
            install_wag_artifact.install("pidog-qnx", self.artifact, 18785, [])
        self.run_command.assert_called_once()


class ReleaseKeyTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(provision_release_key, "STORE", root))
        self.system = root / "system.conf"
        self.enterContext(patch.object(provision_release_key, "SYSTEM_CONFIG", self.system))
        self.enterContext(patch("subprocess.run"))  # No real key material.
        self.public = root / "release.pem"
        self.public.write_bytes(b"-----BEGIN PUBLIC KEY-----\nfixture\n-----END PUBLIC KEY-----\n")
        self.digest = hashlib.sha256(self.public.read_bytes()).hexdigest()
        self.enrolled = root / "pidog-release-public.pem"
        self.config = root / "mender.conf"

    def test_enroll_preserves_settings_and_can_repeat(self):
        self.config.write_text('{"PollIntervalSeconds": 60}')
        for _ in range(2):
            provision_release_key.enroll(self.public, self.digest)
        self.assertEqual(self.public.read_bytes(), self.enrolled.read_bytes())
        self.assertEqual(json.loads(self.config.read_text()), {
            "PollIntervalSeconds": 60, "ArtifactVerifyKey": str(self.enrolled)})

    def test_refuse_wrong_fingerprint_or_different_key(self):
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            provision_release_key.enroll(self.public, "0" * 64)
        self.assertFalse(self.enrolled.exists())
        self.enrolled.write_bytes(b"prior trust")
        with self.assertRaisesRegex(ValueError, "different public key"):
            provision_release_key.enroll(self.public, self.digest)
        self.assertEqual(self.enrolled.read_bytes(), b"prior trust")
        self.assertFalse(self.config.exists())

    def test_refuse_conflicting_system_or_persistent_trust(self):
        for path in (self.system, self.config):
            for setting in ({"ArtifactVerifyKey": "/other.pem"}, {"ArtifactVerifyKeys": ["/other.pem"]}):
                with self.subTest(path=path, setting=setting):
                    path.write_text(json.dumps(setting))
                    with self.assertRaisesRegex(ValueError, "key rotation"):
                        provision_release_key.enroll(self.public, self.digest)
                    self.assertEqual(json.loads(path.read_text()), setting)
                    self.assertFalse(self.enrolled.exists())
                    path.unlink()
