@echo off
REM Copy the LIVE nexarm skill on THIS machine back into the repo, so skill edits
REM travel with the code (repo -> next machine -> install). This is the opposite
REM direction of the install step in README.md.
REM Review the result with `git diff -- hermes`, then commit and push.
setlocal
cd /d "%~dp0"
set "SRC=%LOCALAPPDATA%\hermes\skills\embedded\nexarm"
set "DST=%~dp0skills\embedded\nexarm"
if not exist "%SRC%\SKILL.md" (
  echo No live nexarm skill found at "%SRC%" on this machine.
  echo Install it first:  robocopy "%~dp0skills" "%LOCALAPPDATA%\hermes\skills" /E
  pause
  exit /b 1
)
robocopy "%SRC%" "%DST%" /E /XD __pycache__ /XF *.pyc
echo.
echo Repo copy refreshed from %SRC%
echo Review with:  git diff -- hermes
pause
