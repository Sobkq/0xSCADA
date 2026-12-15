@echo off
py -3 "%~dp0event.py" %*
exit /b %ERRORLEVEL%
