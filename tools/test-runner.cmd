@echo off
py -3 "%~dp0test-runner.py" %*
exit /b %ERRORLEVEL%
