@echo off
py -3 "%~dp0merge-task.py" %*
exit /b %ERRORLEVEL%
