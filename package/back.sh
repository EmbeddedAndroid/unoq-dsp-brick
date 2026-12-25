#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# back.sh: the brick, the container and the files of the apps as they were before install.sh. What you have added meanwhile, programs and music, stays. Run it again if it was cut off.
set -e
bricks=/var/lib/arduino-app-cli/bricks/embeddedandroid
apps=$HOME/ArduinoApps
kept=$HOME/dsp-before-studio
image=ghcr.io/embeddedandroid/unoq-dsp:0.2.0
say() { echo "$*"; exit 1; }
unused() { c=$(docker ps -aq --filter "ancestor=$1"); [ -z "$c" ] || docker rm $c >/dev/null 2>&1 || true; } # an app that has stopped still holds its image
[ -e "$kept/done" ] || say "There is no previous version to restore. Nothing was changed."
docker info >/dev/null 2>&1 || say "Docker is not responding. Restart the board and run this command again. Nothing was changed."
[ -e "$kept/no-image" ] || docker image inspect unoq-dsp:before-studio >/dev/null 2>&1 || say "The previous container image is no longer on the board, so the previous version could not run. Nothing was changed."
for app in studio mixer beat-the-board drumlight; do
	[ ! -d "$apps/$app" ] || arduino-app-cli app stop "$apps/$app" >/dev/null 2>&1 || true
done
for part in music recordings do-not-ask keep-playing; do
	if [ -d "$kept/whole/mixer" ] && [ -e "$apps/studio/$part" ] && [ ! -e "$kept/whole/mixer/$part" ]; then mv "$apps/studio/$part" "$kept/whole/mixer/$part"; fi
done
for app in mixer beat-the-board; do
	if [ -d "$kept/whole/$app" ] && [ ! -e "$apps/$app" ]; then mv "$kept/whole/$app" "$apps/$app"; fi
done
rm -rf $bricks/dsp
[ ! -d "$kept/bricks/dsp" ] || cp -rp "$kept/bricks/dsp" $bricks/
while read -r f; do rm -f "$apps/$f"; done <"$kept/new"
files=$(cd "$kept/apps" && find . -type f)
for f in $files; do # file by file: the rights of the folders stay. The names have no spaces
	mkdir -p "$apps/$(dirname "$f")"
	cp -p "$kept/apps/$f" "$apps/$f"
done
start=$(arduino-app-cli properties get default 2>/dev/null || true)
for app in studio; do # an app that was not there before goes, if nothing of the user is in it
	[ ! -e "$apps/$app/app.yaml" ] || continue
	case $start in *"$apps/$app" | *"$apps/$app"[!A-Za-z0-9_.-]*) arduino-app-cli properties set default none >/dev/null 2>&1 || true ;; esac
	[ -d "$apps/$app" ] || continue
	rm -rf "$apps/$app/.cache" "$apps/$app/music/sound"
	rm -f "$apps/$app/do-not-ask" "$apps/$app/keep-playing"
	for f in "$apps/$app"/music/*; do # what the mixer has noted about the tracks that come with it. Those of the user are files, these are links into the brick
		case $(readlink "$f" || true) in */embeddedandroid/dsp/*) rm -f "$f" "${f%.*}.json" "${f%.*}.wave" ;; esac
	done
	find "$apps/$app" -depth -type d -name __pycache__ -exec rm -rf {} +
	find "$apps/$app" -depth -type d -empty -delete
done
default=
[ ! -e "$kept/default" ] || read -r default <"$kept/default" # the app that started with the board
[ -z "$default" ] || [ ! -d "$default" ] || arduino-app-cli properties set default "$default" >/dev/null 2>&1 || true
new=$(docker images -q $image)
if [ -e "$kept/no-image" ]; then
	now="DSP Studio is removed. Programs and music that you added are still there."
	[ -z "$new" ] || unused "$new"
	[ -z "$new" ] || docker rmi $image >/dev/null 2>&1 || true
else
	now="The previous version is restored."
	[ -z "$new" ] || unused "$new"
	docker tag unoq-dsp:before-studio $image
	[ "$new" = "$(docker images -q $image)" ] || docker rmi "$new" >/dev/null 2>&1 || true
fi
sync
rm -f "$kept/done" # from here on it is as before, and there is nothing to bring back
[ -e "$kept/no-image" ] || docker rmi unoq-dsp:before-studio >/dev/null
rm -rf "$kept"
sync
echo "$now Restart the board to bring back the headphone output."
