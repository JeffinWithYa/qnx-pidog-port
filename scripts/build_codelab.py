"""Publish the Markdown codelab as a self-contained, static lesson site."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
import re
from shutil import copy2
from string import Template
from textwrap import indent
from urllib.parse import quote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from markdown_it import MarkdownIt
from markdown_it.token import Token

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs/codelab.md"
PARTS = [SOURCE, ROOT / "docs/codelab-driver.md", ROOT / "docs/codelab-missions.md"]
ASSETS = ROOT / "codelab"
IMAGE_FILES = []
FOOTNOTE_DEF = re.compile(r"^\[\^(\d+)\]:[ \t]+(.+?)[ \t]*$", re.M)
FOOTNOTE_MARK = re.compile(r"\[\^(\d+)\]")
HTML_IMAGE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.I)
TOPICS = {
    "1": ("Setup", "Flash QNX"),
    "2": ("Setup", "Connect and deploy C++"),
    "3": ("Setup", "Find the drivers"),
    "4": ("Setup", "Build and deploy"),
    "5": ("Peripherals", "Head touch"),
    "6": ("Peripherals", "Ultrasonic ranging"),
    "7": ("Peripherals", "Battery ADC"),
    "8": ("Peripherals", "Accelerometer and gyro"),
    "9": ("Peripherals", "Chest LEDs"),
    "10": ("Peripherals", "Sound direction"),
    "11": ("Peripherals", "Servo PWM"),
    "12": ("Peripherals", "Feedback and timing"),
    "13": ("Multimedia", "Speaker and microphone"),
    "14": ("Multimedia", "Camera and QNX pulses"),
    "15": ("Driver development", "Write an IMU driver"),
    "16": ("Local LLM Integration", "Qwen2.5 with llama.cpp"),
    "17": ("Local LLM Integration", "PiDog tool-calling agent"),
    "18": ("Local LLM Integration", "Multi-robot collaboration over ROS 2"),
    "19": ("Fault tolerance", "Obstacle stop after an agent crash"),
}
# Section anchors from the earlier edition of the course keep working as links.
ALIASES = {
    "1": ["1-flash-the-qnx-image-and-boot-the-pi"],
    "2": ["2-connect-over-ssh-and-deploy-a-first-c-program", "2-connect-over-ssh-and-copy-a-python-script"],
    "4": ["4-cross-compile-and-transfer-the-port"],
    "5": ["5-trace-the-low-speed-peripherals", "51-head-touch-pads-through-gpio"],
    "6": ["52-ultrasonic-ranging-through-gpio"],
    "7": ["53-battery-adc-through-i²c"],
    "8": ["54-sh3001-accelerometer-and-gyroscope-through-i²c"],
    "9": ["55-eleven-rgb-chest-leds-through-i²c"],
    "10": ["56-sound-direction-through-gpio-and-spi"],
    "11": ["6-follow-a-servo-command-from-angle-to-pulse"],
    "12": ["8-combine-input-motion-and-timing"],
    "13": ["7-discover-the-speaker-microphone-and-camera-paths", "71-speaker-and-microphone"],
    "14": ["72-camera-buffers-and-qnx-pulses"],
    "15": ["73-write-a-qnx-resource-manager-for-the-sh3001-imu"],
    "16": ["9-give-pidog-a-local-survey-mission"],
    "18": ["10-hand-a-mission-from-picar-to-pidog-over-ros-2"],
}
MODULES = {"11": "pwm.html", "15": "imu-traces.html"}
MARKDOWN = MarkdownIt("commonmark").enable("table")
PLATFORM_SHELLS = {
    "Windows": {"bat": "Command Prompt", "git-bash": "Git Bash", "wsl": "WSL · Bash"},
    "Linux": {"sh": "Bash"},
}


@dataclass
class Lesson:
    anchor: str
    title: str
    label: str
    group: str
    body: str
    aliases: list[str] = field(default_factory=list)
    module: str = ""


def slug(heading):
    return re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")


def local_path(reference):
    href = urlsplit(reference)
    if href.scheme or href.netloc or not href.path:
        return None
    return (SOURCE.parent / href.path).resolve().relative_to(ROOT)


def publish_image(reference):
    path = local_path(reference)
    if path is None:
        return reference
    source = ROOT / path
    if not source.is_file():
        raise ValueError(f"codelab image is missing: {path}")
    if source not in IMAGE_FILES:
        IMAGE_FILES.append(source)
    return "images/" + path.name


def rewrite_links(tokens):
    for token in tokens:
        if token.children:
            rewrite_links(token.children)
        if token.type in ("html_block", "html_inline"):
            token.content = HTML_IMAGE.sub(
                lambda match: match.group(1) + publish_image(match.group(2)) + match.group(3),
                token.content)
            continue
        if token.type == "image":
            token.attrSet("src", publish_image(token.attrGet("src")))
            continue
        if token.type != "link_open":
            continue
        href = urlsplit(token.attrGet("href"))
        path = local_path(token.attrGet("href"))
        if path is None:
            continue
        if not (ROOT / path).is_file():
            raise ValueError(f"broken codelab link: {path}")
        fragment = f"#{href.fragment}" if href.fragment else ""
        token.attrSet("href", "source/" + quote(path.as_posix()) + fragment)


def annotate_source_excerpts(tokens):
    for token in tokens:
        info = token.info.split(maxsplit=1) if token.type == "fence" else []
        if len(info) != 2:
            continue
        language, label = info
        source = (ROOT / label).resolve()
        path = source.relative_to(ROOT)
        if not source.is_file():
            raise ValueError(f"source for codelab excerpt is missing: {label}")
        original = "\n" + source.read_text(encoding="utf-8").rstrip("\n") + "\n"
        excerpt = token.content.strip("\n")
        if not excerpt or not any("\n" + indent(excerpt, " " * offset) + "\n" in original
                                  for offset in range(0, 29, 4)):
            raise ValueError(f"codelab excerpt differs from {label}: {excerpt.splitlines()[:1]}")
        token.info = language
        token.attrSet("data-source", path.as_posix())
        token.attrSet("data-source-url", "source/" + quote(path.as_posix()))


def group_platform_commands(tokens):
    result = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type != "fence" or " tab=" not in token.info:
            result.append(token)
            index += 1
            continue

        pair = tokens[index:index + len(PLATFORM_SHELLS)]
        if len(pair) != len(PLATFORM_SHELLS):
            raise ValueError("platform commands need adjacent Windows and Linux fences")
        panels = []
        for (platform, shells), fence in zip(PLATFORM_SHELLS.items(), pair):
            language, _, tab = fence.info.partition(" tab=")
            if (fence.type != "fence" or fence.level != token.level
                    or tab != platform.lower() or language not in shells):
                raise ValueError(f"expected a {platform} command fence after {token.info!r}")
            fence.info = language
            code = MARKDOWN.renderer.render([fence], MARKDOWN.options, {})
            panels.append(
                f'<div data-platform-panel="{platform}">'
                f'<div class="platform-shell"><span class="platform-name">{platform} · </span>'
                f'{shells[language]}</div>{code}</div>'
            )
        block = Token("html_block", "", 0)
        block.content = '<div class="code-block platform-code">' + "".join(panels) + "</div>\n"
        result.append(block)
        index += len(pair)
    return result


def split_footnotes(text):
    notes = dict(FOOTNOTE_DEF.findall(text))
    body = FOOTNOTE_DEF.sub("", text).strip()
    return body, notes


def render_footnote(text):
    tokens = MARKDOWN.parse(text.strip())
    rewrite_links(tokens)
    html = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {}).strip()
    if html.startswith("<p>") and html.endswith("</p>"):
        html = html[3:-4]
    return html


def additional_references(anchor, notes):
    items = []
    for number in sorted(notes, key=int):
        items.append(
            f'<li id="{escape(anchor)}-ref-{number}">'
            f'{render_footnote(notes[number])} '
            f'<a class="footnote-back" href="#{escape(anchor)}-fn-{number}">Back</a></li>'
        )
    return ('<section class="references" aria-label="Additional references">'
            "<h3>Additional references</h3><ol>" + "".join(items) + "</ol></section>")


def render_markdown(text, anchor=""):
    body, notes = split_footnotes(text)
    referenced = FOOTNOTE_MARK.findall(body)
    if set(referenced) != set(notes):
        raise ValueError(f"footnote mismatch in {anchor or 'markdown'}: "
                         f"{sorted(set(referenced) ^ set(notes))}")
    if notes and not anchor:
        raise ValueError("footnotes need a lesson anchor")
    if notes:
        body = FOOTNOTE_MARK.sub(lambda mark: f"@@FN{mark.group(1)}@@", body)
    tokens = group_platform_commands(MARKDOWN.parse(body))
    if (len(tokens) >= 5 and tokens[0].type == "blockquote_open"
            and tokens[1].type == "heading_open" and tokens[2].content == "Learning outcomes"
            and tokens[4].type == "bullet_list_open"):
        tokens[0].tag = "section"
        tokens[0].attrSet("class", "learning-outcomes")
        tokens[0].attrSet("aria-label", tokens[2].content)
        closing = next(token for token in tokens if token.type == "blockquote_close" and token.level == 0)
        closing.tag = "section"
    rewrite_links(tokens)
    annotate_source_excerpts(tokens)
    result = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})
    result = re.sub(r"<p><strong>(Sources?)</strong> ",
                    r'<p class="command-sources"><strong>\1</strong> ', result)
    result = re.sub(r"<p><strong>(Checkpoint|Exercise|Final exercise)</strong>",
                    lambda match: '<p class="callout"><strong>' + match[1] + '</strong>',
                    result)
    if not notes:
        return result

    def footnote_link(match):
        number = match.group(1)
        return (f'<sup class="footnote" id="{escape(anchor)}-fn-{number}">'
                f'<a href="#{escape(anchor)}-ref-{number}" '
                f'aria-label="Additional reference {number}">{number}</a></sup>')

    result = re.sub(r"@@FN(\d+)@@", footnote_link, result)
    if "@@FN" in result:
        raise ValueError(f"unresolved footnote in {anchor}")
    return result + additional_references(anchor, notes)


def load_lessons():
    text = "\n\n".join(part.read_text(encoding="utf-8").strip() for part in PARTS) + "\n"
    lines = text.splitlines(keepends=True)
    tokens = MARKDOWN.parse(text)
    headings = [(token.map, tokens[index + 1].content)
                for index, token in enumerate(tokens)
                if token.type == "heading_open" and token.tag in ("h1", "h2") and token.level == 0]
    chapters = []
    for index, ((_, start), full_title) in enumerate(headings):
        end = headings[index + 1][0][0] if index + 1 < len(headings) else len(lines)
        chapters.append((full_title, "".join(lines[start:end]).strip()))

    title, intro = chapters.pop(0)
    summary, introduction = intro.split("\n\n", 1)
    lessons = [Lesson("overview", title, "Overview", "Start here", introduction)]
    for heading, body in chapters:
        key, lesson_title = re.fullmatch(r"(\d+)\. (.+)", heading).groups()
        group, label = TOPICS[key]
        lessons.append(Lesson(slug(heading), lesson_title, label, group, body,
                              ALIASES.get(key, []), MODULES.get(key, "")))
    if [lesson.label for lesson in lessons[1:]] != [label for _, label in TOPICS.values()]:
        raise ValueError("the web lesson map does not match the Markdown headings")
    return summary, lessons


def lesson_navigation(lessons):
    groups = defaultdict(list)
    for index, lesson in enumerate(lessons):
        groups[lesson.group].append(
            f'<li><a href="#{escape(lesson.anchor)}" data-step="{index}">'
            '<span class="step-marker" aria-hidden="true"></span>'
            f'<span>{escape(lesson.label)}</span><span class="sr-only" data-step-status></span></a></li>'
        )
    return "".join(f'<div class="nav-group"><p>{escape(name)}</p><ol>{"".join(items)}</ol></div>'
                   for name, items in groups.items())


def render_lesson(index, lesson, summary):
    aliases = "".join(f'<span id="{escape(alias)}" class="anchor"></span>' for alias in lesson.aliases)
    title = escape(lesson.title)
    if index == 0:
        lead = Template((ASSETS / "overview.html").read_text(encoding="utf-8")).substitute(
            title=title, summary=render_markdown(summary))
    else:
        lead = (f'<header class="lesson-heading"><p class="eyebrow">{escape(lesson.group)}</p>'
                f'<h2 tabindex="-1" data-focus>{title}</h2></header>')
    body = render_markdown(lesson.body, lesson.anchor)
    if lesson.module:
        exercise = (ASSETS / lesson.module).read_text(encoding="utf-8")
        if lesson.module == "pwm.html":
            body = exercise + body
        else:
            before, marker, references = body.partition('<section class="references"')
            body = before + exercise + marker + references
    return (f'<section class="lesson" id="{escape(lesson.anchor)}" data-lesson '
            f'data-title="{title}" aria-label="{title}">{aliases}{lead}'
            f'<div class="lesson-body">{body}</div></section>')


def build(output):
    IMAGE_FILES.clear()
    summary, lessons = load_lessons()
    template = Template((ASSETS / "index.html").read_text(encoding="utf-8"))
    page = template.substitute(
        navigation=lesson_navigation(lessons),
        lessons="\n".join(render_lesson(index, lesson, summary)
                           for index, lesson in enumerate(lessons)),
        total=len(lessons),
    )
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(page, encoding="utf-8", newline="\n")
    for filename in ("site.css", "site.js"):
        copy2(ASSETS / filename, output / filename)
    images = []
    for source in IMAGE_FILES:
        (output / "images").mkdir(parents=True, exist_ok=True)
        copy2(source, output / "images" / source.name)
        images.append(Path("images") / source.name)
    # A learner can follow a source link or rebuild the labs without GitHub access.
    sources = [ROOT / name for name in ("LICENSE", "Makefile", "README.md")]
    suffixes = {".c", ".cpp", ".h", ".hpp", ".py", ".md", ".html", ".css", ".js",
                ".xml", ".msg", ".conf", ".yml"}
    named_sources = {"LICENSE", "UPSTREAM", "CMakeLists.txt", "requirements.txt"}
    for directory in ("docs", "lab", "native", "qnx_pidog", "scripts", "tests",
                      "codelab", ".github/workflows"):
        for path in sorted((ROOT / directory).rglob("*")):
            if (path.name in named_sources or path.suffix in suffixes) and path.is_file():
                if not path.is_symlink() and not {"build", "install", "log"}.intersection(
                    path.relative_to(ROOT).parts
                ):
                    sources.append(path)
    with ZipFile(output / "pidog-lab-sources.zip", "w", compression=ZIP_DEFLATED) as workbook:
        for source in sources:
            path = source.relative_to(ROOT)
            local = output / "source" / path
            local.parent.mkdir(parents=True, exist_ok=True)
            copy2(source, local)
            workbook.write(source, path)
    archive_path = output.parent / "pidog-cpp-codelab.zip"
    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        files = ["index.html", "site.css", "site.js", "pidog-lab-sources.zip", *images]
        files.extend(Path("source") / source.relative_to(ROOT) for source in sources)
        for path in files:
            archive.write(output / path, path)
    print(f"Built {len(lessons)} lessons in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/codelab")
    build(parser.parse_args().output)
