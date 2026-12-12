@echo off
chcp 65001 >nul
rem CLASS(OS) 7 위젯 exe 만들기 (Windows, Python 3.9 이상 필요)
cd /d "%~dp0"

if not exist .venv (
    echo [1/3] 가상환경 만드는 중...
    py -3 -m venv .venv || python -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat || goto :error

echo [2/3] 필요한 패키지 설치 중...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller || goto :error

echo [3/3] exe 만드는 중... (1~3분)
pyinstaller --noconfirm --clean --onefile --windowed ^
    --name CLASSOS7-Widget ^
    --icon assets\icon.ico ^
    main.py || goto :error

echo.
echo 완료: dist\CLASSOS7-Widget.exe
pause
exit /b 0

:error
echo.
echo 실패했습니다. 위의 오류 메시지를 확인하세요.
pause
exit /b 1
