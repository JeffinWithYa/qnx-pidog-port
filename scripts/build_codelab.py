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

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs/codelab.md"
ASSETS = ROOT / "codelab"
GITHUB = "https://github.com/JeffinWithYa/qnx-pidog-port/blob/main/"
TOPICS = {
    "1": ("Setup", "Flash QNX"),
    "2": ("Setup", "Connect over SSH"),
    "3": ("Setup", "Find the drivers"),
    "4": ("Setup", "Build and deploy"),
    "5": ("Peripherals", ""),
    "5.1": ("Peripherals", "Head touch"),
    "5.2": ("Peripherals", "Ultrasonic ranging"),
    "5.3": ("Peripherals", "Battery ADC"),
    "5.4": ("Peripherals", "Accelerometer and gyro"),
    "5.5": ("Peripherals", "Chest LEDs"),
    "5.6": ("Peripherals", "Sound direction"),
    "6": ("Peripherals", "Servo PWM"),
    "7": ("Multimedia", ""),
    "7.1": ("Multimedia", "Speaker and microphone"),
    "7.2": ("Multimedia", "Camera and QNX pulses"),
    "8": ("Capstone", "Touch-to-motion demo"),
}
MARKDOWN = MarkdownIt("commonmark").enable("table")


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


def rewrite_links(tokens):
    for token in tokens:
        if token.children:
            rewrite_links(token.children)
        if token.type != "link_open":
            continue
        href = urlsplit(token.attrGet("href"))
        if href.scheme or href.netloc or not href.path:
            continue
        path = (SOURCE.parent / href.path).resolve().relative_to(ROOT)
        if not (ROOT / path).is_file():
            raise ValueError(f"broken codelab link: {path}")
        fragment = f"#{href.fragment}" if href.fragment else ""
        token.attrSet("href", GITHUB + quote(path.as_posix()) + fragment)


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
        token.attrSet("data-source-url", GITHUB + quote(path.as_posix()))


def render_markdown(text):
    tokens = MARKDOWN.parse(text)
    rewrite_links(tokens)
    annotate_source_excerpts(tokens)
    result = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})
    return re.sub(r"<p><strong>(Checkpoint|Exercise|Final exercise)</strong>",
                  lambda match: '<p class="callout"><strong>' + match[1] + '</strong>',
                  result)


def load_lessons():
    text = SOURCE.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    tokens = MARKDOWN.parse(text)
    headings = [(token.map, tokens[index + 1].content)
                for index, token in enumerate(tokens)
                if token.type == "heading_open" and token.tag in ("h1", "h2", "h3")
                and token.level == 0]
    chapters = []
    for index, ((_, start), full_title) in enumerate(headings):
        end = headings[index + 1][0][0] if index + 1 < len(headings) else len(lines)
        chapters.append((full_title, "".join(lines[start:end]).strip()))

    title, intro = chapters.pop(0)
    summary, introduction = intro.split("\n\n", 1)
    introduction = re.sub(r"^- \[[^\n]+\]\(#[^\n]+\)\n?", "", introduction, flags=re.M)
    lessons = [Lesson("overview", title, "Overview", "Start here", introduction)]
    pending = None
    seen = set()
    for heading, body in chapters:
        key, lesson_title = re.fullmatch(r"(\d+(?:\.\d+)?)\.? (.+)", heading).groups()
        group, label = TOPICS[key]
        seen.add(key)
        if not label:
            pending = (slug(heading), body)
            continue
        aliases = []
        if pending:
            parent, lead = pending
            body = "\n\n".join(part for part in (lead, body) if part)
            aliases.append(parent)
            pending = None
        module = "pwm.html" if key == "6" else ""
        lessons.append(Lesson(slug(heading), lesson_title, label, group, body, aliases, module))
    if seen != TOPICS.keys() or pending:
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
    body = render_markdown(lesson.body)
    if lesson.module:
        exercise = (ASSETS / lesson.module).read_text(encoding="utf-8")
        body = exercise + body
    return (f'<section class="lesson" id="{escape(lesson.anchor)}" data-lesson '
            f'data-title="{title}" aria-label="{title}">{aliases}{lead}'
            f'<div class="lesson-body">{body}</div></section>')


def build(output):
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
    print(f"Built {len(lessons)} lessons in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/codelab")
    build(parser.parse_args().output)
