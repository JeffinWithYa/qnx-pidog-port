"""Derive config/rpi5_algorithm_ov5647.json from libcamera's Pi 5 OV5647 tuning.

Input: src/ipa/rpi/pisp/data/ov5647.json at raspberrypi/libcamera tag
v0.5.1+rpt20250722 (BSD-2-Clause, Raspberry Pi Ltd):
https://raw.githubusercontent.com/raspberrypi/libcamera/v0.5.1%2Brpt20250722/src/ipa/rpi/pisp/data/ov5647.json

The QNX 8.0 IPA runs only the lux, AGC and AWB algorithms, so the others are dropped.
"""

import argparse
import json
from pathlib import Path

# 1536x864 mode: VTS 1199 lines of 27.8 us, integration up to VTS - 4.
MAX_SHUTTER_US = 33000
# The plugin closes the exposure loop itself (see native/ov5647_camera.cpp),
# so each AGC request must describe one frame rather than a smoothed history.
AGC_SPEED = 1.0
# The SunFounder OV5647 modules record about 0.7x the red of libcamera's
# calibration sample. The QNX front end also computes AWB statistics before
# black-level subtraction, which pulls every zone toward grey. Measured indoors
# on a PiDog and a PiCar: white surfaces read 3-5% low in red/green and 4-7%
# high in blue/green. Lowering SENSITIVITY_B moves the estimate along the
# colour-temperature curve and mostly removes red instead.
SENSITIVITY_R = 1.40
SENSITIVITY_B = 1.0
ROOT = Path(__file__).resolve().parents[1]


def derive(source):
    algorithms = {name: settings for entry in source["algorithms"] for name, settings in entry.items()}
    agc = json.loads(json.dumps(algorithms["rpi.agc"]))
    for channel in agc["channels"]:
        for mode in channel["exposure_modes"].values():
            mode["shutter"] = [min(value, MAX_SHUTTER_US) for value in mode["shutter"]]
        channel["speed"] = AGC_SPEED
    awb = {key: value for key, value in algorithms["rpi.awb"].items() if key != "enabled"}
    awb["sensitivity_r"] = SENSITIVITY_R
    awb["sensitivity_b"] = SENSITIVITY_B
    return {"version": 2.0, "target": "pisp",
            "algorithms": [{"rpi.lux": algorithms["rpi.lux"]}, {"rpi.agc": agc}, {"rpi.awb": awb}]}


ROW_WIDTH = {"weights": 15, "ct_curve": 3}


def layout(value, indent=0, key=None):
    """Format like libcamera's tuning files: short number lists stay on one line."""
    pad, inner = " " * indent, " " * (indent + 4)
    if isinstance(value, dict):
        items = [f'{inner}"{name}": {layout(item, indent + 4, name)}' for name, item in value.items()]
        return "{\n" + ",\n".join(items) + f"\n{pad}}}" if items else "{ }"
    if isinstance(value, list):
        if not value:
            return "[ ]"
        if all(isinstance(item, (int, float)) for item in value):
            width = ROW_WIDTH.get(key, 2)
            if key not in ROW_WIDTH and len(value) <= 6:
                return "[ " + ", ".join(json.dumps(item) for item in value) + " ]"
            rows = [", ".join(json.dumps(item) for item in value[i:i + width])
                    for i in range(0, len(value), width)]
            return "[\n" + ",\n".join(inner + row for row in rows) + f"\n{pad}]"
        return "[\n" + ",\n".join(inner + layout(item, indent + 4) for item in value) + f"\n{pad}]"
    return json.dumps(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="libcamera pisp/data/ov5647.json")
    parser.add_argument("--output", type=Path, default=ROOT / "config/rpi5_algorithm_ov5647.json")
    args = parser.parse_args()
    tuning = derive(json.loads(args.source.read_text(encoding="utf-8")))
    text = layout(tuning) + "\n"
    assert json.loads(text) == tuning
    args.output.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
