#!/usr/bin/env bash
# Wake-word / intent test with NO microphone, NO arm and NO HTTP.
#
# espeak-ng speaks each phrase -> 16 kHz mono wav with lead-in silence ->
# the same Vosk model and the same parser the live loop uses. This is the
# Linux counterpart of scripts/synth_test_wavs.py + `--scan` on Windows.
#
#   ./scripts/wake_test_wavs.sh              # default phrases
#   ./scripts/wake_test_wavs.sh my.txt       # one phrase per line
#
# Exit code is 0 even when phrases are misheard: read the transcripts, they
# are the output. Two traps are handled here on purpose:
#   * a child that reads stdin steals a character from the next phrase, so the
#     list is on fd 3 and every child gets </dev/null
#   * Vosk drops the first ~200 ms of a wav, so add 300 ms of silence in front
#   * "next arm" spoken at normal speed is heard as "that some": slower and
#     with a word gap (-s 130 -g 15) is what the recogniser copes with
set -u
cd "$(dirname "$0")/.." || exit 1
PY=${PY:-.venv/bin/python}
[ -x "$PY" ] || PY=python3
command -v espeak-ng >/dev/null || { echo "espeak-ng not installed" >&2; exit 1; }
command -v ffmpeg >/dev/null || { echo "ffmpeg not installed" >&2; exit 1; }

D=${OUTDIR:-$(mktemp -d)}
mkdir -p "$D"
LIST=${1:-}
if [ -z "$LIST" ]; then
  LIST="$D/phrases.txt"
  cat > "$LIST" <<'EOF'
next arm status
next arm
arm status
stop
next arm open the gripper
EOF
fi

i=0
while IFS= read -r phrase <&3; do
  [ -z "$phrase" ] && continue
  i=$((i + 1))
  espeak-ng -v en-gb -a 200 -s 130 -g 15 -w "$D/p$i-raw.wav" "$phrase" </dev/null 2>/dev/null
  ffmpeg -loglevel error -y -i "$D/p$i-raw.wav" \
         -af "adelay=300,apad=pad_dur=0.4" -ac 1 -ar 16000 "$D/p$i.wav" </dev/null
  printf '%-32s -> ' "\"$phrase\""
  "$PY" web/voice.py --wav "$D/p$i.wav" </dev/null 2>&1 \
    | grep -Ev '^\[[0-9]{2}:' | tr -d '\n' | sed 's/^ *//'
  echo
done 3< "$LIST"
echo "wavs kept in $D"
