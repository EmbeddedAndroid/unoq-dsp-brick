# SPDX-License-Identifier: Apache-2.0
# What Zephyr and H2 need besides the compiler, which setup.sh fetches.
# Base and packages are from one fixed day of the Debian archive, like those of service/Dockerfile.
FROM debian:trixie-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979
RUN sed -i '/^URIs:/d; s/^# http:/URIs: http:/' /etc/apt/sources.list.d/debian.sources \
    && printf 'Acquire::Check-Valid-Until "false";\nAcquire::Retries "5";\n' >/etc/apt/apt.conf.d/snapshot \
    && apt-get update \
    && apt-get install -y --no-install-recommends cmake device-tree-compiler gcc git libc6-dev make ninja-build perl python3-cryptography \
        python3-jsonschema python3-packaging python3-pip python3-pyelftools python3-yaml \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --break-system-packages --no-cache-dir west==1.5.0 pykwalify==1.8.0
