@echo off
py -3 "%~dp0repo-map.py" %*
exit /b %ERRORLEVEL%
