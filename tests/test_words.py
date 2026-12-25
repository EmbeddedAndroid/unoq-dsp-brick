# SPDX-License-Identifier: Apache-2.0
"""What people read, on the page and around it: python3 -m unittest tests.test_words"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRICK = ROOT / "src/embeddedandroid/dsp"
PAGE = sorted((BRICK / "page/js").glob("*.js"))
READ = [BRICK / "README.md", BRICK / "brick_config.yaml", BRICK / "page/index.html", ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")),
        *sorted((ROOT / "examples").glob("*/README.md")), *sorted((ROOT / "examples").glob("*/app.yaml"))]
STRING = re.compile(r"'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`")


def sentences():
    """The texts in the scripts of the page: strings with a space in them that are no code."""
    for path in PAGE:
        if path.name == "code.js":  # nothing but regular expressions there
            continue
        text = re.sub(r"^\s*//.*$|(?<=[;{,)]) *//.*$", "", path.read_text(), flags=re.M)
        for m in STRING.finditer(text):
            said = m[1] or m[2] or ""
            if re.search(r"[a-z,.] [a-z]", said) and not re.search(r"[;<]|[{,(]\s*\w+: |= |\.\w+ [.#:]|^:|^[\w-]+( [\w-]+)*$", said):
                yield path.name, said


class Words(unittest.TestCase):
    def test_the_right_verb(self):
        """The LEDs of the board feel nothing. So nobody is told to touch anything, and a mouse does not tap."""
        texts = list(sentences())
        self.assertGreater(len(texts), 150)
        for name, said in texts:
            with self.subTest(name, said=said):
                self.assertNotRegex(said, r"(?i)\btouch")
                self.assertNotRegex(said, r"(?i)(?<!\{)\b(tap|taps|tapped|click|clicks)\b")  # {Tap} becomes the right one
        for path in READ + sorted((BRICK / "worlds").glob("*.c")):
            if path.name in ("API.md", "design.md"):  # about code
                continue
            with self.subTest(path.name):
                self.assertNotRegex(re.sub(r"finger\.\w+|data:\S+", "", path.read_text()), r"(?i)\btouch (it|the|a|them)\b|\btouches the\b")

    def test_no_restart_of_the_board(self):
        """Nothing that this brick says or writes asks for one to begin. It is only for the sound, when somebody is done."""
        for path in [*PAGE, *READ, *sorted(BRICK.glob("*.py")), *sorted((ROOT / "service").glob("*.py"))]:
            with self.subTest(path.name):
                text = re.sub(r"\s+", " ", path.read_text())
                for m in re.finditer(r"(?i)(restart|reboot|start)\w* (of )?(the|your|this) board", text):
                    around = text[max(0, m.start() - 60):m.end()]
                    self.assertRegex(around, r"(?i)the next (time|start)|time (that )?(you|the board)|after (each|every) start|until|never|start of the board|fresh start|has just|when|without|as if|sound (back|is off now)|bring back the headphone output|get (it|the sound|the headphone sound of the board) back|come back by itself", around)

    def test_the_screen_keeps_working(self):
        """Who reads that an output stops thinks of the picture. And nobody is told that the output comes back by itself."""
        asks = 0
        for path in [*PAGE, *READ, BRICK / "page/alone.html", *sorted((BRICK / "demos").rglob("words.js"))]:
            text = re.sub(r"\s+", " ", path.read_text())
            with self.subTest(path.name):
                if path.name != "monitor.md" and path.parent.name != "studio" and path != ROOT / "README.md":
                    self.assertNotRegex(text, r"(?i)USB-C|\(headphone")
                for m in re.finditer("If you allow this, ", text):
                    asks += 1
                    self.assertRegex(text[m.start():], r"^If you allow this, that output stops working until you restart the board\. Your screen and USB audio keep working\.")
        self.assertEqual(asks, 3)

    def test_one_word_for_one_thing(self):
        """The words of Arduino: LED, App, output. The old ones are not to come back."""
        for path in [*(ROOT / "examples").glob("*/README.md"), *(ROOT / "examples").glob("*/app.yaml"), ROOT / "README.md", BRICK / "README.md", ROOT / "package/TRY-IT.md"]:
            with self.subTest(path):
                self.assertNotRegex(path.read_text(), r"(?i)\blamps?\b|headphone sound|too much work|in the same network")
        for name, said in sentences():
            with self.subTest(name, said=said):
                self.assertNotRegex(said, r"(?i)\blamps?\b|headphone sound|too much work|in the same network")

    def test_the_readme_names_what_is_there(self):
        """A control in bold letters is called the same on the page."""
        pages = " ".join(p.read_text() for p in BRICK.rglob("*") if p.suffix in (".js", ".html") and "vendor" not in p.parts).lower()
        steps = re.search(r'Beat the Board</h2>.*?## More', (ROOT / "examples/studio/README.md").read_text(), re.S)[0]
        names = set(re.findall(r"<b>([A-Z][^<]+)</b>", steps)) - {"Try it", "What you will notice", "What next?"}
        self.assertGreater(len(names), 7)
        for name in names:
            with self.subTest(name):
                self.assertIn(name.replace("Mix into B", "Mix into ").lower(), pages)

    def test_the_name_of_the_app(self):
        """It stands in one place, so that it can change."""
        app = ROOT / "examples/studio/app.yaml"
        name = re.search(r"^name: (.*)", app.read_text())[1]
        for path in [*PAGE, *READ, *sorted(BRICK.glob("*.py")), *sorted((ROOT / "service").glob("*.py"))]:
            if path not in (app, app.parent / "README.md", ROOT / "README.md"):
                text = path.read_text().lower()
                if path.name == "app.yaml":  # an app may have it in its own name
                    text = re.sub(r"(?m)^name: .*", "", text)
                self.assertNotIn(name.lower(), text, path)

    def test_every_app_says_how_to_start(self):
        """Who opens an app in App Lab reads its README first. It has to say how to get to the page, and how to stop."""
        apps = sorted((ROOT / "examples").glob("*/README.md"))
        self.assertGreater(len(apps), 4)
        for path in apps:
            text, app = path.read_text(), (path.parent / "app.yaml").read_text()
            text = re.sub(r"</?b>", "**", re.sub(r"<h2[^>]*>(.*?)</h2>", r"## \1", text))
            part = re.search(r"^## How to use the example\n.*?(?=^## |\Z)", text, re.M | re.S)[0]
            wants = ["clicking the **Run** button", "two to three minutes", "Click **Stop** in App Lab", "Only one App can use the DSP at a time", "until you restart the board"]
            if "web_ui" in app:
                wants += ["opens automatically in your web browser", "http://localhost:7000", ".local:7000", "bottom left corner of App Lab"]
            else:
                wants += ["has no web interface"]
            main = (path.parent / "python/main.py").read_text()
            wants += ["to use the DSP"] if re.search(r"^(Play|Mixer|Alone|Studio)\(", main, re.M) else ["`ONBOARD_SOUND` to `off`"]  # nobody asks there
            for want in wants:
                with self.subTest(path.parent.name, want=want):
                    self.assertIn(want, part)

    def test_links_of_the_apps(self):
        """App Lab shows these READMEs on the board, where the rest of the repository is not."""
        for path in [*(ROOT / "examples").glob("*/README.md"), *(ROOT / "src/embeddedandroid").glob("*/README.md")]:
            links = re.findall(r"\]\(([^)]+)\)", path.read_text())
            with self.subTest(path):
                self.assertEqual([link for link in links if not re.match(r"https?://|#", link)], [])
                for link in links:
                    if "/unoq-dsp-brick/blob/main/" in link:
                        self.assertTrue((ROOT / link.split("/blob/main/")[1].split("#")[0]).exists(), link)

    def test_buttons_in_texts(self):
        """_id_ in a text is a button, and one that does something."""
        words = (BRICK / "page/js/words.js").read_text()
        labels = set(re.findall(r"(\w+): '", words[words.index("export const LABELS"):words.index("};")]))
        used = {m for _, said in sentences() for m in re.findall(r"(?<!\w)_([a-z]+)_(?!\w)", said)}
        self.assertGreater(len(used), 8)
        self.assertLessEqual(used, labels)
        scripts = "".join(p.read_text() for p in PAGE)
        does = set(re.findall(r"(\w+)(?=[:,}])", re.search(r"const DO = (\{.*?\});", scripts)[1])) | set("abc")  # teach() has the letters
        does |= {name for m in re.findall(r"labelled\(([^,]*),", scripts) for name in re.findall(r"'(\w+)'", m)}
        self.assertLessEqual(used, does)

    def test_app_lab_can_read_it(self):
        """A colon in a description, and App CLI does not know the brick any more: it looks for it on the internet, and the app does not start."""
        files = [*(ROOT / "src").rglob("*.yaml"), *(ROOT / "examples").glob("*/*.yaml")]
        self.assertGreater(len(files), 8)
        for path in files:
            for line in path.read_text().splitlines():
                m = re.match(r"\s*(?:- )?[\w-]+: ([^\"'|>\[{#&*].*)$", line)
                with self.subTest(path, line=line):
                    self.assertFalse(m and re.search(r": |:$| #", m[1]))

    def test_signs(self):
        """No dashes between words and no pictures instead of words."""
        for path in [*PAGE, *READ, *sorted((BRICK / "worlds").glob("*.c")), *sorted(BRICK.glob("*.py"))]:
            with self.subTest(path.name):
                text = path.read_text().replace("icon: \N{DRUM WITH DRUMSTICKS}", "")
                self.assertNotRegex(re.sub(r"icon: \S+", "", text), "[\u2013\u2014\u2190-\u2bff\U0001f000-\U0001ffff]")


if __name__ == "__main__":
    unittest.main()
