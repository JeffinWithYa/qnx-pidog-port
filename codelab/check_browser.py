"""Exercise the static codelab in a fresh, headless Chromium context."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parent.parent / "build/codelab"
WALKTHROUGHS = (
    ("Head touch", "qnx_pidog/transport.py", "self.gpio.input(pin)"),
    ("Ultrasonic ranging", "qnx_pidog/transport.py", "def measure_echo("),
    ("Battery ADC", "qnx_pidog/hat.py", "def get_battery_voltage("),
    ("Accelerometer and gyro", "native/transport.c", "DCMD_I2C_SENDRECV"),
    ("Chest LEDs", "qnx_pidog/hat.py", "def write_i2c_block_data("),
    ("Sound direction", "native/transport.c", "DCMD_SPI_DATA_XCHNG"),
    ("Servo PWM", "qnx_pidog/hat.py", "def pulse_ticks("),
    ("Speaker and microphone", "qnx_pidog/media.py", "check=True, timeout=seconds + 10"),
    ("Camera and QNX pulses", "native/snapshot.c", "MsgReceivePulse("),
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
        expect(page.locator("[data-lesson]")).to_have_count(15)
        expect(page.locator("h1")).to_have_text("Boot QNX 8.0 and trace PiDog's peripherals")
        expect(page.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "step")
        page.get_by_role("link", name="Start codelab").click()
        expect(page.get_by_role("heading", name="Flash the QNX image and boot the Pi")).to_be_visible()
        expect(page.locator("#progress-label")).to_have_text("1 of 15 complete")
        page.get_by_role("button", name="Next lesson").click()
        expect(page.get_by_role("heading", name="Connect over SSH and copy a Python script")).to_be_visible()
        copy = page.get_by_role("button", name="Copy ssh config block")
        copy.click()
        expect(copy).to_have_text("Copied")
        assert page.evaluate("navigator.clipboard.readText()").startswith("Host pidog-qnx")
        page.reload()
        expect(page.locator("#progress-label")).to_have_text("2 of 15 complete")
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
                "href", "https://github.com/JeffinWithYa/qnx-pidog-port/blob/main/" + source)
        camera = page.locator("[data-lesson]:visible .code-block").filter(has_text="MsgReceivePulse(")
        camera.get_by_role("button", name="Copy c excerpt").click()
        assert "camera_get_viewfinder_buffers" in page.evaluate("navigator.clipboard.readText()")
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
        page.get_by_role("button", name="Finish codelab").click()
        expect(page.locator("#finish-notice")).to_have_text("Capstone completed. 13 lessons remain.")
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
        finally:
            server.shutdown()
            thread.join()
    print("Desktop and mobile codelab checks passed.")


if __name__ == "__main__":
    main()
