@echo off
py -3 "%~dp0skills-index.py" %*
exit /b %ERRORLEVEL%
