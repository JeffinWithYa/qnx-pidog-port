"""Serve one local Mender artifact to PiDog over SSH and leave it pending verification."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
from threading import Thread


def install(target, artifact, remote_port, ssh_options):
    if not artifact.is_file():
        raise FileNotFoundError(artifact)
    if not 1 <= remote_port <= 65535:
        raise ValueError("expected an SSH forwarding port from 1 to 65535")

    class ArtifactHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/update.mender":
                self.send_error(404)
                return
            with artifact.open("rb") as payload:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.fstat(payload.fileno()).st_size))
                self.end_headers()
                shutil.copyfileobj(payload, self.wfile)

    with ThreadingHTTPServer(("127.0.0.1", 0), ArtifactHandler) as server:
        forward = f"127.0.0.1:{remote_port}:127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            options = [word for option in ssh_options for word in ("-o", option)]
            subprocess.run(["ssh", "-T", "-o", "ExitOnForwardFailure=yes", *options,
                            "-R", forward, "--", target, "sudo", "-n", "mender-update",
                            "install", f"http://127.0.0.1:{remote_port}/update.mender"], check=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="PiDog SSH alias (pidog-qnx) or user@host")
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--remote-port", type=int, default=18785)
    parser.add_argument("-o", dest="options", action="append", default=[], help="SSH option")
    args = parser.parse_args()
    try:
        install(args.target, args.artifact, args.remote_port, args.options)
    except subprocess.CalledProcessError as exc:
        # SSH already printed the target client's verdict, including a rejected signature.
        raise SystemExit(exc.returncode)
