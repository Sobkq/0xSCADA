@echo off
py -3 "%~dp0rotation.py" %*
exit /b %ERRORLEVEL%
