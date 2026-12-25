#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The Arduino libraries that our examples with a sketch bring along, so that a start needs no library index.

libraries.py          compares them with what the newest platform of the UNO Q asks for. Ends with 1 if one is missing or too old
libraries.py refresh  takes the versions that this platform names from Arduino's index, without their examples and tests, into all examples
Both need an internet connection.
"""
import gzip
import hashlib
import io
import json
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
INDEX = "https://downloads.arduino.cc/"
NOT = "examples", "extras", "tests"


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def number(version):
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def newest(releases):
    return max((r for r in releases if re.fullmatch(r"[\d.]+", r["version"])), key=lambda r: number(r["version"]))


def wanted():
    platforms = [p for package in json.loads(get(INDEX + "packages/package_index.json"))["packages"] if package["name"] == "arduino" for p in package["platforms"]]
    return newest(p for p in platforms if p["architecture"] == "zephyr")


def ours():
    return [sketch.parent / "libraries" for sketch in sorted(EXAMPLES.glob("*/sketch"))]


def check(platform):
    bad = []
    for need in platform["libraryDependencies"]:
        for folder in ours():
            file = folder / need["name"] / "library.properties"
            have = re.search(r"^version=(\S+)", file.read_text(), re.M)[1] if file.is_file() else None
            if not have or number(have) < number(need["version"]):
                bad.append(f"{file.parent.relative_to(EXAMPLES)}: {have or 'missing'}, platform {platform['version']} asks for {need['version']}")
    return bad


def refresh(platform):
    index = json.loads(gzip.decompress(get(INDEX + "libraries/library_index.json.gz")))["libraries"]
    for need in platform["libraryDependencies"]:
        release = next(r for r in index if (r["name"], r["version"]) == (need["name"], need["version"]))
        data = get(release["url"])
        if release["checksum"] != "SHA-256:" + hashlib.sha256(data).hexdigest():
            sys.exit(f"{need['name']}: wrong checksum")
        for folder in ours():
            to = folder / need["name"]
            if to.is_dir():
                shutil.rmtree(to)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    parts = Path(info.filename).parts[1:]
                    if info.is_dir() or parts[0] in NOT or parts[0].startswith(".") or ".." in parts:
                        continue
                    (to / Path(*parts)).parent.mkdir(parents=True, exist_ok=True)
                    (to / Path(*parts)).write_bytes(z.read(info))
        print(need["name"], release["version"])


if __name__ == "__main__":
    asked = wanted()
    if sys.argv[1:] == ["refresh"]:
        refresh(asked)
    if wrong := check(asked):
        sys.exit("\n".join(["Libraries of the examples are too old. Run: python3 package/libraries.py refresh", *wrong]))
    print(f"The libraries of {len(ours())} examples are new enough for platform {asked['version']}.")
