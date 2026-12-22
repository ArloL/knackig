#!/usr/bin/env python3
"""Render iA Presenter-style Markdown into one self-contained HTML deck.

    python3 build.py [slides.md] [slides.html] [--no-check]

`---` separates slides. Headings, tab-indented lines, tables, images and fenced code
are shown; other paragraphs are speaker notes. A slide holding only a `#` heading is a
section slide. `<br>` breaks a line. Keys: → ← space, n notes, d dark mode,
p presenter window (notes, next slide, timer; click the timer to reset),
f fullscreen, Home/End. A click goes forward (left third: back) unless it
selects text. Touch: swipe left and right, swipe up for the notes and down to
hide them; a touch screen also gets buttons for notes, dark mode and
fullscreen. Print gives one slide per page. Served over http, the page
reloads when the file changes and keeps its slide.

Dark mode follows the system at the start; the switch then holds for the tab.
It is never printed. The palette is the custom properties at the top of CSS.
An SVG figure follows it by taking its colours from there, with the light
value as fallback for the file on its own: style="fill: var(--fg, #1a1a1a)".
Text on an --fg, --accent or --line shape is --bg. A figure that uses none of
them, and every raster image, gets a white card in dark mode.

A figure takes the room the slide has left. After writing the deck, the build
renders every slide in headless Chromium and checks it. It fails on content
outside the slide, text contrast below WCAG (4.5:1, large text 3:1; both in
light and in dark mode), a figure that is missing or has no alt text, an
unclosed code fence and a title used twice. It warns on text under MIN_TEXT_PX,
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


FENCE = re.compile(r"\t?(```+|~~~+)")
ITEM = re.compile(r"\s*(?:[-*]|(\d{1,2})\.)\s+")


def inline(text):
    kept = []  # code and link targets, which emphasis must not touch

    def keep(markup):
        kept.append(markup)
        return f"\0{len(kept) - 1}\0"

    text = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{html.escape(m[1], quote=False)}</code>"), text)
    text = html.escape(text, quote=False).replace("&lt;br&gt;", "<br>")
    text = re.sub(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)", lambda m: keep(
        f'<a target="_blank" rel="noopener" href="{m[2].replace('"', "&quot;")}">') + m[1] + "</a>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"\0(\d+)\0", lambda m: kept[int(m[1])], text)


def table(rows):
    cells = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", re.sub(r"^\||(?<!\\)\|$", "", r.strip()))]
             for r in rows]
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
    if not os.path.isfile(path):
        PROBLEMS.append((SLIDE, "fail", f"figure {src} not found"))
        return ""
    if path.endswith(".svg"):  # inline, so its text is real text and can be measured
        svg = re.sub(r"<\?xml.*?\?>|<!DOCTYPE.*?>", "", open(path, encoding="utf-8").read(), flags=re.S).strip()
        svg = re.sub(r'\b(id="|url\(#|href="#)', lambda m: f"{m[1]}s{SLIDE}-", svg)
        end = svg.index(">")
        head = re.sub(r'\s(width|height)="[^"]*"', "", svg[:end])
        if "preserveAspectRatio" not in head:
            head += ' preserveAspectRatio="xMinYMin meet"'
        cls = "fig themed" if "var(--" in svg else "fig"  # takes its colours from the deck's palette
        return f'{head} class="{cls}" role="img" aria-label="{html.escape(alt)}"{svg[end:]}'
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
        elif m := FENCE.match(line):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith(m[1]):
                code.append(lines[i])
                i += 1
            if i == len(lines):
                PROBLEMS.append((SLIDE, "fail", "code fence is not closed"))
            out.append(f"<pre><code>{html.escape(chr(10).join(code), quote=False)}</code></pre>")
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
        elif m := ITEM.match(line):
            flush()
            number, items = m[1], []
            while i < len(lines) and lines[i].strip():
                if (m := ITEM.match(lines[i])) and bool(m[1]) == bool(number):
                    items.append(lines[i][m.end():].strip())
                elif not m and re.match(r"\s+(?!\||!\[)", lines[i]):  # an item that runs on
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            tag, start = ("ol", f' start="{number}"') if number else ("ul", "")
            out.append(f"<{tag}{start}>{''.join(f'<li>{inline(t)}</li>' for t in items)}</{tag}>")
            continue
        else:
            para.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)


def split(text):
    """The slides' sources, and the text without fenced code."""
    parts, prose, fence = [[]], [], None
    for line in text.splitlines():
        if fence:
            if line.removeprefix("\t").startswith(fence):
                fence = None
        elif m := FENCE.match(line):
            fence = m[1]
        elif re.fullmatch(r"---\s*", line):
            parts.append([])
            continue
        else:
            prose.append(line)
        parts[-1].append(line)
    return parts, "\n".join(prose)


def slide(lines):
    shown, notes, fence = [], [], None
    for line in lines:
        if fence:
            line = line.removeprefix(indent)
            shown.append(line)
            if line.startswith(fence):
                fence = None
        elif m := FENCE.match(line):
            fence, indent = m[1], "\t" if line.startswith("\t") else ""
            shown.append(line.removeprefix(indent))
        elif not line.strip():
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
:root { --fg: #1a1a1a; --bg: #fff; --accent: #0a66d8; --accent-deep: #08427b; --soft: #333; --line: #555;
  --dim: #707070; --dim-inv: #d0d0d0; --muted: #8a8a8a; --rule: #e4e4e4; --code: #f3f3f3; }
@media screen {
  html.dark { --fg: #ececec; --bg: #141414; --accent: #6aa9ff; --accent-deep: #98c0f8; --soft: #d0d0d0; --line: #a6a6a6;
    --dim: #9a9a9a; --dim-inv: #4a4a4a; --muted: #8f8f8f; --rule: #333; --code: #2a2a2a; }
  html.dark .slide img, html.dark .slide svg.fig:not(.themed) { background: #fff; box-shadow: 0 0 0 16px #fff; }
}
* { box-sizing: border-box; margin: 0; }
html, body { height: 100%; background: var(--bg); color: var(--fg); overscroll-behavior: none; }
body { font: 400 16px/1.4 -apple-system, "SF Pro Text", "Helvetica Neue", system-ui, sans-serif; overflow: hidden;
  touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
#stage { position: fixed; inset: 0; display: grid; place-items: center; }
.slide { position: absolute; width: 1600px; height: 900px; padding: 110px 140px; display: none;
  flex-direction: column; justify-content: center; gap: 34px; transform-origin: center; }
.slide.on { display: flex; }
.slide:not(.title):not(.section) { justify-content: flex-start; padding-top: 120px; }
.slide h1 { font-size: 92px; font-weight: 700; letter-spacing: -0.03em; line-height: 1.05; }
.slide h2 { font-size: 62px; font-weight: 700; letter-spacing: -0.025em; line-height: 1.1; margin-bottom: 14px; }
.slide p { font-size: 36px; line-height: 1.35; max-width: 1250px; }
.slide h3 { font-size: 42px; font-weight: 600; line-height: 1.2; }
.slide ul, .slide ol { font-size: 36px; line-height: 1.35; max-width: 1250px; padding-left: 1.2em; }
.slide li + li { margin-top: 14px; }
.slide a { color: var(--accent); }
.slide h2 ~ p { color: var(--soft); }
.slide.section h1 { font-size: 120px; }
.slide.title p { color: var(--muted); font-size: 32px; }
.slide table { border-collapse: collapse; font-size: 29px; width: 100%; }
.slide th { text-align: left; font-weight: 600; color: var(--line); font-size: 26px; text-transform: uppercase;
  letter-spacing: 0.06em; padding: 0 28px 14px 0; border-bottom: 2px solid var(--fg); }
.slide td { padding: 16px 28px 16px 0; border-bottom: 1px solid var(--rule); vertical-align: top; }
.slide code { font: 0.9em "SF Mono", Menlo, monospace; background: var(--code); padding: 0 0.25em; border-radius: 4px; }
.slide pre { font: 26px/1.45 "SF Mono", Menlo, monospace; tab-size: 4; background: var(--code); padding: 26px 32px;
  border-radius: 10px; align-self: flex-start; max-width: 100%; }
.slide pre code { display: block; width: max-content; font: inherit; background: none; padding: 0; }
.slide img, .slide svg.fig { flex: 0 1 auto; min-height: 0; max-width: 100%; align-self: flex-start; border-radius: 10px; }
.slide img { object-fit: contain; object-position: left top; }
.slide svg.fig { width: 100%; height: auto; }
.slide strong { color: var(--accent); font-weight: 600; }
.notes { display: none; }
#notes { position: fixed; left: 0; right: 0; bottom: 0; max-height: 38vh; overflow: auto; background: #111; color: #eee;
  font-size: 20px; padding: 18px 28px; display: none; border-top: 1px solid #333; }
#notes p, #notes ul, #notes ol { margin-bottom: 10px; max-width: 70em; }
#notes a { color: inherit; }
body.shownotes #notes { display: block; }
#count { position: fixed; right: 20px; bottom: 14px; color: var(--muted); font-size: 14px; font-variant-numeric: tabular-nums; }
body.shownotes #count { color: #888; z-index: 4; }
#stage { overflow: hidden; }
#next, #timer, #bar { display: none; }
#bar { position: fixed; left: 8px; bottom: 4px; z-index: 3; gap: 4px; }
#bar button { font: inherit; font-size: 14px; color: var(--muted); background: none; border: 0; min-width: 44px;
  min-height: 44px; padding: 0 10px; }
body.shownotes #bar { left: 0; right: 0; bottom: 0; padding: 0 8px 4px; background: #111; }
body.shownotes #bar button { color: #888; }
@media (pointer: coarse) {
  body:not(.presenter) #bar { display: flex; }
  #notes { padding-bottom: 52px; }
}
@media (orientation: portrait) {
  body:not(.presenter) #stage { align-items: start; }
  body:not(.presenter) .slide { transform-origin: top center; }
  body.shownotes:not(.presenter) #notes { top: calc(100vw * 9 / 16); max-height: none; }
}
body.presenter { background: #111; color: #eee; display: grid; gap: 16px 32px; padding: 24px 24px 40px;
  grid-template: "stage notes" auto "next notes" auto "timer notes" 1fr / minmax(0, 3fr) minmax(0, 2fr); }
body.presenter #stage { position: relative; inset: auto; grid-area: stage; aspect-ratio: 16 / 9; background: var(--bg);
  color: var(--fg); border-radius: 6px; outline: 1px solid #333; }
body.presenter #notes { display: block; position: static; grid-area: notes; min-height: 0; max-height: none;
  font-size: 24px; line-height: 1.45; background: none; padding: 0; border: 0; }
body.presenter #next { display: block; grid-area: next; color: #999; font-size: 22px; }
body.presenter #next b { color: #eee; font-weight: 600; }
body.presenter #timer { display: block; grid-area: timer; align-self: end; font-size: 64px; font-weight: 300;
  line-height: 1; font-variant-numeric: tabular-nums; cursor: pointer; }
@media (orientation: portrait), (max-width: 1000px) {
  body.presenter { gap: 12px 24px; grid-template: "stage stage" auto "next timer" auto "notes notes" 1fr / 1fr auto; }
  body.presenter #next { align-self: center; }
  body.presenter #timer { font-size: 40px; }
  body.presenter #notes { font-size: 22px; }
}
@media print {
  @page { size: 1600px 900px; margin: 0; }
  body { overflow: visible; } #stage { position: static; display: block; } #count, #notes, #bar { display: none !important; }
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
const root = document.documentElement, bar = document.getElementById('bar');
const system = matchMedia('(prefers-color-scheme: dark)');
const kept = k => { try { return sessionStorage.getItem(k); } catch { return null; } };
const keep = (k, v) => { try { sessionStorage.setItem(k, v); } catch {} };
function dark(on) {
  root.classList.toggle('dark', on);
  bar.querySelector('[data-do=dark]').textContent = on ? 'Light' : 'Dark';
}
function shownotes(on = !document.body.classList.contains('shownotes')) {
  document.body.classList.toggle('shownotes', on);
  keep('notes', on ? '1' : '');
}
const actions = {
  notes: () => shownotes(),
  dark: () => { dark(!root.classList.contains('dark')); keep('theme', root.classList.contains('dark') ? 'dark' : 'light'); },
  full: () => document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen(),
};
if (!root.requestFullscreen) bar.querySelector('[data-do=full]').remove();
dark(root.classList.contains('dark'));
system.addEventListener('change', e => { if (!kept('theme')) dark(e.matches); });
if (kept('notes')) shownotes(true);
bar.addEventListener('click', e => { e.stopPropagation(); actions[e.target.dataset.do]?.(); });
function fit() {
  const r = stage.getBoundingClientRect(), s = Math.min(r.width / 1600, r.height / 900);
  slides.forEach(el => el.style.transform = `scale(${s})`);
}
function show(n, fromPeer) {
  i = Math.max(0, Math.min(slides.length - 1, n));
  slides.forEach((el, k) => el.classList.toggle('on', k === i));
  notes.innerHTML = slides[i].querySelector('.notes').innerHTML || '<p>(no notes)</p>';
  notes.scrollTop = 0;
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
  setInterval(() => { tick(); if (peer && !peer.closed) peer.postMessage({}, '*'); }, 1000);  // a reloaded deck finds us again
  tick();
}
addEventListener('keydown', e => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;  // the browser's own shortcuts, such as print
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' '].includes(e.key)) show(i + 1);
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(e.key)) show(i - 1);
  else if (e.key === 'Home') show(0);
  else if (e.key === 'End') show(slides.length - 1);
  else if (e.key === 'n') actions.notes();
  else if (e.key === 'd') actions.dark();
  else if (e.key === 'p' && !presenter)
    peer = open(location.href.split(/[?#]/)[0] + '?presenter#' + (i + 1), 'presenter', 'popup,width=1280,height=800');
  else if (e.key === 'f') actions.full();
  else return;
  e.preventDefault();
});
let down = null, pending = null;
addEventListener('mousedown', e => down = [e.clientX, e.clientY]);
addEventListener('click', e => {
  clearTimeout(pending);
  if (e.target.closest('a')) return;
  const moved = down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4;
  if (e.detail > 1 || moved) return;
  const step = e.clientX > innerWidth / 3 ? 1 : -1;
  pending = setTimeout(() => { if (getSelection().isCollapsed) show(i + step); }, 250);
});
let touch = null;  // a swipe: sideways turns the slide, up shows the notes, down hides them
addEventListener('touchstart', e => {
  const one = e.touches.length === 1 && !e.target.closest('#notes, #bar') && (window.visualViewport?.scale ?? 1) < 1.01;
  touch = one ? [e.touches[0].clientX, e.touches[0].clientY] : null;
}, { passive: true });
addEventListener('touchend', e => {
  if (!touch) return;
  const dx = e.changedTouches[0].clientX - touch[0], dy = e.changedTouches[0].clientY - touch[1];
  touch = null;
  if (Math.abs(dx) > 40 && Math.abs(dx) > 1.5 * Math.abs(dy)) show(i + (dx < 0 ? 1 : -1));
  else if (Math.abs(dy) > 40 && Math.abs(dy) > 1.5 * Math.abs(dx)) shownotes(dy < 0);
}, { passive: true });
addEventListener('resize', fit);
fit(); show(i);
const checking = new URLSearchParams(location.search).has('check');
if (location.protocol.startsWith('http') && !checking) {  // served: reload when the file changes
  let seen = null;
  setInterval(async () => {
    try {
      const r = await fetch(location.pathname, { method: 'HEAD', cache: 'no-store' });
      if (!r.ok) return;
      const now = r.headers.get('last-modified') + ' ' + r.headers.get('content-length');
      if (seen && now !== seen) location.reload();
      seen = now;
    } catch {}
  }, 2000);
}
if (checking) addEventListener('load', () => {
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
      const card = !isSvg(e) || e.tagName === 'svg';  // a figure's root can carry a background
      const c = rgb(card ? getComputedStyle(e).backgroundColor : /^(text|tspan|g)$/.test(e.tagName) ? '' : getComputedStyle(e).fill);
      if (c) return c;
    }
    return [255, 255, 255];
  };
  const quote = el => JSON.stringify(el.textContent.trim().replace(/\s+/g, ' ').slice(0, 40));
  const was = root.classList.contains('dark');
  for (const mode of [false, true]) slides.forEach((slide, k) => {
    dark(mode);
    show(k);
    const add = (level, msg) => {  // only contrast differs in dark mode
      if (!mode) out.push([k + 1, level, msg]);
      else if (msg.startsWith('contrast')) out.push([k + 1, level, 'dark mode: ' + msg]);
    };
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
  dark(was);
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
    if len(args) > 2 or any(a.startswith("-") for a in args):
        sys.exit("usage: build.py [slides.md] [slides.html] [--no-check]")
    src = args[0] if args else "slides.md"
    dst = args[1] if len(args) > 1 else os.path.splitext(src)[0] + ".html"
    if os.path.realpath(src) == os.path.realpath(dst):
        sys.exit(f"{src} would be overwritten by its own deck")
    global BASE, SLIDE
    BASE = os.path.dirname(os.path.abspath(src))
    text = open(src, encoding="utf-8").read()
    parts, prose = split(text)
    title = re.search(r"^#\s+(.*)", prose, re.M)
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
<title>{html.escape(title[1].replace("<br>", " ") if title else "Slides")}</title><style>{CSS}</style>
<script>(function () {{
  var t = null; try {{ t = sessionStorage.getItem('theme'); }} catch (e) {{}}
  if (t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches) document.documentElement.classList.add('dark');
}})();</script></head>
<body><div id="stage">{''.join(out)}</div><div id="notes"></div><div id="count"></div><div id="next"></div><div id="timer"></div>
<div id="bar"><button data-do="notes">Notes</button><button data-do="dark">Dark</button><button data-do="full">Full screen</button></div><script>{js}</script></body></html>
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
