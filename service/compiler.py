# SPDX-License-Identifier: Apache-2.0
"""Turn C source into a DSP object, and compiler or crash output into plain words."""

import functools
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
SOURCE_MAX = 256 * 1024
FILE = "code.c"  # what clang sees. The name a user gave could be an option or a path, so it is only shown.
CC = os.environ.get("UNOQ_DSP_CC", "clang-19")
LD = "ld.lld-19"
HEXAGON = re.compile(r"hexagon_\w+\.h|\bQ6_\w+|__builtin_HEXAGON|\basm\b|__asm")
SHAPES = {
    "setup": "int setup(void)",
    "process": "int process(const void *in, int in_len, void *out, int out_max)",
    "frame": "int frame(void *out, int out_max, uint32_t ms)",
}
# The first match wins. Groups of the pattern fill the braces.
PLAIN = [
    (r"use of undeclared identifier '(.+?)'", "'{0}' is not known here. Check the spelling, or declare it first."),
    (r"call to undeclared (?:library )?function '(Q6_(?:[VWQv]|R_vextract_VR).*?)'|'(__builtin_HEXAGON_V6_.+?)' needs target feature",
     "This is an instruction of the vector unit HVX. The DSP of this board does not have one."),
    (r"call to undeclared (?:library )?function '(Q6_.+?)'",
     "'{0}' is not known here. The DSP's own instructions need #include <hexagon_protos.h> at the top. If you have it, check the spelling."),
    (r"call to undeclared (?:library )?function '(.+?)'",
     "There is no function '{0}' on the DSP. Check the spelling, or add the #include it needs: unoq_play.h, unoq_signal.h, unoq_dsp.h, math.h or string.h."),
    (r"expected ';'", "A ';' is missing here."),
    (r"expected '\)'", "A ')' is missing here."),
    (r"expected '}'", "A '}}' is missing: a block that was opened with '{{' is never closed."),
    (r"extraneous closing brace", "There is one '}}' too many."),
    (r"expected expression", "Something is missing or left over here."),
    (r"'(.+?)' file not found", "There is no '{0}' for the DSP. You can include unoq_play.h, unoq_signal.h, unoq_dsp.h, math.h, string.h and stdint.h."),
    (r"conflicting types for '(setup|process|frame)'", "'{0}' must be written exactly like this: {shape}"),
    (r"unknown type name '(.+?)'", "'{0}' is not a type. Check the spelling, or include unoq_dsp.h."),
    (r"redefinition of '(.+?)'", "There are two of '{0}'. Remove or rename one."),
    (r"division by zero is undefined", "This divides by zero."),
    (r"non-void function does not return a value", "This function ends without 'return'."),
]
# Two things side by side, and the second is no word of C: up left
BEFORE = re.compile(r"([\w.]*\w|\))\s*$")
# up = left is a new line, and something else is missing before it.
AFTER = re.compile(r"\s*(?!(?:auto|break|case|char|const|continue|default|do|double|else|enum|extern|float|for|goto|if|inline|int|long|register|return"
                   r"|short|signed|sizeof|static|struct|switch|typedef|union|unsigned|void|volatile|while|\w+_t)\b)([\w.]*\w)\b(?!\s*[-+*/]?=[^=])")
LINE = re.compile(r"^(.+?):(\d+):(\d+): (fatal error|error|warning): (.*)$")


class CompileError(ValueError):
    """The user's code does not compile. The text is meant for the user."""


def _plain(message):
    for pattern, text in PLAIN:
        m = re.search(pattern, message)
        if m:
            return text.format(*m.groups(), shape=SHAPES.get(m.groups()[0] if m.groups() else "", ""))
    return re.sub(r" \[-W[^]]*\]$", "", message)[:1].upper() + re.sub(r" \[-W[^]]*\]$", "", message)[1:] + "."


def _gap(line, col):
    """If a sign is missing between two words at this place."""
    before, after = BEFORE.search(line[: col - 1][-80:]), AFTER.match(line[col - 1 :])
    return before and after and f"A sign is missing between '{before[1]}' and '{after[1]}', like + or *."


def _lines(source):
    """What the user wrote. Lines that the brick puts in front of it end with #line 1."""
    return source.rpartition("#line 1\n")[2].splitlines()


def explain(output, source, name):
    """(errors, warnings): one readable block of text for each message of clang."""
    lines = _lines(source)
    blocks = {"error": [], "warning": []}
    for row in output.splitlines():
        m = LINE.match(row)
        if not m:
            continue
        file, line, col, kind, message = m[1], int(m[2]), int(m[3]), m[4], m[5]
        ours = file == FILE and line <= len(lines)
        if ours:  # clang counts bytes
            col = len(lines[line - 1].encode()[: col - 1].decode(errors="ignore")) + 1
        gap = ours and re.search(r"expected '[;)]'", message) and _gap(lines[line - 1], col)
        block = f"{name if file == FILE else Path(file).name}, line {line}: {gap or _plain(message)}"
        if ours:
            code = lines[line - 1].expandtabs(4)
            at = len(lines[line - 1][: col - 1].expandtabs(4))
            block += f"\n  {line:4} | {code}\n       | {' ' * at}^"
        blocks["warning" if kind == "warning" else "error"].append(block)
    return blocks["error"], blocks["warning"]


def fit_loader(obj):
    """The loader on the DSP wants all code, all constants and all variables in one piece each. clang mixes them: sort the sections."""
    from elftools.elf.elffile import ELFFile

    elf = ELFFile(io.BytesIO(obj))
    obj = bytearray(obj)
    table = elf.get_section_by_name(".symtab")
    for i, symbol in enumerate(table.iter_symbols()):
        # A weak symbol that nobody defines has the address 0.
        if symbol["st_shndx"] == "SHN_UNDEF" and symbol["st_info"]["bind"] == "STB_WEAK":
            struct.pack_into("<H", obj, table["sh_offset"] + i * table["sh_entsize"] + 14, 0xFFF1)  # st_shndx = SHN_ABS
    out = bytearray(obj[: elf["e_ehsize"]])
    size = elf["e_shentsize"]
    headers = bytearray(obj[elf["e_shoff"] :][: elf.num_sections() * size])
    for i, s in sorted(enumerate(elf.iter_sections()), key=lambda x: (x[1]["sh_flags"] & 7, str(x[1]["sh_type"]))):  # write, alloc, execute
        if s["sh_type"] != "SHT_NULL":
            out += bytes(-len(out) % max(s["sh_addralign"], 1))  # for .bss too: the loader reads its alignment from the offset
            struct.pack_into("<I", headers, i * size + 16, len(out))  # sh_offset
            if s["sh_type"] != "SHT_NOBITS":
                out += obj[s["sh_offset"] :][: s["sh_size"]]
    out += bytes(-len(out) % 4)
    struct.pack_into("<I", out, 32, len(out))  # e_shoff
    return bytes(out + headers)


def ready_file(source, linux):
    """Where the object of a program of the demos is, compiled when the container was built. The name is the hash of its whole text."""
    return HERE / "ready" / f"{hashlib.sha256(source.encode()).hexdigest()}{'-linux' if linux else ''}.o"


def make_ready(files):
    """For the Dockerfile: compile these files, with the compiler, the headers and the flags that are in the container."""
    (HERE / "ready").mkdir()
    for file in files:
        source = Path(file).read_text()
        for linux in (False, True):
            if linux and HEXAGON.search(source):
                continue
            obj, warnings = compile_c(source, linux=linux)
            if warnings:
                raise SystemExit(f"{file}: {warnings}")
            ready_file(source, linux).write_bytes(obj)


@functools.lru_cache(maxsize=32)  # undo, and going back to a program, take no time
def compile_c(source, name=FILE, linux=False):
    """Returns (object bytes, warnings). Raises CompileError with text for the user, where the file is called name.

    With linux it makes a library for the processors that run Linux, with the same settings.
    """
    if linux and HEXAGON.search(source):
        raise CompileError(f"{name} uses instructions that only the DSP has. Linux cannot run it.")
    if len(source.encode()) > SOURCE_MAX:
        raise CompileError(f"{name} is larger than {SOURCE_MAX // 1024} KB.")
    ready = ready_file(source, linux)
    if ready.exists():
        return ready.read_bytes(), []
    with tempfile.TemporaryDirectory(prefix="dsp") as d:
        os.chmod(d, 0o777)
        Path(d, FILE).write_text(source)
        limits = ["prlimit", f"--as={1 << 30}", f"--fsize={1 << 20}", "--cpu=20", "--core=0"]
        cmd = [CC, f"@{HERE}/cflags{'-linux' if linux else ''}", "-isystem", f"{HERE}/include", "-fno-caret-diagnostics", "-fno-color-diagnostics",
               "-c", FILE, "-o", "out.o"]
        # One thread: lld starts one for each core, and with many cores their stacks do not fit into --as.
        library = sorted(HERE.glob("include/linux/*.o" if linux else "include/*.o"))
        kind = ["-shared", "-Bsymbolic"] if linux else ["-r"]  # a variable may be called like something in the libraries of Linux
        link = [LD, "--threads=1", *kind, "-o", "all.o", "out.o", "--start-lib", *map(str, library), "--end-lib"]  # only what the code uses
        # User code reaches the compiler, not a shell: still no reason to run it as root.
        who = {"user": 65534, "group": 65534, "extra_groups": []} if os.getuid() == 0 else {}

        def tool(command):
            with tempfile.TemporaryFile() as messages:  # a file, so that --fsize limits them too
                try:
                    # Nothing comes through the pipe. But its end is noticed at once, and that of a process only after up to 50 ms.
                    r = subprocess.run(limits + command, cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=messages,
                                       timeout=30, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "TMPDIR": d}, **who)
                except subprocess.TimeoutExpired:
                    raise CompileError(f"{name} takes too long to compile.") from None
                messages.seek(0)
                return r.returncode, messages.read().decode(errors="replace")

        failed, output = tool(cmd)
        errors, warnings = explain(output, source, name)
        if failed:
            shown = errors[:3] or [f"{name} does not compile:\n{output.strip()[:1000]}"]
            if len(errors) > 3:
                shown.append(f"... and {len(errors) - 3} more. Fix the first one first.")
            raise CompileError("\n".join(shown))
        failed, output = tool(link)
        if failed:
            raise CompileError("\n".join(f"There are two of '{n}': your own and the one of the DSP library. Rename yours."
                                         for n in re.findall(r"duplicate symbol: (\w+)", output)) or f"{name} does not link:\n{output[:1000]}")
        obj = Path(d, "all.o").read_bytes()
        return obj if linux else fit_loader(obj), warnings


def line_at(obj, offset):
    """(file, line) of an offset into the code of an object, None if it is not known there. The line is 0 if the code belongs to several."""
    from elftools.elf.elffile import ELFFile

    if offset < 0:
        return None
    data = io.BytesIO(obj)
    elf = ELFFile(data)
    # The lines of each code section count from 0. On the DSP the sections lie as far apart as in the file,
    # and the loader rounds the start of the first one down to the largest alignment.
    code = [s for s in elf.iter_sections() if s["sh_type"] == "SHT_PROGBITS" and s["sh_flags"] & 6 == 6 and s["sh_size"]]
    if not code:
        return None
    start = min(s["sh_offset"] for s in code)
    start -= start % max(s["sh_addralign"] for s in code)
    symbols, lines, places = map(elf.get_section_by_name, (".symtab", ".debug_line", ".rela.debug_line"))
    for r in places.iter_relocations() if places else ():  # none if all functions are in assembler
        symbol = symbols.get_symbol(r["r_info_sym"])
        at = elf.get_section(symbol["st_shndx"])["sh_offset"] - start + symbol["st_value"] + r["r_addend"]
        struct.pack_into("<I", data.getbuffer(), lines["sh_offset"] + r["r_offset"], at)
    dwarf = elf.get_dwarf_info(relocate_dwarf_sections=False)
    for unit in dwarf.iter_CUs():
        program = dwarf.line_program_for_CU(unit)
        if program is None:
            continue
        files = program["file_entry"]
        previous = None
        for entry in program.get_entries():
            state = entry.state
            if state is None:
                continue
            if previous and previous.address <= offset < state.address:
                return (files[previous.file - 1].name.decode(), previous.line) if previous.file > 0 and previous.line > 0 else (None, 0)
            previous = None if state.end_sequence else state
    return None


CRASH = re.compile(r"crashed: reason=(\d+) address=0x([0-9a-f]+) code=(-?\d+) caller=(-?\d+)")


def explain_crash(text, obj, source, name):
    """Turn the crash report of the firmware into a sentence with the line of code."""
    m = CRASH.search(text)
    if not m:
        return text
    reason, address, code, caller = int(m[1]), int(m[2], 16), int(m[3]), int(m[4])
    # The return address points behind the call.
    where = line_at(obj, code) or line_at(obj, caller - 1)  # it can be in the library, that has no lines
    if reason == 2:
        why = "used more than its 32 KB of stack. Make big arrays static, and check for endless recursion."
    elif address < 4096:
        why = "used a pointer that points nowhere (NULL)."
    else:
        why = f"used memory at 0x{address:x}, which does not exist or is not aligned."
    if not where or not where[1]:
        return f"Your code {why}"
    file, line = where
    out = f"{name if file == FILE else file}, line {line}: your code {why}"
    lines = _lines(source)
    if file == FILE and 0 < line <= len(lines):
        out += f"\n  {line:4} | {lines[line - 1].expandtabs(4)}"
    return out


if __name__ == "__main__":
    make_ready(sys.argv[1:])
