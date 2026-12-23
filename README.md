# Hope Kids Bot

每週三 10:00（台北時間，由 Cloudflare Worker 準時觸發）從 Google 試算表「TC Hope Kids 班表」的
「01 排班主控」與月份班表抓本週服事，排成 Hope Kids 品牌風格的 Flex 卡片推播到 LINE 服事群組，
同時更新網站的服事表頁 <https://joeyoung6406.github.io/hopekids-tc/serve/>。

訊息以官方帳號「**Hope Kids Bot**」的名稱與頭像顯示。

## 網站服事表（hopekids-tc/serve/）

- 每次推播時，`serve_data.py` 把主控表＋月份班表整理成 `data/serve.json`，
  workflow 的「Record send log」步驟會跟 SEND_LOG.md 一起 commit。
- 網站頁面直接讀 `https://raw.githubusercontent.com/JoeYoung6406/hopekids-bot/main/data/serve.json`，
  所以這個 repo 要維持**公開**；網頁內容永遠跟 LINE 卡片是同一份資料（週三 10:00 才換新的一週）。
- 夥伴在頁面上選自己的名字，就能看到自己的時間表（10 夥伴任務）、每個環節的細流
  （02 現場總覽／09 手機流程）、主日時段快覽（08 主日時段），以及月份班表：
  從本週起這個月剩下的每一週，加上下個月分頁的每一週（下個月的分頁建好了就整個月都列出來；
  還沒建時至少列本週、下週、下下週）。
- 主控表的「主責備註／待確認」欄是內部用的，不會寫進網頁資料。
- 停發日（`skip_dates.txt`）、測試 broadcast 都不會更新網頁。
- 本機預覽：`python serve_data.py`（印出整理結果並寫到 `data/serve.json`）。

## 一次性設定步驟

### 1. 建立 LINE Bot（官方帳號）

1. 到 [LINE Developers Console](https://developers.line.biz/console/)
2. 建立（或沿用）一個 Provider → 建立 **Messaging API** channel，名稱填 **Hope Kids Bot**
3. 在「Messaging API」分頁最下方發行 **Channel access token (long-lived)**，複製起來
4. 在「Messaging API」分頁把「允許加入群組（Allow bot to join group chats）」打開

### 2. 把 Bot 加進群組並取得 Group ID

1. 用 channel 頁面上的 QR code 把 Bot 加為好友，邀進服事群組
2. 取得群組 ID（`C` 開頭的字串）：最簡單的方式是暫時把 Webhook URL 指到
   [webhook.site](https://webhook.site) 產生的網址並開啟 Use webhook，
   然後在群組裡隨便說一句話，webhook.site 上收到的 JSON 裡
   `source.groupId` 就是群組 ID。取完可把 webhook 關掉。
   （之前 line-remind 設定過一次，方法相同）

### 3. 設定 GitHub Secrets

在本機執行（或到 repo Settings → Secrets and variables → Actions 手動加）：

```bash
gh secret set LINE_TOKEN --repo JoeYoung6406/hopekids-bot
gh secret set LINE_GROUP_ID --repo JoeYoung6406/hopekids-bot
```

### 4. 測試

到 repo 的 **Actions → Hope Kids 每週服事表推播 → Run workflow** 手動跑一次，
群組應該會收到卡片。

本機測試（不會真的發送，只印出訊息 JSON 與解析結果）：

```bash
DRY_RUN=1 python push_weekly.py
```

## 備用帳號：A 帳號額度用完時，暫時改用 B 帳號

免費方案每月 200 則，而且**推播到群組是按群組人數計費**（25 人的群組推一次＝扣 25 則），
所以某個月推得比較多就可能爆量。這時可以暫時改用第二隻官方帳號（B）發送。

限制：**LINE 一個群組同時只能有一隻官方帳號**，所以兩隻不能同時待在群組裡輪流發，
只能「整個月換成 B」，下個月再換回 A。

### 切換到 B（例：10 月爆量）

1. **在 `account_b_months.txt` 加上月份**（例如 `2026-10`），推上 GitHub。
   列在檔案裡的月份用 B，其他月份自動用 A，不用改程式。
2. **建 B 帳號**（只有第一次需要）：比照上面「1. 建立 LINE Bot」再建一個 Messaging API
   channel，發行 channel access token，然後：

   ```bash
   gh secret set LINE_TOKEN_B --repo JoeYoung6406/hopekids-bot
   ```

3. **在 LINE 群組換 bot**：先把 A 帳號移出群組，再邀 B 帳號進來。
4. **取得 B 看到的 Group ID**：B 的 Webhook URL 暫時指到 [webhook.site](https://webhook.site)
   並開啟 Use webhook，B 一加入群組就會收到 `join` 事件，裡面的 `source.groupId`
   就是它。（LINE 的 ID 會依帳號所屬的 provider 而不同，B 看到的群組 ID 不一定跟 A 一樣，抓一次最保險。）

   ```bash
   gh secret set LINE_GROUP_ID_B --repo JoeYoung6406/hopekids-bot
   ```

   沒設 `LINE_GROUP_ID_B` 的話會沿用 `LINE_GROUP_ID`。

如果某個月列為 B 卻沒有 `LINE_TOKEN_B`，推播會直接失敗（GitHub 會寄信），不會偷偷改用 A。

### 換回 A（例：11 月）

月份不在 `account_b_months.txt` 裡就自動用 A，程式不用動；但**月初第一次推播前**要在
LINE 群組把 B 移出、把 A 邀回來（A 回到同一個群組，原本的 `LINE_GROUP_ID` 照用）。

## 調整

- **暫停某一次推播**：把日期（台北時間 `YYYY-MM-DD`）寫進 `skip_dates.txt`，
  例如 `2026-09-30  # 這週停發`。當天排程照常執行，但腳本會直接結束不發送，
  watchdog 也不會判定漏發而補發（SEND_LOG.md 仍會記成 success）。
  兩支推播腳本（服事表、無法服事日期表單）都吃這份清單；過期的日期留著不影響。
- **指定日期附上活動通知卡**（例如活動出席回覆表單）：在 `notices.py` 的 `NOTICES`
  加上日期（台北 `YYYY-MM-DD`）和卡片。那天 10:00 的每週服事表推播會把卡片一起帶上，
  同一則推播最多 5 張、只算一則額度。**只有週三有效**（只有服事表推播會附上）。
  預覽：`python notices.py 2026-11-11`。通知卡被 LINE 退回時會改成只發服事表，Actions log 會印出警告。
- **發送時間**：由 Cloudflare Worker 的 Cron Trigger 決定（見 `worker/README.md`），
  `weekly.yml` 只保留 `workflow_dispatch`
- **顯示的崗位**：改 `push_weekly.py` 開頭的 `CARD_ROLES`。每一列用主控表「崗位／角色」欄的關鍵字對應，
  同一崗位前置作業和主日時段都有時取主日時段那一列；主控表這週沒有的崗位就不顯示（例如破冰取消了）。
  支持夥伴不在主控表，取自月份班表。
- **Bot 名稱／頭像**：在 LINE Official Account Manager 的帳號設定裡改
- **資料來源**：試算表需維持「知道連結的使用者可檢視」。
  - 「01 排班主控」：用分頁 gid 讀（`serve_data.py` 的 `MASTER_TAB`）。表頭要有「任務碼、時間、階段、
    服事環節、崗位／角色、夥伴 1–6、詳細工作指引」，上方要有「服事日期」那一格。分頁重建、gid 變了要改這裡。
  - 「06 夥伴名單」：網頁上可點選的名字；B 欄「別名」可填月份班表裡的寫法（例如 Abby 那列填 `Ab`）。
  - 月份班表：依序找 `2701 班表`／`2701班表`／`一月 班表`／`一月班表`／`1月班表`／`01月班表`
    這些名字，並用表頭（大／小班、日期、支持夥伴）和當週日期驗證抓對了分頁。
  - 讀不到主控表時這次不發服事表，GitHub Actions 會標成失敗並寄信。
