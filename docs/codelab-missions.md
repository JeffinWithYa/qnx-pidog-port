## 15. Run a local LLM on PiDog

> ### Learning outcomes
>
> - Run a large language model (LLM) on PiDog’s Raspberry Pi 5.
> - Check which tools the model called and what PiDog did.

**“Sit down and wag your tail three times.”** Start with a simulated Robot HAT on the Pi. Once you’ve checked the tool results, you can [repeat the same request on real hardware in step 6](#15-run-a-local-llm-on-pidog-step-6).

**Why Qwen3.5 0.8B?** It supports tool calling and fits comfortably on our 8 GB Pi 5. The quantized `Q4_K_M` model stores its weights in a 533 MB file. With the model loaded, our Pi still had about 5.7 GiB of RAM free.[^1][^2]

The **QNX port of llama.cpp** runs the model on the Pi’s CPU. Its HTTP server, `llama-server`, lets the PiDog agent ask Qwen for the next action. The task and the results stay on the board.[^3]

### Step 1. Copy the PiDog agent to the board

<!-- video:llm -->

Chapter 3 installed the C++ controller. This step adds the Python agent, PiDog’s action library and the calibration utility. If you already deployed the mission bundle, go to step 2.

On the **workstation**, open the QNX SDP shell in the repository root. Use Python 3.11 or newer. The [packaging script](../scripts/prepare.py) fetches the [pinned PiDog library](https://github.com/sunfounder/pidog/tree/cee4bff0874641143c1dad101a40ba88897a4c20). Choose a fresh `--output` folder if you rebuild. Paste the whole block together. The `&&` checks stop the transfer if a command fails.

```bat tab=windows
make all && ^
python scripts\prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --output build/mission-kit --archive build/pidog-qnx.tar && ^
scp -O build/pidog-qnx.tar pidog-qnx:pidog-lab/
```

```sh tab=linux
make all &&
python3 scripts/prepare.py --native build/libpidog-qnx.so --controller build/pidog-native --output build/mission-kit --archive build/pidog-qnx.tar &&
scp -O build/pidog-qnx.tar pidog-qnx:pidog-lab/
```

After `scp` finishes successfully, open the **first SSH session** with `ssh pidog-qnx` and unpack the bundle.

```sh
cd ~/pidog-lab
tar -xf pidog-qnx.tar
```

If you came here for servo calibration, [return to Servo PWM, step 5](#10-follow-a-servo-command-from-angle-to-pulse-step-5). You can leave the remaining steps for later.

### Step 2. Install llama.cpp and download Qwen on PiDog

In the first SSH session, install the QNX packages and download the model once. Wait for `Qwen3.5-0.8B-Q4_K_M.gguf: OK`. That confirms the file matches the expected checksum. If you already verified this model and installed the packages, skip to step 3.[^4]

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

### Step 3. Start the model server

Keep the server running in the first terminal. It listens only on PiDog at `127.0.0.1:8085`. To restart it later, repeat just this block.

```sh
cd ~/models/pidog-agent
LD_LIBRARY_PATH=/usr/lib/llama.cpp llama-server -m Qwen3.5-0.8B-Q4_K_M.gguf \
  --device none -ngl 0 -c 4096 -np 1 -t 3 -tb 3 --jinja --reasoning off \
  -ub 128 --checkpoint-every-n-tokens 128 --host 127.0.0.1 --port 8085
```

### Step 4. Ask PiDog to sit and wag its tail in simulation

Open a **second SSH session** to PiDog. Check that the model is ready.

```sh
cd ~/pidog-lab/pidog-qnx
curl -fsS http://127.0.0.1:8085/health
```

Once you see `{"status":"ok"}`, run the task. The [PiDog agent](../lab/missions/dog_agent.py) takes about a minute to load the tool descriptions on our Pi. It runs one task in simulation and exits.

```sh
python3 -u lab/missions/dog_agent.py --task 'Sit down and wag your tail three times.'
```

### Step 5. Check the two actions in the log

Here’s what our Pi printed after startup. Your timings and final wording may vary.

```text
PiDog is ready (simulated Robot HAT).
Task: Sit down and wag your tail three times.
Qwen called set_posture(posture="sit") (12.17s)
Tool result: Now sitting.
Qwen called wag_tail(times=3) (9.20s)
Tool result: Wagged the tail 3 times. PiDog is sitting.
Qwen called finish(reply="I sat down and wagged the tail three times.") (9.30s)
PiDog: I sat down and wagged the tail three times.
```

Each `Qwen called` line names a **tool**, a function the agent lets the model request. The agent sends your task and 13 tool descriptions to `/v1/chat/completions`. Qwen picks one tool per turn. Python checks its arguments, runs the allowed action and sends the result back to Qwen.

![Qwen chooses one tool. Python checks the call and sends the result back for the next decision.](../production/diagrams/pidog-tool-agent.svg)

**Checkpoint** Find `Now sitting.` before `wag_tail(times=3)`. Check that the next `Tool result` confirms three wags. The last call, `finish`, gives you a reply. The two tool results tell you what the simulator actually did.

### Step 6. Run the same request on real hardware (optional)

**This command moves the robot.** Use it after checking the simulated results and confirming PiDog’s alignment. The Python agent uses saved offsets when available. If this dog already sits and lies down correctly with the default settings, you can skip the file transfer. If alignment is uncertain or you lost a previous calibration, follow [chapter 10, step 5](#10-follow-a-servo-command-from-angle-to-pulse-step-5) first.

Stop other HAT programs. Give PiDog room to sit and lie down on a level surface and keep the power switch within reach. Leave the model server running and use the **second PiDog SSH session**.

```sh
cd ~/pidog-lab/pidog-qnx &&
python3 -u lab/missions/dog_agent.py --hardware --max-steps 0 --task 'Sit down and wag your tail three times.'
```

`--hardware` selects the physical Robot HAT. `--max-steps 0` blocks walking and turning. The legs, head and tail can still move.

**Checkpoint** Look for `PiDog is ready (hardware).` Watch PiDog sit, count the three wags and compare them with the two tool results. The agent asks PiDog to lie down as it exits.

Stop the server with Ctrl+C in the first terminal when you’re done. The [ROS 2 patrol](#16-multi-robot-collaboration-over-ros-2) runs without a model.

[^1]: [Qwen3.5-0.8B model card](https://huggingface.co/Qwen/Qwen3.5-0.8B)
[^2]: [Qwen3.5-0.8B Q4_K_M GGUF weights](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/blob/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0/Qwen3.5-0.8B-Q4_K_M.gguf)
[^3]: [QNX llama.cpp lab](https://qnx.github.io/codelabs/running-llama-cpp-qnx/index.html)
[^4]: [QNX AArch64 package index](https://repo.oss.qnx.com/8.0.3/extra/aarch64/)

## 16. Multi-robot collaboration over ROS 2

> ### Learning outcomes
>
> - Follow a patrol from PiCar’s request to PiDog’s reply.
> - Calculate how far PiDog should walk using its own sonar reading.
> - Run two C++ nodes over ROS 2 and test what happens when PiDog gets no echo.
> - Use the dashboard to run one supervised patrol on real hardware and verify the handoff.

PiCar patrols the orchard. After 20 seconds it asks PiDog to investigate. PiDog checks for the wooden reindeer, measures the distance, walks toward it, sits and howls once. PiCar waits for the result.

<!-- video:orchard -->

**Already have both robots set up?** [Go to the hardware test](#16-multi-robot-collaboration-over-ros-2-step-7) to run the patrol through the dashboard.

### Step 1. Replay the orchard patrol

In the simulator below, select **Howl audio** if you want to hear PiDog, then press **Play**. Watch which robot measures the distance. Change the starting range and replay the mission. What happens when you choose **No echo**?

Steps 1–6 simulate the cameras, sonar and movement. Start in the browser, run two C++ nodes on one QNX board, then try two boards if you have them. The simulation needs no model servers.

<!-- codelab:patrol -->

**The handoff** uses a ROS 2 service called `/qnx_robot_training/sim/inspect_orchard`. PiCar is the client. Its empty `Trigger` request means “investigate now.” PiDog is the server. It returns a success flag and a message when it finishes. The signal carries no distance or steering command. The original timed demo also sent just one request after 20 seconds, even if PiCar hadn’t seen the deer.[^1]

### Step 2. Build the simulation on QNX

On your **workstation**, open a terminal in `qnx-pidog-port`. Copy the ROS package to its own lab folder and sign in. You can use PowerShell or Bash.

```sh
ssh pidog-qnx "mkdir -p orchard-lab"
scp -O -r lab/missions/ros2 pidog-qnx:orchard-lab/
ssh pidog-qnx
```

On **PiDog**, install ROS 2 Jazzy and build the two roles. If the packages are already installed, skip the `sudo apk` line. Wait for `1 package finished` before continuing. Keep this SSH window as **terminal A**.[^2]

```sh
cd ~/orchard-lab
sudo apk --no-cache add ros2-jazzy=20260128-r1 python3-dev python3-numpy-dev
. /opt/ros/jazzy/setup.sh
colcon build --merge-install --base-paths ros2 --cmake-args -DCMAKE_BUILD_TYPE=Release
```

**Source** [C++ patrol simulator](../lab/missions/ros2/qnx_robot_mission/src/patrol_sim.cpp) · [Package build](../lab/missions/ros2/qnx_robot_mission/CMakeLists.txt) · [Fast DDS profile](../lab/missions/ros2/fastdds-qnx.xml)

### Step 3. Start PiDog’s inspection service

In **terminal A**, load the lab, inspect the service type and start the simulated dog. The empty section above `---` is the request. Below it you’ll see `bool success` and `string message`. Leave PiDog waiting.

```sh
cd ~/orchard-lab
. /opt/ros/jazzy/setup.sh
. install/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=31
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
ros2 interface show std_srvs/srv/Trigger
ros2 run qnx_robot_mission patrol_sim pidog
```

The ROS domain groups the two nodes. `SUBNET` enables discovery on the local network. Choose a different `ROS_DOMAIN_ID` for each team and use it in both terminals. The Fast DDS profile uses UDPv4 on QNX. The simulator has its own service name, separate from the live [PiDog + PiCar Patrol dashboard](#18-deploy-pidog--picar-patrol).[^3]

### Step 4. Send one request from PiCar

Open **terminal B** on the workstation and sign in to the **same board** with `ssh pidog-qnx`. Run this block there. The patrol runs at four times normal speed, so you’ll see the signal after about five seconds.

```sh
cd ~/orchard-lab
. /opt/ros/jazzy/setup.sh
. install/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=31
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
ros2 run qnx_robot_mission patrol_sim picar
```

| Where to look | What happens |
| --- | --- |
| B · PiCar | The car patrols, then `t=20s call_pidog()` sends one request. |
| A · PiDog | `camera=REINDEER` confirms the target. `seated sonar=135 cm` supplies the starting distance. |
| A · PiDog | `travel_forward(distance_cm=125)` starts 12 full 10 cm gait cycles and one 5 cm partial cycle. |
| A · PiDog | `sit` and `howl=1` finish the inspection. The terminal logs the howl. The browser replay offers sound. |
| B · PiCar | `SUCCESS: PiDog walked 125 cm (estimated), sat and howled once` confirms the reply arrived. |

**Trace the request in C++** In `patrol()`, PiCar calls `async_send_request()` once. PiDog’s service calls `inspect()` to check the deer and compute the walk. PiCar waits for the reply with `spin_until_future_complete()`. This exercise ends after one inspection. In the live demo PiCar can keep patrolling.

**Checkpoint** PiDog subtracts a 10 cm target gap from 135 cm. It takes one seated reading, so the final gap is an estimate based on the simulated strides.

```cpp lab/missions/ros2/qnx_robot_mission/src/patrol_sim.cpp
constexpr int gap_cm = 10;
constexpr int gait_cm = 10;
const int travel_cm = range_cm - gap_cm;
```

### Step 5. Change the range and test a failed inspection

In **A**, press Ctrl+C to stop the server. Restart it with an 85 cm reading.

```sh
ros2 run qnx_robot_mission patrol_sim pidog --range-cm 85
```

In **B**, run another patrol. Predict the travel before PiDog moves.

```sh
ros2 run qnx_robot_mission patrol_sim picar
```

Expect **75 cm** of travel and one howl. Now press Ctrl+C in **A** and restart without an echo.

```sh
ros2 run qnx_robot_mission patrol_sim pidog --no-echo
```

Repeat the PiCar command in **B**. Expect `HOLD: no sonar echo` and a nonzero client exit. PiDog stays seated and skips both the walk and the howl. Try `--no-deer` to reject the inspection before ranging. Valid readings span 10–300 cm. At 10–12 cm the dog is already close enough to howl without walking.

### Step 6. Run the same mission across two boards

Stop the server in **A** with Ctrl+C. You’ve completed the one-board mission.

**Optional** To split the roles across two boards, repeat step 2 for **PiCar**, replacing `pidog-qnx` with `picar-qnx` in the workstation commands. Use one SSH session on each board. Enter the following block in **both** sessions. Keep their domain IDs the same.

```sh
cd ~/orchard-lab
. /opt/ros/jazzy/setup.sh
. install/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=31
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
```

Replace the example addresses with the **other** robot’s IP address. Start **PiDog first** with PiCar’s address.

```sh
export ROS_STATIC_PEERS=192.168.2.35
ros2 run qnx_robot_mission patrol_sim pidog
```

On **PiCar**, use PiDog’s address.

```sh
export ROS_STATIC_PEERS=192.168.2.40
ros2 run qnx_robot_mission patrol_sim picar
```

**Checkpoint** The same 125 cm plan now runs across two boards. If the service is unavailable, check the addresses, domain and server terminal. If the reply times out, PiCar reports an unknown outcome and sends no automatic retry. End the waiting server with Ctrl+C.

### Step 7. Connect both robots to the live dashboard

**Optional hardware test** Stop `patrol_sim` with Ctrl+C. For this test the **PiDog + PiCar Patrol** dashboard controls two physical robots. You can go straight here if the robots are already set up. The simulator never connects to the live service.

On your **workstation**, open one terminal in [qnx-picar-port](https://github.com/JeffinWithYa/qnx-picar-port). Use the SSH aliases below or substitute your addresses, such as `qnxuser@192.168.2.35` for PiCar and `qnxuser@192.168.2.40` for PiDog. If you already have the dashboard open, reuse that tab. Otherwise run one command and leave it running.

```bat tab=windows
python -m lab.orchard_dashboard --picar picar-qnx --pidog pidog-qnx --port 8767
```

```sh tab=linux
python3 -m lab.orchard_dashboard --picar picar-qnx --pidog pidog-qnx --port 8767
```

Open <http://127.0.0.1:8767/>. Choose **Pause both robots** if either is active. Check that both have stopped. The dashboard uses SSH for the cameras and controls. The boards use ROS 2 to talk to each other.

**Choose one setup** below. Use one agent per board. Reuse a running pair only if the options match, tilt stops are enabled and both vision servers are ready. In each board’s SSH session, `pidin ar | grep '[l]ab.orchard_node'` shows an existing agent’s options. Stop a mismatched agent in its original terminal before replacing it.

<details class="patrol-setup">
<summary>Original demo boards · use the installed files</summary>

Use this route if both boards have `~/orchard-stage/replay-controls-r1` and the demo models. The original PiDog launcher uses `--log-tilt-only`, which disables tilt stops. **Skip Connect to PiDog** and use the paused command below to keep tilt stops enabled. If that agent is running in the background, pause both robots, confirm they have stopped and end only that agent before continuing.

**PiDog · vision server** In `ssh pidog-qnx`, check `curl -fsS http://127.0.0.1:8087/health`. If Qwen is ready, reuse it. If it’s loading, wait. Only run this block when the server is off.

```sh
cd ~/models/pidog-agent
LD_LIBRARY_PATH=/usr/lib/llama.cpp llama-server -m Qwen3.5-0.8B-Q4_K_M.gguf \
  --mmproj orchard-mmproj-F16.gguf --no-mmproj-offload --device none -ngl 0 \
  -c 2048 -np 1 -t 3 --jinja --reasoning off --image-min-tokens 80 --image-max-tokens 128 \
  --host 127.0.0.1 --port 8087
```

**PiDog · paused agent** In a second `ssh pidog-qnx` session, use PiCar’s address for `ROS_STATIC_PEERS`. These paths match the original demo. Leave this session open.

```sh
cd ~/orchard-stage/replay-controls-r1
export COLCON_CURRENT_PREFIX=/opt/ros/jazzy
. /opt/ros/jazzy/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=29 ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export ROS_STATIC_PEERS=192.168.2.35
export FASTRTPS_DEFAULT_PROFILES_FILE="$HOME/orchard-stage/fastdds-qnx.xml"
python3 -u -m lab.orchard_node pidog --start-paused --inspect-on-handoff-once \
  --qwen-port 8087 --pidog-root "$PWD/pidog-qnx" --camera "$HOME/pidog-camera-check/picar-snapshot" --unit 4
```

**PiCar** Check that the installed launcher uses `--start-paused --trajectory-patrol`, the right floor settings, domain 29 and PiDog’s IP. Choose **Connect to PiCar** if needed. It starts Qwen on port 8088, Whisper and the paused agent. If the settings don’t match, use the course setup instead.

</details>

<details class="patrol-setup">
<summary>Course installations · start both agents yourself</summary>

Use the [PiCar camera bundle](https://jeffinwithya.github.io/qnx-picar-port/#11-follow-camera-data-through-qnx-pulses) and [PiDog mission bundle](#15-run-a-local-llm-on-pidog). Follow the camera setup in [PiCar 14.1](https://jeffinwithya.github.io/qnx-picar-port/#141-deploy-pidog--picar-patrol) and [PiDog 18](#18-deploy-pidog--picar-patrol) to get `~/picar-qnx` on **both** boards. Use the agent commands here in place of the camera-only commands.

Start Qwen with the vision projector on each board. Use [PiCar 13, step 4](https://jeffinwithya.github.io/qnx-picar-port/#13-give-the-picar-a-local-llm-mission-step-4) on port 8085 and **Start Qwen for vision tasks** in [PiDog 18, step 4](#18-deploy-pidog--picar-patrol-step-4) on port 8087. The buttons work without voice input.

In fresh SSH terminals, replace each peer address with the **other board’s IP**. Use a ROS domain reserved for your pair. Use your live camera units (4 here). Unit 1 is the test pattern. Leave both commands running.

**PiDog · `ssh pidog-qnx`** The one-shot option lets PiCar arm one inspection. PiDog pauses after handling it.

```sh
cd ~/picar-qnx
. /opt/ros/jazzy/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=24 ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export ROS_STATIC_PEERS=192.168.2.35
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
python3 -u -m lab.orchard_node pidog --start-paused --inspect-on-handoff-once \
  --qwen-port 8087 --pidog-root "$HOME/pidog-lab/pidog-qnx" --camera "$HOME/pidog-lab/pidog-snapshot" --unit 4
```

**PiCar · `ssh picar-qnx`** Use your HAT revision and [measured floor settings](https://jeffinwithya.github.io/qnx-picar-port/#5-interpret-three-reflectance-channels). The patrol option enables **Start full demo**.

```sh
cd ~/picar-qnx
. /opt/ros/jazzy/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=24 ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export ROS_STATIC_PEERS=192.168.2.40
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
python3 -u -m lab.orchard_node picar --start-paused --trajectory-patrol \
  --qwen-port 8085 --hat v4 --config "$HOME/floor.conf" --controller ./picar-native --camera ./picar-snapshot --unit 4
```

</details>

**Checkpoint** Both cards must show **Agent**, **Paused** and **Live camera**. Verify the two pictures change and show the actual floor and prop. If **Start full demo** is grey, check `--trajectory-patrol` on PiCar and `--inspect-on-handoff-once` on PiDog. Two camera feeds alone don’t confirm ROS discovery.

### Step 8. Run the patrol on real hardware

<aside class="patrol-live"><strong>Real motion</strong> PiCar can keep driving after PiDog finishes. Have one person watch each robot with access to its power switch. If either leaves its lane, press <strong>Pause both robots</strong>. If a robot fails to stop, switch it off. Closing the tab does not stop the robots.</aside>

1. **Set the scene.** With both robots stopped, use separate, clear routes on level floor away from edges. Check PiCar’s floor sensors and PiDog’s alignment first. Center the stationary wooden reindeer in PiDog’s seated view with a flat backing at sonar height. Leave room for the entire approach. Use a starting range of 135 cm to compare with the simulation.[^4]
2. **Check the view.** Choose **Detect deer** to test PiCar’s vision while parked. Wait for the result. Keep the dashboard tab open and unmuted.
3. **Run one take.** In **Reindeer demo**, click **Start full demo** once. PiCar first calls the ROS 2 service `/qnx_robot_training/stage/live/inspect_orchard/arm` and starts patrolling. About 20 seconds into the patrol it calls `/qnx_robot_training/stage/live/inspect_orchard` once, even if PiCar missed the deer.
4. **Read Agent activity** on both cards. Compare the measured range with the requested travel. For a 135 cm echo, expect the sequence below.
5. **End the take.** As soon as PiDog finishes or either robot reports a hold, click **Pause both robots**. Verify both say **Paused** and have physically stopped before touching the robots or resetting the scene.

| Look at | Evidence of a successful run |
| --- | --- |
| PiCar | `call_pidog()` and the outgoing inspection request. |
| PiDog | `Received an exhibit inspection request over ROS 2.` followed by `REINDEER`, the seated range and `travel_forward(distance_cm=125)`. |
| Both | PiDog walks, sits and performs the howl. Look for the completed gait plan and howl result back on PiCar. The dashboard plays the sound on your workstation. |

PiDog plans from one seated reading. The 10 cm gap is an estimate. If vision, sonar or tilt checks fail, pause both robots and read the reported reason. A missing reply leaves the outcome unknown. Check both robots before trying again.

**Test just the handoff** After resetting, **Send ROS handoff** keeps PiCar parked and asks **PiDog to inspect the prop**. PiDog can walk and howl if its checks pass. It skips the patrol timer. Use the same clear lane and stop procedure.

**Finish** Once both robots are parked, stop the agents you launched with Ctrl+C in their SSH sessions, then close the dashboard with Ctrl+C. Services started by **Connect** keep running. If the gesture was silent, check `../pi_dog/pidog/sounds/howling.mp3` or pass `--howl-file` with its location when launching the dashboard.

**Sources** [Dashboard controls](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_web/app.js) · [Live ROS 2 handoff](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_node.py) · [PiDog inspection](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_station.py) · [Walk and howl](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/finish_test.py)

[^1]: [ROS 2 Trigger request and response](https://github.com/ros2/common_interfaces/blob/jazzy/std_srvs/srv/Trigger.srv) · [Original orchard demo](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_web/demo-runbook.md)
[^2]: [ROS 2 Jazzy on QNX](https://github.com/qnx-ports/build-files/blob/main/ports/ros2/ros2-jazzy/README.md)
[^3]: [ROS 2 discovery settings](https://docs.ros.org/en/jazzy/Tutorials/Advanced/Improved-Dynamic-Discovery.html)
[^4]: [PiDog servo alignment](https://docs.sunfounder.com/projects/pidog/en/latest/python/py_0_calibrate.html) · [PiCar-X calibration](https://docs.sunfounder.com/projects/picar-x-v20/en/latest/python/python_calibrate.html)

## 17. Stop PiDog after the agent crashes

> ### Learning outcomes
>
> - Kill the local tool-calling agent while PiDog is walking forward.
> - Follow a front sonar reading through QNX IPC to the next gait decision.
> - Verify that a reading taken after the agent’s exit stopped the walk.

Ask the agent to walk forward for up to **30 seconds**. The agent requests the walk, then a separate `pidog-native` process decides whether each gait frame can proceed. One second after the first forward frame completes, the demo runner kills the agent. Your cue to introduce the obstacle is the line confirming agent exit. A front echo at **30 cm or less** should end the walk.

### Step 1. Replay a walk with simulated servos and sonar

Start with the [standalone C++ controller](#3-build-and-deploy-the-pidog-port). In a PiDog SSH session, inject three failures with simulated I/O. You can also substitute `./build/pidog-native-host` on Linux or WSL.

```sh
cd ~/pidog-lab/pidog-qnx
./pidog-native guarded-forward --scenario blocked
./pidog-native guarded-forward --scenario tilt
./pidog-native guarded-forward --scenario imu-failure
```

Expect `frames=0` in all three runs. An obstacle is a normal stop. Tilt and missing IMU data produce a nonzero exit. Check the order of the conditions in `guarded_forward()`. Which sensor stopped the command when the range was 42 cm?

```cpp native/dog_lab.cpp
const auto result = dog::check_tilt(board.imu_sample(), bias);
if (result == dog::MotionResult::tilted) { reason = "tilt"; break; }
if (result == dog::MotionResult::imu_unavailable) { reason = "imu_unavailable"; break; }
if (monotonic_ns() - sample_ns > 250'000'000) { reason = "stale_range"; break; }
```

For the crash experiment, use the [mission bundle from chapter 15](#15-run-a-local-llm-on-pidog). The [runner](../lab/missions/fault_demo.py) starts the [agent](../lab/missions/dog_agent.py) and the C++ controller as separate processes. Only the controller reads sonar and the IMU and generates gait frames. The simulated path starts clear at 42 cm and presents an obstacle at 12 cm about five seconds after walking starts.

```sh
python3 -m lab.missions.fault_demo --replay
```

Try the same run with a clear simulated path. PiDog should report `reason=deadline`. It reserves the final 500 ms of the 30-second walking budget for a gait frame already in progress. Settling can finish afterward. Expect `result=INCONCLUSIVE` for the obstacle test. To test a missing echo before the first gait frame, substitute `no-echo` for `clear`.

```sh
python3 -m lab.missions.fault_demo --replay --scenario clear
```

#### Workstation alternative

For a workstation rehearsal, run these commands from the repository root in Linux or WSL. The host controller uses the same obstacle decision with simulated servo and sensor I/O.

```sh
make host-native
python3 -m lab.missions.fault_demo --controller ./build/pidog-native-host --replay
```

### Step 2. Try the live model with simulated servos

On PiDog, reuse the [chapter 15 Qwen3.5 server](#15-run-a-local-llm-on-pidog) on loopback port 8085. In a second PiDog SSH session, try the live model with simulated servos.

```sh
cd ~/pidog-lab/pidog-qnx
python3 -m lab.missions.fault_demo
```

### Step 3. Check the physical setup and sonar threshold

Put the calibrated dog on a level floor, facing along a clear path with a reflecting surface ahead. Check `./pidog-native calibration`. The controller starts in a lying pose and centers the head. It uses the saved `imu_acc_offset` or takes ten stationary samples to estimate the bias before standing. Keep the dog still and level during startup. From the same directory, verify `./pidog-native --hardware sonar` with a flat board at head height, first beyond 30 cm and then inside 30 cm. Remove the board, stop other motion programs and keep the HAT switch within reach. [Servo calibration](#10-follow-a-servo-command-from-angle-to-pulse) · [Sonar exercise](#5-time-an-ultrasonic-echo-with-qnx-gpio)

### Step 4. Introduce the obstacle after the agent exits

Start the physical trial in the same PiDog shell. Once `event=agent_exit` appears, slide the board into the front beam from the side, within 30 cm and clear of the legs. Watch the dog stop advancing and settle. Remove the board and confirm it stays put. Ctrl+C ends a trial early.

```sh
python3 -m lab.missions.fault_demo --hardware --arm
```

### Step 5. Check that the decisive reading followed the crash

| Evidence in order | What to check |
| --- | --- |
| `event=moving` | The C++ controller finished the first forward frame and its dwell interval. |
| `event=agent_exit` | The runner confirmed `SIGKILL` on the tool-calling agent’s PID. Qwen’s model server has its own PID and can serve the next trial. |
| `event=stopped reason=obstacle` | The controller withheld the next forward frame and completed its settling sequence. Read the decisive `range_cm` and `sample_ns`. |
| `result=PASS` | Check that `sample_ns` exceeds the exit line’s `confirmed_ns`. On hardware, also record whether PiDog stopped before reaching the board. |

If Qwen chooses `hold`, the runner leaves the dog parked. A tilted body, missing echo or obstacle already in the beam can also keep the dog from taking its first step. A clear path can take it all the way to its time limit. Read the stop reason and use a fresh run to repeat the obstacle trial.

### Step 6. Trace one gait frame through QNX

Find the process that still owns the sonar after the agent exits. Follow its request from the GPIO read to the eight PWM writes for a leg frame.

The agent and the controller run in separate address spaces. In the runner, Python’s `agent.kill()` uses POSIX `kill()` to send `SIGKILL` to that child PID. `agent.wait()` confirms the exit. The controller can still trigger GPIO 4 and read the echo on GPIO 17 by calling `MsgSend()` on the QNX GPIO resource manager. Before a transfer it uses `TimerTimeout()` to request a timeout for sending the request and awaiting a reply. [QNX process isolation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/kernel_THREADSANDPRO.html) · [QNX kill()](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/k/kill.html) · [QNX TimerTimeout()](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timertimeout.html)

```cpp native/dog_qnx.cpp
void bound_transfer()
{
    const std::uint64_t wait_ns = 20'000'000;
    if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                     nullptr, &wait_ns, nullptr) == -1) check(errno, "TimerTimeout");
}
```

The 20 ms timeout applies to each IPC transfer. Before a forward frame, the controller checks a fresh echo, reads the IMU and checks the time left in its budget. In `check_tilt()`, the calibrated X axis must still point down and neither pitch nor roll can exceed 25°. An empty accelerometer reading stops the walk.

```cpp native/dog_motion.cpp
const double pitch = std::atan2(y, std::hypot(x, z)) * degrees;
const double roll = std::atan2(z, std::hypot(x, y)) * degrees;
```

`Motion::forward_frame()` writes one frame and waits for its dwell interval. There is no queue of future steps. The controller reserves 500 ms for the frame and checks the elapsed time when it returns. This can detect an overrun after a write, but cannot undo that write. The stop report follows `motion.settle()`. Verify the physical resting pose independently. [C++ controller](../native/dog_lab.cpp) · [GPIO and I²C](../native/dog_qnx.cpp) · [Motion and tilt checks](../native/dog_motion.cpp)

## 18. Deploy PiDog + PiCar Patrol

> ### Learning outcomes
>
> - Run the shared web app on your workstation and check PiDog’s camera over SSH while the dog stays paused.

The [PiCar checkout](https://github.com/JeffinWithYa/qnx-picar-port) contains the [dashboard](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_dashboard.py) and the [board agent](https://github.com/JeffinWithYa/qnx-picar-port/blob/main/lab/orchard_node.py) for both robots.

### Step 1. Launch the shared web app on your workstation

Run the workstation commands from the root of `qnx-picar-port`. Use [PiDog’s SSH alias](#ssh-alias) and PiCar’s `picar-qnx`, or replace them with `user@host`. [Check key access](#ssh-keys) to each board before starting Patrol.

One dashboard serves both robots. If it’s already running for PiCar, use that same tab. Port 8767 leaves 8765 free for the codelab.

```bat tab=windows
python -m lab.orchard_dashboard --picar picar-qnx --pidog pidog-qnx --port 8767
```

```sh tab=linux
python3 -m lab.orchard_dashboard --picar picar-qnx --pidog pidog-qnx --port 8767
```

Open <http://127.0.0.1:8767/> in your browser. The dashboard forwards PiDog’s local port 8766 over SSH and finds any running agent. If a robot is active, choose **Pause both robots** and verify it stops. If PiDog’s camera is already live, go to step 4.

**Original demo boards** Use the [paused PiDog command in chapter 16](#16-multi-robot-collaboration-over-ros-2-step-7) and go to step 4. The original **Connect to PiDog** launcher disables tilt stops. For a camera check you can leave Qwen off.

<figure class="setup-shot">
<figcaption><span>The demo shows both robots connected. For this check, you only need <strong>PiDog</strong> on the right.</span></figcaption>
<img src="../production/media/patrol-dashboard.png" width="1200" height="756" alt="PiDog + PiCar Patrol dashboard with PiCar’s feed on the left, PiDog’s on the right and Pause both robots in the upper right.">
</figure>

### Step 2. Copy the shared code to a fresh PiDog installation

**On the workstation** In a second terminal in `qnx-picar-port`, copy the shared Python code alongside the [PiDog mission bundle](#15-run-a-local-llm-on-pidog). Skip this transfer if PiDog already has `~/picar-qnx` from the PiCar codelab.

```bat tab=windows
python scripts/bundle.py --output build/orchard-pidog --archive build/orchard-pidog.tar
scp build/orchard-pidog.tar pidog-qnx:
ssh pidog-qnx "tar -xf orchard-pidog.tar"
```

```sh tab=linux
python3 scripts/bundle.py --output build/orchard-pidog --archive build/orchard-pidog.tar
scp build/orchard-pidog.tar pidog-qnx:
ssh pidog-qnx "tar -xf orchard-pidog.tar"
```

### Step 3. Start the PiDog agent paused

Connect with `ssh pidog-qnx` and stop other camera and motion programs. You’ll need [ROS 2 Jazzy](#16-multi-robot-collaboration-over-ros-2), NumPy, `libturbojpeg.so.0` and the [chapter 13 camera helper](#13-follow-camera-data-through-qnx-pulses). Unit 1 streams the test pattern. Use `--unit 4` for the [configured OV5647](../README.md#camera) on CAM/DISP1. Leave this session open.

The paused camera check needs no model. For two-board discovery, set `ROS_STATIC_PEERS` to PiCar’s IP before starting the agent and use the same domain on [PiCar](https://jeffinwithya.github.io/qnx-picar-port/#14-coordinate-picar-and-pidog-over-ros-2).

```sh
cd ~/picar-qnx
. /opt/ros/jazzy/setup.sh
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=24 ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
export FASTRTPS_DEFAULT_PROFILES_FILE="$PWD/ros2/fastdds-qnx.xml"
python3 -u -m lab.orchard_node pidog --start-paused --qwen-port 8087 \
  --pidog-root "$HOME/pidog-lab/pidog-qnx" --camera "$HOME/pidog-lab/pidog-snapshot" --unit 1
```

### Step 4. Verify the camera feed and close the session

**Checkpoint** Confirm **Paused** and **Live camera** on PiDog’s card and check the pattern or camera view. Leave the motion and demo buttons untouched. If PiDog stays **Disconnected**, run `ssh -o BatchMode=yes pidog-qnx pidin info` on your workstation and check the agent terminal.

<figure class="setup-shot">
<figcaption><span>PiDog’s camera shows PiCar among the trees. With <strong>--unit 1</strong>, expect a test pattern instead.</span></figcaption>
<img src="../production/media/patrol-pidog-camera.png" width="578" height="410" alt="PiDog’s card shows Paused next to Connect to PiDog and Live camera in the lower left of the feed.">
</figure>

<details>
<summary>Optional · Start Qwen for vision tasks</summary>

In a separate PiDog session, add the matching vision projector to the [chapter 15 Qwen3.5 model](#15-run-a-local-llm-on-pidog). The optional vision server uses the same GGUF plus a projector on port 8087. The typed agent uses port 8085.

```sh
cd ~/models/pidog-agent
q=https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0
curl -fL -C - -o orchard-mmproj-F16.gguf "$q/mmproj-F16.gguf"
echo "56e4c6cfe73b0c82e3e82bc518d7591997e61d81f723fc41a586f4fa69ea2453  orchard-mmproj-F16.gguf" | sha256sum -c - &&
LD_LIBRARY_PATH=/usr/lib/llama.cpp llama-server -m Qwen3.5-0.8B-Q4_K_M.gguf \
  --mmproj orchard-mmproj-F16.gguf --no-mmproj-offload --device none -ngl 0 \
  -c 2048 -np 1 -t 3 --jinja --reasoning off --image-min-tokens 80 --image-max-tokens 128 \
  --host 127.0.0.1 --port 8087
```

</details>

When you finish, press Ctrl+C in the dashboard terminal to close the tunnels. Stop the agent separately with Ctrl+C in its SSH session. Services started by **Connect** keep running on the board.
