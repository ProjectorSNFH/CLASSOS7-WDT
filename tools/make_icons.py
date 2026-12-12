"""앱 아이콘 PNG를 여러 크기로 그림 (macOS .icns 만들 때 사용).

    python tools/make_icons.py <출력 폴더.iconset>
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PySide6.QtWidgets import QApplication  # noqa: E402

from classos_widget.ui import app_icon_pixmap  # noqa: E402


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    QApplication([])
    for base in (16, 32, 128, 256, 512):
        app_icon_pixmap(base).save(os.path.join(out, f"icon_{base}x{base}.png"))
        app_icon_pixmap(base * 2).save(os.path.join(out, f"icon_{base}x{base}@2x.png"))


if __name__ == "__main__":
    main()
