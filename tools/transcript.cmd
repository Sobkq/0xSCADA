@echo off
py -3 "%~dp0transcript.py" %*
exit /b %ERRORLEVEL%
