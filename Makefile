QCC ?= qcc
QXX ?= q++
PYTHON ?= python3
QNX_ARCH ?= gcc_ntoaarch64le
QNX_CFLAGS ?= -O2 -Wall -Wextra -Werror
CXXFLAGS ?= -O2 -Wall -Wextra -Werror
CFLAGS ?= -O2 -Wall -Wextra -Werror
CAMERA_CPPFLAGS ?=
CAMERA_LDLIBS ?= -lcamapi
CXX_COURSE := native/dog_lab.cpp native/dog_sim.cpp native/dog_motion.cpp native/dog_devices.cpp
COURSE_HEADERS := native/dog_lab.hpp native/dog_motion.hpp native/dog_devices.hpp
ifneq (,$(filter cmd.exe cmd,$(notdir $(SHELL))))
MKDIR = if not exist "$(subst /,\,$(@D))" mkdir "$(subst /,\,$(@D))"
else
MKDIR = mkdir -p $(@D)
endif

.PHONY: all test bundle camera camera-plugin native host-native test-native test-ov5647
all: build/libpidog-qnx.so native

native: build/pidog-native

host-native: build/pidog-native-host

build/pidog-native-host: $(CXX_COURSE) $(COURSE_HEADERS)
	$(MKDIR)
	$(CXX) -std=c++17 $(CXXFLAGS) -o $@ $(CXX_COURSE)

build/transport.o: native/transport.c
	$(MKDIR)
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -c -o $@ $<

build/pidog-native: $(CXX_COURSE) native/dog_qnx.cpp $(COURSE_HEADERS) build/transport.o
	$(QXX) -V$(QNX_ARCH) -std=c++17 -D_QNX_SOURCE $(CXXFLAGS) -o $@ $(filter %.cpp %.o,$^)

build/test-native: tests/test_native.cpp native/dog_motion.cpp native/dog_devices.cpp native/dog_sim.cpp $(COURSE_HEADERS)
	$(MKDIR)
	$(CXX) -std=c++17 $(CXXFLAGS) -Inative -o $@ $(filter %.cpp,$^)

test-native: host-native build/test-native
	./build/test-native

.PHONY: test-cli imu-driver test-imu
test-cli: host-native
	$(PYTHON) tests/check_native.py ./build/pidog-native-host

IMU_DIR := build/imu-driver$(if $(STARTER),/starter)
IMU_FLAGS := -std=c++17 $(CXXFLAGS) $(if $(STARTER),-Ilab/driver/starter) -Ilab/driver
IMU_HEADERS := lab/driver/sh3001.hpp $(if $(STARTER),lab/driver/starter,lab/driver)/decode.hpp
test-imu: $(IMU_DIR)/test-sensor
	./$<

$(IMU_DIR)/test-sensor: lab/driver/test_sensor.cpp lab/driver/fixture.hpp $(IMU_HEADERS)
	$(MKDIR)
	$(CXX) $(IMU_FLAGS) -o $@ $<

imu-driver: $(IMU_DIR)/imu-service $(IMU_DIR)/imu-client

$(IMU_DIR)/imu-service: lab/driver/imu_service.cpp lab/driver/fixture.hpp lab/driver/protocol.hpp $(IMU_HEADERS) build/transport.o
	$(MKDIR)
	$(QXX) -V$(QNX_ARCH) -D_QNX_SOURCE $(IMU_FLAGS) -o $@ $< build/transport.o

$(IMU_DIR)/imu-client: lab/driver/imu_client.cpp lab/driver/protocol.hpp $(IMU_HEADERS)
	$(MKDIR)
	$(QXX) -V$(QNX_ARCH) -D_QNX_SOURCE $(IMU_FLAGS) -o $@ $<

test-ov5647: build/test-ov5647
	./build/test-ov5647

build/test-ov5647: tests/test_ov5647.c native/ov5647_sensor.c native/ov5647_sensor.h
	$(MKDIR)
	$(CC) -std=c11 $(CFLAGS) -Inative -o $@ $(filter %.c,$^)

build/libpidog-qnx.so: native/transport.c
	$(MKDIR)
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) -fPIC -shared -o $@ $<

camera: build/pidog-snapshot

camera-plugin: build/libov5647_external_camera.so

build/pidog-snapshot: native/snapshot.c
	$(MKDIR)
	$(QCC) -V$(QNX_ARCH) $(QNX_CFLAGS) $(CAMERA_CPPFLAGS) -o $@ $< $(CAMERA_LDLIBS)

build/ov5647_sensor.o: native/ov5647_sensor.c native/ov5647_sensor.h
	$(MKDIR)
	$(QCC) -V$(QNX_ARCH) -std=c11 $(QNX_CFLAGS) -fPIC -c -o $@ $<

build/libov5647_external_camera.so: native/ov5647_camera.cpp native/ov5647_link.cpp native/ov5647_link.hpp native/ov5647_sensor.h build/ov5647_sensor.o
	$(QXX) -V$(QNX_ARCH) -std=c++17 -D_QNX_SOURCE $(CXXFLAGS) $(CAMERA_CPPFLAGS) -fPIC -shared -o $@ $(filter %.cpp %.o,$^)

test:
	$(PYTHON) -m unittest discover -s tests -v

bundle: all
	$(PYTHON) scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --output dist/pidog-qnx
