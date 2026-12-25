#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# install.sh: DSP Studio on the DSP brick. Run it on the board as the user arduino, again if you like, also after it was cut off.
# It goes over what is there. Your programs, music, marks and settings stay. It changes nothing in the system and needs no password. The way back: back.sh
set -e
cd "$(dirname "$0")"
say() { echo "$*"; exit 1; }
unused() { c=$(docker ps -aq --filter "ancestor=$1"); [ -z "$c" ] || docker rm $c >/dev/null 2>&1 || true; } # an app that has stopped still holds its image
bricks=/var/lib/arduino-app-cli/bricks/embeddedandroid
apps=$HOME/ArduinoApps
kept=$HOME/dsp-before-studio
image=ghcr.io/embeddedandroid/unoq-dsp:0.2.0
v=$(arduino-app-cli version | sed -n 's/.*CLI version //p')
[ "$(printf '0.15.0\n%s\n' "$v" | sort -V | head -n 1)" = 0.15.0 ] || say "DSP Studio needs Arduino App CLI 0.15.0 or newer. This board has version $v. Update the board in App Lab, or run: arduino-app-cli system update"
sha256sum -c --quiet files.sha256 2>/dev/null || say "The package is incomplete or damaged. Copy it to the board again. Nothing was changed."
free=$(df -Pm / "$HOME" | awk 'NR == 2 || NR > 2 && $4 < least { least = $4 } END { print least }')
[ "$free" -ge 800 ] || say "DSP Studio needs 800 MB of free storage. This board has $free MB. Remove an App or an AI model you no longer need in App Lab. Nothing was changed."
docker info >/dev/null 2>&1 || say "Docker is not responding. Restart the board and run this command again. Nothing was changed."
if [ ! -e "$kept/done" ]; then
	for app in studio; do # an app of the user with the same name is not ours to change
		[ ! -e "$apps/$app" ] || [ -d "$apps/$app" ] && [ ! -e "$apps/$app/app.yaml" ] || grep -q embeddedandroid:dsp "$apps/$app/app.yaml" 2>/dev/null || say "$apps/$app is one of your own Apps. Rename that folder and run this command again. Nothing was changed."
	done
fi
for app in studio mixer beat-the-board drumlight; do # they would lose the files under them
	[ ! -d "$apps/$app" ] || arduino-app-cli app stop "$apps/$app" >/dev/null 2>&1 || true
done
if [ ! -e "$kept/done" ]; then # what is there now, once: a second run must not keep the first one
	rm -rf "$kept"
	mkdir -p "$kept/bricks" "$kept/apps"
	touch "$kept/new"
	start=$(arduino-app-cli properties get default 2>/dev/null || true) # the app that starts with the board
	for app in studio mixer beat-the-board; do
		case $start in *"$apps/$app" | *"$apps/$app"[!A-Za-z0-9_.-]*) echo "$apps/$app" >"$kept/default" ;; esac
	done
	[ ! -d $bricks/dsp ] || cp -rp $bricks/dsp "$kept/bricks/"
	before=$(docker images -q $image)
	if [ -n "$before" ]; then docker tag $image unoq-dsp:before-studio; else touch "$kept/no-image"; fi
	sync
	touch "$kept/done"
	if [ -n "$before" ]; then echo "Your previous version is saved. To restore it, run: sh $(pwd)/back.sh"; else echo "To remove DSP Studio again, run: sh $(pwd)/back.sh"; fi
fi
echo "Installing the container image. This takes about a minute."
old=$(docker images -q $image)
unused $image
docker load -q -i image.tgz
[ "$old" = "$(docker images -q $image)" ] || [ "$old" = "$(docker images -q unoq-dsp:before-studio)" ] || docker rmi "$old" >/dev/null 2>&1 || true
rm -rf $bricks/dsp
mkdir -p $bricks "$apps"
cp -r bricks/dsp $bricks/
for f in $(cd apps && find . -type f ! -name app.yaml) $(cd apps && find . -name app.yaml); do # only files of this package, their names have no spaces. All others are the user's and are never touched
	to=$apps/$f from=apps/$f
	if [ ! -e "$kept/apps/$f" ] && ! grep -qxF "$f" "$kept/new"; then
		if [ -e "$to" ]; then
			mkdir -p "$kept/apps/$(dirname "$f")"
			cp -p "$to" "$kept/copy"
			mv "$kept/copy" "$kept/apps/$f"
		else
			echo "$f" >>"$kept/new"
		fi
	fi
	mkdir -p "$(dirname "$to")"
	cp "$from" "$kept/copy"
	case $f in */app.yaml) # what the user has chosen in App Lab
		sound=$(sed -n 's/#.*//; s/^ *ONBOARD_SOUND: *//p' "$to" 2>/dev/null | head -n 1 | tr -d "\"' \r" | tr A-Z a-z)
		case $sound in ask | on | off) sed -i "s/^\( *ONBOARD_SOUND:\).*/\1 \"$sound\"/" "$kept/copy" ;; esac ;;
	esac
	mv "$kept/copy" "$to"
done
# The Mixer and Beat the Board were apps of their own. DSP Studio has them now: they step aside, and the music, marks and recordings come over
mkdir -p "$kept/whole"
start=$(arduino-app-cli properties get default 2>/dev/null || true) # before they go: it does not name an app that is not there
for app in mixer beat-the-board; do
	if [ -d "$apps/$app" ] && grep -q embeddedandroid:dsp "$apps/$app/app.yaml" 2>/dev/null && [ ! -e "$kept/whole/$app" ]; then mv "$apps/$app" "$kept/whole/$app"; fi
done
for part in music recordings do-not-ask keep-playing; do
	if [ -e "$kept/whole/mixer/$part" ] && [ ! -e "$apps/studio/$part" ]; then mv "$kept/whole/mixer/$part" "$apps/studio/$part"; fi
done
for app in mixer beat-the-board; do
	[ ! -e "$apps/$app" ] || continue
	case $start in *"$apps/$app" | *"$apps/$app"[!A-Za-z0-9_.-]*) arduino-app-cli properties set default "$apps/studio" >/dev/null 2>&1 || true ;; esac
done
sync
echo "DSP Studio is installed. Open it in App Lab and click Run."
