@echo off
py -3 "%~dp0maintenance.py" %*
exit /b %ERRORLEVEL%
