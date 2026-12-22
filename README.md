# knackig

Renders Markdown into one self-contained HTML slide deck, then checks every slide in headless Chromium.

```bash
python3 build.py slides.md slides.html
```

Needs Python 3.12 and, for the checks, Chromium or Chrome (`CHROMIUM` sets its path, `--no-check` skips them).

[`example.md`](example.md) shows the syntax; the docstring of [`build.py`](build.py) has the keys, dark mode for figures and what the checks cover. After a change, `python3 build.py example.md` must report no problems.

The HTML contains the speaker notes. To hand out slides, print it to PDF.
