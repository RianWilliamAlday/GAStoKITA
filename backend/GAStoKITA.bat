@echo off
cd /d "%~dp0"

if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
    call venv\Scripts\activate
    pip install -r requirements.txt
) else (
    call venv\Scripts\activate
)

if not exist gastokita.db (
    echo Database not found. Initializing and seeding...
    python -m db.seed
    if %errorlevel% neq 0 (
        echo Seeding failed! Check the traceback above.
        pause
        exit /b %errorlevel%
    )
)

echo.
echo Automatic database backup...

python backup_db.py

if %errorlevel% neq 0 (
    echo.
    echo BACKUP FAILED! Backend will not start.
    echo Please check the database and backup folder.
    pause
    exit /b 1
)

echo.
echo Starting GAStoKITA backend...
echo.

uvicorn main:app --host 0.0.0.0 --port 8000
pause