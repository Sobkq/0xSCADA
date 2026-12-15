@echo off
py -3 "%~dp0fork.py" %*
exit /b %ERRORLEVEL%
