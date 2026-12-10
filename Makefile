QCC ?= qcc
QXX ?= q++
PYTHON ?= python3
QNX_ARCH ?= gcc_ntoaarch64le
QNX_CFLAGS ?= -O2 -Wall -Wextra -Werror
CXXFLAGS ?= -O2 -Wall -Wextra -Werror
CFLAGS ?= -O2 -Wall -Wextra -Werror
CAMERA_CPPFLAGS ?=
CAMERA_LDLIBS ?= -lcamapi
CXX_COURSE := native/dog_lab.cpp native/dog_sim.cpp

.PHONY: all test bundle camera camera-plugin native host-native test-native test-ov5647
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

test-ov5647: build/test-ov5647
	./build/test-ov5647

build/test-ov5647: tests/test_ov5647.c native/ov5647_sensor.c native/ov5647_sensor.h
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(CC) -std=c11 $(CFLAGS) -Inative -o $@ $(filter %.c,$^)

build/libpidog-qnx.so: native/transport.c
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -fPIC -shared -o $@ $<

camera: build/pidog-snapshot

camera-plugin: build/libov5647_external_camera.so

build/pidog-snapshot: native/snapshot.c
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) $(CAMERA_CPPFLAGS) -o $@ $< $(CAMERA_LDLIBS)

build/ov5647_sensor.o: native/ov5647_sensor.c native/ov5647_sensor.h
	$(PYTHON) -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
	$(QCC) -V$(QNX_ARCH) -std=c11 $(QNX_CFLAGS) -fPIC -c -o $@ $<

build/libov5647_external_camera.so: native/ov5647_camera.cpp native/ov5647_link.cpp native/ov5647_link.hpp native/ov5647_sensor.h build/ov5647_sensor.o
	$(QXX) -V$(QNX_ARCH) -std=c++17 -D_QNX_SOURCE $(CXXFLAGS) $(CAMERA_CPPFLAGS) -fPIC -shared -o $@ $(filter %.cpp %.o,$^)

test:
	$(PYTHON) -m unittest discover -s tests -v

bundle: all
	$(PYTHON) scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --output dist/pidog-qnx
