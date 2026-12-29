import discord
from discord.ext import commands
from define.classes import MyBot, MyCog
import define.functions as func
import datetime as t


settings = func.read_json("settings")

rule_channel_id: int = settings['id']['channel']['rule']
welcome_message: str = settings['welcome_message']

member_counter_enable: bool = settings['functions']['member_counter']['enable']
member_counter_str: str = settings['functions']['member_counter']['name']


class JoinCog(MyCog):

    async def count(self):
        try:
            name = member_counter_str.format(member_count=self.guild.member_count)
            await self.guild.get_channel(settings['id']['channel']['member_count']).edit(name=name)
        except Exception as e:
            await self.report_error(e)

    async def welcome(self, member: discord.Member):
        try:
            message = welcome_message.format(member=member.mention, guild=member.guild.name, rule_channel=f"<#{rule_channel_id}>")
            await self.guild.get_channel(settings['id']['channel']['welcome']).send(content=message)
            func.time_print(f"成員加入伺服器: {member.name} | 伺服器人數: {self.guild.member_count}")
        except Exception as e:
            await self.report_error(e)

    async def leave(self, member: discord.Member):
        try:
            embed = discord.Embed(title="成員退出", description=f"{member.mention}離開伺服器", timestamp=t.datetime.now(), color=0x71e5ff)
            embed.set_author(name=member, icon_url=member.display_avatar)

            if member.joined_at:
                utc_time = member.joined_at
                time_stamp = f"<t:{int(utc_time.timestamp())}:F>（<t:{int(utc_time.timestamp())}:R>）"
                embed.add_field(name="加入時間", value=time_stamp, inline=False)

            sentence = ""
            for role in member.roles:
                if role.name == "@everyone":
                    continue
                sentence += f"{role.mention}\n"
            embed.add_field(name="身份組", value=sentence, inline=False)
            
            await self.guild.get_channel(settings['id']['channel']['log']['guild']).send(embed=embed)
            func.time_print(f"成員退出伺服器: {member.name} | 伺服器人數: {self.guild.member_count}")

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        try:
            # 忽略測試帳號: YLC(偽物)
            if member.id == 1262974538522824714:
                return
            
            # 先送歡迎訊息再改計數頻道名稱, 頻道改名被 Discord 限制次數時才不會卡住訊息
            await self.welcome(member)

            if member_counter_enable:
                await self.count()

        except Exception as e:
            await self.report_error(e)


    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        try:
            # 忽略測試帳號: YLC(偽物)
            if member.id == 1262974538522824714:
                return
            
            # 先送退出紀錄再改計數頻道名稱, 理由同上
            await self.leave(member)

            if member_counter_enable:
                await self.count()

        except Exception as e:
            await self.report_error(e)


async def setup(bot: MyBot):
    await bot.add_cog(JoinCog(bot))