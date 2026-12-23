# knackig

Renders Markdown into one self-contained HTML slide deck, then checks every slide in headless Chromium.

```bash
uvx --from git+https://github.com/ArloL/knackig knackig slides.md slides.html
```

Or run `build.py` from a clone with Python 3.12. The checks need Chromium or Chrome (`CHROMIUM` sets its path, `--no-check` skips them).

[`example.md`](example.md) shows the syntax; the docstring of [`build.py`](build.py) has the keys, dark mode for figures and what the checks cover. After a change, run the tests: `uv run -m unittest`.

The HTML contains the speaker notes. To hand out slides, print it to PDF.
