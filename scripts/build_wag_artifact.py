"""Build a Mender single-file update for PiDog's tail wag count."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def build(count, device_type, output, tool):
    if type(count) is not int or not 1 <= count <= 5:
        raise ValueError("wag count must be an integer from 1 to 5")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        stage = Path(directory)
        artifact = stage / "update.mender"
        command = [tool, "write", "module-image", "--type", "single-file",
                   "--compatible-types", device_type, "--artifact-name", f"pidog-wag-{count}",
                   "--software-name", "pidog-wag-count", "--software-version", str(count),
                   "--output-path", str(artifact)]
        for name, value in (("dest_dir", "/data/pidog"), ("filename", "wag-count"),
                            ("permissions", "644"), ("wag-count", str(count))):
            payload = stage / name
            payload.write_bytes((value + "\n").encode("ascii"))
            command.extend(["--file", str(payload)])
        subprocess.run(command, check=True)
        subprocess.run([tool, "validate", str(artifact)], check=True)
        artifact.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, choices=range(1, 6), required=True)
    parser.add_argument("--device-type", required=True, help="value in /var/lib/mender/device_type")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mender-artifact", default=os.environ.get("MENDER_ARTIFACT", "mender-artifact"))
    args = parser.parse_args()
    build(args.count, args.device_type, args.output, args.mender_artifact)
