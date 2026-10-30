"""Sanitiser for the formatted Weekly Summary.

The summary is stored as a small, whitelisted subset of HTML (bold, italic, lists,
colours, sizes, fonts...). Employees write it and managers read it, so anything the
browser sent is cleaned here before it is stored: unknown tags are dropped (their text
is kept), scripts and styles are removed with their contents, and only a short list of
harmless CSS properties survives. Plain text (no tags) is stored untouched.
"""
import html
import re
from html.parser import HTMLParser

MAX_LENGTH = 20000

_TAG_RE = re.compile(r"</?(p|div|br|span|b|i|u|s|strike|strong|em|ul|ol|li|font|script|style|a|img)\b", re.I)
_ALLOWED = {"p", "div", "br", "span", "b", "strong", "i", "em", "u", "s", "strike", "ul", "ol", "li"}
_VOID = {"br"}
_DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "template", "noscript"}
_STYLE_PROPS = {
    "color", "background-color", "font-family", "font-size", "font-weight", "font-style",
    "text-decoration", "text-decoration-line", "text-align",
}
_SAFE_VALUE = re.compile(r"^[#\w\s,.%()'\"\-]+$")
_BAD_VALUE = re.compile(r"url\s*\(|expression|javascript|@import|var\s*\(", re.I)


def looks_like_html(text: str) -> bool:
    return bool(_TAG_RE.search(text or ""))


def _clean_style(value: str) -> str:
    kept = []
    for part in value.split(";"):
        if ":" not in part:
            continue
        prop, _, val = part.partition(":")
        prop, val = prop.strip().lower(), val.strip()
        if prop in _STYLE_PROPS and val and len(val) <= 80 and _SAFE_VALUE.match(val) and not _BAD_VALUE.search(val):
            kept.append(f"{prop}: {val}")
    return "; ".join(kept)


class _Cleaner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0  # depth inside <script>/<style>/...

    def handle_starttag(self, tag, attrs):
        if tag in _DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in _ALLOWED:
            return
        if tag == "li":
            # a new bullet closes the previous unclosed one in the same list
            for i in range(len(self.open) - 1, -1, -1):
                if self.open[i] in ("ul", "ol"):
                    break
                if self.open[i] == "li":
                    while len(self.open) > i:
                        self.out.append(f"</{self.open.pop()}>")
                    break
        style = ""
        for name, value in attrs:
            if name == "style" and value:
                style = _clean_style(value)
        attr = f' style="{html.escape(style, quote=True)}"' if style else ""
        self.out.append(f"<{tag}{attr}>")
        if tag not in _VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in _DROP_CONTENT or self.skip or tag not in _ALLOWED:
            return
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in _DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in _ALLOWED or tag in _VOID or tag not in self.open:
            return
        # Close any tags left open inside this one so the output stays well nested.
        while self.open:
            last = self.open.pop()
            self.out.append(f"</{last}>")
            if last == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        return "".join(self.out)


def sanitize(text: str | None) -> str | None:
    """Clean a Weekly Summary. Plain text is returned as is; HTML is whitelisted."""
    if text is None:
        return None
    if not looks_like_html(text):
        return text
    cleaner = _Cleaner()
    cleaner.feed(text)
    cleaner.close()
    return cleaner.result()


def is_blank(text: str | None) -> bool:
    """True when there is no visible text (e.g. '<p><br></p>')."""
    if not text:
        return True
    return not re.sub(r"<[^>]*>|&nbsp;|\s", "", text)
