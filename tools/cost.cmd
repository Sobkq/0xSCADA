@echo off
py -3 "%~dp0cost.py" %*
exit /b %ERRORLEVEL%
