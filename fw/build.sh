#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# build.sh [west -D arguments...]: build fw/app and H2 into one signed ADSP
# image with a new fingerprint. Run setup.sh first. The result is
# $WORK/out/FINGERPRINT.mbn, with the ELF file and the input versions next to it.
# APP and H2_REV select other sources for a test, JOBS how many cores it may use.
set -euo pipefail
here=$(realpath "$(dirname "$0")")
app=$(realpath "${APP:-$here/app}")
IMAGE=unoq-dsp-fw
cd "${WORK:-$HOME/unoq-dsp-work}"
[ -x llvm-23.1.6/bin/clang ] || { echo "no LLVM in $PWD, run setup.sh first"; exit 1; }
jobs=${JOBS:-$(nproc)}
fp=uqd-$(date -u +%y%m%d-%H%M%S)
rev=${H2_REV:-$(cat h2.rev)}
mkdir -p out log
# A bug of the compiler: the software pipeliner reads a value from memory before the turn of the loop that stores it, for example in
# w[i] = w[i - 16] + f(w[i - 2]). https://github.com/llvm/llvm-project/issues/209946
# and for loops that count down issues/255192. Drop this, and the same in service/cflags, when the compiler has both fixed.
right='-mllvm -enable-pipeliner=false'
zephyr() {
    docker run --rm --cpus "$jobs" -v "$PWD:$PWD" -v "$app:$app:ro" -v "$here/module:$here/module:ro" -w "$PWD" -u "$(id -u):$(id -g)" -e HOME=/tmp \
        -e ZEPHYR_BASE="$PWD/zephyr" -e ZEPHYR_TOOLCHAIN_VARIANT=hexagon -e CMAKE_BUILD_PARALLEL_LEVEL="$jobs" \
        -e HEXAGON_TOOLCHAIN_PATH="$PWD/llvm-23.1.6" $IMAGE "$@"
}
mkdir "h2-$fp"
git -C h2 archive "$rev" | docker run --rm -i --network none \
    -u "$(id -u):$(id -g)" -e HOME=/tmp -e H2_JOBS="$jobs" -e H2_CFLAGS="$right" -v "$PWD/llvm-23.1.6:/llvm:ro" \
    -v "$here/h2:/h2:ro" -v "$PWD/h2-$fp:/out" $IMAGE bash /h2/build-h2 "$rev" "$fp" >"log/$fp-h2.log" 2>&1 &
h2job=$!
zephyr west build -p always -d "build-$fp" -b arduino_uno_q_adsp/qrb2210/adsp "$app" -- \
    "-DCONFIG_QRB2210_ADSP_BUILD_ID=\"$fp\"" "-DZEPHYR_EXTRA_MODULES=$PWD/picolibc;$here/module" "-DEXTRA_CFLAGS=$right" "$@" >"log/$fp-zephyr.log" 2>&1 ||
    { tail -40 "log/$fp-zephyr.log"; wait $h2job; exit 1; }
wait $h2job || { tail -20 "log/$fp-h2.log"; exit 1; }
z=build-$fp/zephyr
# What every object file says about its compiler. Only the one from setup.sh may be there.
comments() { find "$@" \( -name '*.o' -o -name '*.obj' \) -exec llvm-23.1.6/bin/llvm-readelf -p .comment {} + 2>/dev/null | sed -n 's/^\[ *[0-9a-f]*\] *//p' | sort | uniq -c; }
of_zephyr=$(comments "build-$fp") of_h2=$(comments "h2-$fp") clang=$(llvm-23.1.6/bin/clang --version | head -1)
compilers=$(printf 'zephyr:\n%s\nh2:\n%s\n' "$of_zephyr" "$of_h2")
only_clang() { [ -n "$1" ] && ! sed 's/^ *[0-9]* //' <<<"$1" | grep -vxF "$clang" >/dev/null; }
if ! only_clang "$of_zephyr" || ! only_clang "$of_h2"; then
    echo "not built with $clang alone:"; echo "$compilers"; exit 1
fi
grep -q '"command"' "build-$fp/compile_commands.json"
! grep '"command"' "build-$fp/compile_commands.json" | grep -v '\.S\b' | grep -vF -- "$right" || { echo "built without $right"; exit 1; }
zephyr python3 qtestsign/merge.py "h2-$fp/loadlinux.elf" "$z/zephyr.elf" "$z/pas/span.elf" -o "$z/pas/adsp.elf" >>"log/$fp-zephyr.log"
zephyr python3 qtestsign/qtestsign.py -v6 adsp "$z/pas/adsp.elf" -o "out/$fp.mbn" >>"log/$fp-zephyr.log"
grep -aq "$fp" "out/$fp.mbn"
cp "$z/zephyr.elf" "out/$fp.elf"
{
    echo "fingerprint $fp"
    echo "zephyr $(git -C zephyr rev-parse HEAD)$(git -C zephyr diff --quiet || echo +dirty)"
    echo "module $(cd "$here/module" && find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-16)"
    echo "h2 $rev"
    echo "compiler $clang"
    echo "flags $right"
    echo "object files and their compilers"; echo "$compilers"
    echo "app $(cd "$app" && find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-16)"
} | tee "out/$fp.txt"
grep -E "^ *(RAM|FLASH):" "log/$fp-zephyr.log" | tail -1
ls -l "out/$fp.mbn"
