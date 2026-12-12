"""CLASS(OS) 7 데스크톱 위젯 실행 파일.

    python main.py               실행 (처음엔 오버레이를 바로 띄움)
    python main.py --background  트레이(맥은 메뉴 막대)에서 조용히 시작 (자동 실행용)
    python main.py --selftest    인터넷(나이스) 연결만 시험하고 끝냄
    python main.py --snapshot out.png [--size 1600x900] [--grade 2 --class 1]
                                 화면을 이미지로 저장 (테스트용)
"""
import argparse
import os
import sys

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from classos_widget import data, macplatform
from classos_widget.config import APP_NAME, load_config
from classos_widget.ui import Overlay

SERVER_NAME = f"{APP_NAME}-{os.environ.get('USERNAME') or os.environ.get('USER') or 'user'}"


def already_running():
    """이미 켜져 있으면 그 프로그램에게 '열어 줘'를 보내고 True."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def snapshot(args):
    cfg = load_config()
    if args.grade:
        cfg["grade"], cfg["class_nm"] = args.grade, args.klass
    if args.key is not None:
        cfg["widget_key"] = args.key
    if args.dx:
        cfg["dx_url"] = args.dx
    w, h = (int(x) for x in args.size.lower().split("x"))
    area = QRect(0, 0, w, h)
    ov = Overlay(cfg, screen_rect=area)
    ov.snapshot = data.refresh_all(cfg)
    ov.render()
    ov.visible = True
    ov.layout_windows()
    wins = [ov.top, ov.meal, ov.timetable, ov.notice]
    if args.settings:
        ov.settings.load(cfg, data.fetch_classes(cfg, 2026))
        ov.settings.refit()
        ov.settings.move(area.center().x() - ov.settings.width() // 2, ov.top.y() + ov.top.height() + 40)
        wins.append(ov.settings)
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(0xFF2B3A4F)  # 가짜 바탕화면 색
    p = QPainter(img)
    ov.backdrop.resize(w, h)
    p.drawPixmap(0, 0, ov.backdrop.grab())
    for win in wins:
        win.show()
        p.setOpacity(0.35 if args.settings and win is not ov.settings and win in wins[:4] else 1.0)
        p.drawPixmap(win.pos(), win.grab())
    p.end()
    img.save(args.snapshot)
    print("saved", args.snapshot, "errors:", ov.snapshot.get("errors"))


def selftest():
    """창 없이 https 연결만 시험 (빌드 확인용). 인증서·인터넷 문제면 1."""
    from classos_widget.config import DEFAULTS
    try:
        # 키 없이 부르면 서버가 401/503으로 답함 → 그래도 https 연결 자체는 성공
        data._get_json(DEFAULTS["dx_url"].rstrip("/") + "/api/auth/widget")
    except data.FetchError as e:
        if "인증서" in str(e) or "인터넷" in str(e):
            print("selftest FAILED:", e)
            return 1
    print("selftest ok")
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    parser = argparse.ArgumentParser()
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--snapshot")
    parser.add_argument("--size", default="1600x900")
    parser.add_argument("--grade", type=int, default=0)
    parser.add_argument("--class", dest="klass", type=int, default=0)
    parser.add_argument("--key")
    parser.add_argument("--dx")
    parser.add_argument("--settings", action="store_true")
    args = parser.parse_args()

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if args.snapshot:
        snapshot(args)
        return 0

    if already_running():
        return 0

    macplatform.hide_dock_icon()  # 맥: Dock 대신 메뉴 막대 아이콘만

    cfg = load_config()
    overlay = Overlay(cfg)

    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)

    def on_connection():
        sock = server.nextPendingConnection()
        if sock:
            sock.waitForReadyRead(300)
            overlay.show()
            sock.deleteLater()

    server.newConnection.connect(on_connection)
    overlay.setup_tray(app.quit)
    overlay.register_hotkey()
    overlay.show_pinned()
    overlay.refresh()
    if not args.background:
        overlay.show()
    elif overlay.tray:
        overlay.tray.showMessage("CLASS(OS) 7", f'{cfg.get("hotkey")} 를 누르면 열려요', overlay.tray.icon(), 3000)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
