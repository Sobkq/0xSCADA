@echo off
py -3 "%~dp0new-id.py" %*
exit /b %ERRORLEVEL%
