#!/usr/bin/env bash
# Joins the recorded clips with the narration into one 1080p MP4.
set -euo pipefail

cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

command -v jq >/dev/null || { echo "jq is required" >&2; exit 1; }

DONE_VIDEO_HOME="${DONE_VIDEO_HOME:-$HOME/.done-video}"
if [ -z "${PYTHON:-}" ] && [ -x "$DONE_VIDEO_HOME/.venv/bin/python" ]; then
  PYTHON="$DONE_VIDEO_HOME/.venv/bin/python"
fi
PYTHON="${PYTHON:-./.venv/bin/python}"

if [ "${AVATAR_DIR:-}" = off ]; then
  avatar=""
elif [ -n "${AVATAR_DIR+x}" ]; then
  [ -d "$AVATAR_DIR" ] || { echo "AVATAR_DIR $AVATAR_DIR is not a directory" >&2; exit 1; }
  avatar=$AVATAR_DIR
elif [ -d "$DONE_VIDEO_HOME/avatar" ]; then
  avatar="$DONE_VIDEO_HOME/avatar"
else
  avatar=""
fi

if [ -f clicks/click-source.wav ]; then
  cp clicks/click-source.wav "$work/click.wav"
else
  # The mouse switch makes a softer, higher sound on release.
  ffmpeg -v error -y -f lavfi -i "anoisesrc=r=44100:d=0.018:seed=42" \
    -filter_complex "highpass=f=1500,asplit[down][up];
      [down]bandpass=f=3200:t=q:w=2,afade=t=out:d=0.018:curve=qua[press];
      [up]bandpass=f=4600:t=q:w=3,afade=t=out:d=0.012:curve=qua,adelay=85[release];
      [press][release]amix=inputs=2:weights='1 0.55':normalize=0" \
    -ar 44100 -ac 2 "$work/click.wav"
fi

# The outcome cues are synthesised rather than sampled, so they are built here
# instead of being carried in the repo.
if [ ! -f clicks/win.wav ] || [ ! -f clicks/lose.wav ]; then
  "$PYTHON" stingers.py
fi

secs_to_ms() { awk -v s="$1" 'BEGIN { printf "%d", s * 1000 }'; }

# Recorded timings are on Node's clock; this moves them onto the video's.
"$PYTHON" calibrate.py intro before after
node cards.mjs >/dev/null

# Each narration line is placed at the offset the recorder measured for its
# beat, not at the sum of the lines before it. An action that runs longer than
# its line (typing, waiting for the crash) stretches the video beat, and
# concatenating would let the audio drift a little further ahead on each one.
build_segment() {
  local name=$1
  local timeline="clips/$name.timeline.calibrated.json"
  [ -f "$timeline" ] || { echo "missing $timeline — run calibrate.py" >&2; exit 1; }

  # Every clip opens on a blank page while the sync marker is flashed and the
  # app loads. That is dead air with nothing to hear or see, so the video starts
  # shortly before the first line instead and every timing shifts with it.
  local trim
  trim=$(jq -r '[(.beats[0].start - 0.4), 0] | max' "$timeline")

  local -a inputs=(-ss "$trim" -i "clips/$name.webm")
  local -a filters=()
  local speech="" clicks=""
  local nspeech=0 nclicks=0
  local idx=1

  while read -r id start; do
    local ms; ms=$(secs_to_ms "$(awk -v s="$start" -v t="$trim" 'BEGIN{print s - t}')")
    inputs+=(-i "audio/${id}_000.wav")
    filters+=("[$idx:a]aresample=44100,aformat=channel_layouts=stereo,adelay=${ms}|${ms}[n$idx]")
    speech+="[n$idx]"
    nspeech=$((nspeech + 1)); idx=$((idx + 1))
  done < <(jq -r '.beats[] | "\(.id) \(.start)"' "$timeline")

  while read -r at; do
    local ms; ms=$(secs_to_ms "$(awk -v s="$at" -v t="$trim" 'BEGIN{print s - t}')")
    inputs+=(-i "$work/click.wav")
    filters+=("[$idx:a]aresample=44100,aformat=channel_layouts=stereo,adelay=${ms}|${ms}[n$idx]")
    clicks+="[n$idx]"
    nclicks=$((nclicks + 1)); idx=$((idx + 1))
  done < <(jq -r '.clicks[]' "$timeline")

  # Outcome stingers ride with the narration rather than the clicks: they are
  # meant to be heard, not felt.
  while read -r kind at; do
    local ms; ms=$(secs_to_ms "$(awk -v s="$at" -v t="$trim" 'BEGIN{print s - t}')")
    inputs+=(-i "clicks/$( [ "$kind" = fail ] && echo lose || echo win ).wav")
    filters+=("[$idx:a]aresample=44100,aformat=channel_layouts=stereo,adelay=${ms}|${ms},volume=0.5[n$idx]")
    speech+="[n$idx]"
    nspeech=$((nspeech + 1)); idx=$((idx + 1))
  done < <(jq -r '.stingers // [] | .[] | "\(.kind) \(.at)"' "$timeline")

  local graph="[0:v]scale=1920:1080:flags=lanczos,fps=30:start_time=0"
  if jq -e '.cursor | length > 0' "$timeline" >/dev/null; then
    local card=before
    if [ "$name" = after ]; then card=after; fi
    # Each 80px pose has its tip at (24, 24). A marker without coordinates hides it.
    jq -r --argjson trim "$trim" '
      .cursor[] |
      ([.at - $trim, 0] | max) as $t |
      (((.x // -1) * 1920 | round) - 24) as $x |
      (((.y // -1) * 1080 | round) - 24) as $y |
      (if .pressed then 80 else 0 end) as $pose |
      "\($t) overlay@pointer x \($x), overlay@pointer y \($y), crop@pose y \($pose);"
    ' "$timeline" > "$work/$name.cmd"
    inputs+=(-loop 1 -framerate 30 -i "cards/cursor-$card.png")
    graph+="[screen];[$idx:v]sendcmd=f='$work/$name.cmd',crop@pose=80:80:0:0[pointer];"
    graph+="[screen][pointer]overlay@pointer=x=-80:y=-80:shortest=1"
    idx=$((idx + 1))
  fi
  while read -r key start duration; do
    inputs+=(-loop 1 -framerate 30 -t "$duration" -i "cards/keycap-$name-$key.png")
    graph+="[base$key];[$idx:v]format=rgba,fade=in:d=0.1:alpha=1,"
    graph+="fade=out:st=$(awk -v d="$duration" 'BEGIN {print d-0.2}'):d=0.2:alpha=1,"
    graph+="setpts=PTS+($start)/TB[cap$key];"
    graph+="[base$key][cap$key]overlay=x=(W-w)/2:y=H-h-110:eof_action=pass"
    idx=$((idx + 1))
  done < <(jq -r --argjson trim "$trim" '.keycaps | to_entries[] | "\(.key) \(.value.at - $trim) \(.value.duration // 0.9)"' "$timeline")
  if [ -n "$avatar" ]; then
    "$PYTHON" avatar.py "$avatar" "$name" "$trim" "$work/$name-avatar.mov"
    inputs+=(-i "$work/$name-avatar.mov")
    graph+="[bg];[bg][$idx:v]overlay=x=0:y=H-h-32"
  fi
  graph+="[v];$(IFS=';'; echo "${filters[*]}");"
  # Normalise the narration on its own. Running loudnorm across the whole mix
  # rides the gain up around a click sitting in silence, which is how a "subtle"
  # click ends up near full scale.
  graph+="${speech}amix=inputs=${nspeech}:normalize=0:dropout_transition=0,"
  graph+="loudnorm=I=-16:TP=-1.5:LRA=11,aresample=44100,asetpts=N/SR/TB[speech];"
  if [ "$nclicks" -gt 0 ]; then
    graph+="${clicks}amix=inputs=${nclicks}:normalize=0:dropout_transition=0,"
    # ~18 dB under the narration peaks: audible on laptop speakers without
    # competing with the voice.
    # Peaks near the narration's average level: clearly there, never on top of
    # the voice. Raise toward 0.5 for a firmer click, drop to 0.12 to soften.
    graph+="volume=0.25[clicks];"
    # A click landing on a loud syllable summed close to full scale, so the mix
    # is limited rather than trusted.
    graph+="[speech][clicks]amix=inputs=2:normalize=0:dropout_transition=0,"
    graph+="alimiter=limit=0.94:level=disabled,apad[a]"
  else
    graph+="[speech]apad[a]"
  fi

  ffmpeg -v error -y "${inputs[@]}" \
    -filter_complex "$graph" -map '[v]' -map '[a]' -shortest \
    -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p \
    -c:a pcm_s16le -ar 44100 -ac 2 "$work/$name.mov"
}

build_segment intro
build_segment before
build_segment after

card() {
  local out=$1 png=$2
  ffmpeg -v error -y -loop 1 -t 2.2 -i "$png" \
    -f lavfi -t 2.2 -i "anullsrc=channel_layout=stereo:sample_rate=44100" \
    -vf "fps=30,format=yuv420p" \
    -c:v libx264 -preset slow -crf 20 -c:a pcm_s16le "$out"
}

card "$work/card-before.mov" cards/card-before.png
card "$work/card-after.mov" cards/card-after.png

for part in intro card-before before card-after after; do
  printf "file '%s'\n" "$work/$part.mov" >>"$work/parts.txt"
done

out="${OUT_NAME:-done-video}.mp4"
ffmpeg -v error -y -f concat -safe 0 -i "$work/parts.txt" -c:v copy -c:a aac -b:a 160k "$out"
echo "wrote $PWD/$out"
ffprobe -v error -show_entries format=duration:stream=width,height,codec_name \
  -of default=noprint_wrappers=1 "$out"
