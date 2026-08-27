import discord
from discord import Interaction, ui
from discord.ext import tasks
from Define.Classes import MyBot, MyCog, MyView, MyModal
from Define.CommandsGroup import YoutubeCommandsGroup
import Define.Functions as func
import datetime as t
import pytchat
from pytchat import LiveChatAsync
import asyncio
import re
import os
from typing import Literal
import hashlib
from dotenv import load_dotenv
import os
import httpx


class PytchatClient(httpx.AsyncClient):
    """pytchat 0.5.5 相容 httpx >= 0.20
    _startlisten() 會先用 client 發請求, httpx 把 state 設成 OPENED,
    接著 _listen() 對同一個 client 做 async with 就會 RuntimeError。
    這裡把 state 重設回 UNOPENED 讓檢查通過, __aexit__ 維持原本的關閉行為。
    """
    async def __aenter__(self):
        self._state = httpx._client.ClientState.UNOPENED
        return await super().__aenter__()


load_dotenv()
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")


settings = func.read_json("settings")
youtube_data = func.read_json("youtube_data")

youtube_data_dirty = False


PLAYLIST_ID = youtube_data['playlist_id']
CHANNEL_ID = youtube_data['channel_id']


channel_ids = {
    # 測試
    # "UC97104KkGIEPvOYABW-3I0Q", # test_YLC
    # "UCkr7uCq7BZO2perY5PqX3lw", # test_olea

    # hololive
    "UCp6993wxpyDPHUpavwDFqgg", # ときのそら
    "UCDqI2jOz0weumE8s7paEk6g", # ロボ子さん
    "UC5CwaMl1eIgY8h02uZw7u8A", # 星街すいせい
    "UC-hM6YJuNYVAmUWxeIr9FeA", # さくらみこ
    "UC0TXe_LYZ4scaW2XMyi5_kw", # AZKi
    "UC1CfXB_kRs3C-zaeTG3oGyg", # 赤井はあと
    "UCD8HOxPs4Xvsm8H0ZxXGiBw", # 夜空メル
    "UCdn5BQ06XqgXoAxIhbqw5Rg", # 白上フブキ
    "UCFTLzh12_nrtzqBPsTCqenA", # アキ・ローゼンタール
    "UCQ0UDLQCjY0rmuxCDE38FGg", # 夏色まつり
    "UC1opHUrw8rvnsadT-iGp7Cg", # 湊あくあ
    "UC1suqwovbL1kzsoaZgFZLKg", # 癒月ちょこ
    "UC7fk0CB07ly8oSl0aqKkqFg", # 百鬼あやめ
    "UCvzGlP9oQwU--Y0r9id_jnA", # 大空スバル
    "UCXTpFs_3PqI41qX2d9tL2Rw", # 紫咲シオン
    "UChAnqc_AY5_I3Px5dig3X1Q", # 戌神ころね
    "UCp-5t9SrOQwXMU7iIjQfARg", # 大神ミオ
    "UCvaTdHTWBGv3MKj3KVqJVCw", # 猫又おかゆ
    "UC1DCedRgGHBdm81E1llLhOQ", # 兎田ぺこら
    "UCCzUftO8KOVkV4wQG1vkUvg", # 宝鐘マリン
    "UCdyqAaZDKHXg4Ahi7VENThQ", # 白銀ノエル
    "UCvInZx9h3jC2JzsIzoOebWg", # 不知火フレア
    "UCl_gCybOJRIgOXw6Qb4qJzQ", # 潤羽るしあ
    "UC1uv2Oq6kNxgATlCiez59hw", # 常闇トワ
    "UCa9Y57gfeY0Zro_noHRVrnw", # 姫森ルーナ
    "UCqm3BQLlJfvkTsX_hvm0UmA", # 角巻わため
    "UCZlDXzGoo7d44bwdNObFacg", # 天音かなた
    "UCS9uQI-jC3DE0L4IpXyvr6w", # 桐生ココ
    "UCAWSyEs_Io8MtpY3m-zqILA", # 桃鈴ねね
    "UCFKOVgVbGmX65RxO3EtH3iw", # 雪花ラミィ
    "UCK9V2B22uJYu3N7eR_BT9QA", # 尾丸ポルカ
    "UCUKD-uaobj9jiqB-VXt71mA", # 獅白ぼたん
    "UCgZuwn-O7Szh9cAgHqJ6vjw", # 魔乃アロエ
    "UC6eWCld0KwmyHFbAqK3V-Rw", # 博衣こより
    "UCENwRMx5Yh42zWpzURebzTw", # ラプラス・ダークネス
    "UCIBY1ollUsauvVi4hW4cumw", # 沙花叉クロヱ
    "UCs9_O1tRPMQTHQ-N_L6FU2g", # 鷹嶺ルイ
    "UC_vMYWcDjmfdpH6r4TTn1MQ", # 風真いろは
    "UCHsx4Hqa-1ORjQTh9TYDhww", # Takanashi Kiara
    "UCL_qhgtOy0dy1Agp8vkySQg", # Mori Calliope
    "UCMwGHR0BTZuLsmjY_NT5Pwg", # Ninomae Ina'nis
    "UCoSrY_IQQVpmIRZ9Xf-y93g", # Gawr Gura
    "UCyl1z3jo3XHR1riLFKG5UAg", # Watson Amelia
    "UC8rcEBzJSleTkf_-agPM20g", # IRyS
    "UC3n5uGu18FoCy23ggWWp8tA", # Nanashi Mumei
    "UCgmPnx-EEeOrZSg5Tiw7ZRQ", # Hakos Baelz
    "UCmbs8T6MWqUHP1tIQvSgKrg", # Ouro Kronii
    "UCO_aKKYxn4tvrqPjcTzZ6EQ", # Ceres Fauna
    "UCsUj0dszADCGbF3gNrQEuSQ", # Tsukumo Sana
    "UC9p_lqQ0FEDz327Vgf5JwqA", # Koseki Bijou
    "UCgnfPPb9JI3e9A4cXHnWbyg", # Shiori Novella
    "UC_sFNM0z0MWm9A6WlKPuMMg", # Nerissa Ravencroft
    "UCt9H_RpQzhxzlyBxFqrdHqA", # FUWAMOCO
    "UCDHABijvPBnJm7F-KlNME3w", # Gigi Murin
    "UCl69AEx4MdqMZH7Jtsm7Tig", # Raora Panthera
    "UCvN5h1ShZtc7nly3pezRayg", # Cecilia Immergreen
    "UCW5uhrG1eCBYditmhL0Ykjw", # Elizabeth Rose Bloodflame
    "UCAoy6rzhSf4ydcYjJw3WoVg", # Airani Iofifteen
    "UCOyYb1c43VlX9rc_lT6NKQw", # Ayunda Risu
    "UCP0BspO_AMEe3aQqqpo89Dg", # Moona Hoshinova
    "UC727SQYUvx5pDDGQpTICNWg", # Anya Melfissa
    "UChgTyjG-pdNvxxhdsXfHQ5Q", # Pavolia Reine
    "UCYz_5n-uDuChHtLo7My1HnQ", # Kureiji Ollie
    "UCjLEmnpCNeisMxy134KPwWw", # Kobo Kanaeru
    "UCTvHWSfBZgtxE4sILOaurIQ", # Vestia Zeta
    "UCZLZ8Jjx_RN2CXloOmgTHVg", # Kaela Kovalskia
    "UC1iA6_NT4mtAcIII6ygrvCw", # 轟はじめ
    "UCdXAk5MpyLD8594lm_OvtGQ", # 儒烏風亭らでん
    "UCMGfV7TVTmHhEErVJg1oHBQ", # 火威青
    "UCtyWhCj3AqKh2dXctLkDtng", # 一条莉々華
    "UCWQtYtq9EOB4-I5P-3fh8lA", # 音乃瀬奏
    "UC9LSiN9hXI55svYEBrrK-tw", # 響咲リオナ
    "UCGzTVXqMQHa4AgJVJIVvtDQ", # 綺々羅々ヴィヴィ
    "UCjk2nKmHzgH5Xy-C5qYRd5A", # 水宮枢
    "UCKMWFR6lAstLa7Vbf5dH7ig", # 輪堂千速
    "UCuI_opAVX6qbxZY-a-AxFuQ", # 虎金妃笑虎

    # 個人勢
    "UCt30jJgChL8qeT9VPadidSw", # しぐれうい

    # にじさんじ
    "UCYKP16oMX9KKPbrNgo_Kgag", # える
    "UC6oDys1BGgBsIC3WhG1BovQ", # 静凛
    "UCeK9HFcRZoTrvqcUCtccMoQ", # 渋谷ハジメ
    "UCD-miitqNY3nyukJ4Fnf4_A", # 月ノ美兎
    "UCsg-YqdqQ-KFF0LNk23BY4A", # 樋口楓
    "UCvmppcdYf4HOv-tFQhHHJMA", # モイラ
    "UC_GCs6GARLxEHxy1w40d6VQ", # 家長むぎ
    "UCmUjjW5zF1MMOhYUwwwQv9Q", # 宇志海いちご
    "UCUzJ90o1EjqUbk2pBAy0_aw", # ギルザレンⅢ世
    "UCv1fFr156jc65EMiLbaLImw", # 剣持刀也
    "UCXU7YYxy_iQd3ulXyO-zC2w", # 伏見ガク
    "UCBiqkFJljoxAj10SoP2w2Cg", # 文野環
    "UCt0clH12Xk1-Ej5PXKGfdPA", # 物述有栖
    "UCtpB6Bvhs1Um93ziEDACQ8g", # 森中花咲
    "UC48jH1ul-6HOrcSSfoR02fQ", # 夕陽リリ
    "UCBi8YaVyZpiKWN3_Z0dCTfQ", # 赤羽葉子
    "UCspv01oxUFf_MTSipURRhkA", # 叶
    "UC3lNFeJiTq6L3UWoz4g1e-A", # 卯月コウ
    "UC1zFJrfEKvCixhsjNSb1toQ", # シスター・クレア
    "UCryOPk2GZ1meIDt53tL30Tw", # 鈴木勝
    "UC53UDnhAAYwvNO7j_2Ju1cQ", # ドーラ
    "UCRV9d6YCYIMUszK-83TwxVA", # 轟京子
    "UCsFn_ueskBkMCEyzCEqAOvg", # 花畑チャイカ
    "UCKMYISTJAQ8xTplUPHiABlA", # 社築
    "UCt5-0i4AVHXaWJrL8Wql3mw", # 緑仙
    "UCtAvQ5U0aXyKwm2i4GqFgJg", # 春崎エアル
    "UCoztvTULBYd3WmStqYeoHcA", # 笹木咲
    "UC0g1AE0DOjBYnLhkgoRWN1w", # 本間ひまわり
    "UCSFCh5NL4qXrAy9u-u2lX3g", # 葛葉
    "UC_4tXjqecqox5Uc05ncxpxg", # 椎名唯華
    "UC9EjSJ8pvxtvPdxLOElv73w", # 魔界ノりりむ
    "UCiSRx1a2k-0tOg-fs6gAolQ", # 飛鳥ひな
    "UCRWOdwLRsenx2jLaiCAIU4A", # 雨森小夜
    "UCWz0CSYCxf4MhRKPDm220AQ", # 神田笑一
    "UCV5ZZlLjk5MKGg3L0n0vbzw", # 鷹宮リオン
    "UCJubINhCcFXlsBwnHp0wl_g", # 舞元啓介
    "UCfQVs_KuXeNAlGa3fb8rlnQ", # 桜凛月
    "UChUJbHiTVeGrSkTdBzVfNCQ", # ジョー・力一
    "UCjlmCrq4TP1I4xguOtJ-31w", # でびでび・でびる
    "UCo7TRj3cS-f_1D9ZDmuTsjw", # 町田ちま
    "UCPvGypSgfDkVe7JG2KygK7A", # 竜胆尊
    "UCmeyo5pRj_6PXG-CsGUuWWg", # 黒井しば
    "UCbc8fwhdUNlqi-J99ISYu4A", # ベルモンド・バンデラス
    "UCvzVB-EYuHFXHZrObB8a_Og", # 矢車りね
    "UCTIE7LM5X15NVugV7Krp9Hw", # 夢追翔
    "UCCVwhI5trmaSxfcze_Ovzfw", # 夢月ロア
    "UCufQu4q65z63IgE4cfKs1BQ", # 語部紡
    "UCHVXbQzkl3rDfsXWo8xi2qw", # アンジュ・カトリーナ
    "UCXRlIK3Cw_TJIQC5kSJJQMg", # 戌亥とこ
    "UCZ1xuCK1kNmn5RzPYIZop3w", # リゼ・ヘルエスタ
    "UC0WwEfE-jOM2rzjpdfhTzZA", # 愛園愛美
    "UCNW1Ex0r6HsWRD4LCtPwvoQ", # 三枝明那
    "UC_a1ZYZ8ZTXpjg9xUY9sj8w", # 鈴原るる
    "UCHX7YpFG8rVwhsHCx34xt7w", # 雪城眞尋
    "UCIytNcoz4pWzXfLda0DoULQ", # エクス・アルビオ
    "UCtnO2N4kPTXmyvedjGWdx3Q", # レヴィ・エリファ
    "UCUc8GZfFxtmk7ZwSO7ccQ0g", # ニュイ・ソシエール
    "UCfipDDn7wY-C-SoUChgxCQQ", # 葉山舞鈴
    "UCmovZ2th3Sqpd00F5RdeigQ", # 加賀美ハヤト
    "UCGYAYLDE7TZiiC8U6teciDQ", # 葉加瀬冬雪
    "UCL34fAoFim9oHLbVzMKFavQ", # 夜見れな
    "UCdpUojq0KWZCN9bxXnZwz5w", # アルス・アルマル
    "UCkIimWZ9gBJRamKF0rmPU8w", # 天宮こころ
    "UCpNH2Zk2gw3JBjWAKSyZcQQ", # エリー・コニファー
    "UCIG9rDtgR45VCZmYnd-4DUw", # ラトナ・プティ
    "UCpJtk0myFr5WnyfsmnInP-w", # ハナ マキア
    "UCHBhnG2G-qN0JrrWmMO2FTA", # シェリン・バーガンディ
    "UC8C1LLhBhf_E2IBPLSDJXlQ", # 健屋花那
    "UC2OacIzd2UxGHRGhdHl1Rhw", # 早瀬走
    "UCwrjITPwG4q71HzihV2C7Nw", # フミ
    "UC9V3Y3_uzU5e-usObb6IE1w", # 星川サラ
    "UCllKI7VjyANuS1RXatizfLQ", # 山神カルタ
    "UCl1oLKcAq93p-pwKfDGhiYQ", # えま★おうがすと
    "UCerkculBD7YLc_vOGrF7tKg", # 魔使マオ
    "UCb6ObE-XGCctO3WrjRZC-cw", # ルイス・キャミー
    "UCuvk5PilcvDECU7dDZhQiEw", # 白雪巴
    "UC6wvdADTJ88OfIbJYIpAaDA", # 不破湊
    "UC8Snw5i4eOJXEQqURAK17hQ", # ライ ガリレイ
    "UCRcLAVTbmx2-iNcXSsupdNA", # 来栖夏芽
    "UCS-XXTgVkotkbkDnGEprXpg", # ましろ爻
    "UCpRXCTyNNa-MnjhK6gisnRw", # ガオン
    "UCUtKkGKef8BYMs3h-3zQm9A", # ミン スゥーハ
    "UCmZ1Rbthn-6Jm_qOGjYsh5A", # イブラヒム
    "UCuep1JCrMvSxOGgGhBfJuYw", # フレン・E・ルスタリオ
    "UCyRkQSuhJILuGOuXk10voPg", # ライラ アルストロエメリア
    "UCo2N7C-Z91waaR6lF3LL_jw", # 甲斐田晴
    "UCGw7lrT-rVZCWHfdG9Frcgg", # 弦月藤士郎
    "UCXW4MqCQn-jCaxlX-nn-BYg", # 長尾景
    "UC5ek2GWKvUKFgnKSHuuCFrw", # ソ ナギ
    "UC_82HBGtvwN1hcGeOGHzUBQ", # 空星きらめ
    "UCRqBKoKuX30ruKAq05pCeRQ", # 北小路ヒスイ
    "UCL_O_HXgLJx3Auteer0n0pA", # 周央サンゴ
    "UCebT4Aq-3XWb5je1S1FvR_A", # 東堂コハク
    "UCkngxfPbmGyGl_RIq4FA3MQ", # 西園チグサ
    "UC7hffDQLKIEG-_zoAQkMIvg", # 明楽レイ
    "UCClwIqTUn5LDpFucHyaAhHg", # イ ロハ
    "UCjFu-9GHnabzSFRAYm1B9Dw", # エトナ クリムソン
    "UCnzZmBOSrQf2wDBbnsDajVw", # オ ジユ
    "UCCHH0nWYXFZmtDS_4tvMxHQ", # ヤン ナリ
    "UClS6k3w1sPwlVFqK3-yID5A", # リュ ハリ
    "UCMzVa7B8UEdrvUGsPmSgyjA", # デレム カド
    "UCijNnZ-6m8g85UGaRAWuw7g", # ナギサ アルシニア
    "UCeGendL8CO5RkffB6IFwHow", # セフィナ
    "UCqjTqdVlvIipZXIKeCkHKUA", # オリバー・エバンス
    "UCRm6lqtdxs_Qo6HeL-SRQ-w", # レイン・パターソン
    "UC-6rZgmxZSIbq786j3RD5ow", # レオス・ヴィンセント
    "UCgmFrRcyH7d1zR9sIVQhFow", # ローレン・イロアス
    "UCX88Pe54pxbJDSGIyGrzNdg", # ナ セラ
    "UCrhhJPNsOqzNIkUfTABoSpg", # ハ ユン
    "UCAQDFeCTVdx90GtwohwjHzQ", # 天ヶ瀬むゆ
    "UCtHY-tP0dyykhTRMmnfPs_g", # 海妹四葉
    "UCe22Bcwd_GCpTjLxn83zl7A", # 先斗寧
    "UCgIfLpQvelloDi8I0Ycbwpg", # 壱百満天原サロメ
    "UCcDDxnoQcezyTUzHg5uHaKg", # 四季凪アキラ
    "UC5dJFf4m-mEcoyJRfhBljoA", # セラフ・ダズルガーデン
    "UCC7rRD6P7RQcx0hKv9RQP4w", # 風楽奏斗
    "UC4l9gz3q65lTBFfFtW5LLeA", # 渡会雲雀
    "UCu-rV2gPtJ-CsGxe71z_BrQ", # 五十嵐梨花
    "UCtLfA_qUqCJtjXJM2ZR_keg", # 石神のぞみ
    "UClrQ7xhRBxS_v_-WuudGKmA", # 鏑木ろこ
    "UCiA-trSZfB0i92V_-dyDqBw", # 倉持めると
    "UCUP8TmlO7NNra88AMqGU_vQ", # 小清水透
    "UCWRPqA0ehhWV4Hnp27PJCkQ", # 獅子堂あかり
    "UCivwPlOp0ojnMPZj5pNOPPA", # ソフィア・ヴァレンタイン
    "UC1vawzfbCnRpHT9SJ5pHlHw", # 赤城ウェン
    "UCambvP8yxNDot4FzQc9cgiw", # 宇佐美リト
    "UCy8P3o5XlMpJGQY4WugzdNA", # 佐伯イッテツ
    "UCqXxS-9x9Ha_UiH6hG4kh5Q", # 緋八マナ
    "UCz89MGFBrAqwJ5xMr5weSuA", # 伊波ライ
    "UC6WFKwYptsxVue56Lx218vg", # 小柳ロウ
    "UCgZ0pH7j6c9z-pkOG3PYw1Q", # 星導ショウ
    "UChdY64fJb14Nfnbs8EGdQig", # 叢雲カゲツ
    "UC7_MFM9b8hp5kuTSpa8WyOQ", # 栞葉るり
    "UCnbJ8LTbHrsRgqkxwJXCU8w", # 立伝都々
    "UCFtyinR2ZdvKK_Xgy07qXUg", # ミラン・ケストレル
    "UC8SJPcLpIM3x8RdBJFfiluw", # 魁星
    "UCcx3crxPFi006DUhb_YU-tw", # 北見遊征
    "UCyXBNgCulibV9pRm3ZKpmoQ", # 榊ネス
    "UCiJ_Um3KbfF19NzkDYLzZVQ", # 綺沙良
    "UCyJOgJhgfoVRpFjsBCUmuvg", # 梢桃音
    "UCzsCWYuvPUky3-DKzphYbEw", # 司賀りこ
    "UCkhViRjLUKgIcVpar9JiNrw", # 珠乃井ナナ
    "UCzNXpqpdvlibmNc1JpM1o4g", # ルンルン
    "UCw-kTlPnZYSHhlGMFJ17Znw", # 雲母たまこ
    "UC0xry7czPasj1wPxR8L0MZg", # 早乙女ベリー
    "UCkQ8i_cz0prqdo9jj__L93Q", # 酒寄颯馬
    "UCpjypWF_wNRs9_TrjjWngpQ", # 渚トラウト
    "UCtC3B1n4XMiJmrDtu1Ni5qw", # 七瀬すず菜
    "UCiBBDZ-ndtBgE4xKbswlgXQ", # 五木左京
    "UCcyiT8QT7fo7LrxXe1oxOoA", # 一橋綾人
    "UCIq2HwA2iBOso7ar4VuU-TA", # 蝸堂みかる
    "UCrRdBPzK4sj-MMvYOhHRvHg", # 十河ののは
    "UCaAu0DXNSPXCZPg6iHVwRVw", # 猫屋敷美紅
    "UCBjcx01rZwPDuUPzWLTsZVA", # 夜牛詩乃
    "UCo96eJdTpPOrxHFztYajbtg", # 篠宮ゆの
    "UCHVSA2OScyef9W7OwPGgJ9w", # 城瀬いすみ
    "UCcYrL_GQe8X8K2ARhw_Syww", # 皇れお
    "UCcswLVd6KGBf5mIdzeO83bA", # 花籠つばさ
    "UCam_xf14FPFsRshFTj4wkHw", # 白砂あやね
    "UCGLS7BOgNa6c03r7VYacblw", # 水面まどか
    "UCFimqykDM5g9a5KxlW_e7ZQ", # 男虎
    "UCzcuYIyP-1YcXC96t9J5yWQ", # 九里詠太
    "UCGGIGlgxXoVu1ZzbQ2XBxqQ", # 小々波いるか
    "UC5Qv2tPOI38OcnqOdUKkn7Q", # 千凛あゆむ
    "UC9HYkiQZ1_b3J_F8gc12eaA", # 塚原大地
    "UCwjlRIySBvZ-kLV5bfjya4A", # 御子神琴音
    "UC_4QF0dL-9XI9VajsNkMtmQ", # Rei7
    "UCsxs_R8xnsQN4t-F_3qQ8PQ", # レヨン
    "UCIxiVz8JLYTMXexmLh92S6A", # ぷりん・らら・もーど
    "UCa1HO5wU6csVDePt9EPYqmA", # ぽめろ・ぱんち

    # ミリプロ
    "UCbntVBSebvO5zT3cQYIxbWQ", # 甘狼このみ
    "UCqe0-vqZwAvZUb22wCMu1fA", # 音ノ乃のの
    "UC5SSy3julTJHzmExQJjLUkw", # あくび・でもんすぺーど
    "UCH-SLA_jpPhM2lzdZjZDxjQ", # 音ノ瀬らこ
    "UCjKPgy9YPt16z8AFMi-TLeA", # ゆらぎゆら
    "UC_upTZ0otpptV5KARBsnIPg", # 小廻こま
    "UCekc8SI533NI675r9aCBRcQ", # 眠雲ツクリ
    "UCtQwleVyBMjBGNuUQ7a-KYg", # 雨夜リズ
    "UCj63OWl-HQ-I6ORzUWF1EDg", # 虹深°ぬふ
    "UCqfXdQpIDb6nuTU_ZXd1NnA", # 夕霧レイ
    "UCShXNLMXCfstmWKH_q86B8w" # 鹿乃まほろ
}


def get_thumbnail_url(video_data: dict):#
    if "maxres" in video_data['snippet']['thumbnails']:
        return video_data['snippet']['thumbnails']['maxres']['url']

    elif "standard" in video_data['snippet']['thumbnails']:
        return video_data['snippet']['thumbnails']['standard']['url']

    elif "high" in video_data['snippet']['thumbnails']:
        return video_data['snippet']['thumbnails']['high']['url']

    elif "medium" in video_data['snippet']['thumbnails']:
        return video_data['snippet']['thumbnails']['medium']['url']

    elif "default" in video_data['snippet']['thumbnails']:
        return video_data['snippet']['thumbnails']['default']['url']
    
    return None
    
    # if 'maxres' in video_data['snippet']['thumbnails']:
    #     return f'https://img.youtube.com/vi/{video_data["id"]}/maxresdefault.jpg'

    # elif 'standard' in video_data['snippet']['thumbnails']:
    #     return f'https://img.youtube.com/vi/{video_data["id"]}/sddefault.jpg'

    # elif 'high' in video_data['snippet']['thumbnails']:
    #     return f'https://img.youtube.com/vi/{video_data["id"]}/hqdefault.jpg'

    # elif 'medium' in video_data['snippet']['thumbnails']:
    #     return f'https://img.youtube.com/vi/{video_data["id"]}/mqdefault.jpg'

    # elif 'default' in video_data['snippet']['thumbnails']:
    #     return f'https://img.youtube.com/vi/{video_data["id"]}/default.jpg'


# 觀看數檢查操作面板
class ViewsCheckPanelView(MyView):
    def __init__(self, *, timeout=180, user_id):
        super().__init__(timeout=timeout, user_id=user_id)
        self.embed = discord.Embed(title="影片觀看數紀錄", color=0xFF0080)
        self.page_index = 0
        self.total_page = int((len(youtube_data['views_check']) - 1) / 5) + 1

        self.prev_btn = ui.Button(label="◀上一頁", row=1, style=discord.ButtonStyle.blurple)
        self.prev_btn.callback = lambda i: self.flip_page(i, -1)
        self.prev_5_btn = ui.Button(label="◀◀上五頁", row=2, style=discord.ButtonStyle.blurple)
        self.prev_5_btn.callback = lambda i: self.flip_page(i, -5)
        self.next_btn = ui.Button(label="下一頁▶", row=1, style=discord.ButtonStyle.blurple)
        self.next_btn.callback = lambda i: self.flip_page(i, 1)
        self.next_5_btn = ui.Button(label="下五頁▶▶", row=2, style=discord.ButtonStyle.blurple)
        self.next_5_btn.callback = lambda i: self.flip_page(i, 5)
        self.add_item(self.prev_btn)
        self.add_item(self.prev_5_btn)
        self.add_item(self.next_btn)
        self.add_item(self.next_5_btn)
        self.update_page()
        

    @discord.ui.button(label="新增歌曲", row=0, style=discord.ButtonStyle.green)
    async def add_video(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.response.send_modal(ViewsCheckAddModal())
        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.add_video", e)
    
    @discord.ui.button(label="刪除歌曲", row=0, style=discord.ButtonStyle.red)
    async def delete_video(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            await interaction.response.send_message(view=ViewsCheckRemoveView(user_id=self.user_id))
        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.delete_video", e)

    # @discord.ui.button(label="編輯歌曲", row=0, style=discord.ButtonStyle.blurple)
    # async def edit_video(self, interaction: discord.Interaction, button: discord.ui.Button):
    #     try:
    #         await interaction.response.send_message("功能暫未啟用", ephemeral=True)
    #     except Exception as e:
    #         self.report_error(__file__, f"{self.__class__.__name__}.edit_video", e)

    async def flip_page(self, interaction: Interaction, page_num: int = 0):
        try:
            self.page_index += page_num
            self.total_page = int((len(youtube_data['views_check']) - 1) / 5) + 1
            self.update_page()
            await interaction.response.edit_message(embed=self.embed, view=self)
        
        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.flip_page", e)

    def update_page(self):
        self.embed.clear_fields()
        for i in range(self.page_index * 5, self.page_index * 5 + 5):
            try:
                video = youtube_data['views_check'][i]
            except IndexError:
                break
            self.embed.add_field(
                name = video['name'],
                value = f"ID: [{video['id']}](https://youtu.be/{video['id']})\n觀看數: {video['views']:,}",
                inline = False
            )

        self.prev_btn.disabled = (self.page_index <= 0)
        self.prev_5_btn.disabled = (self.page_index <= 4)
        self.next_btn.disabled = (self.page_index + 1 >= self.total_page)
        self.next_5_btn.disabled = (self.page_index + 5 >= self.total_page)

# 觀看數檢查功能: 新增
class ViewsCheckAddModal(MyModal):
    def __init__(self, *, title = ..., timeout = None):
        super().__init__(title=title, timeout=timeout)
        self.title = "新增歌曲"

    name = discord.ui.TextInput(label="歌曲名稱", row=0)
    url = discord.ui.TextInput(label="URL/ID", row=1)
    view_count = discord.ui.TextInput(label="初始觀看數", row=2, default="0")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            name = self.name.value

            id = re.findall(r'[a-zA-Z0-9-_]{11}', self.url.value)
            if id:
                id = id[0]
            else:
                await interaction.response.send_message(content="URL/ID格式錯誤", ephemeral=True)
                return
            
            try:
                views = int(self.view_count.value)
            except:
                await interaction.response.send_message(content="觀看數格式錯誤", ephemeral=True)
                return
            
            youtube_data['views_check'].append(
                {
                    "name": name,
                    "id": id,
                    "views": views
                }
            )
            func.write_json("youtube_data", youtube_data)

            embed = discord.Embed(
                title = "新增影片",
                description = f"**曲名：**{name}\n**ID：**[{id}](https://youtu.be/{id})\n**觀看數：**{views}",
                color = 0x00BB00
            )
            await interaction.response.send_message(embed=embed, view=None)
            
        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.on_submit", e)

# 觀看數檢查功能: 刪除
class ViewsCheckRemoveView(MyView):
    def __init__(self, *, timeout = 180, user_id: int):
        super().__init__(timeout=timeout, user_id=user_id)
        self.page_index = 0
        self.total_page = int((len(youtube_data['views_check']) - 1) / 25) + 1
        self.options = []
        self.delete_index: int

        self.prev_page_btn = discord.ui.Button(label="◀上一頁", row=1, style=discord.ButtonStyle.blurple)
        self.prev_page_btn.callback = lambda i: self.flip_page(i, -1)
        self.next_page_btn = discord.ui.Button(label="下一頁▶", row=1, style=discord.ButtonStyle.blurple)
        self.next_page_btn.callback = lambda i: self.flip_page(i, 1)

        self.state = "menu"
        self.update_view()

    def update_view(self):
        self.clear_items()
        self.options.clear()

        for i in range(self.page_index * 25, self.page_index * 25 + 25):
            try:
                video = youtube_data['views_check'][i]
            except IndexError:
                break
            self.options.append(
                discord.SelectOption(label=video['name'], value=i, description=f"ID: {video['id']} 觀看數: {video['views']}")
            )

        if self.state == "menu":
            (select := discord.ui.Select(placeholder="刪除對象", options=self.options, row=0)).callback = self.delete_select
            self.add_item(select)
            self.add_item(self.prev_page_btn)
            self.add_item(self.next_page_btn)

        elif self.state == "confirm":
            (cancel_btn := discord.ui.Button(label="取消", row=0, style=discord.ButtonStyle.red)).callback = lambda i: self.confirm(i, False)
            self.add_item(cancel_btn)
            (confirm_btn := discord.ui.Button(label="確定", row=0, style=discord.ButtonStyle.green)).callback = lambda i: self.confirm(i, True)
            self.add_item(confirm_btn)

        self.prev_page_btn.disabled = (self.page_index <= 0)
        self.next_page_btn.disabled = (self.page_index + 1 >= self.total_page)

    async def delete_select(self, interaction: Interaction):
        try:
            self.delete_index = int(interaction.data['values'][0])
            video = youtube_data['views_check'][self.delete_index]

            self.state = "confirm"
            self.update_view()

            embed = discord.Embed(
                title = "確定要刪除此影片嗎",
                description = f"**曲名：**{video['name']}\n**ID：**[{video['id']}](https://youtu.be/{video['id']})\n**觀看數：**{video['views']}",
                color = 0xFF0000
            )
            await interaction.response.edit_message(embed=embed, view=self)

        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.delete_select", e)

    async def flip_page(self, interaction: Interaction, page_num: int):
        try:
            self.page_index += page_num
            self.update_view()
            await interaction.response.edit_message(view=self)
        
        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.flip_page", e)

    async def confirm(self, interaction: Interaction, confirm: bool):
        try:
            if confirm:
                del youtube_data['views_check'][self.delete_index]
                func.write_json("youtube_data", youtube_data)

                embed = interaction.message.embeds[0]
                embed.title = "刪除影片"
                self.clear_items()

            else:
                self.state = "menu"
                self.update_view()
                embed = None
                
            await interaction.response.edit_message(embed=embed, view=self)

        except Exception as e:
            self.report_error(__file__, f"{self.__class__.__name__}.confirm", e)


# 新影片紀錄
class youtube_log:
    @property
    def guild(self):
        return self.bot.get_guild(settings['id']['guild'])

    @property
    def video_upload_channel(self):
        return self.guild.get_channel(settings['id']['channel']['youtube']['video_upload'])
    
    @property
    def oshi_chat_channel(self):
        return self.guild.get_channel(settings['id']['channel']['chat']['oshi'])
    
    @property
    def stream_chat_channel(self):
        return self.guild.get_channel(settings['id']['channel']['chat']['stream'])

    def __init__(self, bot: MyBot):
        self.bot = bot
        self.file: discord.File
        self.embed: discord.Embed


    def stream_base(self, video_data: dict):
        self.embed = discord.Embed(
            title = video_data['snippet']['title'],
            url = f"https://youtu.be/{video_data['id']}",
            timestamp = t.datetime.now()
        )
        self.embed.set_author(
            name = video_data['snippet']['channelTitle'],
            url = f"https://www.youtube.com/channel/{video_data['snippet']['channelId']}"
        )
        self.file = discord.File(f"image/{video_data['id']}.jpg", filename="thumbnail.png")
        self.embed.set_image(url="attachment://thumbnail.png")

    def video_base(self, video_data: dict):
        self.embed = discord.Embed(
            title = video_data['snippet']['title'],
            url = f"https://youtu.be/{video_data['id']}",
            timestamp = t.datetime.now()
        )
        self.embed.set_author(
            name = video_data['snippet']['channelTitle'],
            url = f"https://www.youtube.com/channel/{video_data['snippet']['channelId']}"
        )
        self.embed.set_image(url=get_thumbnail_url(video_data))
        return self.embed
            
    async def upcoming(self, video_data: dict, start_time: str):
        self.stream_base(video_data)
        text = "待機室上傳"
        start_time = str(int(t.datetime.strptime(start_time, "%Y-%m-%dT%H:%M:%SZ").timestamp()))
        
        self.embed.add_field(
            name = "直播開始時間",
            value = f"<t:{start_time}:F>（<t:{start_time}:R>）",
            inline = False
        )
        self.embed.color = 0xFF5809

        await self.video_upload_channel.send(content=text, embed=self.embed, file=self.file)

    async def video(self, video_data: dict):
        self.video_base(video_data)
        text = "影片上傳"
        self.embed.color = 0xFF0000

        await self.video_upload_channel.send(content=text, embed=self.embed)
        await self.oshi_chat_channel.send(content=f"新影片上傳！\nhttps://youtu.be/{video_data['id']}")

    async def time(self, video_data: dict, old_start_time: str):
        self.stream_base(video_data)
        text = "開台時間變更"
        old_start_time = str(int(t.datetime.strptime(old_start_time, "%Y-%m-%dT%H:%M:%SZ").timestamp()))
        new_start_time = str(int(t.datetime.strptime(video_data['liveStreamingDetails']['scheduledStartTime'], "%Y-%m-%dT%H:%M:%SZ").timestamp()))

        self.embed.add_field(
            name = "原始時間",
            value = f"<t:{old_start_time}:F>（<t:{old_start_time}:R>）",
            inline = False
        )
        self.embed.add_field(
            name = "變更時間",
            value = f"<t:{new_start_time}:F>（<t:{new_start_time}:R>）",
            inline = False
        )
        self.embed.color = 0xFF00FF

        await self.video_upload_channel.send(content=text, embed=self.embed, file=self.file)

    async def title(self, video_data: dict, old_title: str):
        self.stream_base(video_data)
        text= "標題變更"

        self.embed.add_field(name="原始標題", value=f"```{old_title}```", inline=True)
        self.embed.add_field(name="變更標題", value=f"```{video_data['snippet']['title']}```", inline=True)
        self.embed.color = 0xFF00FF

        await self.video_upload_channel.send(content=text, embed=self.embed, file=self.file)

    async def thumbnail(self, video_data: dict):
        self.stream_base(video_data)
        message = "封面圖變更"
        self.embed.color = 0xFF00FF

        await self.video_upload_channel.send(content=message, embed=self.embed, file=self.file)

    async def stream_start(self, video_data: dict):
        self.stream_base(video_data)
        # text = "開始直播"
        text = f"<@&{settings['id']['role']['stream_notice']}> 開始直播"
        start_time = t.datetime.strptime(video_data['liveStreamingDetails']['actualStartTime'], "%Y-%m-%dT%H:%M:%SZ")

        self.embed.add_field(
            name = "實際開始時間",
            value = f"<t:{int(start_time.timestamp())}:F>（<t:{int(start_time.timestamp())}:R>）",
            inline = False
        )
        self.embed.color = 0xFF0000

        await self.video_upload_channel.send(content=text, embed=self.embed, file=self.file)
        await self.stream_chat_channel.edit(name=youtube_data['channel_chat_live_title']['live'])

    async def stream_end(self, video_data: dict):
        self.stream_base(video_data)
        message = "直播結束"
        end_time = t.datetime.strptime(video_data['liveStreamingDetails']['actualEndTime'], "%Y-%m-%dT%H:%M:%SZ")
        start_time = t.datetime.strptime(video_data['liveStreamingDetails']['actualStartTime'], "%Y-%m-%dT%H:%M:%SZ")
        time_diff = end_time - start_time

        self.embed.add_field(
            name = "結束時間",
            value = f"<t:{int(end_time.timestamp())}:F>（<t:{int(end_time.timestamp())}:R>）",
            inline = False
        )
        self.embed.add_field(name="直播時長", value=str(time_diff), inline=False)
        self.embed.color = 0x101010

        await self.video_upload_channel.send(content=message, embed=self.embed, file=self.file)

        # 如果還有在進行中的直播就要保留頻道名稱
        if not any(stream['live'] for stream in youtube_data['streams']):
            await self.stream_chat_channel.edit(name=youtube_data['channel_chat_live_title']['nolive'])


class youtube(MyCog):
    @property
    def oshi_chat_channel(self):
        return self.guild.get_channel(settings['id']['channel']['chat']['oshi'])

    @property
    def stream_chat_channel(self):
        return self.guild.get_channel(settings['id']['channel']['chat']['stream'])

    def __init__(self, bot):
        super().__init__(bot)
        self.log = youtube_log(bot)
        self.livechat_id_list = []
        self.livechat_check = None
        self.livechat_dict: dict[str, asyncio.Task] = {}

    async def cog_load(self):
        try:
            # 啟動youtube頻道監控任務
            self.minutes_check.start()
            self.seconds_check.start()

            # 載入youtube.py時, 如果有直播中的台, 重新載入聊天室監測
            # if youtube_data['streams']:
                # self.livechat_id_list = [s['id'] for s in youtube_data['streams']]
                # self.livechat_check = self.bot.loop.create_task(self.livechat(self.livechat_id_list))
            for stream in youtube_data['streams']:
                await self.livechat_create_new(stream['id'])

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.cog_load", e)

    async def cog_unload(self):
        try:
            # 結束youtube頻道監控任務
            self.minutes_check.cancel()
            self.seconds_check.cancel()

            # 卸載youtube.py時, 如果有直播中的台, 關閉正在執行的聊天室監測
            # if self.livechat_check:
            #     self.livechat_check.cancel()
            for video_id in list(self.livechat_dict.keys()):
                await self.livechat_terminate(video_id)
                
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.cog_unload", e)


    async def get_playlist_data(self) -> list:
        try:
            url = "https://www.googleapis.com/youtube/v3/playlistItems"
            params = {
                "part": "snippet,contentDetails,status,id",
                "maxResults": 10,
                "playlistId": PLAYLIST_ID,
                "key": YOUTUBE_API_KEY
            }

            async with self.bot.session.get(url, params=params) as resp:
                data: dict = await resp.json()

            return None if "error" in data else data['items']
        
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.get_playlist_data", e)
        
    async def get_video_data(self, video_id: str) -> list:
        try:
            url = "https://www.googleapis.com/youtube/v3/videos"
            params = {
                "part": "snippet,status,statistics,liveStreamingDetails,contentDetails",
                "id": video_id,
                "key": YOUTUBE_API_KEY
            }

            async with self.bot.session.get(url, params=params) as resp:
                data: dict = await resp.json()

            return data.get("items", [])
        
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.get_video_data", e)

    async def get_channel_data(self) -> list:
        try:
            url = "https://www.googleapis.com/youtube/v3/channels"
            params = {
                "part": "snippet,statistics,status,topicDetails,brandingSettings,contentDetails",
                "id": CHANNEL_ID,
                "key": YOUTUBE_API_KEY
            }

            async with self.bot.session.get(url, params=params) as resp:
                data: dict = await resp.json()

            return None if "error" in data else data['items']
            
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.get_channel_data", e)

    # 檢查新影片的類型
    async def new_video_check(self, video_id: str) -> bool:
        try:
            global youtube_data_dirty

            # 如果影片已經在清單內或是為freechat台
            if video_id in youtube_data['playlist_video_id'] or video_id in youtube_data['freechat_video_id']:
                return False

            # 用 YT api 獲取影片資料
            video_data = (await self.get_video_data(video_id))[0]

            # 影片類型為普通影片
            if video_data['snippet']['liveBroadcastContent'] == "none" and "liveStreamingDetails" not in video_data:
                await self.log.video(video_data)
                func.time_print(f"YouTube影片({video_id}): 影片上傳")
            
            # 影片類型為直播
            else:
                etag, new_hash, file_bytes = await self.get_thumbnail_data(video_data)
                await self.save_thumbnail(video_id, file_bytes)

                stream_item = {
                    "id": video_id,
                    "start_check": False,
                    "live": False,
                    "start_time": video_data['liveStreamingDetails']['scheduledStartTime'],
                    "title": video_data['snippet']['title'],
                    "description": video_data['snippet']['description'],
                    "thumbnail": {
                        "url": get_thumbnail_url(video_data),
                        "hash": new_hash,
                        "etag": etag
                    }
                }

                # 直播待機室
                if video_data['snippet']['liveBroadcastContent'] == "upcoming" and "liveStreamingDetails" in video_data:
                    await self.log.upcoming(video_data, stream_item['start_time'])
                    func.time_print(f"YouTube影片({video_id}): 待機室上傳")

                # 已經開始的直播
                elif video_data['snippet']['liveBroadcastContent'] == "live" and "liveStreamingDetails" in video_data:
                    stream_item['live'] = True
                    await self.log.stream_start(video_data)
                    func.time_print(f"YouTube影片({video_id}): 突襲直播")

                youtube_data['streams'].append(stream_item)

                # 創建聊天室監測
                # await self.livechat_create(video_id, "append")
                await self.livechat_create_new(video_id)

            # 將影片ID加到清單內
            youtube_data['playlist_video_id'].append(video_id)
            if len(youtube_data['playlist_video_id']) > 20:
                del youtube_data['playlist_video_id'][0]
            youtube_data_dirty = True

            return True

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.new_video_check", e)


    async def get_thumbnail_data(self, video_data: dict):
        try:
            thumbnail_url = get_thumbnail_url(video_data)
                        
            async with self.bot.session.get(thumbnail_url) as resp:
                if resp.status != 200:
                    return None, None, None

                etag = resp.headers.get("etag", "").strip('"')
                etag = int(etag) if etag.isdigit() else None
                file_bytes = await resp.read()
                new_hash = hashlib.sha256(file_bytes).hexdigest()

            return etag, new_hash, file_bytes
        
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.get_thumbnail_data", e)
            return None, None, None

    async def compare_thumbnail(self, video_data: dict, old_thumbnail_data: dict):
        try:
            etag, new_hash, file_bytes = await self.get_thumbnail_data(video_data)

            if new_hash is None or old_thumbnail_data['hash'] == new_hash:
                return False

            if etag is not None and old_thumbnail_data['etag'] is not None and etag <= old_thumbnail_data['etag']:
                return False

            old_thumbnail_data['etag'] = etag
            old_thumbnail_data['hash'] = new_hash

            await self.save_thumbnail(video_data['id'], file_bytes)

            return True
        
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.compare_thumbnail", e)
            return False

    async def save_thumbnail(self, video_id: str, file_bytes: bytes):
        try:
            if not file_bytes:
                return
            with open(f"image/{video_id}.jpg", "wb") as file:
                file.write(file_bytes)
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.save_thumbnail", e)
    
    async def delete_thumbnail(self, video_id: str):
        try:
            os.remove(f"image/{video_id}.jpg")
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.delete_thumbnail", e)


    async def views_check(self):
        global youtube_data_dirty
        try:
            for list_num in range(int((len(youtube_data['views_check']) - 1) / 50) + 1):

                id_string = ",".join(video['id'] for video in youtube_data['views_check'][list_num * 50 : list_num * 50 + 50])

                video_data_list = await self.get_video_data(id_string)
                
                for i, old_video_data in enumerate(youtube_data['views_check'][list_num * 50 : list_num * 50 + 50]):

                    if not (new_video_data := next((v for v in video_data_list if v['id'] == old_video_data['id']), None)):
                        continue

                    old_view = old_video_data['views']
                    new_view = int(int(new_video_data['statistics']['viewCount']) / 100000) * 100000

                    if new_view > old_view:
                        youtube_data['views_check'][i + list_num * 50]['views'] = new_view
                        youtube_data_dirty = True

                        embed = self.log.video_base(new_video_data)
                        embed.description = f"播放次數達到 {new_view:,}"
                        embed.color = 0xFF0000
                        await self.guild.get_channel(settings['id']['channel']['youtube']['video_views']).send(embed=embed)

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.views_check", e)

    async def channel_check(self):
        global youtube_data_dirty
        try:
            channel_data = (await self.get_channel_data())[0]

            new_videoCount = int(channel_data['statistics']['videoCount'])
            old_videoCount = youtube_data['statistics']['videoCount']

            new_subscriberCount = int(channel_data['statistics']['subscriberCount'])
            old_subscriberCount = youtube_data['statistics']['subscriberCount']

            new_viewCount = int(channel_data['statistics']['viewCount'])
            old_viewCount = youtube_data['statistics']['viewCount']

            embed = discord.Embed(timestamp=t.datetime.now(), color=0xFF0000)
            embed.set_author(
                name = channel_data['snippet']['title'],
                url = f"https://www.youtube.com/channel/{channel_data['id']}",
                icon_url = channel_data['snippet']['thumbnails']['default']['url']
            )

            # 比較影片數
            if new_videoCount > old_videoCount:
                youtube_data['statistics']['videoCount'] = new_videoCount
                youtube_data_dirty = True

                new_video_milestone = int(new_videoCount / 100) * 100
                old_video_milestone = youtube_data['statistics']['milestone']['videoCount']

                if new_video_milestone > old_video_milestone:
                    youtube_data['statistics']['milestone']['videoCount'] = new_video_milestone

                    video_embed = embed.copy()
                    video_embed.title = "影片數里程"
                    video_embed.description = f"YouTube頻道影片數達到 {new_video_milestone:,}"
                    await self.oshi_chat_channel.send(embed=video_embed)

            # 比較訂閱數
            if new_subscriberCount > old_subscriberCount:
                youtube_data['statistics']['subscriberCount'] = new_subscriberCount
                youtube_data_dirty = True

                subscribe_embed = embed.copy()
                subscribe_embed.title = "訂閱數里程"
                subscribe_embed.description = f"YouTube頻道訂閱數達到 {new_subscriberCount:,}"
                await self.oshi_chat_channel.send(embed=subscribe_embed)
    
            # 比較觀看數
            if new_viewCount > old_viewCount:
                youtube_data['statistics']['viewCount'] = new_viewCount
                youtube_data_dirty = True

                new_view_milestone = int(new_viewCount / 10000000) * 10000000
                old_view_milestone = youtube_data['statistics']['milestone']['viewCount']

                if new_view_milestone > old_view_milestone:
                    youtube_data['statistics']['milestone']['viewCount'] = new_view_milestone

                    view_embed = embed.copy()
                    view_embed.title = "總觀看數里程"
                    view_embed.description = f"YouTube頻道總觀看數達到 {new_view_milestone:,}"
                    await self.oshi_chat_channel.send(embed=view_embed)

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.check_channel", e)


    async def livechat_new(self, video_id: str):

        async def chatdata_processor(chatdata):
            try:
                # 如果聊天室資料是重播，終止監測
                if livechat.is_replay():
                    livechat.terminate()
                    return func.time_print(f"YouTube聊天室監測({video_id}): 聊天室重播，終止監測")

                for chat in chatdata.items:
                    if chat.author.channelId == "UC97104KkGIEPvOYABW-3I0Q":
                        func.time_print(f"YouTube聊天室監測({video_id}): 測試者留言")

                    elif chat.author.isChatModerator or chat.author.channelId in channel_ids:
                    
                        func.time_print(f"YouTube聊天室監測({video_id}): 目標成員留言")
                        # title = get_video_data(video_id)[0]['snippet']['title']

                        chat_message: str = chat.message
                        for yt, dc in youtube_data['emoji'].items():
                            chat_message = chat_message.replace(yt, dc)

                        embed = discord.Embed(description=chat_message, color=0xFF0080, timestamp=t.datetime.now())
                        embed.set_author(name=chat.author.name, url=chat.author.channelUrl, icon_url=chat.author.imageUrl)
                        embed.set_footer(text=video_id)

                        await self.stream_chat_channel.send(embed=embed)

            except Exception as e:
                await self.report_error(__file__, f"{self.__class__.__name__}.chatdata_processor", e)
        try:
            while True:
                livechat = None
                try:
                    livechat = LiveChatAsync(
                        video_id,
                        processor = pytchat.DefaultProcessor(),
                        client = PytchatClient(http2=True),
                        interruptable = False,
                        callback = chatdata_processor
                    )

                    func.time_print(f"YouTube聊天室監測({video_id}): 創建")

                    while livechat.is_alive():
                        await asyncio.sleep(1)

                    livechat.raise_for_status()

                    # 聊天室重播時直接 return
                    return

                except pytchat.ChatParseException as e:
                    func.time_print(f"YouTube聊天室監測({video_id}): ChatParseException - {e}")

                if not any(video_id == s['id'] for s in youtube_data['streams']):
                    return func.time_print(f"YouTube聊天室監測({video_id}): 直播不在清單中，中斷")

                await asyncio.sleep(3)
                
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.livechat_new", e)

        # 在非正常關閉監測事件時關閉 pytchat、清除 dict
        finally:
            if livechat:
                livechat.terminate()
            self.livechat_dict.pop(video_id, None)
            func.time_print(f"YouTube聊天室監測({video_id}): 結束")

    async def livechat_create_new(self, video_id: str):
        try:
            # 防止重複建立
            if video_id in self.livechat_dict:
                return
            self.livechat_dict[video_id] = self.bot.loop.create_task(self.livechat_new(video_id))
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.livechat_create_new", e)

    async def livechat_terminate(self, video_id: str):
        try:
            if target := self.livechat_dict.pop(video_id, None):
                target.cancel()
        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.livechat_terminate", e)
        

    async def livechat(self, video_id_list: list[str]):
        live_chat_list = [pytchat.create(vid) for vid in video_id_list]
        
        while True:
            for count, video_id in enumerate(video_id_list):
                try:
                    if live_chat_list[count].is_alive():
                        chatdata = live_chat_list[count].get().sync_items()
                        if chatdata:
                            for chat in chatdata:

                                if chat.author.channelId == "UC97104KkGIEPvOYABW-3I0Q":
                                    func.time_print(f"測試者留言 https://youtu.be/{video_id}")

                                elif chat.author.isChatModerator or chat.author.channelId in channel_ids:

                                    func.time_print(f"成員留言 https://youtu.be/{video_id}")
                                    # title = get_video_data(video_id)[0]['snippet']['title']

                                    channel_chat_live = self.guild.get_channel(settings['id']['channel']['chat']['stream'])

                                    chat_message: str = chat.message
                                    for yt, dc in youtube_data['emoji'].items():
                                        chat_message = chat_message.replace(yt, dc)

                                    embed = discord.Embed(description=chat_message, color=0xFF0080, timestamp=t.datetime.now())
                                    embed.set_author(name=chat.author.name, url=chat.author.channelUrl, icon_url=chat.author.imageUrl)
                                    embed.set_footer(text=video_id)

                                    await channel_chat_live.send(embed=embed)

                    else:
                        func.time_print("live_chat不存在")
                        await asyncio.sleep(1)
                        live_chat_list[count] = pytchat.create(video_id)

                except Exception as e:
                    await self.report_error(__file__, f"{self.__class__.__name__}.livechat", e)
                    await asyncio.sleep(5)
                    live_chat_list[count] = pytchat.create(video_id)

                await asyncio.sleep(0.5)

    async def livechat_create(self, video_id: str, mode: Literal["append", "remove"]):
        try:
            if mode == "append":
                self.livechat_id_list.append(video_id)
            elif mode == "remove":
                self.livechat_id_list.remove(video_id)

            if self.livechat_check:
                self.livechat_check.cancel()

            if self.livechat_id_list:
                self.livechat_check = self.bot.loop.create_task(self.livechat(self.livechat_id_list))
                func.time_print(f"聊天室監測創建 {self.livechat_id_list}")
            else:
                self.livechat_check = None
                func.time_print(f"聊天室監測結束 {video_id}")

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.livechat_create", e)


    @tasks.loop(minutes=1)
    async def minutes_check(self):
        global youtube_data_dirty
        try:
            # 獲取頻道的全體播放清單
            playlist_data = await self.get_playlist_data()

            for video in reversed(playlist_data):
                await self.new_video_check(video['contentDetails']['videoId'])

            # 如果有直播台存在
            if youtube_data['streams']:

                # 把現有的待機台ID集中在一個字串內
                stream_id_string = ",".join(stream['id'] for stream in youtube_data['streams'])

                # 取得所有待機台的資料並檢查
                video_data_list = await self.get_video_data(stream_id_string)
                for stream in list(youtube_data['streams']):
                    video_id = stream['id']
                    # 獲取對應ID的api資料
                    video_data = next((vid for vid in video_data_list if vid['id'] == video_id), {})

                    # 如果無法獲取影片資料, 判定為影片刪除
                    if not video_data:
                        youtube_data['playlist_video_id'] = [
                            vid for vid in youtube_data['playlist_video_id'] if vid != video_id
                        ]
                        youtube_data['streams'].remove(stream)
                        youtube_data_dirty = True

                        func.time_print(f"YouTube影片({video_id}): 刪除/私人")

                        await self.delete_thumbnail(video_id)
                        # await self.livechat_create(video_id, "remove")
                        await self.livechat_terminate(video_id)
                        continue

                    # 偵測開始直播時間變更
                    if video_data['liveStreamingDetails']['scheduledStartTime'] != stream['start_time']:
                        old_start_time = stream['start_time']
                        stream['start_time'] = video_data['liveStreamingDetails']['scheduledStartTime']
                        youtube_data_dirty = True

                        await self.log.time(video_data, old_start_time)
                        func.time_print(f"YouTube影片({video_id}): 開台時間變更")

                    # 偵測標題變更
                    if video_data['snippet']['title'] != stream['title']:
                        old_title = stream['title']
                        stream['title'] = video_data['snippet']['title']
                        youtube_data_dirty = True

                        await self.log.title(video_data, old_title)
                        func.time_print(f"YouTube影片({video_id}): 標題變更")

                    # 偵測封面圖變更
                    if await self.compare_thumbnail(video_data, stream['thumbnail']):
                        youtube_data_dirty = True

                        await self.log.thumbnail(video_data)
                        func.time_print(f"YouTube影片({video_id}): 封面圖變更")

                    # 如果紀錄狀態為直播中
                    if stream['live']:
                        # 偵測直播是否結束
                        if video_data['snippet']['liveBroadcastContent'] == "none":
                            youtube_data['streams'].remove(stream)
                            youtube_data_dirty = True

                            await self.log.stream_end(video_data)
                            func.time_print(f"YouTube影片({video_id}): 直播結束")

                            await self.delete_thumbnail(video_id)
                            # await self.livechat_create(video_id, "remove")
                            await self.livechat_terminate(video_id)

                    # 如果紀錄狀態為直播前
                    else:
                        start_UTCtime = t.datetime.strptime(stream['start_time'], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=t.timezone.utc)
                        now_UTCtime = t.datetime.now(t.timezone.utc)
                        time_difference = start_UTCtime - now_UTCtime

                        # 如果已經開始頻繁檢查開台
                        if stream['start_check']:
                            # 如果表定開台時間1小時後還沒開台, 或是開始檢查後開台時間延後到範圍外, 停止檢查
                            if time_difference < t.timedelta(hours=-1) or time_difference > t.timedelta(minutes=30):
                                stream['start_check'] = False
                                youtube_data_dirty = True

                                func.time_print(f"YouTube影片({video_id}): 停止頻繁檢查開台")


                        # 還沒開始頻繁檢查開台
                        else:
                            # 表定開台時間30分鐘前切換至頻繁檢查開台
                            if time_difference < t.timedelta(minutes=30) and not time_difference < t.timedelta(hours=-1):
                                stream['start_check'] = True
                                youtube_data_dirty = True

                                func.time_print(f"YouTube影片({video_id}): 開始頻繁檢查開台")

                            # 如果在表定開台時間30分鐘前就開始直播, 紀錄狀態
                            elif video_data['snippet']['liveBroadcastContent'] == "live":
                                stream['start_check'] = False
                                stream['live'] = True
                                youtube_data_dirty = True

                                await self.log.stream_start(video_data)
                                func.time_print(f"YouTube影片({video_id}): 直播開始-2")

            # 檢查頻道的狀態資訊
            await self.channel_check()

            # 檢查有紀錄在清單內的影片的觀看次數
            if youtube_data['views_check']:
                await self.views_check()

            # 如果資料有被變更，將變更後的資料寫入json
            if youtube_data_dirty:
                func.write_json("youtube_data", youtube_data)
                youtube_data_dirty = False

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.minutes_check", e)


    @tasks.loop(seconds=5)
    async def seconds_check(self):
        try:
            # 如果有直播台存在且為頻繁檢查狀態
            if youtube_data['streams']:

                for stream in list(youtube_data['streams']):
                    if stream['start_check']:
                        video_id = stream['id']

                        # 如果影片有成功抓取到影片資料
                        if video_data := (await self.get_video_data(video_id))[0]:
                            if video_data['snippet']['liveBroadcastContent'] == "live":

                                await self.log.stream_start(video_data)
                                func.time_print(f"YouTube影片({video_id}): 直播開始-1")

                                stream['start_check'] = False
                                stream['live'] = True
                                func.write_json("youtube_data", youtube_data)

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.seconds_check", e)
    

    youtubeCommandsGroup = YoutubeCommandsGroup()

    @youtubeCommandsGroup.command(name="add-video", description="【Admin Only】手動加入待機室/直播/影片", extras={"public": False})
    async def add_video(self, interaction: discord.Interaction, url: str):
        try:
            await interaction.response.defer(ephemeral=True)
            
            video_id = re.findall(r"[a-zA-Z0-9-_]{11}", url)[0]

            if await self.new_video_check(video_id):
                msg = "新增成功"
            else:
                msg = "本影片已經在清單內"
            await interaction.response.send_message(msg, ephemeral=True)

            func.time_print(f"斜線指令觸發: add-video | 使用者: {interaction.user.name}")

        except IndexError:
            await interaction.response.send_message("URL錯誤", ephemeral=True)

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.add_video", e)

    @youtubeCommandsGroup.command(name="show-streams", description="【Admin Only】顯示目前所有的直播台", extras={"public": False})
    async def show_streams(self, interaction: discord.Interaction):
        try:
            embed = discord.Embed(title="直播台")
            for stream in youtube_data['streams']:
                id = f"[{stream['id']}](https://youtu.be/{stream['id']})"
                status = "直播中" if stream['live'] else "等待開台"
                time = str(int(t.datetime.strptime(stream['start_time'], "%Y-%m-%dT%H:%M:%SZ").timestamp()))

                embed.add_field(
                    name = stream['title'],
                    value = f"**ID：**{id}\n**狀態：**{status}\n**開始時間：**<t:{time}:F>（<t:{time}:R>）",
                    inline = False
                )

            await interaction.response.send_message(embed=embed, ephemeral=True)

            func.time_print(f"斜線指令觸發: show-streams | 使用者: {interaction.user.name}")

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.show_streams", e)

    @youtubeCommandsGroup.command(name="video-views-tracker", description="【Admin Only】影片觀看數追蹤設定", extras={"public": False})
    async def video_views(self, interaction: discord.Interaction):
        try:
            view = ViewsCheckPanelView(user_id=interaction.user.id)
            await interaction.response.send_message(embed=view.embed, view=view)
            func.time_print(f"斜線指令觸發: video-views-tracker | 使用者: {interaction.user.name}")

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.video_views", e)

    @youtubeCommandsGroup.command(name="get-thumbnail", description="抓取Youtube影片的封面圖")
    async def get_thumbnail(self, interaction: discord.Interaction, url: str):
        try:
            if func.is_youtube_url(url):
                try:
                    video_id = re.findall(r'[a-zA-Z0-9-_]{11}', url)[0]
                    image_url = f'https://img.youtube.com/vi/{video_id}/maxresdefault.jpg'

                    embed = discord.Embed()
                    embed.set_image(url=image_url)

                    await interaction.response.send_message(embed=embed)
                except:
                    return await interaction.response.send_message(content="抓取失敗", ephemeral=True)
            
            else:
                return await interaction.response.send_message(content="URL格式錯誤", ephemeral=True)

            func.time_print(f"斜線指令觸發: get-thumbnail | 使用者: {interaction.user.name}")

        except Exception as e:
            await self.report_error(__file__, f"{self.__class__.__name__}.get_thumbnail", e)


async def setup(bot: MyBot):
    await bot.add_cog(youtube(bot))