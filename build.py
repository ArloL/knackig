#!/usr/bin/env python3
"""Render iA Presenter-style Markdown into one self-contained HTML deck.

    python3 build.py [slides.md] [slides.html] [--no-check]

`---` separates slides. Headings, tab-indented lines and tables and images are shown;
other paragraphs are speaker notes. A slide holding only a `#` heading is a
section slide. `<br>` breaks a line. Keys: → ← space, n notes, p presenter
window (notes, next slide, timer; click the timer to reset), f fullscreen,
Home/End. A click goes forward (left third: back) unless it selects text.
Print gives one slide per page.

A figure takes the room the slide has left. After writing the deck, the build
renders every slide in headless Chromium and checks it. It fails on content
outside the slide, text contrast below WCAG (4.5:1, large text 3:1), a figure
without alt text and a title used twice. It warns on text under MIN_TEXT_PX,
more than MAX_LINES lines and a title over MAX_TITLE_LINES lines: no standard
exists for those. Colour as the only carrier of meaning, a figure's truth and
notes that match the screen stay with a human reviewer.
"""
import base64
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys

MIN_TEXT_PX = 24  # on the 1600 x 900 slide
MAX_LINES = 6
MAX_TITLE_LINES = 2
PROBLEMS = []  # (slide number, "fail" or "warn", message)
SLIDE = 0


def inline(text):
    text = html.escape(text, quote=False).replace("&lt;br&gt;", "<br>")
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    return text


def table(rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], [r for r in cells[1:] if not all(re.fullmatch(r":?-+:?", c) for c in r)]
    out = ["<table><thead><tr>", *(f"<th>{inline(c)}</th>" for c in head), "</tr></thead><tbody>"]
    for r in body:
        out += ["<tr>", *(f"<td>{inline(c)}</td>" for c in r), "</tr>"]
    return "".join(out + ["</tbody></table>"])


BASE = "."


def image(alt, src):
    path = os.path.join(BASE, src)
    if not alt.strip():
        PROBLEMS.append((SLIDE, "fail", f"figure {src} has no alt text"))
    if path.endswith(".svg"):  # inline, so its text is real text and can be measured
        svg = re.sub(r"<\?xml.*?\?>|<!DOCTYPE.*?>", "", open(path, encoding="utf-8").read(), flags=re.S).strip()
        svg = re.sub(r'\b(id="|url\(#|href="#)', lambda m: f"{m[1]}s{SLIDE}-", svg)
        end = svg.index(">")
        head = re.sub(r'\s(width|height)="[^"]*"', "", svg[:end])
        if "preserveAspectRatio" not in head:
            head += ' preserveAspectRatio="xMinYMin meet"'
        return f'{head} class="fig" role="img" aria-label="{html.escape(alt)}"{svg[end:]}'
    data = base64.b64encode(open(path, "rb").read()).decode()
    kind = mimetypes.guess_type(path)[0] or "image/png"
    return f'<img alt="{html.escape(alt)}" src="data:{kind};base64,{data}">'


def blocks(lines):
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()

    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            flush()
        elif m := re.match(r"(#{1,6})\s+(.*)", line):
            flush()
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
        elif m := re.match(r"\s*!\[([^\]]*)\]\(([^)]+)\)", line):
            flush()
            out.append(image(m[1], m[2]))
        elif line.lstrip().startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(table(rows))
            continue
        elif re.match(r"\s*[-*]\s+", line):
            flush()
            items = []
            while i < len(lines) and re.match(r"\s*[-*]\s+", lines[i]):
                items.append(f"<li>{inline(re.sub(r'^\s*[-*]\s+', '', lines[i]))}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue
        else:
            para.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)


def slide(source):
    shown, notes = [], []
    for line in source.splitlines():
        if not line.strip():
            shown.append("")
            notes.append("")
        elif line.startswith("\t"):
            shown.append(line[1:])
        elif line.startswith("#") or line.lstrip().startswith(("|", "![")):
            shown.append(line)
        else:
            notes.append(line)
    visible = [l for l in shown if l.strip()]
    section = len(visible) == 1 and re.match(r"#\s", visible[0])
    return blocks(shown), blocks(notes), bool(section)


CSS = """
:root { --fg: #1a1a1a; --muted: #8a8a8a; --rule: #e4e4e4; --bg: #fff; --accent: #0a66d8; }
* { box-sizing: border-box; margin: 0; }
html, body { height: 100%; background: var(--bg); color: var(--fg); }
body { font: 400 16px/1.4 -apple-system, "SF Pro Text", "Helvetica Neue", system-ui, sans-serif; overflow: hidden; }
#stage { position: fixed; inset: 0; display: grid; place-items: center; }
.slide { position: absolute; width: 1600px; height: 900px; padding: 110px 140px; display: none;
  flex-direction: column; justify-content: center; gap: 34px; transform-origin: center; }
.slide.on { display: flex; }
.slide:not(.title):not(.section) { justify-content: flex-start; padding-top: 120px; }
.slide h1 { font-size: 92px; font-weight: 700; letter-spacing: -0.03em; line-height: 1.05; }
.slide h2 { font-size: 62px; font-weight: 700; letter-spacing: -0.025em; line-height: 1.1; margin-bottom: 14px; }
.slide p { font-size: 36px; line-height: 1.35; max-width: 1250px; }
.slide h2 ~ p { color: #333; }
.slide.section h1 { font-size: 120px; }
.slide.title p { color: var(--muted); font-size: 32px; }
.slide table { border-collapse: collapse; font-size: 29px; width: 100%; }
.slide th { text-align: left; font-weight: 600; color: #555; font-size: 26px; text-transform: uppercase;
  letter-spacing: 0.06em; padding: 0 28px 14px 0; border-bottom: 2px solid var(--fg); }
.slide td { padding: 16px 28px 16px 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
.slide code { font: 0.9em "SF Mono", Menlo, monospace; background: #f3f3f3; padding: 0 0.25em; border-radius: 4px; }
.slide img, .slide svg.fig { flex: 0 1 auto; min-height: 0; max-width: 100%; align-self: flex-start; border-radius: 10px; }
.slide img { object-fit: contain; object-position: left top; }
.slide svg.fig { width: 100%; height: auto; }
.slide strong { color: var(--accent); font-weight: 600; }
.notes { display: none; }
#notes { position: fixed; left: 0; right: 0; bottom: 0; max-height: 38vh; overflow: auto; background: #111; color: #eee;
  font-size: 20px; padding: 18px 28px; display: none; }
#notes p { margin-bottom: 10px; max-width: 70em; }
body.shownotes #notes { display: block; }
#count { position: fixed; right: 20px; bottom: 14px; color: var(--muted); font-size: 14px; font-variant-numeric: tabular-nums; }
body.shownotes #count { color: #888; z-index: 2; }
#stage { overflow: hidden; }
#next, #timer { display: none; }
body.presenter { background: #111; color: #eee; }
body.presenter #stage { inset: 24px auto auto 24px; width: 58vw; height: calc(58vw * 9 / 16); background: var(--bg);
  color: var(--fg); border-radius: 6px; }
body.presenter #notes { display: block; left: calc(58vw + 48px); right: 24px; top: 24px; bottom: 24px; max-height: none;
  font-size: 26px; line-height: 1.45; background: none; padding: 0; }
body.presenter #next { display: block; position: fixed; left: 24px; top: calc(58vw * 9 / 16 + 44px); width: 58vw;
  color: #999; font-size: 24px; }
body.presenter #next b { color: #eee; font-weight: 600; }
body.presenter #timer { display: block; position: fixed; left: 24px; bottom: 20px; font-size: 64px; font-weight: 300;
  font-variant-numeric: tabular-nums; cursor: pointer; }
@media print {
  @page { size: 1600px 900px; margin: 0; }
  body { overflow: visible; } #stage { position: static; display: block; } #count, #notes { display: none !important; }
  .slide { display: flex !important; position: relative; transform: none !important; page-break-after: always; }
}
"""

JS = r"""
const slides = [...document.querySelectorAll('.slide')];
const notes = document.getElementById('notes'), count = document.getElementById('count');
const stage = document.getElementById('stage'), next = document.getElementById('next'), timer = document.getElementById('timer');
const presenter = new URLSearchParams(location.search).has('presenter');
let peer = presenter ? window.opener : null;
if (presenter) document.body.classList.add('presenter');
let i = Math.max(0, Math.min(slides.length - 1, (parseInt(location.hash.slice(1)) || 1) - 1));
function fit() {
  const r = stage.getBoundingClientRect(), s = Math.min(r.width / 1600, r.height / 900);
  slides.forEach(el => el.style.transform = `scale(${s})`);
}
function show(n, fromPeer) {
  i = Math.max(0, Math.min(slides.length - 1, n));
  slides.forEach((el, k) => el.classList.toggle('on', k === i));
  notes.innerHTML = slides[i].querySelector('.notes').innerHTML || '<p>(no notes)</p>';
  count.textContent = `${i + 1} / ${slides.length}`;
  history.replaceState(null, '', location.search + '#' + (i + 1));
  if (presenter) {
    const h = slides[i + 1]?.querySelector('h1, h2');
    next.innerHTML = h ? 'Next: <b>' + h.innerHTML + '</b>' : 'Last slide';
  }
  if (!fromPeer && peer && !peer.closed) peer.postMessage({ slide: i }, '*');
}
addEventListener('message', e => {
  peer = e.source;
  if (typeof e.data?.slide === 'number') show(e.data.slide, true);
});
if (presenter) {
  let start = Date.now();
  const tick = () => {
    const s = Math.floor((Date.now() - start) / 1000);
    timer.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  };
  timer.addEventListener('click', e => { e.stopPropagation(); start = Date.now(); tick(); });
  setInterval(tick, 1000); tick();
}
addEventListener('keydown', e => {
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' '].includes(e.key)) show(i + 1);
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(e.key)) show(i - 1);
  else if (e.key === 'Home') show(0);
  else if (e.key === 'End') show(slides.length - 1);
  else if (e.key === 'n') document.body.classList.toggle('shownotes');
  else if (e.key === 'p' && !presenter)
    peer = open(location.href.split(/[?#]/)[0] + '?presenter#' + (i + 1), 'presenter', 'popup,width=1280,height=800');
  else if (e.key === 'f') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  else return;
  e.preventDefault();
});
let down = null, pending = null;
addEventListener('mousedown', e => down = [e.clientX, e.clientY]);
addEventListener('click', e => {
  clearTimeout(pending);
  const moved = down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4;
  if (e.detail > 1 || moved) return;
  const step = e.clientX > innerWidth / 3 ? 1 : -1;
  pending = setTimeout(() => { if (getSelection().isCollapsed) show(i + step); }, 250);
});
addEventListener('resize', fit);
fit(); show(i);
if (new URLSearchParams(location.search).has('check')) addEventListener('load', () => {
  const L = LIMITS, out = [], s = slides[0].getBoundingClientRect().width / 1600;
  const rgb = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 && (m.length < 4 || +m[3] > 0) ? m.slice(0, 3).map(Number) : null; };
  const lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const isSvg = el => el instanceof SVGElement;
  const behind = el => {  // the colour painted under a piece of text
    const cs = getComputedStyle(el);
    if (isSvg(el) && rgb(cs.stroke) && cs.paintOrder.includes('stroke')) return rgb(cs.stroke);
    const r = el.getBoundingClientRect();
    for (const e of document.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2)) {
      if (e === el || el.contains(e)) continue;
      const c = rgb(isSvg(e) ? (/^(text|tspan|g|svg)$/.test(e.tagName) ? '' : getComputedStyle(e).fill) : getComputedStyle(e).backgroundColor);
      if (c) return c;
    }
    return [255, 255, 255];
  };
  const quote = el => JSON.stringify(el.textContent.trim().replace(/\s+/g, ' ').slice(0, 40));
  slides.forEach((slide, k) => {
    show(k);
    const add = (level, msg) => out.push([k + 1, level, msg]);
    const box = slide.getBoundingClientRect();
    const els = [...slide.querySelectorAll('*')].filter(el => !el.closest('.notes, defs'));
    const over = els.map(el => [el, el.getBoundingClientRect()]).filter(([, r]) => r.width && r.height)
      .map(([el, r]) => [el, Math.max(box.left - r.left, r.right - box.right, box.top - r.top, r.bottom - box.bottom) / s])
      .sort((a, b) => b[1] - a[1])[0];
    if (over && over[1] > 1) add('fail', `<${over[0].tagName.toLowerCase()}> ${quote(over[0])} is ${Math.round(over[1])} px outside the slide`);
    let small = null;
    for (const el of els) {
      if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
      const cs = getComputedStyle(el);
      const px = parseFloat(cs.fontSize) * (isSvg(el) ? el.getScreenCTM().a / s : 1);
      if (!small || px < small[0]) small = [px, el];
      const fg = rgb(isSvg(el) ? cs.fill : cs.color);
      if (!fg) continue;
      const need = px >= 24 || (px >= 18.66 && +cs.fontWeight >= 700) ? 3 : 4.5, has = ratio(fg, behind(el));
      if (has < need) add('fail', `contrast ${has.toFixed(2)}:1, needs ${need}:1: ${quote(el)}`);
    }
    if (small && small[0] < L.minText - 0.5) add('warn', `smallest text is ${small[0].toFixed(0)} px, under ${L.minText}: ${quote(small[1])}`);
    const lines = el => Math.max(1, Math.round(el.getBoundingClientRect().height / s / parseFloat(getComputedStyle(el).lineHeight)));
    const title = slide.querySelector('h1, h2');
    if (title && lines(title) > L.maxTitleLines) add('warn', `title runs over ${lines(title)} lines`);
    const n = [...slide.querySelectorAll('p, li')].filter(el => !el.closest('.notes')).reduce((a, el) => a + lines(el), 0)
      + slide.querySelectorAll('tbody tr').length;
    if (n > L.maxLines) add('warn', `${n} lines, more than ${L.maxLines}`);
  });
  const pre = document.createElement('pre');
  pre.id = 'check'; pre.textContent = JSON.stringify(out);
  document.body.append(pre);
});
"""


def rendered(dst):
    """Problems found by rendering the deck in headless Chromium."""
    names = [os.environ.get("CHROMIUM"), "/Applications/Chromium.app/Contents/MacOS/Chromium",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "chromium", "google-chrome"]
    exe = next((n for n in names if n and (os.path.exists(n) or shutil.which(n))), None)
    if not exe:
        return [(0, "fail", "no Chromium or Chrome found for the rendered checks (set CHROMIUM, or pass --no-check)")]
    dom = subprocess.run([exe, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1600,900",
                          "--virtual-time-budget=3000", "--dump-dom", f"file://{os.path.abspath(dst)}?check"],
                         capture_output=True, text=True, timeout=120).stdout
    found = re.search(r'<pre id="check">(.*?)</pre>', dom, re.S)
    if not found:
        return [(0, "fail", "the rendered checks did not run")]
    return [tuple(row) for row in json.loads(html.unescape(found[1]))]


def main():
    args = [a for a in sys.argv[1:] if a != "--no-check"]
    src = args[0] if args else "slides.md"
    dst = args[1] if len(args) > 1 else re.sub(r"\.md$", ".html", src)
    global BASE, SLIDE
    BASE = os.path.dirname(os.path.abspath(src))
    text = open(src, encoding="utf-8").read()
    parts = re.split(r"^---\s*$", text, flags=re.M)
    title = re.search(r"^#\s+(.*)", text, re.M)
    out, titles = [], {}
    for k, part in enumerate(parts):
        SLIDE = k + 1
        shown, notes, section = slide(part)
        if heading := re.search(r"<h[12]>(.*?)</h[12]>", shown):
            if heading[1] in titles:
                PROBLEMS.append((SLIDE, "fail", f"same title as slide {titles[heading[1]]}"))
            titles.setdefault(heading[1], SLIDE)
        cls = "slide" + (" section" if section else "") + (" title" if k == 0 else "")
        out.append(f'<section class="{cls}">{shown}<div class="notes">{notes}</div></section>')
    limits = {"minText": MIN_TEXT_PX, "maxLines": MAX_LINES, "maxTitleLines": MAX_TITLE_LINES}
    js = JS.replace("LIMITS", json.dumps(limits))
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title[1].replace("<br>", " ") if title else "Slides")}</title><style>{CSS}</style></head>
<body><div id="stage">{''.join(out)}</div><div id="notes"></div><div id="count"></div><div id="next"></div><div id="timer"></div><script>{js}</script></body></html>
"""
    open(dst, "w", encoding="utf-8").write(page)
    print(f"{dst}: {len(parts)} slides")
    if "--no-check" not in sys.argv:
        PROBLEMS.extend(rendered(dst))
    for number, level, message in sorted(PROBLEMS):
        print(f"  {level.upper()} slide {number}: {message}")
    if any(level == "fail" for _, level, _ in PROBLEMS):
        sys.exit(1)


if __name__ == "__main__":
    main()
