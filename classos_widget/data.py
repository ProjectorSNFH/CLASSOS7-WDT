"""급식·시간표(나이스)와 수행평가·안내(CLASS(OS) 7 DX)를 가져오는 부분. Qt 없이 동작함."""
import datetime as dt
import json
import ssl
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .config import cache_path

NEIS = "https://open.neis.go.kr/hub/"
UA = "CLASSOS7-Widget/1.0"
TIMEOUT = 12


class FetchError(Exception):
    pass


_SSL = None


def _ssl_context():
    """https 인증서 확인용. python.org 계열 Python(맥 Actions 빌드)은 시스템 인증서를 못 읽으므로
    certifi 묶음을 쓰고, 없으면 기본값."""
    global _SSL
    if _SSL is None:
        try:
            import certifi
            _SSL = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            _SSL = ssl.create_default_context()
    return _SSL


def _get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as res:
            body = res.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("message")
        except Exception:
            msg = None
        raise FetchError(msg or f"서버 오류 ({e.code})")
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):
            raise FetchError("보안 인증서를 확인하지 못했어요 (학교망 필터나 시계 설정 확인)")
        raise FetchError("인터넷 연결을 확인하세요")
    except (TimeoutError, OSError):
        raise FetchError("인터넷 연결을 확인하세요")
    try:
        return json.loads(body)
    except ValueError:
        raise FetchError("응답을 읽을 수 없습니다")


def ymd(day):
    return day.strftime("%Y%m%d")


def _neis_rows(service, cfg, **params):
    query = {
        "Type": "json", "pIndex": 1, "pSize": 300,
        "KEY": cfg.get("neis_key", ""),
        "ATPT_OFCDC_SC_CODE": cfg["office_code"],
        "SD_SCHUL_CODE": cfg["school_code"],
    }
    query.update(params)
    data = _get_json(NEIS + service + "?" + urllib.parse.urlencode(query))
    if service not in data:
        result = data.get("RESULT", {})
        if result.get("CODE") == "INFO-200":  # 해당 데이터 없음
            return []
        raise FetchError(result.get("MESSAGE") or "나이스 응답 오류")
    return data[service][1].get("row", [])


ALLERGY = re.compile(r"\s*\(\s*[\d.\s]+\)")


def clean_dish(text):
    text = ALLERGY.sub("", text)
    text = re.sub(r"[*#]", "", text)
    return text.strip()


def fetch_meals(cfg, start, days=10):
    rows = _neis_rows("mealServiceDietInfo", cfg,
                      MLSV_FROM_YMD=ymd(start), MLSV_TO_YMD=ymd(start + dt.timedelta(days=days)))
    meals = {}
    for r in rows:
        dishes = [clean_dish(d) for d in re.split(r"<br\s*/?>", r.get("DDISH_NM", ""))]
        entry = {"type": r.get("MMEAL_SC_NM", ""), "items": [d for d in dishes if d], "kcal": r.get("CAL_INFO", "")}
        meals.setdefault(r["MLSV_YMD"], []).append(entry)
    order = {"조식": 0, "중식": 1, "석식": 2}
    for day in meals:
        meals[day].sort(key=lambda m: order.get(m["type"], 9))
    return meals


def fetch_timetable(cfg, start, days=10):
    if not cfg.get("grade") or not cfg.get("class_nm"):
        raise FetchError("설정에서 학년·반을 고르세요")
    rows = _neis_rows("misTimetable", cfg,
                      GRADE=cfg["grade"], CLASS_NM=cfg["class_nm"],
                      TI_FROM_YMD=ymd(start), TI_TO_YMD=ymd(start + dt.timedelta(days=days)))
    table = {}
    for r in rows:
        try:
            period = int(r.get("PERIO", 0))
        except ValueError:
            continue
        subject = (r.get("ITRT_CNTNT") or "").strip().lstrip("-").strip()
        day = table.setdefault(r["ALL_TI_YMD"], {})
        if period and subject and period not in day:  # 나이스가 같은 교시를 중복으로 줄 때가 있음
            day[period] = subject
    return {d: [{"period": p, "subject": s} for p, s in sorted(v.items())] for d, v in table.items()}


def fetch_classes(cfg, year):
    rows = _neis_rows("classInfo", cfg, AY=year)
    classes = {}
    for r in rows:
        try:
            classes.setdefault(int(r["GRADE"]), set()).add(int(r["CLASS_NM"]))
        except (KeyError, ValueError):
            continue
    return {g: sorted(c) for g, c in sorted(classes.items())}


def fetch_notices(cfg):
    key = (cfg.get("widget_key") or "").strip()
    if not key:
        raise FetchError("설정에서 위젯 키를 입력하세요")
    if not key.isascii():
        raise FetchError("위젯 키에 한글이 들어갔어요. 설정에서 영문으로 다시 입력하세요")
    data = _get_json(cfg["dx_url"].rstrip("/") + "/api/auth/widget", headers={"x-widget-key": key})
    if not data.get("success"):
        raise FetchError(data.get("message") or "불러오기 실패")
    return data.get("notices", [])


def load_cache():
    try:
        with open(cache_path(), encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(snapshot):
    tmp = cache_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False)
    os.replace(tmp, cache_path())


def refresh_all(cfg, previous=None, today=None):
    """세 가지를 각각 가져옴. 하나가 실패해도 나머지는 보여 주고, 실패한 것은 이전(캐시) 값을 유지."""
    today = today or dt.date.today()
    start = today - dt.timedelta(days=today.weekday())  # 이번 주 월요일부터
    prev = previous or {}
    snap = {"meals": prev.get("meals", {}), "timetable": prev.get("timetable", {}),
            "notices": prev.get("notices", []), "errors": {}, "updated": prev.get("updated", {})}
    jobs = (("meals", lambda: fetch_meals(cfg, start, 13)),
            ("timetable", lambda: fetch_timetable(cfg, start, 13)),
            ("notices", lambda: fetch_notices(cfg)))
    for name, job in jobs:
        try:
            snap[name] = job()
            snap["updated"][name] = dt.datetime.now().isoformat(timespec="minutes")
        except FetchError as e:
            snap["errors"][name] = str(e)
        except Exception as e:  # 예상 못 한 응답 형식 등
            snap["errors"][name] = f"오류: {e}"
    snap["timetable_key"] = f'{cfg.get("grade")}-{cfg.get("class_nm")}'
    return snap


# ---------------------------------------------------------------- 화면용 계산

WEEKDAYS = "월화수목금토일"


def day_label(day, today):
    diff = (day - today).days
    name = {0: "오늘", 1: "내일", 2: "모레"}.get(diff)
    base = f"{day.month}/{day.day} ({WEEKDAYS[day.weekday()]})"
    return f"{name} · {base}" if name else base


def school_days(snapshot, today, count=2):
    """오늘(주말이면 다음 평일)부터 학교 가는 날 count개."""
    days, day = [], today
    while len(days) < count and (day - today).days < 14:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def parse_date(text):
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def upcoming_notices(notices, today):
    items = []
    for n in notices:
        d = parse_date(n.get("date"))
        if d is None or d >= today:
            items.append((d or dt.date.max, n, d))
    items.sort(key=lambda x: x[0])
    out = []
    for _, n, d in items:
        if d is None:
            badge = ""
        else:
            diff = (d - today).days
            badge = "D-DAY" if diff == 0 else f"D-{diff}"
        out.append({**n, "badge": badge, "when": f"{d.month}/{d.day} ({WEEKDAYS[d.weekday()]})" if d else "", "days": (d - today).days if d else None})
    return out


def current_period(periods, now):
    """(상태, 교시) — 상태: 'in'(수업 중), 'break'(다음 교시 전), 'before', 'after'."""
    spans = []
    for i, text in enumerate(periods, start=1):
        try:
            a, b = text.split("-")
            h1, m1 = map(int, a.split(":"))
            h2, m2 = map(int, b.split(":"))
            spans.append((i, dt.time(h1, m1), dt.time(h2, m2)))
        except ValueError:
            continue
    t = now.time()
    if not spans:
        return ("after", None)
    if t < spans[0][1]:
        return ("before", 1)
    for i, a, b in spans:
        if a <= t < b:
            return ("in", i)
        if t < a:
            return ("break", i)
    return ("after", None)
