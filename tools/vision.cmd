@echo off
py -3 "%~dp0vision.py" %*
exit /b %ERRORLEVEL%
