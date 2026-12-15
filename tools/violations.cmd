@echo off
py -3 "%~dp0violations.py" %*
exit /b %ERRORLEVEL%
