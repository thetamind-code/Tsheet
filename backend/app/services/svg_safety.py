"""Checks an uploaded SVG before it is stored.

An SVG is an XML document that can carry scripts, external links and event handlers. The home-page gallery
shows SVGs through <img> (where scripts never run) and serves them with a sandboxing Content-Security-Policy,
but we also refuse anything active at upload time, so a stored file is safe even if opened directly.

Rules: well-formed XML, no DOCTYPE/ENTITY, only drawing/animation elements, no event-handler attributes,
links only to elements inside the same file (or embedded png/jpeg/webp data), and CSS without imports or
outside URLs. Animation (SMIL and CSS) is allowed: the gallery files animate.
"""
import re
import xml.etree.ElementTree as ET

MAX_SVG_BYTES = 3 * 1024 * 1024

ALLOWED_ELEMENTS = {
    "svg", "g", "defs", "symbol", "use", "title", "desc", "metadata", "style",
    "rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "tspan",
    "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern", "marker",
    "filter", "feGaussianBlur", "feOffset", "feMerge", "feMergeNode", "feDropShadow", "feColorMatrix",
    "feFlood", "feComposite", "feBlend",
    "animate", "animateTransform", "animateMotion", "set", "mpath", "image",
}
_XLINK = "{http://www.w3.org/1999/xlink}href"
_DATA_IMAGE = re.compile(r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$")
_BAD_CSS = re.compile(r"@import|javascript:|expression\s*\(|behavior\s*:|-moz-binding|vbscript:", re.I)
_URL_CSS = re.compile(r"url\(\s*(['\"]?)([^)'\"]*)\1\s*\)", re.I)
_BAD_ANIM_TARGET = {"href", "xlink:href"}


class UnsafeSvg(ValueError):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _check_css(css: str) -> None:
    if _BAD_CSS.search(css):
        raise UnsafeSvg("The SVG's styles use something that isn't allowed (imports or scripts).")
    for m in _URL_CSS.finditer(css):
        target = m.group(2).strip()
        if not (target.startswith("#") or _DATA_IMAGE.match(target)):
            raise UnsafeSvg("The SVG's styles link to an outside file. Embed it or remove it.")


def check_svg(data: bytes) -> None:
    """Raise UnsafeSvg with a plain-language reason, or return if the SVG is acceptable."""
    if len(data) > MAX_SVG_BYTES:
        raise UnsafeSvg("That SVG is too large (3 MB maximum).")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise UnsafeSvg("The SVG must be saved as UTF-8 text.")
    head = re.sub(r"\s+", " ", text)
    if re.search(r"<!DOCTYPE|<!ENTITY", head, re.I):
        raise UnsafeSvg("The SVG contains a DOCTYPE or ENTITY declaration, which isn't allowed.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise UnsafeSvg("That file isn't a valid SVG (the XML can't be read).")
    if _local(root.tag) != "svg":
        raise UnsafeSvg("That file isn't an SVG image.")

    for el in root.iter():
        name = _local(el.tag) if isinstance(el.tag, str) else ""
        if not name:
            continue  # comments / processing instructions
        if name not in ALLOWED_ELEMENTS:
            raise UnsafeSvg(f"The SVG uses <{name}>, which isn't allowed (scripts, links and embedded pages are blocked).")
        if name == "style" and el.text:
            _check_css(el.text)
        for key, val in el.attrib.items():
            k = _local(key)
            lk = k.lower()
            if lk.startswith("on"):
                raise UnsafeSvg(f"The SVG has an event handler ({k}), which isn't allowed.")
            if key == _XLINK or lk == "href":
                v = val.strip()
                if not (v.startswith("#") or (name == "image" and _DATA_IMAGE.match(v))):
                    raise UnsafeSvg("The SVG links to something outside the file. Only links inside the file are allowed.")
            elif lk == "style":
                _check_css(val)
            elif re.search(r"javascript:|vbscript:|data:text", val, re.I):
                raise UnsafeSvg("The SVG contains a script link, which isn't allowed.")
            if name in ("animate", "set", "animateTransform", "animateMotion") and lk == "attributename" and val.strip().lower() in _BAD_ANIM_TARGET:
                raise UnsafeSvg("The SVG animates a link, which isn't allowed.")


MAGIC = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}


def sniff_image(data: bytes) -> str:
    """Content type of an uploaded gallery image, judged by the bytes (not the filename or header)."""
    for ctype, ok in MAGIC.items():
        if ok(data):
            return ctype
    head = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"<"):
        return "image/svg+xml"
    raise UnsafeSvg("Upload a PNG, JPEG, WEBP or SVG image.")
