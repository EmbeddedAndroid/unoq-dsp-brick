# SPDX-License-Identifier: Apache-2.0
"""What belongs to the release: one brick, and an app with three demos."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "src/embeddedandroid/dsp"
DEMOS = {"beat", "mixer", "play"}


class Release(unittest.TestCase):
    def test_three_demos(self):
        """The first page, the app and the pictures of the README name the same ones."""
        home = (APP / "page/home.html").read_text()
        self.assertEqual(set(re.findall(r'data-demo="?(\w+)', home)), DEMOS)
        names = re.search(r"^NAMES = \{(.*)\}", (APP / "studio.py").read_text(), re.M)[1]
        self.assertEqual(set(re.findall(r'"(\w+)": "', names)), DEMOS | {"home"})
        readme = (ROOT / "examples/studio/README.md").read_text()
        for name in re.findall(r'"\w+": "([^"]+)"', names)[1:]:
            self.assertIn(name, readme)
        self.assertIn("gives you three ways", readme)
        for name, said in (("README.md", "Three demos to try"), ("README.md", "All three demos"), ("examples/beat-the-board/README.md", "All three demos"), ("examples/decks/README.md", "All three demos")):
            self.assertIn(said, (ROOT / name).read_text(), name)
        drawn = {"beat.svg", "mixer.svg", "led.svg"}
        for path, head in ((ROOT / "README.md", "examples/studio/assets/"), (ROOT / "examples/studio/README.md", "assets/")):
            heads = set(re.findall(rf'<img src="{head}([^"/]+\.svg)"', path.read_text())) - {"sea.svg", "name.svg"}
            self.assertEqual(heads, drawn, path)

    def test_one_brick(self):
        self.assertEqual([p.parent.name for p in ROOT.rglob("brick_config.yaml")], ["dsp"])
        for path in ROOT.glob("examples/*/app.yaml"):
            with self.subTest(path.parent.name):
                self.assertLessEqual(set(re.findall(r"embeddedandroid:(\w+)", path.read_text())), {"dsp"})

    def test_every_picture_is_there(self):
        """App Lab shows an empty frame for one that is not."""
        texts, seen = [ROOT / "README.md", APP / "README.md", *ROOT.glob("docs/*.md"), *ROOT.glob("examples/*/README.md")], 0
        for path in texts:
            for name in re.findall(r'(?:src|srcset)="([^":]+)"|!\[[^]]*\]\(([^):]+)\)', path.read_text()):
                with self.subTest(str(path.relative_to(ROOT)), name="".join(name)):
                    self.assertTrue((path.parent / "".join(name)).is_file())
                    seen += 1
        self.assertGreater(seen, 25)


if __name__ == "__main__":
    unittest.main()
