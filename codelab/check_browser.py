"""Exercise the static codelab in a fresh, headless Chromium context."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parent.parent / "build/codelab"
WALKTHROUGHS = (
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
        expect(page.locator("[data-lesson]")).to_have_count(18)
        expect(page.locator("h1")).to_have_text("Build and control PiDog with C++ on QNX")
        expect(page.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "step")
        page.get_by_role("link", name="Start codelab").click()
        expect(page.get_by_role("heading", name="Flash the QNX image and boot the Pi")).to_be_visible()
        expect(page.locator("#progress-label")).to_have_text("1 of 18 complete")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Connect over SSH and deploy a first C++ program")).to_be_visible()
        copy = page.get_by_role("button", name="Copy ssh config block")
        copy.click()
        expect(copy).to_have_text("Copied")
        assert page.evaluate("navigator.clipboard.readText()").startswith("Host pidog-qnx")
        page.reload()
        expect(page.locator("#progress-label")).to_have_text("2 of 18 complete")
        page.get_by_role("button", name="Previous").click()
        expect(page.get_by_role("heading", name="Flash the QNX image and boot the Pi")).to_be_visible()
        page.get_by_role("link", name="Servo PWM").click()
        expect(page.get_by_role("heading", name="Follow a servo command from angle to pulse")).to_be_visible()
        slider = page.get_by_role("slider", name="Target angle")
        slider.press("End")
        expect(page.locator("#pulse-value")).to_have_text("2,500 µs")
        expect(page.locator("#packet-value")).to_have_text("29 01 ff")
        slider.press("Home")
        expect(page.locator("#packet-value")).to_have_text("29 00 66")
        page.goto(url + "#7-discover-the-speaker-microphone-and-camera-paths")
        expect(page.get_by_role("heading", name="Speaker and microphone")).to_be_visible()
        page.goto(url + "#53-battery-adc-through-i%C2%B2c")
        expect(page.get_by_role("heading", name="Battery ADC through I²C")).to_be_visible()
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
        for title in ("Touch-to-motion demo", "Local survey agent", "Two-robot handoff"):
            page.get_by_role("link", name=title, exact=True).click()
            expect(page.locator("[data-lesson]:visible pre").first).to_be_visible()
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
        expect(page.get_by_role("heading", name="Camera, buffers and QNX pulses")).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Write a QNX resource manager for the SH3001 IMU")).to_be_visible()
        toggle.click()
        page.get_by_role("link", name="Two-robot handoff").click()
        page.get_by_role("button", name="Finish codelab").click()
        expect(page.locator("#finish-notice")).to_have_text("Final lesson completed. 16 lessons remain.")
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
            for name in ("lab/driver/build.py", "native/transport.c", "lab/missions/survey.cpp", "Makefile"):
                assert name in workbook.namelist(), name
        with ZipFile(SITE.parent / "pidog-cpp-codelab.zip") as course:
            assert course.read("index.html") == (SITE / "index.html").read_bytes()
        page.get_by_role("link", name="Local survey agent").click()
        expect(page.locator("[aria-current='step']")).to_contain_text("Local survey agent")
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
