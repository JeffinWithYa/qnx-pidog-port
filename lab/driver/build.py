"""Build the PiDog IMU resource-manager lab from a checkout or offline course."""
import argparse
import os
from pathlib import Path
import subprocess


LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--host-test", action="store_true")
    mode.add_argument("--qnx", action="store_true")
    parser.add_argument("--starter", action="store_true", help="use your editable starter decoder")
    args = parser.parse_args()
    output = ROOT / "build" / "imu-driver"
    if args.starter:
        output /= "starter"
    output.mkdir(parents=True, exist_ok=True)
    cxx_flags = ["-std=c++17", "-Wall", "-Wextra", "-Werror"]
    if args.starter:
        cxx_flags += ["-I", str(LAB / "starter")]
    cxx_flags += ["-I", str(LAB)]

    if args.host_test:
        exe = output / ("test-sensor.exe" if os.name == "nt" else "test-sensor")
        subprocess.run([os.environ.get("CXX", "c++"), *cxx_flags, LAB / "test_sensor.cpp",
                        "-o", exe], check=True)
        return subprocess.run([exe]).returncode

    qnx = ["-Vgcc_ntoaarch64le", "-D_QNX_SOURCE"]
    obj = output / "transport.o"
    subprocess.run(["qcc", *qnx, "-std=c11", "-Wall", "-Wextra", "-Werror", "-c",
                    ROOT / "native" / "transport.c", "-o", obj], check=True)
    for name, source, extra in [("imu-service", "imu_service.cpp", [obj]),
                                ("imu-client", "imu_client.cpp", [])]:
        subprocess.run(["q++", *qnx, *cxx_flags, LAB / source, *extra, "-o", output / name],
                       check=True)
    print(f"Built imu-service and imu-client in {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
