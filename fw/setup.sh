#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# setup.sh: fetch every input of the firmware at a fixed version into $WORK.
# Needs an x86-64 Linux host with git, curl, zstd and docker, and 3 GB.
set -euo pipefail
here=$(realpath "$(dirname "$0")")
WORK=${WORK:-$HOME/unoq-dsp-work}
IMAGE=unoq-dsp-fw
h2=23d5bde4313c1e63ba64dd5d7f542b1055188ef8
llvm=clang+llvm-23.1.6-cross-hexagon-unknown-linux-musl_x86_64-linux-gnu.tar.zst
mkdir -p "$WORK"
cd "$WORK"

# checkout DIR URL SHA
checkout() {
    if ! [ -d "$1" ]; then
        git init -q "$1"
        git -C "$1" remote add origin "$2"
    fi
    git -C "$1" cat-file -e "$3^{commit}" 2>/dev/null || git -C "$1" fetch -q --depth 1 origin "$3"
    # A run that was stopped may have left half of the patches, or half of the files
    ! [ -d "$1/.git/rebase-apply" ] || git -C "$1" am --abort
    if git -C "$1" rev-parse -q --verify HEAD >/dev/null; then git -C "$1" checkout -q "$3"; else git -C "$1" checkout -qf "$3"; fi
}
checkout zephyr https://github.com/zephyrproject-rtos/zephyr.git 04d9fb10f443670eb3f261d683533b9cd5933ad0
checkout picolibc https://github.com/zephyrproject-rtos/picolibc.git 01254932e8e81085817ed61fd858648584ffe37c
checkout qtestsign https://github.com/msm8916-mainline/qtestsign.git 0eef3b552b1ada848f22bad38ab2e40407307c5b
checkout h2 https://github.com/qualcomm/hexagon-hypervisor.git $h2
# Same dates and names as in the patches, so the commit ID is the same everywhere.
export GIT_COMMITTER_NAME='Tyler Baker' GIT_COMMITTER_EMAIL=tyler.baker@oss.qualcomm.com
# The open pull requests of Zephyr that the firmware needs, see zephyr/pulls.txt
git -C zephyr am -q --committer-date-is-author-date --no-gpg-sign "$here"/zephyr/*.patch
git -C h2 am -q --committer-date-is-author-date --no-gpg-sign "$here"/h2/{vmwait,fname,offsets,pmu,predicates,picolibc,linker,lib}.patch
git -C h2 rev-parse HEAD >h2.rev

# One compiler for Zephyr and H2. It has to be 23 or newer: H2 reserves the registers r20 to r28.
if ! [ -x llvm-23.1.6/bin/clang ]; then
    rm -rf llvm-23.1.6 llvm.new
    curl -fsSL --retry 3 -o llvm.tar.zst "https://artifacts.codelinaro.org/artifactory/codelinaro-toolchain-for-hexagon/23.1.6/$llvm"
    echo 'cfa906c906478b4a60ebb75cf6912470960d35086f075d3db4af7016481cd2d1  llvm.tar.zst' | sha256sum -c
    mkdir llvm.new
    tar -C llvm.new --strip-components=2 --zstd -xf llvm.tar.zst
    mv llvm.new llvm-23.1.6
    rm llvm.tar.zst
fi
docker build -q -t $IMAGE - <"$here/Dockerfile"
run() { docker run --rm -v "$PWD:$PWD" -w "$PWD" -u "$(id -u):$(id -g)" -e HOME=/tmp $IMAGE "$@"; }
[ -f .west/config ] || { rm -rf .west; run west init -l zephyr; }
echo "ready in $WORK, H2 $(cat h2.rev)"
