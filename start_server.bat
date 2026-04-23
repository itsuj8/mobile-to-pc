@echo off
echo Starting File Transfer Server...
echo.
echo Server will be available at:
echo http://localhost:8000
echo.
echo To access from mobile, use your PC's IP address:
echo Example: http://192.168.1.xxx:8000
echo.
echo Press Ctrl+C to stop the server
echo.

REM Create necessary folders if they don't exist
if not exist "receive" mkdir receive
if not exist "sent" mkdir sent

REM Start the Python server
python file_server.py

pause
