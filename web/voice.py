#!/usr/bin/env python
"""NexArm voice control — speak commands, the arm obeys.

Half-duplex voice front-end for the arm. It NEVER opens COM6 itself: every
action is a POST to the already-running dashboard backend (web/server.py), so
the backend's serial lock still guarantees one arm command at a time. Voice is
just another client of the same safe surface the browser UI uses.

Pipeline:  mic -> Vosk (offline, small en-us) -> wake + intent match -> confirm
-> dashboard HTTP -> spoken result.  TTS is the platform's own engine: Windows
SAPI through a long-lived PowerShell child, or espeak-ng / espeak / spd-say on
Linux and `say` on macOS (no pip installs either way; `--mute` for console only).

Safety rules kept from the skill / dashboard:
  * every arm-moving command is spoken back and needs a "yes" (use --no-confirm
    to drop the gate),
  * `stop` / `abort` / `emergency stop` work with or without the wake word and
    cancel the running job immediately,
  * "run the policy" refuses to start unless the arm is within POSE_TOL of the
    recorded pick3 start pose (say "next arm go home" first),
  * only the named poses in the dashboard can be commanded, never raw ticks,
  * "open gripper" / "close gripper" move the JAWS ONLY — the arm holds the pose
    it is in (that is what lets you drop a tool into the jaws).

Examples:
  python web/voice.py                     # live listening loop
  python web/voice.py --list-mics         # show input devices
  python web/voice.py --probe-mic         # 3 s level test (is the mic alive?)
  python web/voice.py --text "next arm status"      # parser only, no HTTP
  python web/voice.py --scan testwavs/    # parse every wav in a folder
  python web/voice.py --wav cmd.wav       # recognize one wav and dispatch it
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

WEB = Path(__file__).resolve().parent
REPO = WEB.parent
DEFAULT_MODEL = REPO / "models" / "vosk-model-small-en-us-0.15"
DEFAULT_DASH = "http://127.0.0.1:8000"
SR = 16000              # what Vosk wants
BLOCK = 8000            # 0.5 s of audio per recognizer chunk
POSE_TOL = 400          # ticks: how far from the recorded start is "close enough"
# Default TTS voice. Linux espeak-ng names are language+accent codes; "en-gb"
# is a plainer British voice than the unmarked default (which is male US-ish).
# Windows takes SAPI names instead ("Microsoft Zira Desktop"), so leave it None
# there and let SAPI pick the system default rather than pass an invalid name.
DEFAULT_TTS_VOICE = None if os.name == "nt" else "en-gb"
HOME = {"pan": 2355, "lift": 1518, "elbow": 994, "wflex": 2592, "wroll": 2414, "grip": 1195}
SHORT = {"shoulder_pan": "pan", "shoulder_lift": "lift", "elbow_flex": "elbow",
         "wrist_flex": "wflex", "wrist_roll": "wroll", "gripper": "grip"}

LOG_PATH = WEB / "voice.log"


def log(msg: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    print(f"[{stamp}] {msg}", flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# dashboard client                                                             #
# --------------------------------------------------------------------------- #
def api(method: str, path: str, body: dict | None = None,
        dash: str = DEFAULT_DASH, timeout: float = 10.0) -> tuple[dict, int]:
    url = dash.rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace")), r.status
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace")), e.code
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}"}, e.code
    except Exception as e:
        return {"ok": False, "error": f"dashboard unreachable ({e})"}, 0


# --------------------------------------------------------------------------- #
# speech out: Windows SAPI in one long-lived PowerShell child, or a CLI engine   #
# (espeak-ng / espeak / spd-say on Linux, `say` on macOS)                        #
# --------------------------------------------------------------------------- #
_PS_TTS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.Rate = {rate}
$s.Volume = {volume}
{voice_line}
[Console]::Out.WriteLine('READY'); [Console]::Out.Flush()
while ($true) {{
  $l = [Console]::In.ReadLine()
  if ($null -eq $l) {{ break }}
  if ($l.Trim().Length -eq 0) {{ continue }}
  try {{ $s.Speak($l) }} catch {{ }}
  [Console]::Out.WriteLine('SPOKEN'); [Console]::Out.Flush()
}}
"""


class Speaker:
    """Speaks a line and blocks until it finished (keeps the mic honest).

    Windows uses one long-lived PowerShell/SAPI child and waits for its SPOKEN
    marker. Linux/macOS use a CLI synthesiser, which already blocks until the
    audio device is done: espeak-ng, then espeak, then spd-say -w, then `say`.
    With none installed it degrades to console-only instead of failing.
    """

    def __init__(self, voice: str | None = DEFAULT_TTS_VOICE, rate: int = 1, off: bool = False,
                 volume: int = 200):
        self.off = off
        self.proc: subprocess.Popen | None = None
        self.q: queue.Queue[str] = queue.Queue()
        self.listener: "Listener | None" = None
        self.cmd: list[str] | None = None       # non-Windows synthesiser
        self.mode = "off" if off else "console"
        if off:
            return

        if os.name != "nt":
            for cand in (["espeak-ng"], ["espeak"], ["spd-say", "-w"], ["say"]):
                if shutil.which(cand[0]):
                    self.cmd = cand + ([voice] if voice and cand[0] in ("espeak-ng", "espeak") else [])
                    if cand[0] in ("espeak-ng", "espeak"):
                        # espeak's own default (100 = 0 dB-ish on this box, mean
                        # about -21 dB) sounds quiet next to everything else on
                        # the machine; 200 is its maximum and measured ~+5 dB.
                        self.cmd += ["-a", str(max(0, min(200, volume)))]
                    if rate != 1 and cand[0] in ("espeak-ng", "espeak"):
                        self.cmd += ["-s", str(max(80, 175 + 12 * rate))]
                    self.mode = "cli"
                    log(f"tts: {cand[0]}{' -> ' + voice if voice else ''}")
                    return
            log("tts: no espeak-ng/espeak/spd-say/say found — console only "
                "(install one: sudo apt install espeak-ng)")
            return

        script = _PS_TTS.format(rate=rate, volume=volume,
                                voice_line=f"$s.SelectVoice('{voice}')" if voice else "")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", script],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", bufsize=1, creationflags=flags)
            threading.Thread(target=self._reader, daemon=True).start()
            if self.q.get(timeout=15) != "READY":
                raise RuntimeError("tts child did not report READY")
            self.mode = "sapi"
        except Exception as e:                                  # noqa: BLE001
            log(f"tts: disabled ({e}) — console only")
            self.proc = None

    def _reader(self):
        try:
            for line in self.proc.stdout:
                self.q.put(line.strip())
        except Exception:
            pass

    def attach(self, listener: "Listener") -> None:
        """Hand the speaker the mic so it can mute it while talking (half duplex)."""
        self.listener = listener

    def say(self, text: str) -> None:
        log(f"say: {text}")
        lis = self.listener
        if lis is not None:
            lis.pause()
        try:
            if self.off:
                return
            if self.mode == "cli" and self.cmd:
                try:
                    subprocess.run(self.cmd + [text.replace("\n", " ")], timeout=60,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:                          # noqa: BLE001
                    log(f"tts: {self.cmd[0]} failed ({e})")
                return
            if self.proc is None:
                return
            try:
                self.proc.stdin.write(text.replace("\n", " ") + "\n")
                self.proc.stdin.flush()
            except Exception as e:                              # noqa: BLE001
                log(f"tts: write failed ({e})")
                self.proc = None
                return
            deadline = time.time() + 5.0 + 0.12 * len(text)
            while time.time() < deadline:
                try:
                    if self.q.get(timeout=max(0.05, deadline - time.time())) == "SPOKEN":
                        return
                except queue.Empty:
                    break
            log("tts: no SPOKEN marker (kept going)")
        finally:
            if lis is not None:
                lis.resume()

    def close(self):
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


# --------------------------------------------------------------------------- #
# speech in (sounddevice + Vosk)                                               #
# --------------------------------------------------------------------------- #
class Listener:
    def __init__(self, model_path: Path, device=None, grammar: list[str] | None = None,
                 verbose: bool = False, level: bool = False):
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model, SetLogLevel

        self.sd = sd
        SetLogLevel(-1)
        if not Path(model_path).exists():
            raise SystemExit(f"vosk model not found: {model_path}")
        self.model = Model(str(model_path))
        self.grammar = grammar
        self.verbose = verbose
        self.level = level
        self.samplerate = SR
        self._last_level = 0.0
        self.opened = False
        self.rec = self._recognizer()

        # MME often refuses 16 kHz; fall back to the device rate and resample.
        last = None
        for rate in (SR, 48000, 44100):
            try:
                self.stream = sd.RawInputStream(
                    samplerate=rate, blocksize=int(BLOCK * rate / SR), dtype="int16",
                    channels=1, device=device, latency="low")
                self.samplerate = rate
                break
            except Exception as e:                              # noqa: BLE001
                last = e
        else:
            raise SystemExit(f"could not open mic {device!r}: {last}")

    def _recognizer(self):
        from vosk import KaldiRecognizer
        rec = KaldiRecognizer(self.model, SR)
        if self.grammar:
            rec = KaldiRecognizer(self.model, SR, json.dumps(self.grammar))
        return rec

    # -- lifecycle ---------------------------------------------------------- #
    def open(self):
        self.opened = True
        self.stream.start()

    def close(self):
        self.opened = False
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass

    def pause(self):
        if not self.opened:
            return
        try:
            self.stream.stop()
        except Exception:
            pass

    def resume(self):
        """Restart the mic and throw away the speaker's tail so it is not heard."""
        self.rec.Reset()
        if not self.opened:
            return
        try:
            self.stream.start()
        except Exception:
            return
        t0 = time.time()
        while time.time() - t0 < 0.6:
            avail = self.stream.read_available
            if avail <= 0:
                break
            self.stream.read(min(avail, 8 * BLOCK))
            time.sleep(0.02)
        self.rec.Reset()

    # -- read --------------------------------------------------------------- #
    def _feed(self, raw: bytes) -> str | None:
        if self.level:
            import numpy as np
            a = np.frombuffer(raw, dtype="<i2").astype("float32")
            rms = float((a ** 2).mean() ** 0.5) if a.size else 0.0
            now = time.time()
            if now - self._last_level > 1.0:
                self._last_level = now
                print(f"    [mic] level {rms:7.1f}", flush=True)
        if self.rec.AcceptWaveform(raw):
            txt = json.loads(self.rec.Result()).get("text", "").strip()
            return txt or None
        if self.verbose:
            p = json.loads(self.rec.PartialResult()).get("partial", "").strip()
            if p:
                print(f"\r    [hear] {p:<60}", end="", flush=True)
        return None

    def read_utterance(self, timeout: float | None = None) -> str | None:
        """Block until Vosk returns a final chunk of speech (or timeout)."""
        t0 = time.time()
        while True:
            if timeout is not None and time.time() - t0 > timeout:
                self.rec.Reset()
                return None
            avail = self.stream.read_available
            if avail >= int(BLOCK * self.samplerate / SR):
                data, _ = self.stream.read(min(avail, 8 * int(BLOCK * self.samplerate / SR)))
                raw = bytes(data)
                if self.samplerate != SR:
                    import numpy as np
                    a = np.frombuffer(raw, dtype="<i2").astype("float32")
                    n = int(len(a) * SR / self.samplerate)
                    if n <= 0:
                        continue
                    x = np.linspace(0.0, len(a) - 1.0, n)
                    res = np.interp(x, np.arange(len(a)), a).astype("<i2")
                    raw = res.tobytes()
                txt = self._feed(raw)
                if txt:
                    return txt
            else:
                time.sleep(0.02)

    def transcript_of_wav(self, path: Path) -> str:
        w = wave.open(str(path), "rb")
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        if ch != 1 or width != 2:
            raise SystemExit(f"{path.name}: need 16-bit mono wav, got {ch}ch/{width*8}bit")
        import numpy as np
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32")
        if rate != SR:
            n = int(len(a) * SR / rate)
            a = np.interp(np.linspace(0.0, len(a) - 1.0, n), np.arange(len(a)), a)
        raw = a.astype("<i2").tobytes()
        rec = self._recognizer()
        out = []
        step = BLOCK * 2
        for i in range(0, len(raw) + step, step):
            chunk = raw[i:i + step]
            if chunk and rec.AcceptWaveform(chunk):
                out.append(json.loads(rec.Result()).get("text", "").strip())
        out.append(json.loads(rec.FinalResult()).get("text", "").strip())
        return " ".join(x for x in out if x)


# --------------------------------------------------------------------------- #
# intent parsing                                                               #
# --------------------------------------------------------------------------- #
STOP = {"the", "a", "an", "please", "to", "my", "your", "s", "uh", "um", "ok", "okay",
        "hey", "hi", "hello", "ah", "at", "for", "me", "i", "you", "can", "could",
        "would", "and", "just", "now"}
WAKE_HEADS = {"next", "nex", "nexarm", "nextarm", "nexarms", "nextarms", "nexorms"}
WAKE_TAILS = {"arm", "arms", "army", "are", "our", "or", "all", "arm's"}


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", text.lower())).strip()


def _terms(text: str) -> list[str]:
    return [t for t in norm(text).split() if t not in STOP]


def score(text: str, key: str) -> float:
    t, k = _terms(text), _terms(key)
    if not t or not k:
        return 0.0
    ts, ks = " ".join(t), " ".join(k)
    if ts == ks:
        return 1.0
    seq = difflib.SequenceMatcher(None, ts, ks).ratio()
    seq = max(seq, difflib.SequenceMatcher(None, ts.replace(" ", ""),
                                           ks.replace(" ", "")).ratio())
    aligned = sum(max(_tok_sim(x, y) for y in t) for x in k) / len(k)
    return 0.45 * seq + 0.55 * aligned


def _tok_sim(a: str, b: str) -> float:
    """How much one token looks/sounds like another ('pose' vs 'impose')."""
    if a == b:
        return 1.0
    if len(a) >= 3 and (a in b or b in a):
        return 0.88
    return 0.9 * difflib.SequenceMatcher(None, a, b).ratio()


class Cmd:
    def __init__(self, name: str, keys: list[str], kind: str, method: str, path: str,
                 body: dict | None = None, ask: str | None = None, hint: str = ""):
        self.name, self.keys, self.kind = name, keys, kind
        self.method, self.path, self.body = method, path, body
        self.ask = ask            # confirmation sentence for kind == "motion"
        self.hint = hint

    def match(self, text: str) -> tuple[float, str]:
        best = (0.0, "")
        for k in self.keys:
            s = score(text, k)
            if s > best[0]:
                best = (s, k)
        return best


COMMANDS: list[Cmd] = [
    Cmd("status", ["status", "report", "what is your status", "how are you", "state",
                   "what is going on", "everything all right"],
        "query", "GET", "/api/status", hint="ports, cameras, current job"),
    Cmd("pose", ["pose", "position", "joint positions", "where are you", "read the arm",
                 "arm position", "ticks"],
        "query", "POST", "/api/pose", hint="read follower joint ticks"),
    Cmd("snapshot", ["snapshot", "take a snapshot", "take a picture", "picture", "photo",
                     "look at the mat", "camera check", "take a shot"],
        "safe", "POST", "/api/snapshot", hint="grab one front+wrist still"),
    Cmd("dryrun", ["dry run", "dryrun", "preview", "check the policy", "test run",
                   "policy preview", "what would you do"],
        "safe", "POST", "/api/dryrun", hint="policy preview, no arm motion"),
    Cmd("hold", ["hold", "hold position", "stay", "freeze", "keep still", "stay there",
                 "do not move"],
        "safe", "POST", "/api/hold", hint="keep current pose, no goal written"),
    Cmd("teleop_on", ["teleop on", "teleop", "take control", "manual control", "follow me",
                      "leader on", "hand control", "let me drive"],
        "safe", "POST", "/api/teleop", {"on": True}, hint="leader arm drives the follower"),
    Cmd("teleop_off", ["teleop off", "stop following", "let go of teleop", "manual off",
                       "release control", "stop teleop", "hands off"],
        "safe", "POST", "/api/teleop", {"on": False}, hint="stop the teleop job"),
    Cmd("home", ["go home", "home pose", "pickup home", "pick up home pose", "go to start",
                 "go to the start pose", "reset position", "park it", "go to pickup home"],
        "motion", "POST", "/api/goto", {"pose": "pickup_home"},
        ask="Move to the pickup home pose?", hint="stepped move to the recorded start"),
    Cmd("rollout", ["pick up the screwdriver", "run the policy", "run rollout", "rollout",
                    "do the pick", "grab the screwdriver", "run the pick",
                    "pick up the tool", "start the policy"],
        "motion", "POST", "/api/rollout",
        ask="Run the pick-up-the-screwdriver policy? The arm will move.",
        hint="trained ACT rollout on the pick3 checkpoint"),
    Cmd("gripper_open", ["open gripper", "open the gripper", "open the jaws", "open jaws",
                         "open the claw", "open the claws", "spread the jaws",
                         "gripper open", "jaws open"],
        "motion", "POST", "/api/gripper", {"action": "open"},
        ask="Open the gripper? Only the jaws move; the arm holds its pose.",
        hint="jaws apart, arm keeps its pose (drop a tool in)"),
    Cmd("gripper_close", ["close gripper", "close the gripper", "close the jaws", "close jaws",
                          "shut the jaws", "shut the gripper", "close the claw",
                          "close the claws", "gripper closed", "jaws closed",
                          "clamp it", "grip it"],
        "motion", "POST", "/api/gripper", {"action": "close"},
        ask="Close the gripper? The jaws drive together and squeeze whatever is between them.",
        hint="jaws together, arm keeps its pose (grip the tool)"),
    Cmd("release", ["release", "release torque", "go limp", "let it drop", "drop the arm",
                    "relax the arm", "release the arm", "turn off torque", "let go"],
        "motion", "POST", "/api/release",
        ask="Release torque? The arm will go limp and fall.", hint="follower goes limp"),
]

ABORT = ["stop", "stop stop", "abort", "cancel", "halt", "emergency stop",
         "stop the arm", "kill it", "stop it"]
BAREWORD_ABORT = {"stop", "abort", "cancel", "halt", "stop stop", "stop it", "kill it"}
YES_TOK = {"yes", "yeah", "yep", "yup", "yea", "confirm", "confirmed", "correct",
           "affirmative", "sure", "right"}
NO_TOK = {"no", "nope", "nah", "negative", "cancel", "stop", "abort", "dont", "don"}
NO_PHRASES = ["do not", "not now", "never mind", "no thanks", "do not do it"]
YES_PHRASES = ["do it", "go ahead", "go for it", "that is right", "sounds good"]


def strip_wake(text: str) -> tuple[str, bool]:
    """Split off the wake word ('nexarm' — Vosk hears it as 'next arm'/'next are')."""
    toks = norm(text).split()
    for i in range(0, min(4, len(toks))):
        if toks[i] in WAKE_HEADS:
            rest = toks[i + 1:]
            if rest and rest[0] in WAKE_TAILS:
                rest = rest[1:]
            return " ".join(rest), True
    return " ".join(toks), False


class Match:
    def __init__(self, name: str, text: str, score: float, key: str, arg: dict | None = None):
        self.name, self.text, self.score, self.key, self.arg = name, text, score, key, arg

    def __repr__(self):
        return f"<{self.name} {self.score:.2f} via {self.key!r}>"


def parse(text: str, no_wake: bool = False, min_score: float = 0.62) -> Match | None:
    """Return a Match, or None when the utterance is not for us / not understood."""
    raw = " ".join(norm(text).split())
    if not raw:
        return None

    rest, had_wake = strip_wake(text)

    def _abort_candidate(body: str) -> Match | None:
        for a in ABORT:
            s = score(body, a)
            if s >= 0.86:
                return Match("stop", raw, s, a)
        return None

    if not had_wake:
        # "stop" must work even without the wake word — it is the panic word.
        if raw in BAREWORD_ABORT:
            return Match("stop", raw, 1.0, raw)
        hit = _abort_candidate(raw)
        if hit:
            return hit
        if not no_wake:
            return None
        body = raw
    else:
        hit = _abort_candidate(rest)
        if hit:
            return hit
        body = rest

    if not _terms(body):
        return Match("noop", raw, 1.0, "")

    scored = sorted(((c.match(body)[0], c.name, c.match(body)[1]) for c in COMMANDS),
                    reverse=True)
    best_s, best_name, best_key = scored[0]
    if best_s < min_score:
        return None
    return Match(best_name, raw, best_s, best_key)


def yes_no(text: str) -> str | None:
    """Read a short confirmation answer. A 'no' always beats a 'yes'."""
    t = f" {norm(text)} "
    toks = set(norm(text).split())
    if any(p in t for p in NO_PHRASES) or (toks & NO_TOK):
        return "no"
    if any(p in t for p in YES_PHRASES) or (toks & YES_TOK):
        return "yes"
    return None


# --------------------------------------------------------------------------- #
# speaking results                                                             #
# --------------------------------------------------------------------------- #
def speak_pose(pose: dict) -> str:
    bits = [f"{SHORT.get(k, k)} {v}" for k, v in pose.items()]
    return "Pose: " + ", ".join(bits) + "."


def handle_query(m: Match, dash: str, speaker: Speaker) -> None:
    if m.name == "status":
        st, code = api("GET", "/api/status", dash=dash)
        if code != 200:
            speaker.say(f"Dashboard problem: {st.get('error', code)}")
            return
        job = st.get("job") or {}
        cam = st.get("cams", {})
        busy = (f"Arm is busy with {job.get('name')}." if job.get("running")
                else "Arm is idle.")
        ports = ", ".join(p.split("|")[0] for p in st.get("ports", [])) or "no ports"
        speaker.say(f"Ports {ports}. Follower {st.get('follower')}, leader "
                    f"{st.get('leader')}. Front camera {cam.get('front')}, wrist "
                    f"{cam.get('wrist')}. {busy}")
    elif m.name == "pose":
        st, code = api("POST", "/api/pose", dash=dash)
        if code == 200 and st.get("ok"):
            speaker.say(speak_pose(st["pose"]))
        else:
            speaker.say(f"Pose read failed: {st.get('error', code)}")


def pose_guard(dash: str, speaker: Speaker, override: bool) -> bool:
    """True when it is safe to start the rollout from where the arm stands."""
    if override:
        return True
    st, code = api("POST", "/api/pose", dash=dash, timeout=25)
    if code != 200 or not st.get("ok"):
        speaker.say("I cannot read the arm pose, so I will not run the policy. "
                    "Say next arm pose to check.")
        return False
    live = st["pose"]
    worst_j, worst = "pan", 0
    for long_name, tick in live.items():
        short = SHORT.get(long_name)
        if short in HOME:
            d = abs(int(tick) - HOME[short])
            if d > worst:
                worst_j, worst = short, d
    if worst > POSE_TOL:
        speaker.say(f"The arm is {worst} ticks from the recorded start on {worst_j}. "
                    f"Say: next arm go home. I will not run the policy.")
        return False
    return True


def speak_gripper_result(job: dict, action: str, speaker: Speaker) -> None:
    """Say what the jaws really did.

    The aperture line in the job log is the only way to tell "closed on the tool"
    from "closed on nothing" — the job returns rc 0 either way, so without this
    you would be told the grip worked when the jaws met in mid air.
    """
    tail = job.get("tail") or []
    rc = job.get("rc")
    if rc is None:
        # watch_job returns the job as soon as it stops running, so a missing rc
        # means we gave up waiting (job_timeout) — do not claim success.
        speaker.say("I lost track of the gripper job. Say next arm status to check.")
        return
    ap = None
    for line in tail:
        mm = re.match(r"\s*gripper: \d+ -> (\d+)", line)
        if mm:
            ap = mm.group(1)
            break
    where = f" at {ap}" if ap else ""
    grabbed = any("closed on something" in ln for ln in tail)
    jammed = any("BLOCKED opening" in ln for ln in tail)
    if action == "open":
        if jammed or rc != 0:
            speaker.say(f"The jaws are stuck{where} and would not open. "
                        "Something is caught in them — check the gripper.")
        else:
            speaker.say(f"Jaws open{where}. The arm is still in its pose.")
        return
    if rc != 0:
        speaker.say(f"The gripper stopped with code {rc}{where}. Check the history panel.")
    elif grabbed:
        speaker.say(f"Closed on something{where}. It is gripping it.")
    else:
        # No stall marker means the jaws stopped close to the 2780 goal — that is
        # what EMPTY jaws do, and it is also what a THIN tool (a hemostat handle)
        # does at the same aperture, so do not guess: say where they stopped.
        speaker.say(f"Jaws closed{where}. If the tool is between them, it is holding it.")


def watch_job(job_name: str, dash: str, speaker: Speaker, listener: Listener,
              timeout: float, quiet: bool = False) -> dict | None:
    """Poll the job, keep the mic open, honour 'stop' while the arm is moving.

    Returns the finished job dict (name/rc/tail) so the caller can say something
    more useful than "finished", or None when the wait timed out."""
    t0 = time.time()
    last_note = 0.0
    while time.time() - t0 < timeout:
        st, code = api("GET", "/api/status", dash=dash, timeout=6)
        if code != 200:
            break
        job = st.get("job") or {}
        if not job.get("running"):
            rc = job.get("rc")
            if quiet:
                return job
            if rc in (0, None):
                speaker.say(f"{job_name} finished.")
            else:
                speaker.say(f"{job_name} ended with code {rc}. Check the history panel.")
            return job
        heard = listener.read_utterance(timeout=0.4)
        if heard:
            log(f"hear (while running): {heard!r}")
            if parse(heard) is not None and parse(heard).name == "stop":
                api("POST", "/api/cancel", dash=dash)
                speaker.say("Stopped.")
                return
        if time.time() - last_note > 5:
            log(f"  ...{job_name} running ({time.time() - t0:.0f}s)")
            last_note = time.time()
    log(f"{job_name}: watch timeout (job may still be running)")


# --------------------------------------------------------------------------- #
# dispatch                                                                     #
# --------------------------------------------------------------------------- #
def confirm(m: Cmd, listener: Listener, speaker: Speaker, timeout: float = 8.0) -> bool:
    speaker.say(m.ask + " Say yes to confirm.")
    heard = listener.read_utterance(timeout=timeout)
    if not heard:
        speaker.say("No answer. Cancelled.")
        return False
    log(f"confirm answer: {heard!r}")
    answered = parse(heard)
    if answered is not None and answered.name == "stop":
        speaker.say("Cancelled.")
        return False
    ans = yes_no(heard)                       # a "no" always wins over a "yes"
    if ans == "no":
        speaker.say("Cancelled.")
        return False
    if ans == "yes":
        return True
    speaker.say("I did not hear a clear yes. Cancelled.")
    return False


def dispatch(m: Match, dash: str, speaker: Speaker, listener: Listener | None,
             do_confirm: bool, force_pose: bool, timeout: float) -> None:
    if m.name == "stop":
        api("POST", "/api/cancel", dash=dash)
        api("POST", "/api/teleop", {"on": False}, dash=dash)
        speaker.say("Stopped.")
        return

    cmd = next((c for c in COMMANDS if c.name == m.name), None)
    if cmd is None:
        return

    if cmd.kind == "query":
        handle_query(m, dash, speaker)
        return

    if m.name == "rollout" and not pose_guard(dash, speaker, force_pose):
        return

    if cmd.kind == "motion" and do_confirm and cmd.ask:
        if listener is None or not confirm(cmd, listener, speaker):
            return

    st, code = api(cmd.method, cmd.path, cmd.body, dash=dash, timeout=20)
    if code not in (200, 201) or not st.get("ok"):
        speaker.say(f"{m.name} refused: {st.get('error', code)}")
        log(f"dispatch {m.name} -> HTTP {code} {st}")
        return
    log(f"dispatch {m.name} -> {st.get('message') or st.get('job')}")

    if m.name == "teleop_on":
        speaker.say("Teleop is on. Take the leader arm; say next arm teleop off to stop.")
        return
    if m.name == "snapshot":
        speaker.say("Taking a snapshot.")
    elif m.name == "dryrun":
        speaker.say("Running the dry run. No arm motion.")
    elif m.name == "hold":
        speaker.say("Holding.")
        return
    elif m.name == "teleop_off":
        speaker.say("Teleop off.")
        return
    elif m.name == "home":
        speaker.say("Moving to the pickup home pose.")
    elif m.name == "rollout":
        speaker.say("Running the policy. Say stop to abort.")
    elif m.name == "release":
        speaker.say("Releasing torque. Catch the arm.")
    elif m.name in ("gripper_open", "gripper_close"):
        action = "open" if m.name == "gripper_open" else "close"
        speaker.say("Opening the jaws. The arm stays where it is." if action == "open"
                    else "Closing the jaws. The arm holds its pose.")
        if listener is not None:
            job = watch_job("gripper", dash, speaker, listener, timeout, quiet=True)
            if job is not None:
                speak_gripper_result(job, action, speaker)
        return
    if listener is not None:
        watch_job(m.name, dash, speaker, listener, timeout)


# --------------------------------------------------------------------------- #
# modes                                                                       #
# --------------------------------------------------------------------------- #
def _print_match(text: str, m: Match | None, no_wake: bool) -> None:
    if m is None:
        print(f"  {text!r} -> IGNORED (no wake word or below threshold)")
    elif m.name == "noop":
        print(f"  {text!r} -> wake only (no command)")
    else:
        print(f"  {text!r} -> {m.name}  (score {m.score:.2f}, key {m.key!r})")


def print_commands() -> None:
    print("Say the wake word 'nexarm' (the offline recognizer hears it as "
          "'next arm'), then a command:\n")
    for c in COMMANDS:
        gate = "  [asks first]" if c.kind == "motion" else ""
        print(f"  {c.name:14} {c.hint}{gate}")
        print("               " + " | ".join(f"next arm {k}" for k in c.keys))
    print("\n  stop         cancel the running job and stop teleop  [notice: this one "
          "works as a bare word too]\n    say: next arm stop | stop | abort | emergency stop")


def scan_dir(d: Path, listener: Listener, no_wake: bool) -> None:
    wavs = sorted(list(d.glob("*.wav")))
    print(f"# parsing {len(wavs)} wavs (no dispatch)")
    for w in wavs:
        txt = listener.transcript_of_wav(w)
        _print_match(txt, parse(txt, no_wake=no_wake), no_wake)


def probe_mic(args) -> None:
    import numpy as np
    import sounddevice as sd
    idx = args.mic if args.mic is not None else sd.default.device[0]
    print(sd.query_devices(idx))
    for rate in (16000, 48000, 44100):
        try:
            st = sd.RawInputStream(samplerate=rate, blocksize=rate // 2, dtype="int16",
                                   channels=1, device=idx)
            st.start()
            peak = 0.0
            for _ in range(6):
                data, _ = st.read(rate // 2)
                a = np.frombuffer(bytes(data), dtype="<i2").astype("float32")
                peak = max(peak, float((a ** 2).mean() ** 0.5))
            st.stop()
            st.close()
            print(f"  {rate} Hz OK — 3 s peak RMS {peak:.1f}")
        except Exception as e:                                  # noqa: BLE001
            print(f"  {rate} Hz FAILED: {e}")


def live(args, listener: Listener, speaker: Speaker) -> None:
    speaker.attach(listener)
    if args.no_wake:
        log("WARNING: --no-wake — ordinary conversation can be read as a command. "
            "Only use it in a quiet room with the speaker muted, or with push-to-talk.")
    _, code = api("GET", "/api/status", dash=args.dash, timeout=3)
    if code != 200:
        log(f"WARNING: dashboard not reachable at {args.dash} — start run_dashboard.bat")
        speaker.say("Warning: the arm dashboard is not running. Start the dashboard first, "
                    "then say next arm status.")
    speaker.say("NexArm voice control ready. Say: next arm, then a command. "
                "Say next arm status to check in.")
    log("listening — Ctrl+C to stop")
    listener.open()
    try:
        while True:
            text = listener.read_utterance()          # blocks until speech
            if not text:
                continue
            log(f"hear: {text!r}")
            m = parse(text, no_wake=args.no_wake)
            if m is None:
                if strip_wake(text)[1]:
                    speaker.say("I did not catch that.")
                else:
                    log("  (no wake word — ignored)")
                continue
            if m.name == "noop":
                speaker.say("Yes?")
                continue
            log(f"intent: {m.name} (score {m.score:.2f} via {m.key!r})")
            dispatch(m, args.dash, speaker, listener, not args.no_confirm,
                     args.force_pose, args.job_timeout)
    except KeyboardInterrupt:
        log("voice control off")
    finally:
        listener.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="NexArm voice control (drives web/server.py)")
    ap.add_argument("--dash", default=DEFAULT_DASH, help="dashboard base URL")
    ap.add_argument("--model", default=str(DEFAULT_MODEL), help="vosk model dir")
    ap.add_argument("--mic", type=int, default=None, help="sounddevice input index")
    ap.add_argument("--voice", default=DEFAULT_TTS_VOICE,
                    help='Windows: SAPI voice, e.g. "Microsoft Zira Desktop". '
                         'Linux: espeak voice, e.g. "en-gb" (default), "en-us+f3"')
    ap.add_argument("--rate", type=int, default=1,
                    help="Windows: SAPI rate -10..10. Linux: mapped onto espeak speed")
    ap.add_argument("--volume", type=int, default=200,
                    help="speech loudness 0..200 (espeak amplitude / SAPI volume). "
                         "200 is the default because this box's audio is quiet")
    ap.add_argument("--mute", action="store_true", help="no TTS, console log only")
    ap.add_argument("--no-wake", action="store_true", help="accept commands without the wake word")
    ap.add_argument("--grammar", action="store_true", help="constrain Vosk to the command phrases")
    ap.add_argument("--no-confirm", action="store_true", help="do not ask before moving")
    ap.add_argument("--force-pose", action="store_true", help="skip the rollout start-pose guard")
    ap.add_argument("--job-timeout", type=float, default=60.0, help="seconds to watch a job")
    ap.add_argument("--verbose", action="store_true", help="show live partial transcripts")
    ap.add_argument("--level", action="store_true", help="print mic RMS once a second")
    ap.add_argument("--list-mics", action="store_true")
    ap.add_argument("--commands", action="store_true", help="print the voice cheat sheet")
    ap.add_argument("--probe-mic", action="store_true")
    ap.add_argument("--text", help="parse this text, no audio, no dispatch")
    ap.add_argument("--scan", help="folder of 16k mono wavs: transcribe + parse each")
    ap.add_argument("--wav", help="recognize one wav, then dispatch it")
    ap.add_argument("--no-act", action="store_true", help="never send a request (with --wav)")
    ap.add_argument("--allow-motion", action="store_true",
                    help="let --wav dispatch motion commands (off by default in test modes)")
    args = ap.parse_args()

    if args.list_mics:
        import sounddevice as sd
        print(sd.query_devices())
        return
    if args.commands:
        print_commands()
        return
    if args.probe_mic:
        probe_mic(args)
        return
    if args.text:
        _print_match(args.text, parse(args.text, no_wake=args.no_wake), args.no_wake)
        return

    grammar = None
    if args.grammar:
        grammar = ["next arm " + k for c in COMMANDS for k in c.keys]
        grammar += ["next arm stop", "[unk]"]
    listener = Listener(Path(args.model), device=args.mic, grammar=grammar,
                        verbose=args.verbose, level=args.level)

    if args.scan:
        scan_dir(Path(args.scan), listener, args.no_wake)
        return

    speaker = Speaker(voice=args.voice, rate=args.rate, off=args.mute,
                      volume=args.volume)
    if args.wav:
        txt = listener.transcript_of_wav(Path(args.wav))
        m = parse(txt, no_wake=args.no_wake)
        _print_match(txt, m, args.no_wake)
        if m is None or m.name in (None, "noop"):
            return
        cmd = next((c for c in COMMANDS if c.name == m.name), None)
        if args.no_act:
            print(f"  (no-act) would send {cmd.method if cmd else '?'} "
                  f"{cmd.path if cmd else '?'} {cmd.body if cmd else ''}")
            return
        if cmd and cmd.kind == "motion" and not args.allow_motion:
            print("  motion command blocked in test mode (add --allow-motion to really move)")
            return
        listener.open()
        try:
            dispatch(m, args.dash, speaker, listener, False, args.force_pose, args.job_timeout)
        finally:
            listener.close()
        speaker.close()
        return

    live(args, listener, speaker)
    speaker.close()


if __name__ == "__main__":
    main()
