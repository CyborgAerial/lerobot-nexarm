@echo off
REM Voice control for the NexArm: mic -> Vosk (offline) -> speak -> dashboard HTTP.
REM Needs the dashboard running in another window (run_dashboard.bat).
REM Ctrl+C to stop. Options: --list-mics, --probe-mic, --text "next arm status",
REM --voice "Microsoft Zira Desktop", --no-confirm, --mute
cd /d C:\Users\bon3z\lerobot-nexarm
C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
python web\voice.py %*
pause
