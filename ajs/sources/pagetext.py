"""HTML to text, and a structured view of a job page for the liveness check.

Stdlib only (:mod:`html.parser`). The page view separates *prominent* text (the
``<title>``, headings, alert or notice boxes, meta title/description) from the
ordinary body text and from footers, navigation, sidebars and hidden elements, so a
"closed" phrase in a footer or in a hidden template is not mistaken for the job's state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "object", "canvas", "select", "button"}
_BLOCK = {
    "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "header",
    "footer", "table", "dd", "dt", "blockquote", "pre", "main", "aside", "nav", "form", "label", "hr",
}
_PERIPHERAL_TAGS = {"footer", "nav", "aside"}
_PERIPHERAL_WORDS = re.compile(r"footer|cookie|consent|navbar|sidebar|breadcrumb|related|similar|other-jobs|more-jobs")
_ALERT_WORDS = re.compile(r"alert|notice|notification|banner|expired|closed|inactive|unavailable|error|warning|flash|toast")
_HIDDEN_CLASS = re.compile(r"(?:^|\s)(?:hidden|d-none|is-hidden|invisible|visually-hidden-focusable)(?:\s|$)")
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden")


def _attrs(raw: list[tuple[str, str | None]]) -> dict[str, str]:
    return {k.lower(): (v or "") for k, v in raw}


@dataclass
class _Frame:
    tag: str
    skip: bool = False
    peripheral: bool = False
    prominent: bool = False
    heading: bool = False
    title: bool = False


@dataclass
class PageView:
    title: str = ""
    headings: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    meta: list[str] = field(default_factory=list)
    body: str = ""  # visible text outside footers, navigation and hidden elements
    peripheral: str = ""  # footer, navigation, sidebars, cookie banners

    @property
    def prominent(self) -> list[str]:
        return [t for t in [self.title, *self.headings, *self.alerts, *self.meta] if t]


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[_Frame] = []
        self.view = PageView()
        self._body: list[str] = []
        self._peripheral: list[str] = []
        self._title: list[str] = []
        self._heading: list[str] | None = None
        self._alert_depth: int | None = None
        self._alert: list[str] = []

    # -- state of the innermost open element
    def _state(self) -> _Frame:
        return self.stack[-1] if self.stack else _Frame("root")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        a = _attrs(attrs)
        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name in ("description", "og:title", "og:description", "twitter:title", "twitter:description"):
                content = a.get("content", "").strip()
                if content:
                    self.view.meta.append(content)
            return
        if tag in _BLOCK:
            self._newline()
        if tag in _VOID:
            return
        parent = self._state()
        marker = f"{a.get('class', '')} {a.get('id', '')}".lower()
        hidden = (
            "hidden" in a
            or a.get("aria-hidden", "").lower() == "true"
            or bool(_HIDDEN_STYLE.search(a.get("style", "").lower()))
            or bool(_HIDDEN_CLASS.search(a.get("class", "").lower()))
        )
        frame = _Frame(
            tag,
            skip=parent.skip or hidden or tag in _SKIP,
            peripheral=parent.peripheral or tag in _PERIPHERAL_TAGS or bool(_PERIPHERAL_WORDS.search(marker)),
            prominent=parent.prominent,
            heading=parent.heading or tag in ("h1", "h2"),
            title=parent.title or tag == "title",
        )
        is_alert = a.get("role", "").lower() in ("alert", "status") or "aria-live" in a or bool(_ALERT_WORDS.search(marker))
        if is_alert and not frame.prominent and not frame.skip and not frame.peripheral:
            frame.prominent = True
            self._alert_depth = len(self.stack) + 1
            self._alert = []
        if tag in ("h1", "h2") and not parent.heading:
            self._heading = []
        self.stack.append(frame)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _VOID:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                while len(self.stack) > index:
                    self._close(self.stack.pop())
                break
        if tag in _BLOCK:
            self._newline()

    def _close(self, frame: _Frame) -> None:
        """Called after ``frame`` was popped: its depth was ``len(self.stack) + 1``."""
        depth = len(self.stack) + 1
        if frame.tag in ("h1", "h2") and self._heading is not None and not any(f.heading for f in self.stack):
            text = _squash(" ".join(self._heading))
            if text and not frame.skip and not frame.peripheral:
                self.view.headings.append(text)
            self._heading = None
        if self._alert_depth is not None and depth == self._alert_depth:
            text = _squash(" ".join(self._alert))
            if text:
                self.view.alerts.append(text)
            self._alert_depth = None
            self._alert = []

    def handle_data(self, data: str) -> None:
        state = self._state()
        if state.title and not state.skip:
            self._title.append(data)
            return
        if state.skip:
            return
        if state.peripheral:
            self._peripheral.append(data)
            return
        self._body.append(data)
        if self._heading is not None and state.heading:
            self._heading.append(data)
        if self._alert_depth is not None:
            self._alert.append(data)

    def _newline(self) -> None:
        self._body.append("\n")
        self._peripheral.append("\n")

    def result(self) -> PageView:
        while self.stack:  # unclosed elements at the end of a malformed page
            self._close(self.stack.pop())
        self.view.title = _squash(" ".join(self._title))
        self.view.body = _lines("".join(self._body))
        self.view.peripheral = _lines("".join(self._peripheral))
        return self.view


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _lines(text: str) -> str:
    lines = (re.sub(r"[ \t\r\f\v ]+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def parse_page(html_text: str) -> PageView:
    parser = _PageParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:  # noqa: BLE001 - malformed markup: keep what was parsed so far
        pass
    return parser.result()


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "template", "noscript"):
            self.skip += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "template", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def html_to_text(value: str | None, *, escaped: bool = False) -> str | None:
    """Readable plain text from an HTML fragment (``escaped``: the HTML itself is entity-encoded)."""
    if not value:
        return None
    markup = unescape(value) if escaped else value
    if "<" not in markup:
        return _lines(unescape(markup)) or None
    parser = _TextParser()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:  # noqa: BLE001
        pass
    text = "".join(parser.parts)
    text = re.sub(r"\n- \s*\n", "\n", text)
    return _lines(text) or None
