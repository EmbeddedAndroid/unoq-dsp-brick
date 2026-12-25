# SPDX-License-Identifier: Apache-2.0
"""What a user sees for typical mistakes. Needs clang with a Hexagon target: run it in the service image."""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).parent.parent
sys.path.insert(0, "/opt/unoq-dsp" if Path("/opt/unoq-dsp").is_dir() else str(ROOT / "service"))  # never both: the image has to be complete
import compiler

if compiler.HERE == ROOT / "service":  # a checkout: the image has the headers next to compiler.py
    tree = tempfile.TemporaryDirectory()
    os.chmod(tree.name, 0o755)
    Path(tree.name, "cflags").symlink_to(ROOT / "service/cflags")
    include = shutil.copytree(ROOT / "fw/app/include/mod", Path(tree.name, "include"))
    subprocess.run(f"{compiler.CC} @../cflags -g0 -isystem . -c *.c", shell=True, cwd=include, check=True)
    compiler.HERE = Path(tree.name)

OK = "#include <unoq_dsp.h>\n#include <math.h>\nint process(const void *in, int n, void *out, int max)\n{\n%s\n}\n"


class Compile(unittest.TestCase):
    def fails(self, source, *texts):
        with self.assertRaises(compiler.CompileError) as e:
            compiler.compile_c(source, "pattern.c")
        for t in texts:
            self.assertIn(t, str(e.exception))
        self.assertNotIn("/tmp", str(e.exception))
        return str(e.exception)

    def test_good(self):
        obj, warnings = compiler.compile_c(OK % "\treturn n;", "pattern.c")
        self.assertEqual(obj[:4], b"\x7fELF")
        self.assertEqual(warnings, [])

    def test_no_got(self):
        obj, _ = compiler.compile_c(OK % "\tstatic float (*volatile f)(float) = sinf;\n\treturn (int)f(1);", "p.c")
        self.assertNotIn(b"_GLOBAL_OFFSET_TABLE_", obj)

    def test_one_piece_of_each_kind(self):
        # The loader refuses this with -8 in the order that clang writes it.
        from elftools.elf.elffile import ELFFile

        obj, _ = compiler.compile_c((ROOT / "tests/hardware/mods/pieces.c").read_text(), "p.c")
        pieces = {}
        for s in ELFFile(io.BytesIO(obj)).iter_sections():
            if s["sh_flags"] & 2 and s["sh_type"] != "SHT_NOBITS" and s["sh_size"]:
                begin, end = pieces.get(s["sh_flags"] & 7, (len(obj), 0))
                pieces[s["sh_flags"] & 7] = min(begin, s["sh_offset"]), max(end, s["sh_offset"] + s["sh_size"])
        self.assertEqual(len(pieces), 3)
        order = sorted(pieces.values())
        for (_, end), (begin, _) in zip(order, order[1:]):
            self.assertLessEqual(end, begin)

    def test_fits_the_loader(self):
        """The loader wants the read-only parts in one piece, zeroed memory aligned, and an address for every symbol."""
        from elftools.elf.elffile import ELFFile

        for size in range(1, 9):
            obj, _ = compiler.compile_c('#include <unoq_dsp.h>\nDSP_PARAM(size, 3, 0, 9);\nstatic double big[4];\n__attribute__((weak)) int light(void), sound(void);\n'
                                        '__attribute__((weak)) int sound(void) { return 1; }\nint process(const void *in, int n, void *out, int max)\n'
                                        f'{{ dsp_log("{"x" * size}"); big[1] = n; return big[2] + size + sound() + (light ? light() : 0); }}\n')
            elf = ELFFile(io.BytesIO(obj))
            parts = {}
            for s in elf.iter_sections():
                if s["sh_flags"] & 2 and s["sh_type"] == "SHT_PROGBITS" and s["sh_size"]:
                    parts.setdefault(s["sh_flags"] & 7, []).append((s["sh_offset"], s["sh_offset"] + s["sh_size"]))
                if s["sh_flags"] & 2:
                    self.assertEqual(s["sh_offset"] % max(s["sh_addralign"], 1), 0, s.name)
            spans = sorted((min(a for a, _ in p), max(b for _, b in p)) for p in parts.values())
            self.assertEqual(len(spans), 3)  # code, read-only, variables
            for (_, end), (start, _) in zip(spans, spans[1:]):
                self.assertLessEqual(end, start)
            weak = {s.name: s["st_shndx"] for s in elf.get_section_by_name(".symtab").iter_symbols() if s["st_info"]["bind"] == "STB_WEAK"}
            self.assertEqual(weak["light"], "SHN_ABS")
            self.assertIsInstance(weak["sound"], int)

    def test_library(self):
        """Only the parts that a program uses."""
        plain, _ = compiler.compile_c(OK % "\treturn n;")
        self.assertNotIn(b"sig_fft", plain)
        used, _ = compiler.compile_c("#include <unoq_signal.h>\n" + OK % "\t*(float *)out = sig_mean(in, n / 4);\n\treturn 4;")
        self.assertIn(b"sig_fft", used)
        self.assertNotIn(b"play_frame", used)

    def test_name_of_the_library(self):
        self.fails("#include <unoq_play.h>\nfloat bar(float x) { return x; }\nfloat light(float x, float y, float t) { return bar(x); }\n",
                   "There are two of 'bar': your own and the one of the DSP library. Rename yours.")

    def test_instructions(self):
        compiler.compile_c("#include <hexagon_protos.h>\n" + OK % "\treturn Q6_R_popcount_P(n);")

    def test_docs(self):
        """What people copy from the documentation compiles. A piece without a function gets one around it."""
        pieces = [c for f in ("README.md", "docs/API.md", "src/embeddedandroid/dsp/README.md")
                  for c in re.findall(r"```c\n(.*?)```", (ROOT / f).read_text(), re.S)]
        self.assertGreater(len(pieces), 7)
        for c in pieces:
            if not re.search(r"^\w.*\).*\n\{|^int \w+\(void\);", c, re.M):
                head = "".join(re.findall(r"#include.*\n", c))
                c = (f"#include <unoq_dsp.h>\n#include <hexagon_protos.h>\n{head}static int32_t w[256] __attribute__((aligned(1024))), v[256];\n"
                     "int process(const void *in, int n, void *out, int max)\n{\n\tint16_t *a = out, *b = a;\n\t{\n"
                     f"{c.replace(head, '') if head else c}\t}}\n\treturn v[0] + w[0] + a[0] + b[0];\n}}\n")
            with self.subTest(c):
                self.assertEqual([w for w in compiler.compile_c(c, "docs.c")[1] if "Unused variable" not in w], [])

    def test_unknown_name(self):
        text = self.fails(OK % "\treturn zoom;", "pattern.c, line 5: 'zoom' is not known here")
        self.assertIn("   5 |     return zoom;\n       |            ^", text)

    def test_unknown_function(self):
        self.fails(OK % '\tprintf("x");\n\treturn 0;', "line 5: There is no function 'printf' on the DSP. Check the spelling, or add the #include it needs: unoq_play.h")

    def test_instruction_without_its_header(self):
        self.fails(OK % "\treturn Q6_R_popcount_P(n);", "line 5", "#include <hexagon_protos.h>")
        self.fails("#include <hexagon_protos.h>\n" + OK % "\treturn Q6_R_popcnt_P(n);", "'Q6_R_popcnt_P' is not known", "spelling")
        self.fails("#include <hexagon_protos.h>\n" + OK % "\tQ6_vmem_QRIV(0, out, n);\n\treturn 0;", "HVX")
        self.fails("#include <hexagon_protos.h>\n" + OK % "\tint v = 0;\n\tQ6_V_vsplat_R(v);\n\treturn 0;", "HVX")
        self.fails("#include <hexagon_protos.h>\n" + OK % "\treturn __builtin_HEXAGON_V6_lvsplatw(n)[0];", "HVX")

    def test_missing_semicolon(self):
        self.fails(OK % "\tint a = 1\n\treturn a;", "line 5: A ';' is missing here.")
        self.fails(OK % "\tint a = 1 return a;", "line 5: A ';' is missing here.")
        self.fails(OK % "\tint a = 1, b = a a;\n\treturn b;", "line 5: A sign is missing between 'a' and 'a', like + or *.")
        self.fails(OK % "\tint a = 1;\n\treturn (a + 2) 3;", "line 6: A sign is missing between ')' and '3', like + or *.")
        self.fails(OK % "\tint a = 1;\n\treturn abs(a 2.5f);", "line 6: A sign is missing between 'a' and '2.5f', like + or *.")
        self.fails(OK % "\tint a = 1, b = 2;\n\ta = a + b b = 2;\n\treturn b;", "line 6: A ';' is missing here.")
        self.fails(OK % "\tint a = 1 uint32_t b = 2;\n\treturn b;", "line 5: A ';' is missing here.")
        self.fails(OK % "\tswitch (in_len) { case 0: return 1 case 1: return 2; }\n\treturn 3;", "line 5: A ';' is missing here.")
        self.fails(OK % "\tint a = 1;\n\tif (a == 3 a = 4;\n\treturn a;", "line 6: A ')' is missing here.")

    def test_letters_of_other_languages(self):
        """clang counts bytes."""
        text = self.fails(OK % '\tdsp_log("gr\u00f6\u00dfer") return 0;', "line 5: A ';' is missing here.")
        code, mark = text.splitlines()[-2:]
        self.assertEqual(code[:mark.index("^")].rstrip()[-1], ")")

    def test_missing_brace(self):
        self.fails("int process(void)\n{\n\treturn 0;\n", "A '}' is missing")

    def test_missing_header(self):
        self.fails("#include <stdio.h>\n", "line 1: There is no 'stdio.h' for the DSP")

    def test_wrong_shape(self):
        self.fails("#include <unoq_dsp.h>\nvoid frame(void) {}\n",
                   "'frame' must be written exactly like this: int frame(void *out, int out_max, uint32_t ms)")

    def test_other_message_passes_through(self):
        self.fails(OK % "\tbreak;", "line 5: 'break' statement not in loop or switch statement.")

    def test_many_errors(self):
        self.fails(OK % "\ta; b; c; d; e;", "... and 2 more. Fix the first one first.")

    def test_too_big(self):
        self.fails("/" * (compiler.SOURCE_MAX + 1), "larger than 256 KB")

    def test_cannot_read_root_files(self):
        self.fails('#include "/etc/shadow"\n', "pattern.c, line 1: ")

    def test_bomb(self):
        s = "#define A x x x x x x x x\n" + "".join(f"#define {chr(66 + i)} {' '.join([chr(65 + i)] * 8)}\n" for i in range(12)) + "M\n"
        began = time.monotonic()
        self.fails(s)
        self.assertLess(time.monotonic() - began, 25)  # a limit of ours, not the timeout

    def test_too_many_messages(self):
        # Warnings: clang stops by itself after 20 errors.
        s = "#define W(x) int f##x(void) { int a; return 0; }\n" + "".join(f"W({i})\n" for i in range(20000))
        with self.assertRaises(compiler.CompileError) as e:
            compiler.compile_c(s, "pattern.c")
        self.assertLess(len(str(e.exception)), 3000)

    def test_warning(self):
        _, warnings = compiler.compile_c(OK % "\tint unused;\n\treturn 0;", "pattern.c")
        self.assertEqual(len(warnings), 1)
        self.assertIn("line 5: Unused variable 'unused'.", warnings[0])


class Ready(unittest.TestCase):
    """The programs of the demos are compiled when the container is built."""

    def test_same_as_compiled_here(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, 0o755)
            for name in ("cflags", "cflags-linux", "include"):
                if Path(compiler.HERE, name).exists():
                    Path(d, name).symlink_to(Path(compiler.HERE, name).resolve())
            file, code = Path(d, "x.c"), OK % "\treturn n;"
            file.write_text(code)
            compiler.compile_c.cache_clear()
            here, _ = compiler.compile_c(code)
            with mock.patch.object(compiler, "HERE", Path(d)), mock.patch.object(compiler, "HEXAGON", re.compile("")):  # this checkout has nothing for Linux
                compiler.make_ready([file])
                self.assertEqual(len(list(Path(d, "ready").iterdir())), 1)
                compiler.compile_c.cache_clear()
                with mock.patch.object(compiler.subprocess, "run", side_effect=AssertionError("it is compiled again")):
                    ready, warnings = compiler.compile_c(code)
                self.assertEqual((len(ready), warnings), (len(here), []))
                with self.assertRaises(compiler.CompileError):  # one other letter
                    compiler.compile_c(code.replace("return n;", "return m;"))
            compiler.compile_c.cache_clear()

    @unittest.skipUnless(compiler.HERE == Path("/opt/unoq-dsp"), "needs the image")
    def test_the_demos_are_there(self):
        for file in (*ROOT.glob("src/embeddedandroid/dsp/demos/*.c"), *ROOT.glob("src/embeddedandroid/dsp/demos/decks/*.c"), *ROOT.glob("src/embeddedandroid/dsp/worlds/*.c")):
            with self.subTest(file.name):
                self.assertTrue(compiler.ready_file(file.read_text(), False).exists())


class Gap(unittest.TestCase):
    def test_two_words(self):
        self.assertEqual(compiler._gap("up left", 3), "A sign is missing between 'up' and 'left', like + or *.")

    def test_a_very_long_word(self):
        """It took 38 s, and nobody else got an answer meanwhile."""
        began = time.monotonic()
        self.assertIsNone(compiler._gap("a" * 64000 + "\" left", 64002))
        self.assertLess(time.monotonic() - began, 0.5)


class Crash(unittest.TestCase):
    SOURCE = OK % "\tint *p = *(int **)in;\n\tif (n == 3)\n\t\t*(volatile int *)p = 1;\n\treturn 0;"

    def setUp(self):
        self.obj, _ = compiler.compile_c(self.SOURCE, "pattern.c")

    def offsets(self, line):
        return [o for o in range(0, 400, 4) if compiler.line_at(self.obj, o) == (compiler.FILE, line)]

    def test_line(self):
        at = self.offsets(7)
        self.assertTrue(at)
        text = compiler.explain_crash(f"crashed: reason=0 address=0x0 code={at[0]} caller=-1 pc=0x5", self.obj, self.SOURCE, "pattern.c")
        self.assertIn("pattern.c, line 7: your code used a pointer that points nowhere (NULL).", text)
        self.assertIn("   7 |         *(volatile int *)p = 1;", text)

    def test_any_file_name(self):
        at = self.offsets(7)[0]
        for name in ("-test.c", "-", "-E", "..", "out.o", "my pattern.c"):
            obj, warnings = compiler.compile_c(self.SOURCE, name)
            self.assertEqual((compiler.line_at(obj, at), warnings), ((compiler.FILE, 7), []))
            with self.assertRaises(compiler.CompileError) as e:
                compiler.compile_c("int a = b;\n", name)
            self.assertIn(f"{name}, line 1: 'b' is not known here", str(e.exception))
            text = compiler.explain_crash(f"crashed: reason=0 address=0x0 code={at} caller=-1 pc=0x5", obj, self.SOURCE, name)
            self.assertIn(f"{name}, line 7: your code", text)
            self.assertIn("   7 |         *(volatile int *)p = 1;", text)

    def test_in_a_firmware_function(self):
        at = self.offsets(7)[0]
        text = compiler.explain_crash(f"crashed: reason=0 address=0x10 code=-1 caller={at + 1} pc=0x5", self.obj, self.SOURCE, "pattern.c")
        self.assertIn("line 7", text)

    def test_two_code_sections(self):
        from elftools.elf.elffile import ELFFile

        for align in (16, 256):
            source = (ROOT / "tests/hardware/mods/pieces.c").read_text().replace("noinline", f"noinline, aligned({align})")
            obj, _ = compiler.compile_c(source, "p.c")
            code = {s.name: s for s in ELFFile(io.BytesIO(obj)).iter_sections() if s["sh_flags"] & 4}
            start = code[".text"]["sh_offset"] // align * align  # the loader rounds it down to the largest alignment
            for name, wrote in ((".text", 1), (".text.unlikely.", 2)):
                at = code[name]["sh_offset"] - start
                said = [compiler.explain_crash(f"crashed: reason=0 address=0x0 code={i} caller=-1 pc=0x5", obj, source, "p.c")
                        for i in range(at, at + code[name]["sh_size"], 4)]
                self.assertEqual({n for n in (1, 2) for text in said if f"*(volatile int *)0 = {n};" in text}, {wrote}, (name, align))

    def test_sections_that_the_loader_leaves_out(self):
        for section in ('.scratch,\\"x\\"', '.x,\\"ax\\",@nobits'):
            obj, _ = compiler.compile_c(self.SOURCE + f'asm(".section {section}\\n.space 64\\n.text");\n')
            at = self.offsets(7)[0]
            self.assertEqual(compiler.line_at(obj, at), (compiler.FILE, 7), section)

    def test_no_code(self):
        obj, _ = compiler.compile_c("int a = 1;\n")
        self.assertIsNone(compiler.line_at(obj, 0))

    def test_code_of_two_lines(self):
        source = OK % "\tint *p = *(int **)in;\n\tif (n == 3)\n\t\t*p = 1;\n\telse\n\t\t*p = 2;\n\treturn 0;"
        obj, _ = compiler.compile_c(source)  # clang makes one store of both, and gives it line 0
        lines = {compiler.line_at(obj, i) for i in range(0, 64, 4)}
        self.assertIn((compiler.FILE, 6), lines)
        self.assertNotIn((compiler.FILE, 0), lines)
        source = source.replace("\tif", '\tdsp_log("x");\n\tif')
        obj, _ = compiler.compile_c(source)
        at, call = [min(i for i in range(0, 200, 4) if (compiler.line_at(obj, i) or (0, -1))[1] == line) for line in (0, 5)]
        text = compiler.explain_crash(f"crashed: reason=0 address=0x0 code={at} caller={call + 4} pc=0x5", obj, source, "p.c")
        self.assertEqual(text, "Your code used a pointer that points nowhere (NULL).")  # not the line of the call before

    def test_functions_in_assembler(self):
        source = 'asm(".globl process\\nprocess: { r0 = memw(#0) }\\n{ jumpr r31 }");\n'
        obj, _ = compiler.compile_c(source)
        self.assertIsNone(compiler.line_at(obj, 0))

    def test_nowhere(self):
        text = compiler.explain_crash("crashed: reason=0 address=0xdead0000 code=-1 caller=-1 pc=0x5", self.obj, self.SOURCE, "pattern.c")
        self.assertEqual(text, "Your code used memory at 0xdead0000, which does not exist or is not aligned.")

    def test_stack(self):
        self.assertIn("32 KB of stack", compiler.explain_crash("crashed: reason=2 address=0x0 code=0 caller=0 pc=0x5", self.obj, self.SOURCE, "p"))

    def test_debug_data_without_a_line(self):
        def row(address, file, end=False):
            return SimpleNamespace(state=SimpleNamespace(address=address, file=file, line=7, end_sequence=end))

        class Program(dict):
            get_entries = staticmethod(lambda: [row(0, 0), row(8, 1), row(16, 1, True)])

        program = Program(file_entry=[SimpleNamespace(name=b"code.c")])
        with mock.patch("elftools.dwarf.dwarfinfo.DWARFInfo.line_program_for_CU", return_value=program):
            self.assertEqual([compiler.line_at(self.obj, o) for o in (4, 12)], [(None, 0), ("code.c", 7)])
        with mock.patch("elftools.dwarf.dwarfinfo.DWARFInfo.line_program_for_CU", return_value=None):
            self.assertIsNone(compiler.line_at(self.obj, 4))

    def test_other_text(self):
        self.assertEqual(compiler.explain_crash("something", self.obj, "", "p"), "something")


if __name__ == "__main__":
    unittest.main()
