QCC ?= qcc
QXX ?= q++
PYTHON ?= python3
QNX_ARCH ?= gcc_ntoaarch64le
QNX_CFLAGS ?= -O2 -Wall -Wextra -Werror
CXXFLAGS ?= -O2 -Wall -Wextra -Werror
CXX_COURSE := native/dog_lab.cpp native/dog_sim.cpp

.PHONY: all test bundle camera native host-native test-native
all: build/libpidog-qnx.so native

native: build/pidog-native

host-native: build/pidog-native-host

build/pidog-native-host: $(CXX_COURSE) native/dog_lab.hpp
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(CXX) -std=c++17 $(CXXFLAGS) -o $@ $(CXX_COURSE)

build/transport.o: native/transport.c
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -c -o $@ $<

build/pidog-native: $(CXX_COURSE) native/dog_qnx.cpp native/dog_lab.hpp build/transport.o
	$(QXX) -V$(QNX_ARCH) -std=c++17 -D_QNX_SOURCE $(CXXFLAGS) -o $@ $(CXX_COURSE) native/dog_qnx.cpp build/transport.o -lsocket

test-native: host-native
	$(PYTHON) tests/check_native.py ./build/pidog-native-host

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
	$(PYTHON) scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --output dist/pidog-qnx
