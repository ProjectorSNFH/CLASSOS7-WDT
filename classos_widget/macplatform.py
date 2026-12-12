"""macOS 전용 기능: 전역 단축키(Carbon RegisterEventHotKey), 로그인할 때 자동 실행(LaunchAgent),
Dock 아이콘 숨기기. 손쉬운 사용(접근성) 권한 없이 동작함. 다른 OS에서는 아무것도 안 함."""
import ctypes
import ctypes.util
import os
import plistlib
import sys

IS_MAC = sys.platform == "darwin"

# Carbon 수정키
CMD, SHIFT, OPTION, CONTROL = 0x100, 0x200, 0x800, 0x1000

# Carbon 가상 키 코드 (kVK_*)
KEYCODES = {
    "A": 0x00, "S": 0x01, "D": 0x02, "F": 0x03, "H": 0x04, "G": 0x05, "Z": 0x06, "X": 0x07, "C": 0x08,
    "V": 0x09, "B": 0x0B, "Q": 0x0C, "W": 0x0D, "E": 0x0E, "R": 0x0F, "Y": 0x10, "T": 0x11, "1": 0x12,
    "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "9": 0x19, "7": 0x1A, "8": 0x1C, "0": 0x1D,
    "O": 0x1F, "U": 0x20, "I": 0x22, "P": 0x23, "L": 0x25, "J": 0x26, "K": 0x28, "N": 0x2D, "M": 0x2E,
    "SPACE": 0x31, "`": 0x32, "ESC": 0x35,
    "F1": 0x7A, "F2": 0x78, "F3": 0x63, "F4": 0x76, "F5": 0x60, "F6": 0x61, "F7": 0x62, "F8": 0x64,
    "F9": 0x65, "F10": 0x6D, "F11": 0x67, "F12": 0x6F,
}

SYMBOLS = {"CTRL": "⌃", "CONTROL": "⌃", "ALT": "⌥", "OPTION": "⌥", "SHIFT": "⇧", "CMD": "⌘", "COMMAND": "⌘"}


def parse_hotkey(text):
    mods, key = 0, None
    for part in [p.strip() for p in text.split("+") if p.strip()]:
        up = part.upper()
        if up in ("CTRL", "CONTROL"):
            mods |= CONTROL
        elif up in ("ALT", "OPTION"):
            mods |= OPTION
        elif up == "SHIFT":
            mods |= SHIFT
        elif up in ("CMD", "COMMAND", "WIN"):
            mods |= CMD
        elif up in KEYCODES:
            key = KEYCODES[up]
        else:
            raise ValueError(f"알 수 없는 키: {part}")
    if key is None:
        raise ValueError("키가 없습니다")
    return mods, key


def pretty(text):
    """'Ctrl+Alt+G' → '⌃⌥G' (맥 메뉴에서 쓰는 모양)"""
    out = ""
    for part in [p.strip() for p in text.split("+") if p.strip()]:
        out += SYMBOLS.get(part.upper(), "Space" if part.upper() == "SPACE" else part.upper())
    return out


# ------------------------------------------------------------------ Carbon 단축키
class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_HANDLER_PROTO = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon = None
_state = {"handler": None, "handler_ref": None, "hotkey_ref": None, "callback": None}


def _fourcc(s):
    return int.from_bytes(s.encode("ascii"), "big")


def _load_carbon():
    global _carbon
    if _carbon is None:
        _carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        _carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
        _carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, _HANDLER_PROTO, ctypes.c_uint32,
                                                ctypes.POINTER(_EventTypeSpec), ctypes.c_void_p,
                                                ctypes.POINTER(ctypes.c_void_p)]
        _carbon.InstallEventHandler.restype = ctypes.c_int32
        _carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _EventHotKeyID, ctypes.c_void_p,
                                                ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        _carbon.RegisterEventHotKey.restype = ctypes.c_int32
        _carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
        _carbon.UnregisterEventHotKey.restype = ctypes.c_int32
    return _carbon


def _on_hotkey(_call_ref, _event, _user):
    cb = _state["callback"]
    if cb:
        try:
            cb()
        except Exception:  # 콜백 오류가 Carbon 쪽으로 새지 않게
            pass
    return 0


def register_hotkey(text, callback):
    """성공하면 True. callback은 단축키를 누를 때마다 (메인 스레드에서) 불림."""
    if not IS_MAC:
        return False
    carbon = _load_carbon()
    unregister_hotkey()
    mods, key = parse_hotkey(text)
    _state["callback"] = callback
    target = carbon.GetApplicationEventTarget()
    if _state["handler_ref"] is None:
        spec = _EventTypeSpec(_fourcc("keyb"), 5)  # kEventClassKeyboard, kEventHotKeyPressed
        _state["handler"] = _HANDLER_PROTO(_on_hotkey)  # 참조를 붙잡아 둬야 GC되지 않음
        ref = ctypes.c_void_p()
        if carbon.InstallEventHandler(target, _state["handler"], 1, ctypes.byref(spec), None, ctypes.byref(ref)) != 0:
            return False
        _state["handler_ref"] = ref
    hk_ref = ctypes.c_void_p()
    status = carbon.RegisterEventHotKey(key, mods, _EventHotKeyID(_fourcc("C7WG"), 1), target, 0, ctypes.byref(hk_ref))
    if status != 0:
        return False
    _state["hotkey_ref"] = hk_ref
    return True


def unregister_hotkey():
    if IS_MAC and _state["hotkey_ref"] is not None:
        _load_carbon().UnregisterEventHotKey(_state["hotkey_ref"])
        _state["hotkey_ref"] = None


# ------------------------------------------------------------------ 앱 활성화 / Dock 숨기기 (Objective-C 런타임)
def _objc():
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = [ctypes.c_char_p]
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    return lib


def _send(lib, obj, sel, *args, restype=ctypes.c_void_p, argtypes=()):
    fn = ctypes.cast(lib.objc_msgSend, ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes))
    return fn(obj, lib.sel_registerName(sel), *args)


def _ns_app():
    lib = _objc()
    app = _send(lib, lib.objc_getClass(b"NSApplication"), b"sharedApplication")
    return lib, app


def hide_dock_icon():
    """Dock과 Cmd+Tab에 안 보이게 (메뉴 막대 아이콘만)."""
    if not IS_MAC:
        return
    try:
        lib, app = _ns_app()
        _send(lib, app, b"setActivationPolicy:", 1, restype=ctypes.c_bool, argtypes=(ctypes.c_long,))  # Accessory
    except Exception:
        pass


def activate_app():
    """단축키로 열 때 키보드 입력(Esc 등)이 위젯으로 오게 앱을 앞으로."""
    if not IS_MAC:
        return
    try:
        lib, app = _ns_app()
        _send(lib, app, b"activateIgnoringOtherApps:", True, restype=None, argtypes=(ctypes.c_bool,))
    except Exception:
        pass


# ------------------------------------------------------------------ 로그인할 때 자동 실행
AGENT_LABEL = "com.classos7.widget"


def _agent_path():
    return os.path.expanduser(f"~/Library/LaunchAgents/{AGENT_LABEL}.plist")


def _launch_args():
    if getattr(sys, "frozen", False):  # PyInstaller .app 안의 실행 파일
        return [sys.executable, "--background"]
    main = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "main.py"))
    return [sys.executable, main, "--background"]


def set_autostart(enabled):
    if not IS_MAC:
        return False
    path = _agent_path()
    if enabled:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            plistlib.dump({
                "Label": AGENT_LABEL,
                "ProgramArguments": _launch_args(),
                "RunAtLoad": True,
                "ProcessType": "Interactive",
            }, f)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    return True
