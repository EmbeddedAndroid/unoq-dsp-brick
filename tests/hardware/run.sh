#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# run.sh [TEST.py ARGS...]: run one test, or all of them, on an UNO Q. Run it
# as root on the board, with ONBOARD_SOUND off and no DSP app running. All of
# them take about 16 minutes.
here=$(cd "$(dirname "$0")/../.." && pwd)
all='python3 firmware.py && python3 examples.py && python3 reload.py 200 10 && python3 timing.py && python3 library.py && python3 loops.py && python3 worlds.py'
[ $# = 0 ] || all="python3 $*"
# The same rights as in brick_compose.yaml
s=/sys/devices/platform/soc@0
exec docker run --rm --user 0 --cap-drop ALL --cap-add SYS_RAWIO --cap-add SYS_NICE --cap-add SETUID --cap-add SETGID --cap-add KILL \
    --security-opt no-new-privileges:true --read-only --tmpfs /tmp:size=64m --device /dev/mem -v /sys:/host/sys:ro \
    -v /sys/module/firmware_class/parameters:/host/sys/module/firmware_class/parameters \
    -v /sys/bus/platform/drivers/qcom_q6v5_pas:/host/sys/bus/platform/drivers/qcom_q6v5_pas \
    --mount "type=bind,src=$s/a610000.soundwire/power,dst=/host$s/a610000.soundwire/power" \
    --mount "type=bind,src=$s/a740000.soundwire/power,dst=/host$s/a740000.soundwire/power" \
    -v /run/unoq-dsp:/run/unoq-dsp -v "$here:/repo:ro" -w /repo/tests/hardware -e PYTHONPATH=/opt/unoq-dsp \
    --entrypoint sh "${IMAGE:-ghcr.io/embeddedandroid/unoq-dsp:0.2.0}" -c "$all"
