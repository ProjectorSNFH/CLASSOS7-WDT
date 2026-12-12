#!/bin/bash
# CLASS(OS) 7 위젯 macOS 앱 만들기 (Python 3.9 이상 필요)
#   ./build_mac.sh  →  dist/CLASSOS7-Widget.app
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "[1/4] 가상환경 만드는 중..."
  python3 -m venv .venv
fi
PY=.venv/bin/python

echo "[2/4] 필요한 패키지 설치 중..."
"$PY" -m pip install --upgrade pip >/dev/null
"$PY" -m pip install -r requirements.txt pyinstaller

echo "[3/4] 아이콘 만드는 중..."
rm -rf build/icon.iconset
ICON_ARGS=()
# 화면 없는 서버(GitHub Actions)에서도 그릴 수 있게 offscreen
if QT_QPA_PLATFORM=offscreen "$PY" tools/make_icons.py build/icon.iconset \
   && iconutil -c icns build/icon.iconset -o build/icon.icns; then
  ICON_ARGS=(--icon build/icon.icns)
else
  echo "아이콘 만들기 실패 → 기본 아이콘으로 계속"
fi

echo "[4/4] 앱 만드는 중... (1~3분)"
"$PY" -m PyInstaller --noconfirm --clean --windowed \
  --name CLASSOS7-Widget \
  ${ICON_ARGS[@]+"${ICON_ARGS[@]}"} \
  --osx-bundle-identifier com.classos7.widget \
  main.py

APP=dist/CLASSOS7-Widget.app
# Dock에 안 뜨고 메뉴 막대 아이콘만 쓰는 앱으로
plutil -replace LSUIElement -bool YES "$APP/Contents/Info.plist"
plutil -replace CFBundleDisplayName -string "CLASS(OS) 7 위젯" "$APP/Contents/Info.plist"
# Info.plist를 고쳤으니 다시 서명 (내 맥에서 쓰는 임시 서명)
codesign --force --deep --sign - "$APP"

echo
echo "완료: $APP"
echo "응용 프로그램 폴더로 옮겨서 쓰세요:  mv \"$APP\" /Applications/"
