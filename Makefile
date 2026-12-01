QCC ?= qcc
PYTHON ?= python3
QNX_ARCH ?= gcc_ntoaarch64le
QNX_CFLAGS ?= -O2 -Wall -Wextra -Werror

.PHONY: all test bundle camera
all: build/libpidog-qnx.so

build/libpidog-qnx.so: native/transport.c
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -fPIC -shared -o $@ $<

camera: build/pidog-snapshot

build/pidog-snapshot: native/snapshot.c
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -o $@ $< -lcamapi

test:
	$(PYTHON) -m unittest discover -s tests -v

bundle: all
	$(PYTHON) scripts/prepare.py --native build/libpidog-qnx.so --output dist/pidog-qnx
