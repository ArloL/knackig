import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def run(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "build.py"), *args], capture_output=True, text=True)


class Build(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def build(self, markdown, *args):
        """The finished process, and the slides' HTML."""
        done = run(self.write("deck.md", markdown), *args)
        with open(os.path.join(self.dir, "deck.html"), encoding="utf-8") as f:
            return done, f.read().partition('<div id="stage">')[2].partition('<div id="notes">')[0]

    def slides(self, markdown):
        done, page = self.build(markdown, "--no-check")
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        return page


class Markdown(Build):
    def test_only_indented_text_is_shown(self):
        self.assertIn('<h2>T</h2>\n<p>shown</p><div class="notes"><p>spoken</p></div>',
                      self.slides("## T\n\n\tshown\n\nspoken\n"))

    def test_only_a_lone_h1_is_a_section(self):
        page = self.slides("# A\n\n---\n\n# B\n\nspoken\n\n---\n\n# C\n\n\tshown\n")
        self.assertIn('<section class="slide section"><h1>B</h1>', page)
        self.assertIn('<section class="slide"><h1>C</h1>', page)

    def test_fenced_code_is_literal(self):
        page = self.slides("## T\n\n```\n# a < b\n---\n**c**\n```\n")
        self.assertIn("<pre><code># a &lt; b\n---\n**c**</code></pre>", page)
        self.assertEqual(page.count("<section"), 1)

    def test_inline_markup(self):
        self.assertIn('<strong>b</strong> <em>i</em> <code>**x** &lt;</code> 2 * 3 * 4 &lt;i&gt; '
                      '<a target="_blank" rel="noopener" href="https://e.org/*a*">l</a>',
                      self.slides("\t**b** *i* `**x** <` 2 * 3 * 4 <i> [l](https://e.org/*a*)\n"))

    def test_lists(self):
        page = self.slides("\t- a\n\t  runs on\n\t- b\n\n\t3. c\n\t4. d\n")
        self.assertIn("<ul><li>a runs on</li><li>b</li></ul>", page)
        self.assertIn('<ol start="3"><li>c</li><li>d</li></ol>', page)

    def test_table(self):
        self.assertIn("<thead><tr><th>a</th><th>b</th></tr></thead><tbody><tr><td>1|2</td><td>3</td></tr></tbody>",
                      self.slides("| a | b |\n|---|:-:|\n| 1\\|2 | 3 |\n"))

    def test_svg_ids_are_unique_per_slide(self):
        self.write("f.svg", '<svg viewBox="0 0 9 9"><g id="a"/><use href="#a"/></svg>')
        page = self.slides("![x](f.svg)\n\n---\n\n![x](f.svg)\n")
        for k in 1, 2:
            self.assertIn(f'<g id="s{k}-a"/><use href="#s{k}-a"/>', page)


class SourceChecks(Build):
    def test_problems_fail_the_build(self):
        self.write("f.svg", "<svg></svg>")
        for markdown, message in [
            ("![x](gone.svg)\n", "FAIL slide 1: figure gone.svg not found"),
            ("![](f.svg)\n", "FAIL slide 1: figure f.svg has no alt text"),
            ("```\nopen\n", "FAIL slide 1: code fence is not closed"),
            ("## A\n\n---\n\n## A\n", "FAIL slide 2: same title as slide 1"),
        ]:
            with self.subTest(message):
                done, _ = self.build(markdown, "--no-check")
                self.assertEqual(done.returncode, 1)
                self.assertIn(message, done.stdout)

    def test_source_is_never_overwritten(self):
        path = self.write("deck.html", "# A\n")
        self.assertNotEqual(run(path, "--no-check").returncode, 0)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "# A\n")


class RenderedChecks(Build):
    """These need Chromium or Chrome."""

    def test_example_has_no_problems(self):
        dst = os.path.join(self.dir, "example.html")
        done = run(os.path.join(HERE, "example.md"), dst)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"{dst}: 7 slides\n", ""))

    def test_content_outside_the_slide_fails(self):
        done, _ = self.build("## A\n\n" + "\tline\n\n" * 40)
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"FAIL slide 1: .* px outside the slide")

    def test_low_contrast_fails(self):
        self.write("f.svg", '<svg viewBox="0 0 160 90"><text y="50" font-size="20" fill="#ddd">pale</text></svg>')
        done, _ = self.build("![x](f.svg)\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAIL slide 1: contrast 1.", done.stdout)

    def test_low_contrast_in_dark_mode_only_fails(self):
        self.write("f.svg", '<svg viewBox="0 0 160 90"><path d="M0 0h9" style="stroke: var(--fg, #000)"/>'
                            '<text y="50" font-size="20" fill="#1a1a1a">dark</text></svg>')
        done, _ = self.build("![x](f.svg)\n")
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAIL slide 1: dark mode: contrast 1.", done.stdout)
        self.assertNotIn("slide 1: contrast", done.stdout)

    def test_too_many_lines_only_warn(self):
        done, _ = self.build("## A\n\n" + "\t- line\n" * 7)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("WARN slide 1: 7 lines, more than 6", done.stdout)


if __name__ == "__main__":
    unittest.main()
