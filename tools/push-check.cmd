@echo off
py -3 "%~dp0push-check.py" %*
exit /b %ERRORLEVEL%
