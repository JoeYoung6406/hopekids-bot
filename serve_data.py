# -*- coding: utf-8 -*-
"""從「TC Hope Kids 班表」整理出本週服事與三週班表，給 LINE 卡片和網站服事表共用。

資料來源（試算表要維持「知道連結的使用者可檢視」）：
- 01 排班主控：本週主日日期，以及每個任務的時間、階段、服事環節、崗位、夥伴 1–6、工作指引。
  這是唯一的人員指派來源；02 現場總覽、08 主日時段、09 手機流程、10 夥伴任務都是從它算出來的。
- 06 夥伴名單：網頁上可以點選的名字；B 欄「別名」可填月份班表裡的寫法（例如 Abby 填 Ab）。
- 月份班表（2701 班表、十二月 班表…）：從本週起，這個月剩下的每一週，加上下個月分頁裡的每一週
  （下個月的分頁建好了就整個月都列出來；至少列本週、下週、下下週）。

push_weekly.py 每週三推播時呼叫 build()，同時把結果寫成 data/serve.json；
網站的服事表頁（hopekids-tc/serve/）直接讀這個檔，所以網頁跟 LINE 推播永遠是同一份資料。
「主責備註／待確認」欄是主控人員內部用的，不會寫進網頁資料。

本機預覽：python serve_data.py            # 印出整理結果並寫到 data/serve.json
"""
import csv
import datetime as dt
import io
import json
import os
import re
from pathlib import Path

import requests

SHEET_ID = "1S08InCXZ9Al7I_L1BRRgDmH4w4NQaFTKERJ9-6yVZsQ"
BASE_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}"
MASTER_TAB = ("1882115301", "01 排班主控")   # (gid, 分頁名稱)
ROSTER_TAB = ("312394228", "06 夥伴名單")
OUT_PATH = Path(__file__).with_name("data") / "serve.json"
TAIPEI = dt.timezone(dt.timedelta(hours=8))

ALL_WORDS = {"all", "全體"}
NAME_SPLIT = re.compile(r"[、,，/／\n;；]+")
TIME_RANGE = re.compile(r"(\d{1,2})[:：](\d{2})\s*[–—\-~～至到]+\s*(\d{1,2})[:：](\d{2})")
DATE_RE = re.compile(r"(\d{4})\s*[/\-.年]\s*(\d{1,2})\s*[/\-.月]\s*(\d{1,2})")
ZH_MONTHS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"]
WEEKDAYS = "一二三四五六日"
# 月份班表裡「每一班各自排」的欄位（其他欄位如 Lead、Gatekeeper、敬拜、奉獻是全場共用）
PER_CLASS_HINTS = ("故事", "勞作", "支持", "實習", "青少")
WHEN = ["本週", "下週", "下下週"]


class SheetError(RuntimeError):
    """主控表讀不到或格式認不得。"""


# ---------------------------------------------------------------- 讀取

def _get_rows(url, params):
    try:
        resp = requests.get(url, params=params, timeout=30)
    except requests.RequestException as e:
        print(f"[讀取失敗] {url} {params}：{e}")
        return None
    if resp.status_code != 200 or "<html" in resp.text[:300].lower():
        return None
    resp.encoding = "utf-8"
    return [[(c or "").strip() for c in row] for row in csv.reader(io.StringIO(resp.text))]


def export_tab(gid):
    """用分頁 gid 匯出 CSV：每格都是畫面上顯示的文字，不會被 gviz 猜型別吃掉。"""
    return _get_rows(f"{BASE_URL}/export", {"format": "csv", "gid": gid})


def gviz_tab(name, headers=0):
    """用分頁名稱讀。注意：名稱不存在時 gviz 會默默回傳第一個分頁，呼叫端一定要驗證內容。"""
    return _get_rows(f"{BASE_URL}/gviz/tq", {"tqx": "out:csv", "sheet": name, "headers": headers})


# ---------------------------------------------------------------- 小工具

def parse_date(text):
    m = DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def fmt_date(d):
    return d.strftime("%Y/%m/%d")


def parse_time(text):
    """'07:45–08:00' → ('07:45', '08:00')；認不得就回傳 ('', '')。"""
    m = TIME_RANGE.search(text or "")
    if not m:
        return "", ""
    h1, m1, h2, m2 = m.groups()
    return f"{int(h1):02d}:{m1}", f"{int(h2):02d}:{m2}"


def uniq(items):
    out = []
    for x in items:
        if x and x not in out:
            out.append(x)
    return out


class Names:
    """把月份班表裡各種寫法（Ab、joe）對到夥伴名單上的正式名字。"""

    def __init__(self, roster, aliases=None):
        self.roster = list(roster)
        self.lookup = {n.casefold(): n for n in self.roster}
        for name, alias_list in (aliases or {}).items():
            for a in alias_list:
                self.lookup.setdefault(a.casefold(), name)

    def canon(self, raw):
        raw = raw.strip()
        key = raw.casefold()
        if key in self.lookup:
            return self.lookup[key]
        # 英文名縮寫（Ab → Abby）：名單裡只有一個名字以它開頭才算數
        if re.fullmatch(r"[a-z]{2,}", key):
            hits = [n for n in self.roster if n.casefold().startswith(key)]
            if len(hits) == 1:
                return hits[0]
        return raw

    def split(self, text):
        """'辰翰、Cody\\n阿雯' → ['辰翰', 'Cody', '阿雯']；All／全體不算個人。"""
        return uniq(self.canon(p) for p in NAME_SPLIT.split(text or "")
                    if p.strip() and p.strip().casefold() not in ALL_WORDS)


def looks_like_name(s):
    return 0 < len(s) <= 12 and not re.search(r"[\s\d:：（）()]", s)


# ---------------------------------------------------------------- 01 排班主控

def parse_master(rows):
    """回傳 (主日日期, 任務清單)。格式認不得就丟 SheetError。"""
    service_date = None
    header_i = None
    for i, row in enumerate(rows):
        if service_date is None:
            for j, cell in enumerate(row):
                if "服事日期" in cell:
                    rest = [c for c in row[j + 1:] if c]
                    service_date = parse_date(rest[0] if rest else cell)
                    break
        if "任務碼" in row and any(c.startswith("崗位") for c in row):
            header_i = i
            break
    if header_i is None:
        raise SheetError("主控表找不到「任務碼／崗位」那一列表頭")
    if service_date is None:
        raise SheetError("主控表找不到「服事日期」")

    head = rows[header_i]

    def col(pred):
        return next((j for j, h in enumerate(head) if pred(h)), None)

    c_id = col(lambda h: h == "任務碼")
    c_time = col(lambda h: h == "時間")
    c_phase = col(lambda h: h == "階段")
    c_seg = col(lambda h: "環節" in h)
    c_role = col(lambda h: h.startswith("崗位"))
    c_people = [j for j, h in enumerate(head) if re.fullmatch(r"夥伴\s*\d+", h)]
    c_assigned = col(lambda h: h.startswith("已指派"))
    c_guide = col(lambda h: "指引" in h)
    c_status = col(lambda h: h.startswith("排班狀態"))
    if c_time is None or c_seg is None or c_role is None or not (c_people or c_assigned is not None):
        raise SheetError(f"主控表表頭缺欄位：{head}")

    def cell(row, j):
        return row[j] if j is not None and j < len(row) else ""

    tasks = []
    for row in rows[header_i + 1:]:
        time_txt, seg = cell(row, c_time), cell(row, c_seg)
        if not time_txt and not seg:
            continue            # T35 之後的預留空列
        raw_people = [cell(row, j) for j in c_people if cell(row, j)]
        if not raw_people and c_assigned is not None:
            raw_people = NAME_SPLIT.split(cell(row, c_assigned))
        raw_people = [p.strip() for p in raw_people if p.strip()]
        everyone = any(p.casefold() in ALL_WORDS for p in raw_people)
        start, end = parse_time(time_txt)
        tasks.append({
            "id": cell(row, c_id),
            "time": f"{start}–{end}" if start else time_txt,
            "start": start,
            "end": end,
            "phase": cell(row, c_phase),
            "segment": seg,
            "role": cell(row, c_role),
            "people": uniq(p for p in raw_people if p.casefold() not in ALL_WORDS),
            "all": everyone,
            "guide": cell(row, c_guide),
            "status": cell(row, c_status),
        })
    if not tasks:
        raise SheetError("主控表沒有任何任務列")
    return service_date, tasks


def load_master():
    gid, name = MASTER_TAB
    errors = []
    for label, fetch in (("export", lambda: export_tab(gid)), ("gviz", lambda: gviz_tab(name))):
        rows = fetch()
        if not rows:
            errors.append(f"{label} 讀不到")
            continue
        try:
            return parse_master(rows)
        except SheetError as e:
            errors.append(f"{label}：{e}")
    raise SheetError("讀不到「01 排班主控」（" + "；".join(errors) + "）")


# ---------------------------------------------------------------- 06 夥伴名單

def parse_roster(rows):
    header_i = next((i for i, r in enumerate(rows) if r and r[0].startswith("姓名")), None)
    if header_i is None:
        return [], {}
    head = rows[header_i]
    c_alias = next((j for j, h in enumerate(head) if "別名" in h), None)
    names, aliases = [], {}
    for row in rows[header_i + 1:]:
        name = row[0].strip() if row else ""
        if not name or name.casefold() in ALL_WORDS or name in names:
            continue
        names.append(name)
        if c_alias is not None and c_alias < len(row):
            al = [a.strip() for a in NAME_SPLIT.split(row[c_alias]) if looks_like_name(a.strip())]
            if al:
                aliases[name] = al
    return names, aliases


def load_roster():
    gid, name = ROSTER_TAB
    for fetch in (lambda: export_tab(gid), lambda: gviz_tab(name)):
        rows = fetch()
        if rows:
            names, aliases = parse_roster(rows)
            if names:
                return names, aliases
    print("[夥伴名單] 讀不到 06 夥伴名單，改用主控表裡出現的名字。")
    return [], {}


# ---------------------------------------------------------------- 月份班表

def month_tab_names(year, month):
    zh = ZH_MONTHS[month - 1]
    yymm = f"{year % 100:02d}{month:02d}"
    return [f"{yymm} 班表", f"{yymm}班表", f"{zh}月 班表", f"{zh}月班表",
            f"{month}月班表", f"{month:02d}月班表", f"{month}月 班表"]


def month_header(rows):
    """月份班表的表頭在第一列：大／小班、日期、聖經、…、支持夥伴。不是就回傳 None。"""
    for i, row in enumerate(rows[:3]):
        if "日期" in row and any("大／小班" in c or "大/小班" in c or c.startswith("支持") for c in row):
            return i
    return None


def _cell(row, j):
    return row[j] if j is not None and j < len(row) else ""


def parse_month_weeks(rows, names, year, month):
    """把一整個月份班表切成一週一段，回傳 [(日期, {label, scripture, shared, groups})]。

    日期欄寫成「第四週 12/27」；認不得日期的段落略過。year/month 是這個分頁代表的月份，
    用來補上年份（例如一月分頁裡出現 12/27 就算前一年）。
    """
    hi = month_header(rows)
    if hi is None:
        return []
    head = rows[hi]
    # 合併儲存格的表頭（例如「開場/破冰敬拜」橫跨兩欄）：右邊那欄沿用左邊的名稱
    labels = []
    for j, h in enumerate(head):
        labels.append(h or (head[j - 1] if j and head[j - 1] else ""))
    c_class = next((j for j, h in enumerate(labels) if "小班" in h), 0)
    c_date = labels.index("日期")
    c_bible = labels.index("聖經") if "聖經" in labels else None
    skip_cols = {c_class, c_date, c_bible}

    # 依日期欄切成一週一段（日期在每週第一列，同一週其他班別的日期欄是空的）
    blocks, cur = [], None
    for row in rows[hi + 1:]:
        if not any(row):
            cur = None
            continue
        if _cell(row, c_date):
            cur = [row]
            blocks.append(cur)
        elif cur is not None and len(cur) < 4:
            cur.append(row)

    per_class = {labels[j] for j in range(len(labels))
                 if labels[j] and any(h in labels[j] for h in PER_CLASS_HINTS)}
    for wk in blocks:
        for row in wk[1:]:
            per_class |= {labels[j] for j in range(len(labels)) if labels[j] and _cell(row, j)}

    def role_list(pairs):
        return [{"role": k, "text": "、".join(v), "people": names.split("\n".join(v))}
                for k, v in pairs.items()]

    out = []
    for wk in blocks:
        first = wk[0]
        m = re.search(r"(?<!\d)(\d{1,2})\s*/\s*(\d{1,2})(?!\d)", _cell(first, c_date))
        if not m:
            continue
        mm, dd = int(m.group(1)), int(m.group(2))
        yy = year + (1 if month == 12 and mm == 1 else -1 if month == 1 and mm == 12 else 0)
        try:
            day = dt.date(yy, mm, dd)
        except ValueError:
            continue
        week = {
            "label": re.sub(r"\s+", " ", _cell(first, c_date)),
            "scripture": _cell(first, c_bible),
            "slides": "",
            "shared": [],
            "groups": [],
        }
        shared = {}
        for j, label in enumerate(labels):
            if j in skip_cols or not label or label in per_class:
                continue
            val = _cell(first, j)
            if not val:
                continue
            if "投影片" in label and val.startswith("http"):
                week["slides"] = val
                continue
            shared.setdefault(label, []).append(val)
        week["shared"] = role_list(shared)
        for row in wk:
            roles = {}
            for j, label in enumerate(labels):
                if label in per_class and j not in skip_cols and _cell(row, j):
                    roles.setdefault(label, []).append(_cell(row, j))
            week["groups"].append({"label": _cell(row, c_class), "roles": role_list(roles)})
        out.append((day, week))
    return out


def load_month(year, month, names, cache):
    """找 year/month 的月份班表分頁，回傳 (分頁名稱, [(日期, 週資料)])；找不到回傳 (None, [])。

    驗證：表頭對、有這個月的日期，而且大部分日期是星期日——
    去年同名的舊分頁（例如隱藏的 01月班表）日期會落在別的星期幾，就會被排除。
    """
    for tab in month_tab_names(year, month):
        if tab not in cache:
            cache[tab] = gviz_tab(tab, headers=1) or []
        weeks = parse_month_weeks(cache[tab], names, year, month)
        if not weeks:
            continue
        sundays = sum(1 for d, _ in weeks if d.weekday() == 6)
        in_month = any(d.year == year and d.month == month for d, _ in weeks)
        if in_month and sundays * 2 >= len(weeks):
            return tab, weeks
    return None, []


# ---------------------------------------------------------------- 組合

def build(now=None):
    now = now or dt.datetime.now(TAIPEI)
    service_date, tasks = load_master()
    roster, aliases = load_roster()
    if not roster:
        roster = uniq(p for t in tasks for p in t["people"])
    names = Names(roster, aliases)
    for t in tasks:                       # 主控表是下拉選單，通常已是正式名字；保險起見也對一次
        t["people"] = uniq(names.canon(p) for p in t["people"])

    # 月份班表：這個月從本週起剩下的每一週＋下個月分頁裡的每一週（下個月排好了就整個月都列）。
    # 至少保留本週、下週、下下週三格，還沒排的那週顯示「還沒排好」。
    cache, by_day = {}, {}
    y, m = service_date.year, service_date.month
    for yy, mm in ((y, m), (y + (m == 12), m % 12 + 1)):
        tab, month_weeks = load_month(yy, mm, names, cache)
        kept = [(d, w) for d, w in month_weeks if d >= service_date]
        print(f"[月份班表] {yy}/{mm:02d}："
              + (f"取自「{tab}」，列出 {len(kept)} 週" if tab else "找不到分頁"))
        for d, w in kept:
            by_day.setdefault(d, {**w, "tab": tab})
    for i in range(len(WHEN)):
        by_day.setdefault(service_date + dt.timedelta(days=7 * i), None)
    weeks = []
    for day in sorted(by_day):
        diff = (day - service_date).days
        when = WHEN[diff // 7] if diff % 7 == 0 and diff // 7 < len(WHEN) else ""
        week = by_day[day]
        weeks.append({"when": when, "date": fmt_date(day),
                      "weekday": WEEKDAYS[day.weekday()], "found": bool(week), **(week or {})})

    seen = set(roster)
    extra = []
    for p in [p for t in tasks for p in t["people"]] + [
            p for w in weeks for r in w.get("shared", []) + [r for g in w.get("groups", []) for r in g["roles"]]
            for p in r["people"]]:
        if p not in seen and looks_like_name(p):
            seen.add(p)
            extra.append(p)

    rally = next((t["start"] for t in tasks if "rally" in t["segment"].casefold() and t["start"]), "")
    return {
        "version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "date": fmt_date(service_date),
        "weekday": WEEKDAYS[service_date.weekday()],
        "rally": rally,
        "tasks": tasks,
        "roster": roster,
        "extra_names": extra,
        "weeks": weeks,
    }


def save(data, path=None):
    path = Path(path or os.environ.get("SERVE_JSON") or OUT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[網頁資料] 已寫入 {path}")
    return path


if __name__ == "__main__":
    d = build()
    print(json.dumps(d, ensure_ascii=False, indent=1)[:4000])
    save(d)
