"""Enroll the PiDog lab's public release key in Mender's persistent configuration."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

STORE = Path("/var/lib/mender")
SYSTEM_CONFIG = Path("/etc/mender/mender.conf")


def enroll(public_key, expected_hash):
    target = STORE / "pidog-release-public.pem"
    config = STORE / "mender.conf"
    pem = public_key.read_bytes()
    if hashlib.sha256(pem).hexdigest() != expected_hash.lower():
        raise ValueError("public PEM fingerprint differs from the signing workstation")
    if (not pem.startswith(b"-----BEGIN PUBLIC KEY-----") or pem.count(b"-----BEGIN ") != 1
            or not pem.rstrip().endswith(b"-----END PUBLIC KEY-----")):
        raise ValueError("expected a single public PEM key")
    subprocess.run(["openssl", "pkey", "-pubin", "-noout"], input=pem, check=True)

    def settings(path):
        return json.loads(path.read_text()) if path.exists() else {}

    persistent = settings(config)
    for data in (settings(SYSTEM_CONFIG), persistent):
        if "ArtifactVerifyKeys" in data or data.get("ArtifactVerifyKey", str(target)) != str(target):
            raise ValueError("existing Mender trust configuration requires a planned key rotation")
    with tempfile.TemporaryDirectory(dir=STORE) as staging:
        if not target.exists():
            with tempfile.NamedTemporaryFile(dir=staging, delete=False) as candidate:
                candidate.write(pem)
                candidate.flush()
                os.fsync(candidate.fileno())
            try:
                os.link(candidate.name, target)  # Publish a complete key without replacing another.
            except FileExistsError:
                pass  # Check the winning enrollment below.
        if target.read_bytes() != pem:
            raise ValueError("a different public key is already enrolled at " + str(target))
        if persistent.get("ArtifactVerifyKey") != str(target):
            persistent["ArtifactVerifyKey"] = str(target)
            with tempfile.NamedTemporaryFile(mode="w", dir=staging, delete=False) as temp:
                json.dump(persistent, temp, indent=2)
                temp.write("\n")
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp.name, config)
    print(f"Mender release verification key: {target}")
    print(f"SHA-256 of public PEM: {expected_hash.lower()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_key", type=Path)
    parser.add_argument("expected_sha256", help="SHA-256 of the public PEM on the workstation")
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("run on the QNX target with sudo")
    enroll(args.public_key, args.expected_sha256)
