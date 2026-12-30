import discord
from discord.ext import commands
from utils.classes import MyBot, MyCog, print_error
import utils.functions as func
import utils.game_db as game_db
import utils.guild_db as guild_db
from collections import Counter, deque
import aiohttp
import asyncio
import contextlib
import datetime as t
import json
import os
import re
import time


settings = func.read_json("settings")

GUILD_ID = settings['id']['guild']
PANEL_CHANNEL_ID = settings['id']['channel']['bot']['panel']

# 要歸檔的 gateway 事件(Discord 即時通知 bot 的原始資料)，其他事件不用解析
ARCHIVE_EVENT = re.compile(
    r'"t":\s*"(MESSAGE_[A-Z_]+|(CHANNEL|THREAD)_(CREATE|UPDATE|DELETE)|GUILD_(MEMBER|ROLE|BAN)_[A-Z]+|GUILD_(EMOJIS|STICKERS)_UPDATE|INVITE_(CREATE|DELETE)|GUILD_AUDIT_LOG_ENTRY_CREATE)"'
)

# 有訊息的頻道類型：文字、語音、公告、舞台
MESSAGE_CHANNEL_TYPES = {0, 2, 5, 13}
# 可以有討論串的頻道類型：文字、公告、論壇、媒體
THREAD_PARENT_TYPES = {0, 5, 15, 16}

# 新訊息的附件下載到這裡，依月份分資料夾
ATTACHMENT_DIR = "data/attachments"
# 附件最多占用的空間，超過就不再下載，避免主機的磁碟(10G)被塞滿，連其他紀錄都存不進去
ATTACHMENT_LIMIT = 9 * 1024 ** 3
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
# 大檔案要下載很久，不限制總時間；30 秒連不上、或 60 秒沒收到資料才算失敗
DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)

# 連線失敗或 Discord 暫時出錯時，每次重試前等幾秒，全部用完還是失敗才算失敗
RETRY_DELAYS = (5, 15, 30, 60, 120)
# bot 重啟時，這段時間內還沒下載到的附件會重新下載(附件的網址大約一天後失效)
PENDING_ATTACHMENT_AGE = t.timedelta(days=1)

# su 換掉的舊籤圖(圖片網址: 籤名)，只用來補登以前的求籤，補登完就可以刪掉
OLD_OMIKUJI_URL = "https://cdn.discordapp.com/attachments/1316588997568499793"
OLD_OMIKUJI = {
    f"{OLD_OMIKUJI_URL}/1316591803368996864/1_daikichi.png": "1_daikichi",
    f"{OLD_OMIKUJI_URL}/1316591803797078077/2_kichi.png": "2_kichi",
    f"{OLD_OMIKUJI_URL}/1316591804094877696/3_chuukichi.png": "3_chuukichi",
    f"{OLD_OMIKUJI_URL}/1316591809635418193/4_shoukichi.png": "4_shoukichi",
    f"{OLD_OMIKUJI_URL}/1316591810092466227/5_suekichi.png": "5_matsukichi",
    f"{OLD_OMIKUJI_URL}/1316591810432467055/6_kyou.png": "6_kyou",
    f"{OLD_OMIKUJI_URL}/1316591803071205476/7_daikyou.png": "7_daikyou",
}

# 即時歸檔連續出錯時(例如磁碟滿了)，送到後台頻道的間隔(秒)，不限制的話每則新訊息都會送一次
ERROR_REPORT_INTERVAL = 600


def format_size(size: int):
    """將位元組轉成容易讀的大小"""
    if size >= 1024 ** 3:
        return f"{size / 1024 ** 3:.2f} GB"
    return f"{size / 1024 ** 2:.1f} MB"


def get_folder_size(path: str):
    """資料夾裡所有檔案的大小"""
    return sum(os.path.getsize(os.path.join(root, name)) for root, _, names in os.walk(path) for name in names)


def get_error_reason(error: Exception):
    """顯示在通知裡的失敗原因"""
    return "沒有權限讀取" if isinstance(error, discord.Forbidden) else type(error).__name__


class ArchiveCog(MyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.scan_task: asyncio.Task | None = None
        # 掃描途中重新連線過，掃完後要再掃一次
        self.rescan_needed = False
        self.download_task: asyncio.Task | None = None
        # 等待下載的附件(原始資料)
        self.download_queue: asyncio.Queue[dict] = asyncio.Queue()
        # 這次掃描的結果：掃完幾個頻道和討論串、抓不到的伺服器資料(名稱, 原因)、沒掃到的頻道(名稱, 原因)、封存的討論串抓不到的頻道名稱
        self.finished_count = 0
        self.info_errors: list[tuple[str, str]] = []
        self.scan_errors: list[tuple[str, str]] = []
        self.thread_errors: list[str] = []
        # 掃描時還沒處理的即時通知：(事件, 資料)，不用排隊時是 None
        self.held_events: list[tuple[str, dict]] | None = None
        self.attachment_total = 0
        self.limit_reported = False
        self.last_report_time: float | None = None

    # 只能在後台頻道使用這個模組的指令
    async def cog_check(self, ctx: commands.Context):
        return ctx.channel.id == PANEL_CHANNEL_ID

    async def cog_command_error(self, ctx: commands.Context, error: Exception):
        if not isinstance(error, (commands.CheckFailure, commands.UserInputError)):
            await self.report_error(error)

    async def cog_load(self):
        if guild_db.init_db():
            func.time_print(f"建立資料庫: {guild_db.DB_PATH}")
        self.attachment_total = get_folder_size(ATTACHMENT_DIR)
        # 上次停止時還沒下載完、或下載失敗的附件
        after = discord.utils.time_snowflake(discord.utils.utcnow() - PENDING_ATTACHMENT_AGE)
        for message in guild_db.get_unsaved_attachment_messages(after):
            self.queue_attachments(message)
        self.download_task = asyncio.create_task(self.download_attachments())

    async def cog_unload(self):
        tasks = [task for task in (self.scan_task, self.download_task) if task]
        for task in tasks:
            task.cancel()
        # 等掃描真的停下來、排隊的即時通知都存好，重新載入時才找得到還沒下載的附件
        await asyncio.gather(*tasks, return_exceptions=True)

    async def retry(self, request, *args):
        """執行需要連線的 async 函式，連線失敗或 Discord 暫時出錯時等一下再試"""
        for delay in RETRY_DELAYS:
            try:
                return await request(*args)
            except (aiohttp.ClientError, ConnectionError, asyncio.TimeoutError, discord.HTTPException) as e:
                # 4xx 是請求本身有問題，例如附件已經被刪除，重試也沒有用；429 是請求太多暫時被擋，等一下就好
                if isinstance(e, (aiohttp.ClientResponseError, discord.HTTPException)) and e.status < 500 and e.status != 429:
                    raise
                func.time_print(f"訊息歸檔: 連線失敗（{type(e).__name__}），{delay} 秒後再試")
            await asyncio.sleep(delay)
        return await request(*args)

    async def wait_for_guild(self):
        """啟動或重新連線時，bot 記得的頻道是空的，等收到伺服器的資料才繼續"""
        while not (self.guild and self.guild.channels):
            await asyncio.sleep(1)


    # -----------------------------------------------------------------------
    # 即時歸檔
    # -----------------------------------------------------------------------

    async def report_live_error(self, error: Exception):
        """回報即時歸檔的錯誤，短時間內重複出錯時只印在終端機"""
        now = time.monotonic()
        if self.last_report_time is None or now - self.last_report_time > ERROR_REPORT_INTERVAL:
            self.last_report_time = now
            await self.report_error(error)
        else:
            print_error("archive.ArchiveCog.report_live_error", error)

    @commands.Cog.listener()
    async def on_socket_raw_receive(self, msg: str):
        """收到 Discord 的原始資料時，把訊息和伺服器資料的變動存起來(MyBot 要開啟 enable_debug_events 才會觸發)"""
        if not ARCHIVE_EVENT.search(msg):
            return

        try:
            payload = json.loads(msg)
            data = payload['d']
            # 只歸檔這個伺服器的資料(私訊不歸檔)，後台頻道的訊息不歸檔
            if int(data.get('guild_id') or 0) == GUILD_ID and not (payload['t'].startswith("MESSAGE_") and self.is_panel(int(data['channel_id']))):
                if self.held_events is None:
                    self.save_event(payload['t'], data)
                else:
                    self.held_events.append((payload['t'], data))
        except Exception as e:
            await self.report_live_error(e)

    @contextlib.contextmanager
    def hold_events(self):
        """掃描時，從開始抓資料到存好為止，收到的即時通知先排隊，存好後再依序處理

        即時通知比抓到的資料新，先處理的話會被抓到的舊資料蓋掉，例如剛離開的人又變成還在伺服器
        """
        self.held_events = []
        try:
            yield
        finally:
            events, self.held_events = self.held_events, None
            for event, data in events:
                try:
                    self.save_event(event, data)
                except Exception as e:
                    asyncio.create_task(self.report_live_error(e))

    def is_panel(self, channel_id: int):
        """是不是後台頻道，或後台頻道裡的討論串"""
        thread = self.guild and self.guild.get_thread(channel_id)
        return PANEL_CHANNEL_ID in (channel_id, thread and thread.parent_id)

    def save_event(self, event: str, data: dict):
        match event:
            case "MESSAGE_CREATE":
                guild_db.save_message(data)
                self.queue_attachments(data)

            case "MESSAGE_UPDATE":
                # 資料不完整的更新事件無法比對，略過
                if 'author' in data and 'content' in data:
                    guild_db.edit_message(data)

            case "MESSAGE_DELETE":
                guild_db.mark_deleted([int(data['id'])])

            case "MESSAGE_DELETE_BULK":
                guild_db.mark_deleted([int(message_id) for message_id in data['ids']])

            case "MESSAGE_REACTION_ADD":
                guild_db.change_reactions(int(data['message_id']), int(data['user_id']), data['emoji'], 1)

            case "MESSAGE_REACTION_REMOVE":
                guild_db.change_reactions(int(data['message_id']), int(data['user_id']), data['emoji'], -1)

            case "MESSAGE_REACTION_REMOVE_EMOJI":
                guild_db.change_reactions(int(data['message_id']), None, data['emoji'], None)

            case "MESSAGE_REACTION_REMOVE_ALL":
                guild_db.change_reactions(int(data['message_id']), None, None, None)

            case "CHANNEL_CREATE" | "CHANNEL_UPDATE" | "THREAD_CREATE" | "THREAD_UPDATE":
                guild_db.save_channels([data])

            case "CHANNEL_DELETE" | "THREAD_DELETE":
                guild_db.mark_channel_deleted(int(data['id']))

            case "GUILD_MEMBER_ADD" | "GUILD_MEMBER_UPDATE":
                guild_db.save_member(data)

            case "GUILD_MEMBER_REMOVE":
                guild_db.mark_member_left(data['user'])

            case "GUILD_ROLE_CREATE" | "GUILD_ROLE_UPDATE":
                guild_db.save_role(data['role'])

            case "GUILD_ROLE_DELETE":
                guild_db.mark_role_deleted(int(data['role_id']))

            case "GUILD_EMOJIS_UPDATE":
                guild_db.save_all_emojis(data['emojis'])

            case "GUILD_STICKERS_UPDATE":
                guild_db.save_all_stickers(data['stickers'])

            case "INVITE_CREATE":
                guild_db.save_invite(data)

            case "INVITE_DELETE":
                guild_db.mark_invite_deleted(data['code'])

            case "GUILD_BAN_ADD":
                guild_db.save_ban(data)

            case "GUILD_BAN_REMOVE":
                guild_db.mark_unbanned(data)

            case "GUILD_AUDIT_LOG_ENTRY_CREATE":
                guild_db.save_audit_log(data)

    def queue_attachments(self, message: dict):
        """把訊息的附件排進下載的佇列"""
        # bot 發的附件不下載：訊息刪除紀錄會重新上傳成員的附件，下載會重複
        if not message['author'].get('bot'):
            for attachment in guild_db.get_attachments(message):
                self.download_queue.put_nowait(attachment)

    async def download_attachments(self):
        """依序下載新訊息的附件"""
        # 啟動時就有要下載的附件，等找得到後台頻道再開始，通知才送得出去
        await self.wait_for_guild()
        while True:
            attachment = await self.download_queue.get()
            try:
                await self.retry(self.download_attachment, attachment)
            except Exception as e:
                await self.report_live_error(e)

    async def download_attachment(self, attachment: dict):
        attachment_id = int(attachment['id'])
        saved = guild_db.get_attachment_saved(attachment_id)
        if saved and os.path.exists(saved):
            guild_db.set_attachment_saved(attachment_id, saved)
            return

        if self.attachment_total + attachment['size'] > ATTACHMENT_LIMIT:
            if not self.limit_reported:
                await self.panel_channel.send(
                    f"訊息歸檔: 附件已經占用 {format_size(self.attachment_total)}，到達上限 {format_size(ATTACHMENT_LIMIT)}，放不下的附件不會下載（訊息內容照常歸檔）"
                )
                self.limit_reported = True
            return

        # 檔名用附件 ID，不用成員取的檔名，只保留副檔名
        extension = re.search(r"\.[A-Za-z0-9]{1,10}$", attachment['filename'])
        folder = f"{ATTACHMENT_DIR}/{t.datetime.now():%Y-%m}"
        path = f"{folder}/{attachment_id}{extension.group() if extension else ''}"
        tmp_path = f"{path}.tmp"
        os.makedirs(folder, exist_ok=True)

        try:
            async with self.bot.session.get(attachment['url'], timeout=DOWNLOAD_TIMEOUT) as resp:
                resp.raise_for_status()
                with open(tmp_path, "wb") as f:
                    async for chunk in resp.content.iter_chunked(DOWNLOAD_CHUNK_SIZE):
                        f.write(chunk)
            os.replace(tmp_path, path)
        finally:
            # 下載到一半失敗時，刪掉不完整的檔案
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

        self.attachment_total += os.path.getsize(path)
        guild_db.set_attachment_saved(attachment_id, path)


    # -----------------------------------------------------------------------
    # 掃描過去的訊息
    # -----------------------------------------------------------------------

    async def save_guild_info(self):
        """儲存伺服器目前的成員、身份組、表符、貼圖、邀請連結、封鎖名單、審核日誌；抓不到的項目記在 info_errors"""
        http = self.bot.http

        async def save_members():
            with self.hold_events():
                members, after = [], 0
                while page := await http.get_members(GUILD_ID, 1000, after):
                    members += page
                    after = max(int(member['user']['id']) for member in page)
                guild_db.save_all_members(members)

        async def save_roles():
            with self.hold_events():
                guild_db.save_all_roles(await http.get_roles(GUILD_ID))

        async def save_emojis():
            with self.hold_events():
                guild_db.save_all_emojis(await http.get_all_custom_emojis(GUILD_ID))

        async def save_stickers():
            with self.hold_events():
                guild_db.save_all_stickers(await http.get_all_guild_stickers(GUILD_ID))

        async def save_invites():
            with self.hold_events():
                guild_db.save_all_invites(await http.invites_from(GUILD_ID))

        async def save_bans():
            with self.hold_events():
                bans, after = [], 0
                while page := await http.get_bans(GUILD_ID, 1000, after=after):
                    bans += page
                    after = max(int(ban['user']['id']) for ban in page)
                guild_db.save_all_bans(bans)

        async def save_audit_logs():
            # 審核日誌只會新增，不會蓋掉即時存的，不用排隊
            # 筆數可能很多，抓一頁存一頁，不全部放在記憶體
            before = None
            while page := (await http.get_audit_logs(GUILD_ID, 100, before=before))['audit_log_entries']:
                guild_db.save_audit_logs(page)
                before = min(int(entry['id']) for entry in page)

        for name, save in (("成員", save_members), ("身份組", save_roles), ("表符", save_emojis),
                           ("貼圖", save_stickers), ("邀請連結", save_invites), ("封鎖名單", save_bans), ("審核日誌", save_audit_logs)):
            try:
                await self.retry(save)
            except Exception as e:
                # 其中一項失敗時照常掃描訊息，下次掃描時會再試
                self.info_errors.append((name, get_error_reason(e)))
                if not isinstance(e, discord.Forbidden):
                    print_error("archive.ArchiveCog.save_guild_info", e)

    async def get_archived_threads(self, channel: dict, can_manage: bool):
        """取得頻道裡封存的討論串，沒有管理討論串的權限時，私人討論串只抓得到 bot 有加入的"""
        http = self.bot.http
        channel_id = int(channel['id'])
        threads = []

        async def get_all(request, get_before):
            before = None
            while True:
                data = await request(channel_id, before=before, limit=100)
                threads.extend(data['threads'])
                if not data.get('has_more') or not data['threads']:
                    break
                before = get_before(data['threads'][-1])

        await get_all(http.get_public_archived_threads, lambda thread: thread['thread_metadata']['archive_timestamp'])

        # 只有文字頻道有私人討論串
        if channel['type'] == discord.ChannelType.text.value:
            if can_manage:
                await get_all(http.get_private_archived_threads, lambda thread: thread['thread_metadata']['archive_timestamp'])
            else:
                await get_all(http.get_joined_private_archived_threads, lambda thread: thread['id'])

        return threads

    async def get_scan_targets(self):
        """取得要掃描的頻道和討論串，並存下名稱等資料；讀不到的頻道記在 scan_errors"""
        # 之後都用同一份，途中重新連線也不受影響
        await self.wait_for_guild()
        guild = self.guild

        async def save_channels():
            with self.hold_events():
                channels = await self.bot.http.get_all_guild_channels(GUILD_ID)
                active_threads = (await self.bot.http.get_active_threads(GUILD_ID))['threads']
                guild_db.save_channels(channels + active_threads)
                # 抓到的清單沒有 bot 看不到的頻道，要加上 bot 記得的頻道(包含看不到的)，才知道哪些真的被刪除
                guild_db.mark_missing_channels_deleted({int(channel['id']) for channel in channels} | {channel.id for channel in guild.channels})
                return channels, active_threads

        async def save_archived_threads(channel: dict, can_manage: bool):
            with self.hold_events():
                threads = await self.get_archived_threads(channel, can_manage)
                guild_db.save_channels(threads)
                return threads

        channels, active_threads = await self.retry(save_channels)
        channel_ids = {int(channel['id']) for channel in channels}

        # bot 看不到的頻道名稱會被 Discord 遮掉，改用提及的寫法，看得到的人就知道是哪個頻道
        for channel in guild.channels:
            if channel.id not in channel_ids and channel.type.value in MESSAGE_CHANNEL_TYPES | THREAD_PARENT_TYPES:
                self.scan_errors.append((channel.mention, "沒有權限讀取"))

        targets = []
        for channel in channels:
            if channel['type'] not in MESSAGE_CHANNEL_TYPES | THREAD_PARENT_TYPES:
                continue

            channel_id = int(channel['id'])
            # 後台頻道和裡面的討論串不掃描
            if channel_id == PANEL_CHANNEL_ID:
                continue

            guild_channel = guild.get_channel(channel_id)
            # 抓到清單之後才被刪除的頻道
            if guild_channel is None:
                continue

            permissions = guild_channel.permissions_for(guild.me)
            # 沒有「讀取訊息歷史」的權限時，Discord 會回傳空的清單而不是錯誤，所以要先檢查
            readable = permissions.view_channel and permissions.read_message_history
            if channel['type'] in (2, 13):
                readable = readable and permissions.connect
            if not readable:
                self.scan_errors.append((channel['name'], "沒有權限讀取"))
                continue

            if channel['type'] in MESSAGE_CHANNEL_TYPES:
                targets.append(channel)

            if channel['type'] in THREAD_PARENT_TYPES:
                targets += [thread for thread in active_threads if int(thread['parent_id']) == channel_id]
                try:
                    targets += await self.retry(save_archived_threads, channel, permissions.manage_threads)
                except Exception as e:
                    # 這個頻道的封存討論串抓不到時，其他頻道照常掃描
                    self.thread_errors.append(channel['name'])
                    print_error("archive.ArchiveCog.get_scan_targets", e)

        return targets

    async def scan_channel(self, channel: dict, scanned_message_id: int):
        """從上次掃到的地方開始，由舊到新存下頻道的訊息，並比對這段期間即時存的有沒有被編輯或刪除。回傳: 新增了幾則"""
        channel_id = int(channel['id'])
        newest = channel.get('last_message_id')
        if newest is not None and scanned_message_id >= int(newest):
            return 0

        # 上次掃描之後即時存的訊息，掃過之後沒有出現的就是被刪除了
        stored_ids = deque(guild_db.get_message_ids(channel_id, scanned_message_id))
        added = scanned = 0

        async def scan_batch():
            """抓一批訊息並存起來。回傳: 抓到的訊息，需要重抓時是 None"""
            nonlocal scanned_message_id, added
            with self.hold_events():
                messages = await self.bot.http.logs_from(channel_id, 100, after=scanned_message_id)
                message_ids = {int(message['id']) for message in messages}
                # 抓的途中有人按反應時，不確定抓到的數量有沒有算進去，重抓一次
                if any(event.startswith("MESSAGE_REACTION_") and int(data['message_id']) in message_ids for event, data in self.held_events):
                    return None

                scanned_message_id = max(message_ids, default=scanned_message_id)
                deleted_ids = []
                # 沒有更多訊息時，剩下的全部都是被刪除的
                while stored_ids and (not messages or stored_ids[0] <= scanned_message_id):
                    message_id = stored_ids.popleft()
                    if message_id not in message_ids:
                        deleted_ids.append(message_id)
                added += guild_db.save_scanned_messages(channel_id, messages, deleted_ids, scanned_message_id)
                return messages

        while newest is None or scanned_message_id < int(newest) or stored_ids:
            messages = await self.retry(scan_batch)
            if messages is None:
                continue
            if not messages:
                break
            scanned += len(messages)
            if scanned // 10000 > (scanned - len(messages)) // 10000:
                func.time_print(f"訊息歸檔: {channel['name']} 已掃描 {scanned:,} 則，還在繼續")

        return added

    async def scan(self):
        """掃描伺服器的資料和訊息，掃描途中重新連線過的話，掃完後再掃一次"""
        while True:
            self.rescan_needed = False
            await self.scan_once()
            if not self.rescan_needed:
                break

    async def scan_once(self):
        """掃描伺服器所有頻道和討論串的訊息，中斷後再執行會從上次的地方接著掃"""
        try:
            start_time = time.monotonic()
            self.finished_count, self.info_errors, self.scan_errors, self.thread_errors = 0, [], [], []
            await self.save_guild_info()
            targets = await self.get_scan_targets()
            progress = guild_db.get_scan_progress()
            func.time_print(f"訊息歸檔: 開始掃描，共 {len(targets)} 個頻道和討論串")

            total = 0
            for i, channel in enumerate(targets, 1):
                try:
                    added = await self.scan_channel(channel, progress[int(channel['id'])])
                    total += added
                    self.finished_count += 1
                    if added:
                        func.time_print(f"訊息歸檔: ({i}/{len(targets)}) {channel['name']} 掃完了，新增 {added:,} 則")
                except Exception as e:
                    # 其中一個頻道失敗時繼續掃其他頻道，下次執行時會再試
                    self.scan_errors.append((channel['name'], get_error_reason(e)))
                    print_error("archive.ArchiveCog.scan", e)

            minutes = (time.monotonic() - start_time) / 60
            text = f"訊息歸檔: 掃描完成，新增 {total:,} 則，花了 {minutes:.1f} 分鐘"
            if self.info_errors:
                text += f"\n沒抓到的伺服器資料，下次掃描會再試：{'、'.join(f'{name}（{error}）' for name, error in self.info_errors)}"
            if self.thread_errors:
                text += f"\n封存的討論串抓取失敗，下次掃描會再試：{'、'.join(self.thread_errors[:20])}"
            func.time_print(text)
            await self.wait_for_guild()
            await self.retry(self.panel_channel.send, f"{text}\n{self.get_status_text()}"[:2000])

        except Exception as e:
            await self.report_error(e)

    @commands.Cog.listener()
    async def on_ready(self):
        """bot 啟動或斷線後重新連線時，自動掃描一次，補上離線時漏掉的(第一次掃描要在後台頻道手動開始)"""
        try:
            if self.scanning:
                # 已經掃完的頻道，可能漏掉斷線期間的訊息
                self.rescan_needed = True
                func.time_print("訊息歸檔: 掃描途中重新連線，掃完後會再掃一次")
            elif any(guild_db.get_scan_progress().values()):
                func.time_print("訊息歸檔: bot 已連線，自動掃描離線時漏掉的訊息")
                self.scan_task = asyncio.create_task(self.scan())
        except Exception as e:
            await self.report_error(e)

    @property
    def scanning(self):
        return self.scan_task is not None and not self.scan_task.done()

    def get_status_text(self):
        status = guild_db.get_status()
        lines = [
            f"- 訊息：{status['message_count']:,} 則，資料庫檔案 {format_size(os.path.getsize(guild_db.DB_PATH))}",
            f"- 附件：{status['attachment_count']:,} 個，共 {format_size(status['attachment_size'])}；"
            f"已下載 {status['attachment_saved_count']:,} 個，占用 {format_size(self.attachment_total)}",
        ]
        # 掃描的結果沒有存進資料庫，bot 重啟後還沒掃描過就不顯示
        if self.scan_task:
            lines.append(f"- 這次掃描已掃完的頻道和討論串：{self.finished_count:,} 個")
        if self.scan_errors:
            names = "、".join(f"{name}（{error}）" for name, error in self.scan_errors[:20])
            lines.append(f"- 沒掃到的頻道和討論串：{len(self.scan_errors)} 個，{names}{'……' if len(self.scan_errors) > 20 else ''}")
        return "\n".join(lines)[:1800]  # Discord 單則訊息上限為 2000 字


    # -----------------------------------------------------------------------
    # 後台頻道的指令
    # -----------------------------------------------------------------------

    @commands.group(invoke_without_command=True)
    async def archive(self, ctx: commands.Context):
        """顯示目前歸檔的狀況"""
        await ctx.send(f"訊息歸檔: {'正在掃描過去的訊息' if self.scanning else '沒有在掃描'}\n{self.get_status_text()}")

    @archive.command()
    async def start(self, ctx: commands.Context):
        """開始(或接著)掃描過去的訊息"""
        if self.scanning:
            await ctx.send("訊息歸檔: 已經在掃描了")
            return
        self.scan_task = asyncio.create_task(self.scan())
        await ctx.send("訊息歸檔: 開始掃描過去的訊息，進度會顯示在終端機，掃完會在這裡通知")

    @archive.command()
    async def stop(self, ctx: commands.Context):
        """停止掃描，進度會保留"""
        if not self.scanning:
            await ctx.send("訊息歸檔: 沒有在掃描")
            return
        self.scan_task.cancel()
        await ctx.send("訊息歸檔: 已停止掃描，下次用 `!archive start` 或 bot 重新啟動時，會從停的地方接著掃")

    @archive.command()
    async def omikuji(self, ctx: commands.Context, action: str = ""):
        """從歸檔的訊息找出舊的求籤結果；加上 save 才會寫進 game.db"""
        found = await asyncio.to_thread(guild_db.find_omikuji, settings['id']['channel']['bot']['chat'], self.bot.user.id)
        names = OLD_OMIKUJI | {f"{omikuji['url']}.png": omikuji['name'] for omikuji in settings['image']['omikuji']}
        # 圖片放在 Discord 上時，網址 ? 後面是會變動的驗證碼：比對時去掉，顯示時留著才打得開
        full_urls = {omikuji['image'].split("?")[0]: omikuji['image'] for omikuji in found}
        for omikuji in found:
            omikuji['image'] = omikuji['image'].split("?")[0]

        rows = [
            (omikuji['message_id'], omikuji['user_id'], names[omikuji['image']], guild_db.get_id_time(omikuji['message_id']))
            for omikuji in found if omikuji['user_id'] and omikuji['image'] in names
        ]
        unknown_images = Counter(omikuji['image'] for omikuji in found if omikuji['image'] not in names)
        unknown_users = sum(1 for omikuji in found if omikuji['image'] in names and not omikuji['user_id'])

        lines = [f"求籤紀錄: 找到 {len(found):,} 次求籤，認得出 {len(rows):,} 次，共 {len({row[1] for row in rows}):,} 人"]
        lines += [f"- {name}：{count:,} 次" for name, count in sorted(Counter(row[2] for row in rows).items())]
        if unknown_users:
            lines.append(f"- 不知道是誰求的：{unknown_users:,} 次")
        lines += [f"- 不認得的籤：{count:,} 次，圖片 <{full_urls[image]}>" for image, count in unknown_images.most_common()]

        if action == "save":
            added = game_db.save_omikuji_rows(rows)
            lines.append(f"已寫進 {game_db.DB_PATH}：新增 {added:,} 次，其他 {len(rows) - added:,} 次原本就有")
        else:
            lines.append("還沒有寫入，確認數字沒問題後用 `!archive omikuji save` 寫入")

        # Discord 單則訊息上限為 2000 字，太長時分成幾則
        paginator = commands.Paginator(prefix=None, suffix=None, max_size=2000)
        for line in lines:
            paginator.add_line(line)
        for page in paginator.pages:
            await ctx.send(page)


async def setup(bot: MyBot):
    await bot.add_cog(ArchiveCog(bot))
