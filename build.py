#!/usr/bin/env python3
"""Render iA Presenter-style Markdown into one self-contained HTML deck.

    python3 build.py [slides.md] [slides.html]

`---` separates slides. Headings, tab-indented lines and tables and images are shown;
other paragraphs are speaker notes. A slide holding only a `#` heading is a
section slide. `<br>` breaks a line. Keys: → ← space, n notes, p presenter
window (notes, next slide, timer; click the timer to reset), f fullscreen,
Home/End. A click goes forward (left third: back) unless it selects text.
Print gives one slide per page.
"""
import base64
import html
import mimetypes
import os
import re
import sys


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
.slide th { text-align: left; font-weight: 600; color: var(--muted); font-size: 22px; text-transform: uppercase;
  letter-spacing: 0.06em; padding: 0 28px 14px 0; border-bottom: 2px solid var(--fg); }
.slide td { padding: 16px 28px 16px 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
.slide code { font: 0.9em "SF Mono", Menlo, monospace; background: #f3f3f3; padding: 0 0.25em; border-radius: 4px; }
.slide img { max-width: 100%; max-height: 430px; align-self: flex-start; border-radius: 10px; }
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

JS = """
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
"""


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "slides.md"
    dst = sys.argv[2] if len(sys.argv) > 2 else re.sub(r"\.md$", ".html", src)
    global BASE
    BASE = os.path.dirname(os.path.abspath(src))
    text = open(src, encoding="utf-8").read()
    parts = re.split(r"^---\s*$", text, flags=re.M)
    title = re.search(r"^#\s+(.*)", text, re.M)
    out = []
    for k, part in enumerate(parts):
        shown, notes, section = slide(part)
        cls = "slide" + (" section" if section else "") + (" title" if k == 0 else "")
        out.append(f'<section class="{cls}">{shown}<div class="notes">{notes}</div></section>')
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title[1].replace("<br>", " ") if title else "Slides")}</title><style>{CSS}</style></head>
<body><div id="stage">{''.join(out)}</div><div id="notes"></div><div id="count"></div><div id="next"></div><div id="timer"></div><script>{JS}</script></body></html>
"""
    open(dst, "w", encoding="utf-8").write(page)
    print(f"{dst}: {len(parts)} slides")


if __name__ == "__main__":
    main()
