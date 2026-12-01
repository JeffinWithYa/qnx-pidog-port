## 9. Give PiDog a local survey mission

Ask PiDog to look left and right from its current position. You will run the same C++ skill three ways. First inspect its poses on a workstation. Then connect it to the simulated Robot HAT. Finally let a model running on the Pi choose between the survey and holding still. The survey moves the head in yaw, with fixed roll and pitch. Capturing an image is a separate operation in the camera chapter.

#### Replay a decision before loading a model

On a Linux, macOS or WSL workstation, run these commands from the repository root. The only dependencies for this part are a C++17 compiler and Python 3.10 or newer.

```sh
mkdir -p build
c++ -std=c++17 -O2 -Wall -Wextra -Werror lab/missions/survey.cpp -o build/pidog-survey-host
./build/pidog-survey-host LOOK
python3 lab/missions/agent.py --skill build/pidog-survey-host --replay LOOK
python3 lab/missions/agent.py --skill build/pidog-survey-host --replay HOLD
echo $?
```

The first run prints the three planned yaw angles. The second passes each angle through the same calibrated head adapter used on the board and writes to a simulated bus. The third prints `intent=HOLD source=replay` and exits with status 2 before opening a head adapter.

```text
intent=LOOK source=replay
survey yaw=-15
survey yaw=15
survey yaw=0
```

#### Follow a pose across the process boundary

The C++ skill owns the ordered pose list. In `--frames` mode it writes one yaw value to a pipe, flushes the stream, and waits up to 1.5 seconds for a one-byte receipt. Trace the call to `poll()` in `acknowledged()`. QNX can put the waiting thread to sleep while the adapter works. An interrupted wait recomputes its remaining budget against `steady_clock`, so repeated signals cannot extend the deadline indefinitely.

```cpp lab/missions/survey.cpp
std::cout << yaw << std::endl;
if (!std::cout || !acknowledged(STDIN_FILENO, Clock::now() + 1500ms)) {
    std::cerr << "hold: head frame unacknowledged\n";
    return 2;
}
```

The adapter starts `Robot([4, 6, 5], "head", [0, 0, 45], ...)`, which fixes the three channels and the pitch offset locally. After validating the yaw, it applies the calibrated command and returns the receipt. This receipt says the write and the software settling interval completed. Mechanical position would need independent feedback.

```python lab/missions/agent.py
head.servo_move([yaw, 0, 45], speed=70)
skill.stdin.write("+")
skill.stdin.flush()
```

**Exercise** Run `printf '!' | ./build/pidog-survey-host --frames LOOK`. The first line is `-15`, then the skill reports an unacknowledged frame and exits with status 2. Replace `!` with `+++` to acknowledge all three waiting points in this pipe exercise. The automated deadline test leaves the pipe open without replying. [Mission tests](../tests/test_missions.py)

#### Build for QNX and start the on-board model

From the workstation clone, use the SDP environment from chapter 4. The extracted PiDog bundle supplies `lab/missions/agent.py`, the ROS sources and the head adapter.

```sh
q++ -Vgcc_ntoaarch64le -D_QNX_SOURCE -std=c++17 -O2 lab/missions/survey.cpp -o build/pidog-survey
scp build/pidog-survey pidog-qnx:pidog-lab/pidog-qnx/
```

Download `qwen2.5-0.5b-instruct-q4_k_m.gguf` from the model publisher to the workstation and copy the file with the following command. The model has its own license. QNX publishes an AArch64 build of llama.cpp with GGUF loading, grammar-constrained generation and an HTTP server. This lab uses CPU inference on the Pi 5. [Qwen model files](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/main) · [QNX llama.cpp lab](https://qnx.github.io/codelabs/running-llama-cpp-qnx/index.html) · [QNX AArch64 package index](https://repo.oss.qnx.com/8.0.3/extra/aarch64/)

```sh
scp qwen2.5-0.5b-instruct-q4_k_m.gguf pidog-qnx:pidog-lab/
```

On the **PiDog**, use the package versions recorded for the Quick Start lab image. Keep the model server running in this terminal.

```sh
cd ~/pidog-lab/pidog-qnx
chmod u+x pidog-survey
python3 lab/missions/agent.py --replay LOOK
sudo apk --no-cache add llama.cpp=0.0.9006-r1 llama-server=0.0.9006-r1
export LD_LIBRARY_PATH="/usr/lib/llama.cpp${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
llama-server -m ../qwen2.5-0.5b-instruct-q4_k_m.gguf -ngl 0 --device BLAS -c 1024 -t 2 --host 127.0.0.1 --port 8081
```

In a second SSH session, let the model choose the skill. The HTTP adapter requests one digit using the grammar `root ::= "2" | "3"`. It checks the response again and maps the digit to `LOOK` or `HOLD`. The C++ worker supplies the yaw limits and timing. A slow model can delay the decision while the motion process remains idle. A grammar limits the answer's shape. Whether the model understood the task is something you can measure. [llama.cpp grammars](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)

```sh
cd ~/pidog-lab/pidog-qnx
python3 lab/missions/agent.py --model-port 8081 --task 'Look left and right in place.'
python3 lab/missions/agent.py --model-port 8081 --task 'Walk to the door.'
```

**Checkpoint** The survey request should yield `intent=LOOK source=llama-server` followed by three simulated frames. For the walking request, record the actual choice and compare it with the expected `HOLD`. Stop the model server, repeat either request, and confirm there is no yaw output. Restart the server for the next chapter.

For an optional physical head survey, first verify the calibration for this specific dog in the servo chapter and clear the head's travel. Keep the dog stationary and start with the simulated model run above. From the PiDog console, append `--hardware --arm --config "$HOME/.config/pidog/pidog.conf"` to the live survey command. The adapter checks the three head offsets and survey travel before opening the HAT. The local worker requests the centered pose during cleanup. The robot's power switch provides independent control. [Head adapter implementation](../lab/missions/agent.py)

## 10. Hand a mission from PiCar to PiDog over ROS 2

A PiCar approaches its marker and stops at stand-off. Its PiDog teammate waits for that state, surveys the area from its current position and acknowledges completion. Start by running both roles in separate terminals on one PiDog. You can then move the PiCar role to a second board without changing the message definition.

#### Choose the boundary between the robots

ROS 2 Jazzy supplies typed messages, discovery, QoS and inspection tools for the inter-robot link. Its Fast DDS implementation speaks the OMG DDSI-RTPS wire protocol. QNX messages and pulses serve the board-local GPIO and camera drivers from earlier chapters. QNX's POSIX Publish Subscribe provides another local option for sharing state among processes. Keeping head angles and calibration local lets the fleet protocol express task progress using four fields. [QNX ROS 2 port](https://github.com/qnx-ports/build-files/blob/main/ports/ros2/ros2-jazzy/README.md) · [OMG DDSI-RTPS](https://www.omg.org/spec/DDSI-RTPS/) · [QNX POSIX Publish Subscribe](https://github.com/qnx/qnx-posix-publish-subscribe)

```text lab/missions/ros2/qnx_robot_mission/msg/MissionStatus.msg
string<=32 mission_id
uint32 sequence
uint8 robot
uint8 state
```

The included package and UDP profile are a pinned snapshot of the PiCar course. Both boards build the same ROS interface. In the C++ receive callback, a fresh status must match the expected robot and mission ID, have a strictly increasing sequence, and carry a defined state before it can renew the local peer lease. Each controller measures elapsed time on its own steady clock. The two clocks can have different wall-clock settings. [Pinned ROS package](../lab/missions/ros2/UPSTREAM) · [C++ mission peer](../lab/missions/ros2/qnx_robot_mission/src/mission_peer.cpp)

#### Build and inspect the two roles

On PiDog, build the included package from the deployed bundle. ROS interface generation needs the Python development packages on this Quick Start image.

```sh
cd ~/pidog-lab/pidog-qnx
sudo apk --no-cache add ros2-jazzy=20260128-r1 python3-dev python3-numpy-dev
. /opt/ros/jazzy/setup.sh
colcon build --merge-install --base-paths lab/missions/ros2 --cmake-args -DCMAKE_BUILD_TYPE=Release
```

Run the next block in **each** participating PiDog shell. A separate ROS domain keeps other teams' nodes out of the exercise. Choose a domain shared by your own terminals. The supplied Fast DDS profile selects UDPv4, which also allows the same transport to work across two devices. [UDPv4 profile](../lab/missions/ros2/fastdds-qnx.xml)

```sh
cd ~/pidog-lab/pidog-qnx
. /opt/ros/jazzy/setup.sh
. install/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=24
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/lab/missions/ros2/fastdds-qnx.xml"
ros2 interface show qnx_robot_mission/msg/MissionStatus
```

Start the dog role in terminal A and the simulated car role in terminal B. Both processes stay alive to publish their final status. Open a third configured shell to inspect the topic.

```sh
# A · PiDog with an in-memory Robot HAT
ros2 run qnx_robot_mission mission_peer pidog survey01 python3 lab/missions/agent.py --replay LOOK
# B · PiCar stand-in with an immediately successful worker
ros2 run qnx_robot_mission mission_peer picar survey01
# C · Inspect live status
ros2 topic echo /qnx_robot_training/mission/pidog
```

| Watch the terminal | What the event tells you |
| --- | --- |
| Car prints `peer ready`, then `local stand-off` | The peer discovered the dog and completed its configured worker. In this run the car worker is simulated. |
| Dog prints `peer stand-off`, then `local working` | Its ROS callback accepted the peer state and started the local head process. |
| Dog prints the three yaw values, then `local surveyed` | Its local worker exited successfully. |
| Car prints `peer surveyed` | The acknowledgment made a return trip through DDS. |

#### Move the car role to PiCar

Stop the first run with Ctrl-C in each terminal. On PiDog, keep the chapter 9 model server running. On PiCar, deploy the companion course, build its ROS package and start its local model server. The companion model uses a generated camera frame and simulated motors by default. Apply the same domain and middleware settings on both boards and set each profile path to its local copy. [PiCar model and ROS setup](https://github.com/JeffinWithYa/qnx-picar-port/blob/8f1aa4970e4c3d8296b2f59dd890853456da32ac/docs/codelab.md#13-give-the-picar-a-local-llm-mission)

Set `ROS_STATIC_PEERS` to the other board's numeric address in each peer shell. Replace the example addresses with your actual ones. Check `route -n get PEER_IP` on both boards if discovery fails. Chapter 1 covers duplicate wireless identities.

```sh
# PiDog, in the PiDog bundle with its ROS environment loaded
export ROS_STATIC_PEERS=192.168.2.35
ros2 run qnx_robot_mission mission_peer pidog survey02 python3 lab/missions/agent.py --model-port 8081
# PiCar, in the PiCar bundle with its ROS environment loaded
export ROS_STATIC_PEERS=192.168.2.40
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
ros2 run qnx_robot_mission mission_peer picar survey02 python3 lab/agent_mission.py --require-standoff
```

**Checkpoint** Compare both logs. On the car, look for `intent=APPROACH_AND_LOOK source=llama-server`, the range guard's stand-off and finally `peer surveyed`. On the dog, look for `peer stand-off`, `intent=LOOK source=llama-server`, the three head poses and `local surveyed`. Those observations separately establish what inference chose, what the controller did and what reached the other board.

In the two-board bench run, the marker occupied 7.5% of the PiCar fixture frame. Both QNX boards ran their own model. The PiDog completed the three simulated head writes and the PiCar received `peer surveyed (sequence 57)`. Sequence numbers vary with discovery and inference time.

#### Remove a peer while the dog is working

```cpp lab/missions/ros2/qnx_robot_mission/src/mission_peer.cpp
auto qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile()
               .deadline(400ms).lifespan(lease);
```

Each peer publishes every 200 ms. Reliable delivery can retry a lost sample, history keeps the newest status, and volatile durability gives a late joiner future publications. The 400 ms DDS deadline describes expected update frequency. An independent 800 ms application lease is checked by the local timer during work. That distinction matters when a peer vanishes. [ROS 2 Jazzy QoS policies](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst)

**Final exercise** Stop both previous nodes. Use two prepared shells on the PiDog and a fresh ID. Run the dog with a deliberately slow local worker in A and the simulated car in B.

```sh
# A
ros2 run qnx_robot_mission mission_peer pidog loss01 sleep 20
# B
ros2 run qnx_robot_mission mission_peer picar loss01
```

As soon as A prints `local working`, press Ctrl-C in B. A should report `peer lease expired or peer is holding` and `local hold` on a subsequent timer tick. The C++ node starts each worker with `posix_spawnp()` in its own process group. Its cancellation path sends that group SIGTERM, waits for exit and escalates if needed. Measure the delay from the last accepted heartbeat. Scheduling, timer cadence and process cleanup all contribute. For a rejection case, restart both nodes using different IDs and verify the dog stays ready. Use the matching fresh ID for recovery. These exercises measure behavior on the Quick Start stack. A production safety claim requires a system hazard analysis, a certified deployment configuration and independent verification. [QNX OS for Safety](https://qnx.software/en/software/products-and-solutions/qnx-os-and-os-for-safety)
