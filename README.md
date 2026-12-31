# ShupiNade Discord Bot

為 VTuber 粉絲社群打造的 Discord Bot。

使用此程式碼運行中的 Bot：
- 奏的樂音工坊 — 音乃瀬奏
- 枢的天才充電站 — 水宮枢

---

## 目錄

- [功能列表](#功能列表)
- [專案結構](#專案結構)
- [環境需求與安裝](#環境需求與安裝)
- [部署說明](#部署說明)
- [設定檔說明](#設定檔說明)
- [指令一覽](#指令一覽)

---

## 功能列表

### 反應身份組 (`reaction.py`)
- 用戶在指定訊息上加上表符反應，自動獲得對應身份組
- 移除反應則撤銷身份組（基本身份組除外，領取後不會因移除反應而撤銷）
- 領取基本身份組時會自動移除該用戶的反應
- 設定可透過管理員斜線指令動態新增／刪除，並即時重載

### 事件記錄 (`log.py`)
| 類別 | 記錄事件 |
|------|---------|
| 訊息 | 訊息編輯（含前後對比）、訊息刪除（含附檔備份、貼圖標記、轉發的內容；太大的附檔不備份） |
| 成員 | 伺服器暱稱、身份組、伺服器頭像、使用者名稱、顯示名稱、全域頭像更新 |
| 伺服器 | 表符新增／刪除／改名、貼圖新增／刪除／編輯、邀請連結建立、身份組建立／刪除 |

### 小遊戲 (`game.py`)
| 遊戲 | 說明 |
|------|------|
| 擲骰子 | 選擇 1~20 顆骰子，可查看最多 100 筆翻頁紀錄 |
| 骰子挑戰 | 擲出所有骰子同點才能升階，進度持久化存檔 |
| 擲硬幣 | 顯示正／反面圖片，統計各面次數 |
| 二選一遊戲 | 從紅／藍中猜對才能過關，記錄最佳關卡數 |

> 骰子挑戰與二選一遊戲的玩家紀錄存在 SQLite 資料庫 `data/game.db`，每次操作後立即寫入。骰子挑戰每一次擲出的點數也會保存。

### 成員進出管理 (`join.py`)
- 新成員加入：於歡迎頻道發送自訂歡迎訊息（含規則頻道 Mention）
- 成員退出：於伺服器 Log 頻道發送含加入時間、持有身份組的告別訊息
- 依設定自動更新成員數量計數頻道名稱
- 忽略特定測試帳號的進出事件

### 定時任務 (`task.py`)
| 任務 | 觸發時間（台灣時間） | 說明 |
|------|---------|------|
| 每日推薦歌曲 | 每天 08:00 | 從觀看數追蹤清單中隨機推薦一首歌至大廳頻道（跳過指定的直播存檔） |
| 星期一嘲諷 | 每週日 23:30 | 發送貼圖與表符（kanade 專屬） |
| 伺服器改名 | 每日 00:00 | 週一改名為「奏的月曜工坊」、週二改回「奏的樂音工坊」（kanade 專屬） |

> kanade 專屬任務僅在 `settings.json` 的 `guild.kanade` 為 `true` 時啟用。

**長駐語音頻道**：Bot 上線時自動加入 `settings.json` 的 `id.channel.bot.voice` 指定的語音頻道（拒聽），之後每分鐘檢查一次，被踢出、斷線或被移到別的語音頻道時會重新加入。加入失敗時每分鐘重試，後台頻道只會收到第一次的錯誤，成功加入後才會再回報。沒有設定這個欄位就不會加入；原本有設定、改成 `null` 之後，要重啟 Bot 才會離開語音頻道

### YouTube 頻道監控 (`youtube.py`)
透過 YouTube Data API v3 監控指定頻道，每分鐘輪詢一次；表定開台時間 30 分鐘內改為每 5 秒輪詢一次以即時偵測開台：

| 事件 | 通知內容 |
|------|---------|
| 新影片上傳 | 影片標題、縮圖、連結 |
| 直播待機室建立 | 預定開台時間 |
| 直播開始 | 直播通知身份組 ping + 實際開台時間 |
| 直播結束 | 結束時間 + 直播時長 |
| 標題／開台時間／封面圖變更 | 前後對比 |
| 訂閱數變動 | 訂閱數增加時通知 |
| 影片數里程碑 | 每達 100 支影片時通知 |
| 總觀看數里程碑 | 每達 1000 萬次時通知 |
| 影片觀看數追蹤 | 追蹤清單中的影片每超過 10 萬次通知一次 |
| 直播聊天室監控 | 偵測目標頻道清單（Hololive／にじさんじ 等）成員或版主留言，套用表符對應後轉發至 Discord |

### 訊息功能 (`message.py`)
- **防洗頻**（釘選通知等系統訊息不檢查）：
  - 重複訊息洗頻：10 秒內同一人送出 4 則以上內容、附檔、貼圖皆相同的訊息（轉發的訊息比對轉發的內容）
  - 大量訊息洗頻：10 秒內同一人送出 11 則以上訊息
  - 陷阱頻道：在指定的陷阱頻道發言即觸發
  - 觸發後移除基本身份組、刪除違規時間區間內的訊息，並於違規記錄頻道發送懲處紀錄（陷阱則於陷阱頻道提示）
- **訊息反應**（依 `message_react` 設定）：對符合 Regex 的訊息加表符、回覆或發送訊息，`{mention_self}` 代表 @Bot
- **貼圖反應**（依 `sticker_react` 設定）：對指定貼圖 ID 加表符、回覆或發送訊息
- **Bot 對話**（限指定頻道）：回應是／否、可以／不可以、會／不會、機率查詢、求籤、多選一等問題。求籤的結果會存進資料庫 `data/game.db`（後台頻道的求籤當成測試，不記錄），目前沒有查詢的功能
- **私訊轉發**：將用戶私訊內容（含附檔、貼圖）轉發至後台頻道，並自動回覆設定的訊息

### 伺服器紀錄 (`archive.py`)
- **即時歸檔**：伺服器的新訊息（含 Bot 發的）當下就存進 `data/guild.db`。訊息被編輯時，變更前後的內容和附件會記在 `change_log`；被刪除的訊息只記下刪除時間，內容會留著。誰按了、收回了哪個反應也會記錄。私訊和後台頻道不歸檔
- **伺服器資料**：成員、身份組、頻道、表符、貼圖、邀請連結、封鎖、審核日誌有變動時，當下就更新 `data/guild.db`。前五種的資料變更前後的值，都會記在 `change_log`。離開的成員和被刪除的身份組、頻道、表符、貼圖會留著紀錄；原本就有的資料，要掃描過一次才會存進去
- **附件**：成員新發的附件（包含轉發的訊息裡的）會下載到 `data/attachments/`，依月份分資料夾。最多占用 9 GB（`cogs/archive.py` 的 `ATTACHMENT_LIMIT`），到上限時會通知後台頻道，之後放不下的附件不再下載。下載失敗時會重試幾次，Bot 重新啟動時，也會接著下載 1 天內還沒下載到的附件。刪掉或搬走舊的月份資料夾後，要重新載入 `archive` 模組才會重新計算用量
- **掃描過去的訊息**：在後台頻道用 `!archive start` 開始，會掃過 Bot 看得到的所有頻道和討論串（含封存的，後台頻道除外），同時存下成員、身份組、表符、貼圖、邀請連結、封鎖名單、審核日誌。每次抓 100 則，中斷後再執行會從停的地方接著掃。網路中斷或 Discord 暫時出錯時會自動重試約 4 分鐘，還是失敗的項目會列在完成通知裡
- **自動掃描**：手動開始過一次掃描之後，Bot 每次啟動、或斷線後重新連線時，都會自動再掃一次（正在掃描時，會等掃完再掃一次），補上離線期間漏掉的訊息和變動，包含上次掃描之後的訊息被編輯或刪除。掃完只會顯示在終端機，有抓不到的項目時才會通知後台頻道
- **補登舊的求籤**：掃完之後用 `!archive omikuji` 從歸檔的訊息找出以前的求籤結果，確認數字後再寫進 `data/game.db`。籤種是用 `settings.json` 裡的圖片網址認的，換掉的舊籤圖會列成「不認得的籤」，不會寫入

> 過去的附件只會記錄檔名、大小、格式，不會下載（1 天內的除外，見上面的附件）。抓不到的有：Bot 沒有權限看的頻道、掃描前就已經刪除的訊息。

### 斜線指令與工具 (`slash.py`)
- 身份組領取設定面板、訊息管理、溫度單位換算等，詳見[指令一覽](#指令一覽)
- 服務台按鈕：用戶點擊後建立專屬討論串並通知管理員
- 右鍵選單「忘記切輸入法轉換器」：將選取訊息以注音鍵位還原成正確中文（透過 Google Input Tools API）

---

## 專案結構

```
/
├── app.py                    # Bot 入口點，含終端機 load/unload/reload 指令
├── requirements.txt          # Python 相依套件清單
├── .env                      # BOT_TOKEN 與 YOUTUBE_API_KEY
├── utils/                    # 各模組共用的程式
│   ├── __init__.py           # 讓 Python 把 utils 當成本專案的套件（內容只有註解，不可刪）
│   ├── classes.py            # 基礎類別 MyBot, MyCog, MyView, MyModal
│   ├── functions.py          # 工具函式（讀寫 JSON、時間、URL 解析、表符驗證等）
│   ├── commands_group.py     # 斜線指令群組與權限檢查
│   ├── database.py           # SQLite 資料庫的共用程式（開啟連線）
│   ├── game_db.py            # 存取 data/game.db（遊戲紀錄、求籤紀錄）
│   └── guild_db.py           # 存取 data/guild.db（伺服器的資料、訊息）
├── cogs/
│   ├── archive.py            # 伺服器紀錄、掃描過去的訊息
│   ├── game.py               # 小遊戲
│   ├── join.py               # 成員進出處理
│   ├── log.py                # 事件記錄
│   ├── message.py            # 訊息處理、防洗頻
│   ├── reaction.py           # 反應身份組
│   ├── slash.py              # 各類斜線指令與右鍵選單
│   ├── task.py               # 定時任務
│   └── youtube.py            # YouTube 頻道監控
├── image/                    # YouTube 直播縮圖暫存資料夾（需存在）
└── data/                     # 每個 Bot 各自的資料（不進版控）
    ├── settings.json         # 伺服器設定（ID、功能開關、骰子表符等）
    ├── youtube_data.json     # YouTube 監控資料
    ├── game.db               # SQLite 資料庫：遊戲紀錄、求籤紀錄（由程式自動建立）
    ├── guild.db              # SQLite 資料庫：伺服器的資料、訊息（由程式自動建立）
    └── attachments/          # 伺服器紀錄下載的附件（由程式自動建立）
```

> 資料夾和 `.py` 檔名一律用小寫；部署的主機（Linux）會區分大小寫，名稱大小寫不一致時模組會載入失敗。

> 注意：`.env` 和 `data/` 的內容每個 Bot 都不同，請勿混用。開發用的電腦上，兩個 Bot 各自的這兩樣放在 `bots/`（不進版控），部署時把對應那一份的 `.env` 和 `data/` 放到主機上與 `app.py` 同層的位置：
>
> ```
> bots/
> ├── su/
> │   ├── .env
> │   └── data/
> │       ├── settings.json
> │       ├── youtube_data.json
> │       └── game.db
> └── kanade/
>     ├── .env
>     └── data/
>         ├── settings.json
>         ├── youtube_data.json
>         └── game.db
> ```

---

## 環境需求與安裝

- Python 3.11+

### 安裝相依套件

```bash
pip install -r requirements.txt
```

或手動安裝：

```bash
pip install discord.py python-dotenv pytchat httpx emoji PyNaCl davey
```

| 套件 | 用途 |
|------|------|
| `discord.py` | Discord Bot 框架（內含 `aiohttp`，供 API 請求使用） |
| `python-dotenv` | 從 `.env` 讀取 Token 與 API 金鑰 |
| `pytchat` | 讀取 YouTube 直播聊天室 |
| `httpx` | 供 pytchat 聊天室監測使用的 HTTP 客戶端（程式中自訂相容處理） |
| `emoji` | 驗證 Unicode 表符格式 |
| `PyNaCl`、`davey` | 語音頻道連線相依套件（discord.py 語音功能需要，少一個就無法加入語音頻道） |

---

## 部署說明

### 1. 設定 `.env`

在專案根目錄（與 `app.py` 同層）建立 `.env` 檔：

```env
BOT_TOKEN=你的_Bot_Token
YOUTUBE_API_KEY=你的_YouTube_Data_API_金鑰
```

### 2. 準備 `data/` 資料夾

根據要部署的 Bot（su 或 kanade），將對應的設定檔放入 `data/` 資料夾：

```
data/
├── settings.json
└── youtube_data.json
```

> 兩個 Bot 各自部署在不同主機上，每個環境只有一份 `data/`。

> `data/game.db`（遊戲紀錄和求籤紀錄的資料庫）不需要事先準備：`data/` 裡沒有這個檔案時，Bot 載入 `game` 模組會自動建立一個空的，並在終端機顯示「建立資料庫: data/game.db」。`data/guild.db`（伺服器的資料、訊息）也是一樣，由 `archive` 模組建立。更新程式時不要覆蓋或刪除這兩個檔案，否則這些紀錄會消失。

### 3. 建立 `image/` 資料夾

YouTube 監控會將直播縮圖暫存於 `image/`，請確保此資料夾存在。

### 4. 啟動 Bot

```bash
python app.py
```

Bot 啟動後會自動載入 `cogs/` 下所有 `.py` 模組，並同步斜線指令至 Discord。

### 終端機指令

Bot 執行期間可於終端機輸入指令熱重載模組（`<模組名>` 為 `cogs/` 下的檔名，不含副檔名）：

| 指令 | 說明 |
|------|------|
| `l <模組名>` | 載入指定 Cog |
| `ul <模組名>` | 卸載指定 Cog |
| `rl <模組名>` | 重新載入指定 Cog |

> `utils/` 裡的程式改過之後要重啟 Bot 才會生效，只用 `rl` 重新載入 `cogs/` 的模組不會更新到。

---

## 設定檔說明

### `data/settings.json`

```jsonc
{
    "id": {
        "guild": 伺服器ID,
        "role": {
            "basic": 基本身份組ID,          // 加入伺服器後透過反應領取
            "admin": 管理員身份組ID,
            "sub_admin": 副管理員身份組ID,   // 可設為 null
            "stream_notice": 直播通知身份組ID
        },
        "channel": {
            "welcome": 歡迎頻道ID,
            "rule": 規則頻道ID,
            "member_count": 成員計數頻道ID,
            "report": 服務台討論串父頻道ID,
            "penalty": 違規記錄頻道ID,
            "trap": 陷阱頻道ID,             // 於此頻道發言即觸發懲處
            "log": {
                "message": 訊息Log頻道ID,
                "member": 成員Log頻道ID,
                "guild": 伺服器Log頻道ID
            },
            "bot": {
                "chat": Bot對話頻道ID,
                "game": 遊戲指令頻道ID,
                "panel": Bot後台頻道ID,      // 上線通知與錯誤回報
                "voice": 掛機用的語音頻道ID   // Bot 上線後會一直待在這裡，可設為 null
            },
            "chat": {
                "lobby": 大廳頻道ID,         // 每日推薦歌曲發送至此
                "stream": 直播討論頻道ID,     // 直播中會改名並轉發聊天室留言
                "oshi": 推文頻道ID           // 新影片與頻道里程碑通知
            },
            "youtube": {
                "video_upload": 影片通知頻道ID,
                "video_views": 觀看數里程碑頻道ID
            }
        }
    },
    "reaction_role": [
        {
            "role_id": 身份組ID,
            "reaction": "表符（支援自訂表符格式 <:name:id>）",
            "message_url": "Discord 訊息完整 URL"
        }
    ],
    "image": {
        "omikuji": [ { "name": "籤名", "url": "圖片URL（不含副檔名）" } ],
        "coin":    [ { "name": "裏/表", "url": "圖片URL（不含副檔名）" } ]
    },
    "welcome_message": "歡迎訊息，可用 {member} {guild} {rule_channel} 作為變數",
    "functions": {
        "first_person": "Bot 的第一人稱稱呼",
        "member_counter": {
            "enable": true,
            "name": "頻道名稱格式，可用 {member_count} 作為變數"
        },
        "message_react": {
            "觸發關鍵字（支援 Regex，{mention_self} 代表 @Bot）": {
                "reaction": ["要加的表符"],
                "reply": ["要回覆的訊息"],
                "send": ["要傳送的訊息"]
            }
        },
        "sticker_react": {
            "貼圖ID": {
                "reaction": ["要加的表符"],
                "reply": ["要回覆的訊息"],
                "send": ["要傳送的訊息"]
            }
        },
        "dm_reply": {
            "enable": true,
            "message": "收到私訊時自動回覆的內容"
        }
    },
    "guild": {
        "kanade": false,  // true 則啟用 kanade 專屬功能（星期一任務等）
        "su": true
    },
    "dice_emoji": ["1 點的表符", "2 點的表符", "3 點的表符", "4 點的表符", "5 點的表符", "6 點的表符"]  // 小遊戲的骰子表符，依序共 6 個
}
```

### `data/youtube_data.json`

```jsonc
{
    "channel_id": "要監控的 YouTube 頻道 ID",
    "playlist_id": "對應頻道的上傳播放清單 ID（通常將頻道 ID 的 UC 換成 UU）",
    "statistics": {
        "viewCount": 上次記錄的總觀看數,
        "subscriberCount": 上次記錄的訂閱數,
        "videoCount": 上次記錄的影片數,
        "milestone": { "viewCount": 0, "videoCount": 0 }
    },
    "freechat_video_id": ["不追蹤的影片 ID（如 Free Chat 台）"],
    "playlist_video_id": [],  // 最近 20 筆已處理過的影片 ID，由程式自動維護
    "streams": [],            // 正在追蹤的直播／待機室，由程式自動維護
    "views_check": [          // 觀看數追蹤清單，可透過 /youtube video-views-tracker 管理
        { "name": "影片名稱", "id": "影片ID", "views": 上次記錄觀看數 }
    ],
    "emoji": {                // YouTube 表符與 Discord 表符的對應表（純字串替換）
        "YouTube 表符文字": "Discord 表符"
    },
    "channel_chat_live_title": {
        "live": "直播中時的討論頻道名稱",
        "nolive": "無直播時的討論頻道名稱"
    }
}
```

> YouTube Data API 金鑰改由 `.env` 的 `YOUTUBE_API_KEY` 提供，不再寫在此檔案中。

### `data/game.db`

SQLite 資料庫，由 `utils/game_db.py` 存取，無需手動編輯。檔案不存在時，Bot 載入 `game` 模組會自動建立。

| 資料表 | 內容 | 欄位 |
|--------|------|------|
| `dice` | 骰子挑戰，每位玩家一筆 | `user_id`、`total_challenge_count`（總挑戰次數）、`dice_count`（目前階段的骰子顆數） |
| `dice_roll` | 骰子挑戰各階段的挑戰次數，每位玩家的每個階段一筆 | `user_id`、`dice_count`（階段的骰子顆數）、`roll_count`（挑戰次數） |
| `dice_log` | 骰子挑戰每一次擲出的結果，每擲一次一筆，只新增不修改 | `id`（流水號，越大越新）、`user_id`、`rolled_at`（擲的時間，Unix 時間，單位秒）、`dice_count`（這次擲的骰子顆數）、`result`（每顆骰子的點數連在一起，例如擲出 3、5、2 就是 `352`） |
| `red_or_blue` | 二選一遊戲，每位玩家一筆 | `user_id`、`choose_count`（總選擇次數）、`success_count`（正確次數）、`highest_level`（最佳紀錄） |
| `omikuji_log` | 求籤紀錄，每求一次一筆，只新增不修改 | `message_id`（求籤那則訊息的 ID，同一則訊息只會有一筆）、`user_id`、`name`（籤種，`settings.json` 的 `image.omikuji` 裡的 `name`）、`drawn_at`（求籤的時間，Unix 時間，單位秒） |

> 資料表結構的版本記在資料庫的 `PRAGMA user_version`，目前是版本 3（版本 2 加上 `dice_log`，版本 3 加上 `omikuji_log`）。舊版的資料庫會在 Bot 載入 `game` 模組時自動升級，原有的資料不會動。之後要修改資料表時，在 `utils/game_db.py` 的 `init_db()` 加上升級步驟並調高 `SCHEMA_VERSION`。

### `data/guild.db`

SQLite 資料庫，由 `utils/guild_db.py` 存取，存放伺服器的資料，包含訊息、成員、身份組、頻道、表符、貼圖、邀請連結、封鎖、審核日誌。檔案不存在時，Bot 載入 `archive` 模組會自動建立。時間都是 Unix 時間（單位秒）。

備份前要先停止 Bot。這個檔案使用 SQLite 的 WAL 模式（讀取和寫入可以同時進行），Bot 執行時會暫時多出 `guild.db-wal` 和 `guild.db-shm`，停止後如果還在，要和 `guild.db` 一起備份，不能刪掉。

| 資料表 | 內容 | 欄位 |
|--------|------|------|
| `message` | 訊息，每則一筆 | `message_id`、`channel_id`（頻道或討論串）、`user_id`、`is_bot`（Bot 或 webhook 發的是 1）、`type`（Discord 的訊息類型編號，0 一般、19 回覆、7 加入伺服器等）、`sent_at`、`edited_at`、`deleted_at`（沒有被刪除是 NULL）、`reply_to`（回覆哪一則）、`content`、`reactions`（各表符的數量，JSON，自訂表符用 ID 表示） |
| `message_raw` | Discord 給的整包原始資料，貼圖、提及、投票、轉發的內容等都在裡面 | `message_id`、`raw`（用 zlib 壓縮的 JSON） |
| `reaction` | 誰按了哪個反應，每人在每則訊息按的每個表符一筆。開始歸檔前、或 Bot 離線時按的，要等他收回時才會記錄 | `message_id`、`user_id`、`emoji`（自訂表符用 ID 表示）、`added_at`（按的時間，不知道是 NULL）、`removed_at`（收回或被移除的時間，還在的是 NULL） |
| `attachment` | 附件，每則訊息的每個附件一筆，被轉發的附件在每則轉發的訊息各有一筆 | `message_id`、`attachment_id`、`name`、`size`（位元組）、`content_type`、`saved`（下載後的路徑，沒有下載是 NULL） |
| `member` | 成員，每人一筆，含已離開但發言過的人和 webhook | `user_id`、`name`（帳號名稱）、`display_name`（帳號的顯示名稱）、`nick`（在這個伺服器的暱稱）、`is_bot`、`in_guild`（現在還在伺服器是 1）、`joined_at`（加入時間）、`left_at`（離開時間，不知道是 NULL）、`raw`（已經離開、沒有成員資料的人是 NULL） |
| `role` | 身份組，每個一筆，含已刪除的 | `role_id`、`name`、`color`（顏色，十進位的色碼）、`position`（排列順序，數字越大越上面）、`deleted_at`（沒有被刪除是 NULL）、`raw` |
| `member_role` | 誰有哪個身份組，每人的每個身份組一筆，離開的人保留離開前的身份組 | `user_id`、`role_id` |
| `channel` | 頻道和討論串 | `channel_id`、`name`、`type`、`parent_id`、`scanned_message_id`（掃描到哪一則，還沒掃過是 0）、`deleted_at`（沒有被刪除是 NULL）、`raw`。頻道被刪除時，裡面的討論串會一起標上，訊息不會 |
| `emoji` | 自訂表符，每個一筆，含已刪除的，以及反應裡用到的別的伺服器的表符 | `emoji_id`、`name`、`animated`（動態的是 1，不確定是 NULL）、`in_guild`（現在還在這個伺服器是 1；別的伺服器的，或掃描前就從這個伺服器刪除的，都是 0 而且沒有 `deleted_at`）、`user_id`（誰上傳的，不知道是 NULL）、`deleted_at`、`raw` |
| `sticker` | 貼圖，每個一筆，含已刪除的 | `sticker_id`、`name`、`user_id`（誰上傳的，不知道是 NULL）、`deleted_at`、`raw` |
| `invite` | 邀請連結，每個一筆，含已失效的。掃描前就失效的抓不到 | `code`（連結最後面的代碼）、`user_id`（誰建立的，不知道是 NULL）、`channel_id`、`created_at`、`expires_at`（到期時間，永久是 NULL）、`max_uses`（最大使用次數，不限是 0）、`deleted_at`（被刪除或失效的時間）、`raw`。Bot 沒有「管理伺服器」的權限時，掃描抓到的 `created_at` 和 `max_uses` 是 NULL |
| `ban` | 封鎖，被封鎖過的人每人一筆 | `user_id`、`reason`、`banned_at`（封鎖時間，掃描前就被封鎖的是 NULL）、`unbanned_at`（解除時間，還在封鎖中是 NULL）、`raw` |
| `audit_log` | 審核日誌，每個動作一筆。Discord 只保留 45 天，這裡會一直留著 | `entry_id`、`user_id`（誰做的）、`target_id`（對誰或哪個頻道、身份組等做的）、`action_type`（Discord 的動作編號，22 是封鎖成員）、`created_at`、`reason`、`raw` |
| `change_log` | 變更紀錄，訊息、成員、身份組、頻道、表符、貼圖的資料有變時，每個項目一筆 | `id`、`kind`（哪一種，和資料表同名，例如 `member`）、`item_id`（訊息、成員、頻道等的 ID）、`field`（哪個項目）、`before`（變更前）、`after`（變更後）、`changed_at` |

> `raw` 都是 Discord 給的整包原始資料，用 zlib 壓縮的 JSON，放沒有拆成欄位的資訊。Bot 離線時的變動，時間記的是下次掃描發現的時間，只有訊息的編輯是 Discord 給的編輯時間；離線時改了好幾次的，只會記到最後的結果。訊息只會比對上次掃描之後的，離線時的編輯和刪除會補上，反應只更新數量，不知道是誰按的；更早的訊息不會重新比對。離線時被刪除的討論串不會標上 `deleted_at`，除非所在的頻道也被刪除。

`change_log` 的 `field`：

| `kind` | `field` |
|--------|---------|
| `message` | `content` 是內容；`attachments` 是附件 ID 的清單（JSON），檔名等在 `attachment`，被成員移除的附件也還查得到。連結預覽等其他變動不記 |
| `member` | `name`、`display_name`、`nick`、`joined_at`，和 `member` 的欄位相同；`in_guild` 是離開（1 變 0）和再加入（0 變 1）；`role` 是身份組，得到時 `after` 是身份組 ID，失去時 `before` 是身份組 ID；帳號的其他資料前面加 `user_`，例如 `avatar` 是在這個伺服器的頭像、`user_avatar` 是帳號的頭像（只有圖片的代號） |
| 其他 | Discord 給的項目名稱，例如頻道的 `name`、`topic`、`permission_overwrites`（權限），身份組的 `color`（主要的顏色）、`colors`（漸層用的第二、第三個顏色）、`permissions` |

> 排列順序和 Discord 自動更新的項目（例如頻道的最後一則訊息）不記，完整清單是 `utils/guild_db.py` 的 `IGNORED_FIELDS`。成員的頭像框、名牌等只有到期時間變了也不記。Bot 看不到的頻道，Discord 會把名稱等資料遮掉，所以變成看不到時會保留之前存的資料。

---

## 指令一覽

### 前綴指令（`!`）

| 指令 | 說明 |
|------|------|
| `!set_report` | 在當前頻道發送服務台按鈕訊息 |
| `!archive` | 顯示伺服器紀錄的狀況（`!archive` 的指令都只能在後台頻道使用） |
| `!archive start` | 開始掃描過去的訊息，掃過的會接著掃 |
| `!archive stop` | 停止掃描，進度會保留，Bot 下次啟動時會自動接著掃 |
| `!archive omikuji` | 統計歸檔裡的舊求籤結果，不會寫入 |
| `!archive omikuji save` | 將舊的求籤結果寫進 `data/game.db`，已經有的不會重複 |

> 模組的載入／卸載／重載透過[終端機指令](#終端機指令)操作，非 Discord 前綴指令。

### 右鍵選單指令

| 指令 | 說明 |
|------|------|
| 忘記切輸入法轉換器 | 將訊息以注音鍵位還原成正確中文 |

### 斜線指令（`/`）

#### `/game` — 遊戲（限遊戲頻道或後台頻道）

| 指令 | 說明 |
|------|------|
| `/game dice` | 擲骰子（選擇骰子數量，可查看紀錄） |
| `/game dice-challenge` | 骰子挑戰（擲出同點才能升階） |
| `/game coin-toss` | 擲硬幣 |
| `/game red-or-blue` | 二選一闖關遊戲 |

#### `/youtube` — YouTube 設定（管理員限定，`get-thumbnail` 除外）

| 指令 | 說明 |
|------|------|
| `/youtube add-video <url>` | 手動加入影片／待機室／直播至監控清單 |
| `/youtube show-streams` | 顯示目前所有追蹤中的直播台 |
| `/youtube video-views-tracker` | 開啟影片觀看數追蹤設定面板（新增／刪除） |
| `/youtube get-thumbnail <url>` | 取得 YouTube 影片封面圖 |

#### `/settings` — 伺服器設定（管理員限定）

| 指令 | 說明 |
|------|------|
| `/settings reaction-role` | 開啟反應身份組設定面板（可新增／刪除） |

#### `/message` — 訊息管理（管理員限定）

| 指令 | 說明 |
|------|------|
| `/message send <頻道> <訊息內容>` | 以 Bot 身份發送訊息至指定頻道 |
| `/message edit <訊息連結> <訊息內容>` | 編輯 Bot 發送過的訊息 |
| `/message emoji-credit <圖片連結> <作者> <來源連結> [備註]` | 發送表符出處 Embed |

#### `/func convert` — 換算工具

| 指令 | 說明 |
|------|------|
| `/func convert temperature` | 溫度單位互換（°C／°F／K，輸入其中一個即可） |

> 管理員限定指令會檢查使用者是否具備 `admin` 或 `sub_admin` 身份組。
