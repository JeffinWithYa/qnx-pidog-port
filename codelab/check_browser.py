"""Exercise the static codelab in a fresh, headless Chromium context."""

import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parent.parent / "build/codelab"
GITHUB_SOURCE = "https://github.com/JeffinWithYa/qnx-pidog-port/blob/main/"
WALKTHROUGHS = (
    ("Deploy and simulate", "native/dog_qnx.cpp", "pidog_i2c_speed("),
    ("Obstacle stop after an agent crash", "native/dog_qnx.cpp", "TimerTimeout("),
    ("Head touch", "native/dog_qnx.cpp", "gpio(read_level, rear)"),
    ("Ultrasonic ranging", "native/dog_qnx.cpp", "wait_echo(true)"),
    ("Battery ADC", "native/dog_qnx.cpp", "battery high byte"),
    ("Accelerometer and gyro", "native/dog_devices.cpp", "0x10000"),
    ("Chest LEDs", "native/dog_lab.cpp", "cyan{0, 96, 96}"),
    ("Sound direction", "native/dog_lab.cpp", "invalid SPI bearing"),
    ("Servo PWM", "native/dog_motion.cpp", "pulse_us"),
    ("Feedback and timing", "native/dog_motion.cpp", "hip_cos"),
    ("Obstacle stop after an agent crash", "native/dog_lab.cpp", "check_tilt"),
    ("Speaker and microphone", "lab/pidog_chime.cpp", "const auto pcm"),
    ("Write an IMU driver", "lab/driver/imu_service.cpp", "iofunc_func_init("),
    ("OTA updates with Mender", "native/dog_motion.cpp", "wag < count"),
    ("Camera and QNX pulses", "native/snapshot.c", "camera_get_viewfinder_buffers"),
)


def check_desktop(browser, url):
    context = browser.new_context(
        viewport={"width": 1440, "height": 960},
        permissions=["clipboard-read", "clipboard-write"],
    )
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator("[data-lesson]")).to_have_count(20)
        ids = page.locator("[id]").evaluate_all("nodes => nodes.map(node => node.id)")
        assert len(set(ids)) == len(ids), "Duplicate page anchors"
        overview = page.locator("#overview")
        companion = overview.get_by_role("link", name="PiCar codelab", exact=True)
        expect(companion).to_be_visible()
        expect(companion).to_have_attribute("href", "https://jeffinwithya.github.io/qnx-picar-port/")
        expect(overview.get_by_role("link", name="ROS 2 orchard patrol")).to_have_attribute(
            "href", "#16-multi-robot-collaboration-over-ros-2")
        expect(overview.locator(".lesson-step, .step-index")).to_have_count(0)
        expect(overview).not_to_contain_text("Step 1")
        expect(overview.get_by_role("heading", name="Prerequisites")).to_be_visible()
        expect(overview.locator("#overview-step-3 + ul")).to_contain_text("Raspberry Pi Imager")
        for lesson in page.locator("[data-lesson]:not(#overview)").all():
            if int(lesson.get_attribute("id").split("-")[0]) <= 14:
                for block in lesson.locator("pre code").all_text_contents():
                    assert "python" not in block.lower() and ".py" not in block, block
            steps = lesson.locator(".lesson-step").evaluate_all(
                "steps => steps.map(step => [step.id, step.querySelector('.step-number').textContent])")
            links = lesson.locator(".step-index a").evaluate_all(
                "links => links.map(link => link.getAttribute('href'))")
            assert len(steps) >= 2, lesson.get_attribute("id")
            assert links == ["#" + anchor for anchor, _ in steps], lesson.get_attribute("id")
            for number, (anchor, label) in enumerate(steps, 1):
                assert label == f"Step {number}", anchor
        expect(page.locator("h1")).to_have_text("Build and control PiDog with C++ on QNX")
        expect(page.get_by_role("region", name="Learning outcomes").first).to_contain_text("tool calls")
        expect(page.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "step")
        page.get_by_role("link", name="Start codelab").click()
        flash = page.locator('[id="1-flash-qnx-on-the-raspberry-pi"]')
        expect(flash.get_by_role("heading", name="Flash QNX, preload Wi-Fi and set up SSH")).to_be_visible()
        expect(page.locator("#progress-label")).to_have_text("1 of 20 complete")
        # Check the hosted player without contacting YouTube in CI.
        videos = json.loads(Path(__file__).with_name("videos.json").read_text(encoding="utf-8"))
        for key, clip in videos.items():
            card = page.locator(f'.walkthrough[aria-describedby="video-{key}-note"]')
            expect(card).to_have_attribute("data-youtube", clip["youtube"])
        page.route("https://www.youtube-nocookie.com/**", lambda route: route.fulfill(body=""))
        players = page.locator(".film-screen video, .film-screen iframe")
        expect(players).to_have_count(0)
        for card in page.locator("[data-lesson]:visible .walkthrough").all():
            movie = card.get_attribute("data-movie")
            youtube = card.get_attribute("data-youtube")
            card.click()
            expect(page.locator(".film-viewer")).to_be_visible()
            expect(page.get_by_role("link", name="Watch on YouTube")).to_have_attribute(
                "href", f"https://youtu.be/{youtube}")
            if movie:
                assert (SITE / movie).is_file()
                expect(page.locator(".film-screen video")).to_have_attribute("src", movie)
            else:
                expect(page.locator(".film-screen iframe")).to_have_attribute(
                    "src", f"https://www.youtube-nocookie.com/embed/{youtube}?autoplay=1&playsinline=1")
            page.keyboard.press("Escape")
            expect(players).to_have_count(0)
            expect(card).to_be_focused()
        expect(page.locator(".imager-guide img")).to_have_count(6)
        shots = flash.locator(".setup-shot img")
        expect(shots).to_have_count(9)
        assert shots.evaluate_all("images => images.every(img => img.alt && img.naturalWidth > 0)")
        page.locator(".imager-guide button").first.click()
        viewer = page.get_by_role("dialog", name="Enlarged screenshot")
        expect(viewer.locator("img")).to_have_attribute("alt", shots.first.get_attribute("alt"))
        page.keyboard.press("Escape")
        expect(viewer).not_to_be_visible()
        page.get_by_role("link", name="Preload Wi-Fi on the microSD card", exact=True).click()
        expect(page.locator("#preload-wi-fi-on-the-microsd-card")).to_be_in_viewport()
        page.get_by_role("button", name="Copy wpa_supplicant.conf block").click()
        wifi = page.evaluate("navigator.clipboard.readText()")
        assert 'ssid="YOUR_NETWORK_SSID"' in wifi and 'psk="YOUR_PASSWORD"' in wifi
        assert "key_mgmt=WPA-PSK" in wifi
        expect(flash.get_by_role("region", name="Learning outcomes")).to_be_visible()
        expect(flash.get_by_role("link", name="flash and boot the Raspberry Pi 5 Quick Start image")).to_have_attribute(
            "href", "https://youtu.be/zrk8L-q_fCU")
        flash.get_by_role("link", name="Additional reference 5").click()
        reference = flash.locator('[id="1-flash-qnx-on-the-raspberry-pi-ref-5"]')
        expect(reference).to_contain_text("QNX Everywhere release notes")
        expect(reference).to_be_in_viewport()
        reference.get_by_role("link", name="Back").click()
        expect(flash.get_by_text("QNXE-2016")).to_be_in_viewport()
        setup_lesson = page.locator("[data-lesson]:visible")
        commands = [c.strip() for c in setup_lesson.locator("pre code").all_text_contents()]
        login = next(i for i, cmd in enumerate(commands) if cmd.startswith("ssh "))
        assert commands[login] == "ssh -o MACs=hmac-sha2-256 qnxuser@qnxpi.local"
        assert login < commands.index("passwd") < commands.index("ifconfig bcm0") < commands.index("exit")
        config = next(i for i, cmd in enumerate(commands) if cmd.startswith("Host pidog-qnx"))
        first_use = next(i for i, cmd in enumerate(commands) if cmd.startswith("ssh pidog-qnx "))
        assert commands.index("exit") < config < first_use
        setup_lesson.get_by_role("link", name="Sign in as qnxuser", exact=True).click()
        expect(page.locator("#first-ssh-login")).to_be_in_viewport()
        expect(setup_lesson.get_by_role("tabpanel", name="Windows").filter(has_text="Read-Host")).to_contain_text(
            "qnxuser@$boardIP")
        copy = setup_lesson.get_by_role("button", name="Copy ssh config block")
        copy.click()
        expect(copy).to_have_text("Copied")
        assert page.evaluate("navigator.clipboard.readText()").startswith("Host pidog-qnx")
        expect(setup_lesson).to_contain_text("ssh -o BatchMode=yes pidog-qnx")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Build and deploy your first C++ executable")).to_be_visible()
        expect(page.locator("[data-lesson]:visible .language-sshconfig")).to_have_count(0)
        expect(page.locator("[data-lesson]:visible .lesson-step")).to_have_count(3)
        setup = page.locator("[data-lesson]:visible .platform-code").filter(has_text="qnxsdp-env.bat")
        windows = setup.get_by_role("tab", name="Windows")
        linux = setup.get_by_role("tab", name="Linux")
        expect(windows).to_have_attribute("aria-selected", "true")
        expect(setup.get_by_role("tabpanel", name="Windows")).to_contain_text("qnxsdp-env.bat")
        expect(setup.locator('[data-platform-panel="Linux"]')).to_be_hidden()
        windows.press("ArrowRight")
        expect(linux).to_be_focused()
        expect(linux).to_have_attribute("aria-selected", "true")
        panel = setup.get_by_role("tabpanel", name="Linux")
        expect(panel).to_contain_text("source ~/qnx800/qnxsdp-env.sh")
        copy = setup.get_by_role("button", name="Copy Linux commands")
        copy.click()
        expect(copy).to_have_text("Copied")
        # The Windows clipboard reads back CRLF line endings.
        copied = page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")
        assert copied == panel.locator("code").text_content()
        expect(page.get_by_role("tab", name="Linux", selected=True)).to_have_count(1)
        page.reload()
        expect(page.locator("#progress-label")).to_have_text("2 of 20 complete")
        expect(windows).to_have_attribute("aria-selected", "true")
        page.get_by_role("button", name="Previous").click()
        expect(page.get_by_role("heading", name="Flash QNX, preload Wi-Fi and set up SSH")).to_be_visible()
        page.get_by_role("link", name="Servo PWM").click()
        expect(page.get_by_role("heading", name="Follow a servo command from angle to pulse")).to_be_visible()
        slider = page.get_by_role("slider", name="Target angle")
        slider.press("End")
        expect(page.locator("#pulse-value")).to_have_text("2,500 µs")
        expect(page.locator("#packet-value")).to_have_text("29 01 ff")
        slider.press("Home")
        expect(page.locator("#packet-value")).to_have_text("29 00 66")
        calibration = page.locator("[data-lesson]:visible details.setup-note")
        check = calibration.locator("pre").filter(has_text="./pidog-native calibration")
        expect(calibration.locator("summary")).to_be_visible()
        expect(check).to_be_hidden()
        calibration.locator("summary").click()
        expect(check).to_be_visible()
        expect(calibration.locator("pre").filter(has_text="scp -O pidog.conf")).to_be_visible()
        calibration.locator("summary").click()
        servo = page.locator("[data-lesson]:visible")
        expect(servo.locator(".lesson-step").last).to_contain_text("Wag PiDog’s tail three times")
        for command in ("wag", "--hardware wag"):
            block = servo.locator("pre").filter(has_text=f"./pidog-native {command}")
            expect(block).to_be_visible()
            assert block.inner_text().strip() == f"cd ~/pidog-lab/pidog-qnx &&\n./pidog-native {command}"
        expect(servo).to_contain_text("center_ticks=307")
        page.goto(url + "#7-discover-the-speaker-microphone-and-camera-paths")
        expect(page.get_by_role("heading", name="Follow audio through QNX services")).to_be_visible()
        page.goto(url + "#53-battery-adc-through-i%C2%B2c")
        expect(page.get_by_role("heading", name="Read the Robot HAT battery ADC")).to_be_visible()
        expect(page.locator("[data-lesson]:visible pre").filter(has_text="battery=3*2.5788=7.736 V")).to_be_visible()
        for lesson, source, signature in WALKTHROUGHS:
            page.get_by_role("link", name=lesson, exact=True).click()
            excerpt = page.locator(f'[data-lesson]:visible code[data-source="{source}"]').filter(
                has_text=signature)
            expect(excerpt).to_be_visible()
            toolbar = excerpt.locator("xpath=../../div")
            expect(toolbar.locator(".code-language")).to_contain_text("source · " + source)
            expect(toolbar.get_by_role("link", name=source)).to_have_attribute(
                "href", GITHUB_SOURCE + source)
        camera = page.locator("[data-lesson]:visible .code-block").filter(has_text="camera_get_viewfinder_buffers")
        camera.get_by_role("button", name="Copy c excerpt").click()
        assert "camera_get_viewfinder_buffers" in page.evaluate("navigator.clipboard.readText()")
        page.get_by_role("link", name="Write an IMU driver").click()
        expect(page.get_by_role("link", name="Service handler", exact=True)).to_have_attribute(
            "href", GITHUB_SOURCE + "lab/driver/imu_service.cpp")
        fault = page.locator("details").filter(has_text="13 bytes")
        fault.locator("summary").click()
        expect(fault.locator("p")).to_contain_text("EMSGSIZE")
        for title in ("Feedback and timing", "Multi-robot collaboration over ROS 2"):
            link = page.get_by_role("link", name=title, exact=True)
            link.click()
            # The previous lesson also has pre blocks until hashchange fires.
            expect(link).to_have_attribute("aria-current", "step")
            expect(page.locator("[data-lesson]:visible pre").first).to_be_visible()
            if title == "Feedback and timing":
                commands = page.locator("[data-lesson]:visible pre").all_text_contents()
                steps = [block.strip().splitlines()[-1] for block in commands if "cd ~/pidog-lab/" in block]
                assert steps[-3:] == ["./pidog-native calibration",
                                      "./pidog-native --hardware capstone --push-up-only",
                                      "./pidog-native --hardware capstone"], steps
        page.get_by_role("link", name="Run a local LLM on PiDog", exact=True).click()
        agent = page.locator("[data-lesson]:visible")
        expect(agent.get_by_role("heading", name="Run a local LLM on PiDog")).to_be_visible()
        expect(agent).to_contain_text("QNX port of llama.cpp")
        expect(agent.locator(".lesson-step")).to_have_count(6)
        expect(agent.locator("pre").filter(has_text="llama-server -m")).to_have_count(1)
        expect(agent).to_contain_text("Qwen3.5-0.8B-Q4_K_M.gguf")
        expect(agent).not_to_contain_text("8081")
        expect(agent).not_to_contain_text("Qwen2.5")
        diagram = agent.locator('img[src="images/pidog-tool-agent.svg"]')
        expect(diagram).to_be_visible()
        assert diagram.evaluate("image => image.complete && image.naturalWidth > 0")
        expect(agent).not_to_contain_text("pidog-survey")
        expect(agent).not_to_contain_text("missions/agent.py")
        task = "Sit down and wag your tail three times."
        expect(agent.locator("pre").filter(has_text="dog_agent.py --task")).to_contain_text(task)
        log = agent.locator("pre").filter(has_text="PiDog is ready (simulated Robot HAT).")
        expect(log).to_contain_text('Qwen called set_posture(posture="sit")')
        expect(log).to_contain_text("Qwen called wag_tail(times=3)")
        expect(log).to_contain_text("Tool result: Wagged the tail 3 times.")
        expect(log).to_contain_text("Qwen called finish(")
        hardware = agent.locator("pre").filter(has_text="--hardware --max-steps 0")
        expect(hardware).to_be_visible()
        expect(hardware).not_to_contain_text("pidog-native calibration")
        expect(hardware).to_contain_text("cd ~/pidog-lab/pidog-qnx &&")
        expect(agent).to_contain_text("confirming PiDog’s alignment")
        expect(hardware).to_contain_text(task)
        agent.get_by_role("link", name="repeat the same request on real hardware in step 6").click()
        expect(agent.locator(".lesson-step").last).to_be_in_viewport()
        expect(agent.get_by_role("link", name="chapter 10, step 5")).to_have_attribute(
            "href", "#10-follow-a-servo-command-from-angle-to-pulse-step-5")
        page.get_by_role("link", name="Multi-robot collaboration over ROS 2", exact=True).click()
        ros = page.locator("[data-lesson]:visible")
        expect(ros).to_contain_text("ros2 run qnx_robot_mission patrol_sim pidog")
        expect(ros).to_contain_text("ros2 run qnx_robot_mission patrol_sim picar")
        replay = page.locator("#patrol-demo")
        expect(replay).to_be_visible()
        replay.locator("#patrol-play").click()
        expect(replay).to_have_attribute("data-stage", "patrol")
        film = page.locator('[data-lesson]:visible .walkthrough[data-movie="videos/orchard.mp4"]')
        if film.count():
            assert (SITE / "videos/orchard.mp4").is_file()
            expect(film.locator(".film-label")).to_have_text("Hardware demo")
            film.click()
            expect(replay).to_have_attribute("data-running", "false")
            expect(page.locator(".film-screen video")).to_have_attribute("src", "videos/orchard.mp4")
            page.get_by_role("button", name="Close video", exact=True).click()
            expect(page.locator(".film-screen video")).to_have_count(0)
            replay.locator("#patrol-play").click()
            expect(replay).to_have_attribute("data-running", "true")
        replay.locator("#patrol-play").click()
        expect(replay).to_have_attribute("data-running", "false")
        replay.locator("#patrol-scenario").select_option("no-echo")
        expect(replay).to_have_attribute("data-stage", "ready")
        hardware = page.locator("[data-lesson]:visible")
        expect(hardware.locator(".lesson-step")).to_have_count(8)
        expect(hardware.locator(".patrol-live")).to_contain_text("Pause both robots")
        expect(hardware).to_contain_text("Start full demo")
        expect(hardware).to_contain_text("Send ROS handoff")
        routes = hardware.locator(".patrol-setup")
        expect(routes).to_have_count(2)
        for index, domain in enumerate(("29", "24")):
            setup = routes.nth(index)
            setup.locator("summary").click()
            nodes = setup.locator("pre").filter(has_text="lab.orchard_node")
            expect(nodes.first).to_be_visible()
            expect(nodes.first).to_contain_text("--start-paused --inspect-on-handoff-once")
            expect(nodes.first).to_contain_text("ROS_DOMAIN_ID=" + domain)
            expect(nodes.first).not_to_contain_text("--log-tilt-only")
            if index == 1:
                expect(nodes.last).to_contain_text("--start-paused --trajectory-patrol")
            assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
            setup.locator("summary").click()
        page.get_by_role("link", name="Deploy PiDog + PiCar Patrol", exact=True).click()
        app = page.locator('[id="18-deploy-pidog--picar-patrol"]')
        patrol_shots = app.locator(".setup-shot img")
        expect(patrol_shots).to_have_count(2)
        assert patrol_shots.evaluate_all("images => images.every(img => img.alt && img.naturalWidth > 0)")
        expect(app.locator("pre").filter(has_text="lab.orchard_node pidog --start-paused")).to_be_visible()
        launch = app.locator(".platform-code").filter(has_text="lab.orchard_dashboard")
        expect(launch.get_by_role("tabpanel", name="Windows")).to_contain_text("python -m lab.orchard_dashboard")
        launch.get_by_role("tab", name="Linux").click()
        expect(launch.get_by_role("tabpanel", name="Linux")).to_contain_text("python3 -m lab.orchard_dashboard")
        expect(app.get_by_role("link", name="http://127.0.0.1:8767/")).to_have_attribute("href", "http://127.0.0.1:8767/")
        expect(app.locator(".callout")).to_contain_text("Live camera")
        app.locator("summary").filter(has_text="Start Qwen").click()
        expect(app.locator("pre").filter(has_text="--port 8087")).to_be_visible()
        page.get_by_role("link", name="OTA updates with Mender", exact=True).click()
        ota = page.locator("[data-lesson]:visible")
        diagram = ota.get_by_role("img", name="Release signing on the workstation", exact=False)
        expect(diagram).to_be_visible()
        assert diagram.evaluate("img => img.naturalWidth > 0")
        builder = ota.locator(".platform-code").filter(has_text="build_wag_artifact.py")
        expect(builder.get_by_role("tabpanel", name="Linux")).to_contain_text("--count 5")
        builder.get_by_role("tab", name="Windows").click()
        expect(builder.get_by_role("tabpanel", name="Windows")).to_contain_text("wsl python3")
        expect(ota.locator("pre").filter(has_text="sudo mender-update rollback")).to_be_visible()
        check_mender_demo(page)
        assert not errors, errors
    finally:
        context.close()


def check_mender_demo(page):
    demo = page.locator("#ota-demo")
    signer = demo.get_by_label("Signature")
    install = demo.get_by_role("button", name="Install 5 wags")
    rollback = demo.get_by_role("button", name="Roll back")
    commit = demo.get_by_role("button", name="Commit")

    def verify(active, committed):
        expect(demo.locator("#ota-file")).to_have_text(str(active))
        expect(demo.locator("#ota-wags")).to_have_text(f"wags={active}")
        expect(demo.locator("#ota-release")).to_have_text(f"pidog-wag-{committed}")
        assert demo.locator("#ota-trace").get_attribute("d").count("V57") == active

    verify(3, 3)
    for key, reason in (("unsigned", "signature is missing"), ("other", "enrolled key")):
        signer.select_option(key)
        install.click()
        expect(demo.get_by_role("status")).to_contain_text(reason)
        expect(commit).to_be_disabled()
        expect(rollback).to_be_disabled()
        verify(3, 3)
    signer.select_option("trusted")
    install.click()
    expect(install).to_be_disabled()
    verify(5, 3)
    rollback.click()
    verify(3, 3)
    install.click()
    commit.click()
    verify(5, 5)
    expect(rollback).to_be_disabled()
    demo.get_by_role("button", name="Reset demo").click()
    verify(3, 3)
    expect(install).to_be_enabled()


def check_mobile(browser, url):
    page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
    try:
        page.goto(url + "#preload-wi-fi-on-the-microsd-card")
        page.locator(".wifi-note summary").tap()
        page.locator(".wifi-note button").tap()
        viewer = page.get_by_role("dialog", name="Enlarged screenshot")
        viewer.get_by_role("button", name="Actual size").tap()
        assert viewer.locator("img").evaluate("img => img.clientWidth === img.naturalWidth")
        viewer.get_by_role("button", name="Fit to screen").tap()
        viewer.get_by_role("button", name="Close").tap()
        expect(viewer).not_to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        toggle = page.get_by_role("button", name="Lessons")
        expect(toggle).to_be_visible()
        expect(page.get_by_role("navigation", name="Lessons")).to_be_hidden()
        toggle.click()
        page.get_by_role("link", name="Camera and QNX pulses").click()
        expect(page.get_by_role("heading", name="Follow camera data through QNX pulses")).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        menu = page.locator("[data-lesson]:visible .step-index")
        menu.locator("summary").tap()
        menu.locator("a").nth(1).tap()
        step = page.locator("[data-lesson]:visible .lesson-step").nth(1)
        expect(step).to_be_in_viewport()
        page.reload()
        expect(step).to_be_in_viewport()
        build = page.locator("[data-lesson]:visible .platform-code").first
        build.get_by_role("tab", name="Linux").tap()
        expect(build.get_by_role("tabpanel", name="Linux")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Write a QNX resource manager for the SH3001 IMU")).to_be_visible()
        toggle.click()
        page.get_by_role("link", name="Multi-robot collaboration over ROS 2").click()
        expect(page.locator("#patrol-demo")).to_be_visible()
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Stop PiDog after the agent crashes")).to_be_visible()
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Deploy PiDog + PiCar Patrol")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Update PiDog’s tail wag over the air with Mender")).to_be_visible()
        expect(page.locator("#ota-demo")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.get_by_role("button", name="Finish codelab").click()
        expect(page.locator("#finish-notice")).to_have_text("Final lesson completed. 15 lessons remain.")
    finally:
        page.close()


def check_offline(browser):
    page = browser.new_page()
    try:
        page.goto((SITE / "index.html").as_uri())
        expect(page.get_by_role("link", name="Hardware compatibility", exact=True)).to_have_attribute(
            "href", GITHUB_SOURCE + "docs/compatibility.md")
        expect(page.locator('.code-toolbar a[href="' + GITHUB_SOURCE + 'lab/driver/imu_service.cpp"]')).to_have_count(2)
        for href in page.locator("a[href]").evaluate_all("(links) => links.map(a => a.getAttribute('href'))"):
            if href.startswith("https://") or href == "http://127.0.0.1:8767/":
                continue
            if href.startswith("#"):
                assert page.evaluate("(id) => !!document.getElementById(decodeURIComponent(id))", href[1:]), href
            else:
                assert href == "pidog-lab-sources.zip", href
                assert (SITE / href.split("#")[0]).is_file(), href
        with ZipFile(SITE / "pidog-lab-sources.zip") as workbook:
            for name in ("native/dog_motion.cpp", "native/dog_motion.hpp", "tests/test_native.cpp",
                         "native/dog_devices.cpp", "native/dog_devices.hpp",
                         "lab/driver/test_sensor.cpp", "native/transport.c", "lab/missions/survey.cpp",
                         "lab/missions/ros2/qnx_robot_mission/src/patrol_sim.cpp",
                         "docs/codelab-mender.md", "codelab/mender.html", "tests/test_ota.py",
                         "scripts/build_wag_artifact.py", "scripts/sign_wag_artifacts.sh",
                         "scripts/install_wag_artifact.py", "scripts/provision_release_key.py",
                         "lab/missions/dog_agent.py", "lab/missions/fault_demo.py", "Makefile"):
                assert name in workbook.namelist(), name
        with ZipFile(SITE.parent / "pidog-cpp-codelab.zip") as course:
            for asset in ("index.html", "patrol.js", "patrol.css"):
                assert course.read(asset) == (SITE / asset).read_bytes()
            assert "images/pidog-tool-agent.svg" in course.namelist()
            assert "images/pidog-mender-release-signing.svg" in course.namelist()
        page.get_by_role("link", name="Run a local LLM on PiDog").click()
        expect(page.locator("[aria-current='step']")).to_contain_text("Run a local LLM on PiDog")
        old_survey = "15-run-qwen25-05b-instruct-with-llamacpp-on-qnx"
        old_tools = "16-give-pidog-a-tool-calling-agent"
        combined = "15-run-qwen35-08b-with-llamacpp-on-qnx"
        for previous, current in ((old_survey + "-step-5", 4), (old_tools + "-step-3", 4),
                                  (combined + "-step-5", 3), (combined + "-step-11", 6)):
            page.goto((SITE / "index.html").as_uri() + "#" + previous)
            expect(page.locator("[data-lesson]:visible .lesson-step").nth(current - 1)).to_be_in_viewport()
        page.evaluate("""ids => localStorage.setItem('qnx-pidog-codelab-v1',
                          JSON.stringify({active: ids[1], completed: ids}))""",
                      [old_survey, old_tools, "17-multi-robot-collaboration-over-ros-2"])
        page.reload()
        expect(page.locator("#progress-label")).to_have_text("2 of 20 complete")
        page.goto((SITE / "index.html").as_uri() + "#19-deploy-the-orchard-dashboard")
        expect(page.locator("[aria-current='step']")).to_contain_text("Deploy PiDog + PiCar Patrol")
        expect(page.locator("[aria-current='step']")).to_be_in_viewport(ratio=1)
    finally:
        page.close()


def main():
    handler = partial(SimpleHTTPRequestHandler, directory=SITE)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as playwright:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/"
            with playwright.chromium.launch() as browser:
                check_desktop(browser, url)
                check_mobile(browser, url)
                check_offline(browser)
        finally:
            server.shutdown()
            thread.join()
    print("Desktop, mobile and offline codelab checks passed.")


if __name__ == "__main__":
    main()
