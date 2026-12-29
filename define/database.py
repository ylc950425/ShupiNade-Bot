"""SQLite 資料庫存取模組：玩家的遊戲紀錄

資料庫檔案放在 data/ 資料夾(和 json 一樣, 每個 bot 各自一份), 不放在程式的資料夾內,
這樣上傳程式時不會蓋到主機上的資料。檔案不存在時 init_db() 會自動建立。

寫 SQL 時, 值一律用 ? 佔位符帶入, 不要用 f-string 把變數拼進 SQL。
"""
import sqlite3
from contextlib import contextmanager


DB_PATH = "data/data.db"

# 資料表結構的版本, 存在資料庫檔案裡(PRAGMA user_version), 新建的資料庫是 0
# 之後要改資料表時: 在 init_db() 加一段 if version < N 的升級步驟, 再把這個數字改成 N
SCHEMA_VERSION = 1


@contextmanager
def get_connection():
    """開啟連線並開始一筆交易
    區塊正常結束就 commit; 出錯就 rollback(區塊內做的修改全部取消); 最後一定關閉連線
    """
    # isolation_level=None: 不讓 sqlite3 模組自己決定何時開始交易, 由下面的 BEGIN / COMMIT 明確控制
    conn = sqlite3.connect(DB_PATH, isolation_level=None)
    conn.row_factory = sqlite3.Row  # 讓查詢結果可以用 row['欄位名稱'] 取值
    try:
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def init_db() -> bool:
    """建立資料表(bot 載入時呼叫一次), 已經建好就不會動

    建表和更新版本在同一筆交易內: 中途出錯就全部取消, 下次載入會從頭再做一次。

    回傳: 這次有沒有新建資料表(原本沒有資料庫檔案, 或檔案是空的, 才會是 True)
    """
    with get_connection() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        created = version < 1

        if version < 1:
            # 欄位都不設 DEFAULT: 有預設值的話, INSERT OR REPLACE 遇到 NULL 會自動換成預設值而不是丟出錯誤
            # 玩家的初始值寫在下面的 get_dice() / get_red_or_blue()

            # 骰子挑戰: 每位玩家一筆
            conn.execute(
                """
                CREATE TABLE dice (
                    user_id               INTEGER PRIMARY KEY,
                    total_challenge_count INTEGER NOT NULL,
                    dice_count            INTEGER NOT NULL
                )
                """
            )
            # 骰子挑戰各階段的挑戰次數: 每位玩家的每個階段(骰子顆數)一筆
            # 階段沒有上限, 所以不做成 "2" "3" "4"... 這種固定的欄位
            conn.execute(
                """
                CREATE TABLE dice_roll (
                    user_id    INTEGER NOT NULL,
                    dice_count INTEGER NOT NULL,
                    roll_count INTEGER NOT NULL,
                    PRIMARY KEY (user_id, dice_count)
                )
                """
            )
            # 二選一遊戲: 每位玩家一筆
            conn.execute(
                """
                CREATE TABLE red_or_blue (
                    user_id       INTEGER PRIMARY KEY,
                    choose_count  INTEGER NOT NULL,
                    success_count INTEGER NOT NULL,
                    highest_level INTEGER NOT NULL
                )
                """
            )

        if version < SCHEMA_VERSION:
            # PRAGMA 不能用 ? 佔位符; SCHEMA_VERSION 是上面寫死的整數, 不是外部輸入
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    return created


# ---------------------------------------------------------------------------
# 骰子挑戰
# ---------------------------------------------------------------------------

def get_dice(user_id: int) -> dict:
    """讀取玩家的骰子挑戰紀錄, 沒有紀錄時回傳初始值(不會寫進資料庫)

    回傳的格式(roll_count 的鍵是字串):
    {"total_challenge_count": int, "dice_count": int, "roll_count": {"顆數": 挑戰次數}}
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT total_challenge_count, dice_count FROM dice WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if row is None:
            return {"total_challenge_count": 0, "dice_count": 2, "roll_count": {"2": 0}}

        roll_rows = conn.execute(
            "SELECT dice_count, roll_count FROM dice_roll WHERE user_id = ? ORDER BY dice_count",
            (user_id,)
        ).fetchall()

    return {
        "total_challenge_count": row["total_challenge_count"],
        "dice_count": row["dice_count"],
        "roll_count": {str(roll_row["dice_count"]): roll_row["roll_count"] for roll_row in roll_rows},
    }


def save_dice(user_id: int, total_challenge_count: int, dice_count: int, roll_count: dict):
    """儲存玩家的骰子挑戰紀錄(沒有就新增, 有就覆蓋)"""
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO dice (user_id, total_challenge_count, dice_count) VALUES (?, ?, ?)",
            (user_id, total_challenge_count, dice_count)
        )
        conn.executemany(
            "INSERT OR REPLACE INTO dice_roll (user_id, dice_count, roll_count) VALUES (?, ?, ?)",
            [(user_id, int(count), rolls) for count, rolls in roll_count.items()]
        )


# ---------------------------------------------------------------------------
# 二選一遊戲
# ---------------------------------------------------------------------------

def get_red_or_blue(user_id: int) -> dict:
    """讀取玩家的二選一遊戲紀錄, 沒有紀錄時回傳初始值(不會寫進資料庫)

    回傳的格式:
    {"choose_count": int, "success_count": int, "highest_level": int}
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT choose_count, success_count, highest_level FROM red_or_blue WHERE user_id = ?",
            (user_id,)
        ).fetchone()

    if row is None:
        return {"choose_count": 0, "success_count": 0, "highest_level": 1}

    return {
        "choose_count": row["choose_count"],
        "success_count": row["success_count"],
        "highest_level": row["highest_level"],
    }


def save_red_or_blue(user_id: int, choose_count: int, success_count: int, highest_level: int):
    """儲存玩家的二選一遊戲紀錄(沒有就新增, 有就覆蓋)"""
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO red_or_blue (user_id, choose_count, success_count, highest_level) VALUES (?, ?, ?, ?)",
            (user_id, choose_count, success_count, highest_level)
        )
