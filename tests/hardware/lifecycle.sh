#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# lifecycle.sh [CYCLES]: what a user does with the brick, from the first run to
# the removal, on an UNO Q with Arduino's image. The board never restarts here.
# Run it as root soon after a start of the board, so that Arduino's firmware
# and the sound still run. Needs App CLI 0.15, the brick, and
# tests/apps/dsp-check in ~/ArduinoApps. CYCLES more starts of the app
# (default 3) take 5 s each. A monitor is watched if one is there.
app=/home/arduino/ArduinoApps/dsp-check
here=$(cd "$(dirname "$0")" && pwd)
boot=$(cat /proc/sys/kernel/random/boot_id)
fails=0

check() { # NAME COMMAND...
    name=$1
    shift
    if "$@" >/dev/null 2>&1; then echo "PASS $name"; else echo "FAIL $name"; fails=$((fails + 1)); fi
}
not() { ! "$@"; }
card() { grep -q Imola /proc/asound/cards; }
crashed() { dmesg | grep -qE 'Internal error|Unable to handle|Kernel panic|kernel BUG|refcount_t|corruption|blocked for more than'; }
same_boot() { [ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]; }
says() { grep -qF "$1" /tmp/console; }
stock() {
    for d in /sys/class/remoteproc/*; do
        grep -q adsp "$d/firmware" && grep -qx running "$d/state" && [ ! -e /run/unoq-dsp/qcom ] && return
    done
    return 1
}

# Two seconds of a quiet tone. The driver has to play all of it.
tone() {
    python3 - <<'EOF' || return 1
import math, struct, wave
w = wave.open("/run/tone.wav", "wb")
w.setparams((2, 2, 48000, 0, "NONE", "NONE"))
w.writeframes(b"".join(struct.pack("<h", round(400 * math.sin(i * 0.0576))) * 2 for i in range(96000)))
EOF
    alsaucm -c hw:0 set _verb Headphones set _enadev Headphones
    timeout 20 aplay -q -D hw:0,0 /run/tone.wav &
    sleep 1
    grep -q RUNNING /proc/asound/card0/pcm0p/sub0/status
    running=$?
    wait $! && [ $running = 0 ]
}

# Start the app with ONBOARD_SOUND set to $1 and keep what its console says.
# The container is the one of the last start, with its old output.
run() {
    since=$(date +%s)
    rm -f /tmp/console
    sed -i "s/ONBOARD_SOUND: .*/ONBOARD_SOUND: \"$1\"/" $app/app.yaml
    su - arduino -c "arduino-app-cli app start $app" >/tmp/start.log 2>&1
    for _ in $(seq 30); do
        docker logs --since "$since" dsp-check-main-1 >/tmp/console 2>&1
        grep -qE 'DSPCHECK|ONBOARD_SOUND' /tmp/console && break
        sleep 1
    done
    sed 's/^/  | /' /tmp/console
}
stop() { su - arduino -c "arduino-app-cli app stop $app" >/dev/null 2>&1; }

python3 "$here/monitor.py" /run/monitor.txt &
monitor=$!

check "first: the board has its sound" card
check "first: it plays a tone" tone
check "first: Arduino's DSP firmware runs" stock
run ask
check "ask: says what will stop" says "set ONBOARD_SOUND to off"
check "ask: the sound still works" tone
check "ask: the DSP is as it was" stock
stop
echo "  | the DSP changes hands after $(cut -d" " -f1 /proc/uptime) s"
run off
check "off: code runs on the DSP" says "DSPCHECK ok"
check "off: the onboard card is gone" not card
stop
n=0
good=0
while [ $n -lt "${1:-3}" ]; do
    n=$((n + 1))
    run ask >/dev/null
    if says "DSPCHECK ok" && same_boot && ! crashed; then good=$((good + 1)); else echo "FAIL cycle $n"; sed 's/^/  | /' /tmp/console; fi
    stop
done
check "again: $good of $n starts, no question asked again" [ $good = $n ]
run yes
check "a misspelled choice is refused" says "It can only be ask, off or on"
stop
run on
check "on: leaves the DSP to the sound" says "ONBOARD_SOUND is on"
stop

su - arduino -c "arduino-app-cli app destroy $app" >/dev/null 2>&1
check "removed: nothing of the brick is in /etc" not grep -rqi unoq-dsp /etc --include='*dsp*'
check "removed: no container of the app is left" not sh -c 'docker ps -a --format "{{.Names}}" | grep dsp-check'
kill $monitor 2>/dev/null
wait $monitor 2>/dev/null
sed 's/^/  | /' /run/monitor.txt
check "the monitor never missed a picture" grep -q '^MONITOR OK' /run/monitor.txt
check "Linux did not crash" not crashed
check "the board did not restart" same_boot
echo "LIFECYCLE $([ $fails = 0 ] && echo OK || echo FAIL) $fails"
sync
exit $fails
