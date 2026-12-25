# SPDX-License-Identifier: Apache-2.0
"""Every part of the service image comes with its licence and its version. Run it in the service image."""
import os
import re
import subprocess
import unittest
from pathlib import Path

DOC = Path("/usr/share/doc")
OURS = Path("/opt/unoq-dsp/licenses")


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


@unittest.skipUnless(OURS.parent.is_dir(), "needs the service image")
class Licenses(unittest.TestCase):
    def test_debian_packages(self):
        packages = [line.split() for line in run("dpkg-query", "-W", "-f", "${Package} ${source:Package}\n").splitlines()]
        self.assertGreater(len(packages), 50)
        covered = {source for name, source in packages if (DOC / name / "copyright").is_file()}
        self.assertEqual([name for name, source in packages if source not in covered], [])

    def test_compiler(self):
        """clang, the linker and their libraries are copied, dpkg does not know them."""
        copied = [line.split() for line in (OURS / "compiler.txt").read_text().splitlines()]
        files = {file for _, file in copied}
        out = run("ldd", "/usr/lib/llvm-19/bin/clang", "/usr/lib/llvm-19/bin/lld")
        self.assertNotIn("not found", out)
        libraries = {re.sub("^/lib/", "/usr/lib/", os.path.normpath(path)) for path in re.findall(r"=> (/\S+)", out)}
        self.assertGreater(len(libraries), 10)
        for path in libraries - files:
            run("dpkg", "-S", str(Path(path).resolve()))
        self.assertEqual([f for f in files if not Path(f).exists()], [])
        packages = {package for package, _ in copied}
        self.assertEqual({f.name for f in (OURS / "compiler").iterdir()}, packages)
        self.assertEqual([p for p in packages if "opyright" not in (OURS / "compiler" / p).read_text(errors="replace")], [])

    def test_versions(self):
        """Without the exact version nobody finds the source code."""
        lines = (OURS / "packages.txt").read_text().splitlines()
        self.assertEqual([line for line in lines if len(line.split()) != 4], [])
        installed = run("dpkg-query", "-W", "-f", "${Package} ${Version} ${source:Package} ${source:Version}\n").splitlines()
        self.assertEqual(set(installed) - set(lines), set())
        copied = {line.split()[0] for line in (OURS / "compiler.txt").read_text().splitlines()}
        self.assertEqual(copied - {line.split()[0] for line in lines}, set())
        names = [line.split()[0] for line in lines]
        self.assertEqual(len(names), len(set(names)), "two versions of one package")

    def test_index(self):
        """README names each file, and each file is there."""
        index = set(re.findall(r"^[\w.-]+$", (OURS / "README").read_text(), re.M))
        self.assertGreater(len(index), 6)
        self.assertEqual({f.name for f in OURS.iterdir() if f.is_file()} - {"README"}, index)
        self.assertEqual([f for f in index if not (OURS / f).read_text().strip()], [])


if __name__ == "__main__":
    unittest.main()
