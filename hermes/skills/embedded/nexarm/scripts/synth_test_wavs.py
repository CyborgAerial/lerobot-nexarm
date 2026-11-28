r"""Speak a phrase list into 16 kHz mono wavs with Windows SAPI (exactly what Vosk wants).

Copy templates/voice_phrases.txt somewhere writable, then from the clone dir:

  C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
  python scripts\synth_test_wavs.py voice_phrases.txt outputs\voicewavs
  python web\voice.py --scan outputs\voicewavs

Why bother: the offline Vosk model mishears this rig's vocabulary in stable,
repeatable ways ("nexarm" -> "next arm", "pose" -> "impose", "teleop" -> "telling
op", "torque" -> "york"), and those real transcripts are what web/voice.py's
phrase table is built and regression-tested from. Synthesising them makes the
corpus reproducible without a microphone; --scan then prints transcript + intent +
score for every wav.

Two PowerShell traps this script already handles:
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


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: synth_test_wavs.py <phrases.txt> <outdir> [SAPI voice name]")
        print("voices on this PC: Microsoft David Desktop, Zira, Helena, Hortense")
        return 2
    phr, out = sys.argv[1], sys.argv[2]
    voice = sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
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
