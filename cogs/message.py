import discord
from discord.ext import commands
from utils.classes import MyBot, MyCog
import utils.functions as func
import utils.game_db as game_db
import random
import re
import datetime as t
import hashlib
import asyncio


settings = func.read_json("settings")

message_react: dict = settings['functions']['message_react']
sticker_react: dict = settings['functions']['sticker_react']

dm_reply = settings['functions']['dm_reply']

first_person = settings['functions']['first_person']

# 計算附件 hash 時每次下載的大小，分段下載才不會把整個檔案放進記憶體
HASH_CHUNK_SIZE = 1024 * 1024


class MessageLog:
    def __init__(self, message: discord.Message):
        # 轉發的訊息本身是空的，轉發的文字、附件、貼圖都在 message_snapshots 裡，要一起比對才不會把不同的轉發當成重複
        parts = (message, *message.message_snapshots)
        self.contents = [part.content for part in parts]
        self.sticker_ids = [sticker.id for part in parts for sticker in part.stickers]
        # 轉發的嵌入內容。訊息本身的不比對，因為連結預覽是發送之後才補上的
        self.forwarded_embeds = [item.to_dict() for part in message.message_snapshots for item in (*part.embeds, *part.components)]
        self.author_id = message.author.id
        self.channel_id = message.channel.id
        self.message_id = message.id
        self.attachments_size = [attachment.size for part in parts for attachment in part.attachments]
        self.attachments_url = [attachment.url for part in parts for attachment in part.attachments]
        # 附件的 hash 等到需要比對時才計算，每則訊息只會計算一次
        self.attachments_hash_task: asyncio.Task | None = None
        # 是否已經有洗頻檢查正在刪除這則訊息，避免同時進行的檢查重複刪除
        self.deleting = False
        self.timestamp = message.created_at.timestamp()

class MessageLogList:
    def __init__(self, bot: MyBot):
        self.bot = bot
        self.log_list: list[MessageLog] = []
        self.penalty = Penalty(bot)

    def add_log(self, message: discord.Message):
        """將新訊息加入到紀錄清單"""
        # 訊息紀錄物件
        new_log = MessageLog(message)
        # 加入清單
        self.log_list.insert(0, new_log)
        if len(self.log_list) > 500:
            self.log_list.pop()

        return new_log

    def delete_log(self, log: MessageLog):
        """從紀錄清單中刪除指定的紀錄"""
        if log in self.log_list:
            self.log_list.remove(log)

    async def delete_messages(self, logs: list[MessageLog]):
        """刪除紀錄對應的訊息，同一個頻道的訊息一次刪除"""
        # 依頻道分組
        channel_messages: dict[int, list[discord.Object]] = {}
        for log in logs:
            channel_messages.setdefault(log.channel_id, []).append(discord.Object(id=log.message_id))

        error = None

        for channel_id, messages in channel_messages.items():
            # get_channel 找不到討論串，所以使用 get_channel_or_thread
            channel = self.bot.guild.get_channel_or_thread(channel_id)
            # 找不到頻道(例如私訊)就跳過
            if channel is None:
                continue

            try:
                # 一次最多只能刪除100則
                for i in range(0, len(messages), 100):
                    await channel.delete_messages(messages[i : i + 100])
            except discord.NotFound:
                pass
            except Exception as e:
                # 先繼續刪除其他頻道的訊息，最後再回報錯誤
                error = e

        if error:
            raise error

    async def hash_attachment(self, url: str):
        """分段下載附件並計算 hash，下載失敗時回傳 None"""
        try:
            sha256 = hashlib.sha256()
            async with self.bot.session.get(url) as resp:
                if resp.status != 200:
                    func.time_print(f"洗頻檢查: 附件下載失敗 (HTTP {resp.status})")
                    return None
                async for chunk in resp.content.iter_chunked(HASH_CHUNK_SIZE):
                    sha256.update(chunk)
            return sha256.hexdigest()

        except Exception as e:
            func.time_print(f"洗頻檢查: 附件下載失敗 ({type(e).__name__})")
            return None

    async def hash_attachments(self, log: MessageLog):
        """計算一則訊息所有附件的 hash"""
        return [await self.hash_attachment(url) for url in log.attachments_url]

    def get_attachments_hash(self, log: MessageLog):
        """取得計算附件 hash 的工作，同一則訊息共用同一個工作，不會重複下載"""
        if log.attachments_hash_task is None:
            log.attachments_hash_task = asyncio.create_task(self.hash_attachments(log))
        return log.attachments_hash_task

    async def is_same_attachments(self, log_a: MessageLog, log_b: MessageLog):
        """比較兩則訊息的附件是否相同: 先比檔案大小，大小相同才下載計算 hash"""
        if log_a.attachments_size != log_b.attachments_size:
            return False

        # 兩則訊息都沒有附件
        if not log_a.attachments_size:
            return True

        task_a = self.get_attachments_hash(log_a)
        task_b = self.get_attachments_hash(log_b)
        hash_a = await task_a
        hash_b = await task_b

        # 下載失敗(None)的附件，因為檔案大小相同，視為相同
        return all(a is None or b is None or a == b for a, b in zip(hash_a, hash_b))

    async def spam_check(self, new_log: MessageLog):
        """檢查訊息是否為洗頻訊息"""
        message_spam = False
        author_spam = False
        trapped = False

        if new_log.channel_id == settings['id']['channel']['trap']:
            trapped = True
        else:
            message_repeat_count = 0
            author_repeat_count = 0

            # 比對附件時可能要等待下載，等待期間清單會變動，所以先複製一份
            past_logs = [log for log in self.log_list if log is not new_log]

            # 檢查過去10秒是否有完全相同的訊息
            for past_log in past_logs:
                if new_log.timestamp - past_log.timestamp > 10:
                    break

                if past_log.author_id == new_log.author_id:
                    author_repeat_count += 1

                    if (
                        past_log.contents == new_log.contents
                        and past_log.sticker_ids == new_log.sticker_ids
                        and past_log.forwarded_embeds == new_log.forwarded_embeds
                        and await self.is_same_attachments(past_log, new_log)
                    ):
                        message_repeat_count += 1

                if message_repeat_count >= 3:
                    message_spam = True
                    break
                elif author_repeat_count >= 10:
                    author_spam = True
                    break

        #刪除判定為洗頻的訊息
        if message_spam or author_spam or trapped:
            if trapped:
                violations = ["觸發陷阱"]
                delete_sec = 5
            elif message_spam:
                violations = ["重複訊息洗頻"]
                delete_sec = 10
            elif author_spam:
                violations = ["大量訊息洗頻"]
                delete_sec = 10

            # 移除基本身份組
            await self.penalty.remove_basic_role(new_log.author_id, violations, ["刪除訊息", "移除基本身份組"])
            
            to_remove: list[MessageLog] = []

            # 找出要刪除的訊息並標記，已經有其他洗頻檢查正在刪除的就跳過
            for log in self.log_list:
                if new_log.timestamp - log.timestamp > delete_sec:
                    break
                if log.author_id == new_log.author_id and not log.deleting:
                    log.deleting = True
                    to_remove.append(log)

            try:
                # 刪除訊息
                await self.delete_messages(to_remove)
            finally:
                # 從紀錄清單移除
                for target in to_remove:
                    self.delete_log(target)


class Penalty:
    def __init__(self, bot: MyBot):
        self.bot = bot
        # 正在處理懲處的成員ID，避免同一波洗頻對同一個人重複懲處
        self.processing_member_ids: set[int] = set()

    @property
    def penalty_channel(self):
        return self.bot.guild.get_channel(settings['id']['channel']['penalty'])
    
    @property
    def trap_channel(self):
        return self.bot.get_channel(settings['id']['channel']['trap'])
    
    async def remove_basic_role(self, member_id: int, violations: list[str], penalties: list[str]):
        """移除基礎身份組"""
        # bot 記住的身份組要等 Discord 通知才會更新，
        # 所以同一個成員的懲處還沒處理完時，後面進來的直接略過
        if member_id in self.processing_member_ids:
            return
        self.processing_member_ids.add(member_id)

        try:
            if member := self.bot.guild.get_member(member_id):
                basic_role = self.bot.guild.get_role(settings['id']['role']['basic'])
                # 成員是有基本身份組的狀態才做懲處並發送紀錄
                if basic_role in member.roles:
                    await member.remove_roles(basic_role)
                    if "觸發陷阱" in violations:
                        await self.trap_channel.send(f"<@{member_id}> 觸發了陷阱💥")
                    else:
                        await self._send_log(member, violations, penalties)
        finally:
            self.processing_member_ids.discard(member_id)
    
    async def _send_log(self, member: discord.Member, violations: list[str], penalties: list[str]):
        """發送懲處紀錄"""
        violations_str = "\n".join(f"- {v}" for v in violations)
        penalty_str = "\n".join(f"- {p}" for p in penalties)
        embed = discord.Embed(title="懲處紀錄", description=member.mention, color=0xFF0000)
        embed.add_field(name="使用者名稱", value=f"`{member.name}`")
        embed.add_field(name="ID", value=f"`{member.id}`")
        embed.add_field(name="違規事項", value=violations_str, inline=False)
        embed.add_field(name="處置", value=penalty_str)
        embed.set_thumbnail(url=member.display_avatar.url)
        await self.penalty_channel.send(embed=embed)


class MessageCog(MyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.message_log_list = MessageLogList(bot)

    async def dm(self, message: discord.Message):
        try:
            embed = discord.Embed(title="有人無聊去私訊bot", description=message.author.mention, timestamp=t.datetime.now(), color=0xFF0080)
            files = []
            
            if message.content:
                member = message.author
                embed.set_author(name=member, icon_url=member.display_avatar)
                embed.add_field(name="訊息", value=message.content, inline=False)

            if message.attachments:
                embed.add_field(name="附檔", value="", inline=False)
                for attachment in message.attachments:
                    files.append(await attachment.to_file())

            if message.stickers:
                embed.add_field(name="貼圖", value="", inline=False)

            await self.panel_channel.send(embed=embed, files=files)

            if dm_reply['enable']:
                await message.channel.send(dm_reply['message'])

        except Exception as e:
            await self.report_error(e)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        try:
            # 忽略任何bot發的訊息
            if message.author.bot:
                return
            
            # 將訊息加入紀錄清單，檢查是否為洗頻訊息
            # 只檢查成員自己發的訊息和回覆：釘選、加成、投票結果等自動產生的訊息沒有內容，會被當成重複的訊息
            if message.type in (discord.MessageType.default, discord.MessageType.reply):
                new_log = self.message_log_list.add_log(message)
                await self.message_log_list.spam_check(new_log)

            # 對特定訊息做出反應
            for target, react in message_react.items():
                # @bot的訊息
                target = target.format(mention_self=f"<@{self.bot.user.id}>")

                if re.search(target, message.content):
                    for r in react['reaction']:
                        await message.add_reaction(r)
                    for r in react['reply']:
                        await message.reply(r)
                    for s in react['send']:
                        await message.channel.send(s)

            # 對特定貼圖做出反應
            for target, react in sticker_react.items():
                if any(int(target) == sticker.id for sticker in message.stickers):
                    for r in react['reaction']:
                        await message.add_reaction(r)
                    for r in react['reply']:
                        await message.reply(r)
                    for s in react['send']:
                        await message.channel.send(s)

            # 對話功能
            if message.channel.id == settings['id']['channel']['bot']['chat'] or message.channel.id == settings['id']['channel']['bot']['panel']:
                answer = ""
                embed = None
                omikuji = None

                # 「是、否」問答
                if re.search(r"是.*(嗎|吗|吧|不是)", message.content):
                    answer = random.choice(["不是", "是"])

                # 「可以、不可以」問答
                elif re.search(r"(可以.*(嗎|吗|吧))|可不可以", message.content):
                    answer = random.choice(["可以", "不可以"])

                # 「會、不會」問答
                elif re.search(r"((會|会).*(嗎|吗|吧))|(會|会)不(會|会)", message.content):
                    answer = random.choice(["會", "不會"])
                
                # 求籤
                elif re.search(r"求.*籤", message.content):
                    omikuji = random.choice(settings['image']['omikuji'])
                    embed = discord.Embed(title="【求籤結果】")
                    embed.set_image(url=f"{omikuji['url']}.png")

                # 機率
                elif re.search(r"率", message.content):
                    percentage = random.randint(0, 100)
                    sentence = re.findall(r".*率", message.content)[0]
                    answer = f"{sentence}是**{percentage}%**"

                # 選擇
                elif re.search(r"(選|选).*(:|：)", message.content):
                    choices = re.split(r"(:|：)", message.content, maxsplit=1)[2]
                    choices = re.findall(r"[\S]+", choices)
                    answer = f"{first_person}幫你選的是**{random.choice(choices)}**"

                # 傳送結果
                if answer or embed:
                    await message.reply(content=answer, embed=embed)

                # 求籤的結果送出後才存進資料庫，存失敗也不會影響回覆
                # 後台頻道的求籤當成測試，不記錄
                if omikuji and message.channel.id == settings['id']['channel']['bot']['chat']:
                    game_db.save_omikuji(message.id, message.author.id, omikuji['name'], int(message.created_at.timestamp()))

            # 私訊
            elif isinstance(message.channel, discord.DMChannel):
                await self.dm(message)
        
        except Exception as e:
            await self.report_error(e)


async def setup(bot: MyBot):
    await bot.add_cog(MessageCog(bot))