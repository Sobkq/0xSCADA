@echo off
py -3 "%~dp0library.py" %*
exit /b %ERRORLEVEL%
