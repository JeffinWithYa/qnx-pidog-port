## 16. Run Qwen2.5 0.5B Instruct with llama.cpp on QNX

> ### Learning outcomes
>
> - Serve Qwen2.5 0.5B Instruct from PiDog’s own CPU with llama.cpp on QNX.
> - Use a grammar to limit the model’s answer to a skill PiDog supports.
> - Replay a decision without the model and follow one head pose across a process boundary.

Ask PiDog to look left and right from its current position. You will run the same C++ skill three ways. First inspect its poses on a workstation. Then connect it to the simulated Robot HAT. Finally let a model running on the Pi choose between the survey and holding still. The survey moves the head in yaw, with fixed roll and pitch. Capturing an image is a separate operation in chapter 14.

### Replay a decision before loading a model

On the workstation, use a host C++17 compiler and Python 3.11 or newer. Run these commands from the repository root.

**Sources** [`lab/missions/survey.cpp`](../lab/missions/survey.cpp) · [`lab/missions/agent.py`](../lab/missions/agent.py)

```wsl tab=windows
mkdir -p build
c++ -std=c++17 -O2 -Wall -Wextra -Werror lab/missions/survey.cpp -o build/pidog-survey-host
./build/pidog-survey-host LOOK
python3 lab/missions/agent.py --skill build/pidog-survey-host --replay LOOK
python3 lab/missions/agent.py --skill build/pidog-survey-host --replay HOLD
echo $?
```

```sh tab=linux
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

### Follow a pose across the process boundary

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

**Exercise** In the same shell you used for the replay, send the worker an invalid receipt.

```sh
printf '!' | ./build/pidog-survey-host --frames LOOK
```

The first line is `-15`, then the skill reports an unacknowledged frame and exits with status 2. Replace `!` with `+++` to acknowledge all three waiting points in this pipe exercise. The automated deadline test leaves the pipe open without replying.[^1]

### Build for QNX and start the on-board model

From the workstation clone, use the SDP environment from chapter 4. The extracted PiDog bundle supplies `lab/missions/agent.py`, the ROS sources and the head adapter.

```bat tab=windows
if not exist build mkdir build
q++ -Vgcc_ntoaarch64le -D_QNX_SOURCE -std=c++17 -O2 lab/missions/survey.cpp -o build/pidog-survey
scp build/pidog-survey pidog-qnx:pidog-lab/pidog-qnx/
```

```sh tab=linux
mkdir -p build
q++ -Vgcc_ntoaarch64le -D_QNX_SOURCE -std=c++17 -O2 lab/missions/survey.cpp -o build/pidog-survey
scp build/pidog-survey pidog-qnx:pidog-lab/pidog-qnx/
```

Download `qwen2.5-0.5b-instruct-q4_k_m.gguf` from the model publisher to the workstation and copy the file with the following command. The model has its own license.[^2] QNX publishes an AArch64 build of llama.cpp with GGUF loading, grammar-constrained generation and an HTTP server. This lab uses CPU inference on the Pi 5.[^3][^4]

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

### Limit the answer with a grammar

In a second SSH session, let the model choose the skill. The HTTP adapter requests one digit using the grammar `root ::= "2" | "3"`. It checks the response again and maps the digit to `LOOK` or `HOLD`. The C++ worker supplies the yaw limits and timing. A slow model can delay the decision while the motion process remains idle. A grammar limits the answer's shape. Whether the model understood the task is something you can measure.[^5]

```sh
cd ~/pidog-lab/pidog-qnx
python3 lab/missions/agent.py --model-port 8081 --task 'Look left and right in place.'
python3 lab/missions/agent.py --model-port 8081 --task 'Walk to the door.'
```

**Checkpoint** The survey request should yield `intent=LOOK source=llama-server` followed by three simulated frames. For the walking request, record the actual choice and compare it with the expected `HOLD`. Stop the model server, repeat either request, and confirm there is no yaw output. Restart the server for chapter 18.

For an optional physical head survey, first verify the calibration for this specific dog in chapter 11 and clear the head's travel. Keep the dog stationary and start with the simulated model run above. From the PiDog console, append `--hardware --arm --config "$HOME/.config/pidog/pidog.conf"` to the live survey command. The adapter checks the three head offsets and survey travel before opening the HAT. The local worker requests the centered pose during cleanup. The robot's power switch provides independent control.[^6]

[^1]: [Mission tests](../tests/test_missions.py)
[^2]: [Qwen2.5 0.5B Instruct model files](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/main)
[^3]: [QNX llama.cpp lab](https://qnx.github.io/codelabs/running-llama-cpp-qnx/index.html)
[^4]: [QNX AArch64 package index](https://repo.oss.qnx.com/8.0.3/extra/aarch64/)
[^5]: [llama.cpp grammars](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)
[^6]: [Head adapter implementation](../lab/missions/agent.py)

## 17. Give PiDog a tool-calling agent

> ### Learning outcomes
>
> - Type a task for PiDog and trace each tool call a local model makes on the Pi.
> - Explain which checks run in Python before a tool moves the dog.
> - Measure how prompt caching on the model server affects the time to each decision.

Type **“Sit down and wag your tail three times.”** Qwen3.5-0.8B, a small language model running in llama.cpp on PiDog’s Raspberry Pi, chooses one tool at a time. A **tool** is a named function the application allows the model to request. PiDog’s tools are dog actions such as `set_posture` and `wag_tail`, and sensor reads such as `look_around`. Python checks each request, runs it with the upstream PiDog code from chapter 4, and sends the result back so Qwen can decide again. The model, the tools and the robot all stay on the board.[^1][^2]

![A typed task enters the decision loop. Qwen chooses one tool call from the same 13 tools each turn. Python checks the call against the request gates, gait budget and repeat limit, then runs an upstream PiDog action or reads a Robot HAT sensor. The result returns to Qwen.](../production/diagrams/pidog-tool-agent.svg)

Chapter 16 limited the model to one digit. Here Qwen chooses among 13 tools and fills in their arguments, so the program checks more: the call’s shape, whether the task asked for it, and the dog’s own sensors before a step.

### Set up the model once

Use the bundle from chapter 4. Run these commands **on PiDog**. Skip the package line if you installed llama.cpp in chapter 16. Download Qwen3.5-0.8B into its own folder and check its fingerprint. The PiCar course uses the same weights; PiDog’s tasks are typed, so it does not need the vision projector.[^3]

**Sources** [Agent and tools](../lab/missions/dog_agent.py) · [Agent tests](../tests/test_dog_agent.py)

```sh
sudo apk --no-cache add llama.cpp=0.0.9006-r1 llama-server=0.0.9006-r1
mkdir -p ~/models/pidog-agent
cd ~/models/pidog-agent
q=https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0
curl -fL -C - -o Qwen3.5-0.8B-Q4_K_M.gguf "$q/Qwen3.5-0.8B-Q4_K_M.gguf"
sha256sum -c <<'EOF'
bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517  Qwen3.5-0.8B-Q4_K_M.gguf
EOF
```

Start the server in its own SSH session and leave it running between tasks. It listens only on the board’s loopback address. The library path selects llama.cpp’s matching math library. `--jinja` enables the model's chat template for tool calls, and `--reasoning off` asks for a direct answer. The two 128-token options on the last line are explained later in this chapter, where they set how long the first call of each task takes.[^4]

```sh
cd ~/models/pidog-agent
LD_LIBRARY_PATH=/usr/lib/llama.cpp llama-server -m Qwen3.5-0.8B-Q4_K_M.gguf \
  --device none -ngl 0 -c 4096 -np 1 -t 3 -tb 3 --jinja --reasoning off \
  -ub 128 --checkpoint-every-n-tokens 128 --host 127.0.0.1 --port 8085
```

The model file is 532 MB. With this server running, `pidin info` on the 8 GB bench Pi reported 5.6 GB free, so chapter 16’s smaller server on port 8081 can keep running too.

### Replay tool calls before using the model

In a second session on PiDog, open the deployed bundle. A **replay** feeds recorded tool calls through the same checks as live model output, with the simulated Robot HAT from chapter 4. No model is needed.

```sh
cd ~/pidog-lab/pidog-qnx
python3 lab/missions/dog_agent.py --task 'Sit, look around, then walk forward one step.' \
  --replay '[["set_posture", {"posture": "sit"}], ["look_around", {}], ["walk", {"direction": "forward", "steps": 1}], ["finish", {"reply": "I sat, looked around and took one step."}]]'
```

After the upstream library reports its devices, the replay prints each call and its result.

```text
PiDog is ready (simulated Robot HAT).
Task: Sit, look around, then walk forward one step.
Replay called set_posture(posture="sit") (0.00s)
Tool result: Now sitting.
Replay called look_around() (0.00s)
Tool result: Looked around: left 42 cm, right 42 cm, ahead 42 cm. PiDog is sitting.
Replay called walk(direction="forward", steps=1) (0.00s)
Tool result: Stood up, then walked forward 1 step. PiDog is standing.
Replay called finish(reply="I sat, looked around and took one step.") (0.00s)
PiDog: I sat, looked around and took one step.
```

The walk stood the dog up first, because the gait presets start from standing. Now replay calls the program should refuse.

```sh
python3 lab/missions/dog_agent.py --task 'Stay here and look left.' \
  --replay '[["walk", {"direction": "forward", "steps": 2}], ["look", {"direction": "left"}], ["finish", {"reply": "I looked left."}]]'
python3 lab/missions/dog_agent.py --task 'Wag your tail.' --replay '[["wag_tail", {"times": 9}]]'
```

The first task never asked PiDog to walk, so `walk` returns `Not done: walk and turn need a request to walk or turn, so PiDog stayed in place.` The look still runs. The second asks for nine wags. The schema allows one to six, so the program prints `Hold: wag_tail() times must be 1 to 6` and exits with status 2 before any motion.

### Type tasks with the simulated Robot HAT

Now let Qwen choose. Start the agent without `--task` for an interactive prompt. It first loads the tool prompt into the server’s cache, which took 61 seconds on the bench Pi.

```sh
python3 -u lab/missions/dog_agent.py
```

At the `PiDog task>` prompt, try these tasks one at a time and read each call and result.

- **Sit down and wag your tail three times.**
- **Look to your right.**
- **Walk forward one step.**
- **Shake hands, then bark.**
- **Fetch my slippers.**

| Tool | What PiDog does |
| --- | --- |
| `set_posture(posture)` | Stand, sit or lie down. Standing from lying uses the upstream `sit_2_stand` preset. |
| `walk(direction, steps)`, `turn(direction, steps)` | Up to four gait cycles. Runs only when the task asks to walk or turn. |
| `look(direction)`, `look_around()` | Turn the head. Facing left, right or ahead, report the sonar distance that way. |
| `head_gesture(gesture)`, `wag_tail(times)` | Nod, shake or tilt the head. Wag one to six times. |
| `trick(name)` | Push-up, stretch, bark, howl, handshake, high five or scratch. A handshake sits first. |
| `set_lights(style, color)` | Breath, boom, bark or solid chest lights in one of eight colors, or off. |
| `read_sensors()` | Distance ahead, head pads, battery voltage, body pitch and roll. |
| `wait_for_touch(seconds)`, `listen_for_sound(seconds)` | Wait for a pet on the head pads, or a loud sound and its side. Runs only when the task mentions petting or a sound. |
| `finish(reply)` | End the task with a short first-person reply. |

Each call’s result goes back to Qwen with the call’s ID, so the next decision can use it.

```python lab/missions/dog_agent.py
messages.append({"role": "tool", "tool_call_id": call_id, "content": result})
```

The upstream sound effects play through a QNX audio route. The bench PiDog had none, so `bark` and `howl` perform their motions and the result says `(no sound: no audio route)`.

### Check every call before it runs

Qwen sees all 13 tools on every turn. Python decides what actually runs.

- **Shape.** Exactly one call per turn, a known tool name, the exact argument names, integers in range and values from the allowed list. Anything else stops the task with `Hold:`.
- **Request gates.** `walk` and `turn` need words such as *walk*, *step*, *forward*, *come* or *turn* in the task, without *don’t*, *stay* or *stop*. The waiting tools need a request to be petted or to listen. A held tool returns `Not done: …` to Qwen and the dog stays put.
- **Budgets.** Each task allows at most 8 calls, 150 seconds and 8 gait cycles. Change them with `--max-calls`, `--budget` and `--max-steps`. The same call twice in a row adds a reminder to the result; a third time ends the task.
- **The dog’s own sensors.** Before each forward step, the sonar must report at least 30 cm (`--clearance`). A missing echo also stops the walk. After standing, a body tilted more than 25° refuses to walk.

```python lab/missions/dog_agent.py
result = refusal(task, name, steps_left)
if result is None:
    if name in LOCOMOTION:
        arguments = dict(arguments, steps=min(arguments["steps"], steps_left))
        steps_left -= arguments["steps"]
    result = getattr(body, name)(**arguments)
```

```python lab/missions/dog_agent.py
if direction == "forward":
    cm = self._distance()
    if cm is None or cm < self.clearance:
```

After each task, the agent stops any queued motion. Unless a task set the chest lights, they breathe cyan while PiDog waits and turn yellow while Qwen is deciding. Ctrl+C ends the session, and the port lays the dog down as it closes.[^5]

### Why the first call of a task is slower

Most of Qwen3.5’s layers keep a fixed-size running state instead of a growing cache of every earlier token. When a new request starts with the previous one, llama-server extends that state, which is why later calls in a task take about 7–16 seconds. It cannot rewind the state to an earlier token. It can only restore a saved **context checkpoint**. A new task changes the prompt right after the system message and tool list, about 1,350 tokens in, so the server restores the nearest earlier checkpoint and processes the rest.

Two choices keep that cheap. The agent offers the same 13 tools on every request and applies the request gates in Python, so the long tool prompt never changes. `-ub 128 --checkpoint-every-n-tokens 128` processes prompts in 128-token batches and saves a checkpoint after each, so the nearest one is close to the change. At startup the agent sends the system message and tools once, which saves the checkpoints before you type.[^4]

| Setting on the bench PiDog | Start-up | First call of each task |
| --- | --- | --- |
| Server defaults, tool list chosen per task | None | 25–55 s |
| Same 13 tools every turn, 128-token batches and checkpoints | 61 s once | 10–13 s |

### Run the tools on PiDog

Put the calibrated dog on a level surface with room for its head and legs, and keep the HAT power switch within reach. Start with the legs held still: `--max-steps 0` gives every task a gait budget of zero, so `walk` and `turn` stay in place. Run one hardware program at a time. Add `--config PATH` if your calibration file is not at the default path.

```sh
cd ~/pidog-lab/pidog-qnx
python3 -u lab/missions/dog_agent.py --hardware --max-steps 0
```

The bench session below followed the 61-second start-up. Lines starting with `Qwen called` are model decisions. `Tool result` lines come from Python and the robot’s sensors.

```text
PiDog is ready (hardware).
PiDog task> Sit down and wag your tail three times.
Task: Sit down and wag your tail three times.
Qwen called set_posture(posture="sit") (11.86s)
Tool result: Now sitting.
Qwen called wag_tail(times=3) (8.93s)
Tool result: Wagged the tail 3 times. PiDog is sitting.
Qwen called finish(reply="I sat down and wagged the tail three times.") (9.33s)
PiDog: I sat down and wagged the tail three times.
PiDog task> Look around and tell me how far the nearest obstacle is.
Task: Look around and tell me how far the nearest obstacle is.
Qwen called look_around() (10.04s)
Tool result: Looked around: left 12 cm, right 44 cm, ahead 74 cm. PiDog is sitting.
Qwen called look_around() (8.37s)
Tool result: Looked around: left 12 cm, right 43 cm, ahead 73 cm. PiDog is sitting. That repeated your previous call. Call finish if the request is done.
Qwen called finish(reply="I looked around and found the nearest obstacle is 12 cm to the left.") (14.12s)
PiDog: I looked around and found the nearest obstacle is 12 cm to the left.
```

In the same session, **“Nod, then set your chest lights to breathing blue.”** produced a nod and blue breathing lights. **“What is your battery voltage and are you level?”** read 8.30 V with a body pitch of 36° while sitting. For **“Fetch my slippers.”** Qwen first called `walk`, received `Not done`, and the dog stayed seated. Its final reply still said it would walk to the slippers. A small model’s reply can be wrong; the tool results record what the dog did.

When the floor is clear, restart without `--max-steps 0` and type **“Walk forward two steps, then turn left.”** Each forward step reads the sonar first. The bench run kept the legs still; the gait tools were exercised with the simulated Robot HAT.

**Checkpoint** Type one task that needs two tools and one that PiDog cannot do. In the log, mark which lines Qwen chose, which a Python check decided, and which a sensor measured. On the bench Pi 5, each decision took about 7–16 seconds.

[^1]: [Agent and tool definitions](../lab/missions/dog_agent.py)
[^2]: [Qwen3.5-0.8B model card](https://huggingface.co/Qwen/Qwen3.5-0.8B)
[^3]: [Qwen3.5-0.8B GGUF weights](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/tree/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0)
[^4]: [QNX-packaged llama-server source and options](https://github.com/ggml-org/llama.cpp/tree/c5a3bc39b1b0fe56954c6adb99e89b25d5e7b9cb/tools/server)
[^5]: [Shutdown in the QNX compatibility layer](../qnx_pidog/compat.py)

## 18. Multi-robot collaboration over ROS 2

> ### Learning outcomes
>
> - Trace a shared mission from PiCar’s arrival at stand-off to PiDog’s acknowledgment.
> - Run each robot’s model on its own board and check what crossed the network.
> - Stop one participant during the exercise and verify how the other responds.

A PiCar approaches its marker and stops at stand-off. Its PiDog teammate waits for that state, surveys the area from its current position and acknowledges completion. Start by running both roles in separate terminals on one PiDog. You can then move the PiCar role to a second board without changing the message definition.

### Choose the boundary between the robots

ROS 2 Jazzy supplies typed messages, discovery, QoS and inspection tools for the inter-robot link. Its Fast DDS implementation speaks the OMG DDSI-RTPS wire protocol. QNX messages and pulses serve the board-local GPIO and camera drivers from earlier chapters. QNX's POSIX Publish Subscribe provides another local option for sharing state among processes. Keeping head angles and calibration local lets the fleet protocol express task progress using four fields.[^1][^2][^3]

```text lab/missions/ros2/qnx_robot_mission/msg/MissionStatus.msg
string<=32 mission_id
uint32 sequence
uint8 robot
uint8 state
```

The included package and UDP profile are a pinned snapshot of the PiCar course. Both boards build the same ROS interface. In the C++ receive callback, a fresh status must match the expected robot and mission ID, have a strictly increasing sequence, and carry a defined state before it can renew the local peer lease. Each controller measures elapsed time on its own steady clock. The two clocks can have different wall-clock settings.[^4][^5]

### Build and inspect the two roles

On PiDog, build the included package from the deployed bundle. ROS interface generation needs the Python development packages on this Quick Start image.

```sh
cd ~/pidog-lab/pidog-qnx
sudo apk --no-cache add ros2-jazzy=20260128-r1 python3-dev python3-numpy-dev
. /opt/ros/jazzy/setup.sh
colcon build --merge-install --base-paths lab/missions/ros2 --cmake-args -DCMAKE_BUILD_TYPE=Release
```

Run the next block in **each** participating PiDog shell. A separate ROS domain keeps other teams' nodes out of the exercise. Choose a domain shared by your own terminals. The supplied Fast DDS profile selects UDPv4, which also allows the same transport to work across two devices.[^6]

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

### Move the car role to PiCar

Stop the first run with Ctrl-C in each terminal. On PiDog, keep the chapter 16 model server running. On PiCar, deploy the companion course, build its ROS package and start its local model server. The companion model uses a generated camera frame and simulated motors by default. Apply the same domain and middleware settings on both boards and set each profile path to its local copy.[^7]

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

### Remove a peer while the dog is working

```cpp lab/missions/ros2/qnx_robot_mission/src/mission_peer.cpp
auto qos = rclcpp::QoS(rclcpp::KeepLast(1)).reliable().durability_volatile()
               .deadline(400ms).lifespan(lease);
```

Each peer publishes every 200 ms. Reliable delivery can retry a lost sample, history keeps the newest status, and volatile durability gives a late joiner future publications. The 400 ms DDS deadline describes expected update frequency. An independent 800 ms application lease is checked by the local timer during work. That distinction matters when a peer vanishes.[^8]

**Final exercise** Stop both previous nodes. Use two prepared shells on the PiDog and a fresh ID. Run the dog with a deliberately slow local worker in A and the simulated car in B.

```sh
# A
ros2 run qnx_robot_mission mission_peer pidog loss01 sleep 20
# B
ros2 run qnx_robot_mission mission_peer picar loss01
```

As soon as A prints `local working`, press Ctrl-C in B. A should report `peer lease expired or peer is holding` and `local hold` on a subsequent timer tick. The C++ node starts each worker with `posix_spawnp()` in its own process group. Its cancellation path sends that group SIGTERM, waits for exit and escalates if needed. Measure the delay from the last accepted heartbeat. Scheduling, timer cadence and process cleanup all contribute. For a rejection case, restart both nodes using different IDs and verify the dog stays ready. Use the matching fresh ID for recovery. These exercises measure behavior on the Quick Start stack. A production safety claim requires a system hazard analysis, a certified deployment configuration and independent verification.[^9]

[^1]: [QNX ROS 2 port](https://github.com/qnx-ports/build-files/blob/main/ports/ros2/ros2-jazzy/README.md)
[^2]: [OMG DDSI-RTPS](https://www.omg.org/spec/DDSI-RTPS/)
[^3]: [QNX POSIX Publish Subscribe](https://github.com/qnx/qnx-posix-publish-subscribe)
[^4]: [Pinned ROS package](../lab/missions/ros2/UPSTREAM)
[^5]: [C++ mission peer](../lab/missions/ros2/qnx_robot_mission/src/mission_peer.cpp)
[^6]: [UDPv4 profile](../lab/missions/ros2/fastdds-qnx.xml)
[^7]: [PiCar model and ROS setup](https://github.com/JeffinWithYa/qnx-picar-port/blob/8f1aa4970e4c3d8296b2f59dd890853456da32ac/docs/codelab.md#13-give-the-picar-a-local-llm-mission)
[^8]: [ROS 2 Jazzy QoS policies](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst)
[^9]: [QNX OS for Safety](https://qnx.software/en/software/products-and-solutions/qnx-os-and-os-for-safety)

## 19. Stop PiDog after the agent crashes

> ### Learning outcomes
>
> - Kill the local tool-calling agent while PiDog is walking forward.
> - Follow a front sonar reading through QNX IPC to the next gait decision.
> - Verify that a reading taken after the agent’s exit stopped the walk.

Ask the agent to walk forward for up to **30 seconds**. The agent requests the walk, then a separate `pidog-native` process decides whether each gait frame can proceed. One second after the first forward frame completes, the demo runner kills the agent. Your cue to introduce the obstacle is the line confirming agent exit. A front echo at **30 cm or less** should end the walk.

### Rehearse with simulated servos

Rebuild and deploy the full chapter 4 bundle. This exercise uses the current native controller and its matching Python gait worker. Start with a fixed tool choice and simulated sonar. The simulated path starts clear at 42 cm and presents an obstacle at 12 cm about five seconds after walking starts. [Build and deploy](#4-build-and-deploy-the-pidog-port) · [Demo runner](../lab/missions/fault_demo.py) · [Tool-calling agent](../lab/missions/dog_agent.py)

```sh
cd ~/pidog-lab/pidog-qnx
python3 -m lab.missions.fault_demo --replay
```

Try the same run with a clear simulated path. PiDog should report `reason=deadline`. It reserves the final 500 ms of the 30-second walking budget for a gait frame already in progress. Settling can finish afterward. Expect `result=INCONCLUSIVE` for the obstacle test. To test a missing echo before the first gait frame, substitute `no-echo` for `clear`.

```sh
python3 -m lab.missions.fault_demo --replay --scenario clear
```

For a workstation rehearsal, run these commands from the repository root in Linux or WSL. The host controller uses the same obstacle decision with simulated servo and sensor I/O.

```sh
make host-native
python3 -m lab.missions.fault_demo --controller ./build/pidog-native-host --replay
```

### Run the walk on PiDog

1. Start the chapter 17 Qwen server on loopback port 8085. From the deployed directory, run `python3 -m lab.missions.fault_demo` to try the live model with simulated servos. [Model setup](#17-give-pidog-a-tool-calling-agent)
2. Put the calibrated dog on a level floor, facing along a clear path with a reflecting surface ahead. The worker uses this dog’s saved servo offsets, stands the dog and centers its head. From the same directory, verify `./pidog-native --hardware sonar` with a flat board at head height, first beyond 30 cm and then inside 30 cm. Remove the board, stop other motion programs and keep the HAT switch within reach. [Servo calibration](#11-follow-a-servo-command-from-angle-to-pulse) · [Sonar exercise](#6-time-an-ultrasonic-echo-with-qnx-gpio)
3. Run the command below. Once `event=agent_exit` appears, slide the board into the front beam from the side, within 30 cm and clear of the legs. Watch the dog stop advancing and settle. Remove the board and confirm it stays put. Ctrl+C ends a trial early.

```sh
python3 -m lab.missions.fault_demo --hardware --arm
```

| Evidence in order | What to check |
| --- | --- |
| `event=moving` | The calibrated worker acknowledged the first forward gait frame. |
| `event=agent_exit` | The runner confirmed `SIGKILL` on the tool-calling agent’s PID. Qwen’s model server has its own PID and can serve the next trial. |
| `event=stopped reason=obstacle` | The native controller withheld the next forward frame and the worker acknowledged settling. Read the decisive `range_cm` and `sample_ns`. |
| `result=PASS` | Check that `sample_ns` exceeds the exit line’s `confirmed_ns`. On hardware, also record whether PiDog stopped before reaching the board. |

If Qwen chooses `hold`, the runner leaves the dog parked. A tilted body, missing echo or obstacle already in the beam can also keep the dog from taking its first step. A clear path can take it all the way to its time limit. Read the stop reason and use a fresh run to repeat the obstacle trial.

**Verified simulator run.** With live Qwen3.5-0.8B (Q8_0) and simulated robot I/O on Linux, the runner confirmed the agent’s exit at `93589219683` ns. The obstacle check began at `97583211863` ns and produced `result=PASS post_fault_obstacle_cm=12`.

### Follow one gait frame through QNX

The agent and the controller run in separate address spaces. In the runner, Python’s `agent.kill()` uses POSIX `kill()` to send `SIGKILL` to that child PID. `agent.wait()` confirms the exit. The controller can still trigger GPIO 4 and read the echo on GPIO 17 by calling `MsgSend()` on the QNX GPIO resource manager. Before a transfer it uses `TimerTimeout()` to request a timeout for sending the request and awaiting a reply. [QNX process isolation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/kernel_THREADSANDPRO.html) · [QNX kill()](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/k/kill.html) · [QNX TimerTimeout()](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)

```cpp native/dog_qnx.cpp
void bound_transfer()
{
    const std::uint64_t wait_ns = 20'000'000;
    if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                     nullptr, &wait_ns, nullptr) == -1) check(errno, "TimerTimeout");
}
```

The 20 ms timeout applies to an individual IPC transfer. Before requesting each forward frame, the controller needs a fresh echo beyond the threshold and time left in its budget. The gait worker checks a fresh, calibrated IMU sample and holds the gait if pitch or roll exceeds 25°. Otherwise it executes one frame, acknowledges it, then waits. That leaves at most one forward frame in progress if the board enters the beam between readings. The stop report follows the worker’s settle acknowledgment. [Native controller](../native/dog_lab.cpp) · [GPIO and worker IPC](../native/dog_qnx.cpp) · [Calibrated gait worker](../qnx_pidog/codelab_motion.py)
