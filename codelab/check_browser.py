"""Exercise the static codelab in a fresh, headless Chromium context."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parent.parent / "build/codelab"
WALKTHROUGHS = (
    ("Obstacle stop after an agent crash", "native/dog_qnx.cpp", "TimerTimeout("),
    ("PiDog tool-calling agent", "lab/missions/dog_agent.py", "tool_call_id"),
    ("Head touch", "native/dog_qnx.cpp", "gpio(read_level, rear)"),
    ("Ultrasonic ranging", "native/dog_qnx.cpp", "wait_echo(true)"),
    ("Battery ADC", "native/dog_qnx.cpp", "battery high byte"),
    ("Accelerometer and gyro", "native/dog_lab.cpp", "0x10000"),
    ("Chest LEDs", "native/dog_lab.cpp", "cyan{0, 32, 32}"),
    ("Sound direction", "native/dog_lab.cpp", "invalid SPI bearing"),
    ("Servo PWM", "native/dog_lab.cpp", "pulse_us"),
    ("Speaker and microphone", "lab/pidog_chime.cpp", "const auto pcm"),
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
        expect(page.locator("h1")).to_have_text("Build and control PiDog with C++ on QNX")
        expect(page.get_by_role("region", name="Learning outcomes").first).to_contain_text("tool calls")
        expect(page.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "step")
        page.get_by_role("link", name="Start codelab").click()
        flash = page.locator('[id="1-flash-qnx-on-the-raspberry-pi"]')
        expect(flash.get_by_role("heading", name="Flash QNX on the Raspberry Pi")).to_be_visible()
        expect(page.locator("#progress-label")).to_have_text("1 of 20 complete")
        expect(flash.get_by_role("region", name="Learning outcomes")).to_be_visible()
        expect(flash.get_by_role("link", name="flash and boot the Raspberry Pi 5 Quick Start image")).to_have_attribute(
            "href", "https://youtu.be/zrk8L-q_fCU")
        flash.get_by_role("link", name="Additional reference 5").click()
        reference = flash.locator('[id="1-flash-qnx-on-the-raspberry-pi-ref-5"]')
        expect(reference).to_contain_text("QNX Everywhere release notes")
        expect(reference).to_be_in_viewport()
        reference.get_by_role("link", name="Back").click()
        expect(flash.get_by_text("QNXE-2016")).to_be_in_viewport()
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Connect and deploy a first C++ executable")).to_be_visible()
        copy = page.get_by_role("button", name="Copy ssh config block")
        copy.click()
        expect(copy).to_have_text("Copied")
        assert page.evaluate("navigator.clipboard.readText()").startswith("Host pidog-qnx")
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
        expect(page.get_by_role("tab", name="Linux", selected=True)).to_have_count(2)
        page.reload()
        expect(page.locator("#progress-label")).to_have_text("2 of 20 complete")
        expect(windows).to_have_attribute("aria-selected", "true")
        page.get_by_role("button", name="Previous").click()
        expect(page.get_by_role("heading", name="Flash QNX on the Raspberry Pi")).to_be_visible()
        page.get_by_role("link", name="Servo PWM").click()
        expect(page.get_by_role("heading", name="Follow a servo command from angle to pulse")).to_be_visible()
        slider = page.get_by_role("slider", name="Target angle")
        slider.press("End")
        expect(page.locator("#pulse-value")).to_have_text("2,500 µs")
        expect(page.locator("#packet-value")).to_have_text("29 01 ff")
        slider.press("Home")
        expect(page.locator("#packet-value")).to_have_text("29 00 66")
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
            expect(toolbar.get_by_role("link", name=source)).to_have_attribute(
                "href", "source/" + source)
        camera = page.locator("[data-lesson]:visible .code-block").filter(has_text="camera_get_viewfinder_buffers")
        camera.get_by_role("button", name="Copy c excerpt").click()
        assert "camera_get_viewfinder_buffers" in page.evaluate("navigator.clipboard.readText()")
        page.get_by_role("link", name="Write an IMU driver").click()
        fault = page.locator("details").filter(has_text="13 bytes")
        fault.locator("summary").click()
        expect(fault.locator("p")).to_contain_text("EMSGSIZE")
        for title in ("Feedback and timing", "Qwen2.5 with llama.cpp", "Multi-robot collaboration over ROS 2"):
            page.get_by_role("link", name=title, exact=True).click()
            expect(page.locator("[data-lesson]:visible pre").first).to_be_visible()
        page.get_by_role("link", name="PiDog tool-calling agent", exact=True).click()
        agent = page.locator("[data-lesson]:visible")
        expect(agent.get_by_role("heading", name="Give PiDog a tool-calling agent")).to_be_visible()
        diagram = agent.locator('img[src="images/pidog-tool-agent.svg"]')
        expect(diagram).to_be_visible()
        assert diagram.evaluate("image => image.complete && image.naturalWidth > 0")
        expect(agent.locator("table").filter(has_text="read_sensors()")).to_be_visible()
        expect(agent.locator("pre").filter(has_text="left 12 cm, right 44 cm, ahead 74 cm")).to_be_visible()
        assert not errors, errors
    finally:
        context.close()


def check_mobile(browser, url):
    page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
    try:
        page.goto(url)
        toggle = page.get_by_role("button", name="Lessons")
        expect(toggle).to_be_visible()
        expect(page.get_by_role("navigation", name="Lessons")).to_be_hidden()
        toggle.click()
        page.get_by_role("link", name="Camera and QNX pulses").click()
        expect(page.get_by_role("heading", name="Follow camera data through QNX pulses")).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        build = page.locator("[data-lesson]:visible .platform-code").first
        build.get_by_role("tab", name="Linux").tap()
        expect(build.get_by_role("tabpanel", name="Linux")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Write a QNX resource manager for the SH3001 IMU")).to_be_visible()
        toggle.click()
        page.get_by_role("link", name="Multi-robot collaboration over ROS 2").click()
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Stop PiDog after the agent crashes")).to_be_visible()
        page.get_by_role("button", name="Finish codelab").click()
        expect(page.locator("#finish-notice")).to_have_text("Final lesson completed. 17 lessons remain.")
    finally:
        page.close()


def check_offline(browser):
    page = browser.new_page()
    try:
        page.goto((SITE / "index.html").as_uri())
        for href in page.locator("a[href]").evaluate_all("(links) => links.map(a => a.getAttribute('href'))"):
            if href.startswith("https://"):
                continue
            if href.startswith("#"):
                assert page.evaluate("(id) => !!document.getElementById(decodeURIComponent(id))", href[1:]), href
            else:
                assert (SITE / href.split("#")[0]).is_file(), href
        with ZipFile(SITE / "pidog-lab-sources.zip") as workbook:
            for name in ("lab/driver/build.py", "native/transport.c", "lab/missions/survey.cpp",
                         "lab/missions/dog_agent.py", "lab/missions/fault_demo.py", "Makefile"):
                assert name in workbook.namelist(), name
        with ZipFile(SITE.parent / "pidog-cpp-codelab.zip") as course:
            assert course.read("index.html") == (SITE / "index.html").read_bytes()
            assert "images/pidog-tool-agent.svg" in course.namelist()
        page.get_by_role("link", name="PiDog tool-calling agent").click()
        expect(page.locator("[aria-current='step']")).to_contain_text("PiDog tool-calling agent")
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
