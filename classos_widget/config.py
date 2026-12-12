"""설정 파일 읽기/쓰기 (Windows: %APPDATA%\\CLASSOS7-Widget\\config.json, macOS: ~/Library/Application Support/CLASSOS7-Widget/config.json)"""
import copy
import json
import os
import sys

APP_NAME = "CLASSOS7-Widget"
APP_TITLE = "CLASS(OS) 7"

DEFAULTS = {
    # 학교 (나이스 교육정보 개방 포털)
    "neis_key": "3e6d5694278b47e9bfda49232ab2b50b",  # 사이트(mealtable.js)와 같은 공개 키
    "office_code": "B10",          # 서울특별시교육청
    "school_code": "7041180",      # 선유중학교
    "school_name": "선유중학교",
    "grade": 0,                    # 0 = 아직 선택 안 함 (설정에서 고르기)
    "class_nm": 0,

    # 수행평가·안내 (CLASS(OS) 7 데이터 서버)
    "dx_url": "https://classos7-dx.vercel.app",
    "widget_key": "",              # Vercel DX 환경변수 WIDGET_KEY 와 같은 값

    # 동작
    "hotkey": "Ctrl+Alt+G",
    "autostart": False,
    "refresh_minutes": 30,
    "pinned": [],                  # 닫아도 화면에 남겨 둘 카드: "meal", "timetable", "notice"
    "positions": {},               # 카드 위치 (화면 비율 0~1)

    # 교시 시간 (현재 교시 표시용) — 학교 일과에 맞게 고쳐 쓰기
    "periods": [
        "09:00-09:45", "09:55-10:40", "10:50-11:35", "11:45-12:30",
        "13:30-14:15", "14:25-15:10", "15:20-16:05",
    ],
}

if sys.platform == "darwin":
    # Cmd+Shift+G 등은 Finder가 쓰므로 피함. Ctrl=⌃, Alt=⌥, Cmd=⌘
    HOTKEY_CHOICES = ["Ctrl+Alt+G", "Cmd+Alt+G", "Ctrl+Shift+Space", "Alt+`", "F9"]
else:
    HOTKEY_CHOICES = ["Ctrl+Alt+G", "Win+Shift+G", "Ctrl+Shift+Space", "Alt+`", "F9"]


def app_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        path = os.path.join(base, APP_NAME)
    elif sys.platform == "darwin":
        path = os.path.join(os.path.expanduser("~/Library/Application Support"), APP_NAME)
    else:
        path = os.path.join(os.path.expanduser("~"), ".classos7-widget")
    os.makedirs(path, exist_ok=True)
    return path


def config_path():
    return os.path.join(app_dir(), "config.json")


def cache_path():
    return os.path.join(app_dir(), "cache.json")


def load_config():
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(config_path(), encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            for key, value in saved.items():
                if key in DEFAULTS:
                    cfg[key] = value
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    tmp = config_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config_path())
