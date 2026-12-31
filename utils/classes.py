import discord
from discord.ext import commands
import utils.functions as func
import os
from pathlib import Path
import aiohttp
import sys
import asyncio


settings = func.read_json("settings")


# 給按鈕、表單回報錯誤用的 bot 參照，MyBot 建立時會設定
_bot: "MyBot | None" = None
# 保留背景工作的參照，避免錯誤訊息還沒送完工作就被回收
_background_tasks: set[asyncio.Task] = set()


def get_method_path(frame):
    """取得呼叫 report_error 的函式位置，例如 youtube.YoutubeCog.streams_check"""
    code = frame.f_code
    path = Path(code.co_filename)
    return f"{path.stem}.{code.co_qualname}"


def print_error(method_path: str, error: BaseException | str):
    """在終端機印出含檔名、行號的錯誤訊息，並回傳這段訊息"""
    error_text = func.format_error(error)
    func.time_print(f"Error: {method_path}\n{error_text}")
    return error_text


async def send_error_to_panel(bot: "MyBot | None", method_path: str, error_text: str):
    """將錯誤訊息送到後台頻道，送不出去時只印在終端機，不會再丟出例外"""
    try:
        # Discord 單則訊息上限為 2000 字，太長時保留開頭(出錯的那一行)和結尾(錯誤內容)
        if len(error_text) > 1800:
            error_text = f"{error_text[:600]}\n…… (中間省略) ……\n{error_text[-1200:]}"
        error_text = error_text.replace("```", "'''")

        channel = bot.get_channel(settings['id']['channel']['bot']['panel'])
        await channel.send(f"Error: {method_path}\n```\n{error_text}\n```")

    except Exception as e:
        func.time_print(f"Error: 無法將錯誤訊息送到後台頻道\n{func.format_error(e)}")


def report_error_in_background(method_path: str, error: BaseException | str):
    """給按鈕、表單用: 印出錯誤後，用背景工作將錯誤訊息送到後台頻道"""
    error_text = print_error(method_path, error)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # 沒有執行中的 event loop 時無法送出，只保留終端機的紀錄
        return

    task = loop.create_task(send_error_to_panel(_bot, method_path, error_text))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


class MyBot(commands.Bot):
    @property
    def guild(self):
        return self.get_guild(settings['id']['guild'])

    def __init__(self):
        # enable_debug_events: 讓伺服器紀錄(cogs/archive.py)收得到 Discord 的原始資料
        super().__init__(command_prefix="!", intents=discord.Intents.all(), enable_debug_events=True)
        self.session: aiohttp.ClientSession | None = None

        # 讓按鈕、表單回報錯誤時找得到 bot
        global _bot
        _bot = self
    
    async def load_extensions(self):
        for filename in os.listdir("./cogs"):
            try:
                if filename.endswith(".py"):
                    await self.load_extension(f"cogs.{filename[:-3]}")
                    func.time_print(f"Load {filename}")

            except Exception as e:
                func.time_print(f"Load {filename} failed")
                print(e)
    
    async def setup_hook(self):
        # 初始化 session
        self.session = aiohttp.ClientSession()
        # 載入所有Cog
        await self.load_extensions()
        # 載入斜線指令
        slash = await self.tree.sync()
        func.time_print(f"Load slash commands: {slash}")

    async def close(self):
        # 關閉 aiohttp.ClientSession
        if self.session:
            await self.session.close()
        return await super().close()
        

class MyCog(commands.Cog):
    @property
    def guild(self):
        return self.bot.guild
    
    @property
    def panel_channel(self):
        return self.guild.get_channel(settings['id']['channel']['bot']['panel'])
    
    def __init__(self, bot: MyBot):
        self.bot = bot

    async def report_error(self, exception_message: BaseException | str):
        method_path = get_method_path(sys._getframe(1))
        error_text = print_error(method_path, exception_message)
        await send_error_to_panel(self.bot, method_path, error_text)


class MyView(discord.ui.View):
    def __init__(self, *, timeout = 180, user_id: int):
        super().__init__(timeout=timeout)
        self.user_id = user_id

    # 不讓指令使用者以外的人使用按鈕
    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.user_id:
            return True
        else:
            await interaction.response.send_message(content="你不是此指令的使用者，無法使用按鈕", ephemeral=True)
            return False

    def report_error(self, exception_message: BaseException | str):
        report_error_in_background(get_method_path(sys._getframe(1)), exception_message)


class MyModal(discord.ui.Modal):
    def report_error(self, exception_message: BaseException | str):
        report_error_in_background(get_method_path(sys._getframe(1)), exception_message)