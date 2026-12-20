"""Wowhead tooltip HTML, sanitised for the item link's hover card (spec 01 section 5,
"Tooltips"; P08 task 13).

The HTML comes from a third party, so it is rebuilt from an allow list: the tags
`table tbody tr td th b br span div a`, the attribute `class` only and in it only the
tokens Wowhead's tooltips use (`q`, `q0` to `q9`, `whtt-*`, `money*`, `toycolor`,
`indent` for the pieces of a set; any other token could be one of the app's own utility
classes), text escaped, comments
dropped. Anything else loses its tag but keeps its text, except elements whose content
is code or embedded media, which are dropped whole. Links lose their `href` (they would
point at Wowhead).
"""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

ALLOWED = frozenset({"table", "tbody", "tr", "td", "th", "b", "br", "span", "div", "a"})
VOID = frozenset({"br"})
# Content dropped with the tag (never shown as text).
DROP = frozenset(
    {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math",
     "textarea", "select", "head", "title"}
)  # fmt: skip
# Dropped, and without content: `<embed>` has no end tag, so it must not open a dropped
# region (it swallowed the rest of the tooltip), and a stray `</embed>` closes none.
DROP_VOID = frozenset({"embed"})
_CLASS_TOKEN = re.compile(r"^(?:q\d?|whtt-[a-z0-9-]{1,30}|money[a-z]{1,20}|toycolor|indent)$")
MAX_LEN = 50_000


class _Sanitiser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.dropping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROP:
            if tag not in DROP_VOID:
                self.dropping += 1
            return
        if self.dropping or tag not in ALLOWED:
            return
        classes = []
        for name, value in attrs:
            if name == "class" and value:
                classes += [t for t in value.split() if _CLASS_TOKEN.match(t)]
        attr = f' class="{" ".join(classes)}"' if classes else ""
        self.out.append(f"<{tag}{attr}>")
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROP:
            return
        self.handle_starttag(tag, attrs)
        if tag in ALLOWED and tag not in VOID and not self.dropping and self.open:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in DROP:
            if tag not in DROP_VOID:
                self.dropping = max(0, self.dropping - 1)
            return
        if self.dropping or tag not in ALLOWED or tag in VOID or tag not in self.open:
            return
        # close everything opened after it, so the output stays well nested
        while self.open:
            t = self.open.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self.dropping:
            self.out.append(escape(data, quote=False))


def sanitize(html: str | None) -> str | None:
    """The allowed subset of `html`, or None when nothing is left."""
    if not html:
        return None
    p = _Sanitiser()
    p.feed(html[:MAX_LEN])
    p.close()
    while p.open:
        p.out.append(f"</{p.open.pop()}>")
    out = "".join(p.out).strip()
    return out or None
