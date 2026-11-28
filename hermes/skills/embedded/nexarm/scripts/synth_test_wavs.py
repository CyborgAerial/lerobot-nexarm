r"""Speak a phrase list into wav files with the platform's own TTS (Vosk-ready).

Windows: Windows SAPI through PowerShell, written as 16 kHz mono.
Linux/macOS: ``espeak-ng -w`` (or ``espeak -w``), which writes 22.05 kHz mono —
``web/voice.py``'s ``transcript_of_wav`` resamples, so both work with ``--scan``.

Copy templates/voice_phrases.txt somewhere writable, then from the clone dir:

  python scripts/synth_test_wavs.py voice_phrases.txt outputs/voicewavs
  python web/voice.py --scan outputs/voicewavs

Why bother: the offline Vosk model mishears this rig's vocabulary in stable,
repeatable ways ("nexarm" -> "next arm", "pose" -> "impose", "teleop" -> "telling
op", "torque" -> "york"), and those real transcripts are what web/voice.py's
phrase table is built and regression-tested from. Synthesising them makes the
corpus reproducible without a microphone; --scan then prints transcript + intent +
score for every wav.

Two PowerShell traps this script already handles (Windows branch):
  * `powershell -Command "<script>" arg1 arg2` does NOT bind the trailing tokens to
    $args — they are appended to the command text and executed as code ("nexarm:
    The term 'nexarm' is not recognized..."). Pass a phrase FILE, not argv.
  * a str.format template must escape PowerShell braces, numeric format items
    included: ("made {0} wavs" -f $i) has to be written as {{0}}.

Keep this docstring RAW (the r prefix, as on line 1): the Windows paths in it
contain backslash-U, which a normal docstring reads as a unicode escape and dies on
with SyntaxError under Python 3.12.
"""
import os
import shutil
import subprocess
import sys

_PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate = 0
{voice_line}
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$phrases = Get-Content -LiteralPath '{phr}'
$i = 0
foreach ($p in $phrases) {{
  $t = $p.Trim()
  if ($t.Length -eq 0 -or $t.StartsWith('#')) {{ continue }}
  $f = Join-Path '{out}' ('s' + $i.ToString('00') + '.wav')
  $s.SetOutputToWaveFile($f, $fmt)
  $s.Speak($t)
  $i++
}}
$s.Dispose()
Write-Output ("made {{0}} wavs" -f $i)
"""


def _phrases(path):
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            t = line.strip()
            if t and not t.startswith("#"):
                yield t


def _synth_cli(phr, out, voice):
    """Linux/macOS: espeak-ng -w, else espeak -w."""
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        print("no espeak-ng/espeak found — sudo apt install espeak-ng")
        return 1
    n = 0
    for t in _phrases(phr):
        wav = os.path.join(out, f"s{n:02d}.wav")
        cmd = [exe, "-w", wav] + (["-v", voice] if voice else []) + [t]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        n += 1
    print(f"made {n} wavs with {os.path.basename(exe)}")
    return 0


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: synth_test_wavs.py <phrases.txt> <outdir> [voice]")
        print("  Windows voices: Microsoft David Desktop, Zira, Helena, Hortense")
        print("  Linux voices  : en-us, en-gb, en-gb+f3 ... (espeak-ng --voices)")
        return 2
    phr, out = sys.argv[1], sys.argv[2]
    voice = sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)

    if os.name != "nt":
        return _synth_cli(phr, out, voice)

    script = _PS.format(
        voice_line=f"$s.SelectVoice('{voice}')" if voice else "",
        phr=os.path.abspath(phr),
        out=os.path.abspath(out),
    )
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True)
    print((r.stdout or "").strip() or (r.stderr or "").strip()[:400])
    if r.returncode != 0:
        print(f"(powershell exit {r.returncode})")
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
