"""SQLite 資料庫的共用程式：開啟連線

資料庫依內容分成兩個檔案，各有一支程式負責存取：
- data/game.db：玩家的遊戲紀錄、成員的求籤紀錄 → game_db.py
- data/guild.db：伺服器的資料(訊息、頻道、成員、身份組等) → guild_db.py

資料庫檔案放在 data/ 資料夾(和 json 一樣, 每個 bot 各自一份), 不放在程式的資料夾內,
這樣上傳程式時不會蓋到主機上的資料。檔案不存在時, 兩支程式的 init_db() 會自動建立。
"""
import sqlite3
from contextlib import contextmanager


@contextmanager
def get_connection(path: str):
    """開啟連線並開始一筆交易
    區塊正常結束就 commit; 出錯就 rollback(區塊內做的修改全部取消); 最後一定關閉連線

    path: 資料庫檔案的路徑
    """
    # isolation_level=None: 不讓 sqlite3 模組自己決定何時開始交易, 由下面的 BEGIN / COMMIT 明確控制
    conn = sqlite3.connect(path, isolation_level=None)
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
