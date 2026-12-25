#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# make.sh [NAME]: NAME.tar with the brick, the app DSP Studio, the container image, and install.sh and back.sh for the board.
# Build the image first, on an ARM64 Linux machine with docker, from the top of the repository:
#   docker build -t ghcr.io/embeddedandroid/unoq-dsp:0.2.0 -f service/Dockerfile .
# Without docker, IMAGE is the file that "docker save | gzip" wrote.
set -euo pipefail
out=$PWD; cd "$(dirname "$0")/.."
b=src/embeddedandroid
v=$(sed -n 's/^version: //p' $b/dsp/brick_config.yaml)
n=${1:-unoq-dsp-$v}
image=$(sed -n 's/^ *image: \([^@]*\).*/\1/p' $b/dsp/brick_compose.yaml)
[ -n "${OFFLINE:-}" ] || python3 package/libraries.py  # with OFFLINE=1 nobody looks if they are still new enough
d=$(mktemp -d); trap 'rm -r "$d"' EXIT
p=$d/$n
mkdir -p "$p/bricks/dsp/$v/$b" "$p/bricks/dsp/$v/docs" "$p/apps"
cp -r $b/dsp "$p/bricks/dsp/$v/$b/"
sed -i "s/^\( *image: [^@]*\)@.*/\1/" "$p/bricks/dsp/$v/$b/dsp/brick_compose.yaml"  # without the digest: an image from a file has none
cp LICENSE "$p/bricks/dsp/$v/"
cp docs/API.md "$p/bricks/dsp/$v/docs/"
cp -r examples "$p/bricks/dsp/$v/"
echo "$n${BUILD:+, build $BUILD}" >"$p/bricks/dsp/$v/$b/dsp/build"
cp -r examples/studio "$p/apps/"
cp package/install.sh package/back.sh package/TRY-IT.md "$p/"
sed -i "s/NAME/$n/g" "$p/TRY-IT.md"
find "$d" -name __pycache__ -prune -exec rm -r {} +
if [ -n "${IMAGE:-}" ]; then cp "$IMAGE" "$p/image.tgz"; else docker save "$image" | gzip -1 >"$p/image.tgz"; fi
(cd "$p" && find . -type f ! -name files.sha256 | LC_ALL=C sort | tr '\n' '\0' | xargs -0 sha256sum >files.sha256)
tar -C "$d" --sort=name --owner=0 --group=0 -cf "$out/$n.tar" "$n"
sha256sum "$out/$n.tar"
