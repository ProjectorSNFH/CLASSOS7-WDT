"""Windows 전용 기능: 전역 단축키(RegisterHotKey), 시작 프로그램 등록. 다른 OS에서는 아무것도 안 함."""
import os
import sys

IS_WIN = sys.platform == "win32"

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
HOTKEY_ID = 0xC7A7

VK = {"SPACE": 0x20, "`": 0xC0, "ESC": 0x1B}
VK.update({f"F{i}": 0x6F + i for i in range(1, 13)})


def parse_hotkey(text):
    mods, key = 0, None
    for part in [p.strip() for p in text.split("+") if p.strip()]:
        up = part.upper()
        if up in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif up == "ALT":
            mods |= MOD_ALT
        elif up == "SHIFT":
            mods |= MOD_SHIFT
        elif up in ("WIN", "WINDOWS"):
            mods |= MOD_WIN
        elif up in VK:
            key = VK[up]
        elif len(up) == 1 and up.isalnum():
            key = ord(up)
        else:
            raise ValueError(f"알 수 없는 키: {part}")
    if key is None:
        raise ValueError("키가 없습니다")
    return mods, key


def register_hotkey(hwnd, text):
    """성공하면 True. Win+G처럼 Windows가 이미 쓰는 조합이면 False."""
    if not IS_WIN:
        return False
    import ctypes
    user32 = ctypes.windll.user32
    user32.UnregisterHotKey(hwnd, HOTKEY_ID)
    mods, key = parse_hotkey(text)
    return bool(user32.RegisterHotKey(hwnd, HOTKEY_ID, mods | MOD_NOREPEAT, key))


def unregister_hotkey(hwnd):
    if IS_WIN:
        import ctypes
        ctypes.windll.user32.UnregisterHotKey(hwnd, HOTKEY_ID)


def is_hotkey_message(event_type, message):
    if not IS_WIN:
        return False
    name = event_type if isinstance(event_type, str) else bytes(event_type).decode("ascii", "ignore")
    if name != "windows_generic_MSG":
        return False
    import ctypes.wintypes
    msg = ctypes.wintypes.MSG.from_address(int(message))
    return msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "CLASSOS7Widget"


def _launch_command():
    if getattr(sys, "frozen", False):  # PyInstaller exe
        return f'"{sys.executable}" --background'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    main = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "main.py"))
    return f'"{pyw}" "{main}" --background'


def set_autostart(enabled):
    if not IS_WIN:
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
    return True
