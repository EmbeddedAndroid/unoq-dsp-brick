#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# package.sh: install.sh and back.sh in a scratch folder, over a board with the three older apps (made up files), with a docker that keeps its tags in a file
cd "$(dirname "$0")/.."; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; bad=0; I=ghcr.io/embeddedandroid/unoq-dsp
mkdir -p $T/bin; touch $T/log
printf '#!/bin/sh\necho "cli $*" >>%s/log\ncase "$1 $2" in version*) echo "Arduino App CLI version 0.15.0";; "properties get") d=$(cat %s/default); if [ -d "$d" ]; then echo "Default app: A name ($d)"; else echo "No default app set"; fi;; "properties set") echo "$4" >%s/default;; esac\n' $T $T $T >$T/bin/arduino-app-cli
cat >$T/bin/docker <<'D'
#!/usr/bin/env python3
import sys, json, os
f = os.environ["TAGS"]; t = json.load(open(f)); a = sys.argv[1:]
def full(x): return x if ":" in x or x in t.values() else x
def save(): json.dump(t, open(f, "w"))
if os.environ.get("DOWN"): sys.exit("Cannot connect to the Docker daemon")
if a == ["info"]: pass
elif a[:2] == ["images", "-q"]: print(t.get(a[2], ""))if a[2] in t else None
elif a[:2] == ["image", "inspect"]: sys.exit(a[2] not in t)
elif a[0] == "tag": t[a[2]] = t.get(a[1]) or a[1]; save()
elif a[0] == "load": t["ghcr.io/embeddedandroid/unoq-dsp:0.2.0"] = open("image.tgz").read().strip(); save()
elif a[0] == "ps": print("\n".join(k for k, v in t.items() if k.startswith("c-") and v == t.get(a[3][9:], a[3][9:])))
elif a[0] == "rm": [t.pop(c) for c in a[1:]]; save()
elif a[0] == "rmi":
    x = t.get(a[1]); used = [k for k, v in t.items() if v == x and k != a[1]]
    if a[1] in t and (not used or any(not k.startswith("c-") for k in used)): del t[a[1]]; save()
    elif a[1] in t: sys.exit("conflict: a stopped container is using its image")
    elif a[1] in t.values(): sys.exit(1)
D
printf '#!/bin/sh\n' >$T/bin/sync; chmod +x $T/bin/*
sum() { (cd $T; find bricks home -type f | grep -v before-studio | LC_ALL=C sort | xargs -d '\n' sha256sum; find bricks home ! -path "*before-studio*" -printf "%p %m %y %l\n" | LC_ALL=C sort; cat tags.json; echo; cat default) | grep . | sha256sum; }
r() { (cd $T/home; TAGS=$T/tags.json HOME=$T/home PATH="$T/bin:$PATH" sh $T/pkg/$1.sh >$T/out 2>&1; echo "     $1: exit $?: $(tail -1 $T/out | sed "s#$T##g")"); }
ok() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; bad=1; fi; }
seal() { (cd $T/pkg; find . -type f ! -name files.sha256 ! -name '*.sh' | sort | xargs -d '\n' sha256sum >files.sha256); }
fresh() { rm -rf $T/{bricks,home,pkg}; mkdir -p $T/bricks $T/home/ArduinoApps $T/pkg/apps $T/pkg/bricks/dsp/0.2.0; echo '{}' >$T/tags.json; echo none >$T/default
	cp -r examples/studio $T/pkg/apps/; echo new >$T/pkg/image.tgz; echo new >$T/pkg/bricks/dsp/0.2.0/x; seal
	for f in install back; do sed "s#/var/lib/arduino-app-cli/bricks/embeddedandroid#$T/bricks#g" package/$f.sh >$T/pkg/$f.sh; done; }
older() { mkdir -p $T/bricks/dsp/0.2.0 $T/home/dsp-brick-before-mixer/0.2.0 $T/home/ArduinoApps/{studio/{dsp,python,.cache},mixer/{music,recordings,python}}; echo t12 >$T/bricks/dsp/0.2.0/x; echo p5 >$T/home/dsp-brick-before-mixer/0.2.0/x
	echo "{\"$I:0.2.0\": \"t12\", \"unoq-dsp:before-mixer\": \"p5\"}" >$T/tags.json; A=$T/home/ArduinoApps; echo "float mine;" >"$A/studio/dsp/my own.c"; echo c >$A/studio/.cache/c; echo song >"$A/mixer/music/my song.mp3"; echo marks >"$A/mixer/music/my song.json"; echo rec >$A/mixer/recordings/a.wav; touch $A/mixer/do-not-ask
	for a in studio mixer beat-the-board; do mkdir -p $A/$a/python; s=$a; [ $a = mixer ] && s=decks; cp -r examples/$s/. $A/$a/; sed -i 's/ONBOARD_SOUND:.*/ONBOARD_SOUND: "off"/; s/^description:.*/description: older/' $A/$a/app.yaml; done; chmod 2770 $T/bricks $A/mixer $A/studio/python; }
mine() { (cd $T/home/ArduinoApps; cat "studio/dsp/my own.c" "$1/music/my song.mp3" "$1/music/my song.json" $1/recordings/a.wav; ls $1/do-not-ask | xargs basename) | sha256sum; }
fresh; older; b=$(sum); m=$(mine mixer); r install
ok "one app and one brick" '[ "$(ls $T/home/ArduinoApps | xargs)" = "studio" ] && [ "$(ls $T/bricks | xargs)" = dsp ] && [ "$(cat $T/bricks/dsp/0.2.0/x)" = new ]'
ok "programs, music, marks, recordings stay" '[ "$m" = "$(mine studio)" ]'; ok "the setting for the sound stays" 'grep -q "ONBOARD_SOUND: \"off\"" $T/home/ArduinoApps/studio/app.yaml && ! grep -q "older" $T/home/ArduinoApps/studio/app.yaml'
ok "the way back of the mixer is not touched" '[ "$(cat $T/home/dsp-brick-before-mixer/0.2.0/x)" = p5 ] && grep -q "before-mixer\": \"p5" $T/tags.json'
r install; r back; ok "after a second install and back all is as before, byte for byte" '[ "$b" = "$(sum)" ]'
r back; ok "back a second time changes nothing" '[ "$b" = "$(sum)" ]'
r install; echo "own" >"$T/home/ArduinoApps/studio/dsp/later.c"; r back; ok "what the user adds later stays" '[ -f "$T/home/ArduinoApps/studio/dsp/later.c" ]'
echo $T/home/ArduinoApps/mixer >$T/default; r install; ok "the mixer started with the board: now the one app does" '[ "$(cat $T/default)" = $T/home/ArduinoApps/studio ]'; r back; ok "and back" '[ "$(cat $T/default)" = $T/home/ArduinoApps/mixer ]'
fresh; older; b=$(sum); DOWN=1 r install; ok "docker does not answer: nothing changes" '[ "$b" = "$(sum)" ] && [ ! -e $T/home/dsp-before-studio ]'
r install; i=$(sum); DOWN=1 r back; ok "docker does not answer: back changes nothing" '[ "$i" = "$(sum)" ] && [ -e $T/home/dsp-before-studio/done ]'; mkdir -p $T/home/ArduinoApps/studio/python/__pycache__; echo x >$T/home/ArduinoApps/studio/python/__pycache__/main.pyc
rm -r $T/home/ArduinoApps/studio/sketch; r back; ok "back, although the user has deleted a folder and Python has left files" '[ -d $T/home/ArduinoApps/beat-the-board ] && [ -f $T/home/ArduinoApps/studio/sketch/sketch.ino ]'
fresh; older; sed -i "s/ONBOARD_SOUND:.*/ONBOARD_SOUND: 'OFF'  # mine/" $T/home/ArduinoApps/studio/app.yaml; r install; ok "the sound setting in another way of writing" 'grep -q "ONBOARD_SOUND: \"off\"$" $T/home/ArduinoApps/studio/app.yaml'
# cut SCRIPT N: it is killed before its Nth command. Fails when it has fewer than N
mkdir $T/cut; for x in cp mv rm mkdir touch docker sed find sync grep sha256sum arduino-app-cli; do w=$(PATH="$T/bin:$PATH" command -v $x); printf '#!/bin/bash\nn=$(($(</%s/n) + 1)); echo $n >%s/n; [ $n = "$CUT" ] && kill -9 -$(ps -o pgid= $$ | tr -d " ")\nexec %s "$@"\n' $T $T $w >$T/cut/$x; chmod +x $T/cut/$x; done
cut() { echo 0 >$T/n; (cd $T/home; CUT=$2 TAGS=$T/tags.json HOME=$T/home PATH="$T/cut:$T/bin:$PATH" setsid -w sh $T/pkg/$1.sh >$T/out 2>&1) 2>/dev/null; [ "$(cat $T/n)" -ge $2 ]; }
fresh; older; rm -rf $T/start; mkdir $T/start; cp -a $T/{bricks,home,tags.json,default} $T/start/; b=$(sum); reset() { rm -rf $T/{bricks,home,tags.json,default}; cp -a $T/start/. $T/; }
q() { (cd $T/home; TAGS=$T/tags.json HOME=$T/home PATH="$T/bin:$PATH" sh $T/pkg/$1.sh >$T/out 2>&1); }
q install; i=$(sum); reset; gone='[ ! -e $T/home/dsp-before-studio ]'
N=1; wrong=; while reset; cut install $N; do if [ -e $T/home/dsp-before-studio/done ]; then q back && [ "$b" = "$(sum)" ] && eval "$gone" || wrong="$wrong $N:back"; fi; reset; cut install $N; q install && [ "$i" = "$(sum)" ] || wrong="$wrong $N:again"; q back && [ "$b" = "$(sum)" ] && eval "$gone" || wrong="$wrong $N:again-back"; N=$((N + 1)); done
ok "install.sh cut off before each of its $((N - 1)) commands: again, and back:$wrong" '[ -z "$wrong" ] && [ $N -gt 60 ]'
reset; q install; rm -rf $T/start2; mkdir $T/start2; cp -a $T/{bricks,home,tags.json,default} $T/start2/; N=1; wrong=
while rm -rf $T/{bricks,home,tags.json,default}; cp -a $T/start2/. $T/; cut back $N; do [ -e $T/home/dsp-before-studio/done ] || { late="$late $N"; q install; }; q back && [ "$b" = "$(sum)" ] && eval "$gone" || wrong="$wrong $N"; N=$((N + 1)); done
ok "back.sh cut off before each of its $((N - 1)) commands, and again (the last ones after the end of the way back:$late):$wrong" '[ -z "$wrong" ] && [ $N -gt 30 ]'
ran() { python3 -c "import json, sys; f = sys.argv[1]; t = json.load(open(f)); t['c-1'] = t['$I:0.2.0']; json.dump(t, open(f, 'w'))" $T/tags.json; }
fresh; b=$(sum); r install; ok "on a clean board nobody talks of a version before" '! grep -q previous $T/out'; ran; r back; ok "nor on the way back" 'grep -q "is removed" $T/out'; ok "on a clean board: all gone, also the image that a stopped app still held" '[ "$b" = "$(sum)" ]'
fresh; b=$(sum); r install; S=$T/home/ArduinoApps/studio; mkdir -p $S/music/sound $S/recordings; ln -s /opt/third-party-bricks/embeddedandroid/dsp/demos/decks/music/lag.mp3 $S/music/64.mp3; echo '{}' >$S/music/64.json; echo w >$S/music/64.wave; echo p >$S/music/sound/64.pcm; touch $S/do-not-ask
r back; ok "what the mixer has noted about its own tracks goes too" '[ "$b" = "$(sum)" ]'; r install; ok "and it can be installed again" '[ -f $S/app.yaml ]'
mkdir -p $S/music; echo song >"$S/music/my song.mp3"; echo marks >"$S/music/my song.json"; r back; ok "a track of the user stays" '[ "$(cat "$S/music/my song.mp3" "$S/music/my song.json" | xargs)" = "song marks" ] && [ ! -e $S/app.yaml ]'; r install; ok "and does not stand in the way" '[ -f $S/app.yaml ] && [ -f "$S/music/my song.mp3" ]'
fresh; older; ran; r install; ok "the image before is free" '! grep -q "c-1" $T/tags.json'
fresh; older; echo "name: mine" >$T/home/ArduinoApps/studio/app.yaml; b=$(sum); r install; ok "an app of the user with that name: nothing changes" '[ "$b" = "$(sum)" ]'
fresh; older; mkdir $T/home/ArduinoApps/mixer-mine; echo $T/home/ArduinoApps/mixer-mine >$T/default; r install; ok "an app of the user that starts with the board and is called like ours: stays" '[ "$(cat $T/default)" = $T/home/ArduinoApps/mixer-mine ]'
mkdir -p $T/home/ArduinoApps/mixer; cp examples/decks/app.yaml $T/home/ArduinoApps/mixer/; r install; ok "a mixer that came back stays, and the one that is kept too" '[ -f $T/home/ArduinoApps/mixer/app.yaml ] && [ -d $T/home/dsp-before-studio/whole/mixer ] && [ ! -e $T/home/dsp-before-studio/whole/mixer/mixer ]'
fresh; older; echo "name: mine" >$T/home/ArduinoApps/beat-the-board/app.yaml; r install; ok "an app of the user called beat-the-board stays where it is" 'grep -q mine $T/home/ArduinoApps/beat-the-board/app.yaml'
fresh; older; b=$(sum); echo broken >>$T/pkg/image.tgz; r install; ok "a damaged package changes nothing" '[ "$b" = "$(sum)" ]'
fresh; older; b=$(sum); echo x >$T/pkg/bricks/dsp/0.2.0/x; r install; ok "a damaged brick changes nothing" '[ "$b" = "$(sum)" ]'; exit $bad
