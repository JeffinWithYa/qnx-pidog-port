"""A first deployment exercise. Copy this one file to the target and run it."""

from importlib.util import find_spec
from pathlib import Path
import platform


def main():
    print(f"OS: {platform.system()} {platform.release()}")
    print(f"CPU: {platform.machine()}")
    print(f"Python: {platform.python_version()}")
    print(f"Home: {Path.home()}")
    print(f"rpi_gpio module: {'found' if find_spec('rpi_gpio') else 'missing'}")


if __name__ == "__main__":
    main()
