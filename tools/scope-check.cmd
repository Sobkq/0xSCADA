@echo off
py -3 "%~dp0scope-check.py" %*
exit /b %ERRORLEVEL%
