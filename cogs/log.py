import discord
from discord.ext import commands
from utils.classes import MyBot, MyCog
import utils.functions as func
import datetime as t


settings = func.read_json("settings")

# bot 不記得的訊息收到更新事件時，最後編輯時間在這段時間內才當作真的被編輯
UNCACHED_EDIT_MAX_AGE = t.timedelta(minutes=5)
# bot 不記得的訊息，記錄編輯時會把內容留下來，最多留幾則
UNCACHED_CONTENT_LIMIT = 200

# 單一檔案的上傳上限：Discord 預設是 20 MB，discord.py 2.7.1 的 filesize_limit 還是舊的 10 MB
DEFAULT_FILE_LIMIT = 20 * 1024 ** 2
# 一則訊息所有檔案加起來的上限：Discord 規定整個請求最多 25 MB，留 1 MB 給其他內容
TOTAL_FILE_LIMIT = 24 * 1024 ** 2


class LogCog(MyCog):
    @property
    def message_log_channel(self):
        return self.guild.get_channel(settings['id']['channel']['log']['message'])
    
    @property
    def member_log_channel(self):
        return self.guild.get_channel(settings['id']['channel']['log']['member'])
    
    @property
    def guild_log_channel(self):
        return self.guild.get_channel(settings['id']['channel']['log']['guild'])

    def __init__(self, bot: MyBot):
        super().__init__(bot)
        # bot 不記得的訊息: 記錄編輯時留下更新後的內容 (訊息ID → 內容)
        # 同一則訊息之後再收到更新事件(例如補上連結預覽)時，用來比對內容有沒有變
        self.uncached_contents: dict[int, str] = {}


    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        try:
            # 只記錄這個伺服器內的訊息(私訊不記錄)
            if payload.guild_id != settings['id']['guild']:
                return

            # 事件本身就附有更新後的訊息, 不用再跟 Discord 抓一次(討論串內的訊息也適用)
            message = payload.message
            member = message.author

            if member.bot:
                return

            after = payload.data['content']

            if payload.cached_message:
                before = payload.cached_message.content
            elif message.id in self.uncached_contents:
                # bot 不記得、但之前記錄過編輯的訊息: 用當時留下來的內容比對
                before = self.uncached_contents[message.id]
            else:
                # bot 不記得的訊息無法比對內容，而釘選、重新產生連結預覽等也會觸發這個事件，
                # 所以用最後編輯時間判斷: 從沒編輯過或很久以前編輯的，就不是這次才被編輯
                edited_at = message.edited_at
                if edited_at is None or discord.utils.utcnow() - edited_at > UNCACHED_EDIT_MAX_AGE:
                    return
                before = '-'

            if before == after:
                return

            # bot 不記得的訊息: 把更新後的內容留下來(要在送出紀錄之前，緊接著進來的更新事件才比對得到)
            if not payload.cached_message:
                self.uncached_contents.pop(message.id, None)
                self.uncached_contents[message.id] = after
                if len(self.uncached_contents) > UNCACHED_CONTENT_LIMIT:
                    # 超過上限時移除最舊的一則
                    del self.uncached_contents[next(iter(self.uncached_contents))]

            # 訊息長度超過1024
            if len(before) > 1024:
                before = before[:1022] + "……"
            if len(after) > 1024:
                after = after[:1022] + "……"

            embed = discord.Embed(title="訊息編輯", description=member.mention, timestamp=t.datetime.now(), color=0xFF8000)
            embed.set_author(name=member, icon_url=member.display_avatar)
            embed.add_field(name="位置", value=message.jump_url, inline=False)
            embed.add_field(name="原始訊息", value=before, inline=False)
            embed.add_field(name="更新訊息", value=after, inline=False)

            await self.message_log_channel.send(embed=embed)

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        try:
            url = f"https://discord.com/channels/{payload.guild_id}/{payload.channel_id}/{payload.message_id}"
            message = payload.cached_message

            embed = discord.Embed(title="訊息刪除", timestamp=t.datetime.now(), color=0xff0000)
            embed.add_field(name="位置", value=url, inline=False)
            files = []
            # 伺服器加成等級高時，單一檔案的上限會更高
            file_limit = max(self.guild.filesize_limit, DEFAULT_FILE_LIMIT)
            remaining_size = max(file_limit, TOTAL_FILE_LIMIT)

            if message:
                # 轉發的訊息本身是空的，轉發的文字、附檔、貼圖都在 message_snapshots 裡
                for part in (message, *message.message_snapshots):
                    is_forwarded = part is not message

                    if part.content or is_forwarded:
                        content = part.content
                        if len(content) > 1024:
                            content = content[:1022] + "……"
                        embed.set_author(name=message.author, icon_url=message.author.display_avatar.url)
                        embed.add_field(name="轉發的訊息" if is_forwarded else "訊息", value=content, inline=False)

                    if part.attachments:
                        embed.add_field(name="附檔", value="", inline=False)
                        for attachment in part.attachments:
                            # 超過上限時整則紀錄會送不出去，所以跳過放不下的檔案
                            if attachment.size > min(file_limit, remaining_size):
                                continue
                            try:
                                files.append(await attachment.to_file())
                                remaining_size -= attachment.size
                            except:
                                continue

                    if part.stickers:
                        embed.add_field(name="貼圖", value="", inline=False)

                embed.description = message.author.mention
                
            else:
                embed.add_field(name="訊息", value="-", inline=False)

            try:
                await self.message_log_channel.send(embed=embed, files=files)
            except discord.HTTPException as e:
                # 檔案還是太大(413)的話，只送出其他內容
                if e.status != 413:
                    raise
                await self.message_log_channel.send(embed=embed)

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        try:
            inviter = invite.inviter
            channel = invite.channel

            if invite.max_age == 0:
                age = "∞"
            else:
                age = t.timedelta(seconds=invite.max_age)

            if invite.max_uses == 0:
                uses = "∞"
            else:
                uses = invite.max_uses

            embed = discord.Embed(title="邀請連結創建",description=inviter.mention, timestamp=t.datetime.now(), color=0xFFDC35)
            embed.set_author(name=inviter, icon_url=inviter.display_avatar)
            embed.add_field(name="頻道", value=channel.mention, inline=True)
            embed.add_field(name="ID", value=invite.id, inline=True)
            embed.add_field(name="有效期限", value=age, inline=True)
            embed.add_field(name="最大使用次數", value=uses, inline=True)

            await self.guild_log_channel.send(embed=embed)
            func.time_print(f"邀請連結創建: {invite.id} | 頻道: {channel.name} | 成員: {inviter.name}")

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before: list[discord.Emoji], after: list[discord.Emoji]):
        try:
            for aft in after:
                if aft not in before:

                    embed = discord.Embed(title="表符新增", description=f"# {aft}", timestamp=t.datetime.now(), color=0x00DB00)
                    embed.add_field(name="名稱", value=aft.name, inline=False)
                    embed.add_field(name="ID", value=aft.id, inline=False)
                    
                    await self.guild_log_channel.send(embed=embed)
                    return func.time_print(f"表符新增: {aft.name}")

            for bef in before:
                if bef not in after:

                    embed = discord.Embed(title="表符刪除", timestamp=t.datetime.now(), color=0x00DB00)
                    embed.add_field(name="名稱", value=bef.name, inline=False)
                    embed.add_field(name="ID", value=bef.id, inline=False)

                    if bef.animated:
                        embed.add_field(name="GIF", value="True", inline=False)
                    else:
                        embed.add_field(name="GIF", value="False", inline=False)

                    await self.guild_log_channel.send(embed=embed)
                    return func.time_print(f"表符刪除: {bef.name}")
                
            for bef, aft in zip(before, after):
                if bef.name != aft.name:

                    embed = discord.Embed(title="表符編輯", description=f"# {aft}", timestamp=t.datetime.now(), color=0x00DB00)
                    embed.add_field(name="原始名稱", value=bef.name, inline=False)
                    embed.add_field(name="更新名稱", value=aft.name, inline=False)

                    await self.guild_log_channel.send(embed=embed)
                    return func.time_print(f"表符編輯: {aft.name}")

        except Exception as e:
            await self.report_error(e)


    def get_related_emoji(self, sticker: discord.GuildSticker):
        """取得貼圖的相關表符: 自訂表符存的是 ID，一般表符存的是名稱(例如 wave)"""
        tags = sticker.emoji
        # 一般表符的名稱也可能全是數字(例如 100)，所以找不到自訂表符時當作名稱
        emoji = self.guild.get_emoji(int(tags)) if tags.isdecimal() else None
        return emoji or (f":{tags}:" if tags.isascii() else tags)


    @commands.Cog.listener()
    async def on_guild_stickers_update(self, guild: discord.Guild, before: list[discord.GuildSticker], after: list[discord.GuildSticker]):
        try:
            for aft in after:
                if aft not in before:

                    embed = discord.Embed(title="貼圖新增", timestamp=t.datetime.now(), color=0x00DB00)
                    embed.add_field(name="名稱", value=aft.name, inline=True)
                    embed.add_field(name="相關表符", value=self.get_related_emoji(aft), inline=True)
                    embed.add_field(name="簡介", value=aft.description, inline=False)

                    await self.guild_log_channel.send(embed=embed, stickers=[aft])
                    return func.time_print(f"貼圖新增: {aft.name}")
            
            for bef in before:
                if bef not in after:

                    embed = discord.Embed(title="貼圖刪除", timestamp=t.datetime.now(), color=0x00DB00)
                    embed.add_field(name="名稱", value=bef.name, inline=True)
                    embed.add_field(name="相關表符", value=self.get_related_emoji(bef), inline=True)
                    embed.add_field(name="簡介", value=bef.description, inline=False)

                    await self.guild_log_channel.send(embed=embed)
                    return func.time_print(f"貼圖刪除: {bef.name}")
                
            embed = discord.Embed(title="貼圖編輯", timestamp=t.datetime.now(), color=0x00DB00)

            for bef, aft in zip(before, after):
                if (bef.name != aft.name) or (bef.emoji != aft.emoji) or (bef.description != aft.description):

                    if bef.name != aft.name:
                        embed.add_field(name="原始名稱", value=bef.name, inline=False)
                        embed.add_field(name="更新名稱", value=aft.name, inline=False)

                    if bef.emoji != aft.emoji:
                        embed.add_field(name="原始相關表符", value=self.get_related_emoji(bef), inline=False)
                        embed.add_field(name="更新相關表符", value=self.get_related_emoji(aft), inline=False)

                    if bef.description != aft.description:
                        embed.add_field(name="原始簡介", value=bef.description, inline=False)
                        embed.add_field(name="更新簡介", value=aft.description, inline=False)

                    await self.guild_log_channel.send(embed=embed, stickers=[aft])
                    return func.time_print(f"貼圖編輯: {aft.name}")

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        try:
            embed = discord.Embed(title="身份組創建", description=role.mention, timestamp=t.datetime.now(), color=0x0000E3)
            embed.add_field(name="身份組名稱", value=role.name, inline=False)
            await self.guild_log_channel.send(embed=embed)
            func.time_print(f"身份組創建: {role.name}")

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        try:
            embed = discord.Embed(title="身份組刪除", description=role.mention, timestamp=t.datetime.now(), color=0x0000E3)
            embed.add_field(name="身份組名稱", value=role.name, inline=False)
            await self.guild_log_channel.send(embed=embed)
            func.time_print(f"身份組刪除: {role.name}")
        
        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        try:
            embeds = []

            if before.nick != after.nick:
                embed1 = discord.Embed(title="伺服器暱稱更新", description=before.mention, timestamp=t.datetime.now(), color=0x5A5AAD)
                embed1.set_author(name=before.name, icon_url=before.display_avatar.url)
                embed1.add_field(name="原始暱稱", value=before.nick, inline=False)
                embed1.add_field(name="更新暱稱", value=after.nick, inline=False)
                embeds.append(embed1)

            if before.roles != after.roles:

                embed2 = discord.Embed(title="身份組更新", description=before.mention, timestamp=t.datetime.now(), color=0x5A5AAD)
                embed2.set_author(name=before.name, icon_url=before.display_avatar.url)

                for after_role in after.roles:
                    if after_role not in before.roles:
                        embed2.add_field(name="新增", value=after_role.mention, inline=False)
                        func.time_print(f"身份組新增: {after_role} | 成員: {before}")

                for before_role in before.roles:
                    if before_role not in after.roles:
                        embed2.add_field(name="移除", value=before_role.mention, inline=False)
                        func.time_print(f"身份組移除: {before_role} | 成員: {before}")

                embeds.append(embed2)

            if before.guild_avatar != after.guild_avatar:
                embed3 = discord.Embed(title="伺服器頭像更新", description=before.mention, timestamp=t.datetime.now(), color=0x5A5AAD)
                embed3.set_author(name=before.name, icon_url=before.display_avatar.url)
                embed3.set_thumbnail(url=after.display_avatar.url)
                embeds.append(embed3)

            if embeds:
                await self.member_log_channel.send(embeds=embeds)

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_user_update(self, before: discord.User, after: discord.User):
        try:
            embeds = []

            if before.name != after.name:
                embed1 = discord.Embed(title="使用者名稱更新", description=before.mention, timestamp=t.datetime.now(), color=0xAE57A4)
                embed1.set_author(name=before.name, icon_url=before.display_avatar.url)
                embed1.add_field(name="原始名稱", value=before.name, inline=False)
                embed1.add_field(name="更新名稱", value=after.name, inline=False)
                embeds.append(embed1)

            if before.global_name != after.global_name:
                embed2 = discord.Embed(title="顯示名稱更新", description=before.mention, timestamp=t.datetime.now(), color=0xAE57A4)
                embed2.set_author(name=before.name, icon_url=before.display_avatar.url)
                embed2.add_field(name="原始名稱", value=before.global_name, inline=False)
                embed2.add_field(name="更新名稱", value=after.global_name, inline=False)
                embeds.append(embed2)

            if before.avatar != after.avatar:
                embed3 = discord.Embed(title="頭像更新", description=before.mention, timestamp=t.datetime.now(), color=0xAE57A4)
                embed3.set_author(name=before.name, icon_url=before.display_avatar.url)
                embed3.set_thumbnail(url=after.display_avatar.url)
                embeds.append(embed3)

            if embeds:
                await self.member_log_channel.send(embeds=embeds)

        except Exception as e:
            await self.report_error(e)


async def setup(bot: MyBot):
    await bot.add_cog(LogCog(bot))