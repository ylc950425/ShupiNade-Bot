import discord
from discord.ext import tasks
from utils.classes import MyBot, MyCog
import utils.functions as func
import asyncio
import datetime as t
import random


settings = func.read_json("settings")

first_person = settings['functions']['first_person']

guild = settings['guild']

# 掛機用的語音頻道，沒有設定就不加入
VOICE_CHANNEL_ID = settings['id']['channel']['bot'].get('voice')


class TaskCog(MyCog):
    def __init__(self, bot: MyBot):
        super().__init__(bot)
        # 目前的語音連線
        self.voice_client: discord.VoiceClient | None = None
        # 加入語音頻道失敗時只回報第一次，成功加入後才會再回報，避免每分鐘都送一次
        self.voice_error_reported = False

    @property
    def lobby_channel(self):
        return self.guild.get_channel(settings['id']['channel']['chat']['lobby'])
    
    async def cog_load(self):
        self.random_song.start()
        if VOICE_CHANNEL_ID:
            self.stay_in_voice.start()
        if guild['kanade']:
            self.monday_guild.start()
            self.monday.start()

    async def cog_unload(self):
        self.random_song.cancel()
        self.stay_in_voice.cancel()
        if guild['kanade']:
            self.monday_guild.cancel()
            self.monday.cancel()


    # 長駐語音頻道：bot 上線時加入，之後每分鐘檢查，不在裡面就重新加入
    @tasks.loop(minutes=1)
    async def stay_in_voice(self):
        try:
            me = self.guild and self.guild.me
            # 重新連線到 Discord 的途中，還沒收到伺服器的資料
            if not me:
                return

            channel = self.guild.get_channel(VOICE_CHANNEL_ID)
            if channel is None:
                raise ValueError(f"找不到掛機用的語音頻道: {VOICE_CHANNEL_ID}")

            current = self.guild.voice_client
            if current and current.is_connected() and me.voice and me.voice.channel == channel:
                self.voice_client = current
                # discord.py 也可能在背景加入成功，不會經過下面的加入步驟
                self.voice_error_reported = False
                return

            # 重新登入 Discord 後，discord.py 會忘記原本的語音連線(guild.voice_client 變成 None)，但那條連線還沒關
            # 不先關掉的話，它結束時會讓 bot 退出語音頻道，把新的連線一起踢掉
            forgotten = self.voice_client if self.voice_client and self.voice_client.is_connected() else None
            for voice_client in {current, forgotten} - {None}:
                await voice_client.disconnect(force=True)
            # discord.py 等待語音斷線時會擋掉取消的訊號，這時重新載入模組的話要自己停下來，不然舊的檢查會一直執行，和新的互相踢
            if asyncio.current_task().cancelling():
                raise asyncio.CancelledError

            # reconnect=False: 斷線時不讓 discord.py 自己重連，統一由這裡重新加入，兩邊才不會互相干擾
            self.voice_client = await channel.connect(reconnect=False, self_deaf=True)
            self.voice_error_reported = False
            func.time_print(f"語音頻道: 已加入 {channel.name}")

        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            # 不是真的被取消：加入的途中換了語音伺服器，discord.py 會取消這次加入，自己在背景重新加入
            # 這裡不擋下來的話，每分鐘的檢查會整個停掉
            func.time_print("語音頻道: 加入途中換了語音伺服器，1 分鐘後再檢查")

        except Exception as e:
            # 加入逾時也會等待語音斷線，和上面一樣要自己停下來
            if asyncio.current_task().cancelling():
                raise asyncio.CancelledError
            if self.voice_error_reported:
                func.time_print(f"語音頻道: 加入失敗 ({type(e).__name__})，1 分鐘後重試")
            else:
                self.voice_error_reported = True
                await self.report_error(e)

    @stay_in_voice.before_loop
    async def before_stay_in_voice(self):
        await self.bot.wait_until_ready()


    # 每日隨機推薦歌曲
    @tasks.loop(time=t.time(hour=8, minute=0, tzinfo=t.timezone(t.timedelta(hours=8))))
    async def random_song(self):
        try:
            song_list = func.read_json('youtube_data')['views_check']
            song = random.choice(song_list)
            # 跳過LIVE
            while song['id'] in {"mt8AyISL9Ig", "zZ2Ce3eDamU"}:
                song = random.choice(song_list)

            await self.lobby_channel.send(content=f"## 每日隨機{first_person}歌曲推薦：[{song['name']}](https://youtu.be/{song['id']})")
            
            
        except Exception as e:
            await self.report_error(e)


    # 星期一將伺服器改名
    @tasks.loop(time=t.time(hour=0, minute=0, tzinfo=t.timezone(t.timedelta(hours=8))))
    async def monday_guild(self):
        try:
            now_time = t.datetime.now(tz=t.timezone(t.timedelta(hours=8)))

            if now_time.isoweekday() == 1:
                await self.guild.edit(name="奏的月曜工坊")

            elif now_time.isoweekday() == 2:
                await self.guild.edit(name="奏的樂音工坊")

        except Exception as e:
            await self.report_error(e)


    # 星期一嘲諷
    @tasks.loop(time=t.time(hour=23, minute=30, tzinfo=t.timezone(t.timedelta(hours=8))))
    async def monday(self):
        try:
            now_time = t.datetime.now(tz=t.timezone(t.timedelta(hours=8)))

            if now_time.isoweekday() == 7:
                
                sticker = await self.guild.fetch_sticker(1363951780332961933)
                await self.lobby_channel.send(stickers=[sticker])
                await self.lobby_channel.send(content="<:6_knd_monday2:1317852457619034173>")

        except Exception as e:
            await self.report_error(e)


async def setup(bot: MyBot):
    await bot.add_cog(TaskCog(bot))