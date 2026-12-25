# SPDX-License-Identifier: Apache-2.0
# The service of the DSP brick: owns the DSP, compiles and runs user code.
# Build from the root of the repository, with one firmware image in service/firmware.
# Base and packages are from one fixed day of the Debian archive, the one that the base was made on.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979 AS debian
RUN sed -i '/^URIs:/d; s/^# http:/URIs: http:/' /etc/apt/sources.list.d/debian.sources \
    && printf 'Acquire::Check-Valid-Until "false";\nAcquire::Retries "5";\n' >/etc/apt/apt.conf.d/snapshot

FROM debian AS clang
RUN apt-get update && apt-get install -y --no-install-recommends clang-19 lld-19 libc6-dev
# Only the C compiler and the linker: the programs, the libraries they need, and the compiler's own headers.
RUN mkdir -p /out/usr/bin /out/usr/lib/llvm-19/bin /out/usr/lib/llvm-19/lib/clang/19/include \
    && cp /usr/lib/llvm-19/bin/clang /usr/lib/llvm-19/bin/lld /out/usr/lib/llvm-19/bin/ \
    && ln -s ../lib/llvm-19/bin/clang /out/usr/bin/clang-19 \
    && ln -s ../lib/llvm-19/bin/lld /out/usr/bin/ld.lld-19 \
    && cd /usr/lib/llvm-19/lib/clang/19/include \
    && cp std*.h __std*.h limits.h float.h iso646.h hexagon_protos.h hexagon_types.h hexagon_circ_brev_intrinsics.h /out/usr/lib/llvm-19/lib/clang/19/include/ \
    && ldd /usr/lib/llvm-19/bin/clang /usr/lib/llvm-19/bin/lld | awk '$3 ~ "^/" {print $3}' | sort -u | sed "s,^/lib/,/usr/lib/," | while read -r lib; do \
        case "$lib" in */libc.so*|*/libm.so*|*/libgcc_s*|*/ld-linux*) ;; *) cp --parents -L "$lib" /out/ && p=$(dpkg -S "$(realpath "$lib")") && echo "${p%%:*} $(realpath -s "$lib")" || exit 1 ;; esac; done >/libraries
# Runs a program on Linux, to compare it with the DSP
COPY service/linux.c /
RUN mkdir -p /out/opt/unoq-dsp && clang-19 -O2 -Wall -Werror -rdynamic -Wl,--no-as-needed -o /out/opt/unoq-dsp/linux /linux.c -lm
# dpkg does not know these files in the final image, so their names, versions and licences come along.
RUN mkdir -p /out/opt/unoq-dsp/licenses/compiler && cd /out/opt/unoq-dsp/licenses \
    && { echo "clang-19 /usr/lib/llvm-19/bin/clang"; echo "lld-19 /usr/lib/llvm-19/bin/lld"; echo "libclang-common-19-dev /usr/lib/llvm-19/lib/clang/19/include"; cat /libraries; } >compiler.txt \
    && for p in $(cut -d" " -f1 compiler.txt | sort -u); do \
        cp "/usr/share/doc/$p/copyright" "compiler/$p" \
        && dpkg-query -W -f '${Package} ${Version} ${source:Package} ${source:Version}\n' "$p" >>packages.txt || exit 1; done

FROM debian
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pyelftools \
    && rm -rf /var/lib/apt/lists/* /usr/share/man/*
COPY --from=clang /out/ /
RUN cd /opt/unoq-dsp/licenses \
    && dpkg-query -W -f '${Package} ${Version} ${source:Package} ${source:Version}\n' >>packages.txt && sort -u -o packages.txt packages.txt
COPY service/*.py service/cflags service/cflags-linux /opt/unoq-dsp/
COPY service/firmware /opt/unoq-dsp/firmware
RUN [ "$(ls /opt/unoq-dsp/firmware/*.mbn | wc -l)" = 1 ] || { echo "service/firmware needs exactly one .mbn file"; exit 1; }
COPY fw/app/include/mod /opt/unoq-dsp/include
# The large functions of the headers are compiled here, once. Compiling the user's code is quicker then.
# -g0: a crash in them is reported at the line of the user's code that called.
RUN cd /opt/unoq-dsp/include && clang-19 @../cflags -g0 -isystem . -c *.c \
    && mkdir linux && cd linux && clang-19 @../../cflags-linux -isystem .. -c ../*.c
# The programs of the demos too: the largest takes 6 seconds on a busy board. A program with one other letter in it is compiled on the board.
COPY src/embeddedandroid/dsp/demos/*.c src/embeddedandroid/dsp/demos/decks/*.c src/embeddedandroid/dsp/worlds/*.c /tmp/demos/
RUN python3 /opt/unoq-dsp/compiler.py /tmp/demos/*.c && rm -r /tmp/demos
COPY LICENSE fw/licenses /opt/unoq-dsp/licenses/
# The service says at its start which build it is.
ARG BUILD=unnamed
RUN echo "$BUILD" >/opt/unoq-dsp/build
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/opt/unoq-dsp/server.py"]
