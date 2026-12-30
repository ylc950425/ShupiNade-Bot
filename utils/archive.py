"""SQLite 資料庫存取模組：伺服器的訊息歸檔

和遊戲紀錄的 data.db 分開，另外放在 data/archive.db，因為這個檔案會大很多。
存進來的都是 Discord 給的原始資料(dict)：常用的資訊拆成欄位，整包原始資料壓縮後放在 message_raw，
之後需要其他資訊時可以從裡面取出來，不用重新跟 Discord 抓。

寫 SQL 時，值一律用 ? 佔位符帶入，不要用 f-string 把變數拼進 SQL。
"""
import datetime as t
import json
import time
import zlib

from utils.database import get_connection


ARCHIVE_PATH = "data/archive.db"

# 資料表結構的版本，修改方式和 database.py 的 SCHEMA_VERSION 一樣
ARCHIVE_VERSION = 1

# Discord 的 ID 裡面含有建立時間，是從這個時間點(2015-01-01，毫秒)開始算的
DISCORD_EPOCH = 1420070400000

# 回覆訊息的類型編號
REPLY_TYPE = 19


def init_archive() -> bool:
    """建立資料表(載入模組時呼叫一次)，已經是最新的就不會動

    回傳: 這次有沒有新建資料表
    """
    with get_connection(ARCHIVE_PATH) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]

        if version < 1:
            # 訊息：每則一筆。時間都是 Unix 時間(秒)；被刪除的訊息只會填上 deleted_at，內容會留著
            # reactions 是 JSON：{"表符": 數量}，自訂表符用 ID 表示
            conn.execute(
                """
                CREATE TABLE message (
                    message_id INTEGER PRIMARY KEY,
                    channel_id INTEGER NOT NULL,
                    user_id    INTEGER NOT NULL,
                    is_bot     INTEGER NOT NULL,
                    type       INTEGER NOT NULL,
                    sent_at    INTEGER NOT NULL,
                    edited_at  INTEGER,
                    deleted_at INTEGER,
                    reply_to   INTEGER,
                    content    TEXT    NOT NULL,
                    reactions  TEXT
                )
                """
            )
            conn.execute("CREATE INDEX message_channel_user ON message (channel_id, user_id)")
            # 訊息的整包原始資料(壓縮過的 JSON)，和 message 分開放，統計時才不用讀到這些
            conn.execute("CREATE TABLE message_raw (message_id INTEGER PRIMARY KEY, raw BLOB NOT NULL)")
            # 訊息被編輯前的版本：每編輯一次一筆
            conn.execute(
                """
                CREATE TABLE message_edit (
                    id          INTEGER PRIMARY KEY,
                    message_id  INTEGER NOT NULL,
                    replaced_at INTEGER NOT NULL,
                    content     TEXT    NOT NULL,
                    raw         BLOB    NOT NULL
                )
                """
            )
            # 附件：saved 是下載後的檔案路徑，還沒下載就是 NULL
            conn.execute(
                """
                CREATE TABLE attachment (
                    message_id    INTEGER NOT NULL,
                    attachment_id INTEGER NOT NULL,
                    name          TEXT    NOT NULL,
                    size          INTEGER NOT NULL,
                    content_type  TEXT,
                    saved         TEXT,
                    PRIMARY KEY (message_id, attachment_id)
                )
                """
            )
            # 發言過的人：保留最後一次發言時的名稱，離開伺服器的人也查得到
            conn.execute(
                """
                CREATE TABLE author (
                    user_id      INTEGER PRIMARY KEY,
                    name         TEXT    NOT NULL,
                    display_name TEXT,
                    is_bot       INTEGER NOT NULL,
                    last_sent_at INTEGER NOT NULL
                )
                """
            )
            # 頻道和討論串：last_message_id 是掃描到哪一則，下次從這裡接著掃
            # error 是上次掃描失敗的原因，沒有失敗就是 NULL
            conn.execute(
                """
                CREATE TABLE channel (
                    channel_id      INTEGER PRIMARY KEY,
                    name            TEXT    NOT NULL,
                    type            INTEGER NOT NULL,
                    parent_id       INTEGER,
                    last_message_id INTEGER NOT NULL,
                    finished_at     INTEGER,
                    error           TEXT
                )
                """
            )
            # 訊息以外的伺服器資料，kind 是種類(member、role、emoji...)，data 是整包原始資料(JSON)
            conn.execute(
                """
                CREATE TABLE guild_data (
                    kind     TEXT    NOT NULL,
                    item_id  INTEGER NOT NULL,
                    saved_at INTEGER NOT NULL,
                    data     TEXT    NOT NULL,
                    PRIMARY KEY (kind, item_id)
                )
                """
            )

        if version < ARCHIVE_VERSION:
            conn.execute(f"PRAGMA user_version = {ARCHIVE_VERSION}")

    return version < 1


def get_id_time(discord_id: int) -> int:
    """從 Discord 的 ID 算出建立時間，Unix 時間(秒)"""
    return ((int(discord_id) >> 22) + DISCORD_EPOCH) // 1000


def _to_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _pack(data: dict) -> bytes:
    return zlib.compress(_to_json(data).encode("utf-8"))


def _unpack(raw: bytes) -> dict:
    return json.loads(zlib.decompress(raw))


def get_emoji_key(emoji: dict) -> str:
    """表符在 reactions 裡的名稱：自訂表符用 ID，一般表符用表符本身"""
    return emoji.get("id") or emoji["name"]


# ---------------------------------------------------------------------------
# 訊息
# ---------------------------------------------------------------------------

def _get_attachments(message: dict) -> list[dict]:
    """訊息的附件，包含轉傳進來的訊息裡的附件"""
    attachments = list(message.get("attachments", []))
    for snapshot in message.get("message_snapshots", []):
        attachments += snapshot["message"].get("attachments", [])
    return attachments


def _get_edited_at(message: dict) -> int | None:
    edited = message.get("edited_timestamp")
    return int(t.datetime.fromisoformat(edited).timestamp()) if edited else None


def _insert_attachments(conn, message: dict):
    conn.executemany(
        "INSERT INTO attachment (message_id, attachment_id, name, size, content_type) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (message_id, attachment_id) DO NOTHING",
        [(int(message["id"]), int(a["id"]), a["filename"], a["size"], a.get("content_type")) for a in _get_attachments(message)]
    )


def _insert_message(conn, message: dict) -> bool:
    """新增一則訊息，已經存過的不會動。回傳: 有沒有新增"""
    message_id = int(message["id"])
    author = message["author"]
    # 用 webhook 發的訊息沒有 bot 標記，也當成 bot
    is_bot = bool(author.get("bot") or message.get("webhook_id"))
    sent_at = get_id_time(message_id)
    reply_to = (message.get("message_reference") or {}).get("message_id") if message["type"] == REPLY_TYPE else None
    reactions = {get_emoji_key(r["emoji"]): r["count"] for r in message.get("reactions", [])}

    cursor = conn.execute(
        "INSERT INTO message (message_id, channel_id, user_id, is_bot, type, sent_at, edited_at, reply_to, content, reactions) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (message_id) DO NOTHING",
        (message_id, int(message["channel_id"]), int(author["id"]), is_bot, message["type"], sent_at, _get_edited_at(message),
         int(reply_to) if reply_to else None, message["content"], _to_json(reactions) if reactions else None)
    )
    if cursor.rowcount == 0:
        return False

    conn.execute("INSERT INTO message_raw (message_id, raw) VALUES (?, ?)", (message_id, _pack(message)))
    _insert_attachments(conn, message)
    conn.execute(
        "INSERT INTO author (user_id, name, display_name, is_bot, last_sent_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (user_id) DO UPDATE SET name = excluded.name, display_name = excluded.display_name, last_sent_at = excluded.last_sent_at "
        "WHERE excluded.last_sent_at >= last_sent_at",
        (int(author["id"]), author["username"], author.get("global_name"), is_bot, sent_at)
    )
    return True


def save_message(message: dict):
    """儲存一則剛發送的訊息"""
    with get_connection(ARCHIVE_PATH) as conn:
        _insert_message(conn, message)


def save_scanned_messages(channel_id: int, messages: list[dict], last_message_id: int) -> int:
    """儲存掃描到的一批訊息，並記下這個頻道掃到哪一則

    寫在同一筆交易內，中斷時不會發生「記成掃過了，訊息卻沒存到」。回傳: 新增了幾則
    """
    with get_connection(ARCHIVE_PATH) as conn:
        added = sum(_insert_message(conn, message) for message in messages)
        conn.execute("UPDATE channel SET last_message_id = ? WHERE channel_id = ?", (last_message_id, channel_id))
    return added


def edit_message(message: dict):
    """訊息有更新：內容或附件變了就把舊的版本留在 message_edit，只是補上連結預覽等則不留"""
    message_id = int(message["id"])

    with get_connection(ARCHIVE_PATH) as conn:
        old = conn.execute(
            "SELECT content, raw FROM message JOIN message_raw USING (message_id) WHERE message_id = ?", (message_id,)
        ).fetchone()
        if old is None:
            _insert_message(conn, message)
            return

        old_attachments = {a["id"] for a in _get_attachments(_unpack(old["raw"]))}
        if old["content"] != message["content"] or old_attachments != {a["id"] for a in _get_attachments(message)}:
            conn.execute(
                "INSERT INTO message_edit (message_id, replaced_at, content, raw) VALUES (?, ?, ?, ?)",
                (message_id, int(time.time()), old["content"], old["raw"])
            )

        conn.execute(
            "UPDATE message SET content = ?, edited_at = ? WHERE message_id = ?",
            (message["content"], _get_edited_at(message), message_id)
        )
        conn.execute("UPDATE message_raw SET raw = ? WHERE message_id = ?", (_pack(message), message_id))
        _insert_attachments(conn, message)


def mark_deleted(message_ids: list[int]):
    """訊息被刪除：只記下刪除時間，內容不刪"""
    with get_connection(ARCHIVE_PATH) as conn:
        conn.executemany(
            "UPDATE message SET deleted_at = ? WHERE message_id = ? AND deleted_at IS NULL",
            [(int(time.time()), message_id) for message_id in message_ids]
        )


def change_reactions(message_id: int, emoji_key: str | None, change: int | None):
    """更新訊息的反應數量

    change: 增加或減少幾個；None 是整個移除。emoji_key 是 None 時移除所有表符
    """
    with get_connection(ARCHIVE_PATH) as conn:
        row = conn.execute("SELECT reactions FROM message WHERE message_id = ?", (message_id,)).fetchone()
        if row is None:
            return

        reactions = json.loads(row["reactions"]) if row["reactions"] else {}
        if emoji_key is None:
            reactions = {}
        else:
            count = 0 if change is None else reactions.get(emoji_key, 0) + change
            if count > 0:
                reactions[emoji_key] = count
            else:
                reactions.pop(emoji_key, None)

        conn.execute(
            "UPDATE message SET reactions = ? WHERE message_id = ?",
            (_to_json(reactions) if reactions else None, message_id)
        )


def set_attachment_saved(message_id: int, attachment_id: int, path: str):
    """記下附件下載後的檔案路徑"""
    with get_connection(ARCHIVE_PATH) as conn:
        conn.execute(
            "UPDATE attachment SET saved = ? WHERE message_id = ? AND attachment_id = ?", (path, message_id, attachment_id)
        )


# ---------------------------------------------------------------------------
# 頻道、訊息以外的伺服器資料
# ---------------------------------------------------------------------------

def save_guild_data(kind: str, items: dict[int, dict]):
    """儲存訊息以外的伺服器資料，items: {ID: 原始資料}。已經有的會更新，這次沒出現的會留著"""
    with get_connection(ARCHIVE_PATH) as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO guild_data (kind, item_id, saved_at, data) VALUES (?, ?, ?, ?)",
            [(kind, item_id, int(time.time()), _to_json(data)) for item_id, data in items.items()]
        )


def save_channels(channels: list[dict]):
    """儲存頻道和討論串，已經有的只更新名稱等資料，不會動到掃描進度"""
    save_guild_data("channel", {int(channel["id"]): channel for channel in channels})
    with get_connection(ARCHIVE_PATH) as conn:
        conn.executemany(
            "INSERT INTO channel (channel_id, name, type, parent_id, last_message_id) VALUES (?, ?, ?, ?, 0) "
            "ON CONFLICT (channel_id) DO UPDATE SET name = excluded.name, type = excluded.type, parent_id = excluded.parent_id",
            [(int(c["id"]), c["name"], c["type"], int(c["parent_id"]) if c.get("parent_id") else None) for c in channels]
        )


def get_scan_progress() -> dict[int, int]:
    """每個頻道掃描到哪一則：{頻道ID: 訊息ID}"""
    with get_connection(ARCHIVE_PATH) as conn:
        return {row["channel_id"]: row["last_message_id"] for row in conn.execute("SELECT channel_id, last_message_id FROM channel")}


def set_scan_result(channel_id: int, error: str | None = None):
    """記下頻道掃描的結果：掃完了，或是失敗的原因"""
    with get_connection(ARCHIVE_PATH) as conn:
        if error is None:
            conn.execute("UPDATE channel SET finished_at = ?, error = NULL WHERE channel_id = ?", (int(time.time()), channel_id))
        else:
            conn.execute("UPDATE channel SET error = ? WHERE channel_id = ?", (error, channel_id))


# ---------------------------------------------------------------------------
# 查詢
# ---------------------------------------------------------------------------

def get_status() -> dict:
    """目前存了多少資料"""
    with get_connection(ARCHIVE_PATH) as conn:
        attachment = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(size), 0) AS size, COUNT(saved) AS saved_count FROM attachment"
        ).fetchone()
        return {
            "message_count": conn.execute("SELECT COUNT(*) FROM message").fetchone()[0],
            "attachment_count": attachment["count"],
            "attachment_size": attachment["size"],
            "attachment_saved_count": attachment["saved_count"],
            "finished_count": conn.execute("SELECT COUNT(*) FROM channel WHERE finished_at IS NOT NULL AND error IS NULL").fetchone()[0],
            "errors": [(row["name"], row["error"]) for row in conn.execute("SELECT name, error FROM channel WHERE error IS NOT NULL")],
        }


def find_omikuji(channel_id: int, bot_id: int, title: str) -> list[dict]:
    """從歸檔的訊息裡找出 bot 回覆的求籤結果

    回傳: [{"message_id": 求籤的訊息ID, "user_id": 求籤的人(找不到是 None), "image": 籤的圖片網址}]
    """
    with get_connection(ARCHIVE_PATH) as conn:
        rows = conn.execute(
            "SELECT reply.reply_to, message_raw.raw, asker.user_id AS asker_id "
            "FROM message AS reply JOIN message_raw ON message_raw.message_id = reply.message_id "
            "LEFT JOIN message AS asker ON asker.message_id = reply.reply_to "
            "WHERE reply.channel_id = ? AND reply.user_id = ? AND reply.type = ? AND reply.reply_to IS NOT NULL",
            (channel_id, bot_id, REPLY_TYPE)
        ).fetchall()

    result = []
    for row in rows:
        raw = _unpack(row["raw"])
        embed = next((embed for embed in raw["embeds"] if embed.get("title") == title), None)
        if embed is None:
            continue

        # 求籤的人：先看歸檔裡被回覆的那則訊息；掃描前就被刪掉的話，看 bot 的回覆提及了誰
        user_id = row["asker_id"]
        if user_id is None and len(raw["mentions"]) == 1:
            user_id = int(raw["mentions"][0]["id"])

        result.append({"message_id": row["reply_to"], "user_id": user_id, "image": embed.get("image", {}).get("url")})
    return result
