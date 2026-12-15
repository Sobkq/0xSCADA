@echo off
py -3 "%~dp0model-watch.py" %*
exit /b %ERRORLEVEL%
