"""게임바처럼 단축키로 열리는 플로팅 오버레이 화면."""
import datetime as dt
import math

from PySide6.QtCore import (QEasingCurve, QObject, QPoint, QPointF, QPropertyAnimation, QRect, QRectF,
                            QRunnable, QSize, Qt, QThreadPool, QTimer, Signal, QParallelAnimationGroup)
from PySide6.QtGui import (QAction, QColor, QCursor, QFont, QGuiApplication, QIcon, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QPushButton, QScrollArea, QSizePolicy, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from . import data, macplatform, winplatform
from .config import APP_TITLE, HOTKEY_CHOICES, save_config

# ------------------------------------------------------------------ 테마 (사이트와 같은 검정/흰색/빨강)
BG = QColor(18, 18, 18, 236)
BORDER = QColor(255, 255, 255, 30)
TEXT = "#ffffff"
SUB = "rgba(255,255,255,0.55)"
FAINT = "rgba(255,255,255,0.32)"
RED = "#ff3b30"
RADIUS = 24

SANS = ["Pretendard", "Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", "Segoe UI", "sans-serif"]
MONO = ["JetBrains Mono", "Cascadia Mono", "Consolas", "Menlo", "monospace"]


def font(size, weight=QFont.Normal, mono=False):
    f = QFont()
    f.setFamilies(MONO if mono else SANS)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def label(text="", size=14, color=TEXT, weight=QFont.Normal, mono=False, wrap=False):
    lab = QLabel(text)
    lab.setFont(font(size, weight, mono))
    lab.setStyleSheet(f"color:{color}; background:transparent;")
    lab.setWordWrap(wrap)
    lab.setTextInteractionFlags(Qt.NoTextInteraction)
    return lab


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            w = item.widget()
            w.hide()
            w.setParent(None)  # 바로 떼어 내야 크기 계산에 남지 않음
            w.deleteLater()
        elif item.layout():
            clear_layout(item.layout())


# ------------------------------------------------------------------ 백그라운드 작업
class _Signals(QObject):
    done = Signal(object)


class Task(QRunnable):
    def __init__(self, fn, callback):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()
        self.signals.done.connect(callback)

    def run(self):
        try:
            result = self.fn()
        except Exception as e:  # 화면에 표시할 수 있도록 넘김
            result = e
        self.signals.done.emit(result)


# ------------------------------------------------------------------ 아이콘 버튼 (직접 그림)
class IconButton(QPushButton):
    def __init__(self, kind, tooltip="", size=30):
        super().__init__()
        self.kind = kind
        self.active = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("QPushButton{border:none;background:transparent;}")
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._hover or self.active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 59, 48, 60) if self.active else QColor(255, 255, 255, 28))
            p.drawEllipse(r)
        color = QColor(RED) if self.active else QColor(255, 255, 255, 230 if self._hover else 170)
        pen = QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        c = r.center()
        s = r.width() / 30.0
        if self.kind == "close":
            d = 5.5 * s
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() + d, c.y() - d), QPointF(c.x() - d, c.y() + d))
        elif self.kind == "refresh":
            rr = QRectF(c.x() - 6.5 * s, c.y() - 6.5 * s, 13 * s, 13 * s)
            p.drawArc(rr, 60 * 16, 290 * 16)
            tip = QPointF(c.x() + 6.5 * s * math.cos(math.radians(60)), c.y() - 6.5 * s * math.sin(math.radians(60)))
            p.drawLine(tip, tip + QPointF(-4.5 * s, -0.6 * s))
            p.drawLine(tip, tip + QPointF(0.6 * s, 4.4 * s))
        elif self.kind == "gear":
            p.drawEllipse(c, 3 * s, 3 * s)
            for i in range(8):
                a = math.radians(i * 45)
                p.drawLine(QPointF(c.x() + 6 * s * math.cos(a), c.y() + 6 * s * math.sin(a)),
                           QPointF(c.x() + 8.5 * s * math.cos(a), c.y() + 8.5 * s * math.sin(a)))
            p.drawEllipse(c, 6 * s, 6 * s)
        elif self.kind == "pin":
            if self.active:
                p.setBrush(QColor(RED))
            p.drawEllipse(QPointF(c.x(), c.y() - 3 * s), 3.6 * s, 3.6 * s)
            p.drawLine(QPointF(c.x(), c.y() + 0.6 * s), QPointF(c.x(), c.y() + 8 * s))
        p.end()


class Segmented(QWidget):
    """'오늘 / 내일' 같은 탭."""
    changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        self.buttons = []
        self.index = 0

    def set_items(self, texts):
        if [b.text() for b in self.buttons] == texts:
            return
        clear_layout(self.lay)
        self.buttons = []
        for i, t in enumerate(texts):
            b = QPushButton(t)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.setFont(font(12, QFont.DemiBold))
            b.clicked.connect(lambda _=False, i=i: self.select(i))
            self.lay.addWidget(b)
            self.buttons.append(b)
        self.lay.addStretch(1)
        self.select(min(self.index, len(texts) - 1), emit=False)

    def select(self, i, emit=True):
        self.index = i
        for j, b in enumerate(self.buttons):
            on = j == i
            b.setStyleSheet(
                "QPushButton{border-radius:13px;padding:5px 12px;"
                + ("background:#ffffff;color:#000000;border:none;}" if on else
                   "background:transparent;color:rgba(255,255,255,0.6);border:1px solid rgba(255,255,255,0.18);}"
                   "QPushButton:hover{color:#ffffff;border-color:rgba(255,255,255,0.4);}"))
        if emit:
            self.changed.emit(i)


# ------------------------------------------------------------------ 떠 있는 카드
FLOAT_FLAGS = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
IS_WIN, IS_MAC = winplatform.IS_WIN, macplatform.IS_MAC
HAS_HOTKEY = IS_WIN or IS_MAC


def keep_visible(w):
    # macOS는 Tool 창을 앱이 뒤로 가면 숨김 → 고정 카드가 사라지지 않게
    w.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)


def hotkey_label(text):
    return macplatform.pretty(text) if IS_MAC else text


class FloatingCard(QWidget):
    pin_toggled = Signal(str, bool)
    moved = Signal(str)

    def __init__(self, key, title, width, pinnable=True):
        super().__init__(None, FLOAT_FLAGS)
        keep_visible(self)
        self.key = key
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(width)
        self._drag = None
        self.pinned = False
        self.bg = BG

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 16, 22, 20)
        outer.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.head = head
        dot = QLabel()
        self.dot = dot
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background:{RED};border-radius:4px;")
        self.title = label(title, 13, SUB, QFont.DemiBold, mono=True)
        head.addWidget(dot)
        head.addWidget(self.title)
        head.addStretch(1)
        self.head_extra = QHBoxLayout()
        self.head_extra.setSpacing(2)
        head.addLayout(self.head_extra)
        self.pin_btn = None
        if pinnable:
            self.pin_btn = IconButton("pin", "고정: 닫아도 화면에 남김")
            self.pin_btn.clicked.connect(self._toggle_pin)
            head.addWidget(self.pin_btn)
        outer.addLayout(head)

        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        outer.addLayout(self.body)

        self.status = label("", 11, FAINT, wrap=True)
        self.status.hide()
        outer.addWidget(self.status)

    def set_pinned(self, on):
        self.pinned = on
        if self.pin_btn:
            self.pin_btn.active = on
            self.pin_btn.setToolTip("고정 해제" if on else "고정: 닫아도 화면에 남김")
            self.pin_btn.update()

    def _toggle_pin(self):
        self.set_pinned(not self.pinned)
        self.pin_toggled.emit(self.key, self.pinned)

    def set_status(self, text, warn=False):
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{RED if warn else FAINT};background:transparent;")
        self.status.setVisible(bool(text))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        p.fillPath(path, self.bg)
        p.setPen(QPen(BORDER, 1))
        p.drawPath(path)
        p.end()

    # 머리 부분을 잡고 끌어서 옮기기
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 52:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.unsetCursor()
            self.moved.emit(self.key)

    def refit(self):
        self.layout().activate()
        self.adjustSize()


class MealCard(FloatingCard):
    def __init__(self):
        super().__init__("meal", "LUNCH · 급식", 330)
        self.tabs = Segmented()
        self.tabs.changed.connect(lambda _: self.render())
        self.body.addWidget(self.tabs)
        self.content = QVBoxLayout()
        self.content.setSpacing(6)
        self.body.addLayout(self.content)
        self.snap, self.days = {}, []

    def update_data(self, snap, today):
        self.snap = snap
        self.days = data.school_days(snap, today, 2)
        self.tabs.set_items([data.day_label(d, today).split(" · ")[0] if (d - today).days < 3 else data.day_label(d, today) for d in self.days])
        self.today = today
        self.render()

    def render(self):
        clear_layout(self.content)
        if not self.days:
            return
        day = self.days[min(self.tabs.index, len(self.days) - 1)]
        self.content.addWidget(label(data.day_label(day, self.today), 12, FAINT, mono=True))
        meals = self.snap.get("meals", {}).get(data.ymd(day), [])
        if not meals:
            self.content.addWidget(label("급식 정보가 없어요", 16, SUB))
        for m in meals:
            if len(meals) > 1:
                self.content.addWidget(label(m["type"], 12, RED, QFont.DemiBold))
            for item in m["items"]:
                self.content.addWidget(label(item, 17, TEXT, QFont.Medium))
            if m.get("kcal"):
                self.content.addSpacing(2)
                self.content.addWidget(label(m["kcal"].replace(" Kcal", " kcal"), 12, FAINT, mono=True))
        err = self.snap.get("errors", {}).get("meals")
        self.set_status(f"⚠ {err} · 저장된 정보 표시 중" if err and meals else (f"⚠ {err}" if err else ""), bool(err))
        self.refit()


class TimetableCard(FloatingCard):
    def __init__(self, cfg):
        super().__init__("timetable", "SCHEDULE · 시간표", 300)
        self.cfg = cfg
        self.tabs = Segmented()
        self.tabs.changed.connect(lambda _: self.render())
        self.body.addWidget(self.tabs)
        self.now_line = label("", 14, TEXT, QFont.DemiBold, wrap=True)
        self.body.addWidget(self.now_line)
        self.content = QVBoxLayout()
        self.content.setSpacing(2)
        self.body.addLayout(self.content)
        self.snap, self.days = {}, []

    def update_data(self, snap, today):
        self.snap = snap
        self.today = today
        self.days = data.school_days(snap, today, 2)
        self.tabs.set_items([data.day_label(d, today).split(" · ")[0] if (d - today).days < 3 else data.day_label(d, today) for d in self.days])
        g, c = self.cfg.get("grade"), self.cfg.get("class_nm")
        self.title.setText(f"SCHEDULE · {g}학년 {c}반" if g and c else "SCHEDULE · 시간표")
        self.render()

    def render(self):
        clear_layout(self.content)
        if not self.days:
            return
        day = self.days[min(self.tabs.index, len(self.days) - 1)]
        rows = self.snap.get("timetable", {}).get(data.ymd(day), [])
        if self.snap.get("timetable_key") != f'{self.cfg.get("grade")}-{self.cfg.get("class_nm")}':
            rows = []
        now = dt.datetime.now()
        state, cur = data.current_period(self.cfg.get("periods", []), now) if day == now.date() else ("other", None)
        periods = self.cfg.get("periods", [])

        subjects = {r["period"]: r["subject"] for r in rows}
        if state == "in" and cur in subjects:
            self.now_line.setText(f"지금 {cur}교시 · {subjects[cur]}")
        elif state in ("break", "before") and cur in subjects:
            start = periods[cur - 1].split("-")[0] if cur - 1 < len(periods) else ""
            self.now_line.setText(f"다음 {cur}교시 · {subjects[cur]}  {start}")
        elif state == "after" and rows:
            self.now_line.setText("오늘 수업 끝!")
        else:
            self.now_line.setText("")
        self.now_line.setVisible(bool(self.now_line.text()))

        if not rows:
            self.content.addWidget(label("시간표 정보가 없어요", 16, SUB))
        for r in rows:
            active = state == "in" and r["period"] == cur
            nxt = state in ("break", "before") and r["period"] == cur
            row = QFrame()
            row.setStyleSheet("QFrame{border-radius:12px;background:%s;}" % (
                "rgba(255,59,48,0.16)" if active else ("rgba(255,255,255,0.06)" if nxt else "transparent")))
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 6, 10, 6)
            h.setSpacing(12)
            h.addWidget(label(str(r["period"]), 14, RED if active else FAINT, QFont.Bold, mono=True))
            h.addWidget(label(r["subject"], 16, TEXT, QFont.DemiBold if active else QFont.Medium), 1)
            span = periods[r["period"] - 1] if r["period"] - 1 < len(periods) else ""
            h.addWidget(label(span.split("-")[0] if span else "", 11, FAINT, mono=True))
            self.content.addWidget(row)
        err = self.snap.get("errors", {}).get("timetable")
        self.set_status(f"⚠ {err}" if err else "", bool(err))
        self.refit()


class NoticeCard(FloatingCard):
    def __init__(self):
        super().__init__("notice", "TASKS · 수행평가·안내", 360)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea{background:transparent;} QWidget#inner{background:transparent;}"
            "QScrollBar:vertical{width:6px;background:transparent;margin:0;}"
            "QScrollBar::handle:vertical{background:rgba(255,255,255,0.25);border-radius:3px;min-height:24px;}"
            "QScrollBar::add-line,QScrollBar::sub-line{height:0;}")
        inner = QWidget()
        inner.setObjectName("inner")
        self.content = QVBoxLayout(inner)
        self.content.setContentsMargins(0, 0, 6, 0)
        self.content.setSpacing(8)
        self.scroll.setWidget(inner)
        self.body.addWidget(self.scroll)

    def update_data(self, snap, today):
        clear_layout(self.content)
        items = data.upcoming_notices(snap.get("notices", []), today)
        if not items:
            self.content.addWidget(label("다가오는 수행평가·안내가 없어요", 16, SUB))
        for n in items:
            row = QFrame()
            row.setStyleSheet("QFrame{background:rgba(255,255,255,0.05);border-radius:14px;}")
            g = QGridLayout(row)
            g.setContentsMargins(12, 9, 12, 9)
            g.setHorizontalSpacing(10)
            g.setVerticalSpacing(2)
            badge = QLabel(n["badge"] or "—")
            badge.setFont(font(11, QFont.Bold, mono=True))
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedWidth(52)
            urgent = n["days"] is not None and n["days"] <= 1
            badge.setStyleSheet(
                f"background:{RED};color:#fff;border-radius:9px;padding:3px 0;" if urgent else
                "background:#ffffff;color:#000;border-radius:9px;padding:3px 0;" if n["days"] is not None and n["days"] <= 7 else
                "background:transparent;color:rgba(255,255,255,0.7);border:1px solid rgba(255,255,255,0.25);border-radius:9px;padding:2px 0;")
            g.addWidget(badge, 0, 0, 2, 1, Qt.AlignTop)
            title = label(n.get("title", ""), 15, TEXT, QFont.DemiBold, wrap=True)
            g.addWidget(title, 0, 1)
            meta = " · ".join(x for x in (n.get("category"), n.get("when")) if x)
            g.addWidget(label(meta, 11, FAINT), 1, 1)
            g.setColumnStretch(1, 1)
            self.content.addWidget(row)
        self.content.addStretch(1)
        err = snap.get("errors", {}).get("notices")
        self.set_status(f"⚠ {err}" if err else "", bool(err))
        # 내용만큼 늘어나되 화면을 넘지 않게
        inner_h = self.content.sizeHint().height()
        self.scroll.setFixedHeight(min(max(inner_h, 60), 380))
        self.refit()


class TopBar(FloatingCard):
    """맨 위 시계·버튼 줄."""

    def __init__(self):
        super().__init__("top", "", 660, pinnable=False)
        self.title.hide()
        self.dot.hide()
        self.layout().setSpacing(0)
        self.layout().setContentsMargins(26, 12, 14, 12)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.clock = label("", 34, TEXT, QFont.Bold, mono=True)
        info = QVBoxLayout()
        info.setSpacing(0)
        self.date = label("", 14, TEXT, QFont.DemiBold)
        self.sub = label("", 11, FAINT, mono=True)
        info.addWidget(self.date)
        info.addWidget(self.sub)
        row.addWidget(self.clock)
        row.addLayout(info, 1)
        self.refresh_btn = IconButton("refresh", "새로고침", 34)
        self.gear_btn = IconButton("gear", "설정", 34)
        self.close_btn = IconButton("close", "닫기 (Esc)", 34)
        for b in (self.refresh_btn, self.gear_btn, self.close_btn):
            row.addWidget(b)
        self.body.addLayout(row)

    def tick(self, school, updated, hotkey):
        now = dt.datetime.now()
        self.clock.setText(now.strftime("%H:%M"))
        self.date.setText(f"{now.month}월 {now.day}일 {data.WEEKDAYS[now.weekday()]}요일 · {school}")
        self.sub.setText(f"{hotkey}  ·  업데이트 {updated}" if updated else hotkey)


class SettingsCard(FloatingCard):
    saved = Signal(dict)

    def __init__(self, cfg):
        super().__init__("settings", "SETTINGS · 설정", 360, pinnable=False)
        self.bg = QColor(14, 14, 14, 253)  # 뒤 카드 글자가 비치지 않게 불투명
        self.cfg = cfg
        css_input = ("QComboBox,QLineEdit{background:rgba(255,255,255,0.07);color:#fff;border:1px solid rgba(255,255,255,0.15);"
                     "border-radius:10px;padding:7px 10px;}"
                     "QComboBox QAbstractItemView{background:#1c1c1c;color:#fff;selection-background-color:#ff3b30;}"
                     "QComboBox::drop-down{border:none;width:22px;}")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        self.grade = QComboBox()
        self.klass = QComboBox()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("DX의 WIDGET_KEY 값")
        self.key.setInputMethodHints(Qt.ImhLatinOnly | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase)
        self.hotkey = QComboBox()
        for choice in HOTKEY_CHOICES:
            self.hotkey.addItem(hotkey_label(choice), choice)
        self.autostart = QCheckBox("로그인할 때 자동 실행" if IS_MAC else "Windows 시작할 때 자동 실행")
        self.autostart.setStyleSheet("QCheckBox{color:#fff;} QCheckBox::indicator{width:16px;height:16px;}")
        for w in (self.grade, self.klass, self.key, self.hotkey):
            w.setStyleSheet(css_input)
            w.setFont(font(13))
        self.autostart.setFont(font(13))

        rows = (("학년", self.grade), ("반", self.klass), ("위젯 키", self.key), ("단축키", self.hotkey))
        for i, (name, w) in enumerate(rows):
            grid.addWidget(label(name, 12, SUB), i, 0)
            grid.addWidget(w, i, 1)
        grid.addWidget(self.autostart, len(rows), 0, 1, 2)
        self.body.addLayout(grid)

        self.note = label("", 11, FAINT, wrap=True)
        self.body.addWidget(self.note)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.cancel = QPushButton("취소")
        self.ok = QPushButton("저장")
        for b, primary in ((self.cancel, False), (self.ok, True)):
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(font(13, QFont.DemiBold))
            b.setStyleSheet(
                "QPushButton{border-radius:14px;padding:7px 18px;%s}" % (
                    "background:#ffffff;color:#000;border:none;" if primary else
                    "background:transparent;color:#fff;border:1px solid rgba(255,255,255,0.25);"))
            btns.addWidget(b)
        self.body.addLayout(btns)
        self.ok.clicked.connect(self._save)
        self.grade.currentIndexChanged.connect(self._fill_classes)
        self.classes = {}

    def load(self, cfg, classes):
        self.cfg = cfg
        self.classes = classes or {g: list(range(1, 16)) for g in (1, 2, 3)}
        self.grade.blockSignals(True)
        self.grade.clear()
        for g in self.classes:
            self.grade.addItem(f"{g}학년", g)
        self.grade.blockSignals(False)
        gi = self.grade.findData(cfg.get("grade"))
        self.grade.setCurrentIndex(gi if gi >= 0 else 0)
        self._fill_classes()
        ci = self.klass.findData(cfg.get("class_nm"))
        if ci >= 0:
            self.klass.setCurrentIndex(ci)
        self.key.setText(cfg.get("widget_key", ""))
        hi = self.hotkey.findData(cfg.get("hotkey", ""))
        self.hotkey.setCurrentIndex(hi if hi >= 0 else 0)
        self.autostart.setChecked(bool(cfg.get("autostart")))
        self.autostart.setEnabled(HAS_HOTKEY)
        tip = ("⌃ Control · ⌥ Option · ⌘ Command" if IS_MAC else "Win+G는 Xbox 게임바가 쓰고 있어 다른 조합을 써요")
        self.note.setText(f'{cfg.get("school_name", "")} 기준 · {tip}')
        self.note.setStyleSheet(f"color:{FAINT}; background:transparent;")
        self.refit()

    def _fill_classes(self):
        g = self.grade.currentData()
        keep = self.klass.currentData()
        self.klass.clear()
        for c in self.classes.get(g, []):
            self.klass.addItem(f"{c}반", c)
        i = self.klass.findData(keep)
        if i >= 0:
            self.klass.setCurrentIndex(i)

    def _save(self):
        key = self.key.text().strip()
        if key and not key.isascii():
            self.note.setText("위젯 키에 한글이 들어갔어요. 한/영 키로 영문으로 바꾼 뒤 다시 입력해 주세요.")
            self.note.setStyleSheet(f"color:{RED}; background:transparent;")
            self.key.clear()
            self.key.setFocus()
            self.refit()
            return
        self.note.setStyleSheet(f"color:{FAINT}; background:transparent;")
        self.saved.emit({
            "grade": self.grade.currentData() or 0,
            "class_nm": self.klass.currentData() or 0,
            "widget_key": self.key.text().strip(),
            "hotkey": self.hotkey.currentData() or HOTKEY_CHOICES[0],
            "autostart": self.autostart.isChecked(),
        })


class Backdrop(QWidget):
    """화면 전체를 살짝 어둡게. 빈 곳을 누르거나 Esc를 누르면 닫힘. 전역 단축키 메시지도 여기로 옴."""
    clicked = Signal()
    hotkey = Signal()

    def __init__(self):
        super().__init__(None, FLOAT_FLAGS)
        keep_visible(self)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.StrongFocus)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 150))
        # 사이트 배경처럼 은은한 점 무늬
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 18))
        step = 28
        for x in range(step // 2, self.width(), step):
            for y in range(step // 2, self.height(), step):
                p.drawEllipse(QPointF(x, y), 1.1, 1.1)
        p.end()

    def mousePressEvent(self, e):
        self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clicked.emit()

    def nativeEvent(self, event_type, message):
        if winplatform.is_hotkey_message(event_type, message):
            self.hotkey.emit()
            return True, 0
        return False, 0


def app_icon_pixmap(size=64):
    """검정 둥근 사각형 + 흰 7 + 빨간 점 (앱 아이콘, Windows 트레이)"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setBrush(QColor(0, 0, 0))
    p.setPen(QPen(QColor(255, 255, 255, 200), 3))
    p.drawRoundedRect(QRectF(3, 3, 58, 58), 16, 16)
    p.setPen(QColor(255, 255, 255))
    p.setFont(font(38, QFont.Bold, mono=True))
    p.drawText(QRect(0, 0, 64, 64), Qt.AlignCenter, "7")
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(RED))
    p.drawEllipse(QPointF(48, 16), 6, 6)
    p.end()
    return pm


def menubar_icon():
    """맥 메뉴 막대용 흑백 템플릿 아이콘 (다크/라이트 모드에 맞춰 색이 바뀜)"""
    pm = QPixmap(44, 44)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0))
    p.drawRoundedRect(QRectF(4, 4, 36, 36), 10, 10)
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    p.setFont(font(26, QFont.Bold, mono=True))
    p.setPen(QColor(0, 0, 0))
    p.drawText(QRect(0, 0, 44, 44), Qt.AlignCenter, "7")
    p.end()
    pm.setDevicePixelRatio(2)
    icon = QIcon(pm)
    icon.setIsMask(True)
    return icon


def tray_icon():
    return menubar_icon() if IS_MAC else QIcon(app_icon_pixmap(64))


# ------------------------------------------------------------------ 전체 제어
class Overlay(QObject):
    def __init__(self, cfg, screen_rect=None):
        super().__init__()
        self.cfg = cfg
        self.fixed_rect = screen_rect  # 테스트용 화면 크기
        self.visible = False
        self.snapshot = data.load_cache()
        self.classes = {}
        self.pool = QThreadPool.globalInstance()
        self.anims = []
        self.refreshing = False

        self.backdrop = Backdrop()
        self.backdrop.clicked.connect(self.hide)
        self.backdrop.hotkey.connect(self.toggle)
        self.top = TopBar()
        self.meal = MealCard()
        self.timetable = TimetableCard(cfg)
        self.notice = NoticeCard()
        self.settings = SettingsCard(cfg)
        self.cards = {"meal": self.meal, "timetable": self.timetable, "notice": self.notice}

        self.top.close_btn.clicked.connect(self.hide)
        self.top.refresh_btn.clicked.connect(self.refresh)
        self.top.gear_btn.clicked.connect(self.toggle_settings)
        self.settings.cancel.clicked.connect(self.close_settings)
        self.settings.saved.connect(self.apply_settings)
        for card in self.cards.values():
            card.set_pinned(card.key in cfg.get("pinned", []))
            card.pin_toggled.connect(self.on_pin)
            card.moved.connect(self.on_moved)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.tick)
        self.clock_timer.start(15 * 1000)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start(max(5, int(cfg.get("refresh_minutes", 30))) * 60 * 1000)

        self.tray = None
        self.hotkey_ok = False
        self.render()

    # ---------------------------------------------------------- 화면 배치
    def screen_rect(self):
        if self.fixed_rect:
            return self.fixed_rect
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def layout_windows(self):
        area = self.screen_rect()
        self.backdrop.setGeometry(area if self.fixed_rect else (QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).geometry())
        for w in [self.top, *self.cards.values(), self.settings]:
            w.refit()
        gap = 20
        top_y = area.top() + int(area.height() * 0.07)
        self.top.move(area.center().x() - self.top.width() // 2, top_y)
        row_y = top_y + self.top.height() + 26
        order = [self.meal, self.timetable, self.notice]
        total = sum(c.width() for c in order) + gap * (len(order) - 1)
        x = area.center().x() - total // 2
        saved = self.cfg.get("positions", {})
        for c in order:
            pos = saved.get(c.key)
            if pos:
                px = area.left() + int(pos[0] * area.width())
                py = area.top() + int(pos[1] * area.height())
                px = max(area.left(), min(px, area.right() - c.width()))
                py = max(area.top(), min(py, area.bottom() - 80))
                c.move(px, py)
            else:
                c.move(x, row_y)
            x += c.width() + gap
        self.settings.move(area.center().x() - self.settings.width() // 2, row_y + 30)

    # ---------------------------------------------------------- 데이터
    def render(self):
        today = dt.date.today()
        self.meal.update_data(self.snapshot, today)
        self.timetable.update_data(self.snapshot, today)
        self.notice.update_data(self.snapshot, today)
        self.tick()

    def tick(self):
        updated = ""
        stamps = [v for v in self.snapshot.get("updated", {}).values() if v]
        if stamps:
            updated = max(stamps)[11:16]
        hk = hotkey_label(self.cfg.get("hotkey", ""))
        if not HAS_HOTKEY:
            hk = "트레이 아이콘으로 열기"
        elif not self.hotkey_ok:
            hk += " (사용 불가)"
        self.top.tick(self.cfg.get("school_name", ""), updated, hk)
        if self.visible or any(c.pinned for c in self.cards.values()):
            self.timetable.render()

    def refresh(self):
        if self.refreshing:
            return
        self.refreshing = True
        self.top.refresh_btn.active = True
        self.top.refresh_btn.update()
        cfg = dict(self.cfg)
        prev = self.snapshot
        self.pool.start(Task(lambda: data.refresh_all(cfg, prev), self._on_refreshed))

    def _on_refreshed(self, result):
        self.refreshing = False
        self.top.refresh_btn.active = False
        self.top.refresh_btn.update()
        if isinstance(result, Exception):
            return
        self.snapshot = result
        try:
            data.save_cache(result)
        except OSError:
            pass
        self.render()
        if self.visible:
            self.layout_windows()

    # ---------------------------------------------------------- 열기/닫기 (애니메이션)
    def toggle(self):
        self.hide() if self.visible else self.show()

    def show(self):
        if self.visible:
            return
        self.visible = True
        self.render()
        self.layout_windows()
        self._fade(self.backdrop, 0, 160)
        macplatform.activate_app()
        self.backdrop.activateWindow()
        self.backdrop.setFocus()
        for i, w in enumerate([self.top, self.meal, self.timetable, self.notice]):
            QTimer.singleShot(40 + i * 45, lambda w=w: self._fade(w, 18, 260))
        stale = not self.snapshot.get("updated") or self.snapshot.get("timetable_key") != f'{self.cfg.get("grade")}-{self.cfg.get("class_nm")}'
        if stale:
            self.refresh()
        if not self.cfg.get("grade"):
            QTimer.singleShot(420, self.toggle_settings)

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        self._fade_out(self.backdrop)
        self._fade_out(self.top)
        self._fade_out(self.settings)
        for card in self.cards.values():
            if not card.pinned:
                self._fade_out(card)

    def _fade(self, w, rise, ms):
        """아래에서 살짝 떠오르며 나타나기."""
        end = w.pos()
        w.setWindowOpacity(0.0)
        w.move(end + QPoint(0, rise))
        w.show()
        w.raise_()
        group = QParallelAnimationGroup(self)
        a1 = QPropertyAnimation(w, b"windowOpacity", group)
        a1.setDuration(ms)
        a1.setStartValue(0.0)
        a1.setEndValue(1.0)
        a1.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(a1)
        if rise:
            a2 = QPropertyAnimation(w, b"pos", group)
            a2.setDuration(ms + 60)
            a2.setStartValue(end + QPoint(0, rise))
            a2.setEndValue(end)
            a2.setEasingCurve(QEasingCurve.OutBack)
            group.addAnimation(a2)
        self._run(group)

    def _fade_out(self, w):
        if not w.isVisible():
            return
        a = QPropertyAnimation(w, b"windowOpacity", self)
        a.setDuration(140)
        a.setStartValue(w.windowOpacity())
        a.setEndValue(0.0)
        a.setEasingCurve(QEasingCurve.InCubic)
        a.finished.connect(w.hide)
        self._run(a)

    def _run(self, anim):
        self.anims.append(anim)
        anim.finished.connect(lambda: self.anims.remove(anim) if anim in self.anims else None)
        anim.start()

    # ---------------------------------------------------------- 고정 / 위치 / 설정
    def on_pin(self, key, on):
        pinned = set(self.cfg.get("pinned", []))
        pinned.add(key) if on else pinned.discard(key)
        self.cfg["pinned"] = sorted(pinned)
        save_config(self.cfg)

    def on_moved(self, key):
        area = self.screen_rect()
        w = self.cards[key]
        self.cfg.setdefault("positions", {})[key] = [
            round((w.x() - area.left()) / max(1, area.width()), 4),
            round((w.y() - area.top()) / max(1, area.height()), 4)]
        save_config(self.cfg)

    def show_pinned(self):
        """프로그램 시작 시 고정된 카드는 바로 화면에 띄움."""
        self.layout_windows()
        for card in self.cards.values():
            if card.pinned:
                self._fade(card, 0, 200)

    def _dim(self, on):
        for card in [self.top, *self.cards.values()]:
            if card.isVisible():
                a = QPropertyAnimation(card, b"windowOpacity", self)
                a.setDuration(180)
                a.setStartValue(card.windowOpacity())
                a.setEndValue(0.35 if on else 1.0)
                self._run(a)

    def close_settings(self):
        if self.settings.isVisible():
            self._fade_out(self.settings)
            self._dim(False)

    def toggle_settings(self):
        if self.settings.isVisible():
            self.close_settings()
            return
        if not self.visible:
            self.show()
        self.settings.load(self.cfg, self.classes)
        self.settings.refit()
        area = self.screen_rect()
        self.settings.move(area.center().x() - self.settings.width() // 2, self.top.y() + self.top.height() + 40)
        self._dim(True)
        self._fade(self.settings, 14, 220)
        self.settings.activateWindow()
        if not self.classes:
            cfg = dict(self.cfg)
            self.pool.start(Task(lambda: data.fetch_classes(cfg, dt.date.today().year), self._on_classes))

    def _on_classes(self, result):
        if isinstance(result, dict) and result:
            self.classes = result
            if self.settings.isVisible():
                self.settings.load(self.cfg, self.classes)

    def apply_settings(self, values):
        old_hotkey = self.cfg.get("hotkey")
        self.cfg.update(values)
        save_config(self.cfg)
        if HAS_HOTKEY:
            try:
                (macplatform if IS_MAC else winplatform).set_autostart(bool(values["autostart"]))
            except OSError:
                pass
            if values["hotkey"] != old_hotkey:
                self.register_hotkey()
        self.close_settings()
        self.timetable.cfg = self.cfg
        self.render()
        self.refresh()

    # ---------------------------------------------------------- 단축키 / 트레이
    def register_hotkey(self):
        if not HAS_HOTKEY:
            return
        text = self.cfg.get("hotkey", "Ctrl+Alt+G")
        try:
            if IS_MAC:
                # Carbon 콜백 안에서 창을 바로 건드리지 않고 이벤트 루프로 넘김
                self.hotkey_ok = macplatform.register_hotkey(text, lambda: QTimer.singleShot(0, self.toggle))
            else:
                self.hotkey_ok = winplatform.register_hotkey(int(self.backdrop.winId()), text)
        except (ValueError, OSError):
            self.hotkey_ok = False
        if not self.hotkey_ok and self.tray:
            self.tray.showMessage(APP_TITLE, f'단축키 {hotkey_label(text)}를 쓸 수 없어요. 설정에서 다른 조합을 골라 주세요.',
                                  QSystemTrayIcon.Warning, 6000)
        self.tick()

    def setup_tray(self, quit_fn):
        self.tray = QSystemTrayIcon(tray_icon())
        self.tray.setToolTip(f"{APP_TITLE} 위젯")
        menu = QMenu()
        menu.setStyleSheet("QMenu{background:#1c1c1c;color:#fff;border:1px solid #333;padding:6px;}"
                           "QMenu::item{padding:6px 18px;border-radius:6px;} QMenu::item:selected{background:#ff3b30;}")
        for text, fn in (("열기", self.show), ("새로고침", self.refresh), ("설정", self.toggle_settings)):
            act = QAction(text, menu)
            act.triggered.connect(fn)
            menu.addAction(act)
        menu.addSeparator()
        quit_act = QAction("종료", menu)
        quit_act.triggered.connect(quit_fn)
        menu.addAction(quit_act)
        self.tray.setContextMenu(menu)
        if not IS_MAC:  # 맥은 아이콘을 누르면 메뉴가 열림
            self.tray.activated.connect(lambda reason: self.toggle() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self._tray_menu = menu
