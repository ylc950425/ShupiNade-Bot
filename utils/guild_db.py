"""data/guild.db 的存取模組：伺服器的資料，包含訊息、頻道、成員、身份組等

和遊戲紀錄的 game.db 分開，因為這個檔案會大很多。
存進來的都是 Discord 給的原始資料(dict)：常用的資訊拆成欄位，整包原始資料壓縮後放在 raw 欄位
(訊息的 raw 另外放在 message_raw)，之後需要其他資訊時可以從裡面取出來，不用重新跟 Discord 抓。

寫 SQL 時，值一律用 ? 佔位符帶入，不要用 f-string 把變數拼進 SQL。
"""
import datetime as t
import json
import sqlite3
import time
import zlib

from utils.database import get_connection


DB_PATH = "data/guild.db"

# 資料表結構的版本，修改方式和 game_db.py 的 SCHEMA_VERSION 一樣
SCHEMA_VERSION = 1

# Discord 的 ID 裡面含有建立時間，是從這個時間點(2015-01-01，毫秒)開始算的
DISCORD_EPOCH = 1420070400000

# 回覆訊息的類型編號
REPLY_TYPE = 19

# 審核日誌裡「封鎖成員」的動作編號
BAN_ACTION = 22

# 討論串的類型編號：公告、公開、私人
THREAD_TYPES = {10, 11, 12}

# 頻道的 flags 含有這個值時，代表 bot 看不到這個頻道，Discord 把名稱等資料遮掉了，不是真的
CHANNEL_OBFUSCATED = 1 << 17

# 變了也不記在 change_log 的項目
IGNORED_FIELDS = {
    # 排列順序：移動一個，其他的編號可能會跟著變
    "position",
    # Discord 自動更新的
    "last_message_id", "last_pin_timestamp", "message_count", "member_count", "total_message_sent", "archive_timestamp", "version",
    # 表符、貼圖的上傳者，和 bot 自己在討論串裡的狀態
    "user", "member",
    # 和其他項目重複的：clan 是 primary_guild(伺服器標籤)的舊名稱，display_name 和 global_name 一樣，flags(帳號的徽章)和 public_flags 一樣
    "user_clan", "user_display_name", "user_flags",
}
# 值是時間字串的項目，存進 change_log 時換成 Unix 時間
TIME_FIELDS = {"joined_at", "premium_since", "communication_disabled_until"}


def init_db() -> bool:
    """建立資料表(載入模組時呼叫一次)，已經是最新的就不會動

    回傳: 這次有沒有新建資料表
    """
    # WAL 模式：讀取和寫入可以同時進行，統計大量訊息時才不會卡住存新訊息
    # 這個設定會記在檔案裡，之後開啟的連線都適用；不能在交易裡面設定，所以不用 get_connection()
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    finally:
        conn.close()

    with get_connection(DB_PATH) as conn:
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
            # 誰按了哪個反應：每人在每則訊息按的每個表符一筆，emoji 的寫法和 message 的 reactions 一樣
            # 收回或被移除的只會填上 removed_at；歸檔前或 bot 離線時按的，收回時才知道是誰，added_at 是 NULL
            conn.execute(
                """
                CREATE TABLE reaction (
                    message_id INTEGER NOT NULL,
                    user_id    INTEGER NOT NULL,
                    emoji      TEXT    NOT NULL,
                    added_at   INTEGER,
                    removed_at INTEGER,
                    PRIMARY KEY (message_id, user_id, emoji)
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
            # 同一個附件可能在好幾則訊息裡，用附件 ID 找時不用掃整張表
            conn.execute("CREATE INDEX attachment_attachment_id ON attachment (attachment_id)")
            # 成員：現在在伺服器的人，加上已經離開但發言過的人、webhook，每人一筆
            # in_guild 是現在還在不在伺服器；不知道的時間、沒有成員資料的人的 raw 都是 NULL
            conn.execute(
                """
                CREATE TABLE member (
                    user_id      INTEGER PRIMARY KEY,
                    name         TEXT    NOT NULL,
                    display_name TEXT,
                    nick         TEXT,
                    is_bot       INTEGER NOT NULL,
                    in_guild     INTEGER NOT NULL,
                    joined_at    INTEGER,
                    left_at      INTEGER,
                    raw          BLOB
                )
                """
            )
            # 身份組：被刪除的只會填上 deleted_at，名稱會留著
            conn.execute(
                """
                CREATE TABLE role (
                    role_id    INTEGER PRIMARY KEY,
                    name       TEXT    NOT NULL,
                    color      INTEGER NOT NULL,
                    position   INTEGER NOT NULL,
                    deleted_at INTEGER,
                    raw        BLOB    NOT NULL
                )
                """
            )
            # 誰有哪個身份組：每人的每個身份組一筆。離開伺服器的人保留離開前的身份組
            conn.execute(
                """
                CREATE TABLE member_role (
                    user_id INTEGER NOT NULL,
                    role_id INTEGER NOT NULL,
                    PRIMARY KEY (user_id, role_id)
                )
                """
            )
            # 頻道和討論串：scanned_message_id 是掃描到哪一則，下次從這裡接著掃，還沒掃過是 0
            # 被刪除的只會填上 deleted_at，名稱會留著
            conn.execute(
                """
                CREATE TABLE channel (
                    channel_id         INTEGER PRIMARY KEY,
                    name               TEXT    NOT NULL,
                    type               INTEGER NOT NULL,
                    parent_id          INTEGER,
                    scanned_message_id INTEGER NOT NULL,
                    deleted_at         INTEGER,
                    raw                BLOB    NOT NULL
                )
                """
            )
            # 自訂表符、貼圖：user_id 是誰上傳的，沒有權限看是 NULL；被刪除的只會填上 deleted_at
            # 表符還包含反應裡用到的別的伺服器的表符(名稱之後查不到，所以要先存)，in_guild 是現在還在不在這個伺服器
            # 別的伺服器的表符，不知道是不是動態時 animated 是 NULL
            conn.execute(
                """
                CREATE TABLE emoji (
                    emoji_id   INTEGER PRIMARY KEY,
                    name       TEXT    NOT NULL,
                    animated   INTEGER,
                    in_guild   INTEGER NOT NULL,
                    user_id    INTEGER,
                    deleted_at INTEGER,
                    raw        BLOB    NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE sticker (
                    sticker_id INTEGER PRIMARY KEY,
                    name       TEXT    NOT NULL,
                    user_id    INTEGER,
                    deleted_at INTEGER,
                    raw        BLOB    NOT NULL
                )
                """
            )
            # 邀請連結：user_id 是誰建立的，沒有附是 NULL；expires_at 是 NULL 代表永久，max_uses 是 0 代表不限次數
            # 被刪除或失效的只會填上 deleted_at。沒有「管理伺服器」的權限時，掃描抓不到 created_at 和 max_uses，會是 NULL
            conn.execute(
                """
                CREATE TABLE invite (
                    code       TEXT    PRIMARY KEY,
                    user_id    INTEGER,
                    channel_id INTEGER,
                    created_at INTEGER,
                    expires_at INTEGER,
                    max_uses   INTEGER,
                    deleted_at INTEGER,
                    raw        BLOB    NOT NULL
                )
                """
            )
            # 封鎖：被封鎖過的人每人一筆，現在還在封鎖中的 unbanned_at 是 NULL
            # Discord 的封鎖名單沒有附時間，掃描前就被封鎖的人 banned_at 是 NULL
            conn.execute(
                """
                CREATE TABLE ban (
                    user_id     INTEGER PRIMARY KEY,
                    reason      TEXT,
                    banned_at   INTEGER,
                    unbanned_at INTEGER,
                    raw         BLOB    NOT NULL
                )
                """
            )
            # 審核日誌：user_id 是誰做的，target_id 是對誰(或哪個頻道、身份組等)做的，action_type 是 Discord 的動作編號
            conn.execute(
                """
                CREATE TABLE audit_log (
                    entry_id    INTEGER PRIMARY KEY,
                    user_id     INTEGER,
                    target_id   INTEGER,
                    action_type INTEGER NOT NULL,
                    created_at  INTEGER NOT NULL,
                    reason      TEXT,
                    raw         BLOB    NOT NULL
                )
                """
            )
            # 變更紀錄：訊息、成員、身份組、頻道、表符、貼圖的資料有變時，每個項目一筆
            # kind 是哪一種(資料表的名稱)，before、after 是變更前後的值，不限定型態，清單等存成 JSON
            conn.execute(
                """
                CREATE TABLE change_log (
                    id         INTEGER PRIMARY KEY,
                    kind       TEXT    NOT NULL,
                    item_id    INTEGER NOT NULL,
                    field      TEXT    NOT NULL,
                    before,
                    after,
                    changed_at INTEGER NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX change_log_item ON change_log (kind, item_id)")

        if version < SCHEMA_VERSION:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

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


def _get_timestamp(iso_time: str | None) -> int | None:
    """Discord 的時間字串換成 Unix 時間(秒)，沒有就是 None"""
    return int(t.datetime.fromisoformat(iso_time).timestamp()) if iso_time else None


# ---------------------------------------------------------------------------
# 變更紀錄
# ---------------------------------------------------------------------------

def _get_fields(data: dict) -> dict:
    """把原始資料整理成 change_log 的 {項目: 值}"""
    fields = {}
    for field, value in data.items():
        if field in IGNORED_FIELDS:
            continue

        if field == "thread_metadata":
            # 討論串的狀態(是否封存、鎖定等)包在裡面，拆成各自的項目
            fields |= _get_fields(value)
            continue

        if field in TIME_FIELDS:
            value = _get_timestamp(value)
        elif field.endswith("_id") and isinstance(value, str) and value.isdecimal():
            value = int(value)
        elif field == "permission_overwrites":
            # 順序沒有意義，排好才不會因為順序不同當成有變
            value = sorted(value, key=lambda overwrite: int(overwrite["id"]))
        elif field == "colors":
            # 身份組的主要顏色和 color 一樣，只留漸層用的其他顏色
            value = {key: color for key, color in value.items() if key != "primary_color"}

        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        fields[field] = value
    return fields


def _drop_empty(value):
    """拿掉 dict 裡是 null 的項目，全部都是 null 就當成 None

    掃描和即時通知的格式不一樣，沒有的項目有時候寫成 null，有時候整個不寫；expires_at 則是有些資料只有即時通知才附
    """
    if not isinstance(value, dict):
        return value
    items = {key: _drop_empty(item) for key, item in value.items() if key != "expires_at"}
    return {key: item for key, item in items.items() if item is not None} or None


def _get_member_fields(member: dict) -> dict:
    """和 _get_fields() 一樣，帳號的資料前面加上 user_，和成員在這個伺服器的資料分開(例如兩邊都有 avatar)"""
    names = {"username": "name", "global_name": "display_name"}
    user = {names.get(field, f"user_{field}"): value for field, value in member["user"].items()}
    # 身份組另外比對 member_role
    fields = {field: _drop_empty(value) for field, value in (member | user).items() if field != "roles"}
    # 沒有顯示伺服器標籤時，掃描抓到的是 null，即時通知則是附上 identity_enabled 是 false 的資料
    primary_guild = fields.get("user_primary_guild")
    if primary_guild and not primary_guild.get("identity_enabled"):
        fields["user_primary_guild"] = None
    # 這個伺服器專用的頭像裝飾：沒有戴的人整個項目都不會附，補成 None 才比得出戴上和拿掉
    fields.setdefault("avatar_decoration_data", None)
    return _get_fields(fields)


def _get_message_fields(message: dict) -> dict:
    """訊息只記內容和附件(附件 ID 的清單)，不記其他的，因為 Discord 會自動補上連結預覽等"""
    attachment_ids = sorted(int(attachment["id"]) for attachment in get_attachments(message))
    return {"content": message["content"], "attachments": _to_json(attachment_ids)}


def _compare(old: dict, new: dict) -> list[tuple]:
    """找出有變的項目，只比對兩邊都有的，因為 Discord 每次附上的項目不一定一樣。回傳: [(項目, 變更前, 變更後)]"""
    return [(field, old[field], value) for field, value in new.items() if field in old and old[field] != value]


def _log_changes(conn, kind: str, item_id: int, changes: list[tuple], changed_at: int | None = None):
    """changes: [(項目, 變更前, 變更後)]；changed_at: 變更的時間，不知道就用現在的時間"""
    changed_at = changed_at or int(time.time())
    conn.executemany(
        "INSERT INTO change_log (kind, item_id, field, before, after, changed_at) VALUES (?, ?, ?, ?, ?, ?)",
        [(kind, item_id, *change, changed_at) for change in changes]
    )


# ---------------------------------------------------------------------------
# 訊息
# ---------------------------------------------------------------------------

def get_attachments(message: dict) -> list[dict]:
    """訊息的附件，包含轉發的訊息裡的附件"""
    attachments = list(message.get("attachments", []))
    for snapshot in message.get("message_snapshots", []):
        attachments += snapshot["message"].get("attachments", [])
    return attachments


def _insert_attachments(conn, message: dict):
    conn.executemany(
        "INSERT INTO attachment (message_id, attachment_id, name, size, content_type) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (message_id, attachment_id) DO NOTHING",
        [(int(message["id"]), int(a["id"]), a["filename"], a["size"], a.get("content_type")) for a in get_attachments(message)]
    )


def _get_reactions(message: dict) -> str | None:
    """各表符的數量，存進 reactions 的 JSON，沒有反應是 None"""
    reactions = {get_emoji_key(reaction["emoji"]): reaction["count"] for reaction in message.get("reactions", [])}
    return _to_json(reactions) if reactions else None


def _insert_reaction_emojis(conn, message: dict):
    for reaction in message.get("reactions", []):
        # 沒有附 animated 的話，不確定是不是動態
        _insert_used_emoji(conn, reaction["emoji"], reaction["emoji"].get("animated"))


def _insert_message(conn, message: dict) -> bool:
    """新增一則訊息，已經存過的不會動。回傳: 有沒有新增"""
    message_id = int(message["id"])
    author = message["author"]
    # 用 webhook 發的訊息沒有 bot 標記，也當成 bot
    is_bot = bool(author.get("bot") or message.get("webhook_id"))
    sent_at = get_id_time(message_id)
    reply_to = (message.get("message_reference") or {}).get("message_id") if message["type"] == REPLY_TYPE else None

    cursor = conn.execute(
        "INSERT INTO message (message_id, channel_id, user_id, is_bot, type, sent_at, edited_at, reply_to, content, reactions) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (message_id) DO NOTHING",
        (message_id, int(message["channel_id"]), int(author["id"]), is_bot, message["type"], sent_at, _get_timestamp(message.get("edited_timestamp")),
         int(reply_to) if reply_to else None, message["content"], _get_reactions(message))
    )
    if cursor.rowcount == 0:
        return False

    conn.execute("INSERT INTO message_raw (message_id, raw) VALUES (?, ?)", (message_id, _pack(message)))
    _insert_attachments(conn, message)
    _insert_reaction_emojis(conn, message)
    # 即時收到的訊息會附上發言者的成員資料：漏掉他加入的通知時(例如 bot 離線)，從這裡補上
    if message.get("member"):
        row = conn.execute("SELECT in_guild FROM member WHERE user_id = ?", (int(author["id"]),)).fetchone()
        if row is None or not row["in_guild"]:
            _insert_member(conn, {**message["member"], "user": author})
    # 上面沒有新增的話，還不知道這個人在不在伺服器，先當成不在
    conn.execute(
        "INSERT INTO member (user_id, name, display_name, is_bot, in_guild) VALUES (?, ?, ?, ?, 0) "
        "ON CONFLICT (user_id) DO UPDATE SET name = excluded.name, display_name = excluded.display_name",
        (int(author["id"]), author["username"], author.get("global_name"), is_bot)
    )
    return True


def save_message(message: dict):
    """儲存一則剛發送的訊息"""
    with get_connection(DB_PATH) as conn:
        _insert_message(conn, message)


def get_message_ids(channel_id: int, after: int) -> list[int]:
    """這個頻道在 after 之後的訊息裡，存過而且沒有被刪除的，由舊到新

    不包含 1 分鐘內剛發的，Discord 的清單可能還沒有這些訊息，會被誤認成已經刪除
    """
    with get_connection(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT message_id FROM message WHERE channel_id = ? AND message_id > ? AND sent_at < ? AND deleted_at IS NULL ORDER BY message_id",
            (channel_id, after, int(time.time()) - 60)
        )
        return [row["message_id"] for row in rows]


def save_scanned_messages(channel_id: int, messages: list[dict], deleted_ids: list[int], scanned_message_id: int) -> int:
    """儲存掃描到的一批訊息，並記下這個頻道掃到哪一則

    messages: 已經存過的，會補上 bot 離線時的編輯和反應數量
    deleted_ids: 存過但這次沒有掃到的，代表在 bot 離線時被刪除了
    寫在同一筆交易內，中斷時不會發生「記成掃過了，訊息卻沒存到」。回傳: 新增了幾則
    """
    added = 0
    with get_connection(DB_PATH) as conn:
        for message in messages:
            if _insert_message(conn, message):
                added += 1
            else:
                _update_message(conn, message)
        _mark_deleted(conn, deleted_ids)
        conn.execute("UPDATE channel SET scanned_message_id = ? WHERE channel_id = ?", (scanned_message_id, channel_id))
    return added


def _edit_message(conn, message: dict):
    message_id = int(message["id"])
    old = conn.execute("SELECT raw FROM message_raw WHERE message_id = ?", (message_id,)).fetchone()
    if old is None:
        _insert_message(conn, message)
        return

    old_message = _unpack(old["raw"])
    edited_at = _get_timestamp(message.get("edited_timestamp"))
    old_edited_at = _get_timestamp(old_message.get("edited_timestamp"))
    # 掃描時排隊的通知，可能比掃描抓到的內容舊，不能蓋掉新的
    if (edited_at or 0) < (old_edited_at or 0):
        return

    # bot 離線時的編輯，之後掃描才會發現，所以用 Discord 給的編輯時間；編輯時間沒有變的話就用現在的時間
    changed_at = edited_at if edited_at != old_edited_at else None
    changes = _compare(_get_message_fields(old_message), _get_message_fields(message))
    _log_changes(conn, "message", message_id, changes, changed_at)
    conn.execute(
        "UPDATE message SET content = ?, edited_at = ? WHERE message_id = ?",
        (message["content"], edited_at, message_id)
    )
    conn.execute("UPDATE message_raw SET raw = ? WHERE message_id = ?", (_pack(message), message_id))
    _insert_attachments(conn, message)


def edit_message(message: dict):
    """訊息有更新：內容或附件變了就記進 change_log，只是補上連結預覽等則不記"""
    with get_connection(DB_PATH) as conn:
        _edit_message(conn, message)


def _update_message(conn, message: dict):
    """掃描到已經存過的訊息：和存的不一樣的話，就是 bot 離線時有變動"""
    message_id = int(message["id"])
    old = conn.execute("SELECT content, edited_at, reactions, deleted_at FROM message WHERE message_id = ?", (message_id,)).fetchone()

    # 之前掃描時剛好讀不到(例如頻道的權限被關掉)，會被當成已刪除，又抓得到就改回來
    if old["deleted_at"]:
        conn.execute("UPDATE message SET deleted_at = NULL WHERE message_id = ?", (message_id,))

    if (old["content"], old["edited_at"]) != (message["content"], _get_timestamp(message.get("edited_timestamp"))):
        _edit_message(conn, message)
    # 只知道數量，不知道是誰按的，所以 reaction 不會有紀錄
    if old["reactions"] != _get_reactions(message):
        conn.execute("UPDATE message SET reactions = ? WHERE message_id = ?", (_get_reactions(message), message_id))
        _insert_reaction_emojis(conn, message)


def _mark_deleted(conn, message_ids: list[int]):
    conn.executemany(
        "UPDATE message SET deleted_at = ? WHERE message_id = ? AND deleted_at IS NULL",
        [(int(time.time()), message_id) for message_id in message_ids]
    )


def mark_deleted(message_ids: list[int]):
    """訊息被刪除：只記下刪除時間，內容不刪"""
    with get_connection(DB_PATH) as conn:
        _mark_deleted(conn, message_ids)


def change_reactions(message_id: int, user_id: int | None, emoji: dict | None, change: int | None):
    """更新訊息的反應數量，和誰按了哪個反應

    change: 1 是按了、-1 是收回；None 是整個移除，這時 user_id 是 None。emoji 是 None 時移除所有表符
    """
    now = int(time.time())
    emoji_key = get_emoji_key(emoji) if emoji else None

    with get_connection(DB_PATH) as conn:
        if change is not None:
            # 即時的通知，動態的表符一定會附 animated
            _insert_used_emoji(conn, emoji, bool(emoji.get("animated")))

        if change == 1:
            conn.execute(
                "INSERT INTO reaction (message_id, user_id, emoji, added_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (message_id, user_id, emoji) DO UPDATE SET added_at = excluded.added_at, removed_at = NULL",
                (message_id, user_id, emoji_key, now)
            )
        elif change == -1:
            # 沒有他按的紀錄時(歸檔前或 bot 離線時按的)也要新增，收回之後就查不到他按過了
            # 紀錄是已經收回的話，代表他在 bot 離線時又按了一次，按的時間不知道
            conn.execute(
                "INSERT INTO reaction (message_id, user_id, emoji, removed_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (message_id, user_id, emoji) DO UPDATE SET "
                "added_at = CASE WHEN removed_at IS NULL THEN added_at END, removed_at = excluded.removed_at",
                (message_id, user_id, emoji_key, now)
            )
        else:
            # emoji_key 是 None 時不限定
            conn.execute(
                "UPDATE reaction SET removed_at = ? WHERE message_id = ? AND emoji = coalesce(?, emoji) AND removed_at IS NULL",
                (now, message_id, emoji_key)
            )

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


def get_unsaved_attachment_messages(after: int) -> list[dict]:
    """訊息 ID 比 after 大、有附件還沒下載而且沒有被刪除的訊息(原始資料)"""
    with get_connection(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT raw FROM message_raw JOIN message USING (message_id) WHERE message_id IN "
            "(SELECT message_id FROM attachment WHERE message_id > ? AND saved IS NULL) AND deleted_at IS NULL ORDER BY message_id",
            (after,)
        )
        return [_unpack(row["raw"]) for row in rows]


def get_attachment_saved(attachment_id: int) -> str | None:
    """這個附件之前下載到哪裡，還沒下載過是 None(同一個附件可能被轉發很多次，不用重複下載)"""
    with get_connection(DB_PATH) as conn:
        row = conn.execute("SELECT saved FROM attachment WHERE attachment_id = ? AND saved IS NOT NULL LIMIT 1", (attachment_id,)).fetchone()
        return row and row["saved"]


def set_attachment_saved(attachment_id: int, path: str):
    """記下附件下載後的檔案路徑，轉發過這個附件的訊息也一起記"""
    with get_connection(DB_PATH) as conn:
        conn.execute("UPDATE attachment SET saved = ? WHERE attachment_id = ?", (path, attachment_id))


# ---------------------------------------------------------------------------
# 成員、身份組
# ---------------------------------------------------------------------------

def _insert_member(conn, member: dict):
    """新增或更新一位現在在伺服器的成員，和他有的身份組，有變的記進 change_log"""
    user = member["user"]
    user_id = int(user["id"])
    role_ids = {int(role_id) for role_id in member["roles"]}

    old = conn.execute("SELECT in_guild, left_at, raw FROM member WHERE user_id = ?", (user_id,)).fetchone()
    old_role_ids = {row["role_id"] for row in conn.execute("SELECT role_id FROM member_role WHERE user_id = ?", (user_id,))}
    old_fields = _get_member_fields(_unpack(old["raw"])) if old and old["raw"] else {}
    # 只從訊息知道有這個人時，不知道他之前在不在伺服器，不算變更
    if old and (old["raw"] or old["left_at"]):
        old_fields["in_guild"] = old["in_guild"]
    changes = _compare(old_fields, {**_get_member_fields(member), "in_guild": 1})
    # 第一次拿到成員資料時，原本就有的身份組不算變更
    if old and old["raw"]:
        changes += [("role", role_id, None) for role_id in old_role_ids - role_ids]
        changes += [("role", None, role_id) for role_id in role_ids - old_role_ids]
    _log_changes(conn, "member", user_id, changes)

    conn.execute(
        "INSERT INTO member (user_id, name, display_name, nick, is_bot, in_guild, joined_at, raw) VALUES (?, ?, ?, ?, ?, 1, ?, ?) "
        "ON CONFLICT (user_id) DO UPDATE SET name = excluded.name, display_name = excluded.display_name, nick = excluded.nick, "
        "in_guild = 1, joined_at = excluded.joined_at, left_at = NULL, raw = excluded.raw",
        (user_id, user["username"], user.get("global_name"), member.get("nick"), bool(user.get("bot")),
         _get_timestamp(member.get("joined_at")), _pack(member))
    )
    conn.executemany(
        "DELETE FROM member_role WHERE user_id = ? AND role_id = ?", [(user_id, role_id) for role_id in old_role_ids - role_ids]
    )
    conn.executemany(
        "INSERT INTO member_role (user_id, role_id) VALUES (?, ?)", [(user_id, role_id) for role_id in role_ids - old_role_ids]
    )


def save_member(member: dict):
    """儲存一位剛加入或資料有變動的成員"""
    with get_connection(DB_PATH) as conn:
        # 變動的通知裡沒有的項目代表沒有變，沿用之前存的
        old = conn.execute("SELECT raw FROM member WHERE user_id = ?", (int(member["user"]["id"]),)).fetchone()
        if old and old["raw"]:
            member = {**_unpack(old["raw"]), **member}
        _insert_member(conn, member)


def save_all_members(members: list[dict]):
    """儲存伺服器目前的全部成員，不在裡面的人都記成已經離開"""
    user_ids = {int(member["user"]["id"]) for member in members}
    with get_connection(DB_PATH) as conn:
        for row in conn.execute("SELECT user_id FROM member WHERE in_guild = 1").fetchall():
            if row["user_id"] not in user_ids:
                # 離開的時間不知道，left_at 不填
                conn.execute("UPDATE member SET in_guild = 0 WHERE user_id = ?", (row["user_id"],))
                _log_changes(conn, "member", row["user_id"], [("in_guild", 1, 0)])
        for member in members:
            _insert_member(conn, member)


def mark_member_left(user: dict):
    """成員離開伺服器：記下離開的時間，其他資料不刪"""
    user_id = int(user["id"])
    with get_connection(DB_PATH) as conn:
        old = conn.execute("SELECT in_guild, raw FROM member WHERE user_id = ?", (user_id,)).fetchone()
        conn.execute(
            "INSERT INTO member (user_id, name, display_name, is_bot, in_guild, left_at) VALUES (?, ?, ?, ?, 0, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET in_guild = 0, left_at = excluded.left_at",
            (user_id, user["username"], user.get("global_name"), bool(user.get("bot")), int(time.time()))
        )
        # 掃描時已經發現他離開的話，變更紀錄不重複記。沒有成員資料的人，之前不確定在不在伺服器，照常記
        if old is None or old["in_guild"] or not old["raw"]:
            _log_changes(conn, "member", user_id, [("in_guild", 1, 0)])


def _insert_role(conn, role: dict):
    old = conn.execute("SELECT raw FROM role WHERE role_id = ?", (int(role["id"]),)).fetchone()
    if old:
        _log_changes(conn, "role", int(role["id"]), _compare(_get_fields(_unpack(old["raw"])), _get_fields(role)))

    conn.execute(
        "INSERT INTO role (role_id, name, color, position, raw) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (role_id) DO UPDATE SET name = excluded.name, color = excluded.color, position = excluded.position, "
        "deleted_at = NULL, raw = excluded.raw",
        (int(role["id"]), role["name"], role["color"], role["position"], _pack(role))
    )


def _mark_role_deleted(conn, role_id: int):
    conn.execute("UPDATE role SET deleted_at = ? WHERE role_id = ? AND deleted_at IS NULL", (int(time.time()), role_id))
    for row in conn.execute("SELECT user_id FROM member_role WHERE role_id = ?", (role_id,)).fetchall():
        _log_changes(conn, "member", row["user_id"], [("role", role_id, None)])
    conn.execute("DELETE FROM member_role WHERE role_id = ?", (role_id,))


def save_role(role: dict):
    """儲存一個剛建立或有變動的身份組"""
    with get_connection(DB_PATH) as conn:
        _insert_role(conn, role)


def save_all_roles(roles: list[dict]):
    """儲存伺服器目前的全部身份組，不在裡面的都記成已經刪除(刪除時間是這次發現的時間)"""
    role_ids = {int(role["id"]) for role in roles}
    with get_connection(DB_PATH) as conn:
        for role in roles:
            _insert_role(conn, role)
        for row in conn.execute("SELECT role_id FROM role WHERE deleted_at IS NULL").fetchall():
            if row["role_id"] not in role_ids:
                _mark_role_deleted(conn, row["role_id"])


def mark_role_deleted(role_id: int):
    """身份組被刪除：記下刪除的時間，並拿掉大家的這個身份組"""
    with get_connection(DB_PATH) as conn:
        _mark_role_deleted(conn, role_id)


# ---------------------------------------------------------------------------
# 表符、貼圖
# ---------------------------------------------------------------------------

def _get_uploader_id(item: dict) -> int | None:
    """表符或貼圖是誰上傳的，資料裡沒有附就是 None"""
    return int(item["user"]["id"]) if item.get("user") else None


def _insert_emoji(conn, emoji: dict):
    emoji_id = int(emoji["id"])
    old = conn.execute("SELECT raw FROM emoji WHERE emoji_id = ?", (emoji_id,)).fetchone()
    if old:
        _log_changes(conn, "emoji", emoji_id, _compare(_get_fields(_unpack(old["raw"])), _get_fields(emoji)))

    # 變動的通知不一定會附上傳的人，沒有附就沿用之前存的
    conn.execute(
        "INSERT INTO emoji (emoji_id, name, animated, in_guild, user_id, raw) VALUES (?, ?, ?, 1, ?, ?) "
        "ON CONFLICT (emoji_id) DO UPDATE SET name = excluded.name, animated = excluded.animated, in_guild = 1, "
        "user_id = COALESCE(excluded.user_id, user_id), deleted_at = NULL, raw = excluded.raw",
        (emoji_id, emoji["name"], bool(emoji.get("animated")), _get_uploader_id(emoji), _pack(emoji))
    )


def _insert_used_emoji(conn, emoji: dict, animated: bool | None):
    """反應裡用到的自訂表符還沒存過的話，存下名稱：可能是別的伺服器的，或以前就從這個伺服器刪除的"""
    # 一般表符沒有 ID；已經被刪除的表符，Discord 可能沒有附名稱
    if not emoji.get("id") or not emoji.get("name"):
        return
    conn.execute(
        "INSERT INTO emoji (emoji_id, name, animated, in_guild, raw) VALUES (?, ?, ?, 0, ?) "
        "ON CONFLICT (emoji_id) DO UPDATE SET animated = excluded.animated WHERE animated IS NULL",
        (int(emoji["id"]), emoji["name"], animated, _pack(emoji))
    )


def _insert_sticker(conn, sticker: dict):
    sticker_id = int(sticker["id"])
    old = conn.execute("SELECT raw FROM sticker WHERE sticker_id = ?", (sticker_id,)).fetchone()
    if old:
        _log_changes(conn, "sticker", sticker_id, _compare(_get_fields(_unpack(old["raw"])), _get_fields(sticker)))

    conn.execute(
        "INSERT INTO sticker (sticker_id, name, user_id, raw) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (sticker_id) DO UPDATE SET name = excluded.name, "
        "user_id = COALESCE(excluded.user_id, user_id), deleted_at = NULL, raw = excluded.raw",
        (sticker_id, sticker["name"], _get_uploader_id(sticker), _pack(sticker))
    )


def save_all_emojis(emojis: list[dict]):
    """儲存伺服器目前的全部表符，不在裡面的都記成已經刪除(刪除時間是這次發現的時間)"""
    emoji_ids = {int(emoji["id"]) for emoji in emojis}
    with get_connection(DB_PATH) as conn:
        for emoji in emojis:
            _insert_emoji(conn, emoji)
        rows = conn.execute("SELECT emoji_id FROM emoji WHERE in_guild = 1").fetchall()
        conn.executemany(
            "UPDATE emoji SET in_guild = 0, deleted_at = ? WHERE emoji_id = ?",
            [(int(time.time()), row["emoji_id"]) for row in rows if row["emoji_id"] not in emoji_ids]
        )


def save_all_stickers(stickers: list[dict]):
    """儲存伺服器目前的全部貼圖，不在裡面的都記成已經刪除(刪除時間是這次發現的時間)"""
    sticker_ids = {int(sticker["id"]) for sticker in stickers}
    with get_connection(DB_PATH) as conn:
        for sticker in stickers:
            _insert_sticker(conn, sticker)
        rows = conn.execute("SELECT sticker_id FROM sticker WHERE deleted_at IS NULL").fetchall()
        conn.executemany(
            "UPDATE sticker SET deleted_at = ? WHERE sticker_id = ?",
            [(int(time.time()), row["sticker_id"]) for row in rows if row["sticker_id"] not in sticker_ids]
        )


# ---------------------------------------------------------------------------
# 邀請連結
# ---------------------------------------------------------------------------

def _insert_invite(conn, invite: dict):
    # 即時的通知附的是頻道 ID，掃描抓到的是頻道的資料
    channel_id = invite.get("channel_id") or (invite.get("channel") or {}).get("id")
    conn.execute(
        "INSERT INTO invite (code, user_id, channel_id, created_at, expires_at, max_uses, raw) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (code) DO UPDATE SET created_at = COALESCE(excluded.created_at, created_at), "
        "max_uses = COALESCE(excluded.max_uses, max_uses), deleted_at = NULL, raw = excluded.raw",
        (invite["code"], int(invite["inviter"]["id"]) if invite.get("inviter") else None, int(channel_id) if channel_id else None,
         _get_timestamp(invite.get("created_at")), _get_timestamp(invite.get("expires_at")), invite.get("max_uses"), _pack(invite))
    )


def save_invite(invite: dict):
    """儲存一個剛建立的邀請連結"""
    with get_connection(DB_PATH) as conn:
        _insert_invite(conn, invite)


def save_all_invites(invites: list[dict]):
    """儲存伺服器目前有效的全部邀請連結，不在裡面的都記成已經失效(過期的填過期時間，其他的填這次發現的時間)"""
    codes = {invite["code"] for invite in invites}
    now = int(time.time())
    with get_connection(DB_PATH) as conn:
        for invite in invites:
            _insert_invite(conn, invite)
        rows = conn.execute("SELECT code FROM invite WHERE deleted_at IS NULL").fetchall()
        conn.executemany(
            "UPDATE invite SET deleted_at = MIN(?, COALESCE(expires_at, ?)) WHERE code = ?",
            [(now, now, row["code"]) for row in rows if row["code"] not in codes]
        )


def mark_invite_deleted(code: str):
    """邀請連結被刪除：記下刪除的時間，其他資料不刪"""
    with get_connection(DB_PATH) as conn:
        conn.execute("UPDATE invite SET deleted_at = ? WHERE code = ? AND deleted_at IS NULL", (int(time.time()), code))


# ---------------------------------------------------------------------------
# 封鎖、審核日誌
# ---------------------------------------------------------------------------

def save_ban(ban: dict):
    """儲存一個剛被封鎖的人"""
    user_id = int(ban["user"]["id"])
    with get_connection(DB_PATH) as conn:
        # 封鎖的通知沒有附原因，原因在審核日誌裡；審核日誌比較晚到的話，由 save_audit_logs() 補上
        entry = conn.execute(
            "SELECT reason FROM audit_log WHERE action_type = ? AND target_id = ? ORDER BY entry_id DESC LIMIT 1", (BAN_ACTION, user_id)
        ).fetchone()
        conn.execute(
            "INSERT INTO ban (user_id, reason, banned_at, raw) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET reason = excluded.reason, banned_at = excluded.banned_at, unbanned_at = NULL, raw = excluded.raw",
            (user_id, entry["reason"] if entry else None, int(time.time()), _pack(ban))
        )


def save_all_bans(bans: list[dict]):
    """儲存目前的全部封鎖名單，不在裡面的都記成已經解除(解除時間是這次發現的時間)"""
    user_ids = {int(ban["user"]["id"]) for ban in bans}
    with get_connection(DB_PATH) as conn:
        # 之前已經解除、現在又在名單裡的人，是在 bot 離線時重新被封鎖的，封鎖時間不知道
        conn.executemany(
            "INSERT INTO ban (user_id, reason, raw) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET reason = excluded.reason, raw = excluded.raw, "
            "banned_at = CASE WHEN unbanned_at IS NULL THEN banned_at END, unbanned_at = NULL",
            [(int(ban["user"]["id"]), ban["reason"], _pack(ban)) for ban in bans]
        )
        rows = conn.execute("SELECT user_id FROM ban WHERE unbanned_at IS NULL").fetchall()
        conn.executemany(
            "UPDATE ban SET unbanned_at = ? WHERE user_id = ?",
            [(int(time.time()), row["user_id"]) for row in rows if row["user_id"] not in user_ids]
        )


def mark_unbanned(ban: dict):
    """解除封鎖：記下解除的時間，沒有存過這個人的封鎖就新增一筆"""
    with get_connection(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO ban (user_id, unbanned_at, raw) VALUES (?, ?, ?) ON CONFLICT (user_id) DO UPDATE SET unbanned_at = excluded.unbanned_at",
            (int(ban["user"]["id"]), int(time.time()), _pack(ban))
        )


def save_audit_logs(entries: list[dict]):
    """儲存審核日誌，已經存過的只更新原始資料(例如連續刪除訊息時，Discord 會把次數累加在同一筆)"""
    with get_connection(DB_PATH) as conn:
        conn.executemany(
            "INSERT INTO audit_log (entry_id, user_id, target_id, action_type, created_at, reason, raw) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (entry_id) DO UPDATE SET raw = excluded.raw",
            [(int(entry["id"]), int(entry["user_id"]) if entry.get("user_id") else None, int(entry["target_id"]) if entry.get("target_id") else None,
              entry["action_type"], get_id_time(entry["id"]), entry.get("reason"), _pack(entry)) for entry in entries]
        )


def save_audit_log(entry: dict):
    """儲存一筆剛新增的審核日誌，是封鎖的話順便補上封鎖的原因"""
    save_audit_logs([entry])
    if entry["action_type"] == BAN_ACTION:
        with get_connection(DB_PATH) as conn:
            conn.execute("UPDATE ban SET reason = ? WHERE user_id = ?", (entry.get("reason"), int(entry["target_id"])))


# ---------------------------------------------------------------------------
# 頻道、掃描進度
# ---------------------------------------------------------------------------

def _insert_channel(conn, channel: dict):
    # bot 看不到的頻道，名稱等資料是遮掉的，存了會蓋掉之前看得到時存的
    if channel.get("flags", 0) & CHANNEL_OBFUSCATED:
        return

    channel_id = int(channel["id"])
    old = conn.execute("SELECT raw FROM channel WHERE channel_id = ?", (channel_id,)).fetchone()
    if old:
        _log_changes(conn, "channel", channel_id, _compare(_get_fields(_unpack(old["raw"])), _get_fields(channel)))

    conn.execute(
        "INSERT INTO channel (channel_id, name, type, parent_id, scanned_message_id, raw) VALUES (?, ?, ?, ?, 0, ?) "
        "ON CONFLICT (channel_id) DO UPDATE SET name = excluded.name, type = excluded.type, parent_id = excluded.parent_id, "
        "deleted_at = NULL, raw = excluded.raw",
        (channel_id, channel["name"], channel["type"], int(channel["parent_id"]) if channel.get("parent_id") else None, _pack(channel))
    )


def save_channels(channels: list[dict]):
    """儲存頻道和討論串，已經有的只更新名稱等資料，不會動到掃描進度"""
    with get_connection(DB_PATH) as conn:
        for channel in channels:
            _insert_channel(conn, channel)


def _mark_channel_deleted(conn, channel_id: int):
    now = int(time.time())
    conn.execute("UPDATE channel SET deleted_at = ? WHERE channel_id = ? AND deleted_at IS NULL", (now, channel_id))
    # 頻道裡的討論串會一起被刪除；分類被刪除時，裡面的頻道還在，不能一起標
    for row in conn.execute("SELECT channel_id, type FROM channel WHERE parent_id = ? AND deleted_at IS NULL", (channel_id,)).fetchall():
        if row["type"] in THREAD_TYPES:
            conn.execute("UPDATE channel SET deleted_at = ? WHERE channel_id = ?", (now, row["channel_id"]))


def mark_channel_deleted(channel_id: int):
    """頻道或討論串被刪除：記下刪除的時間，其他資料不刪"""
    with get_connection(DB_PATH) as conn:
        _mark_channel_deleted(conn, channel_id)


def mark_missing_channels_deleted(channel_ids: set[int]):
    """channel_ids 是伺服器目前的全部頻道，不在裡面的都記成已經刪除(刪除時間是這次發現的時間)

    討論串沒有辦法一次列出全部，只有所在的頻道被刪除時才會一起標
    """
    with get_connection(DB_PATH) as conn:
        for row in conn.execute("SELECT channel_id, type FROM channel WHERE deleted_at IS NULL").fetchall():
            if row["type"] not in THREAD_TYPES and row["channel_id"] not in channel_ids:
                _mark_channel_deleted(conn, row["channel_id"])


def get_scan_progress() -> dict[int, int]:
    """每個頻道掃描到哪一則：{頻道ID: 訊息ID}"""
    with get_connection(DB_PATH) as conn:
        return {row["channel_id"]: row["scanned_message_id"] for row in conn.execute("SELECT channel_id, scanned_message_id FROM channel")}


# ---------------------------------------------------------------------------
# 查詢
# ---------------------------------------------------------------------------

def get_status() -> dict:
    """目前存了多少資料"""
    with get_connection(DB_PATH) as conn:
        # 同一個附件被轉發很多次，也只算一個
        attachment = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(size), 0) AS size, COUNT(saved) AS saved_count "
            "FROM (SELECT MAX(size) AS size, MAX(saved) AS saved FROM attachment GROUP BY attachment_id)"
        ).fetchone()
        return {
            "message_count": conn.execute("SELECT COUNT(*) FROM message").fetchone()[0],
            "attachment_count": attachment["count"],
            "attachment_size": attachment["size"],
            "attachment_saved_count": attachment["saved_count"],
        }


def find_omikuji(channel_id: int, bot_id: int) -> list[dict]:
    """從歸檔的訊息裡找出 bot 在對話頻道回覆的求籤結果：對話頻道裡，bot 的回覆只有求籤會附上圖片的 embed

    回傳: [{"message_id": 求籤的訊息ID, "user_id": 求籤的人(找不到是 None), "image": 籤的圖片網址}]
    """
    with get_connection(DB_PATH) as conn:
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
        # 回覆的文字裡有網址時，Discord 會自動加上連結預覽，那種 embed 會有 url，不是求籤
        embed = next((embed for embed in raw["embeds"] if embed.get("image") and not embed.get("url")), None)
        if embed is None:
            continue

        # 求籤的人：先看歸檔裡被回覆的那則訊息；掃描前就被刪掉的話，看 bot 的回覆提及了誰
        user_id = row["asker_id"]
        if user_id is None and len(raw["mentions"]) == 1:
            user_id = int(raw["mentions"][0]["id"])

        result.append({"message_id": row["reply_to"], "user_id": user_id, "image": embed["image"]["url"]})
    return result
