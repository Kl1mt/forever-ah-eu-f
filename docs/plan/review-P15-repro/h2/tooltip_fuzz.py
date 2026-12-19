"""Adversarial inputs for fah.metadata.tooltip.sanitize: the output may hold only the
allowed tags, only a class attribute with allowed tokens, and no raw '<' in text."""
import re
import sys
import time

from fah.metadata.tooltip import ALLOWED, sanitize

CASES = [
    '<img src=x onerror=alert(1)>',
    '<a href="javascript:alert(1)">x</a>',
    '<a HREF=javascript:alert(1) class="q1 text-red-500 fixed inset-0">x</a>',
    '<span class="q" onclick=alert(1) style="position:fixed">x</span>',
    '<scr<script>ipt>alert(1)</scr</script>ipt>',
    '<script>alert(1)',
    '</script><img src=x onerror=alert(1)>',
    '<svg><script>alert(1)</script></svg><b>ok</b>',
    '<svg/onload=alert(1)>',
    '<math><mi//xlink:href="data:x,<script>alert(1)</script>">',
    '<div class="q\" onmouseover=\"alert(1)">x</div>',
    "<div class='q\"><img src=x onerror=alert(1)>'>x</div>",
    '<div class=q><!-- --><img src=x onerror=alert(1)>--></div>',
    '<!--><img src=x onerror=alert(1)>-->',
    '<![CDATA[<img src=x onerror=alert(1)>]]>',
    '<?xml <img src=x onerror=alert(1)> ?>',
    '<!DOCTYPE <img src=x onerror=alert(1)>>',
    '&lt;img src=x onerror=alert(1)&gt;',
    '&#60;script&#62;alert(1)&#60;/script&#62;',
    '<b>&lt;script&gt;alert(1)&lt;/script&gt;</b>',
    '<textarea></textarea><img src=x onerror=alert(1)>',
    '<title><img src=x onerror=alert(1)></title>',
    '<style></style><img src=x onerror=alert(1)>',
    '<noscript><p title="</noscript><img src=x onerror=alert(1)>">',
    '<table><td class="whtt-x q9 moneygold">1</td><iframe src=//evil></iframe></table>',
    '<div\x00class=q onclick=alert(1)>x</div>',
    '<DIV CLASS="Q1 q1">x</DIV>',
    '<a class="q&#32;fixed">x</a>',
    '<span class="q\tfixed\ninset-0">x</span>',
    '<embed src=x><b>after embed</b>',
    '<plaintext><b>x</b>',
    '<xmp><img src=x onerror=alert(1)></xmp>',
    '<b <script>alert(1)</script>>x</b>',
    '<b/<script>alert(1)</script>>',
    '<div class="q" class="fixed">x</div>',
    '<br/><br><br / >',
    '<td>1 < 2 & 3 > 2</td>',
    '<<b>>x<</b>>',
    '<a href="x">' * 3000,
]
TAG = re.compile(r"<(/?)([a-zA-Z0-9]+)([^>]*)>")
TOKEN = re.compile(r"^(?:q\d?|whtt-[a-z0-9-]{1,30}|money[a-z]{1,20}|toycolor|indent)$")
bad = 0
for case in CASES:
    out = sanitize(case) or ""
    rest = TAG.sub("", out)
    problems = []
    if "<" in rest or ">" in rest:
        problems.append("raw angle bracket left in text")
    for close, tag, attrs in TAG.findall(out):
        if tag not in ALLOWED:
            problems.append(f"tag {tag}")
        if attrs.strip():
            m = re.fullmatch(r' class="([^"<>]*)"', attrs)
            if close or not m or not all(TOKEN.match(t) for t in m.group(1).split()):
                problems.append(f"attributes {attrs!r}")
    if problems:
        bad += 1
        print("PROBLEM", repr(case[:70]), "->", repr(out[:120]), problems)
print(f"{len(CASES)} cases, {bad} with a problem")
print("embed:", repr(sanitize('<embed src=x><b>after embed</b>')))
print("python", sys.version.split()[0])
for name, payload in [("open tags", "<a " * 16000), ("lt", "<" * 50000), ("comment", "<!--" * 12000),
                      ("decl", "<!" * 25000), ("cdata", "<![CDATA[" * 5500), ("script", "<script>" + "</scrip" * 7000),
                      ("attr", "<a " + 'x="' * 16000), ("pi", "<?" * 25000), ("entity", "&#" * 25000),
                      ("nested", "<div>" * 10000), ("textarea", "<textarea>" + "</textare" * 5000),
                      ("quote", '<a b="' + "x" * 49000), ("slash", "<a" + "/" * 49000), ("mixed", "<a/" + "='" * 24000)]:
    t = time.perf_counter()
    sanitize(payload[:50000])
    dt = time.perf_counter() - t
    print(f"{name:10s} {dt*1000:8.1f} ms")
