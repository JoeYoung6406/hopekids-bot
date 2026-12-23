# -*- coding: utf-8 -*-
"""Hope Kids Bot — 每週把本週服事夥伴推播到 LINE 群組（Flex 卡片），同時更新網站服事表。

資料來源：Google 試算表「01 排班主控」＋月份班表（公開連結讀取，細節見 serve_data.py）。
每次推播都會把整理好的資料寫成 data/serve.json，GitHub Actions 記錄發送紀錄時一起 commit，
網站 https://joeyoung6406.github.io/hopekids-tc/serve/ 讀的就是這個檔。
執行方式：GitHub Actions 由 Cloudflare Worker 觸發，或本機 DRY_RUN=1 python push_weekly.py 測試。
"""
import json
import os
import re
import sys

import line_account
import notices
import serve_data
import skip

# LINE 卡片上的崗位（依這個順序排列）：(卡片標籤, 主控表「崗位／角色」欄要包含的字)
# - 同一個崗位在「前置作業」和主日時段都有時，取主日時段那一列的人（例如敬拜取「敬拜帶領」）
# - 主控表這週沒有這個崗位的任務就不顯示這一列（例如破冰取消後就不會出現）
# - 支持夥伴不在主控表裡，取自月份班表（"month:大班" = 月份班表大班那一列的支持夥伴）
CARD_ROLES = [
    ("投影", ("投影",)),
    ("破冰", ("破冰",)),
    ("敬拜", ("敬拜",)),
    ("奉獻", ("奉獻",)),
    ("分班引導", ("分班引導",)),
    ("小班故事", ("小班故事",)),
    ("小班勞作", ("小班勞作",)),
    ("小班支持夥伴", "month:小班"),
    ("大班故事", ("大班故事",)),
    ("大班勞作", ("大班勞作",)),
    ("大班支持夥伴", "month:大班"),
]
DUTY_KEYWORDS = ("值日生",)
# 崗位標籤配色（Hope Kids 品牌色循環）
BADGE_COLORS = ["#f2a900", "#ff7a59", "#2bb3a3"]

INK = "#4a3b22"
SUN = "#ffc33b"
CORAL = "#ff7a59"
BG_SOFT = "#fffdf6"

BREAKFAST_URL = "https://sundaylunchtc.paperform.co/"
SERVE_PAGE_URL = "https://joeyoung6406.github.io/hopekids-tc/serve/"
HOME_URL = "https://joeyoung6406.github.io/hopekids-tc/"


def names_for(tasks, keywords):
    """主控表裡崗位含 keywords 的任務負責人；這週沒有這種崗位就回傳 None。"""
    hits = [t for t in tasks if not t["all"] and any(k in t["role"] for k in keywords)]
    if not hits:
        return None
    main = [t for t in hits if "前置" not in t["phase"]] or hits
    return "、".join(serve_data.uniq(p for t in main for p in t["people"]))


def month_support(week, cls):
    """月份班表那一週 cls（大班／小班）的支持夥伴。"""
    for g in (week or {}).get("groups", []):
        if cls in g["label"]:
            for r in g["roles"]:
                if "支持" in r["role"]:
                    return "、".join(r["people"]) or r["text"]
    return ""


def card_rows(data):
    """回傳 ([(崗位標籤, 名字)], 值日生, Rally 說明)。"""
    tasks = data["tasks"]
    this_week = data["weeks"][0] if data.get("weeks") else None
    rows = []
    for label, src in CARD_ROLES:
        if isinstance(src, str) and src.startswith("month:"):
            rows.append((label, month_support(this_week, src.split(":", 1)[1])))
            continue
        names = names_for(tasks, src)
        if names is not None:
            rows.append((label, names))
    duty = names_for(tasks, DUTY_KEYWORDS)
    start = re.sub(r"^0(\d)", r"\1", data.get("rally") or "")
    rally = f"time: {start} 請準時到Main Hall集合" if start else "請準時到Main Hall集合"
    return rows, duty, rally


def role_row(label, name, color):
    return {
        "type": "box",
        "layout": "horizontal",
        "alignItems": "center",
        "spacing": "md",
        "contents": [
            {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": color,
                "cornerRadius": "6px",
                "paddingAll": "4px",
                "width": "96px",
                "contents": [{
                    "type": "text",
                    "text": label,
                    "size": "xs",
                    "weight": "bold",
                    "color": "#ffffff",
                    "align": "center",
                }],
            },
            {
                "type": "text",
                "text": name or "—",
                "size": "sm",
                "color": INK,
                "wrap": True,
                "flex": 1,
            },
        ],
    }


def build_flex(data):
    date_str = data["date"]
    day = f"{date_str} （週{data['weekday']}）"
    rows, duty, rally = card_rows(data)

    body_rows = [role_row(label, name, BADGE_COLORS[i % len(BADGE_COLORS)])
                 for i, (label, name) in enumerate(rows)]
    if duty:
        body_rows.append({"type": "separator", "margin": "md", "color": "#f3e6c8"})
        body_rows.append(role_row("當天值日生", duty, INK))

    bubble = {
        "type": "bubble",
        "size": "mega",
        "header": {
            "type": "box",
            "layout": "vertical",
            "backgroundColor": SUN,
            "paddingAll": "16px",
            "contents": [
                {"type": "text", "text": "HOPE KIDS 台中分部", "size": "xs",
                 "weight": "bold", "color": INK},
                {"type": "text", "text": "本週服事夥伴", "size": "xl",
                 "weight": "bold", "color": INK, "margin": "xs"},
                {"type": "text", "text": day, "size": "sm", "color": INK, "margin": "xs"},
            ],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "backgroundColor": BG_SOFT,
            "spacing": "sm",
            "paddingAll": "16px",
            "contents": (
                [{"type": "text", "text": f"📍 Rally {rally}", "size": "xs",
                  "color": "#a08d6a", "wrap": True, "margin": "none"}]
                + body_rows
            ),
        },
        "footer": {
            "type": "box",
            "layout": "vertical",
            "spacing": "sm",
            "contents": [
                {
                    "type": "button",
                    "style": "primary",
                    "color": CORAL,
                    "height": "sm",
                    "action": {"type": "uri", "label": "主日訂早餐（週四10PM截止）",
                               "uri": BREAKFAST_URL},
                },
                {
                    "type": "button",
                    "style": "primary",
                    "color": INK,
                    "height": "sm",
                    "action": {"type": "uri", "label": "查看完整服事表",
                               "uri": SERVE_PAGE_URL},
                },
                {
                    "type": "button",
                    "style": "secondary",
                    "height": "sm",
                    "action": {"type": "uri", "label": "服事夥伴專區", "uri": HOME_URL},
                },
            ],
        },
    }

    return {
        "type": "flex",
        "altText": f"Hope Kids 本週服事夥伴 {date_str}",
        "contents": bubble,
    }


def main():
    if skip.skipped():
        return

    data = None
    try:
        data = serve_data.build()
    except serve_data.SheetError as e:
        print(f"[錯誤] {e}\n服事表這次不發，網站服事表也維持上一版。")
    notice_cards = notices.today_messages()

    messages = []
    if data:
        serve_data.save(data)       # 網站服事表的資料；Actions 記錄發送紀錄時一起 commit
        messages.append(build_flex(data))
    messages += notice_cards
    if not messages:
        sys.exit(1)                 # 讀不到主控表又沒有通知卡：標成失敗，GitHub 才會寄信提醒

    if os.environ.get("DRY_RUN"):
        print(json.dumps(messages, ensure_ascii=False, indent=2))
        if data:
            rows, duty, rally = card_rows(data)
            print(f"\n[DRY RUN] 日期={data['date']} Rally={rally} 值日生={duty}")
            for label, name in rows:
                print(f"[DRY RUN]   {label}：{name or '—'}")
        print(f"[DRY RUN] 活動通知卡 {len(notice_cards)} 張；這個月使用 {line_account.active_account()} 帳號")
        return

    resp = line_account.push(messages)
    if resp.status_code == 200:
        extra = f"＋活動通知卡 {len(notice_cards)} 張" if notice_cards else ""
        print(f"[成功] 已推播 {data['date'] if data else '（無服事表）'} 服事表{extra}")
        if data is None:
            sys.exit(1)             # 通知卡發了，但服事表沒發成：一樣標成失敗
        return
    print(f"[失敗] {resp.status_code}：{resp.text}")

    # 通知卡有問題時 LINE 會整則退回；至少把服事表單獨發出去，別連累每週提醒
    if data and notice_cards:
        resp = line_account.push(messages[0])
        if resp.status_code == 200:
            print("[警告] 改成只發服事表；活動通知卡沒有發出去，請手動補發")
            return
        print(f"[失敗] 只發服事表也失敗 {resp.status_code}：{resp.text}")
    sys.exit(1)


if __name__ == "__main__":
    main()
