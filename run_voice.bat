@echo off
REM Voice control for the NexArm: mic -> Vosk (offline) -> spoken reply -> dashboard HTTP.
REM Needs the dashboard running in another window (run_dashboard.bat).
REM Ctrl+C to stop. Useful flags: --commands, --list-mics, --probe-mic,
REM   --text "next arm status", --voice "Microsoft Zira Desktop", --no-confirm, --mute
setlocal
cd /d "%~dp0"
set "CONDA_ROOT=%USERPROFILE%\miniconda3"
if not exist "%CONDA_ROOT%\envs\nexarm\python.exe" (
  echo NexArm conda env not found at "%CONDA_ROOT%\envs\nexarm".
  echo Edit CONDA_ROOT in this file, or follow hermes\SETUP-WINDOWS.md (SETUP-UBUNTU.md on Linux).
  pause
  exit /b 1
)
"%CONDA_ROOT%\envs\nexarm\python.exe" web\voice.py %*
pause
