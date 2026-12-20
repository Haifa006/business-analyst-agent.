@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ================================================================
echo   Business Analyst Agent - Windows Launcher
echo ================================================================

REM --- 1. Locate a real Python 3 installation (skip broken Store stubs) ---
set "PYTHON_CMD="
python --version >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=python"
) else (
    py -3 --version >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3"
    )
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python 3 was not found on this system.
    echo         Please install Python 3.10+ from https://www.python.org/downloads/
    echo         and check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [OK] Using Python launcher: %PYTHON_CMD%
%PYTHON_CMD% --version

REM --- 2. Create virtual environment if missing, then activate it ---
if not exist "venv\Scripts\activate.bat" (
    echo.
    echo [SETUP] Creating virtual environment in .\venv ...
    %PYTHON_CMD% -m venv venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        echo.
        pause
        exit /b 1
    )
) else (
    echo [OK] Found existing virtual environment: .\venv
)

call "venv\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment.
    echo.
    pause
    exit /b 1
)

REM --- 3. Install required packages if any are missing ---
echo.
echo [CHECK] Verifying required Python packages...
python -c "import pandas, openpyxl, matplotlib, dotenv, google.genai" >nul 2>&1
if errorlevel 1 (
    echo [SETUP] Installing missing packages from requirements.txt ...
    python -m pip install --upgrade pip >nul
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies from requirements.txt.
        echo.
        pause
        exit /b 1
    )
    echo [OK] All dependencies installed successfully.
) else (
    echo [OK] All required packages are already installed.
)

REM --- 4. Run the agent (forward any optional CLI args, e.g. --offline) ---
echo.
echo [RUN] Starting agent.py ...
echo.
python agent.py %*
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo [FAILED] agent.py exited with error code %EXIT_CODE%.
) else (
    echo [SUCCESS] Check the .\output folder for report.md and charts.
)

echo.
pause
exit /b %EXIT_CODE%
