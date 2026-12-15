@echo off
py -3 "%~dp0approve.py" %*
exit /b %ERRORLEVEL%
