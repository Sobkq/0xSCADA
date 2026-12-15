@echo off
py -3 "%~dp0activity.py" %*
exit /b %ERRORLEVEL%