"""
Skibidi Verse: Cards & Infection — Telegram Card RPG Bot (Update v3.2, Часть 1 из 4)
Стек: Python 3.10+, aiogram 3.x, aiosqlite, Pillow (автоматическая установка при запуске).

Сборка файла:
Скопируй подряд Часть 1 + Часть 2 + Часть 3 + Часть 4 в один файл bot.py.

Что нового в v3.2:
1. 💎 Ребаланс экономики гемов: автоматическая одноразовая деноминация балансов ÷10 (мин. 10 💎)
   и снижение дропа гемов в боях (25% шанс, 3–8 💎; в HQ 2–22 💎).
2. 🎫 Геймпассы-ваучеры за 💎 Gems (можно активировать навсегда ИЛИ трейдить / продавать на Трейд Плазе):
   - ⚡ Open25 (7 000 💎) — открытие сразу 25 крейтов за клик (с автопродажей и защитой ✨ Shiny).
   - 🍀 Double Lucky (8 600 💎) — постоянный x2 к удаче ТОЛЬКО в крейтах (не влияет на ✨ Shiny).
   - 💰 Double Coins (10 000 💎) — постоянный x2 монет во всех катках.
3. 🏛 Трейд Плаза (Trade Plaza):
   - Стенды (Booths) с продажей юнитов и ваучеров Геймпассов за 💰 Монеты или 💎 Гемы + фильтры.
   - Доска офферов (LF / FT) с кнопкой «🤝 Предложить трейд» в 1 клик.
   - Обновлённые прямые P2P-трейды с поддержкой 🎫 Геймпассов.
4. 👹 Глобальный реворк Мирового Босса:
   - Уязвимость к классу (+35% урона), Фаза Щита на 50% HP (AOE/Splash x2 по щиту),
     Контратака-оглушение (блокируется Medic/Movable), Серверное комбо до x1.5,
     Вехи 75%/50%/25%, Режим Ярости (<25% HP), бусты за гемы (x2 удар / сброс КД),
     автонаграды Топ-3 + доля за участие + 💀 Last Hit + шанс дропа босса,
     таймер побега, Топ-10, Зал Славы и анонс из Админки.
5. 🎟 Полностью настраиваемые Промокоды с лимитом активаций и сроком действия (/promo).
6. 🛡 Ограничение колоды: можно надеть не более 2 Бустеров одновременно.
"""

import asyncio
import html
import importlib
import importlib.util
import io
import json
import logging
import math
import os
import random
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple


def ensure_dependencies(packages: Dict[str, str]) -> None:
    """Проверяет и автоматически устанавливает отсутствующие библиотеки через pip."""
    missing = [
        pip_spec
        for mod_name, pip_spec in packages.items()
        if importlib.util.find_spec(mod_name) is None
    ]
    if missing:
        print(f"📦 Установка отсутствующих библиотек: {', '.join(missing)}...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
            importlib.invalidate_caches()
            print("✅ Библиотеки успешно установлены!")
        except Exception as exc:
            print(f"❌ Ошибка при установке библиотек: {exc}")
            sys.exit(1)


ensure_dependencies({
    "aiogram": "aiogram>=3.0.0",
    "aiosqlite": "aiosqlite",
    "PIL": "Pillow>=10.0.0",
})

import aiosqlite
from PIL import Image, ImageDraw, ImageFont
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramConflictError,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    TelegramObject,
)

# ==============================================================================
# 1. КОНФИГУРАЦИЯ, ГЕЙМПАССЫ, ДЕРЕВО НАВЫКОВ, КВЕСТЫ, HQ И БАЛАНС (v3.2)
# ==============================================================================

DEFAULT_BOT_TOKEN = "9149772940:AAGjZRlItcwcmWKOA9mUd_BDoj_IEkNfyzE"
DEFAULT_OWNER_ID = 5341904332

_env_token = (os.getenv("BOT_TOKEN") or "").strip().strip('"').strip("'")
BOT_TOKEN = (
    _env_token
    if (
        ":" in _env_token
        and _env_token.split(":", 1)[0].isdigit()
        and _env_token.split(":", 1)[1]
        and not any(ch.isspace() for ch in _env_token)
    )
    else DEFAULT_BOT_TOKEN
)
_env_owner = (os.getenv("OWNER_ID") or "").strip()
OWNER_ID = int(_env_owner) if _env_owner.isdigit() else DEFAULT_OWNER_ID

_env_db = (os.getenv("DB_PATH") or "").strip()
if _env_db:
    DB_PATH = _env_db
elif os.path.isdir("/data") and os.access("/data", os.W_OK):
    DB_PATH = "/data/skibidi_cards.db"
else:
    DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skibidi_cards.db")

MAX_DECK_SIZE = 4
MAX_BOOSTERS_IN_DECK = 2
MAX_CARD_LEVEL = 50
DAILY_COOLDOWN = 86400
MAX_CHILD_BOTS_PER_USER = 2
INITIAL_COINS = 100
STALE_MSG_SECONDS = 25

# 3 торгуемых Геймпасса-ваучера за 💎 Gems
# pass_key: (Название, Описание, ключ настройки цены)
GAMEPASSES: Dict[str, Tuple[str, str, str]] = {
    "open25": (
        "⚡ Open25",
        "Открывает кнопку x25 во всех крейтах (с автопродажей и защитой ✨ Shiny)",
        "gp_open25_price",
    ),
    "double_lucky": (
        "🍀 Double Lucky",
        "Постоянный x2 к удаче ТОЛЬКО в крейтах (не влияет на ✨ Shiny и бои)",
        "gp_double_lucky_price",
    ),
    "double_coins": (
        "💰 Double Coins",
        "Постоянный x2 монет во всех катках (Арена, HQ, Босс, Ежедневка)",
        "gp_double_coins_price",
    ),
}

# Цены быстрой продажи и автопродажи юнитов по редкостям
UNIT_SELL_PRICES: Dict[str, int] = {
    "common": 5,
    "uncommon": 15,
    "rare": 30,
    "epic": 50,
    "legendary": 200,
    "mythic": 500,
    "ethereal": 1000,
    "exclusive": 1200,
    "secret": 1500,
}


def get_unit_sell_price(rarity_key: str) -> int:
    return UNIT_SELL_PRICES.get(str(rarity_key).lower(), 5)


# Дерево навыков (22 шестиугольника: центр Start + 5 веток)
UPGRADE_TREE_NODES: Dict[str, Dict[str, Any]] = {
    "start": {
        "title": "Start",
        "desc": "Открыть Дерево навыков (Бесплатно)",
        "cost": 0,
        "req": None,
        "pos": (0.0, 0.0),
        "branch": "start",
        "color": (255, 188, 52),
        "rim": (215, 222, 232),
        "icon": "start",
        "val": 1.0,
    },
    "act_1": {
        "title": "2x Slot #1",
        "desc": "Юнит в Слоте #1 делает 2 действия за ход",
        "cost": 800,
        "req": "start",
        "pos": (0.0, -1.18),
        "branch": "actions",
        "color": (158, 66, 235),
        "rim": (205, 125, 255),
        "icon": "actions",
        "val": 2,
    },
    "act_2": {
        "title": "3x Slot #1",
        "desc": "Юнит в Слоте #1 делает 3 действия за ход",
        "cost": 2000,
        "req": "act_1",
        "pos": (0.0, -2.36),
        "branch": "actions",
        "color": (132, 42, 222),
        "rim": (222, 145, 255),
        "icon": "actions",
        "val": 3,
    },
    "luck_1": {
        "title": "x1.1 Luck",
        "desc": "x1.1 Удача в крейтах (не влияет на Shiny)",
        "cost": 100,
        "req": "start",
        "pos": (-1.15, -0.52),
        "branch": "luck",
        "color": (58, 205, 58),
        "rim": (132, 248, 102),
        "icon": "luck",
        "val": 1.1,
    },
    "luck_2": {
        "title": "x1.2 Luck",
        "desc": "x1.2 Удача в крейтах (не влияет на Shiny)",
        "cost": 200,
        "req": "luck_1",
        "pos": (-2.25, -1.18),
        "branch": "luck",
        "color": (58, 205, 58),
        "rim": (132, 248, 102),
        "icon": "luck",
        "val": 1.2,
    },
    "luck_3": {
        "title": "x1.3 Luck",
        "desc": "x1.3 Удача в крейтах (не влияет на Shiny)",
        "cost": 400,
        "req": "luck_2",
        "pos": (-3.35, -0.52),
        "branch": "luck",
        "color": (58, 205, 58),
        "rim": (132, 248, 102),
        "icon": "luck",
        "val": 1.3,
    },
    "luck_4": {
        "title": "x1.4 Luck",
        "desc": "x1.4 Удача в крейтах (не влияет на Shiny)",
        "cost": 700,
        "req": "luck_3",
        "pos": (-4.45, -1.18),
        "branch": "luck",
        "color": (58, 205, 58),
        "rim": (132, 248, 102),
        "icon": "luck",
        "val": 1.4,
    },
    "luck_5": {
        "title": "x1.5 Luck",
        "desc": "x1.5 Удача в крейтах (не влияет на Shiny)",
        "cost": 1200,
        "req": "luck_4",
        "pos": (-5.55, -0.52),
        "branch": "luck",
        "color": (58, 205, 58),
        "rim": (132, 248, 102),
        "icon": "luck",
        "val": 1.5,
    },
    "inf_1": {
        "title": "x1.1 Infect",
        "desc": "x1.1 Шанс заражения врагов в бою",
        "cost": 100,
        "req": "start",
        "pos": (-1.15, 0.72),
        "branch": "infect",
        "color": (232, 138, 28),
        "rim": (255, 192, 85),
        "icon": "infect",
        "val": 1.1,
    },
    "inf_2": {
        "title": "x1.2 Infect",
        "desc": "x1.2 Шанс заражения врагов в бою",
        "cost": 200,
        "req": "inf_1",
        "pos": (-2.25, 1.38),
        "branch": "infect",
        "color": (232, 138, 28),
        "rim": (255, 192, 85),
        "icon": "infect",
        "val": 1.2,
    },
    "inf_3": {
        "title": "x1.3 Infect",
        "desc": "x1.3 Шанс заражения врагов в бою",
        "cost": 400,
        "req": "inf_2",
        "pos": (-3.35, 0.72),
        "branch": "infect",
        "color": (232, 138, 28),
        "rim": (255, 192, 85),
        "icon": "infect",
        "val": 1.3,
    },
    "inf_4": {
        "title": "x1.4 Infect",
        "desc": "x1.4 Шанс заражения врагов в бою",
        "cost": 700,
        "req": "inf_3",
        "pos": (-4.45, 1.38),
        "branch": "infect",
        "color": (232, 138, 28),
        "rim": (255, 192, 85),
        "icon": "infect",
        "val": 1.4,
    },
    "inf_5": {
        "title": "x1.5 Infect",
        "desc": "x1.5 Шанс заражения врагов в бою",
        "cost": 1200,
        "req": "inf_4",
        "pos": (-5.55, 0.72),
        "branch": "infect",
        "color": (232, 138, 28),
        "rim": (255, 192, 85),
        "icon": "infect",
        "val": 1.5,
    },
    "coin_1": {
        "title": "x1.1 Coins",
        "desc": "x1.1 Монет за бои и ежедневку",
        "cost": 100,
        "req": "start",
        "pos": (1.15, -0.52),
        "branch": "coins",
        "color": (240, 208, 35),
        "rim": (255, 240, 115),
        "icon": "coins",
        "val": 1.1,
    },
    "coin_2": {
        "title": "x1.2 Coins",
        "desc": "x1.2 Монет за бои и ежедневку",
        "cost": 200,
        "req": "coin_1",
        "pos": (2.25, -1.18),
        "branch": "coins",
        "color": (240, 208, 35),
        "rim": (255, 240, 115),
        "icon": "coins",
        "val": 1.2,
    },
    "coin_3": {
        "title": "x1.3 Coins",
        "desc": "x1.3 Монет за бои и ежедневку",
        "cost": 400,
        "req": "coin_2",
        "pos": (3.35, -0.52),
        "branch": "coins",
        "color": (240, 208, 35),
        "rim": (255, 240, 115),
        "icon": "coins",
        "val": 1.3,
    },
    "coin_4": {
        "title": "x1.4 Coins",
        "desc": "x1.4 Монет за бои и ежедневку",
        "cost": 700,
        "req": "coin_3",
        "pos": (4.45, -1.18),
        "branch": "coins",
        "color": (240, 208, 35),
        "rim": (255, 240, 115),
        "icon": "coins",
        "val": 1.4,
    },
    "coin_5": {
        "title": "x1.5 Coins",
        "desc": "x1.5 Монет за бои и ежедневку",
        "cost": 1200,
        "req": "coin_4",
        "pos": (5.55, -0.52),
        "branch": "coins",
        "color": (240, 208, 35),
        "rim": (255, 240, 115),
        "icon": "coins",
        "val": 1.5,
    },
    "spd_1": {
        "title": "x1.25 Speed",
        "desc": "x1.25 Скорость раундов и КД Мирового Босса",
        "cost": 200,
        "req": "start",
        "pos": (1.15, 0.72),
        "branch": "speed",
        "color": (222, 42, 42),
        "rim": (255, 110, 110),
        "icon": "speed",
        "val": 1.25,
    },
    "spd_2": {
        "title": "x1.5 Speed",
        "desc": "x1.5 Скорость раундов и КД Мирового Босса",
        "cost": 500,
        "req": "spd_1",
        "pos": (2.25, 1.38),
        "branch": "speed",
        "color": (222, 42, 42),
        "rim": (255, 110, 110),
        "icon": "speed",
        "val": 1.5,
    },
    "spd_3": {
        "title": "x1.75 Speed",
        "desc": "x1.75 Скорость раундов и КД Мирового Босса",
        "cost": 1100,
        "req": "spd_2",
        "pos": (3.35, 0.72),
        "branch": "speed",
        "color": (222, 42, 42),
        "rim": (255, 110, 110),
        "icon": "speed",
        "val": 1.75,
    },
    "spd_4": {
        "title": "x2 Speed",
        "desc": "x2 Скорость раундов и КД Мирового Босса",
        "cost": 2000,
        "req": "spd_3",
        "pos": (4.45, 1.38),
        "branch": "speed",
        "color": (222, 42, 42),
        "rim": (255, 110, 110),
        "icon": "speed",
        "val": 2.0,
    },
}

# Ежедневные и еженедельные квесты (сбалансированы под новую экономику гемов v3.2)
DAILY_QUESTS: List[Tuple[str, str, str, int, int, int]] = [
    ("d_wins_3", "wins", "⚔️ Одержать 3 победы в боях", 3, 18, 150),
    ("d_wins_8", "wins", "🏆 Одержать 8 побед в боях", 8, 40, 350),
    ("d_dmg_5k", "damage", "💥 Нанести 5 000 урона", 5000, 22, 200),
    ("d_crate_2", "crates", "📦 Открыть 2 крейта", 2, 20, 150),
    ("d_sell_3", "sells", "💵 Продать 3 юнитов", 3, 15, 100),
]

WEEKLY_QUESTS: List[Tuple[str, str, str, int, int, int]] = [
    ("w_wins_25", "wins", "⚔️ Одержать 25 побед за неделю", 25, 110, 1000),
    ("w_dmg_50k", "damage", "💥 Нанести 50 000 урона за неделю", 50000, 140, 1200),
    ("w_crate_15", "crates", "📦 Открыть 15 крейтов за неделю", 15, 95, 800),
    ("w_inf_2", "infects", "🦠 Заразить 2 врагов за неделю", 2, 160, 1500),
    ("w_sell_15", "sells", "💵 Продать 15 юнитов за неделю", 15, 80, 600),
]

INITIAL_UPDATE_LOGS: List[Tuple[str, str, str]] = [
    (
        "v2.0",
        "🦃 Thanksgiving Event & Казуальный баланс",
        "• Добавлена вкладка «🦃 Ивент» со сменой меню и 3 ивентовыми модами (Easy / Medium / Hard).\n"
        "• Добавлена валюта 🍗 Turkey Legs и эксклюзивный ивентовый крейт.\n"
        "• Исправлен Luck (честный x2: 0.3% ➔ 0.6%) и сделан казуальный скейлинг ИИ.\n"
        "• Прокачка уровней карт теперь даёт и +ATK, и +HP за каждый уровень.",
    ),
    (
        "v2.5",
        "🌳 Дерево навыков, 🤝 Трейды, 📜 Квесты и 💵 Продажа",
        "• Добавлено «🌳 Дерево навыков» с живой генерацией PNG-картинки за 💎 Gems!\n"
        "• Ветки дерева: 🟣 2x/3x действий для Слота #1, 🟢 Luck (только для крейтов, НЕ на Shiny), 🟠 Infect Luck, 🟡 Coins и 🔴 Speed.\n"
        "• Добавлены «🤝 Трейды» между игроками (карты, монеты, гемы + защита от скама).\n"
        "• Добавлены «📜 Квесты» (Ежедневные и Еженедельные с наградами в 💎 Gems).\n"
        "• Добавлена продажа юнитов по редкостям и вечный /updatelog!",
    ),
    (
        "v3.0",
        "🕷💚🦠 Новые классы, Мультиклассы, Ethereal & Legendary Crate",
        "• Добавлены 3 новых боевых класса: 🕷 Movable, 💚 Medic и 🦠 Infect.\n"
        "• Включена система мультиклассов и кнопочный редактор классов/редкостей.\n"
        "• Добавлены редкости 🌀 Ethereal и 🩷 Exclusive, 7 новых юнитов и Legendary Crate.",
    ),
    (
        "v3.1",
        "🏢 Cameraman HQ & Speakerman HQ, Инфект Агентов и 💵 Автопродажа",
        "• Добавлены 2 штаба: 📷 Cameraman HQ и 🔊 Speakerman HQ (5 сложностей: Easy → Crazy) и 10 Infected Agents.\n"
        "• В 🦃 Thanksgiving Event добавлены заражённые награды за Easy / Medium / Hard.\n"
        "• В крейтах появилась 💵 Автопродажа юнитов с защитой ✨ Shiny и защита от мульти-боёв.",
    ),
    (
        "v3.2",
        "👹 Реворк Мирового Босса, 🏛 Трейд Плаза, 🎫 Геймпассы, 🎟 Промокоды и Баланс",
        "• 💎 Деноминация гемов ÷10 ради здоровой экономики + новый сбалансированный дроп гемов в боях (25%, 3–8 💎).\n"
        "• 🎫 Добавлены 3 торгуемых Геймпасса-ваучера за 💎 Gems: ⚡ Open25 (7 000 💎), 🍀 Double Lucky для крейтов (8 600 💎) и 💰 Double Coins (10 000 💎)!\n"
        "• 🏛 Открыта «Трейд Плаза»: Стенды за 💰/💎 (юниты и геймпассы), Доска офферов (LF/FT) и обновлённые P2P-трейды с геймпассами.\n"
        "• 👹 Полный реворк Мирового Босса: уязвимость к классу (+35%), Щит на 50% HP, Контратака (блок Medic/Movable), Серверное комбо до x1.5, Вехи 75/50/25%, Ярость <25%, бусты за гемы, Last Hit, таймер побега и Зал Славы!\n"
        "• 🎟 Добавлены промокоды (/promo) с лимитом активаций и сроком действия.\n"
        "• 🛡 В колоду теперь можно надеть не более 2 Бустеров одновременно.",
    ),
]

HQ_ZONES: Dict[str, Tuple[str, str]] = {
    "cam": ("📷 Cameraman HQ", "📷 Cameraman"),
    "spk": ("🔊 Speakerman HQ", "🔊 Speakerman"),
}

HQ_DIFFS: Dict[str, Tuple[str, int]] = {
    "easy": ("🟢 Easy", 1),
    "med": ("🟡 Medium", 2),
    "hard": ("🔴 Hard", 3),
    "insane": ("🟣 Insane", 4),
    "crazy": ("🤯 Crazy", 5),
}

DEFAULT_HQ_ENEMIES: List[Dict[str, Any]] = [
    {"zone": "cam", "name": "Cameraman",           "rarity": "common",    "class_type": "Single",       "hp": 135, "atk": 44},
    {"zone": "cam", "name": "Large Cameraman",     "rarity": "uncommon",  "class_type": "Splash",       "hp": 190, "atk": 56},
    {"zone": "cam", "name": "Scientist Cameraman", "rarity": "epic",      "class_type": "Medic",        "hp": 265, "atk": 72},
    {"zone": "cam", "name": "Camera Spider",       "rarity": "legendary", "class_type": "Movable, AOE", "hp": 360, "atk": 96},
    {"zone": "cam", "name": "Titan Cameraman",     "rarity": "mythic",    "class_type": "Splash, Fire", "hp": 540, "atk": 135},
    {"zone": "spk", "name": "Speakerman",           "rarity": "common",    "class_type": "Single",       "hp": 130, "atk": 48},
    {"zone": "spk", "name": "Large Speakerman",     "rarity": "uncommon",  "class_type": "Splash",       "hp": 185, "atk": 60},
    {"zone": "spk", "name": "Scientist Speakerman", "rarity": "epic",      "class_type": "Medic",        "hp": 260, "atk": 74},
    {"zone": "spk", "name": "Speaker Spider",       "rarity": "legendary", "class_type": "Movable, AOE", "hp": 355, "atk": 100},
    {"zone": "spk", "name": "Titan Speakerman",     "rarity": "mythic",    "class_type": "AOE, Movable", "hp": 525, "atk": 142},
]

DEFAULT_INFECTED_AGENTS: List[Dict[str, Any]] = [
    {"name": "Infected Cameraman",           "faction": "infected", "rarity": "common",    "class_type": "Single",        "hp": 145, "atk": 48,  "description": "📷🦠 Заражённый Камерамен из Cameraman HQ (Easy)."},
    {"name": "Infected Large Cameraman",     "faction": "infected", "rarity": "uncommon",  "class_type": "Splash",        "hp": 200, "atk": 60,  "description": "📷🦠 Заражённый Крупный Камерамен из Cameraman HQ (Medium)."},
    {"name": "Infected Scientist Cameraman", "faction": "infected", "rarity": "epic",      "class_type": "Medic, Infect", "hp": 295, "atk": 78,  "description": "📷🦠 Заражённый Учёный Камерамен из Cameraman HQ (Hard): лечит и заражает."},
    {"name": "Infected Camera Spider",       "faction": "infected", "rarity": "legendary", "class_type": "Movable, AOE",  "hp": 390, "atk": 106, "description": "📷🦠 Заражённый Камера-Паук из Cameraman HQ (Insane): уклоняется и бьёт AOE."},
    {"name": "Infected Titan Cameraman",     "faction": "infected", "rarity": "mythic",    "class_type": "Splash, Fire",  "hp": 540, "atk": 138, "description": "📷🦠 Заражённый Титан Камерамен из Cameraman HQ (Crazy): сжигает врагов сплешем!"},
    {"name": "Infected Speakerman",           "faction": "infected", "rarity": "common",    "class_type": "Single",        "hp": 140, "atk": 52,  "description": "🔊🦠 Заражённый Спикермен из Speakerman HQ (Easy)."},
    {"name": "Infected Large Speakerman",     "faction": "infected", "rarity": "uncommon",  "class_type": "Splash",        "hp": 195, "atk": 64,  "description": "🔊🦠 Заражённый Крупный Спикермен из Speakerman HQ (Medium)."},
    {"name": "Infected Scientist Speakerman", "faction": "infected", "rarity": "epic",      "class_type": "Medic, Infect", "hp": 290, "atk": 80,  "description": "🔊🦠 Заражённый Учёный Спикермен из Speakerman HQ (Hard): лечит и заражает."},
    {"name": "Infected Speaker Spider",       "faction": "infected", "rarity": "legendary", "class_type": "Movable, AOE",  "hp": 385, "atk": 110, "description": "🔊🦠 Заражённый Спикер-Паук из Speakerman HQ (Insane): уклоняется и бьёт AOE."},
    {"name": "Infected Titan Speakerman",     "faction": "infected", "rarity": "mythic",    "class_type": "AOE, Movable",  "hp": 525, "atk": 144, "description": "🔊🦠 Заражённый Титан Спикермен из Speakerman HQ (Crazy): мобильный AOE-ураган!"},
    {"name": "Infected Chef Cameraman",         "faction": "infected", "rarity": "epic",      "class_type": "Splash, Fire",    "hp": 295, "atk": 78,  "description": "🦃🦠 Заражённый Повар Камерамен из Thanksgiving Event (Easy): жжёт и бьёт сплешем!"},
    {"name": "Infected Waiter Speakerman",      "faction": "infected", "rarity": "legendary", "class_type": "Movable, Single", "hp": 380, "atk": 118, "description": "🦃🦠 Заражённый Официант Спикермен из Thanksgiving Event (Medium): уклоняется и добивает слабейших!"},
    {"name": "Infected Turkey Titan Cameraman", "faction": "infected", "rarity": "mythic",    "class_type": "AOE, Fire",       "hp": 560, "atk": 148, "description": "🦃🦠 Заражённый Индейка-Титан Камерамен из Thanksgiving Event (Hard): массовый огненный AOE!"},
]

# Новые сбалансированные награды гемов в HQ (от 2–5 на Easy до 12–22 на Crazy)
HQ_V32_GEMS_BY_DIFF: Dict[str, Tuple[int, int]] = {
    "easy": (2, 5),
    "med": (4, 8),
    "hard": (6, 11),
    "insane": (9, 15),
    "crazy": (12, 22),
}

DEFAULT_HQ_STAGE_SPECS: List[Tuple[str, str, List[str], int, float, str, float, int, int, int, int, int, int]] = [
    ("cam", "easy",   ["Cameraman"],                                     2, 0.72, "Infected Cameraman",           8.0,  50,  95,  2,  5,  5, 2),
    ("cam", "med",    ["Cameraman", "Large Cameraman"],                  3, 0.90, "Infected Large Cameraman",     4.5, 110, 180,  4,  8,  8, 3),
    ("cam", "hard",   ["Large Cameraman", "Scientist Cameraman"],        3, 1.08, "Infected Scientist Cameraman", 2.5, 190, 290,  6, 11, 12, 4),
    ("cam", "insane", ["Scientist Cameraman", "Camera Spider"],          4, 1.32, "Infected Camera Spider",       1.2, 310, 460,  9, 15, 16, 5),
    ("cam", "crazy",  ["Camera Spider", "Titan Cameraman"],              4, 1.65, "Infected Titan Cameraman",     0.5, 500, 760, 12, 22, 22, 6),

    ("spk", "easy",   ["Speakerman"],                                    2, 0.72, "Infected Speakerman",           8.0,  50,  95,  2,  5,  5, 2),
    ("spk", "med",    ["Speakerman", "Large Speakerman"],                3, 0.90, "Infected Large Speakerman",     4.5, 110, 180,  4,  8,  8, 3),
    ("spk", "hard",   ["Large Speakerman", "Scientist Speakerman"],      3, 1.08, "Infected Scientist Speakerman", 2.5, 190, 290,  6, 11, 12, 4),
    ("spk", "insane", ["Scientist Speakerman", "Speaker Spider"],        4, 1.32, "Infected Speaker Spider",       1.2, 310, 460,  9, 15, 16, 5),
    ("spk", "crazy",  ["Speaker Spider", "Titan Speakerman"],            4, 1.65, "Infected Titan Speakerman",     0.5, 500, 760, 12, 22, 22, 6),
]

WB_WEAKNESS_CLASSES: Tuple[str, ...] = ("Single", "AOE", "Splash", "Fire", "Movable", "Infect")

DEFAULT_SETTINGS: Dict[str, str] = {
    "maintenance": "0",
    "allow_child_bots": "1",
    "starter_card_id": "0",
    "infected_mult": "1.20",
    "shiny_chance_pct": "1.0",
    "shiny_bonus_pct": "25",
    "admin_sign_pct": "10",
    "partner_sign_pct": "5",
    "p_common_price": "150",
    "p_common_bonus": "5",
    "p_upgraded_price": "450",
    "p_upgraded_bonus": "12",
    "p_elite_price": "1200",
    "p_elite_bonus": "22",
    "battle_delay_sec": "1.5",
    "wb_cooldown_sec": "60",
    "wb_power_hit_gems": "15",
    "wb_reset_cd_gems": "10",
    # Цены Геймпассов в 💎 Gems (настраиваются в Админке)
    "gp_open25_price": "7000",
    "gp_double_lucky_price": "8600",
    "gp_double_coins_price": "10000",
    "ai_easy_mult": "0.70",
    "ai_med_mult": "0.88",
    "ai_hard_mult": "1.08",
    "ai_nightmare_mult": "1.35",
    "ai_crazy_mult": "1.75",
    "ai_rank_exp": "0.22",
    "lvl_atk_pct": "1.0",
    "lvl_hp_pct": "1.0",
    "xp_per_damage": "0.15",
    "single_dmg_mult": "1.15",
    "splash_side_pct": "35",
    "aoe_dmg_pct": "70",
    "movable_dodge_pct": "25",
    "infect_reanim_pct": "30",
    "infect_mark_bonus": "20",
    "battle_coins_mult": "1.0",
    "battle_trophies_mult": "1.0",
    "market_comm_pct": "10",
    "daily_base_coins": "150",
    "pity_step": "2",
    "pity_max": "50",
    # Нерф дропа гемов v3.2
    "gem_drop_chance_pct": "25.0",
    "gem_drop_min": "3",
    "gem_drop_max": "8",
    "luck_event_mult": "1.0",
    "luck_event_end": "0",
    "coin_event_mult": "1.0",
    "coin_event_end": "0",
    # Thanksgiving Event
    "tg_enabled": "1",
    "tg_name": "🦃 Thanksgiving Event",
    "tg_currency_id": "0",
    "tg_crate_id": "0",
    "tg_enemies_easy": "[]",
    "tg_enemies_med": "[]",
    "tg_enemies_hard": "[]",
    "tg_mult_easy": "0.70",
    "tg_mult_med": "0.90",
    "tg_mult_hard": "1.10",
    "tg_team_easy": "2",
    "tg_team_med": "3",
    "tg_team_hard": "4",
    "tg_rew_easy_min": "25",
    "tg_rew_easy_max": "40",
    "tg_rew_med_min": "50",
    "tg_rew_med_max": "75",
    "tg_rew_hard_min": "100",
    "tg_rew_hard_max": "200",
    "tg_allow_infect": "1",
    "tg_inf_card_easy": "0",
    "tg_inf_card_med": "0",
    "tg_inf_card_hard": "0",
    "tg_inf_chance_easy": "6.0",
    "tg_inf_chance_med": "3.0",
    "tg_inf_chance_hard": "1.0",
}

GAME_SETTINGS: Dict[str, str] = dict(DEFAULT_SETTINGS)

SETTING_META: Dict[str, Tuple[str, str, float, float]] = {
    "gp_open25_price": ("⚡ Цена Open25 (💎)", "int", 10, 500000),
    "gp_double_lucky_price": ("🍀 Цена Double Lucky (💎)", "int", 10, 500000),
    "gp_double_coins_price": ("💰 Цена Double Coins (💎)", "int", 10, 500000),
    "wb_power_hit_gems": ("👹 Цена x2 удара по Боссу (💎)", "int", 1, 5000),
    "wb_reset_cd_gems": ("👹 Цена сброса КД Босса (💎)", "int", 1, 5000),
    "gem_drop_chance_pct": ("💎 Шанс дропа Gems в бою (%)", "float", 0.0, 100.0),
    "gem_drop_min": ("💎 Мин. Gems за бой", "int", 1, 5000),
    "gem_drop_max": ("💎 Макс. Gems за бой", "int", 1, 10000),
    "ai_easy_mult": ("🟢 Статы ИИ: Easy (x)", "float", 0.3, 5.0),
    "ai_med_mult": ("🟡 Статы ИИ: Medium (x)", "float", 0.3, 5.0),
    "ai_hard_mult": ("🔴 Статы ИИ: Hard (x)", "float", 0.3, 5.0),
    "ai_nightmare_mult": ("☠️ Статы ИИ: Nightmare (x)", "float", 0.5, 8.0),
    "ai_crazy_mult": ("🤯 Статы ИИ: Crazy (x)", "float", 0.5, 10.0),
    "ai_rank_exp": ("📈 Степень роста ИИ от ранга", "float", 0.0, 1.0),
    "lvl_atk_pct": ("⚔️ +ATK за уровень карты (%)", "float", 0.0, 20.0),
    "lvl_hp_pct": ("❤️ +HP за уровень карты (%)", "float", 0.0, 20.0),
    "xp_per_damage": ("⭐ XP за 1 урон", "float", 0.01, 5.0),
    "single_dmg_mult": ("🎯 Бонус урона Single (x)", "float", 0.5, 3.0),
    "splash_side_pct": ("🌊 Боковой урон Splash (%)", "float", 10.0, 100.0),
    "aoe_dmg_pct": ("🌪 Урон AOE (%)", "float", 20.0, 150.0),
    "movable_dodge_pct": ("🕷 Уклонение Movable (%)", "float", 0.0, 75.0),
    "infect_reanim_pct": ("🦠 Шанс переманить Infect (%)", "float", 0.0, 100.0),
    "infect_mark_bonus": ("🦠 Бонус захвата метки Infect (%)", "float", 0.0, 200.0),
    "battle_coins_mult": ("💰 Множитель монет в боях", "float", 0.1, 10.0),
    "battle_trophies_mult": ("🏆 Множитель кубков в боях", "float", 0.1, 10.0),
    "infected_mult": ("🦠 Множитель Infected", "float", 1.0, 5.0),
    "shiny_chance_pct": ("✨ Шанс Shiny (%)", "float", 0.0001, 100.0),
    "shiny_bonus_pct": ("✨ Бонус Shiny (%)", "float", 0.01, 500.0),
    "admin_sign_pct": ("👑 Админ-сигна (+% ATK/HP)", "float", 0.01, 200.0),
    "partner_sign_pct": ("🤝 Партнёр-сигна (+% ATK/HP)", "float", 0.01, 200.0),
    "p_common_price": ("🦠 Цена Обыч. паразита", "int", 10, 50000),
    "p_common_bonus": ("🦠 Бонус Обыч. паразита (%)", "float", 0.01, 500.0),
    "p_upgraded_price": ("☣️ Цена Улучш. паразита", "int", 10, 100000),
    "p_upgraded_bonus": ("☣️ Бонус Улучш. паразита (%)", "float", 0.01, 500.0),
    "p_elite_price": ("💎 Цена Элит. паразита", "int", 10, 200000),
    "p_elite_bonus": ("💎 Бонус Элит. паразита (%)", "float", 0.01, 500.0),
    "pity_step": ("🎯 Шаг пити за бой (%)", "int", 0, 25),
    "pity_max": ("🎯 Максимум пити (%)", "int", 0, 200),
    "daily_base_coins": ("🎁 База ежедневки (💰)", "int", 10, 50000),
    "market_comm_pct": ("🏛 Комиссия Трейд Плазы (%)", "int", 0, 50),
    "battle_delay_sec": ("⏱ Пауза хода в бою (сек)", "float", 0.5, 4.0),
    "wb_cooldown_sec": ("🌍 КД Мирового Босса (сек)", "int", 5, 600),
}

DEFAULT_RARITIES: List[Tuple[str, str, str, int, float, int]] = [
    ("common", "Common", "⚪️", 1, 1.0, 0),
    ("uncommon", "Uncommon", "🟢", 2, 0.5, 0),
    ("epic", "Epic", "🟣", 4, 0.125, 0),
    ("legendary", "Legendary", "🟡", 5, 0.0625, 0),
    ("mythic", "Mythic", "🔴", 6, 0.03125, 1),
    ("ethereal", "Ethereal", "🌀", 7, 0.015, 1),
    ("exclusive", "Exclusive", "🩷", 8, 0.010, 1),
    ("secret", "Secret", "⬛", 9, 0.015625, 1),
]

RARITIES_CACHE: Dict[str, Dict[str, Any]] = {}

FACTIONS: Dict[str, str] = {
    "skibidi": "🚽 Skibidi",
    "astro": "🌌 Astro",
    "alliance": "📷 Alliance",
    "infected": "🦠 Infected",
}

CARD_CLASSES: Dict[str, Tuple[str, str]] = {
    "Single": ("🎯", "Усиленный удар по 1 цели"),
    "AOE": ("🌪", "Удар по всем живым врагам"),
    "Splash": ("🌊", "100% по цели + боковой урон остальным"),
    "Fire": ("🔥", "Удар + поджог цели"),
    "Booster": ("✨", "Усиливает ATK и HP всей колоде (макс. 2 в колоде)"),
    "Healer": ("💗", "Лечит союзника (-3% эфф./хил)"),
    "Medic": ("💚", "Лечит команду (до 3 целей) и снимает 🔥 поджог"),
    "Movable": ("🕷", "Шанс уклониться + добивает слабейшего врага"),
    "Infect": ("🦠", "Метка заражения + шанс переманить убитого в бой"),
}

_CARD_CLASSES_LOWER: Dict[str, str] = {k.lower(): k for k in CARD_CLASSES}


def parse_card_classes(raw: Any) -> List[str]:
    if isinstance(raw, dict):
        raw = raw.get("class_type", "")
    if isinstance(raw, (list, tuple, set)):
        parts = [str(x).strip() for x in raw]
    else:
        parts = [p.strip() for p in re.split(r"[,/|;+]+", str(raw or "")) if p.strip()]
    out: List[str] = []
    for p in parts:
        canon = _CARD_CLASSES_LOWER.get(p.lower())
        if canon and canon not in out:
            out.append(canon)
    return out or ["Single"]


def has_class(item_or_raw: Any, cls_name: str) -> bool:
    return cls_name in parse_card_classes(item_or_raw)


def format_classes_icons(item_or_raw: Any) -> str:
    return "".join(CARD_CLASSES.get(c, ("🎯", ""))[0] for c in parse_card_classes(item_or_raw))


def format_classes_label(item_or_raw: Any) -> str:
    return ", ".join(parse_card_classes(item_or_raw))


PARASITES: Dict[str, Tuple[str, str]] = {
    "common": ("🦠 Обычный паразит", "p_common"),
    "upgraded": ("☣️ Улучшенный паразит", "p_upgraded"),
    "elite": ("💎 Элитный паразит", "p_elite"),
}

SKIBIDI_RANKS: List[Tuple[str, int, float, float, int]] = [
    ("🚽 Skibidi Rookie I", 0, 0.80, 1.00, 0),
    ("🚽 Skibidi Rookie II", 50, 0.85, 1.05, 2),
    ("🚽 Skibidi Rookie III", 100, 0.90, 1.10, 4),
    ("🚽 Skibidi Rookie IV", 150, 0.95, 1.15, 6),
    ("🪖 Skibidi Trooper I", 200, 1.00, 1.20, 10),
    ("🪖 Skibidi Trooper II", 300, 1.05, 1.25, 13),
    ("🪖 Skibidi Trooper III", 400, 1.10, 1.30, 16),
    ("🪖 Skibidi Trooper IV", 500, 1.15, 1.35, 20),
    ("🦾 Skibidi Mutant I", 650, 1.20, 1.40, 25),
    ("🦾 Skibidi Mutant II", 800, 1.30, 1.50, 30),
    ("🦾 Skibidi Mutant III", 950, 1.40, 1.60, 35),
    ("🦾 Skibidi Mutant IV", 1100, 1.50, 1.70, 40),
    ("🧪 Skibidi Scientist I", 1300, 1.80, 1.80, 45),
    ("🧪 Skibidi Scientist II", 1500, 2.50, 1.90, 50),
    ("🧪 Skibidi Scientist III", 1700, 3.20, 2.00, 55),
    ("🧪 Skibidi Scientist IV", 1900, 4.00, 2.10, 60),
    ("🕶 G-Squad I", 2200, 5.00, 2.50, 70),
    ("🕶 G-Squad II", 2500, 6.50, 2.80, 75),
    ("🕶 G-Squad III", 2800, 8.00, 3.20, 80),
    ("🕶 G-Squad IV", 3100, 10.00, 3.60, 90),
    ("👑 G-Toilet I", 3500, 13.00, 4.00, 100),
    ("👑 G-Toilet II", 4000, 15.00, 4.50, 110),
    ("👑 G-Toilet III", 4500, 17.00, 5.00, 120),
    ("👑 G-Toilet IV", 5000, 20.00, 5.50, 135),
    ("🌌 Astro Skibidi I", 5700, 24.00, 6.00, 150),
    ("🌌 Astro Skibidi II", 6500, 28.00, 6.50, 165),
    ("🌌 Astro Skibidi III", 7400, 32.00, 7.00, 180),
    ("🌌 Astro Skibidi IV", 8400, 36.00, 7.50, 200),
    ("🌌 Astro Skibidi V", 9500, 40.00, 8.00, 225),
    ("🌌 Astro Skibidi VI", 10000, 60.00, 9.00, 250),
    ("🌌 Astro Skibidi VII", 15000, 72.00, 10.00, 300),
]

DIFFICULTIES: Dict[str, Tuple[str, str, float, int, int]] = {
    "easy": ("🟢 Easy", "ai_easy_mult", 0.65, -1, 0),
    "med": ("🟡 Medium", "ai_med_mult", 1.0, 0, 5),
    "hard": ("🔴 Hard", "ai_hard_mult", 1.4, 1, 12),
    "nightmare": ("☠️ Nightmare", "ai_nightmare_mult", 1.8, 2, 22),
    "crazy": ("🤯 Crazy", "ai_crazy_mult", 2.5, 3, 35),
}

TG_MODES: Dict[str, str] = {
    "easy": "🟢 Easy",
    "med": "🟡 Medium",
    "hard": "🔴 Hard",
}

BATTLE_MODS: Dict[str, Tuple[str, float, float, int]] = {
    "mod_enemy_hp": ("🔴 1.5x HP врагов (+30%💰/🏆, +8%🦠)", 0.30, 0.30, 8),
    "mod_enemy_stats": ("🔴 1.25x Статы ИИ (+25%💰/🏆, +6%🦠)", 0.25, 0.25, 6),
    "mod_enemy_regen": ("🔴 Реген врагов 5%/ход (+30%💰/🏆, +8%🦠)", 0.30, 0.30, 8),
    "mod_player_hp": ("🟢 1.3x HP вашей колоды (-30%💰)", -0.30, 0.0, 0),
    "mod_player_crit": ("🟢 +20% Крит игрока (-25%💰)", -0.25, 0.0, 0),
}

ADMIN_PERMS: Dict[str, str] = {
    "manage_cards": "🃏 Карты (создание/редактор/удаление/старт)",
    "manage_rarities": "🌟 Редкости (создание/редактор/удаление)",
    "manage_crates": "📦 Крейты (создание/редактор/шансы)",
    "manage_currencies": "🪙 Валюты и дроп из боёв",
    "manage_events": "🎉 Ивенты, Штабы HQ, Промокоды и Логи",
    "manage_settings": "🎛 Настройки баланса и цен Геймпассов",
    "manage_bosses": "👹 Мировой Босс (спавн, награды, анонс)",
    "manage_economy": "💰 Выдача ресурсов, карт и Геймпассов",
    "manage_users": "👥 Игроки и баны",
    "broadcast": "📢 Рассылка",
    "sign_admin": "👑 Админ-сигна (+10% ATK/HP)",
    "manage_child_bots": "🤖 Управление дочерними ботами",
    "manage_admins": "👮 Админы, Партнёры, техработы, БД",
}

ACTIVE_BATTLES: Dict[str, Dict[str, Any]] = {}
USERS_IN_BATTLE: Set[int] = set()
USER_BATTLE_LOCKS: Dict[int, asyncio.Lock] = {}
USER_LAST_BATTLE_TS: Dict[int, float] = {}
ACTIVE_TRADES: Dict[str, Dict[str, Any]] = {}
MAIN_BOT: Optional[Bot] = None
MAIN_DP: Optional[Dispatcher] = None

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("skibidi_cards")


def get_user_battle_lock(uid: int) -> asyncio.Lock:
    lock = USER_BATTLE_LOCKS.get(uid)
    if lock is None:
        lock = asyncio.Lock()
        USER_BATTLE_LOCKS[uid] = lock
    return lock


def cfg_float(k: str) -> float:
    try:
        return float(GAME_SETTINGS.get(k, DEFAULT_SETTINGS[k]))
    except (ValueError, TypeError):
        return float(DEFAULT_SETTINGS[k])


def cfg_int(k: str) -> int:
    try:
        return int(float(GAME_SETTINGS.get(k, DEFAULT_SETTINGS[k])))
    except (ValueError, TypeError):
        return int(float(DEFAULT_SETTINGS[k]))


def cfg_id_list(k: str) -> List[int]:
    raw = GAME_SETTINGS.get(k, DEFAULT_SETTINGS.get(k, "[]"))
    try:
        arr = json.loads(raw)
        if isinstance(arr, list):
            return [int(x) for x in arr]
    except Exception:
        pass
    return []


def get_gamepass_price(pass_key: str) -> int:
    if pass_key not in GAMEPASSES:
        return 999999
    return max(1, cfg_int(GAMEPASSES[pass_key][2]))


def parse_float(raw: Optional[str]) -> float:
    s = (raw or "").strip().replace("%", "").replace("x", "").replace("х", "").replace(",", ".").strip()
    val = float(s)
    if val != val or val in (float("inf"), float("-inf")):
        raise ValueError("Invalid float")
    return val


def get_rarity(key: str) -> Dict[str, Any]:
    if key in RARITIES_CACHE:
        return RARITIES_CACHE[key]
    return {"key": key, "name": key.capitalize(), "emoji": "⚪️", "weight": 1, "infect_chance": 1.0, "has_serial": 0}


def sorted_rarities(reverse: bool = False) -> List[Dict[str, Any]]:
    return sorted(RARITIES_CACHE.values(), key=lambda r: (r["weight"], r["name"]), reverse=reverse)


def get_active_events() -> Tuple[float, int, float, int]:
    now = int(time.time())
    l_end = cfg_int("luck_event_end")
    c_end = cfg_int("coin_event_end")
    l_mult = cfg_float("luck_event_mult") if l_end > now else 1.0
    c_mult = cfg_float("coin_event_mult") if c_end > now else 1.0
    return l_mult, max(0, l_end - now), c_mult, max(0, c_end - now)


def get_rank_info(trophies: int) -> Tuple[int, str, float, float, int]:
    res = (0, SKIBIDI_RANKS[0][0], SKIBIDI_RANKS[0][2], SKIBIDI_RANKS[0][3], SKIBIDI_RANKS[0][4])
    for idx, (name, req, dm, rm, ib) in enumerate(SKIBIDI_RANKS):
        if trophies >= req:
            res = (idx, name, dm, rm, ib)
        else:
            break
    return res


def get_parasite_info(p_key: str) -> Tuple[str, str, int, float]:
    name, col = PARASITES[p_key]
    return name, col, cfg_int(f"p_{p_key}_price"), cfg_float(f"p_{p_key}_bonus")


def get_user_unlocked_nodes(u: Optional[Dict[str, Any]]) -> Set[str]:
    if not u:
        return set()
    try:
        arr = json.loads(u.get("tree_json") or "[]")
        if isinstance(arr, list):
            return {str(x) for x in arr if str(x) in UPGRADE_TREE_NODES}
    except Exception:
        pass
    return set()


def get_user_tree_bonuses(u: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    unlocked = get_user_unlocked_nodes(u)
    luck = 1.0
    infect = 1.0
    coins = 1.0
    speed = 1.0
    slot1_actions = 1
    for nk in unlocked:
        nd = UPGRADE_TREE_NODES.get(nk)
        if not nd:
            continue
        br = nd["branch"]
        val = nd["val"]
        if br == "luck":
            luck = max(luck, float(val))
        elif br == "infect":
            infect = max(infect, float(val))
        elif br == "coins":
            coins = max(coins, float(val))
        elif br == "speed":
            speed = max(speed, float(val))
        elif br == "actions":
            slot1_actions = max(slot1_actions, int(val))
    return {
        "luck": luck,
        "infect": infect,
        "coins": coins,
        "speed": speed,
        "slot1_actions": slot1_actions,
        "unlocked": unlocked,
    }


def get_available_tree_nodes(unlocked: Set[str]) -> List[str]:
    avail: List[str] = []
    for nk, nd in UPGRADE_TREE_NODES.items():
        if nk in unlocked:
            continue
        req = nd["req"]
        if req is None or req in unlocked:
            avail.append(nk)
    return avail


def get_user_crate_autosell(u: Optional[Dict[str, Any]], crate_id: int) -> Set[int]:
    if not u:
        return set()
    try:
        raw = json.loads(u.get("autosell_json") or "{}")
        if isinstance(raw, dict):
            arr = raw.get(str(crate_id), [])
            if isinstance(arr, list):
                return {int(x) for x in arr}
    except Exception:
        pass
    return set()


def calc_infect_chance(base: float, bonus_pct: float, infect_mult: float = 1.0) -> float:
    return min(95.0, round(float(base) * (1.0 + float(bonus_pct) / 100.0) * float(infect_mult), 6))


def calc_crate_luck(event_luck: float, tree_luck: float, gp_lucky: Any = 1.0) -> float:
    """
    Аддитивный расчёт удачи для крейтов:
    1.0 + (Ивент - 1.0) + (Дерево - 1.0) + (Double Lucky - 1.0).
    Пример: Дерево x1.5 (+0.5) + 🎫 Double Lucky x2 (+1.0) = ровно x2.5!
    """
    gp_val = 2.0 if gp_lucky is True else (1.0 if gp_lucky is False else float(gp_lucky))
    bonus = (
        max(0.0, float(event_luck) - 1.0)
        + max(0.0, float(tree_luck) - 1.0)
        + max(0.0, gp_val - 1.0)
    )
    return round(1.0 + bonus, 4)


def calc_crate_probs(
    cards_map: Dict[str, Any],
    all_cards_by_id: Dict[str, Dict[str, Any]],
    luck_mult: float = 1.0,
) -> List[Tuple[Dict[str, Any], float]]:
    """
    Точный расчёт шансов крейта с приоритетом от самых редких карт вниз:
    Ethereal (0.1%) * 2.5 = ровно 0.25%, Mythic (0.7%) * 2.5 = ровно 1.75% и т.д.
    Если суммарный шанс редких тиров превышает 95%, урезается только нижний
    редкий тир, а самые редкие карты сохраняют свой точный множитель.
    """
    raw: List[Tuple[Dict[str, Any], float]] = []
    tot_w = 0.0
    for k, w in cards_map.items():
        co = all_cards_by_id.get(str(k))
        wf = float(w)
        if co and wf > 0:
            raw.append((co, wf))
            tot_w += wf
    if not raw or tot_w <= 0:
        return []

    base_entries: List[Tuple[Dict[str, Any], float]] = [
        (co, (wf / tot_w) * 100.0) for co, wf in raw
    ]
    if luck_mult <= 1.0 or len(base_entries) <= 1:
        return base_entries

    min_rw = min(get_rarity(co["rarity"])["weight"] for co, _ in base_entries)
    rare_items = [(co, p) for co, p in base_entries if get_rarity(co["rarity"])["weight"] > min_rw]
    common_items = [(co, p) for co, p in base_entries if get_rarity(co["rarity"])["weight"] <= min_rw]

    if not rare_items or not common_items:
        avg_p = 100.0 / len(base_entries)
        rare_items = [(co, p) for co, p in base_entries if p < avg_p]
        common_items = [(co, p) for co, p in base_entries if p >= avg_p]

    if not rare_items or not common_items:
        return base_entries

    # Группируем по (вес_редкости DESC, базовый_шанс ASC) — топовые карты получают точный xLuck первыми
    groups: Dict[Tuple[int, float], List[Tuple[Dict[str, Any], float]]] = {}
    for co, p in rare_items:
        rw = int(get_rarity(co["rarity"])["weight"])
        groups.setdefault((rw, round(p, 6)), []).append((co, p))

    max_rare_budget = 95.0
    used_budget = 0.0
    boosted_rare: List[Tuple[Dict[str, Any], float]] = []

    for gk in sorted(groups.keys(), key=lambda x: (-x[0], x[1])):
        entries = groups[gk]
        want_sum = sum(p * luck_mult for _, p in entries)
        rem_budget = max(0.0, max_rare_budget - used_budget)
        if rem_budget <= 0.0:
            for co, _ in entries:
                boosted_rare.append((co, 0.0))
        elif want_sum <= rem_budget + 1e-9:
            for co, p in entries:
                val = round(p * luck_mult, 6)
                boosted_rare.append((co, val))
                used_budget += val
        else:
            scale = rem_budget / want_sum
            for co, p in entries:
                val = round(p * luck_mult * scale, 6)
                boosted_rare.append((co, val))
                used_budget += val

    rem_for_common = max(0.0, 100.0 - used_budget)
    common_base_sum = sum(p for _, p in common_items)
    adjusted_common = [
        (co, round((p / common_base_sum) * rem_for_common, 6) if common_base_sum > 0 else 0.0)
        for co, p in common_items
    ]
    return boosted_rare + adjusted_common


def fmt_pct(v: float) -> str:
    s = f"{float(v):.6f}".rstrip("0").rstrip(".")
    return s or "0"


def fmt_time_left(sec: int) -> str:
    if sec <= 0:
        return "0м"
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}ч {m}м"
    if m > 0:
        return f"{m}м {s}с"
    return f"{s}с"


def xp_needed(level: int) -> float:
    return 0.0 if level >= MAX_CARD_LEVEL else round(45.0 * (level ** 1.35), 1)


def apply_card_xp(level: int, xp: float, gained: float) -> Tuple[int, float, int]:
    if level >= MAX_CARD_LEVEL or gained <= 0:
        return min(level, MAX_CARD_LEVEL), (0.0 if level >= MAX_CARD_LEVEL else xp), 0
    xp = round(xp + gained, 2)
    ups = 0
    while level < MAX_CARD_LEVEL:
        need = xp_needed(level)
        if xp >= need:
            xp = round(xp - need, 2)
            level += 1
            ups += 1
        else:
            break
    if level >= MAX_CARD_LEVEL:
        xp = 0.0
    return level, xp, ups


def current_daily_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def current_weekly_key() -> str:
    iso = datetime.now(timezone.utc).isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


# ==============================================================================
# 1.5 ГЕНЕРАТОР PNG-КАРТИНКИ ДЕРЕВА НАВЫКОВ (PILLOW — 3 СОСТОЯНИЯ УЗЛОВ)
# ==============================================================================

_FONT_CACHE: Dict[int, Any] = {}


def _get_font(size: int) -> Any:
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, size)
                _FONT_CACHE[size] = f
                return f
            except Exception:
                pass
    try:
        f = ImageFont.load_default(size=size)
    except TypeError:
        f = ImageFont.load_default()
    _FONT_CACHE[size] = f
    return f


def _hex_points(cx: float, cy: float, radius: float) -> List[Tuple[float, float]]:
    return [
        (cx + radius * math.cos(math.radians(60 * i)), cy + radius * math.sin(math.radians(60 * i)))
        for i in range(6)
    ]


def _draw_text_outlined(
    draw: ImageDraw.ImageDraw,
    pos: Tuple[float, float],
    text: str,
    font: Any,
    fill: Tuple[int, int, int],
    outline: Tuple[int, int, int] = (18, 18, 22),
    anchor: str = "mm",
    stroke: int = 2,
) -> None:
    x, y = pos
    for dx in range(-stroke, stroke + 1):
        for dy in range(-stroke, stroke + 1):
            if dx != 0 or dy != 0:
                draw.text((x + dx, y + dy), text, font=font, fill=outline, anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _draw_branch_emblem(draw: ImageDraw.ImageDraw, cx: float, cy: float, icon: str, dim: bool) -> None:
    def tone(rgb: Tuple[int, int, int]) -> Tuple[int, int, int]:
        return tuple(max(20, int(c * 0.42)) for c in rgb) if dim else rgb

    if icon == "start":
        draw.rounded_rectangle([cx - 24, cy - 22, cx + 24, cy + 22], radius=10, fill=tone((255, 195, 55)), outline=tone((150, 85, 10)), width=3)
        draw.ellipse([cx - 14, cy - 10, cx - 3, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx + 3, cy - 10, cx + 14, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx - 10, cy - 6, cx - 5, cy + 1], fill=(20, 20, 35))
        draw.ellipse([cx + 5, cy - 6, cx + 10, cy + 1], fill=(20, 20, 35))
        draw.arc([cx - 8, cy + 4, cx + 8, cy + 14], start=15, end=165, fill=(40, 25, 10), width=3)
    elif icon == "luck":
        draw.arc([cx - 20, cy - 18, cx + 20, cy + 22], start=330, end=210, fill=tone((235, 175, 25)), width=9)
        draw.arc([cx - 20, cy - 18, cx + 20, cy + 22], start=330, end=210, fill=tone((255, 225, 95)), width=4)
    elif icon == "coins":
        draw.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=tone((255, 205, 35)), outline=tone((150, 105, 10)), width=3)
        draw.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], outline=tone((200, 145, 20)), width=2)
        _draw_text_outlined(draw, (cx, cy + 1), "$", _get_font(22), tone((255, 245, 170)), stroke=1)
    elif icon == "infect":
        draw.ellipse([cx - 19, cy - 15, cx + 19, cy + 19], fill=tone((48, 48, 56)), outline=tone((20, 20, 25)), width=3)
        for ox, oy in ((-8, -4), (8, -4), (0, 6), (-12, 8), (12, 8)):
            draw.ellipse([cx + ox - 4, cy + oy - 4, cx + ox + 4, cy + oy + 4], fill=tone((235, 35, 35)))
    elif icon == "speed":
        bolt = [(cx + 4, cy - 24), (cx - 14, cy + 2), (cx - 1, cy + 2), (cx - 6, cy + 24), (cx + 15, cy - 3), (cx + 1, cy - 3)]
        draw.polygon(bolt, fill=tone((65, 205, 255)), outline=tone((15, 60, 120)))
    elif icon == "actions":
        draw.polygon([(cx - 18, cy + 16), (cx + 12, cy - 18), (cx + 18, cy - 12), (cx - 12, cy + 20)], fill=tone((220, 235, 255)), outline=tone((40, 20, 80)))
        draw.polygon([(cx + 18, cy + 16), (cx - 12, cy - 18), (cx - 18, cy - 12), (cx + 12, cy + 20)], fill=tone((145, 220, 255)), outline=tone((40, 20, 80)))


def _draw_padlock(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    draw.arc([cx - 10, cy - 18, cx + 10, cy + 2], start=180, end=360, fill=(235, 205, 95), width=4)
    draw.rounded_rectangle([cx - 13, cy - 7, cx + 13, cy + 14], radius=4, fill=(245, 195, 45), outline=(45, 30, 10), width=2)
    draw.ellipse([cx - 3, cy - 1, cx + 3, cy + 5], fill=(45, 30, 10))
    draw.rectangle([cx - 1, cy + 4, cx + 1, cy + 10], fill=(45, 30, 10))


def _draw_gem_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float = 10) -> None:
    pts = [(cx, cy - r), (cx + r * 0.78, cy), (cx, cy + r), (cx - r * 0.78, cy)]
    draw.polygon(pts, fill=(75, 225, 255), outline=(15, 75, 125))
    inner = [(cx, cy - r * 0.55), (cx + r * 0.4, cy), (cx, cy + r * 0.55), (cx - r * 0.4, cy)]
    draw.polygon(inner, fill=(175, 245, 255))


def render_upgrade_tree_image(u: Dict[str, Any]) -> bytes:
    w, h = 1420, 740
    img = Image.new("RGB", (w, h), (235, 160, 26))
    draw = ImageDraw.Draw(img)

    for y in range(0, h, 4):
        ratio = y / h
        r = int(242 - 22 * ratio)
        g = int(172 - 26 * ratio)
        b = int(34 - 14 * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b), width=4)

    for gx in range(30, w, 110):
        for gy in range(30, h, 110):
            draw.polygon(_hex_points(gx, gy, 24), outline=(218, 146, 20))

    unlocked = get_user_unlocked_nodes(u)
    available = set(get_available_tree_nodes(unlocked))

    origin_x = 710.0
    origin_y = 445.0
    scale_x = 110.0
    scale_y = 104.0
    hex_r = 56.0

    def node_xy(nk: str) -> Tuple[float, float]:
        gx, gy = UPGRADE_TREE_NODES[nk]["pos"]
        return (origin_x + gx * scale_x, origin_y + gy * scale_y)

    for nk, nd in UPGRADE_TREE_NODES.items():
        req = nd["req"]
        if not req:
            continue
        x1, y1 = node_xy(req)
        x2, y2 = node_xy(nk)
        if nk in unlocked:
            line_col = (255, 248, 175)
            lw = 8
        elif nk in available:
            line_col = (255, 225, 115)
            lw = 6
        else:
            line_col = (125, 82, 18)
            lw = 5
        draw.line([(x1, y1), (x2, y2)], fill=(35, 22, 10), width=lw + 4)
        draw.line([(x1, y1), (x2, y2)], fill=line_col, width=lw)

    f_title = _get_font(17)
    f_cost = _get_font(15)
    f_hdr = _get_font(28)
    f_bal = _get_font(22)
    f_sub = _get_font(16)

    _draw_text_outlined(draw, (32, 34), "UPGRADE TREE", f_hdr, (255, 255, 255), anchor="lm", stroke=3)
    _draw_text_outlined(
        draw,
        (32, 66),
        f"Unlocked: {len(unlocked)} / {len(UPGRADE_TREE_NODES)}",
        f_sub,
        (255, 244, 195),
        anchor="lm",
        stroke=2,
    )

    draw.rounded_rectangle([w - 300, 18, w - 22, 62], radius=16, fill=(185, 128, 18), outline=(55, 35, 10), width=3)
    draw.ellipse([w - 290, 26, w - 262, 54], fill=(255, 208, 35), outline=(120, 80, 10), width=2)
    _draw_text_outlined(draw, (w - 276, 40), "$", _get_font(17), (255, 250, 200), stroke=1)
    _draw_text_outlined(draw, (w - 145, 40), f"{u.get('coins', 0):,} Coins", f_bal, (255, 255, 255), stroke=2)

    draw.rounded_rectangle([w - 300, 72, w - 22, 116], radius=16, fill=(24, 118, 168), outline=(14, 48, 76), width=3)
    _draw_gem_icon(draw, w - 276, 94, 13)
    _draw_text_outlined(draw, (w - 145, 94), f"{u.get('gems', 0):,} Gems", f_bal, (255, 255, 255), stroke=2)

    for nk, nd in UPGRADE_TREE_NODES.items():
        cx, cy = node_xy(nk)
        is_unlocked = nk in unlocked
        is_avail = nk in available
        base_col = nd["color"]
        rim_col = nd["rim"]

        if is_unlocked:
            fill_col = base_col
            inner_col = tuple(min(255, int(c * 1.12)) for c in base_col)
            out_col = (24, 24, 28)
            dim = False
        elif is_avail:
            draw.polygon(_hex_points(cx, cy, hex_r + 6), fill=(255, 250, 190))
            fill_col = base_col
            inner_col = rim_col
            out_col = (255, 255, 255)
            dim = False
        else:
            fill_col = tuple(max(18, int(c * 0.30)) for c in base_col)
            inner_col = tuple(max(14, int(c * 0.22)) for c in base_col)
            out_col = (20, 20, 24)
            dim = True

        draw.polygon(_hex_points(cx, cy, hex_r + 2), fill=out_col)
        draw.polygon(_hex_points(cx, cy, hex_r - 2), fill=fill_col)
        draw.polygon(_hex_points(cx, cy, hex_r - 9), fill=inner_col)

        _draw_branch_emblem(draw, cx, cy + 2, nd["icon"], dim=dim)

        if not is_unlocked and not is_avail:
            _draw_padlock(draw, cx, cy + 4)

        title_col = (255, 255, 255) if (is_unlocked or is_avail) else (200, 200, 205)
        _draw_text_outlined(draw, (cx, cy - 30), nd["title"], f_title, title_col, stroke=2)

        if is_unlocked:
            _draw_text_outlined(draw, (cx, cy + 32), "OWNED", f_cost, (170, 255, 165), stroke=2)
        else:
            cost_txt = "FREE" if nd["cost"] == 0 else f"{nd['cost']} Gems"
            cost_col = (95, 245, 255) if is_avail else (115, 195, 225)
            _draw_text_outlined(draw, (cx, cy + 32), cost_txt, f_cost, cost_col, stroke=2)

    draw.rounded_rectangle([24, h - 54, w - 24, h - 14], radius=12, fill=(38, 26, 12), outline=(145, 95, 22), width=2)
    _draw_text_outlined(
        draw,
        (w / 2, h - 34),
        "TOP: Slot #1 Multi-Action  |  LEFT: Crate Luck & Infect Luck  |  RIGHT: Coins & Speed",
        f_sub,
        (255, 238, 185),
        stroke=1,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ==============================================================================
# 2. БАЗА ДАННЫХ v3.2 (ДЕНОМИНАЦИЯ ÷10, ГЕЙМПАССЫ, ТРЕЙД ПЛАЗА, БОСС, ПРОМОКОДЫ)
# ==============================================================================

class Database:
    def __init__(self, path: str):
        self.path = path

    async def init(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT DEFAULT '',
                    full_name TEXT DEFAULT 'Игрок',
                    coins INTEGER DEFAULT {INITIAL_COINS},
                    gems INTEGER DEFAULT 0,
                    tree_json TEXT DEFAULT '[]',
                    autosell_json TEXT DEFAULT '{{}}',
                    trophies INTEGER DEFAULT 0,
                    p_common INTEGER DEFAULT 2,
                    p_upgraded INTEGER DEFAULT 0,
                    p_elite INTEGER DEFAULT 0,
                    armed_parasite TEXT DEFAULT 'none',
                    wins INTEGER DEFAULT 0,
                    losses INTEGER DEFAULT 0,
                    total_damage REAL DEFAULT 0,
                    infections_success INTEGER DEFAULT 0,
                    pity_bonus INTEGER DEFAULT 0,
                    daily_streak INTEGER DEFAULT 0,
                    last_daily INTEGER DEFAULT 0,
                    is_banned INTEGER DEFAULT 0,
                    created_at INTEGER DEFAULT 0,
                    mod_enemy_hp INTEGER DEFAULT 0,
                    mod_enemy_stats INTEGER DEFAULT 0,
                    mod_enemy_regen INTEGER DEFAULT 0,
                    mod_player_hp INTEGER DEFAULT 0,
                    mod_player_crit INTEGER DEFAULT 0,
                    in_event_mode INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS gamepass_vouchers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    pass_key TEXT NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS user_active_passes (
                    user_id INTEGER NOT NULL,
                    pass_key TEXT NOT NULL,
                    activated_at INTEGER DEFAULT 0,
                    PRIMARY KEY (user_id, pass_key)
                );

                CREATE TABLE IF NOT EXISTS plaza_booths (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id INTEGER NOT NULL,
                    item_type TEXT NOT NULL DEFAULT 'card',
                    inv_id INTEGER DEFAULT 0,
                    voucher_id INTEGER DEFAULT 0,
                    currency TEXT NOT NULL DEFAULT 'coins',
                    price INTEGER NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS trade_board (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    offer_text TEXT NOT NULL,
                    want_text TEXT NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS promocodes (
                    code TEXT PRIMARY KEY,
                    reward_type TEXT NOT NULL,
                    reward_val TEXT NOT NULL,
                    reward_qty INTEGER DEFAULT 1,
                    max_uses INTEGER DEFAULT 0,
                    used_count INTEGER DEFAULT 0,
                    expires_at INTEGER DEFAULT 0,
                    active INTEGER DEFAULT 1,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS promo_uses (
                    code TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    used_at INTEGER DEFAULT 0,
                    PRIMARY KEY (code, user_id)
                );

                CREATE TABLE IF NOT EXISTS hq_enemies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    zone TEXT NOT NULL,
                    name TEXT NOT NULL,
                    rarity TEXT DEFAULT 'epic',
                    class_type TEXT DEFAULT 'Single',
                    hp INTEGER NOT NULL,
                    atk INTEGER NOT NULL,
                    booster_dmg_mult REAL DEFAULT 1.15,
                    booster_hp_mult REAL DEFAULT 1.15
                );

                CREATE TABLE IF NOT EXISTS hq_stages (
                    zone TEXT NOT NULL,
                    diff TEXT NOT NULL,
                    enemy_ids_json TEXT DEFAULT '[]',
                    team_size INTEGER DEFAULT 3,
                    stat_mult REAL DEFAULT 1.0,
                    reward_card_id INTEGER DEFAULT 0,
                    infect_chance REAL DEFAULT 5.0,
                    coins_min INTEGER DEFAULT 50,
                    coins_max INTEGER DEFAULT 100,
                    gems_min INTEGER DEFAULT 2,
                    gems_max INTEGER DEFAULT 5,
                    trophies_win INTEGER DEFAULT 8,
                    trophies_lose INTEGER DEFAULT 3,
                    PRIMARY KEY (zone, diff)
                );

                CREATE TABLE IF NOT EXISTS user_quests (
                    user_id INTEGER NOT NULL,
                    period_type TEXT NOT NULL,
                    period_key TEXT NOT NULL,
                    quest_key TEXT NOT NULL,
                    progress INTEGER DEFAULT 0,
                    claimed INTEGER DEFAULT 0,
                    PRIMARY KEY (user_id, period_type, period_key, quest_key)
                );

                CREATE TABLE IF NOT EXISTS update_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS rarities (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    emoji TEXT DEFAULT '⚪️',
                    weight INTEGER DEFAULT 1,
                    infect_chance REAL DEFAULT 1.0,
                    has_serial INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS child_bots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER NOT NULL,
                    token TEXT NOT NULL UNIQUE,
                    bot_id INTEGER DEFAULT 0,
                    username TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 1,
                    is_banned INTEGER DEFAULT 0,
                    updates_count INTEGER DEFAULT 0,
                    last_error TEXT DEFAULT '',
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS admins (
                    user_id INTEGER PRIMARY KEY,
                    added_by INTEGER DEFAULT 0,
                    perms_json TEXT DEFAULT '{{}}',
                    added_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS signers (
                    user_id INTEGER PRIMARY KEY,
                    role TEXT DEFAULT 'partner',
                    added_by INTEGER DEFAULT 0,
                    added_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS currencies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    drop_in_battles INTEGER DEFAULT 0,
                    drop_chance REAL DEFAULT 10.0,
                    drop_min INTEGER DEFAULT 1,
                    drop_max INTEGER DEFAULT 5
                );

                CREATE TABLE IF NOT EXISTS user_currencies (
                    user_id INTEGER NOT NULL,
                    currency_id INTEGER NOT NULL,
                    amount INTEGER DEFAULT 0,
                    PRIMARY KEY (user_id, currency_id)
                );

                CREATE TABLE IF NOT EXISTS cards (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    faction TEXT DEFAULT 'skibidi',
                    rarity TEXT DEFAULT 'common',
                    class_type TEXT DEFAULT 'Single',
                    hp INTEGER NOT NULL,
                    atk INTEGER NOT NULL,
                    booster_dmg_mult REAL DEFAULT 1.15,
                    booster_hp_mult REAL DEFAULT 1.15,
                    hide_from_ai INTEGER DEFAULT 0,
                    description TEXT DEFAULT '',
                    photo_id TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS inventory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    card_id INTEGER NOT NULL,
                    level INTEGER DEFAULT 1,
                    xp REAL DEFAULT 0,
                    is_shiny INTEGER DEFAULT 0,
                    is_infected INTEGER DEFAULT 0,
                    serial_number INTEGER DEFAULT 0,
                    sign_type TEXT DEFAULT 'none',
                    signed_by TEXT DEFAULT '',
                    equip_slot INTEGER DEFAULT 0,
                    acquired_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS user_discovered (
                    user_id INTEGER NOT NULL,
                    card_id INTEGER NOT NULL,
                    PRIMARY KEY (user_id, card_id)
                );

                CREATE TABLE IF NOT EXISTS crates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    currency_id INTEGER DEFAULT 0,
                    price INTEGER NOT NULL,
                    cards_json TEXT DEFAULT '{{}}',
                    photo_id TEXT DEFAULT '',
                    active INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS market (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id INTEGER NOT NULL,
                    inv_id INTEGER NOT NULL UNIQUE,
                    price INTEGER NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS world_boss (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    card_id INTEGER NOT NULL,
                    max_hp INTEGER NOT NULL,
                    current_hp INTEGER NOT NULL,
                    active INTEGER DEFAULT 1,
                    created_at INTEGER DEFAULT 0,
                    weakness_class TEXT DEFAULT '',
                    shield_max INTEGER DEFAULT 0,
                    shield_hp INTEGER DEFAULT 0,
                    shield_triggered INTEGER DEFAULT 0,
                    combo_count INTEGER DEFAULT 0,
                    last_server_hit INTEGER DEFAULT 0,
                    milestones_json TEXT DEFAULT '[]',
                    expires_at INTEGER DEFAULT 0,
                    reward_top1_coins INTEGER DEFAULT 1500,
                    reward_top2_coins INTEGER DEFAULT 1000,
                    reward_top3_coins INTEGER DEFAULT 650,
                    reward_top1_gems INTEGER DEFAULT 80,
                    reward_top2_gems INTEGER DEFAULT 50,
                    reward_top3_gems INTEGER DEFAULT 30,
                    last_hit_coins INTEGER DEFAULT 500,
                    last_hit_gems INTEGER DEFAULT 25,
                    drop_chance REAL DEFAULT 5.0,
                    status TEXT DEFAULT 'active',
                    top1_uid INTEGER DEFAULT 0,
                    top1_name TEXT DEFAULT '',
                    top1_dmg REAL DEFAULT 0,
                    last_hit_uid INTEGER DEFAULT 0,
                    last_hit_name TEXT DEFAULT '',
                    ended_at INTEGER DEFAULT 0,
                    recent_hits_json TEXT DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS world_boss_hits (
                    boss_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    damage REAL DEFAULT 0,
                    last_hit INTEGER DEFAULT 0,
                    stun_until INTEGER DEFAULT 0,
                    PRIMARY KEY (boss_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS admin_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER,
                    action TEXT,
                    created_at INTEGER
                );
                """
            )
            await self._auto_migrate(conn)
            await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) SELECT DISTINCT user_id, card_id FROM inventory")
            for k, v in DEFAULT_SETTINGS.items():
                await conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

            # Одноразовая миграция v3.2: деноминация гемов ÷10 + нерф дропа гемов + перенос старых лотов market в plaza_booths
            v32_flag = await (await conn.execute("SELECT value FROM settings WHERE key = 'v32_gems_denominated'")).fetchone()
            if not v32_flag or str(v32_flag["value"]) != "1":
                await conn.execute(
                    "UPDATE users SET gems = CASE WHEN gems > 0 THEN MAX(10, gems / 10) ELSE 0 END"
                )
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_chance_pct', '25.0')")
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_min', '3')")
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_max', '8')")
                for dk, (gmn, gmx) in HQ_V32_GEMS_BY_DIFF.items():
                    await conn.execute("UPDATE hq_stages SET gems_min = ?, gems_max = ? WHERE diff = ?", (gmn, gmx, dk))
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('v32_gems_denominated', '1')")
                logger.info("💎 Проведена одноразовая деноминация гемов ÷10 и ребаланс дропа гемов v3.2!")

            # Переносим старые лоты из таблицы market в plaza_booths (если есть), чтобы не потерять ни одного лота
            old_mkt = await (await conn.execute("SELECT * FROM market")).fetchall()
            if old_mkt:
                for lot in old_mkt:
                    ex_b = await (await conn.execute(
                        "SELECT 1 FROM plaza_booths WHERE item_type = 'card' AND inv_id = ?",
                        (lot["inv_id"],),
                    )).fetchone()
                    if not ex_b:
                        await conn.execute(
                            "INSERT INTO plaza_booths (seller_id, item_type, inv_id, voucher_id, currency, price, created_at) VALUES (?, 'card', ?, 0, 'coins', ?, ?)",
                            (lot["seller_id"], lot["inv_id"], lot["price"], lot["created_at"]),
                        )
                await conn.execute("DELETE FROM market")

            r_cnt = (await (await conn.execute("SELECT COUNT(*) FROM rarities")).fetchone())[0]
            if r_cnt == 0:
                for rk, rn, re_, rw, rich, rser in DEFAULT_RARITIES:
                    await conn.execute(
                        "INSERT OR IGNORE INTO rarities (key, name, emoji, weight, infect_chance, has_serial) VALUES (?, ?, ?, ?, ?, ?)",
                        (rk, rn, re_, rw, rich, rser),
                    )

            now = int(time.time())
            for idx, (ver, title, body) in enumerate(INITIAL_UPDATE_LOGS):
                ex_ul = await (await conn.execute("SELECT 1 FROM update_logs WHERE LOWER(version) = LOWER(?) LIMIT 1", (ver,))).fetchone()
                if not ex_ul:
                    await conn.execute(
                        "INSERT INTO update_logs (version, title, body, created_at) VALUES (?, ?, ?, ?)",
                        (ver, title, body, now - (len(INITIAL_UPDATE_LOGS) - idx) * 60),
                    )

            cur_row = await (await conn.execute(
                "SELECT id FROM currencies WHERE LOWER(name) LIKE '%turkey legs%' LIMIT 1"
            )).fetchone()
            if not cur_row:
                c_ins = await conn.execute(
                    "INSERT INTO currencies (name, drop_in_battles, drop_chance, drop_min, drop_max) VALUES (?, 0, 0.0, 1, 1)",
                    ("🍗 Turkey Legs",),
                )
                tg_cur_id = c_ins.lastrowid
            else:
                tg_cur_id = cur_row[0]

            saved_tg_cur = await (await conn.execute("SELECT value FROM settings WHERE key = 'tg_currency_id'")).fetchone()
            if not saved_tg_cur or str(saved_tg_cur[0]) in ("0", ""):
                await conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('tg_currency_id', ?)",
                    (str(tg_cur_id),),
                )

            infected_ids_by_name: Dict[str, int] = {}
            for spec in DEFAULT_INFECTED_AGENTS:
                ex_c = await (await conn.execute("SELECT id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (spec["name"],))).fetchone()
                if ex_c:
                    infected_ids_by_name[spec["name"]] = int(ex_c["id"])
                else:
                    ins_c = await conn.execute(
                        """
                        INSERT INTO cards
                            (name, faction, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult, hide_from_ai, description, photo_id)
                        VALUES (?, ?, ?, ?, ?, ?, 1.15, 1.15, 1, ?, '')
                        """,
                        (spec["name"], spec["faction"], spec["rarity"], spec["class_type"], spec["hp"], spec["atk"], spec["description"]),
                    )
                    infected_ids_by_name[spec["name"]] = int(ins_c.lastrowid)

            hq_en_cnt = (await (await conn.execute("SELECT COUNT(*) FROM hq_enemies")).fetchone())[0]
            if hq_en_cnt == 0:
                for en in DEFAULT_HQ_ENEMIES:
                    await conn.execute(
                        "INSERT INTO hq_enemies (zone, name, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult) VALUES (?, ?, ?, ?, ?, ?, 1.15, 1.15)",
                        (en["zone"], en["name"], en["rarity"], en["class_type"], en["hp"], en["atk"]),
                    )

            hq_en_rows = await (await conn.execute("SELECT id, zone, name FROM hq_enemies")).fetchall()
            hq_en_map: Dict[Tuple[str, str], int] = {(r["zone"], r["name"].lower()): int(r["id"]) for r in hq_en_rows}

            for z, df, en_names, tsz, smult, rew_name, inf_ch, cmin, cmax, gmin, gmax, trw, trl in DEFAULT_HQ_STAGE_SPECS:
                ex_st = await (await conn.execute("SELECT 1 FROM hq_stages WHERE zone = ? AND diff = ?", (z, df))).fetchone()
                if not ex_st:
                    eids = [hq_en_map[(z, nm.lower())] for nm in en_names if (z, nm.lower()) in hq_en_map]
                    rew_cid = infected_ids_by_name.get(rew_name, 0)
                    await conn.execute(
                        """
                        INSERT INTO hq_stages
                            (zone, diff, enemy_ids_json, team_size, stat_mult, reward_card_id, infect_chance,
                             coins_min, coins_max, gems_min, gems_max, trophies_win, trophies_lose)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (z, df, json.dumps(eids), tsz, smult, rew_cid, inf_ch, cmin, cmax, gmin, gmax, trw, trl),
                    )

            tg_defaults = [
                ("tg_inf_card_easy", ["infected chef cameraman"]),
                ("tg_inf_card_med", ["infected waiter speakerman"]),
                ("tg_inf_card_hard", ["infected turkey titan cameraman"]),
            ]
            for skey, candidates in tg_defaults:
                srow = await (await conn.execute("SELECT value FROM settings WHERE key = ?", (skey,))).fetchone()
                if not srow or str(srow["value"]) in ("0", ""):
                    found_cid = 0
                    for cname in candidates:
                        cr = await (await conn.execute("SELECT id FROM cards WHERE LOWER(name) = ? LIMIT 1", (cname,))).fetchone()
                        if cr:
                            found_cid = int(cr["id"])
                            break
                    if found_cid > 0:
                        await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (skey, str(found_cid)))

            await conn.commit()

        await self.reload_settings()
        await self.reload_rarities()

    async def _auto_migrate(self, conn: aiosqlite.Connection) -> None:
        expected: Dict[str, List[Tuple[str, str]]] = {
            "users": [
                ("username", "TEXT DEFAULT ''"),
                ("full_name", "TEXT DEFAULT 'Игрок'"),
                ("coins", f"INTEGER DEFAULT {INITIAL_COINS}"),
                ("gems", "INTEGER DEFAULT 0"),
                ("tree_json", "TEXT DEFAULT '[]'"),
                ("autosell_json", "TEXT DEFAULT '{}'"),
                ("trophies", "INTEGER DEFAULT 0"),
                ("p_common", "INTEGER DEFAULT 2"),
                ("p_upgraded", "INTEGER DEFAULT 0"),
                ("p_elite", "INTEGER DEFAULT 0"),
                ("armed_parasite", "TEXT DEFAULT 'none'"),
                ("wins", "INTEGER DEFAULT 0"),
                ("losses", "INTEGER DEFAULT 0"),
                ("total_damage", "REAL DEFAULT 0"),
                ("infections_success", "INTEGER DEFAULT 0"),
                ("pity_bonus", "INTEGER DEFAULT 0"),
                ("daily_streak", "INTEGER DEFAULT 0"),
                ("last_daily", "INTEGER DEFAULT 0"),
                ("is_banned", "INTEGER DEFAULT 0"),
                ("created_at", "INTEGER DEFAULT 0"),
                ("mod_enemy_hp", "INTEGER DEFAULT 0"),
                ("mod_enemy_stats", "INTEGER DEFAULT 0"),
                ("mod_enemy_regen", "INTEGER DEFAULT 0"),
                ("mod_player_hp", "INTEGER DEFAULT 0"),
                ("mod_player_crit", "INTEGER DEFAULT 0"),
                ("in_event_mode", "INTEGER DEFAULT 0"),
            ],
            "world_boss": [
                ("weakness_class", "TEXT DEFAULT ''"),
                ("shield_max", "INTEGER DEFAULT 0"),
                ("shield_hp", "INTEGER DEFAULT 0"),
                ("shield_triggered", "INTEGER DEFAULT 0"),
                ("combo_count", "INTEGER DEFAULT 0"),
                ("last_server_hit", "INTEGER DEFAULT 0"),
                ("milestones_json", "TEXT DEFAULT '[]'"),
                ("expires_at", "INTEGER DEFAULT 0"),
                ("reward_top1_coins", "INTEGER DEFAULT 1500"),
                ("reward_top2_coins", "INTEGER DEFAULT 1000"),
                ("reward_top3_coins", "INTEGER DEFAULT 650"),
                ("reward_top1_gems", "INTEGER DEFAULT 80"),
                ("reward_top2_gems", "INTEGER DEFAULT 50"),
                ("reward_top3_gems", "INTEGER DEFAULT 30"),
                ("last_hit_coins", "INTEGER DEFAULT 500"),
                ("last_hit_gems", "INTEGER DEFAULT 25"),
                ("drop_chance", "REAL DEFAULT 5.0"),
                ("status", "TEXT DEFAULT 'active'"),
                ("top1_uid", "INTEGER DEFAULT 0"),
                ("top1_name", "TEXT DEFAULT ''"),
                ("top1_dmg", "REAL DEFAULT 0"),
                ("last_hit_uid", "INTEGER DEFAULT 0"),
                ("last_hit_name", "TEXT DEFAULT ''"),
                ("ended_at", "INTEGER DEFAULT 0"),
                ("recent_hits_json", "TEXT DEFAULT '[]'"),
            ],
            "world_boss_hits": [
                ("stun_until", "INTEGER DEFAULT 0"),
            ],
            "rarities": [
                ("name", "TEXT DEFAULT 'Common'"),
                ("emoji", "TEXT DEFAULT '⚪️'"),
                ("weight", "INTEGER DEFAULT 1"),
                ("infect_chance", "REAL DEFAULT 1.0"),
                ("has_serial", "INTEGER DEFAULT 0"),
            ],
            "child_bots": [
                ("bot_id", "INTEGER DEFAULT 0"),
                ("username", "TEXT DEFAULT ''"),
                ("title", "TEXT DEFAULT ''"),
                ("is_active", "INTEGER DEFAULT 1"),
                ("is_banned", "INTEGER DEFAULT 0"),
                ("updates_count", "INTEGER DEFAULT 0"),
                ("last_error", "TEXT DEFAULT ''"),
                ("created_at", "INTEGER DEFAULT 0"),
            ],
            "cards": [
                ("faction", "TEXT DEFAULT 'skibidi'"),
                ("rarity", "TEXT DEFAULT 'common'"),
                ("class_type", "TEXT DEFAULT 'Single'"),
                ("booster_dmg_mult", "REAL DEFAULT 1.15"),
                ("booster_hp_mult", "REAL DEFAULT 1.15"),
                ("hide_from_ai", "INTEGER DEFAULT 0"),
                ("description", "TEXT DEFAULT ''"),
                ("photo_id", "TEXT DEFAULT ''"),
            ],
            "inventory": [
                ("level", "INTEGER DEFAULT 1"),
                ("xp", "REAL DEFAULT 0"),
                ("is_shiny", "INTEGER DEFAULT 0"),
                ("is_infected", "INTEGER DEFAULT 0"),
                ("serial_number", "INTEGER DEFAULT 0"),
                ("sign_type", "TEXT DEFAULT 'none'"),
                ("signed_by", "TEXT DEFAULT ''"),
                ("equip_slot", "INTEGER DEFAULT 0"),
                ("acquired_at", "INTEGER DEFAULT 0"),
            ],
            "crates": [
                ("description", "TEXT DEFAULT ''"),
                ("currency_id", "INTEGER DEFAULT 0"),
                ("cards_json", "TEXT DEFAULT '{}'"),
                ("photo_id", "TEXT DEFAULT ''"),
                ("active", "INTEGER DEFAULT 1"),
            ],
            "currencies": [
                ("drop_in_battles", "INTEGER DEFAULT 0"),
                ("drop_chance", "REAL DEFAULT 10.0"),
                ("drop_min", "INTEGER DEFAULT 1"),
                ("drop_max", "INTEGER DEFAULT 5"),
            ],
        }
        for table, cols in expected.items():
            cur = await conn.execute(f"PRAGMA table_info({table})")
            existing = {r[1] for r in await cur.fetchall()}
            for col_name, col_def in cols:
                if col_name not in existing:
                    await conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    async def backup_to_file(self, dst_path: str) -> None:
        async with aiosqlite.connect(self.path) as src:
            async with aiosqlite.connect(dst_path) as dst:
                await src.backup(dst)

    async def reload_settings(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            for k, v in await (await conn.execute("SELECT key, value FROM settings")).fetchall():
                GAME_SETTINGS[k] = str(v)

    async def set_setting(self, key: str, value: str) -> None:
        GAME_SETTINGS[key] = str(value)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
            await conn.commit()

    # -------------------- 🎫 Геймпассы (Ваучеры + Активные) --------------------

    async def get_active_passes(self, uid: int) -> Set[str]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT pass_key FROM user_active_passes WHERE user_id = ?", (uid,)
            )).fetchall()
            return {r[0] for r in rows}

    async def has_pass(self, uid: int, pass_key: str) -> bool:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT 1 FROM user_active_passes WHERE user_id = ? AND pass_key = ?", (uid, pass_key)
            )).fetchone()
            return r is not None

    async def list_vouchers(self, uid: int, only_free: bool = False) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            where = "v.user_id = ?" + (" AND pb.id IS NULL" if only_free else "")
            rows = await (await conn.execute(
                f"""
                SELECT v.id, v.user_id, v.pass_key, v.created_at,
                       pb.id AS booth_id
                FROM gamepass_vouchers v
                LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id
                WHERE {where}
                ORDER BY v.id DESC
                """,
                (uid,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def get_voucher(self, vid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                """
                SELECT v.id, v.user_id, v.pass_key, v.created_at,
                       pb.id AS booth_id
                FROM gamepass_vouchers v
                LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id
                WHERE v.id = ?
                """,
                (vid,),
            )).fetchone()
            return dict(r) if r else None

    async def give_voucher(self, uid: int, pass_key: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)",
                (uid, pass_key, int(time.time())),
            )
            await conn.commit()
            return cur.lastrowid

    async def buy_gamepass_voucher(self, uid: int, pass_key: str) -> Tuple[bool, str, int]:
        if pass_key not in GAMEPASSES:
            return False, "Геймпасс не найден.", 0
        price = get_gamepass_price(pass_key)
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT gems FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or u["gems"] < price:
                return False, f"Недостаточно гемов! Нужно {price:,} 💎 (у вас {u['gems'] if u else 0:,} 💎).", 0
            await conn.execute("UPDATE users SET gems = gems - ? WHERE user_id = ?", (price, uid))
            cur = await conn.execute(
                "INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)",
                (uid, pass_key, int(time.time())),
            )
            await conn.commit()
            return True, f"✅ Куплен ваучер {GAMEPASSES[pass_key][0]}!", cur.lastrowid

    async def activate_voucher(self, uid: int, vid: int) -> Tuple[bool, str]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            v = await (await conn.execute(
                """
                SELECT v.id, v.user_id, v.pass_key, pb.id AS booth_id
                FROM gamepass_vouchers v
                LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id
                WHERE v.id = ?
                """,
                (vid,),
            )).fetchone()
            if not v or v["user_id"] != uid:
                return False, "Ваучер не найден."
            if v["booth_id"]:
                return False, "Сначала снимите ваучер со стенда на Трейд Плазе!"
            pk = v["pass_key"]
            ex = await (await conn.execute(
                "SELECT 1 FROM user_active_passes WHERE user_id = ? AND pass_key = ?", (uid, pk)
            )).fetchone()
            if ex:
                return False, "Этот геймпасс уже активирован на вашем аккаунте! Вы можете продать или обменять ваучер."
            await conn.execute(
                "INSERT INTO user_active_passes (user_id, pass_key, activated_at) VALUES (?, ?, ?)",
                (uid, pk, int(time.time())),
            )
            await conn.execute("DELETE FROM gamepass_vouchers WHERE id = ?", (vid,))
            await conn.commit()
            return True, f"🎉 Геймпасс {GAMEPASSES.get(pk, (pk,))[0]} активирован навсегда!"

    # -------------------- 🏛 Трейд Плаза (Стенды за 💰/💎 + Доска LF/FT) --------------------

    async def list_plaza_booths(self, flt: str = "all") -> List[Dict[str, Any]]:
        order = "pb.price ASC, pb.id DESC" if flt == "cheap" else "pb.id DESC"
        where_parts = []
        if flt == "cards":
            where_parts.append("pb.item_type = 'card'")
        elif flt == "passes":
            where_parts.append("pb.item_type = 'gamepass'")
        elif flt == "coins":
            where_parts.append("pb.currency = 'coins'")
        elif flt == "gems":
            where_parts.append("pb.currency = 'gems'")
        where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                f"""
                SELECT pb.id AS booth_id, pb.seller_id, pb.item_type, pb.inv_id, pb.voucher_id,
                       pb.currency, pb.price, pb.created_at,
                       u.full_name AS seller_name, u.username AS seller_username,
                       i.level, i.xp, i.is_shiny, i.is_infected, i.serial_number, i.sign_type, i.signed_by,
                       c.id AS card_id, c.name AS card_name, c.faction, c.rarity, c.class_type,
                       c.hp, c.atk, c.booster_dmg_mult, c.booster_hp_mult, c.photo_id,
                       gv.pass_key
                FROM plaza_booths pb
                LEFT JOIN users u ON pb.seller_id = u.user_id
                LEFT JOIN inventory i ON pb.item_type = 'card' AND pb.inv_id = i.id
                LEFT JOIN cards c ON i.card_id = c.id
                LEFT JOIN gamepass_vouchers gv ON pb.item_type = 'gamepass' AND pb.voucher_id = gv.id
                {where_sql}
                ORDER BY {order}
                """
            )).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                if d["item_type"] == "card" and not d.get("card_name"):
                    continue
                if d["item_type"] == "gamepass" and not d.get("pass_key"):
                    continue
                out.append(d)
            return out

    async def get_plaza_booth(self, booth_id: int) -> Optional[Dict[str, Any]]:
        lots = await self.list_plaza_booths("all")
        return next((x for x in lots if x["booth_id"] == booth_id), None)

    async def create_plaza_card_booth(self, seller_id: int, inv_id: int, currency: str, price: int) -> None:
        cur_val = "gems" if currency == "gems" else "coins"
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE inventory SET equip_slot = 0 WHERE id = ?", (inv_id,))
            await conn.execute(
                "INSERT INTO plaza_booths (seller_id, item_type, inv_id, voucher_id, currency, price, created_at) VALUES (?, 'card', ?, 0, ?, ?, ?)",
                (seller_id, inv_id, cur_val, price, int(time.time())),
            )
            await conn.commit()

    async def create_plaza_pass_booth(self, seller_id: int, voucher_id: int, currency: str, price: int) -> None:
        cur_val = "gems" if currency == "gems" else "coins"
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO plaza_booths (seller_id, item_type, inv_id, voucher_id, currency, price, created_at) VALUES (?, 'gamepass', 0, ?, ?, ?, ?)",
                (seller_id, voucher_id, cur_val, price, int(time.time())),
            )
            await conn.commit()

    async def buy_plaza_booth(self, booth_id: int, buyer_id: int) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        comm_pct = max(0, min(50, cfg_int("market_comm_pct")))
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            lot = await (await conn.execute("SELECT * FROM plaza_booths WHERE id = ?", (booth_id,))).fetchone()
            if not lot:
                return False, "Стенд уже куплен или снят.", None
            if lot["seller_id"] == buyer_id:
                return False, "Нельзя купить свой собственный стенд.", None

            cur_col = "gems" if lot["currency"] == "gems" else "coins"
            cur_ico = "💎" if cur_col == "gems" else "💰"
            buyer = await (await conn.execute(f"SELECT {cur_col} FROM users WHERE user_id = ?", (buyer_id,))).fetchone()
            if not buyer or buyer[cur_col] < lot["price"]:
                return False, f"Недостаточно средств! Нужно {lot['price']:,} {cur_ico}.", None

            item_title = ""
            if lot["item_type"] == "card":
                inv_r = await (await conn.execute(
                    "SELECT i.user_id, i.card_id, c.name FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?",
                    (lot["inv_id"],),
                )).fetchone()
                if not inv_r or inv_r["user_id"] != lot["seller_id"]:
                    await conn.execute("DELETE FROM plaza_booths WHERE id = ?", (booth_id,))
                    await conn.commit()
                    return False, "Карта больше не принадлежит продавцу.", None
                item_title = inv_r["name"]
                await conn.execute("UPDATE inventory SET user_id = ?, equip_slot = 0 WHERE id = ?", (buyer_id, lot["inv_id"]))
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (buyer_id, inv_r["card_id"]))
            else:
                v_r = await (await conn.execute(
                    "SELECT user_id, pass_key FROM gamepass_vouchers WHERE id = ?", (lot["voucher_id"],)
                )).fetchone()
                if not v_r or v_r["user_id"] != lot["seller_id"]:
                    await conn.execute("DELETE FROM plaza_booths WHERE id = ?", (booth_id,))
                    await conn.commit()
                    return False, "Ваучер больше не принадлежит продавцу.", None
                item_title = GAMEPASSES.get(v_r["pass_key"], (v_r["pass_key"],))[0]
                await conn.execute("UPDATE gamepass_vouchers SET user_id = ? WHERE id = ?", (buyer_id, lot["voucher_id"]))

            price = int(lot["price"])
            payout = int(price * (100 - comm_pct) / 100)
            comm = price - payout
            await conn.execute(f"UPDATE users SET {cur_col} = {cur_col} - ? WHERE user_id = ?", (price, buyer_id))
            await conn.execute(f"UPDATE users SET {cur_col} = {cur_col} + ? WHERE user_id = ?", (payout, lot["seller_id"]))
            if comm > 0:
                await conn.execute(f"UPDATE users SET {cur_col} = {cur_col} + ? WHERE user_id = ?", (comm, OWNER_ID))
            await conn.execute("DELETE FROM plaza_booths WHERE id = ?", (booth_id,))
            await conn.commit()
            res = dict(lot)
            res["item_title"] = item_title
            res["payout"] = payout
            res["cur_ico"] = cur_ico
            res["seller_pct"] = 100 - comm_pct
            return True, f"✅ Вы купили {item_title} за {price:,} {cur_ico}!", res

    async def cancel_plaza_booth(self, booth_id: int, seller_id: int) -> bool:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute("DELETE FROM plaza_booths WHERE id = ? AND seller_id = ?", (booth_id, seller_id))
            await conn.commit()
            return cur.rowcount > 0

    async def list_trade_board(self, limit: int = 30) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                """
                SELECT tb.*, u.full_name, u.username
                FROM trade_board tb
                LEFT JOIN users u ON tb.user_id = u.user_id
                ORDER BY tb.id DESC LIMIT ?
                """,
                (limit,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def create_trade_board_post(self, uid: int, offer_text: str, want_text: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            # У одного игрока не более 2 активных объявлений — удаляем самые старые сверх лимита
            old = await (await conn.execute(
                "SELECT id FROM trade_board WHERE user_id = ? ORDER BY id DESC", (uid,)
            )).fetchall()
            if len(old) >= 2:
                for r in old[1:]:
                    await conn.execute("DELETE FROM trade_board WHERE id = ?", (r[0],))
            cur = await conn.execute(
                "INSERT INTO trade_board (user_id, offer_text, want_text, created_at) VALUES (?, ?, ?, ?)",
                (uid, offer_text[:120], want_text[:120], int(time.time())),
            )
            await conn.commit()
            return cur.lastrowid

    async def delete_trade_board_post(self, post_id: int, uid: int, is_admin: bool = False) -> bool:
        async with aiosqlite.connect(self.path) as conn:
            if is_admin:
                cur = await conn.execute("DELETE FROM trade_board WHERE id = ?", (post_id,))
            else:
                cur = await conn.execute("DELETE FROM trade_board WHERE id = ? AND user_id = ?", (post_id, uid))
            await conn.commit()
            return cur.rowcount > 0

    # -------------------- 🎟 Промокоды (полностью настраиваемые с лимитом) --------------------

    async def list_promocodes(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT * FROM promocodes ORDER BY created_at DESC")).fetchall()]

    async def get_promocode(self, code: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM promocodes WHERE UPPER(code) = UPPER(?)", (code.strip(),))).fetchone()
            return dict(r) if r else None

    async def create_promocode(
        self, code: str, reward_type: str, reward_val: str, reward_qty: int, max_uses: int, expires_at: int
    ) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                """
                INSERT OR REPLACE INTO promocodes
                    (code, reward_type, reward_val, reward_qty, max_uses, used_count, expires_at, active, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?)
                """,
                (code.strip().upper(), reward_type, str(reward_val), max(1, int(reward_qty)), max(0, int(max_uses)), int(expires_at), int(time.time())),
            )
            await conn.commit()

    async def toggle_promocode(self, code: str) -> Optional[int]:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT active FROM promocodes WHERE UPPER(code) = UPPER(?)", (code,))).fetchone()
            if not r:
                return None
            nxt = 0 if r[0] else 1
            await conn.execute("UPDATE promocodes SET active = ? WHERE UPPER(code) = UPPER(?)", (nxt, code))
            await conn.commit()
            return nxt

    async def delete_promocode(self, code: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM promo_uses WHERE UPPER(code) = UPPER(?)", (code,))
            await conn.execute("DELETE FROM promocodes WHERE UPPER(code) = UPPER(?)", (code,))
            await conn.commit()

    async def redeem_promocode(self, uid: int, raw_code: str) -> Tuple[bool, str]:
        code = raw_code.strip().upper()
        if not code:
            return False, "Введите промокод!"
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            pc = await (await conn.execute("SELECT * FROM promocodes WHERE UPPER(code) = ?", (code,))).fetchone()
            if not pc or not pc["active"]:
                return False, "❌ Промокод не найден или отключён."
            if pc["expires_at"] > 0 and now > pc["expires_at"]:
                return False, "⏳ Срок действия этого промокода истёк."
            if pc["max_uses"] > 0 and pc["used_count"] >= pc["max_uses"]:
                return False, "🚫 Лимит активаций этого промокода уже исчерпан."
            used = await (await conn.execute(
                "SELECT 1 FROM promo_uses WHERE code = ? AND user_id = ?", (pc["code"], uid)
            )).fetchone()
            if used:
                return False, "⚠️ Вы уже активировали этот промокод!"

            rtype = pc["reward_type"]
            rval = pc["reward_val"]
            rqty = max(1, int(pc["reward_qty"] or 1))

            await conn.execute("INSERT INTO promo_uses (code, user_id, used_at) VALUES (?, ?, ?)", (pc["code"], uid, now))
            await conn.execute("UPDATE promocodes SET used_count = used_count + 1 WHERE code = ?", (pc["code"],))

            if rtype == "coins":
                amt = int(rval)
                await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (amt, uid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>+{amt:,} 💰 Монет</b>!"
            elif rtype == "gems":
                amt = int(rval)
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (amt, uid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>+{amt:,} 💎 Gems</b>!"
            elif rtype == "parasite" and rval in PARASITES:
                col = PARASITES[rval][1]
                await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (rqty, uid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>+{rqty}x {PARASITES[rval][0]}</b>!"
            elif rtype == "gamepass" and rval in GAMEPASSES:
                for _ in range(rqty):
                    await conn.execute(
                        "INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)",
                        (uid, rval, now),
                    )
                msg = (
                    f"🎉 Промокод <b>{pc['code']}</b> активирован!\n"
                    f"Получено: <b>{rqty}x ваучер {GAMEPASSES[rval][0]}</b>!\n"
                    f"<i>Активируйте или продайте его в «🏛 Плаза → 🎫 Геймпассы».</i>"
                )
            elif rtype == "card":
                cid = int(rval)
                card = await (await conn.execute("SELECT id, name, rarity FROM cards WHERE id = ?", (cid,))).fetchone()
                if not card:
                    await conn.rollback()
                    return False, "❌ Карта из промокода больше не существует."
                rar_info = get_rarity(card["rarity"])
                for _ in range(rqty):
                    serial = 0
                    if rar_info.get("has_serial"):
                        srow = await (await conn.execute(
                            "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (cid,)
                        )).fetchone()
                        serial = (srow[0] or 0) + 1
                    await conn.execute(
                        "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, equip_slot, acquired_at) VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', 0, ?)",
                        (uid, cid, serial, now),
                    )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, cid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>{rqty}x {esc(card['name'])}</b>!"
            else:
                await conn.rollback()
                return False, "❌ Некорректный тип награды в промокоде."

            await conn.commit()
            return True, msg

    # -------------------- Автопродажа юнитов в крейтах --------------------

    async def set_crate_autosell_ids(self, uid: int, crate_id: int, card_ids: Set[int]) -> None:
        async with aiosqlite.connect(self.path) as conn:
            row = await (await conn.execute("SELECT autosell_json FROM users WHERE user_id = ?", (uid,))).fetchone()
            try:
                data = json.loads(row[0] or "{}") if row else {}
                if not isinstance(data, dict):
                    data = {}
            except Exception:
                data = {}
            if card_ids:
                data[str(crate_id)] = sorted(int(x) for x in card_ids)
            else:
                data.pop(str(crate_id), None)
            await conn.execute("UPDATE users SET autosell_json = ? WHERE user_id = ?", (json.dumps(data), uid))
            await conn.commit()

    # -------------------- Штабы HQ (hq_enemies и hq_stages) --------------------

    async def list_hq_enemies(self, zone: Optional[str] = None) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if zone:
                rows = await (await conn.execute("SELECT * FROM hq_enemies WHERE zone = ? ORDER BY id ASC", (zone,))).fetchall()
            else:
                rows = await (await conn.execute("SELECT * FROM hq_enemies ORDER BY zone ASC, id ASC")).fetchall()
            return [dict(r) for r in rows]

    async def get_hq_enemy(self, eid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM hq_enemies WHERE id = ?", (eid,))).fetchone()
            return dict(r) if r else None

    async def create_hq_enemy(self, zone: str, name: str, rarity: str, class_type: str, hp: int, atk: int) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO hq_enemies (zone, name, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult) VALUES (?, ?, ?, ?, ?, ?, 1.15, 1.15)",
                (zone, name, rarity, class_type, hp, atk),
            )
            await conn.commit()
            return cur.lastrowid

    async def update_hq_enemy(self, eid: int, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE hq_enemies SET {cols} WHERE id = ?", [*kw.values(), eid])
            await conn.commit()

    async def delete_hq_enemy(self, eid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM hq_enemies WHERE id = ?", (eid,))
            rows = await (await conn.execute("SELECT zone, diff, enemy_ids_json FROM hq_stages")).fetchall()
            for z, df, raw in rows:
                try:
                    ids = [int(x) for x in json.loads(raw or "[]") if int(x) != eid]
                except Exception:
                    ids = []
                await conn.execute("UPDATE hq_stages SET enemy_ids_json = ? WHERE zone = ? AND diff = ?", (json.dumps(ids), z, df))
            await conn.commit()

    def _hydrate_hq_stage(self, r: aiosqlite.Row) -> Dict[str, Any]:
        d = dict(r)
        try:
            d["enemy_ids"] = [int(x) for x in json.loads(d.get("enemy_ids_json") or "[]")]
        except Exception:
            d["enemy_ids"] = []
        return d

    async def list_hq_stages(self, zone: str) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute("SELECT * FROM hq_stages WHERE zone = ?", (zone,))).fetchall()
            stages = [self._hydrate_hq_stage(r) for r in rows]
            stages.sort(key=lambda s: HQ_DIFFS.get(s["diff"], ("", 99))[1])
            return stages

    async def get_hq_stage(self, zone: str, diff: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM hq_stages WHERE zone = ? AND diff = ?", (zone, diff))).fetchone()
            return self._hydrate_hq_stage(r) if r else None

    async def update_hq_stage(self, zone: str, diff: str, **kw: Any) -> None:
        if "enemy_ids" in kw:
            kw["enemy_ids_json"] = json.dumps([int(x) for x in kw.pop("enemy_ids")])
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE hq_stages SET {cols} WHERE zone = ? AND diff = ?", [*kw.values(), zone, diff])
            await conn.commit()

    # -------------------- Update Logs (/updatelog) --------------------

    async def list_update_logs(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute("SELECT * FROM update_logs ORDER BY id DESC")).fetchall()
            return [dict(r) for r in rows]

    async def add_update_log(self, version: str, title: str, body: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO update_logs (version, title, body, created_at) VALUES (?, ?, ?, ?)",
                (version, title, body, int(time.time())),
            )
            await conn.commit()
            return cur.lastrowid

    async def delete_update_log(self, log_id: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM update_logs WHERE id = ?", (log_id,))
            await conn.commit()

    # -------------------- Квесты --------------------

    async def add_quest_progress(self, uid: int, stat_event: str, delta: int) -> None:
        if delta <= 0:
            return
        d_key = current_daily_key()
        w_key = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            for qk, ev, _, target, _, _ in DAILY_QUESTS:
                if ev == stat_event:
                    await conn.execute(
                        """
                        INSERT INTO user_quests (user_id, period_type, period_key, quest_key, progress, claimed)
                        VALUES (?, 'daily', ?, ?, MIN(?, ?), 0)
                        ON CONFLICT(user_id, period_type, period_key, quest_key)
                        DO UPDATE SET progress = MIN(?, progress + ?)
                        """,
                        (uid, d_key, qk, target, delta, target, delta),
                    )
            for qk, ev, _, target, _, _ in WEEKLY_QUESTS:
                if ev == stat_event:
                    await conn.execute(
                        """
                        INSERT INTO user_quests (user_id, period_type, period_key, quest_key, progress, claimed)
                        VALUES (?, 'weekly', ?, ?, MIN(?, ?), 0)
                        ON CONFLICT(user_id, period_type, period_key, quest_key)
                        DO UPDATE SET progress = MIN(?, progress + ?)
                        """,
                        (uid, w_key, qk, target, delta, target, delta),
                    )
            await conn.commit()

    async def get_quests_state(self, uid: int, period_type: str) -> Dict[str, Tuple[int, int]]:
        pkey = current_daily_key() if period_type == "daily" else current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT quest_key, progress, claimed FROM user_quests WHERE user_id = ? AND period_type = ? AND period_key = ?",
                (uid, period_type, pkey),
            )).fetchall()
            return {r[0]: (int(r[1]), int(r[2])) for r in rows}

    async def claim_quest(self, uid: int, period_type: str, quest_key: str) -> Tuple[bool, int, int]:
        defs = DAILY_QUESTS if period_type == "daily" else WEEKLY_QUESTS
        qdef = next((q for q in defs if q[0] == quest_key), None)
        if not qdef:
            return False, 0, 0
        _, _, _, target, rew_gems, rew_coins = qdef
        pkey = current_daily_key() if period_type == "daily" else current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            row = await (await conn.execute(
                "SELECT progress, claimed FROM user_quests WHERE user_id = ? AND period_type = ? AND period_key = ? AND quest_key = ?",
                (uid, period_type, pkey, quest_key),
            )).fetchone()
            if not row or row[0] < target or row[1] == 1:
                return False, 0, 0
            await conn.execute(
                "UPDATE user_quests SET claimed = 1 WHERE user_id = ? AND period_type = ? AND period_key = ? AND quest_key = ?",
                (uid, period_type, pkey, quest_key),
            )
            await conn.execute(
                "UPDATE users SET gems = gems + ?, coins = coins + ? WHERE user_id = ?",
                (rew_gems, rew_coins, uid),
            )
            await conn.commit()
            return True, rew_gems, rew_coins

    # -------------------- Дерево навыков --------------------

    async def unlock_tree_node(self, uid: int, node_key: str) -> Tuple[bool, str]:
        nd = UPGRADE_TREE_NODES.get(node_key)
        if not nd:
            return False, "Узел не найден."
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT gems, tree_json FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u:
                return False, "Игрок не найден."
            try:
                unlocked = set(json.loads(u["tree_json"] or "[]"))
            except Exception:
                unlocked = set()
            if node_key in unlocked:
                return False, "Этот навык уже открыт!"
            if nd["req"] and nd["req"] not in unlocked:
                req_title = UPGRADE_TREE_NODES[nd["req"]]["title"]
                return False, f"Сначала откройте предыдущий узел: {req_title}!"
            cost = int(nd["cost"])
            if u["gems"] < cost:
                return False, f"Недостаточно гемов! Нужно {cost} 💎 (у вас {u['gems']} 💎)."
            unlocked.add(node_key)
            await conn.execute(
                "UPDATE users SET gems = gems - ?, tree_json = ? WHERE user_id = ?",
                (cost, json.dumps(sorted(unlocked)), uid),
            )
            await conn.commit()
            return True, f"✅ Открыто: {nd['title']}!"

    # -------------------- Редкости --------------------

    async def reload_rarities(self) -> None:
        RARITIES_CACHE.clear()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute("SELECT * FROM rarities ORDER BY weight ASC, name ASC")).fetchall()
            for r in rows:
                RARITIES_CACHE[r["key"]] = dict(r)

    async def create_rarity(self, key: str, name: str, emoji: str, weight: int, infect_chance: float, has_serial: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO rarities (key, name, emoji, weight, infect_chance, has_serial) VALUES (?, ?, ?, ?, ?, ?)",
                (key, name, emoji, weight, infect_chance, has_serial),
            )
            await conn.commit()
        await self.reload_rarities()

    async def update_rarity(self, key: str, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE rarities SET {cols} WHERE key = ?", [*kw.values(), key])
            await conn.commit()
        await self.reload_rarities()

    async def delete_rarity(self, key: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM rarities WHERE key = ?", (key,))
            await conn.commit()
        await self.reload_rarities()

    # -------------------- Дочерние боты --------------------

    async def list_child_bots(self, owner_id: Optional[int] = None) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if owner_id is not None:
                rows = await (await conn.execute(
                    "SELECT cb.*, u.username AS owner_username, u.full_name AS owner_name FROM child_bots cb LEFT JOIN users u ON cb.owner_id = u.user_id WHERE cb.owner_id = ? ORDER BY cb.id ASC",
                    (owner_id,),
                )).fetchall()
            else:
                rows = await (await conn.execute(
                    "SELECT cb.*, u.username AS owner_username, u.full_name AS owner_name FROM child_bots cb LEFT JOIN users u ON cb.owner_id = u.user_id ORDER BY cb.id DESC"
                )).fetchall()
            return [dict(r) for r in rows]

    async def get_child_bot(self, cb_id: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT cb.*, u.username AS owner_username, u.full_name AS owner_name FROM child_bots cb LEFT JOIN users u ON cb.owner_id = u.user_id WHERE cb.id = ?",
                (cb_id,),
            )).fetchone()
            return dict(r) if r else None

    async def get_child_bot_by_token(self, token: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM child_bots WHERE token = ?", (token,))).fetchone()
            return dict(r) if r else None

    async def create_child_bot(self, owner_id: int, token: str, bot_id: int, username: str, title: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO child_bots (owner_id, token, bot_id, username, title, is_active, is_banned, updates_count, last_error, created_at) VALUES (?, ?, ?, ?, ?, 1, 0, 0, '', ?)",
                (owner_id, token, bot_id, username, title, int(time.time())),
            )
            await conn.commit()
            return cur.lastrowid

    async def update_child_bot(self, cb_id: int, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE child_bots SET {cols} WHERE id = ?", [*kw.values(), cb_id])
            await conn.commit()

    async def inc_child_bot_updates(self, cb_id: int, delta: int = 1) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE child_bots SET updates_count = updates_count + ? WHERE id = ?", (delta, cb_id))
            await conn.commit()

    async def delete_child_bot(self, cb_id: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM child_bots WHERE id = ?", (cb_id,))
            await conn.commit()

    # -------------------- Пользователи --------------------

    async def ensure_user(self, uid: int, username: Optional[str], full_name: str) -> Tuple[Dict[str, Any], bool]:
        uname = (username or "").lower()
        fname = full_name or "Игрок"
        is_new = False
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            row = await (await conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not row:
                is_new = True
                now = int(time.time())
                await conn.execute(
                    "INSERT INTO users (user_id, username, full_name, coins, gems, tree_json, autosell_json, created_at) VALUES (?, ?, ?, ?, 0, '[]', '{}', ?)",
                    (uid, uname, fname, INITIAL_COINS, now),
                )
                starter_id = cfg_int("starter_card_id")
                if starter_id > 0:
                    st_card = await (await conn.execute("SELECT id, rarity FROM cards WHERE id = ?", (starter_id,))).fetchone()
                    if st_card:
                        rar_info = get_rarity(st_card["rarity"])
                        serial = 0
                        if rar_info.get("has_serial"):
                            srow = await (await conn.execute(
                                "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0",
                                (starter_id,),
                            )).fetchone()
                            serial = (srow[0] or 0) + 1
                        await conn.execute(
                            "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, equip_slot, acquired_at) VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', 1, ?)",
                            (uid, starter_id, serial, now),
                        )
                        await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, starter_id))
                await conn.commit()
                row = await (await conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,))).fetchone()
            elif row["username"] != uname or row["full_name"] != fname:
                await conn.execute("UPDATE users SET username = ?, full_name = ? WHERE user_id = ?", (uname, fname, uid))
                await conn.commit()
            return dict(row), is_new

    async def get_users_without_cards(self) -> List[int]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT u.user_id FROM users u LEFT JOIN inventory i ON u.user_id = i.user_id WHERE i.id IS NULL"
            )).fetchall()
            return [r[0] for r in rows]

    async def get_user(self, uid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,))).fetchone()
            return dict(r) if r else None

    async def find_user(self, q: str) -> Optional[Dict[str, Any]]:
        s = q.strip().lstrip("@").lower()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = (
                await (await conn.execute("SELECT * FROM users WHERE user_id = ?", (int(s),))).fetchone()
                if s.isdigit()
                else await (await conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (s,))).fetchone()
            )
            return dict(r) if r else None

    async def update_user(self, uid: int, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE users SET {cols} WHERE user_id = ?", [*kw.values(), uid])
            await conn.commit()

    async def reset_all_event_modes(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET in_event_mode = 0")
            await conn.commit()

    async def add_coins(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET coins = MAX(0, coins + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def add_gems(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET gems = MAX(0, gems + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def add_trophies(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET trophies = MAX(0, trophies + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def add_parasite(self, uid: int, p_key: str, delta: int) -> None:
        col = PARASITES[p_key][1]
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE users SET {col} = MAX(0, {col} + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def get_active_uids(self) -> List[int]:
        async with aiosqlite.connect(self.path) as conn:
            return [r[0] for r in await (await conn.execute("SELECT user_id FROM users WHERE is_banned = 0")).fetchall()]

    # -------------------- Кастомные Валюты (+ встроенные Gems cid=-1) --------------------

    async def list_currencies(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT * FROM currencies ORDER BY id ASC")).fetchall()]

    async def get_currency(self, cid: int) -> Optional[Dict[str, Any]]:
        if cid == -1:
            return {"id": -1, "name": "💎 Gems", "drop_in_battles": 0, "drop_chance": 0.0, "drop_min": 0, "drop_max": 0}
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM currencies WHERE id = ?", (cid,))).fetchone()
            return dict(r) if r else None

    async def create_currency(self, name: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO currencies (name, drop_in_battles, drop_chance, drop_min, drop_max) VALUES (?, 0, 10.0, 1, 5)",
                (name,),
            )
            await conn.commit()
            return cur.lastrowid

    async def update_currency(self, cid: int, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE currencies SET {cols} WHERE id = ?", [*kw.values(), cid])
            await conn.commit()

    async def delete_currency(self, cid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM user_currencies WHERE currency_id = ?", (cid,))
            await conn.execute("UPDATE crates SET currency_id = 0 WHERE currency_id = ?", (cid,))
            await conn.execute("DELETE FROM currencies WHERE id = ?", (cid,))
            await conn.commit()

    async def get_user_currencies(self, uid: int) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT c.id, c.name, COALESCE(uc.amount, 0) AS amount FROM currencies c LEFT JOIN user_currencies uc ON uc.currency_id = c.id AND uc.user_id = ? ORDER BY c.id ASC",
                (uid,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def get_user_currency_bal(self, uid: int, cid: int) -> int:
        if cid == 0:
            u = await self.get_user(uid)
            return u["coins"] if u else 0
        if cid == -1:
            u = await self.get_user(uid)
            return u["gems"] if u else 0
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT amount FROM user_currencies WHERE user_id = ? AND currency_id = ?", (uid, cid))).fetchone()
            return r[0] if r else 0

    async def add_user_currency(self, uid: int, cid: int, delta: int) -> None:
        if cid == 0:
            await self.add_coins(uid, delta)
            return
        if cid == -1:
            await self.add_gems(uid, delta)
            return
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO user_currencies (user_id, currency_id, amount) VALUES (?, ?, MAX(0, ?)) ON CONFLICT(user_id, currency_id) DO UPDATE SET amount = MAX(0, amount + ?)",
                (uid, cid, delta, delta),
            )
            await conn.commit()

    # -------------------- Админы и Сигнеры --------------------

    async def is_admin(self, uid: int) -> bool:
        if uid == OWNER_ID:
            return True
        async with aiosqlite.connect(self.path) as conn:
            return (await (await conn.execute("SELECT 1 FROM admins WHERE user_id = ?", (uid,))).fetchone()) is not None

    async def get_admin_perms(self, uid: int) -> Dict[str, bool]:
        if uid == OWNER_ID:
            return {k: True for k in ADMIN_PERMS}
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT perms_json FROM admins WHERE user_id = ?", (uid,))).fetchone()
            if not r:
                return {k: False for k in ADMIN_PERMS}
            try:
                saved = json.loads(r[0] or "{}")
            except json.JSONDecodeError:
                saved = {}
            return {k: bool(saved.get(k, False)) for k in ADMIN_PERMS}

    async def has_perm(self, uid: int, perm: str) -> bool:
        return (await self.get_admin_perms(uid)).get(perm, False)

    async def get_signer_role(self, uid: int) -> Optional[str]:
        if uid == OWNER_ID or await self.has_perm(uid, "sign_admin"):
            return "admin"
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT role FROM signers WHERE user_id = ?", (uid,))).fetchone()
            return r[0] if r else None

    async def list_admins(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT a.user_id, u.full_name FROM admins a LEFT JOIN users u ON a.user_id = u.user_id")).fetchall()]

    async def add_admin(self, tid: int, by: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT OR IGNORE INTO admins (user_id, added_by, perms_json, added_at) VALUES (?, ?, ?, ?)", (tid, by, json.dumps({k: False for k in ADMIN_PERMS}), int(time.time())))
            await conn.commit()

    async def toggle_admin_perm(self, tid: int, perm: str) -> None:
        p = await self.get_admin_perms(tid)
        p[perm] = not p.get(perm, False)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE admins SET perms_json = ? WHERE user_id = ?", (json.dumps(p), tid))
            await conn.commit()

    async def remove_admin(self, tid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM admins WHERE user_id = ?", (tid,))
            await conn.commit()

    async def list_signers(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT s.user_id, s.role, u.full_name FROM signers s LEFT JOIN users u ON s.user_id = u.user_id")).fetchall()]

    async def set_signer(self, tid: int, role: str, by: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT OR REPLACE INTO signers (user_id, role, added_by, added_at) VALUES (?, ?, ?, ?)", (tid, role, by, int(time.time())))
            await conn.commit()

    async def remove_signer(self, tid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM signers WHERE user_id = ?", (tid,))
            await conn.commit()

    async def log_admin(self, aid: int, action: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT INTO admin_logs (admin_id, action, created_at) VALUES (?, ?, ?)", (aid, action, int(time.time())))
            await conn.commit()

    async def get_admin_logs(self, limit: int = 15) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT l.*, u.full_name FROM admin_logs l LEFT JOIN users u ON l.admin_id = u.user_id ORDER BY l.id DESC LIMIT ?", (limit,))).fetchall()]

    # -------------------- Карточки и Статистика Индекса --------------------

    async def list_cards(self, ai_only: bool = False) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            sql = "SELECT * FROM cards" + (" WHERE hide_from_ai = 0" if ai_only else "") + " ORDER BY id ASC"
            return [dict(r) for r in await (await conn.execute(sql)).fetchall()]

    async def get_card(self, cid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM cards WHERE id = ?", (cid,))).fetchone()
            return dict(r) if r else None

    async def create_card(self, d: Dict[str, Any]) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO cards (name, faction, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult, hide_from_ai, description, photo_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    d["name"], d["faction"], d["rarity"], d["class_type"],
                    int(d["hp"]), int(d["atk"]),
                    float(d.get("booster_dmg_mult", 1.15)), float(d.get("booster_hp_mult", 1.15)),
                    int(d.get("hide_from_ai", 0)), d.get("description", ""), d.get("photo_id", ""),
                ),
            )
            await conn.commit()
            return cur.lastrowid

    async def update_card(self, cid: int, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE cards SET {cols} WHERE id = ?", [*kw.values(), cid])
            await conn.commit()

    async def delete_card(self, cid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM plaza_booths WHERE item_type = 'card' AND inv_id IN (SELECT id FROM inventory WHERE card_id = ?)", (cid,))
            await conn.execute("DELETE FROM market WHERE inv_id IN (SELECT id FROM inventory WHERE card_id = ?)", (cid,))
            await conn.execute("DELETE FROM inventory WHERE card_id = ?", (cid,))
            await conn.execute("DELETE FROM user_discovered WHERE card_id = ?", (cid,))
            await conn.execute("UPDATE hq_stages SET reward_card_id = 0 WHERE reward_card_id = ?", (cid,))
            await conn.execute("DELETE FROM cards WHERE id = ?", (cid,))
            await conn.commit()

    async def get_card_exist_stats(self, cid: int) -> Tuple[int, int, int]:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(is_shiny), 0), COALESCE(SUM(is_infected), 0) FROM inventory WHERE card_id = ? AND user_id != ?",
                (cid, OWNER_ID),
            )).fetchone()
            return (r[0] or 0, r[1] or 0, r[2] or 0) if r else (0, 0, 0)

    async def get_discovered_ids(self, uid: int) -> Set[int]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT card_id FROM user_discovered WHERE user_id = ? UNION SELECT DISTINCT card_id FROM inventory WHERE user_id = ?",
                (uid, uid),
            )).fetchall()
            return {r[0] for r in rows}

    # -------------------- Инвентарь, Лимит 2 Бустеров, Продажа и Прямые Трейды --------------------

    async def give_card(
        self, uid: int, card_id: int, is_shiny: int = 0, is_infected: int = 0, sign_type: str = "none", signed_by: str = ""
    ) -> Tuple[int, int]:
        card = await self.get_card(card_id)
        rar_info = get_rarity(card["rarity"]) if card else get_rarity("common")
        async with aiosqlite.connect(self.path) as conn:
            serial = 0
            if rar_info.get("has_serial"):
                row = await (await conn.execute(
                    "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?",
                    (card_id, is_shiny),
                )).fetchone()
                serial = (row[0] or 0) + 1
            cur = await conn.execute(
                "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, equip_slot, acquired_at) VALUES (?, ?, 1, 0, ?, ?, ?, ?, ?, 0, ?)",
                (uid, card_id, is_shiny, is_infected, serial, sign_type, signed_by, int(time.time())),
            )
            await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, card_id))
            await conn.commit()
            return cur.lastrowid, serial

    async def mark_discovered(self, uid: int, card_id: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, card_id))
            await conn.commit()

    async def get_inventory(self, uid: int, only_equipped: bool = False) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            where = "i.user_id = ?" + (" AND i.equip_slot > 0" if only_equipped else "")
            order = "i.equip_slot ASC" if only_equipped else "i.equip_slot DESC, i.is_shiny DESC, i.is_infected DESC, i.level DESC, i.id ASC"
            rows = await (await conn.execute(
                f"""
                SELECT i.id AS inv_id, i.user_id, i.card_id, i.level, i.xp, i.is_shiny, i.is_infected,
                       i.serial_number, i.sign_type, i.signed_by, i.equip_slot,
                       c.name, c.faction, c.rarity, c.class_type, c.hp, c.atk,
                       c.booster_dmg_mult, c.booster_hp_mult, c.description, c.photo_id,
                       (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS market_id
                FROM inventory i
                JOIN cards c ON i.card_id = c.id
                WHERE {where}
                ORDER BY {order}
                """,
                (uid,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def get_inv_item(self, inv_id: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                """
                SELECT i.id AS inv_id, i.user_id, i.card_id, i.level, i.xp, i.is_shiny, i.is_infected,
                       i.serial_number, i.sign_type, i.signed_by, i.equip_slot,
                       c.name, c.faction, c.rarity, c.class_type, c.hp, c.atk,
                       c.booster_dmg_mult, c.booster_hp_mult, c.description, c.photo_id,
                       (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS market_id
                FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?
                """,
                (inv_id,),
            )).fetchone()
            return dict(r) if r else None

    async def set_equip_slot(self, uid: int, inv_id: int, slot: int) -> Tuple[bool, str]:
        """Ставит или снимает карту со слота с жёсткой проверкой: не более 2 Бустеров в колоде!"""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if slot > 0:
                target = await (await conn.execute(
                    "SELECT i.id, i.user_id, c.class_type FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?",
                    (inv_id,),
                )).fetchone()
                if not target or target["user_id"] != uid:
                    return False, "Карта не найдена."
                if has_class(target["class_type"], "Booster"):
                    other_eq = await (await conn.execute(
                        """
                        SELECT c.class_type FROM inventory i
                        JOIN cards c ON i.card_id = c.id
                        WHERE i.user_id = ? AND i.equip_slot > 0 AND i.equip_slot != ? AND i.id != ?
                        """,
                        (uid, slot, inv_id),
                    )).fetchall()
                    b_cnt = sum(1 for r in other_eq if has_class(r["class_type"], "Booster"))
                    if b_cnt >= MAX_BOOSTERS_IN_DECK:
                        return False, f"❌ В колоду можно надеть не более {MAX_BOOSTERS_IN_DECK} бустеров!"
                await conn.execute("UPDATE inventory SET equip_slot = 0 WHERE user_id = ? AND equip_slot = ?", (uid, slot))
            await conn.execute("UPDATE inventory SET equip_slot = ? WHERE id = ? AND user_id = ?", (slot, inv_id, uid))
            await conn.commit()
            return True, (f"✅ Надето в слот #{slot}!" if slot > 0 else "➖ Снято!")

    async def clear_equip(self, uid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE inventory SET equip_slot = 0 WHERE user_id = ?", (uid,))
            await conn.commit()

    async def sell_inv_item(self, uid: int, inv_id: int) -> Tuple[bool, str, int]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            row = await (await conn.execute(
                """
                SELECT i.id, i.user_id, i.equip_slot, c.name, c.rarity,
                       (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS market_id
                FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?
                """,
                (inv_id,),
            )).fetchone()
            if not row or row["user_id"] != uid:
                return False, "Карта не найдена.", 0
            if row["market_id"]:
                return False, "Сначала снимите карту со стенда Трейд Плазы.", 0
            if row["equip_slot"] > 0:
                return False, "Сначала снимите карту из колоды.", 0

            price = get_unit_sell_price(row["rarity"])
            await conn.execute("DELETE FROM inventory WHERE id = ? AND user_id = ?", (inv_id, uid))
            await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (price, uid))
            await conn.commit()
            return True, f"Продано {row['name']} за +{price} 💰!", price

    async def bulk_sell_by_rarity(self, uid: int, rarity_key: str) -> Tuple[int, int]:
        price_each = get_unit_sell_price(rarity_key)
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                """
                SELECT i.id FROM inventory i
                JOIN cards c ON i.card_id = c.id
                LEFT JOIN plaza_booths pb ON pb.item_type = 'card' AND pb.inv_id = i.id
                WHERE i.user_id = ?
                  AND LOWER(c.rarity) = LOWER(?)
                  AND i.equip_slot = 0
                  AND pb.id IS NULL
                  AND i.is_shiny = 0
                  AND i.is_infected = 0
                  AND i.sign_type = 'none'
                """,
                (uid, rarity_key),
            )).fetchall()
            ids = [r[0] for r in rows]
            if not ids:
                return 0, 0
            placeholders = ",".join("?" for _ in ids)
            await conn.execute(f"DELETE FROM inventory WHERE id IN ({placeholders})", ids)
            total_coins = len(ids) * price_each
            await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (total_coins, uid))
            await conn.commit()
            return len(ids), total_coins

    async def execute_trade_swap(
        self,
        uid_a: int,
        cards_a: List[int],
        vouchers_a: List[int],
        coins_a: int,
        gems_a: int,
        uid_b: int,
        cards_b: List[int],
        vouchers_b: List[int],
        coins_b: int,
        gems_b: int,
    ) -> Tuple[bool, str]:
        """Атомарный обмен картами, ваучерами Геймпассов, монетами и гемами между двумя игроками."""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            ua = await (await conn.execute("SELECT coins, gems FROM users WHERE user_id = ?", (uid_a,))).fetchone()
            ub = await (await conn.execute("SELECT coins, gems FROM users WHERE user_id = ?", (uid_b,))).fetchone()
            if not ua or not ub:
                return False, "Один из игроков не найден."
            if ua["coins"] < coins_a or ua["gems"] < gems_a:
                return False, "У инициатора недостаточно монет или гемов."
            if ub["coins"] < coins_b or ub["gems"] < gems_b:
                return False, "У второго игрока недостаточно монет или гемов."

            for owner_id, c_list in ((uid_a, cards_a), (uid_b, cards_b)):
                for iid in c_list:
                    r = await (await conn.execute(
                        "SELECT i.user_id, i.equip_slot, i.card_id, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS bid FROM inventory i WHERE i.id = ?",
                        (iid,),
                    )).fetchone()
                    if not r or r["user_id"] != owner_id or r["equip_slot"] > 0 or r["bid"]:
                        return False, "Одна из карт в трейде уже недоступна (надета, на стенде или продана)."

            for owner_id, v_list in ((uid_a, vouchers_a), (uid_b, vouchers_b)):
                for vid in v_list:
                    vr = await (await conn.execute(
                        "SELECT v.user_id, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'gamepass' AND pb.voucher_id = v.id LIMIT 1) AS bid FROM gamepass_vouchers v WHERE v.id = ?",
                        (vid,),
                    )).fetchone()
                    if not vr or vr["user_id"] != owner_id or vr["bid"]:
                        return False, "Один из ваучеров Геймпассов уже недоступен (активирован или на стенде)."

            if coins_a > 0:
                await conn.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (coins_a, uid_a))
                await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (coins_a, uid_b))
            if coins_b > 0:
                await conn.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (coins_b, uid_b))
                await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (coins_b, uid_a))
            if gems_a > 0:
                await conn.execute("UPDATE users SET gems = gems - ? WHERE user_id = ?", (gems_a, uid_a))
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (gems_a, uid_b))
            if gems_b > 0:
                await conn.execute("UPDATE users SET gems = gems - ? WHERE user_id = ?", (gems_b, uid_b))
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (gems_b, uid_a))

            for iid in cards_a:
                cid = (await (await conn.execute("SELECT card_id FROM inventory WHERE id = ?", (iid,))).fetchone())[0]
                await conn.execute("UPDATE inventory SET user_id = ?, equip_slot = 0 WHERE id = ?", (uid_b, iid))
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid_b, cid))
            for iid in cards_b:
                cid = (await (await conn.execute("SELECT card_id FROM inventory WHERE id = ?", (iid,))).fetchone())[0]
                await conn.execute("UPDATE inventory SET user_id = ?, equip_slot = 0 WHERE id = ?", (uid_a, iid))
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid_a, cid))

            for vid in vouchers_a:
                await conn.execute("UPDATE gamepass_vouchers SET user_id = ? WHERE id = ?", (uid_b, vid))
            for vid in vouchers_b:
                await conn.execute("UPDATE gamepass_vouchers SET user_id = ? WHERE id = ?", (uid_a, vid))

            await conn.commit()
            return True, "✅ Обмен успешно завершён!"

    async def update_inv_xp(self, inv_id: int, level: int, xp: float) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE inventory SET level = ?, xp = ? WHERE id = ?", (level, xp, inv_id))
            await conn.commit()

    async def sign_inv_item(self, inv_id: int, sign_type: str, signed_by: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE inventory SET sign_type = ?, signed_by = ? WHERE id = ?", (sign_type, signed_by, inv_id))
            await conn.commit()

    # -------------------- Крейты --------------------

    def _hydrate_crate(self, r: aiosqlite.Row) -> Dict[str, Any]:
        d = dict(r)
        try:
            d["cards"] = json.loads(d.get("cards_json") or "{}")
        except json.JSONDecodeError:
            d["cards"] = {}
        return d

    async def list_crates(self, active_only: bool = False) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            sql = "SELECT * FROM crates" + (" WHERE active = 1" if active_only else "") + " ORDER BY price ASC, id ASC"
            return [self._hydrate_crate(r) for r in await (await conn.execute(sql)).fetchall()]

    async def get_crate(self, cid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM crates WHERE id = ?", (cid,))).fetchone()
            return self._hydrate_crate(r) if r else None

    async def create_crate(self, name: str, desc: str, currency_id: int, price: int, cards_map: Dict[str, float], photo_id: str = "") -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO crates (name, description, currency_id, price, cards_json, photo_id, active) VALUES (?, ?, ?, ?, ?, ?, 1)",
                (name, desc, currency_id, price, json.dumps(cards_map), photo_id),
            )
            await conn.commit()
            return cur.lastrowid

    async def update_crate(self, cid: int, **kw: Any) -> None:
        if "cards" in kw:
            kw["cards_json"] = json.dumps(kw.pop("cards"))
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE crates SET {cols} WHERE id = ?", [*kw.values(), cid])
            await conn.commit()

    async def delete_crate(self, cid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM crates WHERE id = ?", (cid,))
            await conn.commit()

    # -------------------- 👹 Реворкнутый Мировой Босс + Зал Славы --------------------

    def _hydrate_wb(self, r: aiosqlite.Row) -> Dict[str, Any]:
        d = dict(r)
        try:
            d["milestones"] = json.loads(d.get("milestones_json") or "[]")
        except Exception:
            d["milestones"] = []
        try:
            d["recent_hits"] = json.loads(d.get("recent_hits_json") or "[]")
        except Exception:
            d["recent_hits"] = []
        return d

    async def get_world_boss(self) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT wb.*, c.name, c.rarity, c.photo_id FROM world_boss wb JOIN cards c ON wb.card_id = c.id WHERE wb.active = 1 ORDER BY wb.id DESC LIMIT 1"
            )).fetchone()
            return self._hydrate_wb(r) if r else None

    async def spawn_world_boss(
        self,
        card_id: int,
        max_hp: int,
        duration_hours: int = 24,
        drop_chance: float = 5.0,
        top1_coins: int = 1500,
        top2_coins: int = 1000,
        top3_coins: int = 650,
        top1_gems: int = 80,
        top2_gems: int = 50,
        top3_gems: int = 30,
        last_hit_coins: int = 500,
        last_hit_gems: int = 25,
        weakness_class: str = "",
    ) -> int:
        now = int(time.time())
        weak = weakness_class if weakness_class in WB_WEAKNESS_CLASSES else random.choice(WB_WEAKNESS_CLASSES)
        exp = now + max(1, duration_hours) * 3600
        sh_max = max(50, int(max_hp * 0.20))
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE world_boss SET active = 0, status = 'stopped', ended_at = ? WHERE active = 1", (now,))
            cur = await conn.execute(
                """
                INSERT INTO world_boss (
                    card_id, max_hp, current_hp, active, created_at,
                    weakness_class, shield_max, shield_hp, shield_triggered,
                    combo_count, last_server_hit, milestones_json, expires_at,
                    reward_top1_coins, reward_top2_coins, reward_top3_coins,
                    reward_top1_gems, reward_top2_gems, reward_top3_gems,
                    last_hit_coins, last_hit_gems, drop_chance, status, recent_hits_json
                )
                VALUES (?, ?, ?, 1, ?, ?, ?, 0, 0, 0, 0, '[]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', '[]')
                """,
                (
                    card_id, max_hp, max_hp, now, weak, sh_max, exp,
                    top1_coins, top2_coins, top3_coins, top1_gems, top2_gems, top3_gems,
                    last_hit_coins, last_hit_gems, float(drop_chance),
                ),
            )
            await conn.commit()
            return cur.lastrowid

    async def stop_world_boss(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE world_boss SET active = 0, status = 'stopped', ended_at = ? WHERE active = 1", (int(time.time()),))
            await conn.commit()

    async def update_world_boss(self, bid: int, **kw: Any) -> None:
        if "milestones" in kw:
            kw["milestones_json"] = json.dumps(kw.pop("milestones"))
        if "recent_hits" in kw:
            kw["recent_hits_json"] = json.dumps(kw.pop("recent_hits"))
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE world_boss SET {cols} WHERE id = ?", [*kw.values(), bid])
            await conn.commit()

    async def get_wb_hit(self, bid: int, uid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM world_boss_hits WHERE boss_id = ? AND user_id = ?", (bid, uid))).fetchone()
            return dict(r) if r else None

    async def reset_wb_cd(self, bid: int, uid: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "UPDATE world_boss_hits SET last_hit = 0, stun_until = 0 WHERE boss_id = ? AND user_id = ?",
                (bid, uid),
            )
            await conn.commit()

    async def record_wb_hit_full(
        self,
        bid: int,
        uid: int,
        dmg_to_score: float,
        new_hp: int,
        new_shield_hp: int,
        shield_triggered: int,
        combo_count: int,
        milestones: List[int],
        recent_hits: List[str],
        stun_until: int,
    ) -> None:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                """
                INSERT INTO world_boss_hits (boss_id, user_id, damage, last_hit, stun_until)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(boss_id, user_id) DO UPDATE SET
                    damage = damage + excluded.damage,
                    last_hit = excluded.last_hit,
                    stun_until = excluded.stun_until
                """,
                (bid, uid, dmg_to_score, now, stun_until),
            )
            await conn.execute(
                """
                UPDATE world_boss
                SET current_hp = ?, shield_hp = ?, shield_triggered = ?,
                    combo_count = ?, last_server_hit = ?,
                    milestones_json = ?, recent_hits_json = ?
                WHERE id = ?
                """,
                (
                    max(0, int(new_hp)), max(0, int(new_shield_hp)), int(shield_triggered),
                    int(combo_count), now, json.dumps(milestones), json.dumps(recent_hits[-5:]), bid,
                ),
            )
            await conn.commit()

    async def finalize_world_boss(
        self, bid: int, status: str, top1_uid: int, top1_name: str, top1_dmg: float, last_uid: int = 0, last_name: str = ""
    ) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                """
                UPDATE world_boss
                SET active = 0, status = ?, top1_uid = ?, top1_name = ?, top1_dmg = ?,
                    last_hit_uid = ?, last_hit_name = ?, ended_at = ?
                WHERE id = ?
                """,
                (status, top1_uid, top1_name, float(top1_dmg), last_uid, last_name, int(time.time()), bid),
            )
            await conn.commit()

    async def get_wb_top(self, bid: int, limit: int = 100) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [
                dict(r)
                for r in await (await conn.execute(
                    "SELECT h.user_id, h.damage, u.username, u.full_name FROM world_boss_hits h LEFT JOIN users u ON h.user_id = u.user_id WHERE h.boss_id = ? ORDER BY h.damage DESC LIMIT ?",
                    (bid, limit),
                )).fetchall()
            ]

    async def get_wb_history(self, limit: int = 5) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                """
                SELECT wb.*, c.name, c.rarity
                FROM world_boss wb
                JOIN cards c ON wb.card_id = c.id
                WHERE wb.active = 0 AND wb.status IN ('defeated', 'escaped')
                ORDER BY wb.id DESC LIMIT ?
                """,
                (limit,),
            )).fetchall()
            return [dict(r) for r in rows]

    # -------------------- Топы и Глобальная статистика --------------------

    async def get_leaderboard(self, col: str, limit: int = 10) -> List[Dict[str, Any]]:
        c = col if col in {"trophies", "wins", "infections_success", "total_damage", "coins", "gems"} else "trophies"
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(f"SELECT user_id, username, full_name, {c} AS val FROM users WHERE is_banned = 0 ORDER BY {c} DESC LIMIT ?", (limit,))).fetchall()]

    async def get_stats(self) -> Dict[str, int]:
        async with aiosqlite.connect(self.path) as conn:
            return {
                "users": (await (await conn.execute("SELECT COUNT(*) FROM users")).fetchone())[0],
                "cards": (await (await conn.execute("SELECT COUNT(*) FROM cards")).fetchone())[0],
                "rarities": (await (await conn.execute("SELECT COUNT(*) FROM rarities")).fetchone())[0],
                "crates": (await (await conn.execute("SELECT COUNT(*) FROM crates")).fetchone())[0],
                "currencies": (await (await conn.execute("SELECT COUNT(*) FROM currencies")).fetchone())[0],
                "booths": (await (await conn.execute("SELECT COUNT(*) FROM plaza_booths")).fetchone())[0],
                "promos": (await (await conn.execute("SELECT COUNT(*) FROM promocodes WHERE active = 1")).fetchone())[0],
                "child_bots": (await (await conn.execute("SELECT COUNT(*) FROM child_bots")).fetchone())[0],
                "update_logs": (await (await conn.execute("SELECT COUNT(*) FROM update_logs")).fetchone())[0],
                "hq_enemies": (await (await conn.execute("SELECT COUNT(*) FROM hq_enemies")).fetchone())[0],
            }


db = Database(DB_PATH)


# ==============================================================================
# 3. МЕНЕДЖЕР ДОЧЕРНИХ БОТОВ
# ==============================================================================

BOT_COMMANDS_LIST = [
    BotCommand(command="start", description="Главное меню / Показать кнопки"),
    BotCommand(command="updatelog", description="История всех обновлений бота"),
    BotCommand(command="promo", description="Активировать промокод"),
    BotCommand(command="plaza", description="Трейд Плаза (Стенды, LF/FT, Трейды, Геймпассы)"),
    BotCommand(command="quests", description="Ежедневные и еженедельные квесты"),
    BotCommand(command="tree", description="Дерево навыков (Upgrade Tree)"),
    BotCommand(command="trade", description="Прямой обмен с игроком"),
    BotCommand(command="linkbot", description="Привязать своего бота (макс. 2)"),
]


class ChildBotManager:
    def __init__(self) -> None:
        self.tasks: Dict[int, asyncio.Task] = {}
        self.bots: Dict[int, Bot] = {}

    def is_running(self, cb_id: int) -> bool:
        t = self.tasks.get(cb_id)
        return bool(t and not t.done())

    async def start_bot(self, cb_row: Dict[str, Any]) -> Tuple[bool, str]:
        cb_id = cb_row["id"]
        if self.is_running(cb_id):
            return True, "Бот уже запущен."
        if cb_row.get("is_banned"):
            return False, "Бот заблокирован администрацией."
        if not MAIN_DP:
            return False, "Диспетчер не инициализирован."

        bot = Bot(token=cb_row["token"], default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        try:
            me = await bot.get_me()
            await bot.set_my_commands(BOT_COMMANDS_LIST)
            await bot.delete_webhook(drop_pending_updates=True)
            await db.update_child_bot(cb_id, bot_id=me.id, username=me.username or "", title=me.full_name or "", is_active=1, last_error="")
        except Exception as exc:
            await bot.session.close()
            err = str(exc)[:180]
            await db.update_child_bot(cb_id, is_active=0, last_error=err)
            return False, f"Ошибка запуска: {err}"

        self.bots[cb_id] = bot
        self.tasks[cb_id] = asyncio.create_task(self._poll_loop(cb_id, bot, cb_row["owner_id"]))
        logger.info("🤖 Дочерний бот #%s (@%s) запущен!", cb_id, me.username)
        return True, f"Бот @{me.username} запущен!"

    async def stop_bot(self, cb_id: int, mark_db_inactive: bool = True) -> None:
        task = self.tasks.pop(cb_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        bot = self.bots.pop(cb_id, None)
        if bot:
            try:
                await bot.session.close()
            except Exception:
                pass
        if mark_db_inactive:
            await db.update_child_bot(cb_id, is_active=0)

    async def start_all_active(self) -> int:
        started = 0
        for row in await db.list_child_bots():
            if row["is_active"] and not row["is_banned"]:
                ok, _ = await self.start_bot(row)
                if ok:
                    started += 1
        return started

    async def stop_all(self, mark_db_inactive: bool = False) -> None:
        for cb_id in list(self.tasks.keys()):
            await self.stop_bot(cb_id, mark_db_inactive=mark_db_inactive)

    async def _safe_feed(self, bot: Bot, update: Any) -> None:
        try:
            if MAIN_DP:
                await MAIN_DP.feed_update(bot, update)
        except Exception as exc:
            logger.exception("Child bot update error: %s", exc)

    async def _poll_loop(self, cb_id: int, bot: Bot, owner_id: int) -> None:
        offset = 0
        allowed = MAIN_DP.resolve_used_update_types() if MAIN_DP else ["message", "callback_query"]
        try:
            while True:
                try:
                    updates = await bot.get_updates(offset=offset, timeout=25, allowed_updates=allowed)
                    if updates:
                        await db.inc_child_bot_updates(cb_id, len(updates))
                    for upd in updates:
                        offset = upd.update_id + 1
                        asyncio.create_task(self._safe_feed(bot, upd))
                except TelegramUnauthorizedError:
                    await db.update_child_bot(cb_id, is_active=0, last_error="Токен отозван или недействителен")
                    if MAIN_BOT:
                        try:
                            await MAIN_BOT.send_message(owner_id, f"⚠️ Ваш дочерний бот #{cb_id} остановлен: токен стал недействительным.")
                        except Exception:
                            pass
                    break
                except TelegramConflictError:
                    await db.update_child_bot(cb_id, last_error="Конфликт polling (бот запущен где-то ещё)")
                    await asyncio.sleep(5)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    await db.update_child_bot(cb_id, last_error=str(exc)[:180])
                    await asyncio.sleep(3)
        except asyncio.CancelledError:
            pass
        finally:
            self.tasks.pop(cb_id, None)
            self.bots.pop(cb_id, None)
            try:
                await bot.session.close()
            except Exception:
                pass


child_manager = ChildBotManager()
# ==============================================================================
# 4. СТАТЫ КАРТ, МУЛЬТИКЛАССЫ, ГЕНЕРАТОРЫ ВРАГОВ, БОЕВОЙ ДВИЖОК (МАКС. 2 БУСТЕРА) И UI
# ==============================================================================

def esc(v: Any) -> str:
    return html.escape(str(v or ""))


def fmt_user(u: Dict[str, Any]) -> str:
    n = esc(u.get("full_name") or "Игрок")
    return f"<b>{n}</b> (@{esc(u['username'])})" if u.get("username") else f"<b>{n}</b> [<code>{u.get('user_id')}</code>]"


def make_bar(cur: float, mx: float, length: int = 8, fill: str = "🟩", empty: str = "⬜") -> str:
    if mx <= 0:
        return fill * length
    f = int(round(max(0.0, min(1.0, cur / mx)) * length))
    return fill * f + empty * (length - f)


def roll_shiny() -> int:
    """Шанс Shiny строго базовый — Luck и Double Lucky НЕ влияют на Shiny!"""
    chance = min(100.0, cfg_float("shiny_chance_pct"))
    return 1 if (random.random() * 100.0) < chance else 0


def card_badges(item: Dict[str, Any]) -> str:
    b = ""
    if item.get("is_shiny"):
        b += "✨"
    if item.get("is_infected"):
        b += "🦠"
    if item.get("sign_type") == "admin":
        b += "👑"
    elif item.get("sign_type") == "partner":
        b += "🤝"
    return b


def fmt_serial(item: Dict[str, Any]) -> str:
    sn = int(item.get("serial_number") or 0)
    return f" <b>[#{sn:04d}]</b>" if sn > 0 else ""


def fmt_rarity_badge(rarity_key: str) -> str:
    r = get_rarity(rarity_key)
    return f"{r['emoji']} <b>{esc(r['name'].upper())}</b> {r['emoji']}"


def get_sign_text(item: Dict[str, Any]) -> str:
    st = item.get("sign_type", "none")
    if st == "none":
        return "Нет"
    pct = cfg_float("admin_sign_pct") if st == "admin" else cfg_float("partner_sign_pct")
    role = "👑 Admin Sign" if st == "admin" else "🤝 Partner Sign"
    who = f" ({esc(item.get('signed_by'))})" if item.get("signed_by") else ""
    return f"{role} (+{fmt_pct(pct)}% ATK/HP){who}"


def calc_card_stats(item: Dict[str, Any]) -> Dict[str, Any]:
    """Считает боевые статы карты с учётом уровня (+ATK% и +HP%), Shiny, Infected и Сигны."""
    lvl = max(1, min(MAX_CARD_LEVEL, int(item.get("level", 1))))
    atk_step = cfg_float("lvl_atk_pct")
    hp_step = cfg_float("lvl_hp_pct")
    lvl_atk_mult = 1.0 + ((lvl - 1) * atk_step / 100.0)
    lvl_hp_mult = 1.0 + ((lvl - 1) * hp_step / 100.0)

    sh_mult = (1.0 + cfg_float("shiny_bonus_pct") / 100.0) if item.get("is_shiny") else 1.0
    inf_mult = cfg_float("infected_mult") if item.get("is_infected") else 1.0
    st = item.get("sign_type", "none")
    sgn_mult = 1.0 + (
        cfg_float("admin_sign_pct") / 100.0
        if st == "admin"
        else (cfg_float("partner_sign_pct") / 100.0 if st == "partner" else 0.0)
    )

    hp = max(1, int(round(item["hp"] * lvl_hp_mult * sh_mult * inf_mult * sgn_mult)))
    atk = max(1, int(round(item["atk"] * lvl_atk_mult * sh_mult * inf_mult * sgn_mult)))
    b_bonus = (1.05 if item.get("is_shiny") else 1.0) * (1.05 if item.get("is_infected") else 1.0)
    b_dmg = round(float(item.get("booster_dmg_mult", 1.15)) * b_bonus, 2)
    b_hp = round(float(item.get("booster_hp_mult", 1.15)) * b_bonus, 2)
    return {
        "hp": hp,
        "atk": atk,
        "power": hp + atk * 4,
        "b_dmg": b_dmg,
        "b_hp": b_hp,
        "lvl_atk_pct": round((lvl - 1) * atk_step, 1),
        "lvl_hp_pct": round((lvl - 1) * hp_step, 1),
    }


def format_card_info(item: Dict[str, Any], ex_tot: int = 0, ex_sh: int = 0, ex_inf: int = 0) -> str:
    r = get_rarity(item["rarity"])
    f_name = FACTIONS.get(item["faction"], item["faction"])
    classes = parse_card_classes(item["class_type"])
    c_ico = format_classes_icons(classes)
    c_lbl = format_classes_label(classes)
    c_descs = "\n".join(
        f"   • {CARD_CLASSES[c][0]} <b>{c}</b> — <i>{CARD_CLASSES[c][1]}</i>"
        for c in classes
        if c in CARD_CLASSES
    )
    st = calc_card_stats(item)
    lvl = int(item.get("level", 1))
    xp = float(item.get("xp", 0.0))
    need = xp_needed(lvl)
    xp_rate = cfg_float("xp_per_damage")
    sell_pr = get_unit_sell_price(item["rarity"])

    lvl_bonus_txt = f"+{fmt_pct(st['lvl_atk_pct'])}% ATK / +{fmt_pct(st['lvl_hp_pct'])}% HP"
    xp_txt = (
        f"⭐ Lvl <b>{lvl}/{MAX_CARD_LEVEL}</b> (MAX | <b>{lvl_bonus_txt}</b>)"
        if lvl >= MAX_CARD_LEVEL
        else f"⭐ Lvl <b>{lvl}/{MAX_CARD_LEVEL}</b> (<b>{lvl_bonus_txt}</b>)\n   {make_bar(xp, need, 8)} {xp:.1f}/{need:.0f} XP"
    )
    status = (
        "🏛 На стенде Трейд Плазы"
        if item.get("market_id")
        else (f"✅ Слот #{item['equip_slot']}" if item.get("equip_slot", 0) > 0 else "📦 В инвентаре")
    )

    lines = [
        f"{r['emoji']} {c_ico} <b>{esc(item['name'])}</b>{fmt_serial(item)} {card_badges(item)}",
        f"Фракция: {f_name} | {fmt_rarity_badge(item['rarity'])}",
        f"Классы: <b>{esc(c_lbl)}</b>",
        c_descs,
        f"Статус: {status} | 💵 Быстрая продажа: <b>{sell_pr} 💰</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"📈 <b>УРОВЕНЬ (1 урон = {fmt_pct(xp_rate)} XP):</b>",
        xp_txt,
        "",
        "⚔️ <b>ХАРАКТЕРИСТИКИ:</b>",
    ]
    if classes == ["Booster"]:
        lines.append(f"• ❤️ HP: <b>{st['hp']}</b> | ✨ Buff: ATK <b>x{st['b_dmg']}</b>, HP <b>x{st['b_hp']}</b>")
    elif all(c in ("Healer", "Medic") for c in classes):
        lines.append(f"• 💗 Heal: <b>{st['atk']}</b> | ❤️ HP: <b>{st['hp']}</b>")
    else:
        lines.append(f"• ⚔️ ATK: <b>{st['atk']}</b> | ❤️ HP: <b>{st['hp']}</b> | ⚡ Power: <b>{st['power']}</b>")
        if "Booster" in classes:
            lines.append(f"• ✨ Buff: ATK <b>x{st['b_dmg']}</b>, HP <b>x{st['b_hp']}</b>")
        if "Medic" in classes or "Healer" in classes:
            lines.append(f"• 💚 Подхил союзников: от <b>{st['atk']}</b>")

    sh_t = f"✨ Shiny (+{fmt_pct(cfg_float('shiny_bonus_pct'))}%)" if item.get("is_shiny") else "Normal"
    inf_t = f"🦠 Infected (x{cfg_float('infected_mult')})" if item.get("is_infected") else "None"
    lines.extend([
        "",
        "✨ <b>МОДИФИКАТОРЫ:</b>",
        f"• Мутация: <b>{sh_t}</b> | Заражение: <b>{inf_t}</b>",
        f"• Сигна: {get_sign_text(item)}",
        f"• 🌍 Exist: <b>{ex_tot}</b> (✨ Shiny: <b>{ex_sh}</b> | 🦠 Infected: <b>{ex_inf}</b>)",
        f"• 🦠 Баз. шанс заразить: <b>{fmt_pct(r['infect_chance'])}%</b>",
    ])
    if item.get("description"):
        lines.append(f"\n📝 <i>{esc(item['description'])}</i>")
    return "\n".join(lines)


def _rank_base_tiers(rank_idx: int) -> Dict[int, float]:
    if rank_idx == 0:
        return {0: 100.0}
    if 1 <= rank_idx <= 3:
        return {0: 65.0, 1: 35.0}
    if rank_idx == 4:
        return {1: 100.0}
    if 5 <= rank_idx <= 7:
        return {1: 60.0, 2: 40.0}
    if rank_idx == 8:
        return {2: 100.0}
    if 9 <= rank_idx <= 11:
        return {2: 60.0, 3: 40.0}
    if rank_idx == 12:
        return {3: 100.0}
    if 13 <= rank_idx <= 15:
        return {3: 60.0, 4: 40.0}
    if rank_idx == 16:
        return {4: 100.0}
    if 17 <= rank_idx <= 19:
        return {4: 60.0, 5: 40.0}
    if 20 <= rank_idx <= 23:
        return {5: 100.0}
    sec_w = min(65.0, 25.0 + (rank_idx - 24) * 6.5)
    return {5: round(100.0 - sec_w, 1), 6: round(sec_w, 1)}


def _apply_difficulty_to_tiers(base_tiers: Dict[int, float], diff_key: str) -> Dict[int, float]:
    shifted: Dict[int, float] = {}
    if diff_key == "easy":
        for t, w in base_tiers.items():
            nt = max(0, t - 1)
            shifted[nt] = shifted.get(nt, 0.0) + w
    elif diff_key == "med":
        shifted = dict(base_tiers)
    elif diff_key == "hard":
        for t, w in base_tiers.items():
            nt = min(6, t + 1)
            shifted[nt] = shifted.get(nt, 0.0) + w
    elif diff_key == "nightmare":
        for t, w in base_tiers.items():
            nt = min(6, max(3, t + 2))
            shifted[nt] = shifted.get(nt, 0.0) + w
        if len(shifted) == 1 and 3 in shifted:
            shifted = {3: 65.0, 4: 35.0}
    elif diff_key == "crazy":
        for t, w in base_tiers.items():
            nt = min(6, max(4, t + 2))
            nt2 = min(6, max(4, t + 3))
            shifted[nt] = shifted.get(nt, 0.0) + w * 0.6
            shifted[nt2] = shifted.get(nt2, 0.0) + w * 0.4
    else:
        shifted = dict(base_tiers)
    return shifted


def _enemy_team_size(rank_idx: int) -> int:
    if rank_idx == 0:
        return random.randint(1, 2)
    if rank_idx == 1:
        return 2
    if rank_idx == 2:
        return random.randint(2, 3)
    return 4


def _make_enemy_unit(
    chosen: Dict[str, Any],
    stat_scale: float,
    enemy_shiny_ch: float = 0.0,
    card_id_override: Optional[int] = None,
) -> Dict[str, Any]:
    is_sh = 1 if (enemy_shiny_ch > 0 and random.random() < enemy_shiny_ch) else 0
    sh_m = (1.0 + cfg_float("shiny_bonus_pct") / 100.0) if is_sh else 1.0
    hp = max(30, int(round(chosen["hp"] * stat_scale * sh_m)))
    atk = max(8, int(round(chosen["atk"] * stat_scale * sh_m)))
    return {
        "card_id": int(card_id_override) if card_id_override is not None else int(chosen["id"]),
        "name": chosen["name"],
        "rarity": chosen["rarity"],
        "class_type": chosen["class_type"],
        "hp": hp,
        "max_hp": hp,
        "atk": atk,
        "b_dmg": float(chosen.get("booster_dmg_mult", 1.15)),
        "b_hp": float(chosen.get("booster_hp_mult", 1.15)),
        "is_shiny": is_sh,
        "is_infected": 0,
        "burn": 0,
        "heal_eff": 1.0,
        "inv_id": 0,
        "equip_slot": 0,
        "infect_mark": False,
        "is_converted": False,
    }


async def generate_enemy_team(rank_idx: int, diff_key: str) -> List[Dict[str, Any]]:
    """Генерирует отряд врагов для обычной арены (только cards с hide_from_ai = 0)."""
    _, d_mult_key, _, _, _ = DIFFICULTIES[diff_key]
    d_mult = cfg_float(d_mult_key)
    rank_exp = cfg_float("ai_rank_exp")
    r_diff_mult = SKIBIDI_RANKS[rank_idx][2]

    all_ai = await db.list_cards(ai_only=True)
    if not all_ai:
        all_ai = await db.list_cards()
    if not all_ai:
        return []

    by_rar: Dict[str, List[Dict[str, Any]]] = {}
    for c in all_ai:
        by_rar.setdefault(c["rarity"], []).append(c)

    rar_list = sorted_rarities(reverse=False)
    rar_keys = [r["key"] for r in rar_list] or ["common"]
    max_idx = len(rar_keys) - 1

    base_tiers = _rank_base_tiers(rank_idx)
    raw_dist = _apply_difficulty_to_tiers(base_tiers, diff_key)

    mapped_weights: Dict[int, float] = {}
    for std_tier, weight in raw_dist.items():
        idx = min(max_idx, max(0, int(round(std_tier * max_idx / 6.0)))) if max_idx > 0 else 0
        mapped_weights[idx] = mapped_weights.get(idx, 0.0) + float(weight)

    avail_allowed = {idx: w for idx, w in mapped_weights.items() if by_rar.get(rar_keys[idx])}
    if not avail_allowed:
        avg_target = sum(i * w for i, w in mapped_weights.items()) / max(1.0, sum(mapped_weights.values()))
        prefer_low = diff_key in ("easy", "med")
        existing_indices = [i for i, k in enumerate(rar_keys) if by_rar.get(k)]
        if existing_indices:
            best_idx = min(existing_indices, key=lambda i: (abs(i - avg_target), i if prefer_low else -i))
            avail_allowed = {best_idx: 100.0}
        else:
            avail_allowed = {0: 100.0}

    allowed_indices = list(avail_allowed.keys())
    allowed_weights = [avail_allowed[i] for i in allowed_indices]

    stat_scale = max(0.55, (r_diff_mult ** rank_exp) * d_mult)
    league = min(6, max(0, rank_idx // 4))
    enemy_shiny_ch = 0.0 if (diff_key == "easy" and league < 3) else min(0.08, 0.01 * d_mult)
    team_size = _enemy_team_size(rank_idx)

    team: List[Dict[str, Any]] = []
    used: Set[int] = set()
    for _ in range(team_size):
        pick_idx = random.choices(allowed_indices, weights=allowed_weights, k=1)[0]
        tier_cards = by_rar.get(rar_keys[pick_idx]) or all_ai
        fresh = [c for c in tier_cards if c["id"] not in used]
        chosen = dict(random.choice(fresh if fresh else tier_cards))
        used.add(chosen["id"])
        team.append(_make_enemy_unit(chosen, stat_scale, enemy_shiny_ch))
    return team


async def generate_tg_enemy_team(mode_key: str) -> List[Dict[str, Any]]:
    enemy_ids = cfg_id_list(f"tg_enemies_{mode_key}")
    if not enemy_ids:
        return []
    all_by_id = {c["id"]: c for c in await db.list_cards()}
    pool = [all_by_id[cid] for cid in enemy_ids if cid in all_by_id]
    if not pool:
        return []

    team_size = max(1, min(MAX_DECK_SIZE, cfg_int(f"tg_team_{mode_key}")))
    stat_scale = max(0.30, cfg_float(f"tg_mult_{mode_key}"))
    team: List[Dict[str, Any]] = []
    used: Set[int] = set()
    for _ in range(team_size):
        fresh = [c for c in pool if c["id"] not in used]
        chosen = dict(random.choice(fresh if fresh else pool))
        used.add(chosen["id"])
        team.append(_make_enemy_unit(chosen, stat_scale, 0.0))
    return team


async def generate_hq_enemy_team(stage: Dict[str, Any]) -> List[Dict[str, Any]]:
    zone = stage["zone"]
    all_hq = await db.list_hq_enemies(zone=zone)
    if not all_hq:
        return []
    by_id = {e["id"]: e for e in all_hq}
    pool = [by_id[eid] for eid in stage.get("enemy_ids", []) if eid in by_id]
    if not pool:
        pool = all_hq

    team_size = max(1, min(MAX_DECK_SIZE, int(stage.get("team_size", 3))))
    stat_scale = max(0.30, float(stage.get("stat_mult", 1.0)))
    team: List[Dict[str, Any]] = []
    used: Set[int] = set()
    for _ in range(team_size):
        fresh = [e for e in pool if e["id"] not in used]
        chosen = dict(random.choice(fresh if fresh else pool))
        used.add(chosen["id"])
        team.append(_make_enemy_unit(chosen, stat_scale, 0.0, card_id_override=0))
    return team


def build_player_unit(item: Dict[str, Any], hp_mult: float = 1.0) -> Dict[str, Any]:
    st = calc_card_stats(item)
    hp = max(1, int(st["hp"] * hp_mult))
    return {
        "inv_id": item["inv_id"],
        "card_id": item["card_id"],
        "equip_slot": int(item.get("equip_slot", 0)),
        "name": item["name"],
        "rarity": item["rarity"],
        "class_type": item["class_type"],
        "hp": hp,
        "max_hp": hp,
        "atk": st["atk"],
        "b_dmg": st["b_dmg"],
        "b_hp": st["b_hp"],
        "is_shiny": item["is_shiny"],
        "is_infected": item["is_infected"],
        "sign_type": item["sign_type"],
        "burn": 0,
        "heal_eff": 1.0,
        "infect_mark": False,
        "is_converted": False,
    }


def apply_boosters_team(team: List[Dict[str, Any]], label: str, logs: List[str]) -> None:
    """Применяет баффы от Бустеров команды (жёсткий кап: не более MAX_BOOSTERS_IN_DECK = 2 бустеров)."""
    applied = 0
    for u in team:
        if has_class(u, "Booster"):
            if applied >= MAX_BOOSTERS_IN_DECK:
                break
            applied += 1
            dm, hm = u["b_dmg"], u["b_hp"]
            for ally in team:
                ally["hp"] = int(ally["hp"] * hm)
                ally["max_hp"] = ally["hp"]
                if parse_card_classes(ally["class_type"]) != ["Booster"]:
                    ally["atk"] = int(ally["atk"] * dm)
            logs.append(f"✨ {esc(label)}: <b>{esc(u['name'])}</b> баффает отряд (⚔️x{dm} ❤️x{hm})")


def fmt_combat_unit(idx: int, u: Dict[str, Any], slot1_actions: int = 1) -> str:
    if u["hp"] <= 0:
        return f"{idx}. 💀 <s>{esc(u['name'])}</s>"
    r_ico = get_rarity(u["rarity"])["emoji"]
    classes = parse_card_classes(u["class_type"])
    c_ico = format_classes_icons(classes)
    b = ("🔄" if u.get("is_converted") else "") + ("✨" if u.get("is_shiny") else "") + ("🦠" if u.get("is_infected") else "")
    st = (" 🔥" if u.get("burn", 0) > 0 else "") + (" 🧬" if u.get("infect_mark") else "")
    act_tag = f" ⚡x{slot1_actions}" if (u.get("equip_slot") == 1 and slot1_actions > 1) else ""
    if all(c in ("Healer", "Medic") for c in classes):
        hv = max(1, int(u["atk"] * u["heal_eff"]))
        h_ico = "💚" if "Medic" in classes else "💗"
        return f"{idx}. {r_ico}{c_ico} <b>{esc(u['name'])}</b>{b}{act_tag} ({h_ico}{hv} | ❤️{u['hp']}/{u['max_hp']}){st}"
    return f"{idx}. {r_ico}{c_ico} <b>{esc(u['name'])}</b>{b}{act_tag} (⚔️{u['atk']} | ❤️{u['hp']}/{u['max_hp']}){st}"


def render_battle_screen(
    title: str,
    p_name: str,
    t1: List[Dict[str, Any]],
    e_name: str,
    t2: List[Dict[str, Any]],
    logs: List[str],
    rnd: int,
    inf_cnt: int,
    enemy_side_label: str = "Alliance",
    slot1_actions: int = 1,
) -> str:
    p_txt = "\n".join(fmt_combat_unit(i, u, slot1_actions) for i, u in enumerate(t1, 1))
    e_txt = "\n".join(fmt_combat_unit(i, u, 1) for i, u in enumerate(t2, 1))
    ev = "\n".join(f"• {l}" for l in logs[-4:]) if logs else "• <i>Бой начинается...</i>"
    inf_tag = f" | 🦠 Infected: <b>{inf_cnt}</b>" if inf_cnt else ""
    return (
        f"{title} | <b>Раунд {rnd}</b>{inf_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔵 <b>{esc(p_name)} (Skibidi):</b>\n{p_txt}\n\n"
        f"🔴 <b>{esc(e_name)} ({esc(enemy_side_label)} — {len(t2)}):</b>\n{e_txt}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <b>Лог боя:</b>\n{ev}"
    )


def _try_infect_enemy(
    enemy: Dict[str, Any],
    infected_drops: List[Dict[str, Any]],
    infect_bonus_pct: float,
    infect_mult: float,
    logs: List[str],
) -> None:
    if not enemy.get("card_id"):
        return
    base_ch = float(get_rarity(enemy["rarity"])["infect_chance"])
    total_ch = calc_infect_chance(base_ch, infect_bonus_pct, infect_mult)
    if (random.random() * 100.0) < total_ch:
        infected_drops.append({"card_id": enemy["card_id"], "name": enemy["name"], "rarity": enemy["rarity"], "chance": total_ch})
        logs.append(f"🦠💥 <b>ЗАРАЖЕНИЕ!</b> {esc(enemy['name'])} перехвачен ({fmt_pct(total_ch)}%)!")


def perform_combat_turn(
    atk_team: List[Dict[str, Any]],
    def_team: List[Dict[str, Any]],
    is_player: bool,
    logs: List[str],
    dmg_tracker: Dict[int, float],
    infected_drops: List[Dict[str, Any]],
    infect_bonus_pct: float,
    infect_mult: float,
    crit_chance: float = 0.0,
    allow_infect: bool = True,
    slot1_actions: int = 1,
) -> None:
    dodge_ch = cfg_float("movable_dodge_pct")
    reanim_ch = cfg_float("infect_reanim_pct")
    mark_bonus = cfg_float("infect_mark_bonus")

    def try_reanimate(dead_enemy: Dict[str, Any], killer: Optional[Dict[str, Any]]) -> None:
        if dead_enemy.get("is_converted"):
            return
        has_inf = bool(dead_enemy.get("infect_mark") or (killer and has_class(killer, "Infect")))
        if not has_inf:
            return
        conv_alive = sum(1 for a in atk_team if a.get("is_converted") and a["hp"] > 0)
        if conv_alive >= 2:
            return
        if (random.random() * 100.0) < reanim_ch:
            c_hp = max(25, int(dead_enemy["max_hp"] * 0.40))
            c_atk = max(8, int(dead_enemy["atk"] * 0.65))
            atk_team.append({
                "inv_id": 0,
                "card_id": dead_enemy["card_id"],
                "equip_slot": 0,
                "name": dead_enemy["name"],
                "rarity": dead_enemy["rarity"],
                "class_type": dead_enemy["class_type"],
                "hp": c_hp,
                "max_hp": c_hp,
                "atk": c_atk,
                "b_dmg": dead_enemy.get("b_dmg", 1.15),
                "b_hp": dead_enemy.get("b_hp", 1.15),
                "is_shiny": 0,
                "is_infected": 1,
                "sign_type": "none",
                "burn": 0,
                "heal_eff": 1.0,
                "infect_mark": False,
                "is_converted": True,
            })
            logs.append(f"🦠🔄 <b>{esc(dead_enemy['name'])}</b> переманен в бой (❤️{c_hp})!")

    for u in atk_team:
        if u["hp"] > 0 and u["burn"] > 0:
            bd = u["burn"]
            u["hp"] = max(0, u["hp"] - bd)
            u["burn"] = 0
            if u["hp"] <= 0:
                logs.append(f"🔥 <b>{esc(u['name'])}</b> сгорел (-{bd}) ☠️")
                if not is_player and allow_infect and not u.get("is_converted"):
                    extra_b = mark_bonus if u.get("infect_mark") else 0.0
                    _try_infect_enemy(u, infected_drops, infect_bonus_pct + extra_b, infect_mult, logs)

    atk_alive = [u for u in atk_team if u["hp"] > 0]
    def_alive = [u for u in def_team if u["hp"] > 0]
    if not atk_alive or not def_alive:
        return

    actor = random.choice(atk_alive)
    actions_cnt = slot1_actions if (is_player and actor.get("equip_slot") == 1 and slot1_actions > 1) else 1

    for act_i in range(actions_cnt):
        def_alive = [u for u in def_team if u["hp"] > 0]
        atk_alive = [u for u in atk_team if u["hp"] > 0]
        if not def_alive or actor["hp"] <= 0:
            break

        classes = parse_card_classes(actor["class_type"])
        is_crit = crit_chance > 0 and random.random() < crit_chance
        base_dmg = max(1, int(actor["atk"] * (1.5 if is_crit else 1.0)))
        crit_tag = " 💥CRIT!" if is_crit else ""
        multi_tag = f" ⚡[{act_i + 1}/{actions_cnt}]" if actions_cnt > 1 else ""

        def record_dmg(dealt: int) -> None:
            if is_player and actor.get("inv_id"):
                dmg_tracker[actor["inv_id"]] = dmg_tracker.get(actor["inv_id"], 0.0) + dealt

        def pick_primary_target(pool: List[Dict[str, Any]]) -> Dict[str, Any]:
            if "Movable" in classes:
                return min(pool, key=lambda x: x["hp"])
            return random.choice(pool)

        def hit_target(target: Dict[str, Any], amount: int, apply_burn: bool = False) -> Tuple[bool, bool]:
            if has_class(target, "Movable") and (random.random() * 100.0) < dodge_ch:
                return False, True
            real = min(target["hp"], max(1, amount))
            target["hp"] = max(0, target["hp"] - real)
            record_dmg(real)
            if apply_burn and target["hp"] > 0:
                target["burn"] += max(5, int(amount * 0.45))
            if "Infect" in classes:
                target["infect_mark"] = True
            if target["hp"] <= 0:
                if is_player and not target.get("is_converted"):
                    if allow_infect:
                        extra_b = mark_bonus if target.get("infect_mark") else 0.0
                        _try_infect_enemy(target, infected_drops, infect_bonus_pct + extra_b, infect_mult, logs)
                    try_reanimate(target, actor)
                elif not is_player and not target.get("is_converted"):
                    try_reanimate(target, actor)
                return True, False
            return False, False

        has_aoe = "AOE" in classes
        has_splash = "Splash" in classes
        has_fire = "Fire" in classes
        has_single = "Single" in classes
        has_infect = "Infect" in classes
        has_movable = "Movable" in classes
        has_medic = "Medic" in classes
        has_healer = "Healer" in classes
        has_attack_cls = any((has_aoe, has_splash, has_fire, has_single, has_infect, has_movable))

        if classes == ["Booster"]:
            t = random.choice(def_alive)
            d = max(10, int(t["max_hp"] * 0.10))
            killed, dodged = hit_target(t, d)
            if dodged:
                logs.append(f"🕷 <b>{esc(t['name'])}</b> уклонился от {esc(actor['name'])}!")
            else:
                logs.append(f"✨ <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{d}){' ☠️' if killed else ''}")
            continue

        if has_attack_cls:
            inf_ico = " 🧬" if has_infect else ""
            fire_ico = " +🔥" if has_fire else ""
            if has_aoe:
                aoe_d = max(1, int(base_dmg * (cfg_float("aoe_dmg_pct") / 100.0)))
                kills, dodges = 0, 0
                for t in def_alive:
                    k, dg = hit_target(t, aoe_d, apply_burn=has_fire)
                    kills += 1 if k else 0
                    dodges += 1 if dg else 0
                extra = (f" (☠️x{kills})" if kills else "") + (f" (🕷укл.x{dodges})" if dodges else "")
                logs.append(f"🌪 <b>{esc(actor['name'])}</b>{multi_tag} ➔ -{aoe_d} по всем!{fire_ico}{inf_ico}{crit_tag}{extra}")
            elif has_splash:
                main_t = pick_primary_target(def_alive)
                sp_d = max(1, int(base_dmg * (cfg_float("splash_side_pct") / 100.0)))
                k0, dg0 = hit_target(main_t, base_dmg, apply_burn=has_fire)
                kills = 1 if k0 else 0
                dodges = 1 if dg0 else 0
                for t in def_alive:
                    if t is not main_t:
                        k, dg = hit_target(t, sp_d)
                        kills += 1 if k else 0
                        dodges += 1 if dg else 0
                extra = (f" (☠️x{kills})" if kills else "") + (f" (🕷укл.x{dodges})" if dodges else "")
                logs.append(f"🌊 <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(main_t['name'])} (-{base_dmg}/-{sp_d}){fire_ico}{inf_ico}{crit_tag}{extra}")
            else:
                t = pick_primary_target(def_alive)
                dmg_v = max(1, int(base_dmg * (cfg_float("single_dmg_mult") if has_single else 1.0)))
                killed, dodged = hit_target(t, dmg_v, apply_burn=has_fire)
                if dodged:
                    logs.append(f"🕷 <b>{esc(t['name'])}</b> уклонился от {esc(actor['name'])}!")
                else:
                    lead_ico = "🔥" if has_fire else ("🦠" if has_infect else ("🕷" if has_movable else "🎯"))
                    logs.append(f"{lead_ico} <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{dmg_v}){fire_ico}{inf_ico}{crit_tag}{' ☠️' if killed else ''}")

        if has_medic:
            allies = sorted([a for a in atk_alive if a["hp"] > 0], key=lambda x: x["hp"] / max(1, x["max_hp"]))
            others = [a for a in allies if a is not actor]
            pool = others if others else allies
            max_targets = 2 if has_attack_cls else 3
            heal_ratio = 0.35 if has_attack_cls else 0.55
            heal_val = max(5, int(base_dmg * heal_ratio * actor["heal_eff"]))
            healed_n, cleansed = 0, 0
            for ally in pool[:max_targets]:
                if ally["hp"] < ally["max_hp"] or ally.get("burn", 0) > 0:
                    ally["hp"] = min(ally["max_hp"], ally["hp"] + heal_val)
                    if ally.get("burn", 0) > 0:
                        ally["burn"] = 0
                        cleansed += 1
                    record_dmg(heal_val)
                    healed_n += 1
            if healed_n > 0:
                actor["heal_eff"] = max(0.35, round(actor["heal_eff"] - 0.03, 2))
                cl_tag = f" (-🔥x{cleansed})" if cleansed else ""
                logs.append(f"💚 <b>{esc(actor['name'])}</b> лечит {healed_n} союзн. (+{heal_val}){cl_tag}")
            elif not has_attack_cls:
                t = random.choice(def_alive)
                d = max(5, int(base_dmg * 0.45))
                killed, dodged = hit_target(t, d)
                if not dodged:
                    logs.append(f"💚 <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{d}){' ☠️' if killed else ''}")
        elif has_healer:
            others = [a for a in atk_alive if a is not actor]
            if others:
                t = min(others, key=lambda x: x["hp"] / max(1, x["max_hp"]))
                heal_ratio = 0.45 if has_attack_cls else 1.0
                heal = max(5, int(base_dmg * heal_ratio * actor["heal_eff"]))
                t["hp"] = min(t["max_hp"], t["hp"] + heal)
                actor["heal_eff"] = max(0.30, round(actor["heal_eff"] - 0.03, 2))
                record_dmg(heal)
                logs.append(f"💗 <b>{esc(actor['name'])}</b>{multi_tag} лечит {esc(t['name'])} (+{heal}){crit_tag}")
            elif not has_attack_cls:
                t = random.choice(def_alive)
                d = max(5, int(base_dmg * 0.35))
                killed, dodged = hit_target(t, d)
                if not dodged:
                    logs.append(f"💗 <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{d}){' ☠️' if killed else ''}")


async def render_view(
    target: Message | CallbackQuery,
    text: str,
    kb: Optional[InlineKeyboardMarkup] = None,
    photo: Optional[str] = None,
) -> None:
    """Безопасная отрисовка экрана с защитой от Flood Control (TelegramRetryAfter)."""
    try:
        if isinstance(target, Message):
            if photo:
                try:
                    await target.answer_photo(photo=photo, caption=text[:1024], reply_markup=kb)
                    return
                except TelegramBadRequest:
                    pass
            await target.answer(text[:4096], reply_markup=kb)
            return

        msg = target.message
        if not msg:
            return
        has_p = bool(msg.photo)
        try:
            if photo:
                if has_p:
                    await msg.edit_caption(caption=text[:1024], reply_markup=kb)
                else:
                    try:
                        await msg.delete()
                    except TelegramBadRequest:
                        pass
                    await msg.answer_photo(photo=photo, caption=text[:1024], reply_markup=kb)
            else:
                if has_p:
                    try:
                        await msg.delete()
                    except TelegramBadRequest:
                        pass
                    await msg.answer(text[:4096], reply_markup=kb)
                else:
                    await msg.edit_text(text[:4096], reply_markup=kb)
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e).lower():
                try:
                    await msg.answer(text[:4096], reply_markup=kb)
                except Exception:
                    pass
    except TelegramRetryAfter as e:
        logger.warning("Flood control in render_view: retry after %ss", e.retry_after)
        if isinstance(target, CallbackQuery):
            try:
                await target.answer(f"⏳ Слишком часто! Подождите {e.retry_after} сек.", show_alert=False)
            except Exception:
                pass


def main_reply_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Главное меню v3.2: вместо «Трейды» — «🏛 Плаза» (Стенды, LF/FT, Трейды, Геймпассы)."""
    row4 = [KeyboardButton(text="🏆 Лидерборд")]
    if is_admin:
        row4.append(KeyboardButton(text="⚙️ Админ-панель"))
    row4.append(KeyboardButton(text="🌐 Мультиплеер"))

    rows = [
        [KeyboardButton(text="🛡 Колода"), KeyboardButton(text="⚔️ Играть"), KeyboardButton(text="🎒 Инвентарь")],
        [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="📦 Крейты"), KeyboardButton(text="📖 Индекс")],
        [KeyboardButton(text="🌳 Дерево"), KeyboardButton(text="🏛 Плаза"), KeyboardButton(text="📜 Квесты")],
        row4,
    ]
    if GAME_SETTINGS.get("tg_enabled", "1") == "1":
        rows.append([KeyboardButton(text="🦃 Ивент")])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=False,
        input_field_placeholder="Меню Skibidi Verse v3.2...",
    )


def event_reply_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    row2 = [KeyboardButton(text="🛡 Колода")]
    if is_admin:
        row2.append(KeyboardButton(text="⚙️ Админ-панель"))
    row2.append(KeyboardButton(text="🎒 Инвентарь"))

    rows = [
        [KeyboardButton(text="⚔️ Играть"), KeyboardButton(text="📦 Крейты"), KeyboardButton(text="👤 Профиль")],
        row2,
        [KeyboardButton(text="🔙 Выйти из ивента")],
    ]
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=False,
        input_field_placeholder="🦃 Thanksgiving Event...",
    )


def is_user_in_event(u: Optional[Dict[str, Any]]) -> bool:
    return bool(u and u.get("in_event_mode") and GAME_SETTINGS.get("tg_enabled", "1") == "1")


class AccessMiddleware(BaseMiddleware):
    """Проверяет бан, техработы, автовыход из ивента и отсекает устаревшие оффлайн-сообщения."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user") or getattr(event, "from_user", None)
        if tg_user and not tg_user.is_bot:
            user, _ = await db.ensure_user(tg_user.id, tg_user.username, tg_user.full_name)
            is_adm = await db.is_admin(tg_user.id)
            if user["is_banned"] and not is_adm:
                if isinstance(event, Message):
                    await event.answer("🚫 Ваш аккаунт заблокирован.")
                elif isinstance(event, CallbackQuery):
                    await event.answer("🚫 Вы заблокированы.", show_alert=True)
                return
            if GAME_SETTINGS.get("maintenance", "0") == "1" and not is_adm:
                if isinstance(event, Message):
                    await event.answer("🛠 <b>Идут техработы!</b> Скоро вернёмся.")
                elif isinstance(event, CallbackQuery):
                    await event.answer("🛠 Техработы.", show_alert=True)
                return

            if isinstance(event, Message) and event.date and not event.document:
                age = time.time() - event.date.timestamp()
                txt_val = (event.text or "").strip()
                if age > STALE_MSG_SECONDS and not txt_val.startswith(("/start", "/rollback_db")):
                    try:
                        await event.answer("📡 <i>Похоже, у вас пропадал интернет — устаревший запрос отклонён. Повторите действие!</i>")
                    except Exception:
                        pass
                    return

            if user.get("in_event_mode") and GAME_SETTINGS.get("tg_enabled", "1") != "1":
                await db.update_user(tg_user.id, in_event_mode=0)
                user["in_event_mode"] = 0
            data["db_user"] = user
            data["is_admin"] = is_adm
        return await handler(event, data)


# ==============================================================================
# 5. FSM СОСТОЯНИЯ (ВСЕ РАЗДЕЛЫ v3.2)
# ==============================================================================

class PlayerFSM(StatesGroup):
    search = State()
    link_bot_token = State()
    promo_code = State()
    trade_target = State()
    trade_coins = State()
    trade_gems = State()


class PlazaFSM(StatesGroup):
    booth_price = State()
    board_offer = State()
    board_want = State()


class RarityFSM(StatesGroup):
    create = State()
    edit_val = State()


class CardFSM(StatesGroup):
    name = State()
    faction = State()
    rarity = State()
    cls = State()
    stats = State()
    boost = State()
    desc = State()
    photo = State()
    edit_val = State()


class CrateFSM(StatesGroup):
    name = State()
    curr = State()
    price = State()
    photo = State()
    builder = State()
    weight = State()
    edit_field = State()
    edit_weight = State()


class CurFSM(StatesGroup):
    name = State()
    drop_cfg = State()
    give_amt = State()


class TgAdminFSM(StatesGroup):
    edit_name = State()
    edit_rew = State()
    edit_mult = State()
    edit_team = State()
    edit_inf_ch = State()
    edit_trophies = State()
    edit_gems = State()
    add_ulog = State()


class HqAdminFSM(StatesGroup):
    en_create = State()
    en_edit_val = State()
    st_edit_val = State()


class PromoAdminFSM(StatesGroup):
    code = State()
    val = State()
    limits = State()


class WbAdminFSM(StatesGroup):
    spawn_cfg = State()
    edit_rewards = State()


class AdminFSM(StatesGroup):
    add_adm = State()
    add_sgn = State()
    find_u = State()
    u_coins = State()
    bcast = State()
    set_val = State()
    ev_cfg = State()


# ==============================================================================
# 6. ОСНОВНОЙ РОУТЕР: /start, ИВЕНТ, /updatelog, /promo, ДЕРЕВО, КВЕСТЫ, ПРОФИЛЬ, КОЛОДА, ИНВЕНТАРЬ, ИНДЕКС
# ==============================================================================

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    _, is_new = await db.ensure_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await db.update_user(message.from_user.id, in_event_mode=0)
    gift = ""
    if is_new:
        st_id = cfg_int("starter_card_id")
        st_card = await db.get_card(st_id) if st_id > 0 else None
        st_txt = f" и стартовый юнит <b>{esc(st_card['name'])}</b> (уже в слоте #1)!" if st_card else "!"
        gift = f"\n\n🎁 <b>Стартовый набор:</b> {INITIAL_COINS} 💰, 2 🦠 паразита{st_txt}"
    tg_note = (
        f"\n• 🦃 Активен <b>{esc(GAME_SETTINGS.get('tg_name', 'Thanksgiving Event'))}</b> — жми «🦃 Ивент» снизу!"
        if GAME_SETTINGS.get("tg_enabled", "1") == "1"
        else ""
    )
    kb_inline = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📰 Апдейт-логи (/updatelog)", callback_data="ulog:0"), InlineKeyboardButton(text="🎟 Промокод", callback_data="promo:ask")],
        [InlineKeyboardButton(text="🔽 Скрыть нижнее меню", callback_data="ui:hide_menu")],
    ])
    await message.answer(
        f"🚽 <b>Skibidi Verse: Cards & Infection (v3.2)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Сражайся 4×4 на Арене, штурмуй <b>📷 Cam HQ / 🔊 Spk HQ</b> и бей обновлённого <b>👹 Мирового Босса</b>!\n"
        f"• Заходи в <b>🏛 Трейд Плазу</b>: Стенды за 💰/💎, Доска LF/FT, P2P-трейды и <b>🎫 Геймпассы</b> (Open25, Double Lucky, Double Coins)!\n"
        f"• Активируй промокоды через /promo (все коды публикуются в @ggtdcardsnews), качай <b>🌳 Дерево</b> и выполняй <b>📜 Квесты</b>!"
        f"{tg_note}{gift}\n\n"
        f"👇 Используй меню снизу (вернуть меню — /start).",
        reply_markup=main_reply_kb(is_admin),
    )
    await message.answer("⚙️ <i>Быстрые действия:</i>", reply_markup=kb_inline)


@router.callback_query(F.data == "ui:hide_menu")
async def cb_hide_menu(cb: CallbackQuery):
    await cb.message.answer("🔽 Нижнее меню скрыто. Чтобы вернуть его обратно — нажмите /start.", reply_markup=ReplyKeyboardRemove())
    await cb.answer("Меню скрыто!")


# -------------------- ВКЛАДКА «🦃 ИВЕНТ» --------------------

@router.message(F.text == "🦃 Ивент")
async def menu_enter_event(message: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    if GAME_SETTINGS.get("tg_enabled", "1") != "1":
        await message.answer("🔒 Ивент сейчас не активен.", reply_markup=main_reply_kb(is_admin))
        return
    uid = message.from_user.id
    await db.update_user(uid, in_event_mode=1)

    tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
    tg_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🍗 Turkey Legs"
    bal = await db.get_user_currency_bal(uid, tg_cur_id) if tg_cur_id else 0

    tg_cr_id = cfg_int("tg_crate_id")
    cr_obj = await db.get_crate(tg_cr_id) if tg_cr_id else None
    cr_txt = f"<b>{esc(cr_obj['name'])}</b> ({cr_obj['price']} {esc(cur_name)})" if cr_obj else "<i>Скоро появится</i>"

    await message.answer(
        f"<b>{esc(tg_name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🍂 Добро пожаловать в ивентовый режим!\n\n"
        f"• ⚔️ В «<b>Играть</b>» доступны 3 ивентовых мода (<b>Easy / Medium / Hard</b>) с заражённой наградой за победу.\n"
        f"• 🍗 За победы вы получаете <b>{esc(cur_name)}</b> — ваш баланс: <b>{bal}</b>.\n"
        f"• 📦 В «<b>Крейты</b>» доступен эксклюзивный крейт: {cr_txt}.\n\n"
        f"👇 Вернуться обратно — «<b>🔙 Выйти из ивента</b>».",
        reply_markup=event_reply_kb(is_admin),
    )


@router.message(F.text == "🔙 Выйти из ивента")
async def menu_exit_event(message: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    await db.update_user(message.from_user.id, in_event_mode=0)
    await message.answer("🏠 Вы вернулись в обычный режим <b>Skibidi Verse</b>!", reply_markup=main_reply_kb(is_admin))


# -------------------- 🎟 ПРОМОКОДЫ (/promo) --------------------

@router.message(Command("promo"))
async def cmd_promo(m: Message, state: FSMContext):
    await state.clear()
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        _, msg = await db.redeem_promocode(m.from_user.id, parts[1].strip())
        await m.answer(msg)
        return
    await state.set_state(PlayerFSM.promo_code)
    await m.answer(
        "🎟 <b>АКТИВАЦИЯ ПРОМОКОДА</b>\n"
        "📢 Все актуальные промокоды публикуются в канале <b>@ggtdcardsnews</b>!\n\n"
        "Введите <b>промокод</b> (или <code>-</code> для отмены):"
    )


@router.callback_query(F.data == "promo:ask")
async def cb_promo_ask(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PlayerFSM.promo_code)
    await cb.message.answer(
        "🎟 <b>АКТИВАЦИЯ ПРОМОКОДА</b>\n"
        "📢 Все актуальные промокоды публикуются в канале <b>@ggtdcardsnews</b>!\n\n"
        "Введите <b>промокод</b> (или <code>-</code> для отмены):"
    )
    await cb.answer()


@router.message(PlayerFSM.promo_code)
async def fsm_promo_code(m: Message, state: FSMContext):
    await state.clear()
    raw = (m.text or "").strip()
    if not raw or raw == "-":
        await m.answer("❌ Ввод промокода отменён.")
        return
    _, msg = await db.redeem_promocode(m.from_user.id, raw)
    await m.answer(msg)


# -------------------- ПОСТОЯННЫЕ АПДЕЙТ-ЛОГИ (/updatelog) --------------------

async def render_update_logs(target: Message | CallbackQuery, page: int = 0):
    logs = await db.list_update_logs()
    if not logs:
        await render_view(target, "📰 <b>АПДЕЙТ-ЛОГИ</b>\n━━━━━━━━━━━━━━━━━━\n<i>Записей пока нет.</i>")
        return
    tp = len(logs)
    page = max(0, min(page, tp - 1))
    item = logs[page]
    dt = datetime.fromtimestamp(item["created_at"]).strftime("%d.%m.%Y %H:%M") if item.get("created_at") else "—"
    txt = (
        f"📰 <b>UPDATE LOG — {esc(item['version'])}</b> (Запись {page + 1}/{tp})\n"
        f"📅 <i>{dt}</i>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔥 <b>{esc(item['title'])}</b>\n\n"
        f"{esc(item['body'])}"
    )
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Новее", callback_data=f"ulog:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="Старее ➡️", callback_data=f"ulog:{page + 1}"))
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=[nav]))


@router.message(Command("updatelog"))
async def cmd_updatelog(m: Message, state: FSMContext):
    await state.clear()
    await render_update_logs(m, 0)


@router.callback_query(F.data.startswith("ulog:"))
async def cb_ulog(cb: CallbackQuery):
    await render_update_logs(cb, int(cb.data.split(":")[1]))
    await cb.answer()


# -------------------- 🌳 ДЕРЕВО НАВЫКОВ (С ЖИВЫМ ОБНОВЛЕНИЕМ PNG) --------------------

def _build_tree_caption_and_kb(u: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    bon = get_user_tree_bonuses(u)
    unlocked = bon["unlocked"]
    avail = get_available_tree_nodes(unlocked)
    gems = int(u.get("gems", 0))

    lines = [
        "🌳 <b>ДЕРЕВО НАВЫКОВ (UPGRADE TREE)</b>",
        f"💎 Гемы: <b>{gems:,}</b> | Открыто: <b>{len(unlocked)}/{len(UPGRADE_TREE_NODES)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🟣 Слот #1 за ход: <b>x{bon['slot1_actions']} действ.</b>",
        f"🟢 Удача (крейты): <b>x{bon['luck']}</b> | 🟠 Заражение: <b>x{bon['infect']}</b>",
        f"🟡 Монеты: <b>x{bon['coins']}</b> | 🔴 Скорость: <b>x{bon['speed']}</b>",
    ]
    if avail:
        lines.append("\n👇 <b>Доступно для открытия прямо сейчас:</b>")
    else:
        lines.append("\n🏆 <b>ВСЕ НАВЫКИ ДЕРЕВА ПОЛНОСТЬЮ ОТКРЫТЫ!</b>")

    rows: List[List[InlineKeyboardButton]] = []
    avail_sorted = sorted(avail, key=lambda k: (0 if k == "start" else 1, UPGRADE_TREE_NODES[k]["cost"]))
    for nk in avail_sorted:
        nd = UPGRADE_TREE_NODES[nk]
        cost = int(nd["cost"])
        can = gems >= cost
        mark = "🟢" if can else "🔒"
        cost_txt = "FREE" if cost == 0 else f"{cost}💎"
        rows.append([InlineKeyboardButton(text=f"{mark} {nd['title']} ({cost_txt}) — {nd['desc'][:28]}", callback_data=f"tree:buy:{nk}")])

    rows.append([InlineKeyboardButton(text="🔄 Обновить картинку", callback_data="tree:ref")])
    return "\n".join(lines)[:1024], InlineKeyboardMarkup(inline_keyboard=rows)


async def render_upgrade_tree(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    png_bytes = await asyncio.to_thread(render_upgrade_tree_image, u)
    cap, kb = _build_tree_caption_and_kb(u)
    photo_file = BufferedInputFile(png_bytes, filename="upgrade_tree.png")

    if isinstance(target, Message):
        await target.answer_photo(photo=photo_file, caption=cap, reply_markup=kb)
        return

    msg = target.message
    if not msg:
        return
    try:
        if msg.photo:
            await msg.edit_media(media=InputMediaPhoto(media=photo_file, caption=cap), reply_markup=kb)
        else:
            try:
                await msg.delete()
            except Exception:
                pass
            await msg.answer_photo(photo=photo_file, caption=cap, reply_markup=kb)
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            try:
                await msg.answer_photo(photo=photo_file, caption=cap, reply_markup=kb)
            except Exception:
                pass


@router.message(F.text.in_({"🌳 Дерево", "🌳 Дерево навыков"}))
@router.message(Command("tree"))
async def menu_tree(m: Message, state: FSMContext):
    await state.clear()
    await render_upgrade_tree(m, m.from_user.id)


@router.callback_query(F.data == "tree:ref")
async def cb_tree_ref(cb: CallbackQuery):
    await render_upgrade_tree(cb, cb.from_user.id)
    await cb.answer("🔄 Дерево обновлено!")


@router.callback_query(F.data.startswith("tree:buy:"))
async def cb_tree_buy(cb: CallbackQuery):
    nk = cb.data.split(":")[2]
    ok, msg = await db.unlock_tree_node(cb.from_user.id, nk)
    await cb.answer(msg, show_alert=not ok)
    if ok:
        await render_upgrade_tree(cb, cb.from_user.id)


# -------------------- 📜 ЕЖЕДНЕВНЫЕ И ЕЖЕНЕДЕЛЬНЫЕ КВЕСТЫ --------------------

async def render_quests(target: Message | CallbackQuery, uid: int, period: str = "daily"):
    u = await db.get_user(uid)
    defs = DAILY_QUESTS if period == "daily" else WEEKLY_QUESTS
    state_map = await db.get_quests_state(uid, period)
    title = "☀️ ЕЖЕДНЕВНЫЕ КВЕСТЫ" if period == "daily" else "🗓 ЕЖЕНЕДЕЛЬНЫЕ КВЕСТЫ"
    pkey = current_daily_key() if period == "daily" else current_weekly_key()

    lines = [
        f"📜 <b>{title}</b> (<code>{pkey}</code>)",
        f"💎 Гемы: <b>{u['gems']:,}</b> | 💰 Монеты: <b>{u['coins']:,}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• ☀️ Ежедневные •" if period == "daily" else "☀️ Ежедневные", callback_data="q:tab:daily"),
        InlineKeyboardButton(text="• 🗓 Еженедельные •" if period == "weekly" else "🗓 Еженедельные", callback_data="q:tab:weekly"),
    ]]

    for qk, _, qtitle, tgt, rg, rc in defs:
        prog, claimed = state_map.get(qk, (0, 0))
        bar = make_bar(prog, tgt, 8)
        if claimed:
            st_lbl = "✅ Забрано"
        elif prog >= tgt:
            st_lbl = "🎁 ГОТОВО!"
            rows.append([InlineKeyboardButton(text=f"🎁 Забрать: {qtitle[:22]} (+{rg}💎 +{rc}💰)", callback_data=f"q:cl:{period}:{qk}")])
        else:
            st_lbl = f"{prog}/{tgt}"
        lines.append(f"{qtitle}\n   {bar} <b>{st_lbl}</b> | Награда: <b>+{rg}💎 +{rc}💰</b>")

    rows.append([InlineKeyboardButton(text="🌳 В Дерево навыков", callback_data="tree:ref")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(F.text == "📜 Квесты")
@router.message(Command("quests"))
async def menu_quests(m: Message, state: FSMContext):
    await state.clear()
    await render_quests(m, m.from_user.id, "daily")


@router.callback_query(F.data.startswith("q:tab:"))
async def cb_q_tab(cb: CallbackQuery):
    await render_quests(cb, cb.from_user.id, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("q:cl:"))
async def cb_q_claim(cb: CallbackQuery):
    _, _, period, qk = cb.data.split(":")
    ok, rg, rc = await db.claim_quest(cb.from_user.id, period, qk)
    if not ok:
        await cb.answer("Квест ещё не выполнен или уже забран!", show_alert=True)
        return
    await cb.answer(f"🎁 Получено +{rg} 💎 и +{rc} 💰!", show_alert=True)
    await render_quests(cb, cb.from_user.id, period)


# -------------------- ДОЧЕРНИЕ БОТЫ (/linkbot) --------------------

async def render_user_linkbot(target: Message | CallbackQuery, uid: int):
    my_bots = await db.list_child_bots(owner_id=uid)
    allow = GAME_SETTINGS.get("allow_child_bots", "1") == "1"
    lines = [
        f"🤖 <b>МОИ ДОЧЕРНИЕ БОТЫ ({len(my_bots)}/{MAX_CHILD_BOTS_PER_USER})</b>",
        "━━━━━━━━━━━━━━━━━━",
        "Вы можете привязать до <b>2</b> собственных ботов из @BotFather!\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    if not my_bots:
        lines.append("<i>У вас пока нет привязанных ботов.</i>")
    else:
        for b in my_bots:
            st = "🚫 Заблокирован" if b["is_banned"] else ("🟢 Работает" if child_manager.is_running(b["id"]) else "🔴 Остановлен")
            uname = f"@{esc(b['username'])}" if b["username"] else f"Bot #{b['id']}"
            err = f"\n   └ ⚠️ <i>{esc(b['last_error'])}</i>" if b.get("last_error") else ""
            lines.append(f"• {uname} — {st} | Запросов: <b>{b['updates_count']}</b>{err}")
            btn_row = []
            if not b["is_banned"]:
                if child_manager.is_running(b["id"]):
                    btn_row.append(InlineKeyboardButton(text=f"⏹ Стоп {b['username'] or b['id']}", callback_data=f"lb:stop:{b['id']}"))
                else:
                    btn_row.append(InlineKeyboardButton(text=f"▶️ Старт {b['username'] or b['id']}", callback_data=f"lb:start:{b['id']}"))
            btn_row.append(InlineKeyboardButton(text="🗑 Отвязать", callback_data=f"lb:del:{b['id']}"))
            rows.append(btn_row)

    if len(my_bots) < MAX_CHILD_BOTS_PER_USER and allow:
        rows.append([InlineKeyboardButton(text="➕ Привязать нового бота", callback_data="lb:add")])
    elif not allow:
        lines.append("\n🔒 <i>Привязка новых ботов временно отключена администрацией.</i>")

    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.message(Command("linkbot"))
async def cmd_linkbot(m: Message, state: FSMContext):
    await state.clear()
    await render_user_linkbot(m, m.from_user.id)


@router.callback_query(F.data == "lb:add")
async def cb_lb_add(cb: CallbackQuery, state: FSMContext):
    uid = cb.from_user.id
    if GAME_SETTINGS.get("allow_child_bots", "1") != "1":
        await cb.answer("Привязка новых ботов отключена!", show_alert=True)
        return
    if len(await db.list_child_bots(owner_id=uid)) >= MAX_CHILD_BOTS_PER_USER:
        await cb.answer(f"Максимум {MAX_CHILD_BOTS_PER_USER} бота!", show_alert=True)
        return
    await state.set_state(PlayerFSM.link_bot_token)
    await cb.message.answer("🔑 Отправьте <b>API-токен</b> вашего бота от @BotFather:")
    await cb.answer()


@router.message(PlayerFSM.link_bot_token)
async def fsm_lb_token(m: Message, state: FSMContext):
    token = (m.text or "").strip()
    uid = m.from_user.id
    await state.clear()
    try:
        await m.delete()
    except Exception:
        pass

    if len(await db.list_child_bots(owner_id=uid)) >= MAX_CHILD_BOTS_PER_USER:
        await m.answer(f"❌ Достигнут лимит: максимум {MAX_CHILD_BOTS_PER_USER} бота.")
        return
    if not re.match(r"^\d{5,}:[A-Za-z0-9_-]{20,}$", token):
        await m.answer("❌ Некорректный формат токена!")
        return
    if token == BOT_TOKEN or await db.get_child_bot_by_token(token):
        await m.answer("❌ Этот бот уже привязан в системе!")
        return

    wait_msg = await m.answer("⏳ Проверяю токен и запускаю дочернего бота...")
    test_bot = Bot(token=token)
    try:
        me = await test_bot.get_me()
    except Exception as exc:
        await wait_msg.edit_text(f"❌ Токен не прошёл проверку Telegram: <code>{esc(str(exc)[:150])}</code>")
        return
    finally:
        await test_bot.session.close()

    cb_id = await db.create_child_bot(uid, token, me.id, me.username or "", me.full_name or "")
    row = await db.get_child_bot(cb_id)
    ok, msg_txt = await child_manager.start_bot(row)
    if ok:
        await wait_msg.edit_text(f"✅ Дочерний бот <b>@{esc(me.username)}</b> успешно привязан и запущен!")
    else:
        await wait_msg.edit_text(f"⚠️ Бот сохранён, но не запустился: {esc(msg_txt)}")


@router.callback_query(F.data.startswith("lb:start:"))
async def cb_lb_start(cb: CallbackQuery):
    cb_id = int(cb.data.split(":")[2])
    row = await db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    ok, msg_txt = await child_manager.start_bot(row)
    await cb.answer(msg_txt, show_alert=not ok)
    await render_user_linkbot(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("lb:stop:"))
async def cb_lb_stop(cb: CallbackQuery):
    cb_id = int(cb.data.split(":")[2])
    row = await db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    await child_manager.stop_bot(cb_id, mark_db_inactive=True)
    await cb.answer("⏹ Бот остановлен.")
    await render_user_linkbot(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("lb:del:"))
async def cb_lb_del(cb: CallbackQuery):
    cb_id = int(cb.data.split(":")[2])
    row = await db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    await child_manager.stop_bot(cb_id, mark_db_inactive=False)
    await db.delete_child_bot(cb_id)
    await cb.answer("🗑 Бот отвязан!", show_alert=True)
    await render_user_linkbot(cb, cb.from_user.id)


# -------------------- ПРОФИЛЬ (С ГЕЙМПАССАМИ, ПРОМОКОДАМИ И МОДИФИКАТОРАМИ) --------------------

async def build_profile_text(u: Dict[str, Any], is_self: bool = True) -> str:
    uid = u["user_id"]
    inv = await db.get_inventory(uid)
    eq = [c for c in inv if c["equip_slot"] > 0]
    power = sum(calc_card_stats(c)["power"] for c in eq)
    _, r_name, _, r_rew, r_inf = get_rank_info(u["trophies"])
    shiny_c = sum(1 for c in inv if c["is_shiny"])
    inf_c = sum(1 for c in inv if c["is_infected"])
    s_role = await db.get_signer_role(uid)
    badge = " | 👑 Admin Signer" if s_role == "admin" else (" | 🤝 Partner Signer" if s_role == "partner" else "")
    tb = get_user_tree_bonuses(u)
    active_gp = await db.get_active_passes(uid)
    vouchers = await db.list_vouchers(uid)
    gp_names = ", ".join(GAMEPASSES[pk][0] for pk in active_gp if pk in GAMEPASSES) or "Нет"

    extra_curs = await db.get_user_currencies(uid)
    cur_lines = "\n".join(f"   • {esc(c['name'])}: <b>{c['amount']}</b>" for c in extra_curs)
    cur_block = f"\n{cur_lines}" if cur_lines else ""

    l_mult, l_sec, c_mult, c_sec = get_active_events()
    ev_parts = []
    if l_mult > 1.0:
        ev_parts.append(f"🍀 Luck x{l_mult} ({l_sec // 60}м)")
    if c_mult > 1.0:
        ev_parts.append(f"💰 Coins x{c_mult} ({c_sec // 60}м)")
    ev_line = f"\n🎉 <b>Бусты:</b> {' | '.join(ev_parts)}" if ev_parts else ""
    mode_tag = f"\n🦃 Режим: <b>{esc(GAME_SETTINGS.get('tg_name', 'Thanksgiving Event'))}</b>" if is_user_in_event(u) else ""

    return (
        f"{'👤 <b>ВАШ ПРОФИЛЬ</b>' if is_self else '🔎 <b>ПРОФИЛЬ ИГРОКА</b>'}{mode_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🪪 {fmt_user(u)}{badge}\n"
        f"🎖 Rank: <b>{r_name}</b> (🏆 {u['trophies']})\n"
        f"   └ Награды: <b>x{r_rew}</b> | Заражение: <b>+{r_inf}%</b>\n\n"
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b>{cur_block}\n"
        f"🦠 Паразиты: Обыч. <b>{u['p_common']}</b> | Улучш. <b>{u['p_upgraded']}</b> | Элит. <b>{u['p_elite']}</b>\n"
        f"🎫 Геймпассы: <b>{gp_names}</b> (Ваучеров: <b>{len(vouchers)}</b>)\n"
        f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟢x{tb['luck']} | 🟠x{tb['infect']} | 🟡x{tb['coins']} | 🔴x{tb['speed']}\n\n"
        f"🛡 Колода: <b>{len(eq)}/{MAX_DECK_SIZE}</b> (⚡ Power: <b>{power:,}</b>)\n"
        f"🃏 Карт: <b>{len(inv)}</b> (✨Shiny: {shiny_c} | 🦠Infected: {inf_c})\n"
        f"📊 Бои: <b>{u['wins']}W / {u['losses']}L</b> | 💥 Урон: <b>{int(u['total_damage']):,}</b>\n"
        f"🦠 Заражений: <b>{u['infections_success']}</b> | 🎯 Пити: <b>+{u['pity_bonus']}%</b> | 🔥 Входы: <b>{u['daily_streak']} дн.</b>{ev_line}"
    )


def profile_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Ежедневка", callback_data="prof:daily"), InlineKeyboardButton(text="🎟 Промокод", callback_data="promo:ask")],
            [InlineKeyboardButton(text="📜 Квесты", callback_data="q:tab:daily"), InlineKeyboardButton(text="🧬 Моды боя", callback_data="prof:mods")],
            [InlineKeyboardButton(text="🔎 Найти игрока", callback_data="prof:search"), InlineKeyboardButton(text="🤖 Мои боты", callback_data="prof:bots")],
            [InlineKeyboardButton(text="📰 Апдейт-логи", callback_data="ulog:0"), InlineKeyboardButton(text="🔄 Обновить", callback_data="prof:ref")],
            [InlineKeyboardButton(text="🔽 Скрыть меню", callback_data="ui:hide_menu")],
        ]
    )


@router.message(F.text == "👤 Профиль")
async def menu_profile(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(await build_profile_text(await db.get_user(message.from_user.id), True), reply_markup=profile_kb())


@router.callback_query(F.data == "prof:ref")
async def cb_prof_ref(cb: CallbackQuery):
    await render_view(cb, await build_profile_text(await db.get_user(cb.from_user.id), True), profile_kb())
    await cb.answer("Обновлено!")


@router.callback_query(F.data == "prof:bots")
async def cb_prof_bots(cb: CallbackQuery):
    await render_user_linkbot(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "prof:daily")
async def cb_prof_daily(cb: CallbackQuery):
    uid = cb.from_user.id
    u = await db.get_user(uid)
    now = int(time.time())
    diff = now - u["last_daily"]
    if diff < DAILY_COOLDOWN:
        r = DAILY_COOLDOWN - diff
        await cb.answer(f"⏳ Через {r // 3600}ч {(r % 3600) // 60}м", show_alert=True)
        return
    streak = u["daily_streak"] + 1 if diff < DAILY_COOLDOWN * 2 else 1
    _, _, c_mult, _ = get_active_events()
    tb = get_user_tree_bonuses(u)
    gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
    base_d = cfg_int("daily_base_coins")
    coins = int((base_d + min(streak, 10) * 35) * c_mult * tb["coins"] * gp_coins)
    gems_won = 8 + min(streak, 7) * 3
    await db.update_user(uid, last_daily=now, daily_streak=streak)
    await db.add_coins(uid, coins)
    await db.add_gems(uid, gems_won)
    p_key = "upgraded" if streak % 3 == 0 else "common"
    await db.add_parasite(uid, p_key, 1)
    await cb.answer(f"🎁 +{coins:,} 💰, +{gems_won} 💎 + 1 {PARASITES[p_key][0]} (День {streak})", show_alert=True)
    await render_view(cb, await build_profile_text(await db.get_user(uid), True), profile_kb())


@router.callback_query(F.data == "prof:search")
async def cb_prof_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PlayerFSM.search)
    await cb.message.answer("🔎 Введите <b>@username</b> или <b>ID</b> игрока:")
    await cb.answer()


@router.message(PlayerFSM.search)
async def fsm_prof_search(m: Message, state: FSMContext):
    await state.clear()
    t = await db.find_user(m.text or "")
    if not t:
        await m.answer("❌ Игрок не найден.")
        return
    await m.answer(await build_profile_text(t, is_self=(t["user_id"] == m.from_user.id)))


async def render_mods(target: Message | CallbackQuery, uid: int, back_cb: str = "prof:ref"):
    u = await db.get_user(uid)
    cm = sum(v[1] for k, v in BATTLE_MODS.items() if u.get(k))
    im = sum(v[3] for k, v in BATTLE_MODS.items() if u.get(k))
    txt = (
        f"🧬 <b>МОДИФИКАТОРЫ БОЯ (обычная арена)</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"🔴 Дебаффы увеличивают монеты, кубки и <b>шанс заражения</b>.\n"
        f"🟢 Баффы упрощают бой, но режут монеты.\n"
        f"<i>⚠️ В штабах HQ и Thanksgiving Event модификаторы отключены.</i>\n\n"
        f"📊 Итог: Монеты <b>{max(0.2, 1.0 + cm):.2f}x</b> | Заражение: <b>+{im}%</b> от шанса"
    )
    rows = [[InlineKeyboardButton(text=f"{'✅' if u.get(k) else '❌'} {v[0]}", callback_data=f"mod:{k}:{back_cb}")] for k, v in BATTLE_MODS.items()]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=back_cb)])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "prof:mods")
async def cb_prof_mods(cb: CallbackQuery):
    await render_mods(cb, cb.from_user.id, "prof:ref")
    await cb.answer()


@router.callback_query(F.data.startswith("mod:"))
async def cb_mod_toggle(cb: CallbackQuery):
    _, k, back = cb.data.split(":", 2)
    u = await db.get_user(cb.from_user.id)
    await db.update_user(cb.from_user.id, **{k: 0 if u.get(k) else 1})
    await render_mods(cb, cb.from_user.id, back)
    await cb.answer()


# -------------------- КОЛОДА (МАКС. 2 БУСТЕРА В КОЛОДЕ) --------------------

async def render_deck(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    inv = await db.get_inventory(uid)
    smap = {c["equip_slot"]: c for c in inv if c["equip_slot"] > 0}
    pwr = sum(calc_card_stats(c)["power"] for c in smap.values())
    b_cnt = sum(1 for c in smap.values() if has_class(c, "Booster"))
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]
    s1_hint = f" | ⚡ Слот #1: <b>x{tb['slot1_actions']} действ./ход</b>" if tb["slot1_actions"] > 1 else ""
    lines = [
        f"🛡 <b>БОЕВАЯ КОЛОДА ({len(smap)}/{MAX_DECK_SIZE})</b> | ⚡ Power: <b>{pwr:,}</b>{s1_hint}",
        f"✨ Бустеров надето: <b>{b_cnt}/{MAX_BOOSTERS_IN_DECK}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    s_btns = []
    for s in range(1, MAX_DECK_SIZE + 1):
        c = smap.get(s)
        if c:
            st = calc_card_stats(c)
            r_ico = get_rarity(c["rarity"])["emoji"]
            classes = parse_card_classes(c["class_type"])
            c_ico = format_classes_icons(classes)
            stat = (
                f"✨x{st['b_dmg']}/x{st['b_hp']}"
                if classes == ["Booster"]
                else (f"💗{st['atk']} ❤️{st['hp']}" if all(x in ("Healer", "Medic") for x in classes) else f"⚔️{st['atk']} ❤️{st['hp']}")
            )
            act_mark = f" ⚡x{tb['slot1_actions']}" if (s == 1 and tb["slot1_actions"] > 1) else ""
            lines.append(f"{nums[s - 1]} {r_ico}{c_ico} <b>{esc(c['name'])}</b>{fmt_serial(c)}{card_badges(c)}{act_mark} Lvl.{c['level']} [{stat}]")
            s_btns.append(InlineKeyboardButton(text=f"{nums[s - 1]} {c['name'][:12]}", callback_data=f"eq:slot:{s}:0"))
        else:
            lines.append(f"{nums[s - 1]} ⬜ <i>[Пустой слот]</i>")
            s_btns.append(InlineKeyboardButton(text=f"{nums[s - 1]} Пусто", callback_data=f"eq:slot:{s}:0"))

    rows = [
        s_btns[:2], s_btns[2:],
        [InlineKeyboardButton(text="⚡ Авто-колода", callback_data="eq:auto"), InlineKeyboardButton(text="❌ Снять всех", callback_data="eq:clear")],
        [InlineKeyboardButton(text=f"🎒 Инвентарь ({len(inv)})", callback_data="inv:all:0"), InlineKeyboardButton(text="📖 Индекс", callback_data="idx:0")],
    ]
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_slot_picker(target: Message | CallbackQuery, uid: int, slot: int, page: int = 0):
    inv = await db.get_inventory(uid)
    cur = next((c for c in inv if c["equip_slot"] == slot), None)
    avail = [c for c in inv if not c.get("market_id") and c["equip_slot"] == 0]
    avail.sort(key=lambda x: (get_rarity(x["rarity"])["weight"], x["is_shiny"], x["is_infected"], calc_card_stats(x)["power"]), reverse=True)
    per = 6
    tp = max(1, (len(avail) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    txt = (
        f"🎯 <b>СЛОТ #{slot}</b>\n"
        f"Текущая карта: {('<b>' + esc(cur['name']) + '</b> ' + card_badges(cur)) if cur else '<i>Пусто</i>'}\n"
        f"<i>⚠️ В колоду можно надеть не более {MAX_BOOSTERS_IN_DECK} Бустеров одновременно.</i>"
    )
    rows = []
    if cur:
        rows.append([InlineKeyboardButton(text="ℹ️ Инфо", callback_data=f"c:v:{cur['inv_id']}:deck:0"), InlineKeyboardButton(text="➖ Освободить", callback_data=f"eq:un:{cur['inv_id']}")])
    for c in avail[page * per : (page + 1) * per]:
        r_ico = get_rarity(c["rarity"])["emoji"]
        sn = f" #{c['serial_number']:04d}" if c["serial_number"] else ""
        rows.append([InlineKeyboardButton(text=f"{r_ico}{card_badges(c)} {c['name']}{sn} (Lvl.{c['level']})", callback_data=f"eq:put:{slot}:{c['inv_id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"eq:slot:{slot}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"eq:slot:{slot}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К колоде", callback_data="eq:home")]])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


# -------------------- ИНВЕНТАРЬ И ПРОДАЖА ЮНИТОВ --------------------

async def render_inventory(target: Message | CallbackQuery, uid: int, flt: str = "all", page: int = 0):
    u = await db.get_user(uid)
    inv = await db.get_inventory(uid)

    if flt == "sh":
        fl = [c for c in inv if c["is_shiny"]]
    elif flt == "inf":
        fl = [c for c in inv if c["is_infected"]]
    elif flt == "eq":
        fl = [c for c in inv if c["equip_slot"] > 0]
    else:
        fl = inv

    stacks: List[Tuple[Dict[str, Any], int]] = []
    seen: Dict[Tuple, int] = {}
    for c in fl:
        if c["equip_slot"] > 0 or c.get("market_id") or c["serial_number"] > 0 or c["sign_type"] != "none":
            stacks.append((c, 1))
            continue
        k = (c["card_id"], c["is_shiny"], c["is_infected"], c["level"])
        if k in seen:
            idx = seen[k]
            stacks[idx] = (stacks[idx][0], stacks[idx][1] + 1)
        else:
            seen[k] = len(stacks)
            stacks.append((c, 1))

    stacks.sort(
        key=lambda x: (
            1 if x[0]["sign_type"] != "none" else 0,
            get_rarity(x[0]["rarity"])["weight"],
            x[0]["is_shiny"],
            x[0]["is_infected"],
            x[0]["level"],
            x[0]["card_id"],
        ),
        reverse=True,
    )

    per = 10
    tp = max(1, (len(stacks) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    chunk = stacks[page * per : (page + 1) * per]

    unique_cnt = len({c["card_id"] for c in inv})
    shiny_cnt = sum(1 for c in inv if c["is_shiny"])
    inf_cnt = sum(1 for c in inv if c["is_infected"])
    flt_names = {"all": "Все", "sh": "✨ Shiny", "inf": "🦠 Infected", "eq": "✅ В колоде"}

    lines = [
        f"🎒 <b>ИНВЕНТАРЬ КАРТ — {flt_names.get(flt, 'Все')} (Стр. {page + 1}/{tp})</b>",
        f"🃏 Всего: <b>{len(inv)}</b> (Уник: {unique_cnt} | ✨{shiny_cnt} | 🦠{inf_cnt})",
        f"💰 <b>{u['coins']:,}</b> | 💎 <b>{u.get('gems', 0):,}</b> | 🦠<b>{u['p_common']}</b>/☣️<b>{u['p_upgraded']}</b>/💎<b>{u['p_elite']}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    if not chunk:
        lines.append("<i>В этом разделе пока пусто.</i>")
    else:
        for idx, (c, qty) in enumerate(chunk, page * per + 1):
            r_ico = get_rarity(c["rarity"])["emoji"]
            c_ico = format_classes_icons(c["class_type"])
            tag = f"✅#{c['equip_slot']} " if c["equip_slot"] > 0 else ("🏛 " if c.get("market_id") else "")
            b = card_badges(c)
            sn = fmt_serial(c)
            sgn_str = f" <i>(✍️ {esc(c['signed_by'])})</i>" if c["sign_type"] != "none" and c.get("signed_by") else ""
            lines.append(f"{idx}. {tag}{r_ico}{c_ico} <b>{esc(c['name'])}</b>{sn}{b}{sgn_str} [Lvl.{c['level']}] — <b>{qty} шт.</b>")

    lines.append("\n👇 <i>Выберите карту ниже или нажмите «💵 Продать юнитов»:</i>")

    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• Все •" if flt == "all" else "Все", callback_data="inv:all:0"),
        InlineKeyboardButton(text="• ✨ •" if flt == "sh" else "✨ Shiny", callback_data="inv:sh:0"),
        InlineKeyboardButton(text="• 🦠 •" if flt == "inf" else "🦠 Inf", callback_data="inv:inf:0"),
        InlineKeyboardButton(text="• ✅ •" if flt == "eq" else "✅ Колода", callback_data="inv:eq:0"),
    ]]

    btn_row: List[InlineKeyboardButton] = []
    for idx, (c, _) in enumerate(chunk, page * per + 1):
        r_ico = get_rarity(c["rarity"])["emoji"]
        btn_row.append(InlineKeyboardButton(text=f"{idx}. {r_ico} {c['name'][:11]}", callback_data=f"c:v:{c['inv_id']}:{flt}:{page}"))
        if len(btn_row) == 2:
            rows.append(btn_row)
            btn_row = []
    if btn_row:
        rows.append(btn_row)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"inv:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"inv:{flt}:{page + 1}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton(text="💵 Продать юнитов", callback_data="sell:menu"),
        InlineKeyboardButton(text="🛡 Колода", callback_data="eq:home"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_bulk_sell_menu(target: Message | CallbackQuery, uid: int):
    inv = await db.get_inventory(uid)
    sellable: Dict[str, int] = {}
    for c in inv:
        if c["equip_slot"] == 0 and not c.get("market_id") and not c["is_shiny"] and not c["is_infected"] and c["sign_type"] == "none":
            rk = str(c["rarity"]).lower()
            sellable[rk] = sellable.get(rk, 0) + 1

    lines = [
        "💵 <b>МАССОВАЯ ПРОДАЖА ЮНИТОВ</b>",
        "━━━━━━━━━━━━━━━━━━",
        "Цены продажи за 1 шт.:",
        "• ⚪️ Common — <b>5 💰</b> | 🟢 Uncommon — <b>15 💰</b>",
        "• 🟣 Epic — <b>50 💰</b> | 🟡 Legendary — <b>200 💰</b> | 🔴 Mythic — <b>500 💰</b>",
        "",
        "🛡 <i>Карты в колоде, на стенде, ✨ Shiny, 🦠 Infected, 🌀 Ethereal, 🩷 Exclusive и с ✍️ Сигной НЕ продаются массово (только вручную).</i>",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for rk in ("common", "uncommon", "epic", "legendary", "mythic"):
        cnt = sellable.get(rk, 0)
        r = get_rarity(rk)
        pr = get_unit_sell_price(rk)
        tot = cnt * pr
        if cnt > 0:
            rows.append([InlineKeyboardButton(text=f"💵 Продать всех {r['emoji']} {r['name']} ({cnt} шт. = +{tot:,} 💰)", callback_data=f"sell:bulk:{rk}")])
        else:
            rows.append([InlineKeyboardButton(text=f"{r['emoji']} {r['name']} — 0 шт. ({pr}💰/шт)", callback_data="noop")])
    rows.append([InlineKeyboardButton(text="🔙 В Инвентарь", callback_data="inv:all:0")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "sell:menu")
async def cb_sell_menu(cb: CallbackQuery):
    await render_bulk_sell_menu(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("sell:bulk:"))
async def cb_sell_bulk(cb: CallbackQuery):
    rk = cb.data.split(":")[2]
    cnt, coins = await db.bulk_sell_by_rarity(cb.from_user.id, rk)
    if cnt <= 0:
        await cb.answer("Нет доступных карт этой редкости для продажи.", show_alert=True)
        return
    await db.add_quest_progress(cb.from_user.id, "sells", cnt)
    await cb.answer(f"💵 Продано {cnt} шт. за +{coins:,} 💰!", show_alert=True)
    await render_bulk_sell_menu(cb, cb.from_user.id)


async def render_card_view(target: Message | CallbackQuery, uid: int, inv_id: int, flt: str, page: int):
    item = await db.get_inv_item(inv_id)
    if not item or item["user_id"] != uid:
        await render_inventory(target, uid, "all", 0)
        return
    ex_t, ex_s, ex_i = await db.get_card_exist_stats(item["card_id"])
    txt = format_card_info(item, ex_t, ex_s, ex_i)
    inv = await db.get_inventory(uid)
    used = {c["equip_slot"] for c in inv if c["equip_slot"] > 0}
    free = next((s for s in range(1, MAX_DECK_SIZE + 1) if s not in used), None)
    sell_pr = get_unit_sell_price(item["rarity"])

    rows = []
    if not item.get("market_id"):
        if item["equip_slot"] > 0:
            rows.append([InlineKeyboardButton(text=f"➖ Снять со слота #{item['equip_slot']}", callback_data=f"c:un:{inv_id}:{flt}:{page}")])
        elif free:
            rows.append([InlineKeyboardButton(text=f"✅ Надеть в слот #{free}", callback_data=f"c:eq:{inv_id}:{free}:{flt}:{page}")])
        else:
            rows.append([InlineKeyboardButton(text="🔄 Колода полна (выбрать слот)", callback_data="eq:home")])
        act = []
        role = await db.get_signer_role(uid)
        if role:
            pct = cfg_float("admin_sign_pct") if role == "admin" else cfg_float("partner_sign_pct")
            act.append(InlineKeyboardButton(text=f"{'👑' if role == 'admin' else '🤝'} Сигна (+{fmt_pct(pct)}%)", callback_data=f"c:sgn:{inv_id}:{flt}:{page}"))
        act.append(InlineKeyboardButton(text="🏛 На Плазу", callback_data=f"c:sell:{inv_id}"))
        if item["equip_slot"] == 0:
            act.append(InlineKeyboardButton(text=f"💵 Продать (+{sell_pr}💰)", callback_data=f"c:qs:{inv_id}:{flt}:{page}"))
        rows.append(act)
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="eq:home" if flt == "deck" else f"inv:{flt}:{page}")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows), photo=item.get("photo_id") or None)


# -------------------- ИНДЕКС КАРТ (С УЧЁТОМ DOUBLE LUCKY ДЛЯ КРЕЙТОВ И HQ) --------------------

async def render_index(target: Message | CallbackQuery, uid: int, page: int = 0):
    all_cards = await db.list_cards()
    if not all_cards:
        await render_view(
            target,
            "📖 <b>INDEX КАРТ</b>\n━━━━━━━━━━━━━━━━━━━━━━━━\n<i>В базе пока нет ни одного юнита.</i>",
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🛡 Колода", callback_data="eq:home")]]),
        )
        return

    discovered = await db.get_discovered_ids(uid)
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    gp_lucky = 2.0 if has_lucky2 else 1.0
    _, _, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_crate_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky)
    eff_inf_mult = round(l_mult * tb["infect"], 4)

    all_c_by_id = {str(c["id"]): c for c in all_cards}
    crates = await db.list_crates(active_only=True)
    crate_sources: Dict[int, List[str]] = {}
    for cr in crates:
        probs = calc_crate_probs(cr["cards"], all_c_by_id, eff_crate_luck)
        for co, pct in probs:
            if pct > 0:
                crate_sources.setdefault(co["id"], []).append(f"{cr['name']} ({fmt_pct(round(pct, 4))}%)")

    special_sources: Dict[int, List[str]] = {}
    for zk, (ztitle, _) in HQ_ZONES.items():
        for st in await db.list_hq_stages(zk):
            rcid = int(st.get("reward_card_id") or 0)
            if rcid > 0:
                dlbl = HQ_DIFFS.get(st["diff"], (st["diff"], 0))[0].split()[-1]
                ch = fmt_pct(float(st["infect_chance"]))
                special_sources.setdefault(rcid, []).append(f"{ztitle} {dlbl} ({ch}%)")
    if GAME_SETTINGS.get("tg_enabled", "1") == "1":
        for mk, mlbl in TG_MODES.items():
            tcid = cfg_int(f"tg_inf_card_{mk}")
            if tcid > 0:
                ch = fmt_pct(cfg_float(f"tg_inf_chance_{mk}"))
                special_sources.setdefault(tcid, []).append(f"🦃 Event {mlbl.split()[-1]} ({ch}%)")

    all_cards.sort(key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    per = 8
    tp = max(1, (len(all_cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    chunk = all_cards[page * per : (page + 1) * per]

    lines = [
        f"📖 <b>INDEX КАРТ (Стр. {page + 1}/{tp})</b>",
        f"🧩 Открыто: <b>{len(discovered)}/{len(all_cards)}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    if eff_crate_luck > 1.0:
        lines.append(
            f"🍀 <b>Ваш Luck в крейтах: x{eff_crate_luck}</b>"
            + (" (вкл. 🎫 Double Lucky x2!)" if has_lucky2 else "")
            + "\n"
        )

    for idx, c in enumerate(chunk, page * per + 1):
        ex_t, ex_s, ex_i = await db.get_card_exist_stats(c["id"])
        r = get_rarity(c["rarity"])
        classes = parse_card_classes(c["class_type"])
        c_ico = format_classes_icons(classes)
        c_lbl = format_classes_label(classes)
        eff_inf = calc_infect_chance(float(r["infect_chance"]), r_inf, eff_inf_mult)

        mut_parts = []
        if ex_s > 0:
            mut_parts.append(f"✨ Shiny: {ex_s}")
        if ex_i > 0:
            mut_parts.append(f"🦠 Infected: {ex_i}")
        mut_str = f" ({', '.join(mut_parts)})" if mut_parts else ""

        src_parts = []
        if not c["hide_from_ai"]:
            src_parts.append(f"🦠 Infect: {fmt_pct(eff_inf)}%")
        if c["id"] in special_sources:
            src_parts.append("🦠 " + ", ".join(special_sources[c["id"]][:2]))
        if c["id"] in crate_sources:
            src_parts.append("📦 " + ", ".join(crate_sources[c["id"]][:2]))
        src_str = " | ".join(src_parts) if src_parts else "Exclusive"

        if c["id"] in discovered:
            if classes == ["Booster"]:
                stat_l = f"✨ Buff: ATK x{c['booster_dmg_mult']} / HP x{c['booster_hp_mult']}"
            elif all(x in ("Healer", "Medic") for x in classes):
                stat_l = f"💗 Heal: {c['atk']} | ❤️ HP: {c['hp']}"
            else:
                stat_l = f"⚔️ ATK: {c['atk']} | ❤️ HP: {c['hp']}"
            lines.append(
                f"{idx}. {r['emoji']}{c_ico} <b>{esc(c['name'])}</b> [{esc(c_lbl)}]\n"
                f"   └ {fmt_rarity_badge(c['rarity'])} | {src_str}\n"
                f"   └ {stat_l}\n"
                f"   └ 🌍 Exist: <b>{ex_t}</b>{mut_str}"
            )
        else:
            lines.append(
                f"{idx}. <b>???</b> (Locked)\n"
                f"   └ {fmt_rarity_badge(c['rarity'])} | {src_str}\n"
                f"   └ 🌍 Exist: <b>{ex_t}</b>{mut_str}"
            )

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"idx:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"idx:{page + 1}"))
    kb = InlineKeyboardMarkup(inline_keyboard=[nav, [InlineKeyboardButton(text="🎒 Инвентарь", callback_data="inv:all:0"), InlineKeyboardButton(text="🛡 Колода", callback_data="eq:home")]])
    await render_view(target, "\n".join(lines), kb)


@router.message(F.text == "🛡 Колода")
async def menu_deck(m: Message, state: FSMContext):
    await state.clear()
    await render_deck(m, m.from_user.id)


@router.message(F.text == "🎒 Инвентарь")
async def menu_inventory(m: Message, state: FSMContext):
    await state.clear()
    await render_inventory(m, m.from_user.id, "all", 0)


@router.message(F.text == "📖 Индекс")
async def menu_index(m: Message, state: FSMContext):
    await state.clear()
    await render_index(m, m.from_user.id, 0)


@router.callback_query(F.data == "eq:home")
async def cb_eq_home(cb: CallbackQuery):
    await render_deck(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("eq:slot:"))
async def cb_eq_slot(cb: CallbackQuery):
    _, _, s, p = cb.data.split(":")
    await render_slot_picker(cb, cb.from_user.id, int(s), int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("eq:put:"))
async def cb_eq_put(cb: CallbackQuery):
    _, _, s, iid = cb.data.split(":")
    ok, msg = await db.set_equip_slot(cb.from_user.id, int(iid), int(s))
    await cb.answer(msg, show_alert=not ok)
    if ok:
        await render_deck(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("eq:un:"))
async def cb_eq_un(cb: CallbackQuery):
    await db.set_equip_slot(cb.from_user.id, int(cb.data.split(":")[2]), 0)
    await cb.answer("➖ Снято!")
    await render_deck(cb, cb.from_user.id)


@router.callback_query(F.data == "eq:clear")
async def cb_eq_clear(cb: CallbackQuery):
    await db.clear_equip(cb.from_user.id)
    await cb.answer("❌ Очищено!")
    await render_deck(cb, cb.from_user.id)


@router.callback_query(F.data == "eq:auto")
async def cb_eq_auto(cb: CallbackQuery):
    uid = cb.from_user.id
    inv = [c for c in await db.get_inventory(uid) if not c.get("market_id")]
    if not inv:
        await cb.answer("Инвентарь пуст!", show_alert=True)
        return
    await db.clear_equip(uid)
    by_pwr = sorted(inv, key=lambda x: calc_card_stats(x)["power"], reverse=True)
    chosen: List[Dict[str, Any]] = []
    boosters_used = 0

    best_dd = next((c for c in by_pwr if parse_card_classes(c["class_type"]) != ["Booster"]), None)
    if best_dd:
        chosen.append(best_dd)
        if has_class(best_dd, "Booster"):
            boosters_used += 1

    boosters = sorted([c for c in inv if has_class(c, "Booster")], key=lambda x: calc_card_stats(x)["b_dmg"], reverse=True)
    for b in boosters:
        if boosters_used >= MAX_BOOSTERS_IN_DECK or len(chosen) >= MAX_DECK_SIZE:
            break
        if b["inv_id"] not in {x["inv_id"] for x in chosen}:
            chosen.append(b)
            boosters_used += 1
            break

    for c in by_pwr:
        if len(chosen) >= MAX_DECK_SIZE:
            break
        if c["inv_id"] in {x["inv_id"] for x in chosen}:
            continue
        if has_class(c, "Booster") and boosters_used >= MAX_BOOSTERS_IN_DECK:
            continue
        chosen.append(c)
        if has_class(c, "Booster"):
            boosters_used += 1

    for idx, c in enumerate(chosen, 1):
        await db.set_equip_slot(uid, c["inv_id"], idx)
    await cb.answer("⚡ Оптимальная колода собрана!", show_alert=True)
    await render_deck(cb, uid)


@router.callback_query(F.data.startswith("inv:"))
async def cb_inv(cb: CallbackQuery):
    _, flt, p = cb.data.split(":")
    await render_inventory(cb, cb.from_user.id, flt, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("idx:"))
async def cb_idx(cb: CallbackQuery):
    await render_index(cb, cb.from_user.id, int(cb.data.split(":")[1]))
    await cb.answer()


@router.callback_query(F.data.startswith("c:v:"))
async def cb_cv(cb: CallbackQuery):
    _, _, iid, flt, p = cb.data.split(":")
    await render_card_view(cb, cb.from_user.id, int(iid), flt, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("c:eq:"))
async def cb_ceq(cb: CallbackQuery):
    _, _, iid, sl, flt, p = cb.data.split(":")
    ok, msg = await db.set_equip_slot(cb.from_user.id, int(iid), int(sl))
    await cb.answer(msg, show_alert=not ok)
    if ok:
        await render_card_view(cb, cb.from_user.id, int(iid), flt, int(p))


@router.callback_query(F.data.startswith("c:un:"))
async def cb_cun(cb: CallbackQuery):
    _, _, iid, flt, p = cb.data.split(":")
    await db.set_equip_slot(cb.from_user.id, int(iid), 0)
    await cb.answer("➖ Снято!")
    await render_card_view(cb, cb.from_user.id, int(iid), flt, int(p))


@router.callback_query(F.data.startswith("c:qs:"))
async def cb_c_qsell(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    iid = int(iid_s)
    it = await db.get_inv_item(iid)
    if not it or it["user_id"] != cb.from_user.id:
        await cb.answer("Карта не найдена.", show_alert=True)
        return
    pr = get_unit_sell_price(it["rarity"])
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Да, продать за {pr} 💰", callback_data=f"c:qsok:{iid}:{flt}:{p_s}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"c:v:{iid}:{flt}:{p_s}"),
    ]])
    await render_view(cb, f"💵 Вы точно хотите продать <b>{esc(it['name'])}</b>{card_badges(it)} (Lvl.{it['level']}) за <b>+{pr} 💰</b>?", kb)
    await cb.answer()


@router.callback_query(F.data.startswith("c:qsok:"))
async def cb_c_qsell_ok(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    ok, msg, _ = await db.sell_inv_item(cb.from_user.id, int(iid_s))
    if ok:
        await db.add_quest_progress(cb.from_user.id, "sells", 1)
    await cb.answer(msg, show_alert=True)
    await render_inventory(cb, cb.from_user.id, flt if flt != "deck" else "all", int(p_s))


@router.callback_query(F.data.startswith("c:sgn:"))
async def cb_csgn(cb: CallbackQuery):
    _, _, iid, flt, p = cb.data.split(":")
    uid = cb.from_user.id
    role = await db.get_signer_role(uid)
    if not role:
        await cb.answer("Нет прав Сигнера!", show_alert=True)
        return
    u = await db.get_user(uid)
    who = f"@{u['username']}" if u and u.get("username") else (u["full_name"] if u else str(uid))
    await db.sign_inv_item(int(iid), role, who)
    pct = cfg_float("admin_sign_pct") if role == "admin" else cfg_float("partner_sign_pct")
    await cb.answer(f"✍️ Signed (+{fmt_pct(pct)}% ATK/HP)!", show_alert=True)
    await render_card_view(cb, uid, int(iid), flt, int(p))


@router.callback_query(F.data.startswith("c:sell:"))
async def cb_csell(cb: CallbackQuery):
    iid = int(cb.data.split(":")[2])
    it = await db.get_inv_item(iid)
    if not it or it["user_id"] != cb.from_user.id or it.get("market_id"):
        await cb.answer("Карта недоступна.", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💰 Выставить за Монеты", callback_data=f"plaza:sc:card:{iid}:coins"),
            InlineKeyboardButton(text="💎 Выставить за Gems", callback_data=f"plaza:sc:card:{iid}:gems"),
        ],
        [InlineKeyboardButton(text="🔙 Назад", callback_data=f"c:v:{iid}:all:0")],
    ])
    await render_view(cb, f"🏛 <b>ВЫСТАВЛЕНИЕ НА СТЕНД ТРЕЙД ПЛАЗЫ</b>\nКарта: <b>{esc(it['name'])}</b>{card_badges(it)} (Lvl.{it['level']})\n\nВыберите валюту продажи:", kb)
    await cb.answer()


@router.callback_query(F.data.startswith("plaza:sc:"))
async def cb_plaza_sell_cur(cb: CallbackQuery, state: FSMContext):
    """Общий обработчик выставления на Стенд для Карты или Ваучера Геймпасса."""
    _, _, item_type, item_id_s, cur = cb.data.split(":")
    item_id = int(item_id_s)
    cur_ico = "💎 Gems" if cur == "gems" else "💰 Монет"
    min_p = 5 if cur == "gems" else 50
    max_p = 500000 if cur == "gems" else 5000000
    comm = max(0, min(50, cfg_int("market_comm_pct")))

    await state.set_state(PlazaFSM.booth_price)
    await state.update_data(item_type=item_type, item_id=item_id, currency=cur)
    await cb.message.answer(
        f"🏷 Введите цену для стенда в <b>{cur_ico}</b> ({min_p}–{max_p:,}).\n"
        f"<i>После продажи вы получите <b>{100 - comm}%</b>.</i>"
    )
    await cb.answer()


@router.message(PlazaFSM.booth_price)
async def fsm_plaza_booth_price(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    item_type = d.get("item_type", "card")
    item_id = int(d.get("item_id", 0))
    cur = d.get("currency", "coins")
    cur_ico = "💎" if cur == "gems" else "💰"
    min_p = 5 if cur == "gems" else 50
    max_p = 500000 if cur == "gems" else 5000000
    comm = max(0, min(50, cfg_int("market_comm_pct")))

    try:
        pr = int((m.text or "").strip())
        if not (min_p <= pr <= max_p):
            raise ValueError
    except ValueError:
        await m.answer(f"❌ Введите число от {min_p} до {max_p:,}.")
        return

    uid = m.from_user.id
    if item_type == "card":
        it = await db.get_inv_item(item_id)
        if not it or it["user_id"] != uid or it.get("market_id"):
            await m.answer("❌ Карта уже недоступна.")
            return
        await db.create_plaza_card_booth(uid, item_id, cur, pr)
        await m.answer(
            f"✅ <b>{esc(it['name'])}</b> выставлена на Стенд Трейд Плазы за <b>{pr:,} {cur_ico}</b> "
            f"(получите <b>{int(pr * (100 - comm) / 100):,} {cur_ico}</b>)."
        )
    else:
        v = await db.get_voucher(item_id)
        if not v or v["user_id"] != uid or v.get("booth_id"):
            await m.answer("❌ Ваучер Геймпасса уже недоступен.")
            return
        gp_title = GAMEPASSES.get(v["pass_key"], (v["pass_key"],))[0]
        await db.create_plaza_pass_booth(uid, item_id, cur, pr)
        await m.answer(
            f"✅ Ваучер <b>{gp_title}</b> выставлен на Стенд Трейд Плазы за <b>{pr:,} {cur_ico}</b> "
            f"(получите <b>{int(pr * (100 - comm) / 100):,} {cur_ico}</b>)."
        )
# ==============================================================================
# 7. БОИ 4×4: АРЕНА, ШТАБЫ (CAMERAMAN HQ / SPEAKERMAN HQ) И THANKSGIVING EVENT
# ==============================================================================

def _play_zone_tabs(active_zone: str) -> List[InlineKeyboardButton]:
    """Верхняя панель переключения между обычной ареной и двумя штабами HQ."""
    return [
        InlineKeyboardButton(text="• 🚽 Арена •" if active_zone == "arena" else "🚽 Арена", callback_data="btl:hub"),
        InlineKeyboardButton(text="• 📷 Cam HQ •" if active_zone == "cam" else "📷 Cam HQ", callback_data="hq:hub:cam"),
        InlineKeyboardButton(text="• 🔊 Spk HQ •" if active_zone == "spk" else "🔊 Spk HQ", callback_data="hq:hub:spk"),
    ]


async def render_battle_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    has_2x_coins = await db.has_pass(uid, "double_coins")
    rank_idx, r_name, _, r_rew, r_inf = get_rank_info(u["trophies"])
    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if armed in PARASITES else 0.0
    p_label = f"{PARASITES[armed][0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Без паразита (+0%)"
    mod_inf = sum(v[3] for k, v in BATTLE_MODS.items() if u.get(k))
    l_mult, _, c_mult, _ = get_active_events()
    tot_bonus = r_inf + p_bonus + u["pity_bonus"] + mod_inf
    eff_inf_mult = l_mult * tb["infect"]

    sample_rar = sorted_rarities(reverse=False)
    sample_line = ""
    if sample_rar:
        low_r, high_r = sample_rar[0], sample_rar[-1]
        c_low = fmt_pct(calc_infect_chance(low_r["infect_chance"], tot_bonus, eff_inf_mult))
        c_high = fmt_pct(calc_infect_chance(high_r["infect_chance"], tot_bonus, eff_inf_mult))
        sample_line = f"📊 Infect шанс: {low_r['name']} <b>{c_low}%</b> | {high_r['name']} <b>{c_high}%</b>\n"

    enemy_cnt_hint = "1–2" if rank_idx == 0 else ("2" if rank_idx == 1 else ("2–3" if rank_idx == 2 else "4"))
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""
    tree_line = f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟡💰x{tb['coins']} | 🟠🦠x{tb['infect']} | 🔴⚡x{tb['speed']}{gp_c_tag}\n"
    text = (
        f"⚔️ <b>БИТВА ЗА SKIBIDI — ОБЫЧНАЯ АРЕНА (4×4)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🎖 Rank: <b>{r_name}</b> (🏆 {u['trophies']} | 💰 x{r_rew} | 🦠 +{r_inf}%)\n"
        f"👾 Врагов на ранге: <b>{enemy_cnt_hint} шт.</b> | 💎 Дроп гемов: <b>{fmt_pct(cfg_float('gem_drop_chance_pct'))}%</b> ({cfg_int('gem_drop_min')}–{cfg_int('gem_drop_max')}💎)\n"
        f"🦠 Паразит на бой: <b>{p_label}</b>\n"
        f"🎯 Пити: <b>+{u['pity_bonus']}%</b> | 🧬 Моды: <b>+{mod_inf}%</b>\n"
        f"{tree_line}{sample_line}"
        + (f"🎉 Бусты: 🍀x{l_mult} | 💰x{c_mult}\n" if (l_mult > 1 or c_mult > 1) else "")
        + "\n👇 Выберите сложность отряда (или переключитесь на <b>📷 Cam HQ / 🔊 Spk HQ</b>):"
    )
    rows: List[List[InlineKeyboardButton]] = [_play_zone_tabs("arena")]
    for k, (name, _, sc, _, ib) in DIFFICULTIES.items():
        rows.append([InlineKeyboardButton(text=f"{name} (💰x{sc} | 🦠+{ib}%)", callback_data=f"btl:go:{k}")])
    rows.append([
        InlineKeyboardButton(text="🦠 Выбрать паразита", callback_data="btl:par"),
        InlineKeyboardButton(text="🧬 Модификаторы", callback_data="btl:mods"),
    ])
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_hq_battle_hub(target: Message | CallbackQuery, uid: int, zone: str):
    """Экран штаба Cameraman HQ или Speakerman HQ с 5 сложностями и конкретной заражённой наградой."""
    if zone not in HQ_ZONES:
        await render_battle_hub(target, uid)
        return
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    has_2x_coins = await db.has_pass(uid, "double_coins")
    _, r_name, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_inf_mult = l_mult * tb["infect"]

    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if armed in PARASITES else 0.0
    p_label = f"{PARASITES[armed][0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Без паразита (+0%)"
    tot_bonus = r_inf + p_bonus + u["pity_bonus"]

    zone_title, _ = HQ_ZONES[zone]
    stages = await db.list_hq_stages(zone)
    all_hq_en = {e["id"]: e for e in await db.list_hq_enemies(zone=zone)}
    all_cards = {c["id"]: c for c in await db.list_cards()}
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""

    lines = [
        f"🏢 <b>{esc(zone_title.upper())} (4×4)</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🎖 Rank: <b>{r_name}</b> (🦠 +{r_inf}%) | 🎯 Пити: <b>+{u['pity_bonus']}%</b>",
        f"🦠 Паразит на бой: <b>{p_label}</b>",
        f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟡💰x{tb['coins']} | 🟠🦠x{tb['infect']} | 🔴⚡x{tb['speed']}{gp_c_tag}",
        "🚫 Модификаторы боя: <b>отключены</b> | 🧬 Метка <b>Infect</b> даёт бонус к захвату!\n",
    ]

    rows: List[List[InlineKeyboardButton]] = [_play_zone_tabs(zone)]
    for st in stages:
        dk = st["diff"]
        dlbl = HQ_DIFFS.get(dk, (dk, 0))[0]
        rew_card = all_cards.get(int(st["reward_card_id"]))
        rew_name = rew_card["name"] if rew_card else "Не выбрана"
        rew_ico = get_rarity(rew_card["rarity"])["emoji"] if rew_card else "❓"
        eff_ch = calc_infect_chance(float(st["infect_chance"]), tot_bonus, eff_inf_mult)
        en_names = [all_hq_en[eid]["name"] for eid in st["enemy_ids"] if eid in all_hq_en]
        en_preview = ", ".join(esc(x) for x in en_names[:3]) if en_names else "<i>не настроены</i>"

        lines.append(
            f"• <b>{dlbl}</b> (👾 {st['team_size']} шт. x{fmt_pct(st['stat_mult'])} | 💰{st['coins_min']}–{st['coins_max']} 💎{st['gems_min']}–{st['gems_max']})\n"
            f"   └ Враги: {en_preview}\n"
            f"   └ 🦠 Инфект: {rew_ico} <b>{esc(rew_name)}</b> — <b>{fmt_pct(eff_ch)}%</b>"
        )
        rows.append([
            InlineKeyboardButton(
                text=f"{dlbl} — {rew_name[:18]} ({fmt_pct(eff_ch)}%)",
                callback_data=f"hq:go:{zone}:{dk}",
            )
        ])

    rows.append([InlineKeyboardButton(text="🦠 Выбрать паразита", callback_data=f"hq:par:{zone}")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_tg_battle_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    has_2x_coins = await db.has_pass(uid, "double_coins")
    _, _, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_inf_mult = l_mult * tb["infect"]

    tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
    tg_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🍗 Turkey Legs"
    bal = await db.get_user_currency_bal(uid, tg_cur_id) if tg_cur_id else 0
    allow_inf = GAME_SETTINGS.get("tg_allow_infect", "1") == "1"

    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if armed in PARASITES else 0.0
    p_label = f"{PARASITES[armed][0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Без паразита (+0%)"
    tot_bonus = r_inf + p_bonus + u["pity_bonus"]
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""

    all_c = {c["id"]: c for c in await db.list_cards()}
    lines = [
        f"⚔️ <b>{esc(tg_name)} — БОИ</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🍗 Ваш баланс: <b>{bal} {esc(cur_name)}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b>",
        f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟠🦠x{tb['infect']} | 🔴⚡x{tb['speed']}{gp_c_tag}",
        "🚫 Модификаторы боя: <b>отключены</b>",
    ]
    if allow_inf:
        lines.append(f"🦠 Паразит на бой: <b>{p_label}</b> | 🎯 Пити: <b>+{u['pity_bonus']}%</b>")
    lines.append("")

    rows: List[List[InlineKeyboardButton]] = []
    for mk, mlabel in TG_MODES.items():
        e_ids = cfg_id_list(f"tg_enemies_{mk}")
        e_names = [all_c[i]["name"] for i in e_ids if i in all_c]
        r_min = cfg_int(f"tg_rew_{mk}_min")
        r_max = max(r_min, cfg_int(f"tg_rew_{mk}_max"))
        t_sz = cfg_int(f"tg_team_{mk}")
        mult = cfg_float(f"tg_mult_{mk}")
        e_preview = ", ".join(esc(x) for x in e_names[:4]) + ("..." if len(e_names) > 4 else "") if e_names else "<i>не настроены админом</i>"

        inf_cid = cfg_int(f"tg_inf_card_{mk}")
        inf_card = all_c.get(inf_cid) if inf_cid > 0 else None
        inf_line = ""
        if allow_inf and inf_card:
            base_ch = cfg_float(f"tg_inf_chance_{mk}")
            eff_ch = calc_infect_chance(base_ch, tot_bonus, eff_inf_mult)
            r_ico = get_rarity(inf_card["rarity"])["emoji"]
            inf_line = f"\n   └ 🦠 Инфект: {r_ico} <b>{esc(inf_card['name'])}</b> — <b>{fmt_pct(eff_ch)}%</b>"

        lines.append(f"• <b>{mlabel}</b> (👾 {t_sz} шт., x{fmt_pct(mult)} | 🍗 {r_min}–{r_max})\n   └ Враги: {e_preview}{inf_line}")
        rows.append([InlineKeyboardButton(text=f"{mlabel} — {r_min}–{r_max} 🍗", callback_data=f"tg:go:{mk}")])

    if allow_inf:
        rows.append([InlineKeyboardButton(text="🦠 Выбрать паразита", callback_data="tg:par")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(F.text == "⚔️ Играть")
async def menu_battle(m: Message, state: FSMContext, db_user: Dict[str, Any]):
    await state.clear()
    if is_user_in_event(db_user):
        await render_tg_battle_hub(m, m.from_user.id)
    else:
        await render_battle_hub(m, m.from_user.id)


@router.callback_query(F.data == "btl:hub")
async def cb_btl_hub(cb: CallbackQuery):
    await render_battle_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("hq:hub:"))
async def cb_hq_hub(cb: CallbackQuery):
    zone = cb.data.split(":")[2]
    await render_hq_battle_hub(cb, cb.from_user.id, zone)
    await cb.answer()


@router.callback_query(F.data == "tg:hub")
async def cb_tg_hub(cb: CallbackQuery):
    await render_tg_battle_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "btl:mods")
async def cb_btl_mods(cb: CallbackQuery):
    await render_mods(cb, cb.from_user.id, "btl:hub")
    await cb.answer()


@router.callback_query(F.data.in_({"btl:par", "tg:par"}) | F.data.startswith("hq:par:"))
async def cb_btl_par(cb: CallbackQuery):
    if cb.data == "tg:par":
        back_cb = "tg:hub"
        set_pref = "tg:setp:"
    elif cb.data.startswith("hq:par:"):
        zone = cb.data.split(":")[2]
        back_cb = f"hq:hub:{zone}"
        set_pref = f"hq:setp:{zone}:"
    else:
        back_cb = "btl:hub"
        set_pref = "btl:setp:"

    u = await db.get_user(cb.from_user.id)
    cur = u["armed_parasite"]
    rows = [[InlineKeyboardButton(text=("✅ " if cur == "none" else "") + "Без паразита (+0%)", callback_data=f"{set_pref}none")]]
    for k in ("common", "upgraded", "elite"):
        name, col, _, bon = get_parasite_info(k)
        cnt = u[col]
        rows.append([InlineKeyboardButton(text=f"{'✅ ' if cur == k else ''}{name} (+{fmt_pct(bon)}%) — {cnt} шт.", callback_data=f"{set_pref}{k}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=back_cb)])
    await render_view(cb, "🦠 <b>ВЫБОР ПАРАЗИТА НА БОЙ</b>\n1 паразит тратится в начале боя и усиливает шанс заражения.", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith(("btl:setp:", "tg:setp:", "hq:setp:")))
async def cb_btl_setp(cb: CallbackQuery):
    parts = cb.data.split(":")
    pref = parts[0]
    if pref == "hq":
        zone, pk = parts[2], parts[3]
    else:
        zone, pk = "", parts[2]

    u = await db.get_user(cb.from_user.id)
    if pk != "none" and u[PARASITES[pk][1]] <= 0:
        await cb.answer("У вас нет этого паразита! Купите во вкладке «📦 Крейты».", show_alert=True)
        return
    await db.update_user(cb.from_user.id, armed_parasite=pk)
    if pref == "tg":
        await render_tg_battle_hub(cb, cb.from_user.id)
    elif pref == "hq":
        await render_hq_battle_hub(cb, cb.from_user.id, zone)
    else:
        await render_battle_hub(cb, cb.from_user.id)
    await cb.answer("✅ Паразит выбран!")


@router.callback_query(F.data.startswith("btl:surr:"))
async def cb_btl_surr(cb: CallbackQuery):
    bid = cb.data.split(":")[2]
    st = ACTIVE_BATTLES.get(bid)
    if not st or st["uid"] != cb.from_user.id:
        await cb.answer("Бой завершён.")
        return
    st["surrendered"] = True
    await cb.answer("🏳️ Вы сдались!", show_alert=True)


def _cleanup_stale_user_battle(uid: int) -> None:
    now = time.monotonic()
    has_live = False
    for bid, st in list(ACTIVE_BATTLES.items()):
        if st.get("uid") == uid:
            if (now - st.get("started_at", now)) > 180.0:
                ACTIVE_BATTLES.pop(bid, None)
            else:
                has_live = True
    if not has_live:
        USERS_IN_BATTLE.discard(uid)


async def _try_reserve_battle_slot(cb: CallbackQuery) -> Optional[List[Dict[str, Any]]]:
    """Атомарная анти-мультибой защита при пропадании/восстановлении интернета."""
    uid = cb.from_user.id
    lock = get_user_battle_lock(uid)
    async with lock:
        _cleanup_stale_user_battle(uid)
        if uid in USERS_IN_BATTLE:
            await cb.answer("⚔️ Вы уже в бою! Завершите текущий бой.", show_alert=True)
            return None
        now_m = time.monotonic()
        if (now_m - USER_LAST_BATTLE_TS.get(uid, 0.0)) < 2.5:
            await cb.answer("⏳ Не спешите! Подождите пару секунд перед следующим боем.", show_alert=False)
            return None
        deck = await db.get_inventory(uid, only_equipped=True)
        if not deck:
            await cb.answer("Сначала наденьте карты в «🛡 Колода»!", show_alert=True)
            return None
        USERS_IN_BATTLE.add(uid)
        USER_LAST_BATTLE_TS[uid] = now_m
        return deck


async def _battle_sleep(st: Dict[str, Any], seconds: float) -> None:
    end_t = time.monotonic() + max(0.25, seconds)
    while time.monotonic() < end_t:
        if st.get("surrendered"):
            break
        await asyncio.sleep(min(0.25, max(0.05, end_t - time.monotonic())))


async def _deliver_battle_final(
    msg: Optional[Message],
    origin: Message,
    text: str,
    kb: InlineKeyboardMarkup,
    flood_until: float,
) -> None:
    wait_left = flood_until - time.monotonic()
    if wait_left > 0:
        await asyncio.sleep(min(wait_left, 35.0))
    for _ in range(2):
        try:
            if msg is not None:
                await asyncio.wait_for(msg.edit_text(text[:4096], reply_markup=kb), timeout=12.0)
                return
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(e.retry_after + 0.5, 35.0))
            continue
        except TelegramBadRequest as e:
            if "message is not modified" in str(e).lower():
                return
            break
        except Exception:
            break
    for _ in range(2):
        try:
            await asyncio.wait_for(origin.answer(text[:4096], reply_markup=kb), timeout=12.0)
            return
        except TelegramRetryAfter as e:
            await asyncio.sleep(min(e.retry_after + 0.5, 35.0))
        except Exception:
            return


@router.callback_query(F.data.startswith("btl:go:"))
async def cb_btl_go(cb: CallbackQuery):
    diff_key = cb.data.split(":")[2]
    if diff_key not in DIFFICULTIES:
        return
    if not await db.list_cards():
        await cb.answer("В базе пока нет ни одной карты!", show_alert=True)
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer("⚔️ Выходим на арену!")
    except Exception:
        pass
    asyncio.create_task(run_4v4_battle_task(cb.message, cb.from_user.id, diff_key, deck))


@router.callback_query(F.data.startswith("hq:go:"))
async def cb_hq_go(cb: CallbackQuery):
    _, _, zone, diff_key = cb.data.split(":")
    if zone not in HQ_ZONES or diff_key not in HQ_DIFFS:
        return
    stage = await db.get_hq_stage(zone, diff_key)
    if not stage:
        await cb.answer("Этап HQ не найден!", show_alert=True)
        return
    if not await db.list_hq_enemies(zone=zone):
        await cb.answer("Для этого штаба пока нет врагов!", show_alert=True)
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer(f"🏢 Штурмуем {HQ_ZONES[zone][0]}!")
    except Exception:
        pass
    asyncio.create_task(run_hq_battle_task(cb.message, cb.from_user.id, zone, diff_key, deck))


@router.callback_query(F.data.startswith("tg:go:"))
async def cb_tg_go(cb: CallbackQuery):
    if GAME_SETTINGS.get("tg_enabled", "1") != "1":
        await cb.answer("Ивент сейчас не активен!", show_alert=True)
        return
    mode_key = cb.data.split(":")[2]
    if mode_key not in TG_MODES:
        return
    if not cfg_id_list(f"tg_enemies_{mode_key}"):
        await cb.answer("Админ ещё не выбрал врагов для этой сложности ивента!", show_alert=True)
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer("🦃 Входим в ивентовый бой!")
    except Exception:
        pass
    asyncio.create_task(run_tg_battle_task(cb.message, cb.from_user.id, mode_key, deck))


async def run_4v4_battle_task(origin: Message, uid: int, diff_key: str, deck: List[Dict[str, Any]]) -> None:
    bid = uuid.uuid4().hex[:10]
    ACTIVE_BATTLES[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        rank_idx, r_name, _, r_rew_mult, r_inf_bonus = get_rank_info(u["trophies"])
        d_name, _, d_rew_scale, _, d_inf_bonus = DIFFICULTIES[diff_key]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]

        armed = u["armed_parasite"]
        p_bonus = 0.0
        p_used_label = ""
        if armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {PARASITES[armed][0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        mods = {k: u.get(k, 0) for k in BATTLE_MODS}
        mod_coin_d = sum(v[1] for k, v in BATTLE_MODS.items() if mods.get(k))
        mod_tr_d = sum(v[2] for k, v in BATTLE_MODS.items() if mods.get(k))
        mod_inf_b = sum(v[3] for k, v in BATTLE_MODS.items() if mods.get(k))
        total_inf_bonus = r_inf_bonus + d_inf_bonus + p_bonus + u["pity_bonus"] + mod_inf_b

        t1 = [build_player_unit(c, 1.3 if mods.get("mod_player_hp") else 1.0) for c in deck]
        t2 = await generate_enemy_team(rank_idx, diff_key)
        if not t2:
            await origin.answer("❌ В базе нет карт-врагов для боя!")
            return
        if mods.get("mod_enemy_hp"):
            for e in t2:
                e["hp"] = int(e["hp"] * 1.5)
                e["max_hp"] = e["hp"]
        if mods.get("mod_enemy_stats"):
            for e in t2:
                e["hp"] = int(e["hp"] * 1.25)
                e["max_hp"] = e["hp"]
                e["atk"] = int(e["atk"] * 1.25)

        logs: List[str] = []
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"Alliance {d_name}", logs)

        dmg_tracker: Dict[int, float] = {}
        infected_drops: List[Dict[str, Any]] = []
        crit_ch = 0.20 if mods.get("mod_player_crit") else 0.0
        delay = max(0.55, cfg_float("battle_delay_sec") / max(1.0, tb["speed"]))
        title = f"⚔️ {d_name}{p_used_label}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏳️ Сдаться", callback_data=f"btl:surr:{bid}")]])

        msg: Optional[Message] = None
        flood_until = 0.0
        init_text = render_battle_screen(title, u["full_name"], t1, d_name, t2, logs, 0, 0, slot1_actions=tb["slot1_actions"])
        for _ in range(2):
            try:
                msg = await asyncio.wait_for(origin.answer(init_text, reply_markup=kb), timeout=12.0)
                break
            except TelegramRetryAfter as e:
                flood_until = time.monotonic() + e.retry_after + 1.0
                await asyncio.sleep(min(e.retry_after + 0.5, 30.0))
            except Exception:
                break

        last_edit_ts = time.monotonic()
        edits_count = 0
        winner = 0
        st = ACTIVE_BATTLES[bid]
        await _battle_sleep(st, min(delay, 1.3))

        for rnd in range(1, 36):
            if st["surrendered"]:
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, crit_ch, True, tb["slot1_actions"])
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            if mods.get("mod_enemy_regen"):
                for e in t2:
                    if e["hp"] > 0 and e["hp"] < e["max_hp"]:
                        e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * 0.05)))
            perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, 0.0, True, 1)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break

            now_t = time.monotonic()
            min_edit_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_edit_gap:
                screen = render_battle_screen(title, u["full_name"], t1, d_name, t2, logs, rnd, len(infected_drops), slot1_actions=tb["slot1_actions"])
                try:
                    await asyncio.wait_for(msg.edit_text(screen, reply_markup=kb), timeout=10.0)
                    last_edit_ts = time.monotonic()
                    edits_count += 1
                except TelegramRetryAfter as e:
                    flood_until = time.monotonic() + e.retry_after + 1.0
                except Exception:
                    pass

            await _battle_sleep(st, delay)

        if winner == 0:
            r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
            r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
            winner = 1 if r1 >= r2 else 2

        xp_rate = cfg_float("xp_per_damage")
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)
        coin_mod_mult = max(0.2, 1.0 + mod_coin_d)
        tr_mod_mult = max(0.5, 1.0 + mod_tr_d)

        if winner == 1:
            coins_won = max(
                20,
                int(random.randint(35, 85) * r_rew_mult * d_rew_scale * coin_mod_mult * c_event_mult * tb["coins"] * gp_coins * cfg_float("battle_coins_mult")),
            )
            base_tr = random.randint(1, 2) if rank_idx >= 29 else max(5, 18 - int((rank_idx / 28) * 11))
            tr_won = max(1, int(base_tr * d_rew_scale * tr_mod_mult * cfg_float("battle_trophies_mult")))
            await db.add_coins(uid, coins_won)
            await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)

            gems_won = 0
            if (random.random() * 100.0) < cfg_float("gem_drop_chance_pct"):
                g_min = max(1, cfg_int("gem_drop_min"))
                g_max = max(g_min, cfg_int("gem_drop_max"))
                gems_won = max(1, int(round(random.randint(g_min, g_max) * d_rew_scale)))
                await db.add_gems(uid, gems_won)

            cur_drops: List[str] = []
            for cur in await db.list_currencies():
                if cur["drop_in_battles"] and (random.random() * 100.0) < (cur["drop_chance"] * l_mult):
                    amt = random.randint(max(1, cur["drop_min"]), max(cur["drop_min"], cur["drop_max"]))
                    await db.add_user_currency(uid, cur["id"], amt)
                    cur_drops.append(f"+{amt} {esc(cur['name'])}")

            inf_lines: List[str] = []
            for d in infected_drops:
                sh = roll_shiny()
                _, sn = await db.give_card(uid, d["card_id"], is_shiny=sh, is_infected=1)
                sn_s = f" <b>[#{sn:04d}]</b>" if sn else ""
                sh_s = " ✨<b>SHINY!</b>" if sh else ""
                inf_lines.append(f"🦠 <b>{esc(d['name'])}</b>{sn_s}{sh_s} ({fmt_pct(d['chance'])}%)")
            if infected_drops:
                await db.add_quest_progress(uid, "infects", len(infected_drops))

            p_step = cfg_int("pity_step")
            p_max = cfg_int("pity_max")
            new_pity = 0 if infected_drops else min(p_max, fresh_u["pity_bonus"] + p_step)
            await db.update_user(
                uid,
                wins=fresh_u["wins"] + 1,
                total_damage=round(fresh_u["total_damage"] + total_dmg, 1),
                infections_success=fresh_u["infections_success"] + len(infected_drops),
                pity_bonus=new_pity,
            )

            _, new_r_name, _, _, _ = get_rank_info(fresh_u["trophies"] + tr_won)
            rank_up = f"\n🎉 <b>НОВЫЙ РАНГ: {new_r_name}!</b>" if new_r_name != r_name else ""
            c_tags = []
            if tb["coins"] > 1:
                c_tags.append(f"🌳x{tb['coins']}")
            if gp_coins > 1:
                c_tags.append("🎫2x")
            c_tag_s = f" ({' '.join(c_tags)})" if c_tags else ""
            res_lines = [
                f"🏆 <b>ПОБЕДА SKIBIDI!</b> ({d_name})",
                "━━━━━━━━━━━━━━━━━━",
                f"💰 Монеты: <b>+{coins_won:,}</b>{c_tag_s}",
                f"🏆 Кубки: <b>+{tr_won}</b> (Всего: {fresh_u['trophies'] + tr_won}){rank_up}",
                f"💥 Урон: <b>{int(total_dmg)}</b> (+{round(total_dmg * xp_rate, 1)} XP картам)",
            ]
            if gems_won > 0:
                res_lines.append(f"💎 Дроп Gems: <b>+{gems_won}</b>")
            if cur_drops:
                res_lines.append("🪙 Дроп валют: <b>" + ", ".join(cur_drops) + "</b>")
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_lines:
                res_lines.append("\n🦠💥 <b>ЗАРАЖЁННЫЕ ТРОФЕИ:</b>\n" + "\n".join(inf_lines))
            else:
                res_lines.append(f"\n🎯 Пити заражения: <b>+{new_pity}%</b>")
        else:
            tr_lost = random.randint(25, 45) if rank_idx >= 29 else 4
            await db.add_trophies(uid, -tr_lost)
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            res_lines = [
                f"💀 <b>ПОРАЖЕНИЕ ({d_name})</b>",
                "━━━━━━━━━━━━━━━━━━",
                f"🏆 Потеряно кубков: <b>-{tr_lost}</b>",
                f"💥 Урон: <b>{int(total_dmg)}</b> (карты получили опыт!)",
            ]
            if infected_drops:
                res_lines.append("<i>⚠️ Заражённые в бою враги сбежали, т.к. отряд проиграл.</i>")

        fin_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⚔️ Ещё бой", callback_data=f"btl:go:{diff_key}"), InlineKeyboardButton(text="🔙 В меню боя", callback_data="btl:hub")]])
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("Battle error: %s", exc)
    finally:
        ACTIVE_BATTLES.pop(bid, None)
        USERS_IN_BATTLE.discard(uid)


async def run_hq_battle_task(origin: Message, uid: int, zone: str, diff_key: str, deck: List[Dict[str, Any]]) -> None:
    """Быстрая 4×4 катка в Cameraman HQ или Speakerman HQ с поддержкой Double Coins x2."""
    bid = uuid.uuid4().hex[:10]
    ACTIVE_BATTLES[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, r_name, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        stage = await db.get_hq_stage(zone, diff_key)
        if not stage:
            await origin.answer("❌ Этап HQ не найден!")
            return

        zone_title, side_label = HQ_ZONES[zone]
        d_label = HQ_DIFFS[diff_key][0]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]

        armed = u["armed_parasite"]
        p_bonus = 0.0
        p_used_label = ""
        if armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {PARASITES[armed][0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        t1 = [build_player_unit(c, 1.0) for c in deck]
        t2 = await generate_hq_enemy_team(stage)
        if not t2:
            await origin.answer("❌ В этом штабе не настроены враги!")
            return

        logs: List[str] = []
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"{side_label} {d_label}", logs)

        dmg_tracker: Dict[int, float] = {}
        dummy_drops: List[Dict[str, Any]] = []
        delay = max(0.55, cfg_float("battle_delay_sec") / max(1.0, tb["speed"]))
        title = f"{zone_title} ({d_label}){p_used_label}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏳️ Сдаться", callback_data=f"btl:surr:{bid}")]])

        msg: Optional[Message] = None
        flood_until = 0.0
        init_text = render_battle_screen(title, u["full_name"], t1, d_label, t2, logs, 0, 0, enemy_side_label=side_label, slot1_actions=tb["slot1_actions"])
        for _ in range(2):
            try:
                msg = await asyncio.wait_for(origin.answer(init_text, reply_markup=kb), timeout=12.0)
                break
            except TelegramRetryAfter as e:
                flood_until = time.monotonic() + e.retry_after + 1.0
                await asyncio.sleep(min(e.retry_after + 0.5, 30.0))
            except Exception:
                break

        last_edit_ts = time.monotonic()
        edits_count = 0
        winner = 0
        st = ACTIVE_BATTLES[bid]
        await _battle_sleep(st, min(delay, 1.3))

        for rnd in range(1, 36):
            if st["surrendered"]:
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            perform_combat_turn(t1, t2, True, logs, dmg_tracker, dummy_drops, 0.0, 1.0, 0.0, False, tb["slot1_actions"])
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t2, t1, False, logs, dmg_tracker, dummy_drops, 0.0, 1.0, 0.0, False, 1)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break

            now_t = time.monotonic()
            min_edit_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_edit_gap:
                screen = render_battle_screen(title, u["full_name"], t1, d_label, t2, logs, rnd, 0, enemy_side_label=side_label, slot1_actions=tb["slot1_actions"])
                try:
                    await asyncio.wait_for(msg.edit_text(screen, reply_markup=kb), timeout=10.0)
                    last_edit_ts = time.monotonic()
                    edits_count += 1
                except TelegramRetryAfter as e:
                    flood_until = time.monotonic() + e.retry_after + 1.0
                except Exception:
                    pass

            await _battle_sleep(st, delay)

        if winner == 0:
            r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
            r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
            winner = 1 if r1 >= r2 else 2

        xp_rate = cfg_float("xp_per_damage")
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)

        if winner == 1:
            c_min = max(1, int(stage["coins_min"]))
            c_max = max(c_min, int(stage["coins_max"]))
            coins_won = max(10, int(round(random.randint(c_min, c_max) * c_event_mult * tb["coins"] * gp_coins * cfg_float("battle_coins_mult"))))

            g_min = max(0, int(stage["gems_min"]))
            g_max = max(g_min, int(stage["gems_max"]))
            gems_won = random.randint(g_min, g_max) if g_max > 0 else 0

            tr_won = max(0, int(round(int(stage["trophies_win"]) * cfg_float("battle_trophies_mult"))))

            await db.add_coins(uid, coins_won)
            if gems_won > 0:
                await db.add_gems(uid, gems_won)
            if tr_won > 0:
                await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)

            rew_cid = int(stage.get("reward_card_id") or 0)
            rew_card = await db.get_card(rew_cid) if rew_cid > 0 else None
            inf_success = False
            inf_block = ""
            if rew_card:
                has_mark = any(e.get("infect_mark") for e in t2)
                mark_b = cfg_float("infect_mark_bonus") if has_mark else 0.0
                tot_bonus = r_inf_bonus + p_bonus + fresh_u["pity_bonus"] + mark_b
                eff_ch = calc_infect_chance(float(stage["infect_chance"]), tot_bonus, eff_inf_mult)

                if (random.random() * 100.0) < eff_ch:
                    inf_success = True
                    sh = roll_shiny()
                    _, sn = await db.give_card(uid, rew_card["id"], is_shiny=sh, is_infected=1)
                    await db.add_quest_progress(uid, "infects", 1)
                    r_ico = get_rarity(rew_card["rarity"])["emoji"]
                    sn_s = f" <b>[#{sn:04d}]</b>" if sn else ""
                    sh_s = " ✨<b>SHINY!</b>" if sh else ""
                    inf_block = (
                        f"\n🦠💥 <b>УСПЕШНОЕ ЗАРАЖЕНИЕ АГЕНТА!</b>\n"
                        f"• {r_ico} <b>{esc(rew_card['name'])}</b>{sn_s}{sh_s} (шанс {fmt_pct(eff_ch)}%)"
                    )
                else:
                    inf_block = (
                        f"\n🦠 Заражение <b>{esc(rew_card['name'])}</b> не сработало "
                        f"(шанс {fmt_pct(eff_ch)}%" + (" с 🧬 меткой" if has_mark else "") + ")"
                    )

            p_step = cfg_int("pity_step")
            p_max = cfg_int("pity_max")
            new_pity = 0 if inf_success else min(p_max, fresh_u["pity_bonus"] + p_step)
            await db.update_user(
                uid,
                wins=fresh_u["wins"] + 1,
                total_damage=round(fresh_u["total_damage"] + total_dmg, 1),
                infections_success=fresh_u["infections_success"] + (1 if inf_success else 0),
                pity_bonus=new_pity,
            )

            _, new_r_name, _, _, _ = get_rank_info(fresh_u["trophies"] + tr_won)
            rank_up = f"\n🎉 <b>НОВЫЙ РАНГ: {new_r_name}!</b>" if new_r_name != r_name else ""
            c_tags = []
            if tb["coins"] > 1:
                c_tags.append(f"🌳x{tb['coins']}")
            if gp_coins > 1:
                c_tags.append("🎫2x")
            c_tag_s = f" ({' '.join(c_tags)})" if c_tags else ""
            res_lines = [
                f"🏆 <b>ПОБЕДА В {esc(zone_title.upper())}!</b> ({d_label})",
                "━━━━━━━━━━━━━━━━━━",
                f"💰 Монеты: <b>+{coins_won:,}</b>{c_tag_s}",
                f"💎 Gems: <b>+{gems_won}</b>" if gems_won > 0 else "",
                f"🏆 Кубки: <b>+{tr_won}</b> (Всего: {fresh_u['trophies'] + tr_won}){rank_up}" if tr_won > 0 else "",
                f"💥 Урон: <b>{int(total_dmg)}</b> (+{round(total_dmg * xp_rate, 1)} XP картам)",
            ]
            res_lines = [x for x in res_lines if x]
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_block:
                res_lines.append(inf_block)
            if not inf_success:
                res_lines.append(f"🎯 Пити заражения: <b>+{new_pity}%</b>")
        else:
            tr_lost = max(0, int(stage["trophies_lose"]))
            if tr_lost > 0:
                await db.add_trophies(uid, -tr_lost)
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            res_lines = [
                f"💀 <b>ПОРАЖЕНИЕ В {esc(zone_title.upper())} ({d_label})</b>",
                "━━━━━━━━━━━━━━━━━━",
                f"🏆 Потеряно кубков: <b>-{tr_lost}</b>" if tr_lost > 0 else "🛡 Кубки не сняты.",
                f"💥 Урон: <b>{int(total_dmg)}</b> (карты получили опыт!)",
            ]

        fin_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="⚔️ Ещё штурм", callback_data=f"hq:go:{zone}:{diff_key}"),
            InlineKeyboardButton(text=f"🔙 В {zone_title}", callback_data=f"hq:hub:{zone}"),
        ]])
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("HQ battle error: %s", exc)
    finally:
        ACTIVE_BATTLES.pop(bid, None)
        USERS_IN_BATTLE.discard(uid)


async def run_tg_battle_task(origin: Message, uid: int, mode_key: str, deck: List[Dict[str, Any]]) -> None:
    """Бой в Thanksgiving Event с инфект-наградами и бонусом монет от Double Coins."""
    bid = uuid.uuid4().hex[:10]
    ACTIVE_BATTLES[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, _, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        m_name = TG_MODES[mode_key]
        tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
        allow_inf = GAME_SETTINGS.get("tg_allow_infect", "1") == "1"
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]

        tg_rew_cid = cfg_int(f"tg_inf_card_{mode_key}")
        use_stage_reward = bool(allow_inf and tg_rew_cid > 0)

        armed = u["armed_parasite"]
        p_bonus = 0.0
        p_used_label = ""
        if allow_inf and armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {PARASITES[armed][0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        mode_inf_bonus = {"easy": 0, "med": 5, "hard": 12}.get(mode_key, 0)
        total_inf_bonus = r_inf_bonus + mode_inf_bonus + p_bonus + u["pity_bonus"]

        t1 = [build_player_unit(c, 1.0) for c in deck]
        t2 = await generate_tg_enemy_team(mode_key)
        if not t2:
            await origin.answer("❌ Для этой сложности Thanksgiving Event не выбраны враги!")
            return

        logs: List[str] = []
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"Event {m_name}", logs)

        dmg_tracker: Dict[int, float] = {}
        infected_drops: List[Dict[str, Any]] = []
        delay = max(0.55, cfg_float("battle_delay_sec") / max(1.0, tb["speed"]))
        title = f"🦃 {m_name}{p_used_label}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏳️ Сдаться", callback_data=f"btl:surr:{bid}")]])

        msg: Optional[Message] = None
        flood_until = 0.0
        init_text = render_battle_screen(title, u["full_name"], t1, m_name, t2, logs, 0, 0, enemy_side_label="Event", slot1_actions=tb["slot1_actions"])
        for _ in range(2):
            try:
                msg = await asyncio.wait_for(origin.answer(init_text, reply_markup=kb), timeout=12.0)
                break
            except TelegramRetryAfter as e:
                flood_until = time.monotonic() + e.retry_after + 1.0
                await asyncio.sleep(min(e.retry_after + 0.5, 30.0))
            except Exception:
                break

        last_edit_ts = time.monotonic()
        edits_count = 0
        winner = 0
        st = ACTIVE_BATTLES[bid]
        await _battle_sleep(st, min(delay, 1.3))

        per_kill_inf = allow_inf and (not use_stage_reward)
        for rnd in range(1, 36):
            if st["surrendered"]:
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, 0.0, per_kill_inf, tb["slot1_actions"])
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, 0.0, per_kill_inf, 1)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break

            now_t = time.monotonic()
            min_edit_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_edit_gap:
                screen = render_battle_screen(title, u["full_name"], t1, m_name, t2, logs, rnd, len(infected_drops), enemy_side_label="Event", slot1_actions=tb["slot1_actions"])
                try:
                    await asyncio.wait_for(msg.edit_text(screen, reply_markup=kb), timeout=10.0)
                    last_edit_ts = time.monotonic()
                    edits_count += 1
                except TelegramRetryAfter as e:
                    flood_until = time.monotonic() + e.retry_after + 1.0
                except Exception:
                    pass

            await _battle_sleep(st, delay)

        if winner == 0:
            r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
            r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
            winner = 1 if r1 >= r2 else 2

        xp_rate = cfg_float("xp_per_damage")
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)
        tg_cur_id = cfg_int("tg_currency_id")
        cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
        cur_name = cur_obj["name"] if cur_obj else "🍗 Turkey Legs"

        if winner == 1:
            r_min = max(1, cfg_int(f"tg_rew_{mode_key}_min"))
            r_max = max(r_min, cfg_int(f"tg_rew_{mode_key}_max"))
            legs_won = random.randint(r_min, r_max)
            if tg_cur_id > 0:
                await db.add_user_currency(uid, tg_cur_id, legs_won)
            new_bal = await db.get_user_currency_bal(uid, tg_cur_id) if tg_cur_id > 0 else 0

            # Небольшие монеты за победу в ивенте (усиливаются Double Coins x2)
            base_c = {"easy": 35, "med": 70, "hard": 130}.get(mode_key, 40)
            coins_won = int(round(base_c * c_event_mult * tb["coins"] * gp_coins * cfg_float("battle_coins_mult")))
            await db.add_coins(uid, coins_won)
            await db.add_quest_progress(uid, "wins", 1)

            gems_won = 0
            if (random.random() * 100.0) < cfg_float("gem_drop_chance_pct"):
                g_min = max(1, cfg_int("gem_drop_min"))
                g_max = max(g_min, cfg_int("gem_drop_max"))
                gems_won = random.randint(g_min, g_max)
                await db.add_gems(uid, gems_won)

            inf_lines: List[str] = []
            inf_miss_line = ""
            got_inf_cnt = 0

            if use_stage_reward:
                rew_card = await db.get_card(tg_rew_cid)
                if rew_card:
                    has_mark = any(e.get("infect_mark") for e in t2)
                    mark_b = cfg_float("infect_mark_bonus") if has_mark else 0.0
                    base_ch = cfg_float(f"tg_inf_chance_{mode_key}")
                    eff_ch = calc_infect_chance(base_ch, r_inf_bonus + p_bonus + fresh_u["pity_bonus"] + mark_b, eff_inf_mult)
                    if (random.random() * 100.0) < eff_ch:
                        sh = roll_shiny()
                        _, sn = await db.give_card(uid, rew_card["id"], is_shiny=sh, is_infected=1)
                        sn_s = f" <b>[#{sn:04d}]</b>" if sn else ""
                        sh_s = " ✨<b>SHINY!</b>" if sh else ""
                        inf_lines.append(f"🦠 <b>{esc(rew_card['name'])}</b>{sn_s}{sh_s} ({fmt_pct(eff_ch)}%)")
                        got_inf_cnt = 1
                    else:
                        inf_miss_line = f"\n🦠 Заражение <b>{esc(rew_card['name'])}</b> не сработало (шанс {fmt_pct(eff_ch)}%)"
            else:
                for d in infected_drops:
                    sh = roll_shiny()
                    _, sn = await db.give_card(uid, d["card_id"], is_shiny=sh, is_infected=1)
                    sn_s = f" <b>[#{sn:04d}]</b>" if sn else ""
                    sh_s = " ✨<b>SHINY!</b>" if sh else ""
                    inf_lines.append(f"🦠 <b>{esc(d['name'])}</b>{sn_s}{sh_s} ({fmt_pct(d['chance'])}%)")
                got_inf_cnt = len(infected_drops)

            if got_inf_cnt > 0:
                await db.add_quest_progress(uid, "infects", got_inf_cnt)

            p_step = cfg_int("pity_step")
            p_max = cfg_int("pity_max")
            new_pity = 0 if got_inf_cnt > 0 else min(p_max, fresh_u["pity_bonus"] + p_step)

            await db.update_user(
                uid,
                wins=fresh_u["wins"] + 1,
                total_damage=round(fresh_u["total_damage"] + total_dmg, 1),
                infections_success=fresh_u["infections_success"] + got_inf_cnt,
                pity_bonus=new_pity,
            )

            res_lines = [
                f"🦃🏆 <b>ПОБЕДА В {esc(tg_name.upper())}!</b> ({m_name})",
                "━━━━━━━━━━━━━━━━━━",
                f"🍗 Награда: <b>+{legs_won} {esc(cur_name)}</b> (Всего: <b>{new_bal}</b>)",
                f"💰 Монеты: <b>+{coins_won:,}</b>" + (" (🎫2x)" if gp_coins > 1 else ""),
                f"💥 Урон: <b>{int(total_dmg)}</b> (+{round(total_dmg * xp_rate, 1)} XP картам)",
            ]
            if gems_won > 0:
                res_lines.append(f"💎 Дроп Gems: <b>+{gems_won}</b>")
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_lines:
                res_lines.append("\n🦠💥 <b>ЗАРАЖЁННЫЕ ТРОФЕИ:</b>\n" + "\n".join(inf_lines))
            elif inf_miss_line:
                res_lines.append(inf_miss_line + f"\n🎯 Пити заражения: <b>+{new_pity}%</b>")
        else:
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            res_lines = [
                f"💀 <b>ПОРАЖЕНИЕ В ИВЕНТЕ ({m_name})</b>",
                "━━━━━━━━━━━━━━━━━━",
                "🛡 Кубки в ивенте не снимаются!",
                f"💥 Урон: <b>{int(total_dmg)}</b> (карты получили опыт!)",
            ]
            if infected_drops:
                res_lines.append("<i>⚠️ Заражённые в бою враги сбежали, т.к. отряд проиграл.</i>")

        fin_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⚔️ Ещё бой", callback_data=f"tg:go:{mode_key}"), InlineKeyboardButton(text="🔙 К ивент-боям", callback_data="tg:hub")]])
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("Event battle error: %s", exc)
    finally:
        ACTIVE_BATTLES.pop(bid, None)
        USERS_IN_BATTLE.discard(uid)


# ==============================================================================
# 8. КРЕЙТЫ (⚡ OPEN25, 🍀 DOUBLE LUCKY x2, 💵 АВТОПРОДАЖА С ЗАЩИТОЙ ✨ SHINY) И ЛАБА
# ==============================================================================

async def render_event_crate_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    has_open25 = await db.has_pass(uid, "open25")
    gp_lucky = 2.0 if has_lucky2 else 1.0

    tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
    tg_cid = cfg_int("tg_crate_id")
    tg_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🍗 Turkey Legs"
    cur_bal = await db.get_user_currency_bal(uid, tg_cur_id)
    l_mult, l_sec, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky)

    cr = await db.get_crate(tg_cid) if tg_cid > 0 else None
    if not cr or not cr["active"]:
        await render_view(
            target,
            f"📦 <b>{esc(tg_name)} — ИВЕНТОВЫЙ КРЕЙТ</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"Баланс: <b>{cur_bal} {esc(cur_name)}</b>\n\n"
            f"<i>Ивентовый крейт ещё не выбран или выключен администратором.</i>",
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔄 Обновить", callback_data="lab:home")]]),
        )
        return

    cr_cur = await db.get_currency(cr["currency_id"]) if cr["currency_id"] else None
    cr_cur_name = cr_cur["name"] if cr_cur else "💰 Монет"
    bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    base_probs = {co["id"]: p for co, p in calc_crate_probs(cr["cards"], all_c, 1.0)}
    as_ids = get_user_crate_autosell(u, cr["id"])

    lines = [
        f"🦃📦 <b>{esc(cr['name'])}</b>",
        f"<i>{esc(cr['description'])}</i>" if cr["description"] else "",
        f"💵 Цена: <b>{cr['price']} {esc(cr_cur_name)}</b> | Ваш баланс: <b>{bal:,}</b>",
        f"✨ Шанс Shiny: <b>{fmt_pct(cfg_float('shiny_chance_pct'))}%</b> <i>(Luck не влияет, ✨ Shiny не продаются!)</i>",
    ]
    if eff_luck > 1.0:
        src_parts = []
        if l_mult > 1.0:
            src_parts.append(f"ивент x{l_mult} ({l_sec // 60}м)")
        if tb["luck"] > 1.0:
            src_parts.append(f"дерево x{tb['luck']}")
        if has_lucky2:
            src_parts.append("🎫 Double Lucky x2")
        lines.append(f"🍀 <b>Общий Luck: x{eff_luck}</b> ({' + '.join(src_parts)})")
    if as_ids:
        lines.append(f"💵 <b>Автопродажа включена</b> для <b>{len(as_ids)}</b> юнит. <i>(✨ Shiny сохраняются)</i>")
    lines.extend(["━━━━━━━━━━━━━━━━━━", "🎲 <b>Шансы выпадения:</b>"])

    if not probs:
        lines.append("<i>Крейт пуст.</i>")
    else:
        for co, p in sorted(probs, key=lambda x: x[1], reverse=True):
            r_ico = get_rarity(co["rarity"])["emoji"]
            bp = base_probs.get(co["id"], p)
            diff_tag = f" <i>(было {fmt_pct(bp)}%)</i>" if (eff_luck > 1.0 and abs(p - bp) > 1e-6) else ""
            as_tag = " 💵" if co["id"] in as_ids else ""
            lines.append(f"• {r_ico} <b>{esc(co['name'])}</b>{as_tag} — <b>{fmt_pct(p)}%</b>{diff_tag}")

    rows = [
        [
            InlineKeyboardButton(text=f"Открыть x1 ({cr['price']})", callback_data=f"cr:o:{cr['id']}:1"),
            InlineKeyboardButton(text=f"x5 ({cr['price'] * 5})", callback_data=f"cr:o:{cr['id']}:5"),
            InlineKeyboardButton(text=f"x10 ({cr['price'] * 10})", callback_data=f"cr:o:{cr['id']}:10"),
        ],
    ]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({cr['price'] * 25:,})", callback_data=f"cr:o:{cr['id']}:25")])
    rows.append([
        InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cr['id']}"),
        InlineKeyboardButton(text="🔄 Обновить", callback_data="lab:home"),
    ])
    await render_view(target, "\n".join(x for x in lines if x != ""), InlineKeyboardMarkup(inline_keyboard=rows), photo=cr.get("photo_id") or None)


async def render_lab(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    if u and u.get("in_event_mode") and GAME_SETTINGS.get("tg_enabled", "1") == "1":
        await render_event_crate_hub(target, uid)
        return

    tb = get_user_tree_bonuses(u)
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    gp_lucky = 2.0 if has_lucky2 else 1.0
    all_crates = await db.list_crates(active_only=True)
    tg_enabled = GAME_SETTINGS.get("tg_enabled", "1") == "1"
    tg_cid = cfg_int("tg_crate_id")
    crates = [cr for cr in all_crates if not (tg_enabled and tg_cid > 0 and cr["id"] == tg_cid)]
    curs = {c["id"]: c["name"] for c in await db.list_currencies()}
    u_curs = await db.get_user_currencies(uid)
    l_mult, _, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky)

    cp, cb_ = cfg_int("p_common_price"), cfg_float("p_common_bonus")
    up, ub = cfg_int("p_upgraded_price"), cfg_float("p_upgraded_bonus")
    ep, eb = cfg_int("p_elite_price"), cfg_float("p_elite_bonus")

    extra_bal = " | ".join(f"{esc(c['name'])}: <b>{c['amount']}</b>" for c in u_curs)
    ev_hint = "\n🦃 <i>Ивентовый крейт доступен во вкладке «🦃 Ивент → 📦 Крейты»!</i>" if (tg_enabled and tg_cid > 0) else ""
    text = (
        f"📦 <b>КРЕЙТЫ И ЛАБОРАТОРИЯ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b>" + (f"\n🪙 {extra_bal}" if extra_bal else "") + "\n"
        f"🦠 Паразиты: Обыч. <b>{u['p_common']}</b> | Улучш. <b>{u['p_upgraded']}</b> | Элит. <b>{u['p_elite']}</b>\n\n"
        f"🧪 <b>Паразиты (нажмите, чтобы купить x1 / x5 / x10 / МАКС):</b>\n"
        f"• 🦠 Обычный: <b>+{fmt_pct(cb_)}%</b> ({cp}💰)\n"
        f"• ☣️ Улучшенный: <b>+{fmt_pct(ub)}%</b> ({up}💰)\n"
        f"• 💎 Элитный: <b>+{fmt_pct(eb)}%</b> ({ep}💰)\n\n"
        f"📦 <b>Крейты</b> (✨ Shiny: {fmt_pct(cfg_float('shiny_chance_pct'))}%):"
        + (f"\n🍀 <b>Ваш Luck в крейтах: x{eff_luck}</b>" + (" (вкл. 🎫 Double Lucky x2!)" if has_lucky2 else "") if eff_luck > 1.0 else "")
        + ev_hint
    )
    if not crates:
        text += "\n<i>Крейтов пока нет. Админ может создать их в Админ-панели.</i>"

    rows = [
        [
            InlineKeyboardButton(text=f"🦠 Обыч. ({cp}💰)", callback_data="lab:pview:common"),
            InlineKeyboardButton(text=f"☣️ Улучш. ({up}💰)", callback_data="lab:pview:upgraded"),
        ],
        [InlineKeyboardButton(text=f"💎 Элитный паразит ({ep}💰)", callback_data="lab:pview:elite")],
        [
            InlineKeyboardButton(text="⚗️ 3🦠➔1☣️", callback_data="lab:cr:upgraded:1"),
            InlineKeyboardButton(text="МАКС 🦠➔☣️", callback_data="lab:cr:upgraded:max"),
        ],
        [
            InlineKeyboardButton(text="⚗️ 3☣️➔1💎", callback_data="lab:cr:elite:1"),
            InlineKeyboardButton(text="МАКС ☣️➔💎", callback_data="lab:cr:elite:max"),
        ],
    ]
    for cr in crates:
        cname = "💰" if cr["currency_id"] == 0 else ("💎" if cr["currency_id"] == -1 else curs.get(cr["currency_id"], "💰"))
        rows.append([InlineKeyboardButton(text=f"📦 {cr['name']} — {cr['price']} {cname}", callback_data=f"cr:i:{cr['id']}")])
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_parasite_buy_menu(target: Message | CallbackQuery, uid: int, p_key: str):
    u = await db.get_user(uid)
    name, col, price, bon = get_parasite_info(p_key)
    owned = u[col]
    max_can = u["coins"] // price if price > 0 else 0

    text = (
        f"🧪 <b>ПОКУПКА: {name}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Ваш баланс: <b>{u['coins']:,} монет</b>\n"
        f"🎒 В наличии: <b>{owned} шт.</b>\n"
        f"🦠 Бонус к шансу заражения: <b>+{fmt_pct(bon)}%</b> от базового шанса\n"
        f"💵 Цена за 1 шт.: <b>{price} 💰</b>\n\n"
        f"👇 Выберите, сколько паразитов купить:"
    )
    rows = [
        [
            InlineKeyboardButton(text=f"x1 ({price}💰)", callback_data=f"lab:b:{p_key}:1"),
            InlineKeyboardButton(text=f"x3 ({price * 3}💰)", callback_data=f"lab:b:{p_key}:3"),
            InlineKeyboardButton(text=f"x5 ({price * 5}💰)", callback_data=f"lab:b:{p_key}:5"),
        ],
        [
            InlineKeyboardButton(text=f"x10 ({price * 10}💰)", callback_data=f"lab:b:{p_key}:10"),
            InlineKeyboardButton(text=f"x25 ({price * 25}💰)", callback_data=f"lab:b:{p_key}:25"),
        ],
    ]
    if max_can > 0:
        rows.append([InlineKeyboardButton(text=f"🔥 Купить МАКС ({max_can} шт. за {max_can * price:,}💰)", callback_data=f"lab:b:{p_key}:max")])
    rows.append([InlineKeyboardButton(text="🔙 В Лабораторию", callback_data="lab:home")])
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_crate_info_view(target: Message | CallbackQuery, uid: int, cid: int):
    cr = await db.get_crate(cid)
    if not cr or not cr["active"]:
        await render_lab(target, uid)
        return
    u = await db.get_user(uid)
    if u and u.get("in_event_mode") and cid == cfg_int("tg_crate_id") and GAME_SETTINGS.get("tg_enabled", "1") == "1":
        await render_event_crate_hub(target, uid)
        return

    tb = get_user_tree_bonuses(u)
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    has_open25 = await db.has_pass(uid, "open25")
    gp_lucky = 2.0 if has_lucky2 else 1.0

    cur_obj = await db.get_currency(cr["currency_id"]) if cr["currency_id"] else None
    cur_name = cur_obj["name"] if cur_obj else "💰 Монет"
    bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, l_sec, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky)
    as_ids = get_user_crate_autosell(u, cid)

    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    base_probs = {co["id"]: p for co, p in calc_crate_probs(cr["cards"], all_c, 1.0)}

    lines = [
        f"📦 <b>{esc(cr['name'])}</b>",
        f"<i>{esc(cr['description'])}</i>" if cr["description"] else "",
        f"💵 Цена: <b>{cr['price']} {esc(cur_name)}</b> | Ваш баланс: <b>{bal:,}</b>",
        f"✨ Шанс Shiny: <b>{fmt_pct(cfg_float('shiny_chance_pct'))}%</b> <i>(Luck не влияет)</i>",
    ]
    if eff_luck > 1.0:
        src_parts = []
        if l_mult > 1.0:
            src_parts.append(f"ивент x{l_mult} ({l_sec // 60}м)")
        if tb["luck"] > 1.0:
            src_parts.append(f"дерево x{tb['luck']}")
        if has_lucky2:
            src_parts.append("🎫 Double Lucky x2")
        lines.append(f"🍀 <b>Общий Luck: x{eff_luck}</b> ({' + '.join(src_parts)})")
    if as_ids:
        lines.append(f"💵 <b>Автопродажа включена</b> для <b>{len(as_ids)}</b> юнит. <i>(✨ Shiny всегда сохраняются!)</i>")
    lines.extend(["━━━━━━━━━━━━━━━━━━", "🎲 <b>Шансы выпадения:</b>"])

    for co, p in sorted(probs, key=lambda x: x[1], reverse=True):
        r_ico = get_rarity(co["rarity"])["emoji"]
        bp = base_probs.get(co["id"], p)
        diff_tag = f" <i>(было {fmt_pct(bp)}%)</i>" if (eff_luck > 1.0 and abs(p - bp) > 1e-6) else ""
        as_tag = " 💵" if co["id"] in as_ids else ""
        lines.append(f"• {r_ico} <b>{esc(co['name'])}</b>{as_tag} — <b>{fmt_pct(p)}%</b>{diff_tag}")
    if not probs:
        lines.append("<i>Крейт пуст.</i>")

    rows = [
        [
            InlineKeyboardButton(text=f"x1 ({cr['price']})", callback_data=f"cr:o:{cid}:1"),
            InlineKeyboardButton(text=f"x5 ({cr['price'] * 5})", callback_data=f"cr:o:{cid}:5"),
            InlineKeyboardButton(text=f"x10 ({cr['price'] * 10})", callback_data=f"cr:o:{cid}:10"),
        ],
    ]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({cr['price'] * 25:,})", callback_data=f"cr:o:{cid}:25")])
    rows.append([
        InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cid}"),
        InlineKeyboardButton(text="🔙 Назад", callback_data="lab:home"),
    ])
    await render_view(target, "\n".join(x for x in lines if x != ""), InlineKeyboardMarkup(inline_keyboard=rows), photo=cr.get("photo_id") or None)


async def render_crate_autosell(target: Message | CallbackQuery, uid: int, cid: int):
    cr = await db.get_crate(cid)
    if not cr:
        await render_lab(target, uid)
        return
    u = await db.get_user(uid)
    as_ids = get_user_crate_autosell(u, cid)
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    crate_cards = [
        all_c[str(k)]
        for k, w in cr["cards"].items()
        if str(k) in all_c and float(w) > 0
    ]
    crate_cards.sort(key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]))

    txt = (
        f"💵 <b>АВТОПРОДАЖА: «{esc(cr['name'])}»</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Отметьте галочкой ✅ юнитов, которые будут <b>мгновенно продаваться за монеты</b> при выпадении из этого крейта.\n"
        f"✨ <b>ВАЖНО:</b> Любые выпавшие <b>✨ Shiny</b> версии <u>никогда не продаются</u> и всегда сохраняются в инвентарь!\n\n"
        f"Выбрано: <b>{len(as_ids)} / {len(crate_cards)}</b>"
    )
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="✅ Отметить всех", callback_data=f"cr:asall:{cid}"),
        InlineKeyboardButton(text="🧹 Снять всех", callback_data=f"cr:asclr:{cid}"),
    ]]
    for c in crate_cards:
        mark = "✅ " if c["id"] in as_ids else "⬜ "
        r_ico = get_rarity(c["rarity"])["emoji"]
        pr = get_unit_sell_price(c["rarity"])
        rows.append([InlineKeyboardButton(text=f"{mark}{r_ico} {c['name']} (+{pr} 💰)", callback_data=f"cr:ast:{cid}:{c['id']}")])
    rows.append([InlineKeyboardButton(text="✅ Готово — назад к крейту", callback_data=f"cr:i:{cid}")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(F.text == "📦 Крейты")
async def menu_lab(m: Message, state: FSMContext):
    await state.clear()
    await render_lab(m, m.from_user.id)


@router.callback_query(F.data == "lab:home")
async def cb_lab_home(cb: CallbackQuery):
    await render_lab(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("lab:pview:"))
async def cb_lab_pview(cb: CallbackQuery):
    pk = cb.data.split(":")[2]
    if pk not in PARASITES:
        return
    await render_parasite_buy_menu(cb, cb.from_user.id, pk)
    await cb.answer()


@router.callback_query(F.data.startswith("lab:b:"))
async def cb_lab_buy(cb: CallbackQuery):
    _, _, pk, amt_s = cb.data.split(":")
    if pk not in PARASITES:
        return
    name, _, price, _ = get_parasite_info(pk)
    u = await db.get_user(cb.from_user.id)

    if amt_s == "max":
        amt = u["coins"] // price if price > 0 else 0
        if amt <= 0:
            await cb.answer(f"Недостаточно монет! Минимум {price} 💰.", show_alert=True)
            return
    else:
        amt = max(1, int(amt_s))

    total_cost = price * amt
    if u["coins"] < total_cost:
        await cb.answer(f"Нужно {total_cost:,} 💰 (у вас {u['coins']:,} 💰)!", show_alert=True)
        return
    await db.add_coins(u["user_id"], -total_cost)
    await db.add_parasite(u["user_id"], pk, amt)
    await cb.answer(f"✅ Куплено {amt}x {name} за {total_cost:,} 💰!", show_alert=True)
    await render_parasite_buy_menu(cb, u["user_id"], pk)


@router.callback_query(F.data.startswith("lab:cr:"))
async def cb_lab_craft(cb: CallbackQuery):
    _, _, tgt, mode = cb.data.split(":")
    src = "common" if tgt == "upgraded" else "upgraded"
    u = await db.get_user(cb.from_user.id)
    have = u[PARASITES[src][1]]
    crafts = (have // 3) if mode == "max" else (1 if have >= 3 else 0)
    if crafts <= 0:
        await cb.answer(f"Нужно минимум 3x {PARASITES[src][0]}!", show_alert=True)
        return
    await db.add_parasite(u["user_id"], src, -(crafts * 3))
    await db.add_parasite(u["user_id"], tgt, crafts)
    await cb.answer(f"⚗️ Скрафчено {crafts}x {PARASITES[tgt][0]}!", show_alert=True)
    await render_lab(cb, u["user_id"])


@router.callback_query(F.data.startswith("cr:i:"))
async def cb_cr_info(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    await render_crate_info_view(cb, cb.from_user.id, cid)
    await cb.answer()


@router.callback_query(F.data.startswith("cr:as:"))
async def cb_cr_autosell(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer()


@router.callback_query(F.data.startswith("cr:ast:"))
async def cb_cr_autosell_toggle(cb: CallbackQuery):
    _, _, cid_s, card_s = cb.data.split(":")
    cid, card_id = int(cid_s), int(card_s)
    u = await db.get_user(cb.from_user.id)
    cur = get_user_crate_autosell(u, cid)
    if card_id in cur:
        cur.remove(card_id)
    else:
        cur.add(card_id)
    await db.set_crate_autosell_ids(cb.from_user.id, cid, cur)
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer()


@router.callback_query(F.data.startswith("cr:asall:"))
async def cb_cr_autosell_all(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    cr = await db.get_crate(cid)
    if cr:
        all_ids = {int(k) for k, w in cr["cards"].items() if str(k).isdigit() and float(w) > 0}
        await db.set_crate_autosell_ids(cb.from_user.id, cid, all_ids)
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer("✅ Все юниты отмечены (✨ Shiny сохранятся)!")


@router.callback_query(F.data.startswith("cr:asclr:"))
async def cb_cr_autosell_clr(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    await db.set_crate_autosell_ids(cb.from_user.id, cid, set())
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer("🧹 Автопродажа очищена!")


@router.callback_query(F.data.startswith("cr:o:"))
async def cb_cr_open(cb: CallbackQuery):
    _, _, cid_s, amt_s = cb.data.split(":")
    cid, amt = int(cid_s), int(amt_s)
    uid = cb.from_user.id
    if amt not in (1, 5, 10, 25):
        await cb.answer("Некорректное количество.", show_alert=True)
        return
    if amt == 25 and not await db.has_pass(uid, "open25"):
        await cb.answer("⚡ Для открытия x25 нужен активированный Геймпасс Open25 (🏛 Плаза → 🎫 Геймпассы)!", show_alert=True)
        return

    cr = await db.get_crate(cid)
    if not cr or not cr["active"]:
        await cb.answer("Крейт недоступен.", show_alert=True)
        return
    cost = cr["price"] * amt
    bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    if bal < cost:
        await cb.answer(f"Недостаточно средств! Нужно {cost:,}.", show_alert=True)
        return

    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    gp_lucky = 2.0 if await db.has_pass(uid, "double_lucky") else 1.0
    as_ids = get_user_crate_autosell(u, cid)
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, _, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky)

    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    if not probs:
        await cb.answer("Крейт пуст!", show_alert=True)
        return

    pool = [co for co, _ in probs]
    weights = [p for _, p in probs]

    await db.add_user_currency(uid, cr["currency_id"], -cost)
    await db.add_quest_progress(uid, "crates", amt)
    dropped = random.choices(pool, weights=weights, k=amt)

    kept_summary: Dict[Tuple[str, str, int, int], int] = {}
    sold_summary: Dict[Tuple[str, str, int], int] = {}
    autosold_cnt = 0
    autosold_coins = 0
    shiny_saved_from_autosell = 0
    photo = None

    for co in dropped:
        sh = roll_shiny()
        r_ico = get_rarity(co["rarity"])["emoji"]
        if co["id"] in as_ids and not sh:
            pr = get_unit_sell_price(co["rarity"])
            autosold_cnt += 1
            autosold_coins += pr
            await db.mark_discovered(uid, co["id"])
            skey = (r_ico, co["name"], pr)
            sold_summary[skey] = sold_summary.get(skey, 0) + 1
        else:
            if co["id"] in as_ids and sh:
                shiny_saved_from_autosell += 1
            _, sn = await db.give_card(uid, co["id"], is_shiny=sh)
            key = (r_ico, co["name"], sh, sn)
            kept_summary[key] = kept_summary.get(key, 0) + 1
            if amt == 1:
                photo = co.get("photo_id") or None

    if autosold_coins > 0:
        await db.add_coins(uid, autosold_coins)
    if autosold_cnt > 0:
        await db.add_quest_progress(uid, "sells", autosold_cnt)

    new_bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    cur_obj = await db.get_currency(cr["currency_id"]) if cr["currency_id"] else None
    cur_name = cur_obj["name"] if cur_obj else "💰"

    lines = [
        f"🎉 <b>ОТКРЫТО {amt}x «{esc(cr['name'])}»</b>",
        f"Остаток: <b>{new_bal:,} {esc(cur_name)}</b>" + (f" | 🍀 Luck x{eff_luck}" if eff_luck > 1.0 else ""),
        "━━━━━━━━━━━━━━━━━━",
    ]
    if kept_summary:
        for (r_ico, name, sh, sn), cnt in kept_summary.items():
            sh_s = "✨<b>SHINY</b> " if sh else ""
            sn_s = f" <b>[#{sn:04d}]</b>" if sn else ""
            lines.append(f"• {r_ico} {sh_s}<b>{esc(name)}</b>{sn_s} — x{cnt}")
    if sold_summary:
        lines.append(f"\n💵 <b>Автопродано: {autosold_cnt} шт. (+{autosold_coins:,} 💰):</b>")
        for (r_ico, name, pr), cnt in sold_summary.items():
            lines.append(f"   • {r_ico} <s>{esc(name)}</s> x{cnt} (+{pr * cnt:,} 💰)")
    if shiny_saved_from_autosell > 0:
        lines.append(f"\n✨ <b>Защита автопродажи:</b> {shiny_saved_from_autosell} ✨ Shiny сохранено в инвентарь!")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🔁 Ещё x{amt}", callback_data=f"cr:o:{cid}:{amt}"), InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cid}")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="lab:home")],
    ])
    await render_view(cb, "\n".join(lines), kb, photo=photo)
    await cb.answer("🎉 Открыто!")


# ==============================================================================
# 9. 🏛 ТРЕЙД ПЛАЗА (СТЕНДЫ, ДОСКА LF/FT, ГЕЙМПАССЫ-ВАУЧЕРЫ И P2P-ТРЕЙДЫ)
# ==============================================================================

async def render_plaza_home(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    booths = await db.list_plaza_booths("all")
    board = await db.list_trade_board(30)
    active_gp = await db.get_active_passes(uid)
    vouchers = await db.list_vouchers(uid)
    comm = cfg_int("market_comm_pct")

    txt = (
        f"🏛 <b>ТРЕЙД ПЛАЗА (TRADE PLAZA)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u['gems']:,}</b>\n"
        f"🎫 Геймпасса активировано: <b>{len(active_gp)}/{len(GAMEPASSES)}</b> | Ваучеров: <b>{len(vouchers)}</b>\n\n"
        f"• 🏪 <b>Стенды ({len(booths)})</b> — покупка/продажа юнитов и ваучеров Геймпассов за 💰 и 💎 (комиссия {comm}%).\n"
        f"• 📢 <b>Доска LF/FT ({len(board)})</b> — объявления «Отдаю → Ищу» с предложением трейда в 1 клик.\n"
        f"• 🤝 <b>Прямые P2P-трейды</b> — обмен картами, 🎫 ваучерами Геймпассов, 💰 и 💎 без комиссии!\n"
        f"• 🎫 <b>Геймпассы</b> — покупка торгуемых ваучеров за 💎 Gems и активация."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🏪 Стенды ({len(booths)})", callback_data="plaza:booths:all:0"), InlineKeyboardButton(text=f"📢 Доска LF/FT ({len(board)})", callback_data="plaza:board:0")],
        [InlineKeyboardButton(text="🤝 Прямые трейды", callback_data="tr:menu"), InlineKeyboardButton(text=f"🎫 Геймпассы ({len(vouchers)})", callback_data="plaza:gp")],
    ])
    await render_view(target, txt, kb)


@router.message(F.text.in_({"🏛 Плаза", "🤝 Трейды"}))
@router.message(Command("plaza"))
async def menu_plaza(m: Message, state: FSMContext):
    await state.clear()
    await render_plaza_home(m, m.from_user.id)


@router.callback_query(F.data == "plaza:home")
async def cb_plaza_home(cb: CallbackQuery):
    await render_plaza_home(cb, cb.from_user.id)
    await cb.answer()


# -------------------- 🎫 МАГАЗИН И ИНВЕНТАРЬ ГЕЙМПАССОВ --------------------

async def render_gamepasses_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    active_gp = await db.get_active_passes(uid)
    vouchers = await db.list_vouchers(uid)

    lines = [
        f"🎫 <b>ГЕЙМПАССЫ-ВАУЧЕРЫ (ЗА 💎 GEMS)</b>",
        f"💎 Ваш баланс: <b>{u['gems']:,} Gems</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>При покупке геймпасс падает в инвентарь как ваучер — его можно активировать навсегда ИЛИ обменять в трейде / продать на Стенде!</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []

    for pk, (title, desc, _) in GAMEPASSES.items():
        pr = get_gamepass_price(pk)
        st_tag = "✅ <b>АКТИВЕН</b>" if pk in active_gp else "🔒 Не активирован"
        lines.append(f"• <b>{title}</b> — <b>{pr:,} 💎</b> [{st_tag}]\n   └ <i>{desc}</i>")
        rows.append([InlineKeyboardButton(text=f"🛒 Купить ваучер {title} ({pr:,} 💎)", callback_data=f"gp:buy:{pk}")])

    lines.append("\n🎒 <b>Ваши ваучеры (нажмите, чтобы активировать или продать):</b>")
    if not vouchers:
        lines.append("<i>У вас пока нет ваучеров.</i>")
    else:
        for v in vouchers[:8]:
            gtitle = GAMEPASSES.get(v["pass_key"], (v["pass_key"],))[0]
            b_tag = " 🏛(На стенде)" if v.get("booth_id") else ""
            lines.append(f"• <code>#{v['id']}</code> 🎫 <b>{gtitle}</b>{b_tag}")
            rows.append([InlineKeyboardButton(text=f"🎫 #{v['id']} {gtitle}{b_tag}", callback_data=f"gp:v:{v['id']}")])

    rows.append([InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "plaza:gp")
async def cb_plaza_gp(cb: CallbackQuery):
    await render_gamepasses_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("gp:buy:"))
async def cb_gp_buy(cb: CallbackQuery):
    pk = cb.data.split(":")[2]
    ok, msg, _ = await db.buy_gamepass_voucher(cb.from_user.id, pk)
    await cb.answer(msg, show_alert=True)
    await render_gamepasses_hub(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("gp:v:"))
async def cb_gp_voucher_view(cb: CallbackQuery):
    vid = int(cb.data.split(":")[2])
    v = await db.get_voucher(vid)
    if not v or v["user_id"] != cb.from_user.id:
        await cb.answer("Ваучер не найден.", show_alert=True)
        await render_gamepasses_hub(cb, cb.from_user.id)
        return
    pk = v["pass_key"]
    title, desc, _ = GAMEPASSES.get(pk, (pk, "", ""))
    already = await db.has_pass(cb.from_user.id, pk)
    st = "🏛 Выставлен на Стенде" if v.get("booth_id") else "🎒 В инвентаре (можно активировать или продать/трейдить)"
    txt = (
        f"🎫 <b>ВАУЧЕР #{vid}: {title}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📝 <i>{desc}</i>\n"
        f"Статус ваучера: <b>{st}</b>\n"
        f"На вашем аккаунте: <b>{'✅ Уже активирован' if already else '🔒 Ещё не активирован'}</b>"
    )
    rows: List[List[InlineKeyboardButton]] = []
    if not v.get("booth_id"):
        if not already:
            rows.append([InlineKeyboardButton(text="✅ Активировать на свой аккаунт", callback_data=f"gp:act:{vid}")])
        rows.append([
            InlineKeyboardButton(text="💰 На Стенд (Монеты)", callback_data=f"plaza:sc:gamepass:{vid}:coins"),
            InlineKeyboardButton(text="💎 На Стенд (Gems)", callback_data=f"plaza:sc:gamepass:{vid}:gems"),
        ])
    rows.append([InlineKeyboardButton(text="🔙 К Геймпассам", callback_data="plaza:gp")])
    await render_view(cb, txt, InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("gp:act:"))
async def cb_gp_activate(cb: CallbackQuery):
    vid = int(cb.data.split(":")[2])
    ok, msg = await db.activate_voucher(cb.from_user.id, vid)
    await cb.answer(msg, show_alert=True)
    await render_gamepasses_hub(cb, cb.from_user.id)


# -------------------- 🏪 СТЕНДЫ ТРЕЙД ПЛАЗЫ (BOOTHS ЗА 💰 И 💎) --------------------

async def render_plaza_booths(target: Message | CallbackQuery, uid: int, flt: str = "all", page: int = 0):
    lots = await db.list_plaza_booths(flt)
    comm = cfg_int("market_comm_pct")
    per = 7
    tp = max(1, (len(lots) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    flt_names = {"all": "Все", "cards": "🃏 Юниты", "passes": "🎫 Геймпассы", "coins": "💰 За Монеты", "gems": "💎 За Gems", "cheap": "📉 По цене"}

    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="• Все •" if flt == "all" else "Все", callback_data="plaza:booths:all:0"),
            InlineKeyboardButton(text="• 🃏 •" if flt == "cards" else "🃏 Юниты", callback_data="plaza:booths:cards:0"),
            InlineKeyboardButton(text="• 🎫 •" if flt == "passes" else "🎫 Пассы", callback_data="plaza:booths:passes:0"),
        ],
        [
            InlineKeyboardButton(text="• 💰 •" if flt == "coins" else "💰 Монеты", callback_data="plaza:booths:coins:0"),
            InlineKeyboardButton(text="• 💎 •" if flt == "gems" else "💎 Gems", callback_data="plaza:booths:gems:0"),
            InlineKeyboardButton(text="• 📉 •" if flt == "cheap" else "📉 Дешевле", callback_data="plaza:booths:cheap:0"),
        ],
    ]
    for lot in lots[page * per : (page + 1) * per]:
        c_ico = "💎" if lot["currency"] == "gems" else "💰"
        mine = " (Мой)" if lot["seller_id"] == uid else ""
        if lot["item_type"] == "gamepass":
            gtitle = GAMEPASSES.get(lot["pass_key"], (lot["pass_key"],))[0]
            lbl = f"🎫 {gtitle} — {lot['price']:,}{c_ico}{mine}"
        else:
            r_ico = get_rarity(lot["rarity"])["emoji"]
            sn = f" #{lot['serial_number']:04d}" if lot.get("serial_number") else ""
            lbl = f"{r_ico}{card_badges(lot)} {lot['card_name']}{sn} L.{lot['level']} — {lot['price']:,}{c_ico}{mine}"
        rows.append([InlineKeyboardButton(text=lbl[:60], callback_data=f"plaza:bv:{lot['booth_id']}:{flt}:{page}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"plaza:booths:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"plaza:booths:{flt}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")]])
    txt = (
        f"🏪 <b>СТЕНДЫ ТРЕЙД ПЛАЗЫ — {flt_names.get(flt, 'Все')}</b>\n"
        f"Комиссия: <b>{comm}%</b> | Лотов: <b>{len(lots)}</b>\n"
        f"<i>Выставить карту можно в «🎒 Инвентарь», а Геймпасс — в «🎫 Геймпассы».</i>"
    )
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("plaza:booths:"))
async def cb_plaza_booths(cb: CallbackQuery):
    _, _, flt, p = cb.data.split(":")
    await render_plaza_booths(cb, cb.from_user.id, flt, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("plaza:bv:"))
async def cb_plaza_bv(cb: CallbackQuery):
    _, _, bid_s, flt, p_s = cb.data.split(":")
    bid, p = int(bid_s), int(p_s)
    lot = await db.get_plaza_booth(bid)
    if not lot:
        await cb.answer("Стенд уже куплен или снят.", show_alert=True)
        await render_plaza_booths(cb, cb.from_user.id, flt, p)
        return
    c_ico = "💎 Gems" if lot["currency"] == "gems" else "💰 Монет"
    photo = None
    if lot["item_type"] == "gamepass":
        gtitle, gdesc, _ = GAMEPASSES.get(lot["pass_key"], (lot["pass_key"], "", ""))
        txt = (
            f"🏛 <b>СТЕНД #{bid} — ВАУЧЕР ГЕЙМПАССА</b>\n━━━━━━━━━━━━━━━━━━\n"
            f"🎫 <b>{gtitle}</b>\n<i>{gdesc}</i>\n\n"
            f"👤 Продавец: <b>{esc(lot['seller_name'] or 'Игрок')}</b>\n"
            f"🏷 Цена: <b>{lot['price']:,} {c_ico}</b>"
        )
    else:
        st = calc_card_stats(lot)
        cls_lbl = format_classes_label(lot["class_type"])
        photo = lot.get("photo_id") or None
        txt = (
            f"🏛 <b>СТЕНД #{bid}</b>\n━━━━━━━━━━━━━━━━━━\n"
            f"🃏 <b>{esc(lot['card_name'])}</b>{fmt_serial(lot)} {card_badges(lot)} (Lvl.{lot['level']})\n"
            f"Классы: <b>{esc(cls_lbl)}</b> | ⚔️ ATK: <b>{st['atk']}</b> | ❤️ HP: <b>{st['hp']}</b>\n"
            f"Сигна: {get_sign_text(lot)}\n"
            f"👤 Продавец: <b>{esc(lot['seller_name'] or 'Игрок')}</b>\n"
            f"🏷 Цена: <b>{lot['price']:,} {c_ico}</b>"
        )
    act = (
        InlineKeyboardButton(text="❌ Снять со стенда", callback_data=f"plaza:bc:{bid}:{flt}:{p}")
        if lot["seller_id"] == cb.from_user.id
        else InlineKeyboardButton(text=f"✅ Купить за {lot['price']:,} {c_ico.split()[0]}", callback_data=f"plaza:bb:{bid}:{flt}:{p}")
    )
    await render_view(cb, txt, InlineKeyboardMarkup(inline_keyboard=[[act], [InlineKeyboardButton(text="🔙 К стендам", callback_data=f"plaza:booths:{flt}:{p}")]]), photo=photo)
    await cb.answer()


@router.callback_query(F.data.startswith("plaza:bb:"))
async def cb_plaza_buy(cb: CallbackQuery, bot: Bot):
    _, _, bid_s, flt, p_s = cb.data.split(":")
    ok, msg, lot = await db.buy_plaza_booth(int(bid_s), cb.from_user.id)
    await cb.answer(msg, show_alert=True)
    if ok and lot:
        try:
            await bot.send_message(
                lot["seller_id"],
                f"🏛💰 На Трейд Плазе купили ваш лот <b>{esc(lot['item_title'])}</b>!\n"
                f"Зачислено ({lot['seller_pct']}%): <b>+{lot['payout']:,} {lot['cur_ico']}</b>",
            )
        except Exception:
            pass
    await render_plaza_booths(cb, cb.from_user.id, flt, int(p_s))


@router.callback_query(F.data.startswith("plaza:bc:"))
async def cb_plaza_cancel(cb: CallbackQuery):
    _, _, bid_s, flt, p_s = cb.data.split(":")
    ok = await db.cancel_plaza_booth(int(bid_s), cb.from_user.id)
    await cb.answer("Снято со стенда!" if ok else "Ошибка.", show_alert=True)
    await render_plaza_booths(cb, cb.from_user.id, flt, int(p_s))


# -------------------- 📢 ДОСКА ОФФЕРОВ (LF / FT) --------------------

async def render_trade_board(target: Message | CallbackQuery, uid: int, page: int = 0):
    posts = await db.list_trade_board(30)
    is_adm = await db.is_admin(uid)
    per = 5
    tp = max(1, (len(posts) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    chunk = posts[page * per : (page + 1) * per]

    lines = [
        f"📢 <b>ДОСКА ОФФЕРОВ (LF / FT) — Стр. {page + 1}/{tp}</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>Нажмите на кнопку под объявлением, чтобы в 1 клик предложить прямой трейд автору!</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Разместить объявление (LF / FT)", callback_data="plaza:bnew")]]
    if not chunk:
        lines.append("<i>Объявлений пока нет — будьте первым!</i>")
    else:
        for p in chunk:
            lines.append(
                f"📌 <b>#{p['id']}</b> от {fmt_user(p)}\n"
                f"   • 🟢 Отдаю (FT): <b>{esc(p['offer_text'])}</b>\n"
                f"   • 🔵 Ищу (LF): <b>{esc(p['want_text'])}</b>"
            )
            brow: List[InlineKeyboardButton] = []
            if p["user_id"] != uid:
                brow.append(InlineKeyboardButton(text=f"🤝 Трейд #{p['id']} ({(p['full_name'] or 'Игрок')[:12]})", callback_data=f"plaza:btr:{p['user_id']}"))
            if p["user_id"] == uid or is_adm:
                brow.append(InlineKeyboardButton(text=f"🗑 Удалить #{p['id']}", callback_data=f"plaza:bdel:{p['id']}:{page}"))
            if brow:
                rows.append(brow)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"plaza:board:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"plaza:board:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")]])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("plaza:board:"))
async def cb_plaza_board(cb: CallbackQuery):
    await render_trade_board(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "plaza:bnew")
async def cb_plaza_bnew(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PlazaFSM.board_offer)
    await cb.message.answer("🟢 Что вы <b>отдаёте (FT)</b>? Напишите коротко (напр. <code>G-Toilet 2.0 + 1500 Gems</code>):")
    await cb.answer()


@router.message(PlazaFSM.board_offer)
async def fsm_plaza_boffer(m: Message, state: FSMContext):
    txt = (m.text or "").strip()
    if not txt:
        await m.answer("❌ Напишите текст.")
        return
    await state.update_data(offer=txt[:120])
    await state.set_state(PlazaFSM.board_want)
    await m.answer("🔵 Что вы <b>ищете (LF)</b>? (напр. <code>Ваучер Open25 или Flamethrower</code>):")


@router.message(PlazaFSM.board_want)
async def fsm_plaza_bwant(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    want = (m.text or "").strip()
    if not want:
        await m.answer("❌ Отменено.")
        return
    await db.create_trade_board_post(m.from_user.id, d["offer"], want[:120])
    await m.answer("✅ Объявление опубликовано на Доске LF/FT!")
    await render_trade_board(m, m.from_user.id, 0)


@router.callback_query(F.data.startswith("plaza:bdel:"))
async def cb_plaza_bdel(cb: CallbackQuery):
    _, _, pid_s, p_s = cb.data.split(":")
    is_adm = await db.is_admin(cb.from_user.id)
    ok = await db.delete_trade_board_post(int(pid_s), cb.from_user.id, is_adm)
    await cb.answer("🗑 Удалено!" if ok else "Нет прав.", show_alert=not ok)
    await render_trade_board(cb, cb.from_user.id, int(p_s))


# -------------------- 🤝 ПРЯМЫЕ P2P-ТРЕЙДЫ (КАРТЫ + 🎫 ГЕЙМПАССЫ + 💰 + 💎) --------------------

def _find_user_trade(uid: int) -> Optional[Tuple[str, Dict[str, Any]]]:
    now = time.time()
    for tid, tr_data in list(ACTIVE_TRADES.items()):
        if (now - tr_data["created_at"]) > 900:
            ACTIVE_TRADES.pop(tid, None)
            continue
        if tr_data["u1"] == uid or tr_data["u2"] == uid:
            return tid, tr_data
    return None


async def _start_trade_invite(bot: Bot, uid: int, target_uid: int) -> Tuple[bool, str, Optional[str]]:
    if _find_user_trade(uid):
        return False, "❌ У вас уже есть активный трейд.", None
    if target_uid == uid:
        return False, "❌ Нельзя торговаться с самим собой.", None
    target = await db.get_user(target_uid)
    if not target:
        return False, "❌ Игрок не найден.", None
    if _find_user_trade(target_uid):
        return False, "❌ Этот игрок сейчас занят другим трейдом.", None

    me = await db.get_user(uid)
    tid = uuid.uuid4().hex[:8]
    ACTIVE_TRADES[tid] = {
        "u1": uid, "u2": target_uid,
        "n1": me["full_name"], "n2": target["full_name"],
        "c1": [], "c2": [],
        "v1": [], "v2": [],
        "coins1": 0, "coins2": 0,
        "gems1": 0, "gems2": 0,
        "ok1": False, "ok2": False,
        "msg1": None, "msg2": None,
        "status": "pending",
        "created_at": time.time(),
    }
    inv_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Принять трейд", callback_data=f"tr:acc:{tid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"tr:can:{tid}"),
    ]])
    try:
        await bot.send_message(
            target_uid,
            f"🤝 <b>ВХОДЯЩИЙ ТРЕЙД #{tid}!</b>\nИгрок {fmt_user(me)} предлагает вам прямой обмен картами / 🎫 Геймпассами / монетами / гемами.",
            reply_markup=inv_kb,
        )
    except Exception:
        ACTIVE_TRADES.pop(tid, None)
        return False, "❌ Не удалось отправить приглашение (возможно, игрок заблокировал бота).", None
    return True, f"📨 Запрос на трейд <b>#{tid}</b> отправлен игроку {fmt_user(target)}! Ожидаем принятия...", tid


async def _format_trade_panel(tid: str, viewer_uid: int) -> Tuple[str, InlineKeyboardMarkup]:
    tr_d = ACTIVE_TRADES[tid]
    is_p1 = viewer_uid == tr_d["u1"]
    my_cards, ot_cards = (tr_d["c1"], tr_d["c2"]) if is_p1 else (tr_d["c2"], tr_d["c1"])
    my_vouch, ot_vouch = (tr_d["v1"], tr_d["v2"]) if is_p1 else (tr_d["v2"], tr_d["v1"])
    my_coins, ot_coins = (tr_d["coins1"], tr_d["coins2"]) if is_p1 else (tr_d["coins2"], tr_d["coins1"])
    my_gems, ot_gems = (tr_d["gems1"], tr_d["gems2"]) if is_p1 else (tr_d["gems2"], tr_d["gems1"])
    my_ok, ot_ok = (tr_d["ok1"], tr_d["ok2"]) if is_p1 else (tr_d["ok2"], tr_d["ok1"])
    ot_name = tr_d["n2"] if is_p1 else tr_d["n1"]

    async def fmt_items(iids: List[int], vids: List[int]) -> str:
        out = []
        for iid in iids:
            it = await db.get_inv_item(iid)
            if it:
                r_ico = get_rarity(it["rarity"])["emoji"]
                out.append(f"   • {r_ico} <b>{esc(it['name'])}</b>{fmt_serial(it)}{card_badges(it)} [Lvl.{it['level']}]")
        for vid in vids:
            v = await db.get_voucher(vid)
            if v:
                gt = GAMEPASSES.get(v["pass_key"], (v["pass_key"],))[0]
                out.append(f"   • 🎫 <b>Ваучер {gt}</b> [#{vid}]")
        return "\n".join(out) or "   <i>(нет предметов)</i>"

    my_txt = await fmt_items(my_cards, my_vouch)
    ot_txt = await fmt_items(ot_cards, ot_vouch)

    txt = (
        f"🤝 <b>ТРЕЙД #{tid}</b> с <b>{esc(ot_name)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔵 <b>Вы отдаёте</b> ({'✅ ГОТОВ' if my_ok else '⏳ выбор'}):\n"
        f"💰 Монеты: <b>{my_coins:,}</b> | 💎 Гемы: <b>{my_gems:,}</b>\n"
        f"{my_txt}\n\n"
        f"🔴 <b>{esc(ot_name)} отдаёт</b> ({'✅ ГОТОВ' if ot_ok else '⏳ выбор'}):\n"
        f"💰 Монеты: <b>{ot_coins:,}</b> | 💎 Гемы: <b>{ot_gems:,}</b>\n"
        f"{ot_txt}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>⚠️ Любое изменение оффера автоматически снимает готовность у обоих игроков!</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🃏 Карты", callback_data=f"tr:cards:{tid}:0"),
            InlineKeyboardButton(text="🎫 Геймпассы", callback_data=f"tr:gps:{tid}"),
        ],
        [
            InlineKeyboardButton(text="💰 Монеты", callback_data=f"tr:coins:{tid}"),
            InlineKeyboardButton(text="💎 Гемы", callback_data=f"tr:gems:{tid}"),
        ],
        [
            InlineKeyboardButton(text="🔄 Снять готовность" if my_ok else "✅ Подтвердить трейд", callback_data=f"tr:ok:{tid}"),
            InlineKeyboardButton(text="❌ Отменить", callback_data=f"tr:can:{tid}"),
        ],
    ])
    return txt, kb


async def _sync_trade_messages(bot: Bot, tid: str) -> None:
    tr_d = ACTIVE_TRADES.get(tid)
    if not tr_d or tr_d["status"] != "active":
        return
    for key_msg, uid in (("msg1", tr_d["u1"]), ("msg2", tr_d["u2"])):
        txt, kb = await _format_trade_panel(tid, uid)
        pair = tr_d.get(key_msg)
        edited = False
        if pair:
            try:
                await bot.edit_message_text(txt, chat_id=pair[0], message_id=pair[1], reply_markup=kb)
                edited = True
            except TelegramBadRequest as e:
                if "message is not modified" in str(e).lower():
                    edited = True
            except Exception:
                pass
        if not edited:
            try:
                sent = await bot.send_message(uid, txt, reply_markup=kb)
                tr_d[key_msg] = (sent.chat.id, sent.message_id)
            except Exception:
                pass


@router.message(Command("trade"))
async def cmd_trade(m: Message, state: FSMContext):
    await state.clear()
    await _render_trade_menu_view(m, m.from_user.id)


@router.callback_query(F.data == "tr:menu")
async def cb_tr_menu(cb: CallbackQuery):
    await _render_trade_menu_view(cb, cb.from_user.id)
    await cb.answer()


async def _render_trade_menu_view(target: Message | CallbackQuery, uid: int):
    found = _find_user_trade(uid)
    if found:
        tid, tr_d = found
        if tr_d["status"] == "active":
            txt, kb = await _format_trade_panel(tid, uid)
            await render_view(target, txt, kb)
            if isinstance(target, CallbackQuery) and target.message:
                tr_d["msg1" if uid == tr_d["u1"] else "msg2"] = (target.message.chat.id, target.message.message_id)
            return
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отменить запрос", callback_data=f"tr:can:{tid}")],
            [InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")],
        ])
        await render_view(target, f"⏳ У вас уже есть ожидающий трейд <b>#{tid}</b>.", kb)
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🤝 Создать трейд с игроком", callback_data="tr:new")],
        [InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")],
    ])
    await render_view(
        target,
        "🤝 <b>ПРЯМЫЕ ТРЕЙДЫ (БЕЗ КОМИССИИ)</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Обменивайтесь 🃏 картами, 🎫 ваучерами Геймпассов, 💰 монетами и 💎 гемами напрямую!",
        kb,
    )


@router.callback_query(F.data.startswith("plaza:btr:"))
async def cb_plaza_board_trade(cb: CallbackQuery, bot: Bot):
    target_uid = int(cb.data.split(":")[2])
    ok, msg, tid = await _start_trade_invite(bot, cb.from_user.id, target_uid)
    if not ok:
        await cb.answer(msg, show_alert=True)
        return
    await cb.answer("📨 Приглашение отправлено!")
    await cb.message.answer(
        msg,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отменить запрос", callback_data=f"tr:can:{tid}")]]),
    )


@router.callback_query(F.data == "tr:new")
async def cb_tr_new(cb: CallbackQuery, state: FSMContext):
    if _find_user_trade(cb.from_user.id):
        await cb.answer("У вас уже есть активный трейд!", show_alert=True)
        return
    await state.set_state(PlayerFSM.trade_target)
    await cb.message.answer("🤝 Введите <b>@username</b> или <b>ID</b> игрока, которому хотите предложить обмен:")
    await cb.answer()


@router.message(PlayerFSM.trade_target)
async def fsm_tr_target(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    target = await db.find_user(m.text or "")
    if not target:
        await m.answer("❌ Игрок не найден в боте.")
        return
    ok, msg, tid = await _start_trade_invite(bot, m.from_user.id, target["user_id"])
    if not ok:
        await m.answer(msg)
        return
    await m.answer(
        msg,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отменить запрос", callback_data=f"tr:can:{tid}")]]),
    )


@router.callback_query(F.data.startswith("tr:acc:"))
async def cb_tr_accept(cb: CallbackQuery, bot: Bot):
    tid = cb.data.split(":")[2]
    tr_d = ACTIVE_TRADES.get(tid)
    if not tr_d or tr_d["u2"] != cb.from_user.id or tr_d["status"] != "pending":
        await cb.answer("Запрос уже недействителен.", show_alert=True)
        return
    tr_d["status"] = "active"
    tr_d["msg2"] = (cb.message.chat.id, cb.message.message_id)
    await _sync_trade_messages(bot, tid)
    await cb.answer("✅ Трейд открыт!")


@router.callback_query(F.data.startswith("tr:can:"))
async def cb_tr_cancel(cb: CallbackQuery, bot: Bot):
    tid = cb.data.split(":")[2]
    tr_d = ACTIVE_TRADES.get(tid)
    if not tr_d or cb.from_user.id not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд уже закрыт.")
        return
    ACTIVE_TRADES.pop(tid, None)
    who = tr_d["n1"] if cb.from_user.id == tr_d["u1"] else tr_d["n2"]
    notice = f"❌ Трейд <b>#{tid}</b> отменён игроком <b>{esc(who)}</b>."
    for key_msg, uid in (("msg1", tr_d["u1"]), ("msg2", tr_d["u2"])):
        pair = tr_d.get(key_msg)
        if pair:
            try:
                await bot.edit_message_text(notice, chat_id=pair[0], message_id=pair[1])
                continue
            except Exception:
                pass
        try:
            await bot.send_message(uid, notice)
        except Exception:
            pass
    await cb.answer("Трейд отменён.")


async def _render_trade_card_picker(cb: CallbackQuery, tid: str, page: int):
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        return
    my_list = tr_d["c1"] if uid == tr_d["u1"] else tr_d["c2"]
    inv = [c for c in await db.get_inventory(uid) if c["equip_slot"] == 0 and not c.get("market_id")]
    inv.sort(key=lambda x: (get_rarity(x["rarity"])["weight"], x["is_shiny"], x["is_infected"], x["level"]), reverse=True)

    per = 8
    tp = max(1, (len(inv) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = []
    for c in inv[page * per : (page + 1) * per]:
        sel = "✅ " if c["inv_id"] in my_list else "⬜ "
        r_ico = get_rarity(c["rarity"])["emoji"]
        rows.append([InlineKeyboardButton(text=f"{sel}{r_ico}{card_badges(c)} {c['name']} Lvl.{c['level']}", callback_data=f"tr:ct:{tid}:{c['inv_id']}:{page}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"tr:cards:{tid}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"tr:cards:{tid}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К окну трейда", callback_data=f"tr:back:{tid}")]])
    await render_view(cb, f"🃏 <b>Выберите карты для трейда #{tid}</b> (выбрано: {len(my_list)}/8):", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("tr:cards:"))
async def cb_tr_cards(cb: CallbackQuery):
    _, _, tid, p_s = cb.data.split(":")
    await _render_trade_card_picker(cb, tid, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("tr:ct:"))
async def cb_tr_card_toggle(cb: CallbackQuery, bot: Bot):
    _, _, tid, iid_s, p_s = cb.data.split(":")
    iid, page = int(iid_s), int(p_s)
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    my_list = tr_d["c1"] if uid == tr_d["u1"] else tr_d["c2"]
    if iid in my_list:
        my_list.remove(iid)
    else:
        if len(my_list) >= 8:
            await cb.answer("Максимум 8 карт за один трейд!", show_alert=True)
            return
        my_list.append(iid)
    tr_d["ok1"] = False
    tr_d["ok2"] = False
    other_msg = tr_d.get("msg2" if uid == tr_d["u1"] else "msg1")
    other_uid = tr_d["u2"] if uid == tr_d["u1"] else tr_d["u1"]
    if other_msg:
        ot_txt, ot_kb = await _format_trade_panel(tid, other_uid)
        try:
            await bot.edit_message_text(ot_txt, chat_id=other_msg[0], message_id=other_msg[1], reply_markup=ot_kb)
        except Exception:
            pass
    await _render_trade_card_picker(cb, tid, page)
    await cb.answer()


async def _render_trade_gp_picker(cb: CallbackQuery, tid: str):
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        return
    my_v = tr_d["v1"] if uid == tr_d["u1"] else tr_d["v2"]
    free_v = await db.list_vouchers(uid, only_free=True)
    rows: List[List[InlineKeyboardButton]] = []
    for v in free_v[:10]:
        sel = "✅ " if v["id"] in my_v else "⬜ "
        gt = GAMEPASSES.get(v["pass_key"], (v["pass_key"],))[0]
        rows.append([InlineKeyboardButton(text=f"{sel}🎫 #{v['id']} {gt}", callback_data=f"tr:gt:{tid}:{v['id']}")])
    rows.append([InlineKeyboardButton(text="🔙 К окну трейда", callback_data=f"tr:back:{tid}")])
    txt = (
        f"🎫 <b>Выберите ваучеры Геймпассов для трейда #{tid}</b> (выбрано: {len(my_v)}/4):"
        + ("\n<i>У вас нет свободных ваучеров.</i>" if not free_v else "")
    )
    await render_view(cb, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("tr:gps:"))
async def cb_tr_gps(cb: CallbackQuery):
    await _render_trade_gp_picker(cb, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("tr:gt:"))
async def cb_tr_gp_toggle(cb: CallbackQuery, bot: Bot):
    _, _, tid, vid_s = cb.data.split(":")
    vid = int(vid_s)
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    my_v = tr_d["v1"] if uid == tr_d["u1"] else tr_d["v2"]
    if vid in my_v:
        my_v.remove(vid)
    else:
        if len(my_v) >= 4:
            await cb.answer("Максимум 4 ваучера за один трейд!", show_alert=True)
            return
        my_v.append(vid)
    tr_d["ok1"] = False
    tr_d["ok2"] = False
    other_msg = tr_d.get("msg2" if uid == tr_d["u1"] else "msg1")
    other_uid = tr_d["u2"] if uid == tr_d["u1"] else tr_d["u1"]
    if other_msg:
        ot_txt, ot_kb = await _format_trade_panel(tid, other_uid)
        try:
            await bot.edit_message_text(ot_txt, chat_id=other_msg[0], message_id=other_msg[1], reply_markup=ot_kb)
        except Exception:
            pass
    await _render_trade_gp_picker(cb, tid)
    await cb.answer()


@router.callback_query(F.data.startswith("tr:back:"))
async def cb_tr_back(cb: CallbackQuery):
    tid = cb.data.split(":")[2]
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд закрыт.")
        return
    txt, kb = await _format_trade_panel(tid, uid)
    await render_view(cb, txt, kb)
    tr_d["msg1" if uid == tr_d["u1"] else "msg2"] = (cb.message.chat.id, cb.message.message_id)
    await cb.answer()


@router.callback_query(F.data.startswith("tr:coins:"))
async def cb_tr_coins(cb: CallbackQuery, state: FSMContext):
    tid = cb.data.split(":")[2]
    if tid not in ACTIVE_TRADES:
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    u = await db.get_user(cb.from_user.id)
    await state.set_state(PlayerFSM.trade_coins)
    await state.update_data(tid=tid)
    await cb.message.answer(f"💰 Введите сколько монет предложить в трейде (у вас: <b>{u['coins']:,}</b>, введите <code>0</code> чтобы убрать):")
    await cb.answer()


@router.message(PlayerFSM.trade_coins)
async def fsm_tr_coins(m: Message, state: FSMContext, bot: Bot):
    tid = (await state.get_data()).get("tid")
    await state.clear()
    tr_d = ACTIVE_TRADES.get(tid)
    uid = m.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        return
    u = await db.get_user(uid)
    try:
        amt = int((m.text or "").strip())
        if amt < 0 or amt > u["coins"]:
            raise ValueError
    except ValueError:
        await m.answer(f"❌ Введите число от 0 до {u['coins']:,}.")
        return
    if uid == tr_d["u1"]:
        tr_d["coins1"] = amt
    else:
        tr_d["coins2"] = amt
    tr_d["ok1"] = False
    tr_d["ok2"] = False
    await _sync_trade_messages(bot, tid)
    await m.answer(f"✅ Монеты в трейде: <b>{amt:,} 💰</b>.")


@router.callback_query(F.data.startswith("tr:gems:"))
async def cb_tr_gems(cb: CallbackQuery, state: FSMContext):
    tid = cb.data.split(":")[2]
    if tid not in ACTIVE_TRADES:
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    u = await db.get_user(cb.from_user.id)
    await state.set_state(PlayerFSM.trade_gems)
    await state.update_data(tid=tid)
    await cb.message.answer(f"💎 Введите сколько гемов предложить в трейде (у вас: <b>{u['gems']:,}</b>, введите <code>0</code> чтобы убрать):")
    await cb.answer()


@router.message(PlayerFSM.trade_gems)
async def fsm_tr_gems(m: Message, state: FSMContext, bot: Bot):
    tid = (await state.get_data()).get("tid")
    await state.clear()
    tr_d = ACTIVE_TRADES.get(tid)
    uid = m.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        return
    u = await db.get_user(uid)
    try:
        amt = int((m.text or "").strip())
        if amt < 0 or amt > u["gems"]:
            raise ValueError
    except ValueError:
        await m.answer(f"❌ Введите число от 0 до {u['gems']:,}.")
        return
    if uid == tr_d["u1"]:
        tr_d["gems1"] = amt
    else:
        tr_d["gems2"] = amt
    tr_d["ok1"] = False
    tr_d["ok2"] = False
    await _sync_trade_messages(bot, tid)
    await m.answer(f"✅ Гемы в трейде: <b>{amt:,} 💎</b>.")


@router.callback_query(F.data.startswith("tr:ok:"))
async def cb_tr_ok(cb: CallbackQuery, bot: Bot):
    tid = cb.data.split(":")[2]
    tr_d = ACTIVE_TRADES.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд уже закрыт.", show_alert=True)
        return
    if uid == tr_d["u1"]:
        tr_d["ok1"] = not tr_d["ok1"]
    else:
        tr_d["ok2"] = not tr_d["ok2"]

    if tr_d["ok1"] and tr_d["ok2"]:
        tr_d["status"] = "done"
        ok, res_msg = await db.execute_trade_swap(
            tr_d["u1"], tr_d["c1"], tr_d["v1"], tr_d["coins1"], tr_d["gems1"],
            tr_d["u2"], tr_d["c2"], tr_d["v2"], tr_d["coins2"], tr_d["gems2"],
        )
        ACTIVE_TRADES.pop(tid, None)
        fin_txt = (
            f"🤝✅ <b>ТРЕЙД #{tid} УСПЕШНО ЗАВЕРШЁН!</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• <b>{esc(tr_d['n1'])}</b> отдал: {len(tr_d['c1'])} карт, {len(tr_d['v1'])} 🎫, {tr_d['coins1']:,} 💰, {tr_d['gems1']:,} 💎\n"
            f"• <b>{esc(tr_d['n2'])}</b> отдал: {len(tr_d['c2'])} карт, {len(tr_d['v2'])} 🎫, {tr_d['coins2']:,} 💰, {tr_d['gems2']:,} 💎"
            if ok
            else f"❌ <b>Трейд #{tid} не удался:</b> {esc(res_msg)}"
        )
        for key_msg, puid in (("msg1", tr_d["u1"]), ("msg2", tr_d["u2"])):
            pair = tr_d.get(key_msg)
            if pair:
                try:
                    await bot.edit_message_text(fin_txt, chat_id=pair[0], message_id=pair[1])
                    continue
                except Exception:
                    pass
            try:
                await bot.send_message(puid, fin_txt)
            except Exception:
                pass
        await cb.answer(res_msg, show_alert=True)
        return

    await _sync_trade_messages(bot, tid)
    await cb.answer("Готовность обновлена!")


# ==============================================================================
# 10. 🌐 МУЛЬТИПЛЕЕР (👹 РЕВОРК МИРОВОГО БОССА v3.2) И 🏆 ЛИДЕРБОРД
# ==============================================================================

WB_HIT_LOCK = asyncio.Lock()


async def check_wb_expiration(bot: Optional[Bot] = None) -> Optional[Dict[str, Any]]:
    """Проверяет, не истёк ли таймер побега Мирового Босса; если сбежал — выдаёт утешительные монеты."""
    wb = await db.get_world_boss()
    if not wb:
        return None
    now = int(time.time())
    if wb["expires_at"] > 0 and now >= wb["expires_at"] and wb["current_hp"] > 0:
        top = await db.get_wb_top(wb["id"], 200)
        t1_u = top[0]["user_id"] if top else 0
        t1_n = (top[0]["full_name"] or str(t1_u)) if top else ""
        t1_d = float(top[0]["damage"]) if top else 0.0
        await db.finalize_world_boss(wb["id"], "escaped", t1_u, t1_n, t1_d)
        for p in top:
            p_uid = p["user_id"]
            cons_coins = max(40, int(min(300, (p["damage"] / max(1, wb["max_hp"])) * 600)))
            await db.add_coins(p_uid, cons_coins)
            if bot:
                try:
                    await bot.send_message(
                        p_uid,
                        f"⏳💨 <b>МИРОВОЙ БОСС {esc(wb['name'])} СБЕЖАЛ!</b>\n"
                        f"Время рейда истекло (осталось {wb['current_hp']:,} HP).\n"
                        f"Утешительная награда за участие: <b>+{cons_coins} 💰</b>.",
                    )
                except Exception:
                    pass
        return None
    return wb


def mp_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👹 Мировой Босс (Общий рейд)", callback_data="mp:wb")],
        [InlineKeyboardButton(text="🏛 Зал Славы (История Боссов)", callback_data="mp:wb:hof")],
        [InlineKeyboardButton(text="🏛 Трейд Плаза (Стенды и Офферы)", callback_data="plaza:home")],
    ])


@router.message(F.text == "🌐 Мультиплеер")
async def menu_mp(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    wb = await check_wb_expiration(bot)
    st = f"🟢 {esc(wb['name'])} ({wb['current_hp']:,} HP)" if wb else "⚪️ Спит"
    await m.answer(
        f"🌐 <b>МУЛЬТИПЛЕЕР ХАБ</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"👹 Мировой Босс: {st}\n"
        f"🏛 Трейд Плаза: Стенды за 💰/💎, Доска LF/FT, P2P-трейды и 🎫 Геймпассы!",
        reply_markup=mp_kb(),
    )


@router.callback_query(F.data == "mp:hub")
async def cb_mp_hub(cb: CallbackQuery, bot: Bot):
    wb = await check_wb_expiration(bot)
    st = f"🟢 {esc(wb['name'])} ({wb['current_hp']:,} HP)" if wb else "⚪️ Спит"
    await render_view(cb, f"🌐 <b>МУЛЬТИПЛЕЕР ХАБ</b>\n👹 Мировой Босс: {st}", mp_kb())
    await cb.answer()


async def render_wb(target: Message | CallbackQuery, uid: int, bot: Optional[Bot] = None):
    wb = await check_wb_expiration(bot)
    if not wb:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏛 Зал Славы (прошлые боссы)", callback_data="mp:wb:hof")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="mp:hub")],
        ])
        await render_view(target, "👹 <b>МИРОВОЙ БОСС</b>\n\nСейчас Мировой Босс отдыхает. Следите за анонсами!", kb)
        return

    now = int(time.time())
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    prev = await db.get_wb_hit(wb["id"], uid)
    base_cd = max(5, int(round(cfg_int("wb_cooldown_sec") / max(1.0, tb["speed"]))))
    cd_left = 0
    if prev:
        normal_ready = prev["last_hit"] + base_cd
        stun_ready = int(prev.get("stun_until") or 0)
        cd_left = max(0, max(normal_ready, stun_ready) - now)

    hp_pct = (wb["current_hp"] / max(1, wb["max_hp"])) * 100.0
    is_rage = hp_pct < 25.0
    combo_active = wb["combo_count"] if (now - wb["last_server_hit"]) <= 120 else 0
    combo_mult = min(1.5, round(1.0 + max(0, combo_active - 1) * 0.05, 2)) if combo_active > 0 else 1.0
    weak = wb.get("weakness_class") or "Fire"
    weak_ico = CARD_CLASSES.get(weak, ("🎯", ""))[0]

    top_all = await db.get_wb_top(wb["id"], 200)
    top3_txt = "\n".join(f"{'🥇🥈🥉'[i - 1]} {fmt_user(t)} — <b>{int(t['damage']):,}</b>" for i, t in enumerate(top_all[:3], 1)) or "<i>Ударь первым!</i>"
    my_rank_txt = "Вы ещё не били босса"
    for idx, p in enumerate(top_all, 1):
        if p["user_id"] == uid:
            gap = f" (до Топ-3: {int(top_all[2]['damage'] - p['damage']) + 1:,})" if (idx > 3 and len(top_all) >= 3) else ""
            my_rank_txt = f"Место <b>#{idx}</b> | Урон: <b>{int(p['damage']):,}</b>{gap}"
            break

    milestones_done = set(wb.get("milestones", []))
    ms_line = " | ".join(f"{'✅' if m in milestones_done else '🎁'}{m}%" for m in (75, 50, 25))
    left_txt = fmt_time_left(wb["expires_at"] - now) if wb["expires_at"] > 0 else "∞"
    recent_txt = "\n".join(f"• {h}" for h in wb.get("recent_hits", [])[-3:]) or "• <i>Ударов пока не было</i>"

    shield_line = (
        f"\n🛡 <b>ФАЗА ЩИТА:</b> {make_bar(wb['shield_hp'], wb['shield_max'], 8, '🟦', '⬛')} <b>{wb['shield_hp']:,}/{wb['shield_max']:,}</b>\n"
        f"<i>   └ Обычный урон x0.5 | 🌪 AOE и 🌊 Splash бьют x2 по щиту!</i>"
        if wb["shield_hp"] > 0
        else ""
    )
    rage_line = "\n🔥 <b>РЕЖИМ ЯРОСТИ (&lt;25% HP):</b> урон x1.25 и x1.5 монет за удар!" if is_rage else ""
    cd_line = f"⏳ Перезарядка: <b>{cd_left}с</b>" if cd_left > 0 else "🟢 <b>Готов к удару!</b>"

    txt = (
        f"👹 <b>МИРОВОЙ БОСС: {esc(wb['name'])}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{make_bar(wb['current_hp'], wb['max_hp'], 10, '🟥', '⬛')} <b>{hp_pct:.1f}%</b>\n"
        f"❤️ HP: <b>{wb['current_hp']:,} / {wb['max_hp']:,}</b> | ⏳ Побег через: <b>{left_txt}</b>"
        f"{shield_line}{rage_line}\n\n"
        f"🎯 Уязвимость: <b>{weak_ico} {weak} (+35% урона)</b>\n"
        f"🔥 Серверное комбо: <b>x{combo_mult:.2f}</b> ({combo_active} уд.) | Вехи: {ms_line}\n"
        f"⚡ {cd_line} | {my_rank_txt}\n\n"
        f"🏆 <b>Топ-3 по урону:</b>\n{top3_txt}\n\n"
        f"📜 <b>Последние удары:</b>\n{recent_txt}\n"
        f"🎁 <i>Награды: Топ-1 ({wb['reward_top1_coins']}💰+{wb['reward_top1_gems']}💎), Last Hit (+{wb['last_hit_coins']}💰+{wb['last_hit_gems']}💎), дроп босса {fmt_pct(wb['drop_chance'])}% (x2 для Топ-3)!</i>"
    )
    p_gems = cfg_int("wb_power_hit_gems")
    r_gems = cfg_int("wb_reset_cd_gems")
    rows = [
        [
            InlineKeyboardButton(text="⚔️ Ударить колодой!", callback_data="mp:wb:hit:normal"),
            InlineKeyboardButton(text=f"⚡ x2 Удар ({p_gems}💎)", callback_data="mp:wb:hit:power"),
        ],
    ]
    if cd_left > 0:
        rows.append([InlineKeyboardButton(text=f"⏱ Сбросить КД ({r_gems} 💎)", callback_data="mp:wb:resetcd")])
    rows.extend([
        [InlineKeyboardButton(text="📊 Топ-10", callback_data="mp:wb:top10"), InlineKeyboardButton(text="🏛 Зал Славы", callback_data="mp:wb:hof")],
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="mp:wb"), InlineKeyboardButton(text="🔙 Назад", callback_data="mp:hub")],
    ])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows), photo=wb.get("photo_id") or None)


@router.callback_query(F.data == "mp:wb")
async def cb_wb(cb: CallbackQuery, bot: Bot):
    await render_wb(cb, cb.from_user.id, bot)
    await cb.answer()


@router.callback_query(F.data == "mp:wb:resetcd")
async def cb_wb_resetcd(cb: CallbackQuery, bot: Bot):
    wb = await check_wb_expiration(bot)
    if not wb:
        await cb.answer("Босс уже не активен!", show_alert=True)
        await render_wb(cb, cb.from_user.id, bot)
        return
    uid = cb.from_user.id
    cost = cfg_int("wb_reset_cd_gems")
    u = await db.get_user(uid)
    if u["gems"] < cost:
        await cb.answer(f"Недостаточно гемов! Нужно {cost} 💎.", show_alert=True)
        return
    await db.add_gems(uid, -cost)
    await db.reset_wb_cd(wb["id"], uid)
    await cb.answer(f"⏱ Кулдаун сброшен за {cost} 💎! Бей снова!", show_alert=True)
    await render_wb(cb, uid, bot)


@router.callback_query(F.data == "mp:wb:top10")
async def cb_wb_top10(cb: CallbackQuery, bot: Bot):
    wb = await check_wb_expiration(bot)
    if not wb:
        await cb.answer("Нет активного босса.", show_alert=True)
        return
    top_all = await db.get_wb_top(wb["id"], 200)
    meds = ["🥇", "🥈", "🥉"]
    lines = [f"📊 <b>ТОП-10 ПО УРОНУ — {esc(wb['name'])}</b>", "━━━━━━━━━━━━━━━━━━"]
    for i, p in enumerate(top_all[:10], 1):
        m = meds[i - 1] if i <= 3 else f"<b>{i}.</b>"
        pct = (p["damage"] / max(1, wb["max_hp"])) * 100.0
        lines.append(f"{m} {fmt_user(p)} — <b>{int(p['damage']):,}</b> ({pct:.1f}%)")
    if not top_all:
        lines.append("<i>Пока никто не нанёс урон.</i>")
    for i, p in enumerate(top_all, 1):
        if p["user_id"] == cb.from_user.id:
            lines.append(f"\n📍 Ваше место: <b>#{i}</b> ({int(p['damage']):,} урона)")
            break
    await render_view(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 К Боссу", callback_data="mp:wb")]]))
    await cb.answer()


@router.callback_query(F.data == "mp:wb:hof")
async def cb_wb_hof(cb: CallbackQuery):
    hist = await db.get_wb_history(5)
    lines = ["🏛 <b>ЗАЛ СЛАВЫ МИРОВЫХ БОССОВ (Последние 5)</b>", "━━━━━━━━━━━━━━━━━━"]
    if not hist:
        lines.append("<i>История пока пуста — победите первого босса!</i>")
    else:
        for h in hist:
            dt = datetime.fromtimestamp(h["ended_at"]).strftime("%d.%m %H:%M") if h.get("ended_at") else "—"
            st_ico = "🏆 Повержен" if h["status"] == "defeated" else "💨 Сбежал"
            lh = f" | 💀 Last Hit: <b>{esc(h['last_hit_name'])}</b>" if h.get("last_hit_name") else ""
            lines.append(
                f"• <b>{esc(h['name'])}</b> ({h['max_hp']:,} HP) — {st_ico} [{dt}]\n"
                f"   └ 🥇 Топ-1: <b>{esc(h['top1_name'] or '—')}</b> ({int(h['top1_dmg']):,} урона){lh}"
            )
    await render_view(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="👹 К Боссу", callback_data="mp:wb"), InlineKeyboardButton(text="🔙 Назад", callback_data="mp:hub")]]))
    await cb.answer()


@router.callback_query(F.data.startswith("mp:wb:hit:"))
async def cb_wb_hit(cb: CallbackQuery, bot: Bot):
    mode = cb.data.split(":")[3]
    is_power = mode == "power"
    uid = cb.from_user.id

    async with WB_HIT_LOCK:
        wb = await check_wb_expiration(bot)
        if not wb:
            await cb.answer("Босс уже повержен или сбежал!", show_alert=True)
            await render_wb(cb, uid, bot)
            return

        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        prev = await db.get_wb_hit(wb["id"], uid)
        base_cd = max(5, int(round(cfg_int("wb_cooldown_sec") / max(1.0, tb["speed"]))))
        now = int(time.time())
        if prev:
            ready_at = max(prev["last_hit"] + base_cd, int(prev.get("stun_until") or 0))
            if now < ready_at:
                await cb.answer(f"⏳ Перезарядка: {ready_at - now} сек. (можно сбросить за 💎)", show_alert=True)
                return

        deck = await db.get_inventory(uid, only_equipped=True)
        if not deck:
            await cb.answer("Сначала соберите колоду!", show_alert=True)
            return

        if is_power:
            p_cost = cfg_int("wb_power_hit_gems")
            if u["gems"] < p_cost:
                await cb.answer(f"Недостаточно гемов для x2 удара! Нужно {p_cost} 💎.", show_alert=True)
                return
            await db.add_gems(uid, -p_cost)

        # Расчёт урона колоды с учётом классов (макс. 2 Бустера, Уязвимость +35%, Fire +12%, Слот #1, Криты)
        weak = wb.get("weakness_class") or "Fire"
        booster_mult = 1.0
        b_applied = 0
        for c in deck:
            if has_class(c, "Booster") and b_applied < MAX_BOOSTERS_IN_DECK:
                b_applied += 1
                booster_mult *= calc_card_stats(c)["b_dmg"]

        raw_dmg = 0.0
        aoe_splash_dmg = 0.0
        other_dmg = 0.0
        weak_hits = 0
        fire_hits = 0

        for c in deck:
            st = calc_card_stats(c)
            acts = tb["slot1_actions"] if c["equip_slot"] == 1 else 1
            unit_d = st["atk"] * booster_mult * acts
            if has_class(c, weak):
                unit_d *= 1.35
                weak_hits += 1
            if has_class(c, "Fire"):
                unit_d *= 1.12
                fire_hits += 1
            raw_dmg += unit_d
            if has_class(c, "AOE") or has_class(c, "Splash"):
                aoe_splash_dmg += unit_d
            else:
                other_dmg += unit_d

        # Серверное комбо + Режим ярости + Мощный удар x2 + случайный крит 15%
        combo_cnt = (wb["combo_count"] + 1) if (now - wb["last_server_hit"]) <= 120 else 1
        combo_mult = min(1.5, round(1.0 + max(0, combo_cnt - 1) * 0.05, 2))
        is_rage = (wb["current_hp"] / max(1, wb["max_hp"])) < 0.25
        rage_mult = 1.25 if is_rage else 1.0
        is_crit = random.random() < 0.15
        crit_mult = 1.4 if is_crit else 1.0
        pwr_mult = 2.0 if is_power else 1.0
        rng_mult = random.uniform(1.15, 1.45)

        total_mult = combo_mult * rage_mult * crit_mult * pwr_mult * rng_mult
        aoe_part = aoe_splash_dmg * total_mult
        oth_part = other_dmg * total_mult

        # Фаза Щита
        cur_hp = int(wb["current_hp"])
        sh_hp = int(wb["shield_hp"])
        sh_trig = int(wb["shield_triggered"])
        shield_note = ""

        if sh_hp > 0:
            eff_to_shield = aoe_part * 2.0 + oth_part * 0.5
            dealt_shield = min(sh_hp, max(20.0, eff_to_shield))
            sh_hp = max(0, int(sh_hp - dealt_shield))
            overflow_ratio = max(0.0, (eff_to_shield - dealt_shield) / max(1.0, eff_to_shield))
            hp_dmg = (aoe_part + oth_part) * overflow_ratio
            score_dmg = round(dealt_shield + hp_dmg, 1)
            new_hp = max(0, int(cur_hp - hp_dmg))
            shield_note = " 💥ЩИТ СЛОМАН!" if sh_hp == 0 else f" (🛡щит -{int(dealt_shield)})"
        else:
            score_dmg = max(25.0, round(aoe_part + oth_part, 1))
            new_hp = max(0, int(cur_hp - score_dmg))
            # Активация Щита на 50% HP (один раз за босса)
            if sh_trig == 0 and new_hp > 0 and (new_hp / max(1, wb["max_hp"])) <= 0.50:
                sh_trig = 1
                sh_hp = max(100, int(wb["shield_max"] or int(wb["max_hp"] * 0.20)))
                shield_note = f" 🛡БОСС ПОДНЯЛ ЩИТ ({sh_hp:,})!"

        # Контратака-оглушение (20% шанс +20с к КД; блокируется Medic или Movable)
        has_counter_block = any(has_class(c, "Medic") or has_class(c, "Movable") for c in deck)
        stun_until = 0
        stun_note = ""
        if new_hp > 0 and random.random() < 0.20:
            if has_counter_block:
                stun_note = " 🛡Контратака заблокирована!"
            else:
                stun_until = now + base_cd + 20
                stun_note = " ⚡Оглушение (+20с КД)!"

        # Монеты за сам удар (+ x1.5 в Ярости + Double Coins x2)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        hit_coins = int(round(max(10, min(120, score_dmg * 0.04)) * (1.5 if is_rage else 1.0) * gp_coins))
        await db.add_coins(uid, hit_coins)

        # Проверяем Вехи (75%, 50%, 25% HP)
        milestones = list(wb.get("milestones", []))
        newly_hit_ms: List[int] = []
        new_pct = (new_hp / max(1, wb["max_hp"])) * 100.0
        for ms in (75, 50, 25):
            if ms not in milestones and new_pct <= ms:
                milestones.append(ms)
                newly_hit_ms.append(ms)

        # Обновляем лог последних ударов
        recent = list(wb.get("recent_hits", []))
        tag_s = ("⚡x2 " if is_power else "") + ("💥CRIT " if is_crit else "")
        recent.append(f"<b>{esc(u['full_name'][:14])}</b>: {tag_s}-{int(score_dmg):,}{shield_note}")
        recent = recent[-5:]

        await db.record_wb_hit_full(
            wb["id"], uid, score_dmg, new_hp, sh_hp, sh_trig, combo_cnt, milestones, recent, stun_until
        )
        await db.add_quest_progress(uid, "damage", int(score_dmg))

        # XP картам в колоде
        xp_rate = cfg_float("xp_per_damage")
        xp_each = round((score_dmg / len(deck)) * xp_rate, 2)
        for c in deck:
            nl, nx, _ = apply_card_xp(c["level"], c["xp"], xp_each)
            await db.update_inv_xp(c["inv_id"], nl, nx)

        # Раздаём промежуточные награды за пройденные Вехи всем участникам
        if newly_hit_ms and new_hp > 0:
            participants = await db.get_wb_top(wb["id"], 200)
            for ms in newly_hit_ms:
                ms_c = {75: 100, 50: 180, 25: 260}[ms]
                ms_g = {75: 5, 50: 8, 25: 12}[ms]
                for p in participants:
                    await db.add_coins(p["user_id"], ms_c)
                    await db.add_gems(p["user_id"], ms_g)

        # Если босс ПОВЕРЖЕН — раздаём финальные награды Топ-3, долю за участие, Last Hit и шанс дропа босса!
        if new_hp <= 0:
            top = await db.get_wb_top(wb["id"], 200)
            t1_u = top[0]["user_id"] if top else uid
            t1_n = (top[0]["full_name"] or str(t1_u)) if top else u["full_name"]
            t1_d = float(top[0]["damage"]) if top else score_dmg
            await db.finalize_world_boss(wb["id"], "defeated", t1_u, t1_n, t1_d, uid, u["full_name"])

            _, _, c_mult, _ = get_active_events()
            base_drop = float(wb.get("drop_chance", 5.0))
            for idx, p in enumerate(top, 1):
                p_uid = p["user_id"]
                pu = await db.get_user(p_uid)
                ptb = get_user_tree_bonuses(pu)
                pgp = 2.0 if await db.has_pass(p_uid, "double_coins") else 1.0
                share_pct = min(1.0, p["damage"] / max(1, wb["max_hp"]))

                # Награда за место + доля за вклад
                place_c = wb["reward_top1_coins"] if idx == 1 else (wb["reward_top2_coins"] if idx == 2 else (wb["reward_top3_coins"] if idx == 3 else 0))
                place_g = wb["reward_top1_gems"] if idx == 1 else (wb["reward_top2_gems"] if idx == 2 else (wb["reward_top3_gems"] if idx == 3 else 0))
                part_c = max(60, int(share_pct * 800))
                part_g = max(3, int(share_pct * 30))

                lh_c = wb["last_hit_coins"] if p_uid == uid else 0
                lh_g = wb["last_hit_gems"] if p_uid == uid else 0

                tot_c = int(round((place_c + part_c + lh_c) * c_mult * ptb["coins"] * pgp))
                tot_g = int(place_g + part_g + lh_g)
                await db.add_coins(p_uid, tot_c)
                await db.add_gems(p_uid, tot_g)

                # Шанс выбить босса (x2 для Топ-3!)
                drop_ch = min(95.0, base_drop * (2.0 if idx <= 3 else 1.0))
                drop_line = ""
                if drop_ch > 0 and (random.random() * 100.0) < drop_ch:
                    sh = roll_shiny()
                    _, sn = await db.give_card(p_uid, wb["card_id"], is_shiny=sh, is_infected=1)
                    await db.add_quest_progress(p_uid, "infects", 1)
                    drop_line = f"\n🦠💥 <b>ВЫ ВЫБИЛИ МИРОВОГО БОССА: {esc(wb['name'])}</b>{f' [#{sn:04d}]' if sn else ''}{' ✨SHINY!' if sh else ''}!"

                lh_tag = "\n💀 <b>БОНУС ЗА ДОБИВАНИЕ (LAST HIT)!</b>" if p_uid == uid else ""
                try:
                    await bot.send_message(
                        p_uid,
                        f"👹🏆 <b>МИРОВОЙ БОСС {esc(wb['name'])} ПОВЕРЖЕН!</b>\n"
                        f"Место: <b>#{idx}</b> (урон {int(p['damage']):,} | {share_pct * 100:.1f}%)\n"
                        f"💰 <b>+{tot_c:,}</b> | 💎 <b>+{tot_g}</b>{lh_tag}{drop_line}",
                    )
                except Exception:
                    pass
            await cb.answer(f"💀💥 ФИНАЛЬНЫЙ УДАР -{int(score_dmg):,}! Босс повержен!", show_alert=True)
        else:
            ms_alert = f" | 🎁 Веха {'/'.join(f'{m}%' for m in newly_hit_ms)}!" if newly_hit_ms else ""
            await cb.answer(
                f"⚔️ -{int(score_dmg):,} урона (+{hit_coins}💰 | Комбо x{combo_mult:.2f}){shield_note}{stun_note}{ms_alert}",
                show_alert=bool(shield_note or stun_note or newly_hit_ms),
            )
        await render_wb(cb, uid, bot)


# -------------------- 🏆 ЛИДЕРБОРД --------------------

async def render_top(target: Message | CallbackQuery, mode: str = "trophies"):
    meta = {
        "trophies": ("🏆 Топ по Кубкам (Ranks)", "🏆"),
        "infections_success": ("🦠 Топ по Заражениям", "infects"),
        "wins": ("⚔️ Топ по Победам", "wins"),
        "total_damage": ("💥 Топ по Урону", "dmg"),
        "coins": ("💰 Топ Богачей (Монеты)", "💰"),
        "gems": ("💎 Топ по Gems", "💎"),
    }
    title, unit = meta.get(mode, meta["trophies"])
    rows_db = await db.get_leaderboard(mode, 10)
    meds = ["🥇", "🥈", "🥉"]
    lines = [f"<b>{title}</b>", "━━━━━━━━━━━━━━━━━━"]
    for i, r in enumerate(rows_db, 1):
        m = meds[i - 1] if i <= 3 else f"<b>{i}.</b>"
        extra = f" <i>({get_rank_info(int(r['val']))[1]})</i>" if mode == "trophies" else ""
        lines.append(f"{m} {fmt_user(r)} — <b>{int(r['val']):,}</b> {unit}{extra}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Кубки", callback_data="top:trophies"), InlineKeyboardButton(text="🦠 Зараж.", callback_data="top:infections_success"), InlineKeyboardButton(text="⚔️ Победы", callback_data="top:wins")],
        [InlineKeyboardButton(text="💥 Урон", callback_data="top:total_damage"), InlineKeyboardButton(text="💰 Монеты", callback_data="top:coins"), InlineKeyboardButton(text="💎 Gems", callback_data="top:gems")],
    ])
    await render_view(target, "\n".join(lines), kb)


@router.message(F.text == "🏆 Лидерборд")
async def menu_top(m: Message, state: FSMContext):
    await state.clear()
    await render_top(m, "trophies")


@router.callback_query(F.data.startswith("top:"))
async def cb_top(cb: CallbackQuery):
    await render_top(cb, cb.data.split(":")[1])
    await cb.answer()
# ==============================================================================
# 10. РАСШИРЕННАЯ АДМИН-ПАНЕЛЬ v3.2 (ПРОМОКОДЫ, РЕВОРК БОССА, ГЕЙМПАССЫ, HQ, ИВЕНТ)
# ==============================================================================

async def render_admin_home(target: Message | CallbackQuery, uid: int):
    perms = await db.get_admin_perms(uid)
    st = await db.get_stats()
    maint = "🔴 ВКЛ" if GAME_SETTINGS.get("maintenance") == "1" else "🟢 ВЫКЛ"
    tg_on = "🟢 ВКЛ" if GAME_SETTINGS.get("tg_enabled", "1") == "1" else "🔴 ВЫКЛ"
    running_cb = sum(1 for cid in child_manager.tasks if child_manager.is_running(cid))
    l_m, l_s, c_m, c_s = get_active_events()
    ev_s = f"🍀x{l_m} ({l_s // 60}м) | 💰x{c_m} ({c_s // 60}м)" if (l_m > 1 or c_m > 1) else "нет"
    txt = (
        f"⚙️ <b>АДМИН-ПАНЕЛЬ SKIBIDI VERSE v3.2</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"👥 Игроков: <b>{st['users']}</b> | 🃏 Карт: <b>{st['cards']}</b> | 🌟 Редкостей: <b>{st['rarities']}</b>\n"
        f"🏢 Врагов HQ: <b>{st['hq_enemies']}</b> | 📦 Крейтов: <b>{st['crates']}</b> | 🪙 Валют: <b>{st['currencies']}</b>\n"
        f"🏛 Стендов Плазы: <b>{st['booths']}</b> | 🎟 Промокодов: <b>{st['promos']}</b> | 🤖 Ботов: <b>{st['child_bots']}</b> (🟢 <b>{running_cb}</b>)\n"
        f"🦃 Thanksgiving: <b>{tg_on}</b> | 🎉 Бусты: <b>{ev_s}</b>\n"
        f"🛠 Техработы: <b>{maint}</b>"
    )
    rows = []
    if perms.get("manage_events"):
        rows.append([
            InlineKeyboardButton(text="🏢 Штабы HQ", callback_data="adm:hq"),
            InlineKeyboardButton(text=f"🦃 Event ({tg_on})", callback_data="adm:tg"),
            InlineKeyboardButton(text=f"🎟 Промо ({st['promos']})", callback_data="adm:promo"),
        ])
    r1 = []
    if perms.get("manage_cards"):
        r1.append(InlineKeyboardButton(text="🃏 Карты", callback_data="adm:cards:0"))
    if perms.get("manage_rarities"):
        r1.append(InlineKeyboardButton(text="🌟 Редкости", callback_data="adm:rar:0"))
    if r1:
        rows.append(r1)
    r2 = []
    if perms.get("manage_crates"):
        r2.append(InlineKeyboardButton(text="📦 Крейты", callback_data="adm:cr"))
    if perms.get("manage_currencies"):
        r2.append(InlineKeyboardButton(text="🪙 Валюты", callback_data="adm:cur"))
    if r2:
        rows.append(r2)
    r3 = []
    if perms.get("manage_events"):
        r3.append(InlineKeyboardButton(text="🎉 Бусты (Luck/Coins)", callback_data="adm:ev"))
        r3.append(InlineKeyboardButton(text=f"📰 Update Logs ({st['update_logs']})", callback_data="adm:ulogs"))
    if r3:
        rows.append(r3)
    r4 = []
    if perms.get("manage_settings"):
        r4.append(InlineKeyboardButton(text=f"🎛 Баланс и цены ({len(SETTING_META)})", callback_data="adm:set:0"))
    if perms.get("manage_bosses"):
        r4.append(InlineKeyboardButton(text="👹 Мировой Босс", callback_data="adm:wb"))
    if r4:
        rows.append(r4)
    r5 = []
    if perms.get("manage_users") or perms.get("manage_economy"):
        r5.append(InlineKeyboardButton(text="👥 Игроки", callback_data="adm:users"))
    if perms.get("manage_child_bots"):
        r5.append(InlineKeyboardButton(text=f"🤖 Дочерние боты ({st['child_bots']})", callback_data="adm:cbots:0"))
    if r5:
        rows.append(r5)
    if perms.get("broadcast"):
        rows.append([InlineKeyboardButton(text="📢 Рассылка", callback_data="adm:bcast")])
    if perms.get("manage_admins"):
        rows.append([InlineKeyboardButton(text="👮 Админы", callback_data="adm:admins"), InlineKeyboardButton(text="🤝 Партнёры", callback_data="adm:sgn")])
        rows.append([InlineKeyboardButton(text=f"🛠 Техработы ({maint})", callback_data="adm:maint"), InlineKeyboardButton(text="💾 Бэкап БД", callback_data="adm:bak")])
        rows.append([InlineKeyboardButton(text="⏪ Откат БД (.prev_bak)", callback_data="adm:rbak"), InlineKeyboardButton(text="📋 Логи админов", callback_data="adm:logs")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(F.text == "⚙️ Админ-панель")
async def menu_admin(m: Message, state: FSMContext, is_admin: bool):
    if not is_admin:
        return
    await state.clear()
    await render_admin_home(m, m.from_user.id)


@router.callback_query(F.data == "adm:home")
async def cb_adm_home(cb: CallbackQuery, state: FSMContext):
    if not await db.is_admin(cb.from_user.id):
        await cb.answer("Нет доступа!", show_alert=True)
        return
    await state.clear()
    await render_admin_home(cb, cb.from_user.id)
    await cb.answer()


# --- АДМИН: 🎟 ПРОМОКОДЫ (ПОЛНАЯ НАСТРОЙКА, ЛИМИТ АКТИВАЦИЙ И СРОК) ---

async def _fmt_promo_reward(p: Dict[str, Any]) -> str:
    rt, rv, rq = p["reward_type"], p["reward_val"], int(p.get("reward_qty") or 1)
    if rt == "coins":
        return f"{int(rv):,} 💰"
    if rt == "gems":
        return f"{int(rv):,} 💎"
    if rt == "gamepass":
        return f"{rq}x {GAMEPASSES.get(rv, (rv,))[0]}"
    if rt == "parasite":
        return f"{rq}x {PARASITES.get(rv, (rv,))[0]}"
    if rt == "card":
        c = await db.get_card(int(rv)) if str(rv).isdigit() else None
        return f"{rq}x {c['name'] if c else f'Карта #{rv}'}"
    return f"{rt}:{rv}"


async def render_adm_promos(target: Message | CallbackQuery):
    promos = await db.list_promocodes()
    now = int(time.time())
    lines = [
        f"🎟 <b>ПРОМОКОДЫ (/promo)</b> (Всего: {len(promos)})",
        "📢 Канал для игроков: <b>@ggtdcardsnews</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="➕ Создать промокод", callback_data="aprm:new")]
    ]
    if not promos:
        lines.append("<i>Промокодов пока нет.</i>")
    else:
        for p in promos[:12]:
            rew_s = await _fmt_promo_reward(p)
            expired = p["expires_at"] > 0 and now > p["expires_at"]
            exhausted = p["max_uses"] > 0 and p["used_count"] >= p["max_uses"]
            st_ico = "🔴" if (not p["active"] or expired or exhausted) else "🟢"
            lim_s = f"{p['used_count']}/{p['max_uses']}" if p["max_uses"] > 0 else f"{p['used_count']}/∞"
            exp_s = f" | ⏳{fmt_time_left(p['expires_at'] - now)}" if p["expires_at"] > now else (" | ⌛Истёк" if expired else "")
            lines.append(f"{st_ico} <code>{esc(p['code'])}</code> — <b>{esc(rew_s)}</b> ({lim_s}{exp_s})")
            rows.append([
                InlineKeyboardButton(text=f"{st_ico} {p['code']} ({lim_s})", callback_data=f"aprm:tgl:{p['code']}"),
                InlineKeyboardButton(text="🗑", callback_data=f"aprm:del:{p['code']}"),
            ])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:promo")
async def cb_adm_promo(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_promos(cb)
    await cb.answer()


@router.callback_query(F.data == "aprm:new")
async def cb_aprm_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PromoAdminFSM.code)
    await cb.message.answer("🎟 Введите текст нового промокода (латиница/цифры, напр. <code>UPDATE32</code>):")
    await cb.answer()


@router.message(PromoAdminFSM.code)
async def fsm_aprm_code(m: Message, state: FSMContext):
    code = re.sub(r"[^A-Za-z0-9_-]", "", (m.text or "").strip()).upper()
    if len(code) < 2 or len(code) > 32:
        await m.answer("❌ Код должен содержать от 2 до 32 латинских букв/цифр.")
        return
    await state.update_data(code=code)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Монеты", callback_data="aprm:rt:coins"), InlineKeyboardButton(text="💎 Gems", callback_data="aprm:rt:gems")],
        [InlineKeyboardButton(text="🃏 Карта", callback_data="aprm:rt:card"), InlineKeyboardButton(text="🎫 Геймпасс (ваучер)", callback_data="aprm:rt:gamepass")],
        [InlineKeyboardButton(text="🦠 Паразиты", callback_data="aprm:rt:parasite")],
    ])
    await m.answer(f"🎟 Код: <code>{code}</code>\nВыберите тип награды:", reply_markup=kb)


@router.callback_query(F.data.startswith("aprm:rt:"))
async def cb_aprm_rt(cb: CallbackQuery, state: FSMContext):
    rt = cb.data.split(":")[2]
    await state.update_data(reward_type=rt)
    if rt in ("coins", "gems"):
        await state.set_state(PromoAdminFSM.val)
        ico = "💰 Монет" if rt == "coins" else "💎 Gems"
        await cb.message.answer(f"🔢 Введите количество <b>{ico}</b> за активацию (напр. <code>500</code>):")
    elif rt == "gamepass":
        rows = [[InlineKeyboardButton(text=title, callback_data=f"aprm:rv:{pk}")] for pk, (title, _, _) in GAMEPASSES.items()]
        await render_view(cb, "🎫 Выберите ваучер Геймпасса для промокода:", InlineKeyboardMarkup(inline_keyboard=rows))
    elif rt == "parasite":
        rows = [[InlineKeyboardButton(text=name, callback_data=f"aprm:rv:{pk}")] for pk, (name, _) in PARASITES.items()]
        await render_view(cb, "🦠 Выберите тип паразита для промокода:", InlineKeyboardMarkup(inline_keyboard=rows))
    elif rt == "card":
        await state.set_state(PromoAdminFSM.val)
        await cb.message.answer("🃏 Введите <code>ID_карты количество</code> через пробел (напр. <code>12 1</code>):")
    await cb.answer()


@router.callback_query(F.data.startswith("aprm:rv:"))
async def cb_aprm_rv(cb: CallbackQuery, state: FSMContext):
    rv = cb.data.split(":")[2]
    d = await state.get_data()
    rt = d.get("reward_type")
    await state.update_data(reward_val=rv)
    if rt == "parasite":
        await state.set_state(PromoAdminFSM.val)
        await cb.message.answer("🔢 Сколько паразитов выдавать за 1 активацию (напр. <code>3</code>)?")
    else:
        await state.update_data(reward_qty=1)
        await state.set_state(PromoAdminFSM.limits)
        await cb.message.answer(
            "⚙️ Введите <code>лимит_активаций срок_в_часах</code> через пробел:\n"
            "• <code>0 0</code> — безлимитный и бессрочный\n"
            "• <code>100 24</code> — на 100 активаций и 24 часа"
        )
    await cb.answer()


@router.message(PromoAdminFSM.val)
async def fsm_aprm_val(m: Message, state: FSMContext):
    d = await state.get_data()
    rt = d.get("reward_type")
    parts = (m.text or "").split()
    try:
        if rt in ("coins", "gems"):
            amt = int(parts[0])
            if amt <= 0:
                raise ValueError
            await state.update_data(reward_val=str(amt), reward_qty=1)
        elif rt == "card":
            cid = int(parts[0])
            qty = int(parts[1]) if len(parts) > 1 else 1
            if not await db.get_card(cid) or qty <= 0:
                raise ValueError
            await state.update_data(reward_val=str(cid), reward_qty=qty)
        elif rt == "parasite":
            qty = int(parts[0])
            if qty <= 0:
                raise ValueError
            await state.update_data(reward_qty=qty)
    except (ValueError, IndexError):
        await m.answer("❌ Неверный формат значения. Попробуйте ещё раз.")
        return

    await state.set_state(PromoAdminFSM.limits)
    await m.answer(
        "⚙️ Введите <code>лимит_активаций срок_в_часах</code> через пробел:\n"
        "• <code>0 0</code> — безлимитный и бессрочный\n"
        "• <code>50 48</code> — на 50 активаций и 48 часов"
    )


@router.message(PromoAdminFSM.limits)
async def fsm_aprm_limits(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    parts = (m.text or "").split()
    try:
        max_uses = int(parts[0])
        hours = int(parts[1]) if len(parts) > 1 else 0
        if max_uses < 0 or hours < 0:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>100 24</code> или <code>0 0</code>")
        return

    exp_ts = (int(time.time()) + hours * 3600) if hours > 0 else 0
    await db.create_promocode(
        d["code"], d["reward_type"], d["reward_val"], int(d.get("reward_qty", 1)), max_uses, exp_ts
    )
    await db.log_admin(m.from_user.id, f"Создал промокод {d['code']} ({d['reward_type']}:{d['reward_val']})")
    await m.answer(f"✅ Промокод <code>{esc(d['code'])}</code> создан и активен!")
    await render_adm_promos(m)


@router.callback_query(F.data.startswith("aprm:tgl:"))
async def cb_aprm_tgl(cb: CallbackQuery):
    code = cb.data.split(":")[2]
    nxt = await db.toggle_promocode(code)
    await cb.answer("🟢 Включён!" if nxt else "🔴 Выключен!")
    await render_adm_promos(cb)


@router.callback_query(F.data.startswith("aprm:del:"))
async def cb_aprm_del(cb: CallbackQuery):
    code = cb.data.split(":")[2]
    await db.delete_promocode(code)
    await db.log_admin(cb.from_user.id, f"Удалил промокод {code}")
    await cb.answer("🗑 Промокод удалён!", show_alert=True)
    await render_adm_promos(cb)


# --- АДМИН: 👹 ОБНОВЛЁННЫЙ МЕНЕДЖЕР МИРОВОГО БОССА ---

async def render_adm_wb(target: Message | CallbackQuery, page: int = 0):
    wb = await db.get_world_boss()
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    rows: List[List[InlineKeyboardButton]] = []
    if wb:
        left_s = fmt_time_left(int(wb["expires_at"]) - int(time.time())) if wb.get("expires_at") else "∞"
        weak = wb.get("weakness_class") or "Single"
        st_txt = (
            f"🟢 <b>Активен: {esc(wb['name'])}</b>\n"
            f"• ❤️ HP: <b>{wb['current_hp']:,} / {wb['max_hp']:,}</b> | 🛡 Щит: <b>{wb.get('shield_hp', 0):,}</b>\n"
            f"• 🎯 Уязвимость: <b>{weak} (+35%)</b> | ⏳ Осталось: <b>{left_s}</b>\n"
            f"• 🥇 Топ-1: {wb['reward_top1_coins']}💰 / {wb['reward_top1_gems']}💎\n"
            f"• 🥈 Топ-2: {wb['reward_top2_coins']}💰 / {wb['reward_top2_gems']}💎\n"
            f"• 🥉 Топ-3: {wb['reward_top3_coins']}💰 / {wb['reward_top3_gems']}💎\n"
            f"• 💀 Last Hit: {wb['last_hit_coins']}💰 / {wb['last_hit_gems']}💎 | 🦠 Дроп: <b>{fmt_pct(wb['drop_chance'])}%</b>"
        )
        rows.append([
            InlineKeyboardButton(text="📣 Анонс босса игрокам", callback_data="awb:ann"),
            InlineKeyboardButton(text="🎁 Награды и %", callback_data="awb:rew"),
        ])
        rows.append([
            InlineKeyboardButton(text="🎯 Уязвимость", callback_data="awb:weak"),
            InlineKeyboardButton(text="🛑 Остановить Босса", callback_data="awb:stop"),
        ])
    else:
        st_txt = "⚪️ <i>Сейчас нет активного Мирового Босса. Выберите карту ниже для запуска:</i>"

    for c in cards[page * per : (page + 1) * per]:
        r_ico = get_rarity(c["rarity"])["emoji"]
        rows.append([InlineKeyboardButton(text=f"👹 Запустить: {r_ico} {c['name']}", callback_data=f"awb:sp:{c['id']}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"awb:p:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"awb:p:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]])
    await render_view(target, f"👹 <b>МИРОВОЙ БОСС v3.2</b>\n━━━━━━━━━━━━━━━━━━\n{st_txt}", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:wb")
async def cb_adm_wb(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_bosses"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_wb(cb, 0)
    await cb.answer()


@router.callback_query(F.data.startswith("awb:p:"))
async def cb_awb_p(cb: CallbackQuery):
    await render_adm_wb(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "awb:stop")
async def cb_awb_stop(cb: CallbackQuery):
    await db.stop_world_boss()
    await db.log_admin(cb.from_user.id, "Остановил Мирового Босса")
    await cb.answer("🛑 Босс остановлен!", show_alert=True)
    await render_adm_wb(cb, 0)


@router.callback_query(F.data == "awb:weak")
async def cb_awb_weak(cb: CallbackQuery):
    wb = await db.get_world_boss()
    if not wb:
        await cb.answer("Нет активного босса!", show_alert=True)
        return
    rows = [
        [InlineKeyboardButton(text=f"{'✅ ' if wb['weakness_class'] == k else ''}{CARD_CLASSES[k][0]} {k} (+35%)", callback_data=f"awb:wset:{k}")]
        for k in WB_WEAKNESS_CLASSES
    ]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="adm:wb")])
    await render_view(cb, "🎯 Выберите класс-уязвимость для текущего Босса:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("awb:wset:"))
async def cb_awb_wset(cb: CallbackQuery):
    wk = cb.data.split(":")[2]
    wb = await db.get_world_boss()
    if wb and wk in WB_WEAKNESS_CLASSES:
        await db.update_world_boss(wb["id"], weakness_class=wk)
    await cb.answer(f"✅ Уязвимость: {wk}!")
    await render_adm_wb(cb, 0)


@router.callback_query(F.data == "awb:rew")
async def cb_awb_rew(cb: CallbackQuery, state: FSMContext):
    wb = await db.get_world_boss()
    if not wb:
        await cb.answer("Нет активного босса!", show_alert=True)
        return
    await state.set_state(WbAdminFSM.edit_rewards)
    await state.update_data(bid=wb["id"])
    await cb.message.answer(
        f"🎁 <b>Награды Мирового Босса</b>\n"
        f"Введите 9 чисел через пробел:\n"
        f"<code>топ1💰 топ2💰 топ3💰 топ1💎 топ2💎 топ3💎 ласт💰 ласт💎 дроп%</code>\n\n"
        f"Сейчас:\n"
        f"<code>{wb['reward_top1_coins']} {wb['reward_top2_coins']} {wb['reward_top3_coins']} "
        f"{wb['reward_top1_gems']} {wb['reward_top2_gems']} {wb['reward_top3_gems']} "
        f"{wb['last_hit_coins']} {wb['last_hit_gems']} {fmt_pct(wb['drop_chance'])}</code>"
    )
    await cb.answer()


@router.message(WbAdminFSM.edit_rewards)
async def fsm_awb_rew(m: Message, state: FSMContext):
    bid = (await state.get_data()).get("bid")
    await state.clear()
    p = (m.text or "").split()
    try:
        c1, c2, c3 = int(p[0]), int(p[1]), int(p[2])
        g1, g2, g3 = int(p[3]), int(p[4]), int(p[5])
        lc, lg = int(p[6]), int(p[7])
        dch = parse_float(p[8])
        if min(c1, c2, c3, g1, g2, g3, lc, lg) < 0 or not (0.0 <= dch <= 100.0):
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Ошибка формата. Пример: <code>1500 1000 650 80 50 30 500 25 5.0</code>")
        return
    await db.update_world_boss(
        bid,
        reward_top1_coins=c1, reward_top2_coins=c2, reward_top3_coins=c3,
        reward_top1_gems=g1, reward_top2_gems=g2, reward_top3_gems=g3,
        last_hit_coins=lc, last_hit_gems=lg, drop_chance=dch,
    )
    await m.answer("✅ Награды и шанс дропа Босса обновлены!")
    await render_adm_wb(m, 0)


@router.callback_query(F.data == "awb:ann")
async def cb_awb_ann(cb: CallbackQuery, bot: Bot):
    wb = await db.get_world_boss()
    if not wb:
        await cb.answer("Нет активного босса!", show_alert=True)
        return
    left_s = fmt_time_left(int(wb["expires_at"]) - int(time.time())) if wb.get("expires_at") else "24ч"
    weak = wb.get("weakness_class") or "Single"
    w_ico = CARD_CLASSES.get(weak, ("🎯", ""))[0]
    ann = (
        f"🚨👹 <b>МИРОВОЙ БОСС ПОЯВИЛСЯ: {esc(wb['name'])}!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"❤️ HP: <b>{wb['current_hp']:,} / {wb['max_hp']:,}</b> | ⏳ До побега: <b>{left_s}</b>\n"
        f"🎯 Уязвимость: {w_ico} <b>{weak} (+35% урона)</b>\n"
        f"🏆 Топ-1: <b>{wb['reward_top1_coins']} 💰 + {wb['reward_top1_gems']} 💎</b> | 💀 Last Hit: <b>+{wb['last_hit_coins']} 💰 +{wb['last_hit_gems']} 💎</b>\n"
        f"🦠 Шанс выбить Босса: <b>{fmt_pct(wb['drop_chance'])}%</b> (Топ-3: x2 шанс!)\n\n"
        f"👇 Заходи в <b>«🌐 Мультиплеер → 👹 Мировой Босс»</b> и бей вместе с сервером!"
    )
    uids = await db.get_active_uids()
    await cb.answer(f"📣 Рассылаю анонс ({len(uids)} игрокам)...", show_alert=True)
    ok = 0
    for uid in uids:
        try:
            await bot.send_message(uid, ann)
            ok += 1
            await asyncio.sleep(0.03)
        except Exception:
            pass
    await db.log_admin(cb.from_user.id, f"Анонсировал Босса {wb['name']} ({ok}/{len(uids)})")


@router.callback_query(F.data.startswith("awb:sp:"))
async def cb_awb_sp(cb: CallbackQuery, state: FSMContext):
    cid = int(cb.data.split(":")[2])
    c = await db.get_card(cid)
    await state.set_state(WbAdminFSM.spawn_cfg)
    await state.update_data(cid=cid)
    await cb.message.answer(
        f"👹 <b>Запуск Мирового Босса: {esc(c['name'] if c else str(cid))}</b>\n"
        f"Введите через пробел: <code>HP часы_жизни шанс_дропа%</code>\n"
        f"Пример: <code>50000 24 5.0</code>\n"
        f"<i>(Можно просто ввести одно число HP — тогда 24 часа и 5% дропа.)</i>"
    )
    await cb.answer()


@router.message(WbAdminFSM.spawn_cfg)
async def fsm_awb_spawn(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    p = (m.text or "").split()
    try:
        hp = max(500, int(p[0]))
        hours = int(p[1]) if len(p) > 1 else 24
        dch = parse_float(p[2]) if len(p) > 2 else 5.0
        if hours < 1 or hours > 168 or not (0.0 <= dch <= 100.0):
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>50000 24 5.0</code>")
        return
    c = await db.get_card(d["cid"])
    await db.spawn_world_boss(c["id"], hp, duration_hours=hours, drop_chance=dch)
    await db.log_admin(m.from_user.id, f"Запустил Мирового Босса {c['name']} ({hp} HP, {hours}ч, {dch}%)")
    await m.answer(
        f"👹 Мировой Босс <b>{esc(c['name'])}</b> ({hp:,} HP, {hours}ч, дроп {fmt_pct(dch)}%) запущен!\n"
        f"<i>Нажмите «📣 Анонс босса игрокам» ниже, чтобы оповестить сервер (или сначала настройте награды).</i>"
    )
    await render_adm_wb(m, 0)


# --- АДМИН: 🏢 ШТАБЫ HQ (CAMERAMAN HQ / SPEAKERMAN HQ) ---

async def render_adm_hq_home(target: Message | CallbackQuery):
    cam_en = await db.list_hq_enemies("cam")
    spk_en = await db.list_hq_enemies("spk")
    txt = (
        "🏢 <b>РЕДАКТОР ШТАБОВ HQ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Настройка 5 сложностей (<b>Easy / Medium / Hard / Insane / Crazy</b>), "
        "шансов 🦠 инфекта, карт-наград и обычных врагов HQ.\n\n"
        f"• 📷 <b>Cameraman HQ</b> — врагов: <b>{len(cam_en)}</b>\n"
        f"• 🔊 <b>Speakerman HQ</b> — врагов: <b>{len(spk_en)}</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📷 Cameraman HQ (этапы и враги)", callback_data="ahq:z:cam")],
        [InlineKeyboardButton(text="🔊 Speakerman HQ (этапы и враги)", callback_data="ahq:z:spk")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, txt, kb)


async def render_adm_hq_zone(target: Message | CallbackQuery, zone: str):
    if zone not in HQ_ZONES:
        await render_adm_hq_home(target)
        return
    ztitle, _ = HQ_ZONES[zone]
    stages = await db.list_hq_stages(zone)
    all_cards = {c["id"]: c for c in await db.list_cards()}
    en_cnt = len(await db.list_hq_enemies(zone))

    lines = [f"🏢 <b>{esc(ztitle.upper())}</b>", f"👾 Врагов в пуле: <b>{en_cnt}</b>", "━━━━━━━━━━━━━━━━━━"]
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=f"👾 Управление врагами HQ ({en_cnt})", callback_data=f"ahq:ens:{zone}")]
    ]
    for st in stages:
        dk = st["diff"]
        dlbl = HQ_DIFFS.get(dk, (dk, 0))[0]
        rc = all_cards.get(int(st["reward_card_id"]))
        rname = rc["name"] if rc else "Нет награды"
        lines.append(
            f"• <b>{dlbl}</b>: {len(st['enemy_ids'])} вр., {st['team_size']} шт. x{fmt_pct(st['stat_mult'])} | "
            f"🦠 <b>{esc(rname)}</b> ({fmt_pct(st['infect_chance'])}%)"
        )
        rows.append([InlineKeyboardButton(text=f"⚙️ {dlbl} — {rname[:16]} ({fmt_pct(st['infect_chance'])}%)", callback_data=f"ahq:st:{zone}:{dk}")])
    rows.append([InlineKeyboardButton(text="🔙 К штабам", callback_data="adm:hq")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_hq_stage(target: Message | CallbackQuery, zone: str, diff: str):
    st = await db.get_hq_stage(zone, diff)
    if not st:
        await render_adm_hq_zone(target, zone)
        return
    ztitle, _ = HQ_ZONES[zone]
    dlbl = HQ_DIFFS.get(diff, (diff, 0))[0]
    rc = await db.get_card(int(st["reward_card_id"])) if int(st["reward_card_id"]) > 0 else None
    all_en = {e["id"]: e for e in await db.list_hq_enemies(zone)}
    en_names = [all_en[eid]["name"] for eid in st["enemy_ids"] if eid in all_en]

    txt = (
        f"⚙️ <b>{esc(ztitle)} — {dlbl}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• 👾 Враги: {', '.join(esc(x) for x in en_names) or '<i>не выбраны</i>'}\n"
        f"• 👥 В бою: <b>{st['team_size']} шт.</b> | ⚖️ Статы ИИ: <b>x{fmt_pct(st['stat_mult'])}</b>\n"
        f"• 🦠 Награда-инфект: <b>{esc(rc['name']) if rc else '❌ Не выбрана'}</b>\n"
        f"• 🎲 Базовый шанс инфекта: <b>{fmt_pct(st['infect_chance'])}%</b>\n"
        f"• 💰 Монеты: <b>{st['coins_min']}–{st['coins_max']}</b> | 💎 Gems: <b>{st['gems_min']}–{st['gems_max']}</b>\n"
        f"• 🏆 Кубки: <b>+{st['trophies_win']}</b> / <b>-{st['trophies_lose']}</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👾 Выбрать врагов этапа", callback_data=f"ahq:sten:{zone}:{diff}")],
        [
            InlineKeyboardButton(text="🦠 Награда-инфект", callback_data=f"ahq:strew:{zone}:{diff}:0"),
            InlineKeyboardButton(text=f"🎲 Шанс инфекта ({fmt_pct(st['infect_chance'])}%)", callback_data=f"ahq:stf:{zone}:{diff}:infect_chance"),
        ],
        [
            InlineKeyboardButton(text="👥 Кол-во и статы ИИ", callback_data=f"ahq:stf:{zone}:{diff}:team_mult"),
            InlineKeyboardButton(text="💰 Награды 💰/💎/🏆", callback_data=f"ahq:stf:{zone}:{diff}:rewards"),
        ],
        [InlineKeyboardButton(text=f"🔙 К {ztitle}", callback_data=f"ahq:z:{zone}")],
    ])
    await render_view(target, txt, kb)


async def render_adm_hq_stage_enemies(target: Message | CallbackQuery, zone: str, diff: str):
    st = await db.get_hq_stage(zone, diff)
    if not st:
        return
    enemies = await db.list_hq_enemies(zone)
    sel = set(st["enemy_ids"])
    dlbl = HQ_DIFFS.get(diff, (diff, 0))[0]
    rows: List[List[InlineKeyboardButton]] = []
    for e in enemies:
        mark = "✅ " if e["id"] in sel else "⬜ "
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(e['rarity'])['emoji']} {e['name']} (❤️{e['hp']} ⚔️{e['atk']})", callback_data=f"ahq:stent:{zone}:{diff}:{e['id']}")])
    rows.append([InlineKeyboardButton(text="✅ Готово — к этапу", callback_data=f"ahq:st:{zone}:{diff}")])
    await render_view(target, f"👾 <b>ВРАГИ {esc(HQ_ZONES[zone][0])} ({dlbl})</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_hq_stage_reward(target: Message | CallbackQuery, zone: str, diff: str, page: int = 0):
    st = await db.get_hq_stage(zone, diff)
    if not st:
        return
    cards = await db.list_cards()
    cards.sort(key=lambda c: (0 if c["faction"] == "infected" else 1, -get_rarity(c["rarity"])["weight"], c["id"]))
    cur_cid = int(st.get("reward_card_id") or 0)
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="❌ Без награды-инфекта", callback_data=f"ahq:strews:{zone}:{diff}:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_cid else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"ahq:strews:{zone}:{diff}:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"ahq:strew:{zone}:{diff}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"ahq:strew:{zone}:{diff}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К этапу", callback_data=f"ahq:st:{zone}:{diff}")]])
    await render_view(target, f"🦠 <b>НАГРАДА-ИНФЕКТ ДЛЯ {HQ_DIFFS[diff][0]}</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_hq_enemies_list(target: Message | CallbackQuery, zone: str):
    enemies = await db.list_hq_enemies(zone)
    ztitle, _ = HQ_ZONES[zone]
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Создать врага HQ", callback_data=f"ahq:ennew:{zone}")]]
    for e in enemies:
        rows.append([InlineKeyboardButton(text=f"{get_rarity(e['rarity'])['emoji']}{format_classes_icons(e['class_type'])} #{e['id']} {e['name']} (❤️{e['hp']} ⚔️{e['atk']})", callback_data=f"ahq:ened:{e['id']}")])
    rows.append([InlineKeyboardButton(text=f"🔙 К {ztitle}", callback_data=f"ahq:z:{zone}")])
    await render_view(target, f"👾 <b>ВРАГИ {esc(ztitle.upper())}</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_hq_enemy_editor(target: Message | CallbackQuery, eid: int):
    e = await db.get_hq_enemy(eid)
    if not e:
        await render_adm_hq_home(target)
        return
    r = get_rarity(e["rarity"])
    txt = (
        f"👾 <b>ВРАГ HQ #{eid}: {esc(e['name'])}</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"• Штаб: <b>{esc(HQ_ZONES[e['zone']][0])}</b>\n"
        f"• Редкость: {r['emoji']} <b>{esc(r['name'])}</b>\n"
        f"• Классы: {format_classes_icons(e['class_type'])} <b>{esc(format_classes_label(e['class_type']))}</b>\n"
        f"• ❤️ HP: <b>{e['hp']}</b> | ⚔️ ATK: <b>{e['atk']}</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Имя", callback_data=f"ahq:enf:{eid}:name"), InlineKeyboardButton(text="❤️ HP", callback_data=f"ahq:enf:{eid}:hp"), InlineKeyboardButton(text="⚔️ ATK", callback_data=f"ahq:enf:{eid}:atk")],
        [InlineKeyboardButton(text="🌟 Редкость", callback_data=f"ahq:enrar:{eid}"), InlineKeyboardButton(text="🎯 Классы", callback_data=f"ahq:encls:{eid}")],
        [InlineKeyboardButton(text="🗑 Удалить врага", callback_data=f"ahq:endel:{eid}")],
        [InlineKeyboardButton(text="🔙 К врагам HQ", callback_data=f"ahq:ens:{e['zone']}")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data == "adm:hq")
async def cb_adm_hq(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_hq_home(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:z:"))
async def cb_ahq_z(cb: CallbackQuery):
    await render_adm_hq_zone(cb, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:st:"))
async def cb_ahq_st(cb: CallbackQuery):
    _, _, zone, diff = cb.data.split(":")
    await render_adm_hq_stage(cb, zone, diff)
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:sten:"))
async def cb_ahq_sten(cb: CallbackQuery):
    _, _, zone, diff = cb.data.split(":")
    await render_adm_hq_stage_enemies(cb, zone, diff)
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:stent:"))
async def cb_ahq_stent(cb: CallbackQuery):
    _, _, zone, diff, eid_s = cb.data.split(":")
    eid = int(eid_s)
    st = await db.get_hq_stage(zone, diff)
    if st:
        ids = list(st["enemy_ids"])
        if eid in ids:
            ids.remove(eid)
        else:
            ids.append(eid)
        await db.update_hq_stage(zone, diff, enemy_ids=ids)
    await render_adm_hq_stage_enemies(cb, zone, diff)
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:strew:"))
async def cb_ahq_strew(cb: CallbackQuery):
    _, _, zone, diff, p_s = cb.data.split(":")
    await render_adm_hq_stage_reward(cb, zone, diff, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:strews:"))
async def cb_ahq_strews(cb: CallbackQuery):
    _, _, zone, diff, cid_s = cb.data.split(":")
    await db.update_hq_stage(zone, diff, reward_card_id=int(cid_s))
    await cb.answer("✅ Награда-инфект обновлена!", show_alert=True)
    await render_adm_hq_stage(cb, zone, diff)


@router.callback_query(F.data.startswith("ahq:stf:"))
async def cb_ahq_stf(cb: CallbackQuery, state: FSMContext):
    _, _, zone, diff, fld = cb.data.split(":")
    st = await db.get_hq_stage(zone, diff)
    if not st:
        return
    await state.set_state(HqAdminFSM.st_edit_val)
    await state.update_data(zone=zone, diff=diff, fld=fld)
    if fld == "infect_chance":
        await cb.message.answer(f"🎲 Введите новый базовый шанс инфекта в % (сейчас: <code>{fmt_pct(st['infect_chance'])}%</code>):")
    elif fld == "team_mult":
        await cb.message.answer(f"👥 Введите <code>кол-во(1..4) множитель_ИИ</code> (сейчас: <code>{st['team_size']} {fmt_pct(st['stat_mult'])}</code>):")
    elif fld == "rewards":
        await cb.message.answer(
            f"💰 Введите 6 чисел: <code>мон_мин мон_макс гем_мин гем_макс куб_вин куб_луз</code>\n"
            f"Сейчас: <code>{st['coins_min']} {st['coins_max']} {st['gems_min']} {st['gems_max']} {st['trophies_win']} {st['trophies_lose']}</code>"
        )
    await cb.answer()


@router.message(HqAdminFSM.st_edit_val)
async def fsm_ahq_st_save(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    zone, diff, fld = d["zone"], d["diff"], d["fld"]
    p = (m.text or "").split()
    try:
        if fld == "infect_chance":
            ch = parse_float(p[0])
            if not (0.0 <= ch <= 100.0):
                raise ValueError
            await db.update_hq_stage(zone, diff, infect_chance=ch)
        elif fld == "team_mult":
            tsz, sm = int(p[0]), parse_float(p[1])
            if not (1 <= tsz <= 4) or sm <= 0:
                raise ValueError
            await db.update_hq_stage(zone, diff, team_size=tsz, stat_mult=sm)
        elif fld == "rewards":
            cmin, cmax, gmin, gmax, trw, trl = int(p[0]), int(p[1]), int(p[2]), int(p[3]), int(p[4]), int(p[5])
            if cmin < 1 or cmax < cmin or gmin < 0 or gmax < gmin or trw < 0 or trl < 0:
                raise ValueError
            await db.update_hq_stage(zone, diff, coins_min=cmin, coins_max=cmax, gems_min=gmin, gems_max=gmax, trophies_win=trw, trophies_lose=trl)
    except (ValueError, IndexError):
        await m.answer("❌ Неверный формат данных.")
        return
    await render_adm_hq_stage(m, zone, diff)


@router.callback_query(F.data.startswith("ahq:ens:"))
async def cb_ahq_ens(cb: CallbackQuery):
    await render_adm_hq_enemies_list(cb, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:ennew:"))
async def cb_ahq_ennew(cb: CallbackQuery, state: FSMContext):
    zone = cb.data.split(":")[2]
    await state.set_state(HqAdminFSM.en_create)
    await state.update_data(zone=zone)
    await cb.message.answer(f"➕ Новый враг HQ ({esc(HQ_ZONES[zone][0])})\nФормат: <code>Имя | HP | ATK</code>")
    await cb.answer()


@router.message(HqAdminFSM.en_create)
async def fsm_ahq_ennew(m: Message, state: FSMContext):
    zone = (await state.get_data())["zone"]
    await state.clear()
    parts = [x.strip() for x in (m.text or "").split("|")]
    try:
        nm, hp, atk = parts[0], max(10, int(parts[1])), max(5, int(parts[2]))
        if not nm:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>Plunger Cameraman | 240 | 75</code>")
        return
    eid = await db.create_hq_enemy(zone, nm, "epic", "Single", hp, atk)
    await render_adm_hq_enemy_editor(m, eid)


@router.callback_query(F.data.startswith("ahq:ened:"))
async def cb_ahq_ened(cb: CallbackQuery):
    await render_adm_hq_enemy_editor(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:enf:"))
async def cb_ahq_enf(cb: CallbackQuery, state: FSMContext):
    _, _, eid_s, fld = cb.data.split(":")
    await state.set_state(HqAdminFSM.en_edit_val)
    await state.update_data(eid=int(eid_s), fld=fld)
    await cb.message.answer(f"Введите новое значение для <b>{fld}</b>:")
    await cb.answer()


@router.message(HqAdminFSM.en_edit_val)
async def fsm_ahq_en_val(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    eid, fld = d["eid"], d["fld"]
    try:
        val: Any = int((m.text or "").strip()) if fld in ("hp", "atk") else (m.text or "").strip()
        if (fld in ("hp", "atk") and val <= 0) or (fld == "name" and not val):
            raise ValueError
    except ValueError:
        await m.answer("❌ Неверное значение.")
        return
    await db.update_hq_enemy(eid, **{fld: val})
    await render_adm_hq_enemy_editor(m, eid)


@router.callback_query(F.data.startswith("ahq:enrar:"))
async def cb_ahq_enrar(cb: CallbackQuery):
    eid = int(cb.data.split(":")[2])
    e = await db.get_hq_enemy(eid)
    if not e:
        return
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if r['key'] == e['rarity'] else ''}{r['emoji']} {r['name']}", callback_data=f"ahq:enrset:{eid}:{r['key']}")] for r in sorted_rarities()]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"ahq:ened:{eid}")])
    await render_view(cb, f"🌟 Редкость врага HQ <b>{esc(e['name'])}</b>:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:enrset:"))
async def cb_ahq_enrset(cb: CallbackQuery):
    _, _, eid_s, rk = cb.data.split(":")
    await db.update_hq_enemy(int(eid_s), rarity=rk)
    await render_adm_hq_enemy_editor(cb, int(eid_s))
    await cb.answer("✅ Обновлено!")


@router.callback_query(F.data.startswith("ahq:encls:"))
async def cb_ahq_encls(cb: CallbackQuery):
    eid = int(cb.data.split(":")[2])
    e = await db.get_hq_enemy(eid)
    if not e:
        return
    sel = parse_card_classes(e["class_type"])
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if k in sel else '⬜ '}{ico} {k} — {desc[:26]}", callback_data=f"ahq:enclst:{eid}:{k}")] for k, (ico, desc) in CARD_CLASSES.items()]
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data=f"ahq:ened:{eid}")])
    await render_view(cb, f"🎯 Классы врага HQ <b>{esc(e['name'])}</b>:\nНадето: <b>{esc(format_classes_label(sel))}</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:enclst:"))
async def cb_ahq_enclst(cb: CallbackQuery):
    _, _, eid_s, cls_name = cb.data.split(":")
    eid = int(eid_s)
    e = await db.get_hq_enemy(eid)
    if not e or cls_name not in CARD_CLASSES:
        return
    cur = parse_card_classes(e["class_type"])
    if cls_name in cur:
        if len(cur) <= 1:
            await cb.answer("Должен остаться хотя бы 1 класс!", show_alert=True)
            return
        cur.remove(cls_name)
    else:
        cur.append(cls_name)
    await db.update_hq_enemy(eid, class_type=", ".join(cur))
    await cb_ahq_encls(cb)


@router.callback_query(F.data.startswith("ahq:endel:"))
async def cb_ahq_endel(cb: CallbackQuery):
    eid = int(cb.data.split(":")[2])
    e = await db.get_hq_enemy(eid)
    zone = e["zone"] if e else "cam"
    await db.delete_hq_enemy(eid)
    await cb.answer("🗑 Враг HQ удалён!", show_alert=True)
    await render_adm_hq_enemies_list(cb, zone)


# --- АДМИН: АПДЕЙТ-ЛОГИ (/updatelog) ---

async def render_adm_ulogs(target: Message | CallbackQuery):
    logs = await db.list_update_logs()
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Добавить Update Log", callback_data="aul:new")]]
    for item in logs[:10]:
        dt = datetime.fromtimestamp(item["created_at"]).strftime("%d.%m") if item.get("created_at") else "—"
        rows.append([
            InlineKeyboardButton(text=f"📰 [{dt}] {item['version']} — {item['title'][:18]}", callback_data=f"ulog:{logs.index(item)}"),
            InlineKeyboardButton(text="🗑", callback_data=f"aul:del:{item['id']}"),
        ])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"📰 <b>УПРАВЛЕНИЕ /updatelog</b> ({len(logs)} записей)", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:ulogs")
async def cb_adm_ulogs(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_ulogs(cb)
    await cb.answer()


@router.callback_query(F.data == "aul:new")
async def cb_aul_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.add_ulog)
    await cb.message.answer("📰 Отправьте:\n<code>v3.3 | Заголовок</code>\n<code>• Пункт 1...</code>")
    await cb.answer()


@router.message(TgAdminFSM.add_ulog)
async def fsm_aul_save(m: Message, state: FSMContext):
    await state.clear()
    lines = (m.text or "").strip().splitlines()
    if not lines:
        return
    if "|" in lines[0]:
        ver, title = [p.strip() for p in lines[0].split("|", 1)]
        body = "\n".join(lines[1:]).strip() or title
    else:
        ver, title, body = f"v{datetime.now().strftime('%m.%d')}", lines[0].strip(), "\n".join(lines[1:]).strip() or lines[0].strip()
    await db.add_update_log(ver, title, body)
    await m.answer(f"✅ Запись <b>{esc(ver)}</b> добавлена!")
    await render_adm_ulogs(m)


@router.callback_query(F.data.startswith("aul:del:"))
async def cb_aul_del(cb: CallbackQuery):
    await db.delete_update_log(int(cb.data.split(":")[2]))
    await cb.answer("🗑 Удалено!", show_alert=True)
    await render_adm_ulogs(cb)


# --- АДМИН: THANKSGIVING EVENT ---

async def render_adm_tg_home(target: Message | CallbackQuery):
    tg_on = GAME_SETTINGS.get("tg_enabled", "1") == "1"
    tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
    cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(cur_id) if cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "Не выбрана"
    cr_id = cfg_int("tg_crate_id")
    cr_obj = await db.get_crate(cr_id) if cr_id else None
    cr_label = f"{cr_obj['name']} ({cr_obj['price']} {cur_name})" if cr_obj else "❌ Не выбран"
    allow_inf = GAME_SETTINGS.get("tg_allow_infect", "1") == "1"
    all_c = {c["id"]: c for c in await db.list_cards()}

    def _inf_txt(mk: str) -> str:
        c = all_c.get(cfg_int(f"tg_inf_card_{mk}"))
        ch = fmt_pct(cfg_float(f"tg_inf_chance_{mk}"))
        return f"🦠 {esc(c['name'])} ({ch}%)" if c else "🦠 по убитым врагам"

    txt = (
        f"🦃 <b>РЕДАКТОР THANKSGIVING EVENT</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"• Статус: <b>{'🟢 ВКЛ' if tg_on else '🔴 ВЫКЛ'}</b> | <b>{esc(tg_name)}</b>\n"
        f"• Валюта: <b>{esc(cur_name)}</b> | Крейт: <b>{esc(cr_label)}</b>\n"
        f"• Заражение: <b>{'🟢 ВКЛ' if allow_inf else '🔴 ВЫКЛ'}</b>\n\n"
        f"• 🟢 Easy: {len(cfg_id_list('tg_enemies_easy'))} вр. | {cfg_int('tg_team_easy')} шт. x{cfg_float('tg_mult_easy')} | {cfg_int('tg_rew_easy_min')}–{cfg_int('tg_rew_easy_max')} 🍗 | {_inf_txt('easy')}\n"
        f"• 🟡 Med: {len(cfg_id_list('tg_enemies_med'))} вр. | {cfg_int('tg_team_med')} шт. x{cfg_float('tg_mult_med')} | {cfg_int('tg_rew_med_min')}–{cfg_int('tg_rew_med_max')} 🍗 | {_inf_txt('med')}\n"
        f"• 🔴 Hard: {len(cfg_id_list('tg_enemies_hard'))} вр. | {cfg_int('tg_team_hard')} шт. x{cfg_float('tg_mult_hard')} | {cfg_int('tg_rew_hard_min')}–{cfg_int('tg_rew_hard_max')} 🍗 | {_inf_txt('hard')}"
    )
    rows = [
        [InlineKeyboardButton(text="🔴 Выключить" if tg_on else "🟢 Включить", callback_data="atg:tgl"), InlineKeyboardButton(text="✏️ Название", callback_data="atg:name")],
        [InlineKeyboardButton(text="👾 Враги Easy", callback_data="atg:en:easy:0"), InlineKeyboardButton(text="👾 Med", callback_data="atg:en:med:0"), InlineKeyboardButton(text="👾 Hard", callback_data="atg:en:hard:0")],
        [InlineKeyboardButton(text="🦠 Инфект Easy", callback_data="atg:infc:easy:0"), InlineKeyboardButton(text="🦠 Med", callback_data="atg:infc:med:0"), InlineKeyboardButton(text="🦠 Hard", callback_data="atg:infc:hard:0")],
        [InlineKeyboardButton(text="🎲 % Easy", callback_data="atg:infch:easy"), InlineKeyboardButton(text="🎲 % Med", callback_data="atg:infch:med"), InlineKeyboardButton(text="🎲 % Hard", callback_data="atg:infch:hard")],
        [InlineKeyboardButton(text="📦 Крейт", callback_data="atg:cr"), InlineKeyboardButton(text="🪙 Валюта", callback_data="atg:cur")],
        [InlineKeyboardButton(text="🍗 Нагр. Easy", callback_data="atg:rew:easy"), InlineKeyboardButton(text="🍗 Med", callback_data="atg:rew:med"), InlineKeyboardButton(text="🍗 Hard", callback_data="atg:rew:hard")],
        [InlineKeyboardButton(text="⚖️ Статы ИИ", callback_data="atg:mult"), InlineKeyboardButton(text="👥 Кол-во", callback_data="atg:team")],
        [InlineKeyboardButton(text=f"🦠 Заражение: {'ВКЛ' if allow_inf else 'ВЫКЛ'}", callback_data="atg:inf"), InlineKeyboardButton(text="📢 Анонс", callback_data="atg:ann")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ]
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_tg_enemies(target: Message | CallbackQuery, mode: str, page: int = 0):
    cards = await db.list_cards()
    selected = set(cfg_id_list(f"tg_enemies_{mode}"))
    per = 10
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="✅ Всех", callback_data=f"atg:eall:{mode}:{page}"),
        InlineKeyboardButton(text="🧹 Очистить", callback_data=f"atg:eclr:{mode}:{page}"),
    ]]
    row: List[InlineKeyboardButton] = []
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] in selected else "⬜ "
        row.append(InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']}{c['name'][:13]}", callback_data=f"atg:et:{mode}:{c['id']}:{page}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"atg:en:{mode}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"atg:en:{mode}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Thanksgiving", callback_data="adm:tg")]])
    await render_view(target, f"👾 <b>ВРАГИ {TG_MODES.get(mode, mode)}</b> (выбрано: {len(selected)}):", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_tg_inf_card_picker(target: Message | CallbackQuery, mode: str, page: int = 0):
    cards = await db.list_cards()
    cards.sort(key=lambda c: (0 if ("turkey" in c["name"].lower() or c["faction"] == "infected") else 1, -get_rarity(c["rarity"])["weight"], c["id"]))
    cur_cid = cfg_int(f"tg_inf_card_{mode}")
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="🔄 Сбросить (обычный инфект врагов)", callback_data=f"atg:infcs:{mode}:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_cid else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"atg:infcs:{mode}:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"atg:infc:{mode}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"atg:infc:{mode}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Thanksgiving", callback_data="adm:tg")]])
    await render_view(target, f"🦠 <b>ЗАРАЖЁННАЯ НАГРАДА {TG_MODES.get(mode, mode)}</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:tg")
async def cb_adm_tg(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_tg_home(cb)
    await cb.answer()


@router.callback_query(F.data == "atg:tgl")
async def cb_atg_tgl(cb: CallbackQuery):
    nxt = "0" if GAME_SETTINGS.get("tg_enabled", "1") == "1" else "1"
    await db.set_setting("tg_enabled", nxt)
    if nxt == "0":
        await db.reset_all_event_modes()
    await cb.answer("🟢 ВКЛ!" if nxt == "1" else "🔴 ВЫКЛ!", show_alert=True)
    await render_adm_tg_home(cb)


@router.callback_query(F.data == "atg:inf")
async def cb_atg_inf(cb: CallbackQuery):
    nxt = "0" if GAME_SETTINGS.get("tg_allow_infect", "1") == "1" else "1"
    await db.set_setting("tg_allow_infect", nxt)
    await render_adm_tg_home(cb)
    await cb.answer("Обновлено!")


@router.callback_query(F.data.startswith("atg:infc:"))
async def cb_atg_infc(cb: CallbackQuery):
    _, _, mode, p_s = cb.data.split(":")
    await render_adm_tg_inf_card_picker(cb, mode, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:infcs:"))
async def cb_atg_infcs(cb: CallbackQuery):
    _, _, mode, cid_s = cb.data.split(":")
    await db.set_setting(f"tg_inf_card_{mode}", cid_s)
    await cb.answer("✅ Обновлено!", show_alert=True)
    await render_adm_tg_home(cb)


@router.callback_query(F.data.startswith("atg:infch:"))
async def cb_atg_infch(cb: CallbackQuery, state: FSMContext):
    mode = cb.data.split(":")[2]
    await state.set_state(TgAdminFSM.edit_inf_ch)
    await state.update_data(mode=mode)
    await cb.message.answer(f"🎲 Введите шанс инфекта (%) для {TG_MODES.get(mode, mode)} (сейчас: <code>{fmt_pct(cfg_float(f'tg_inf_chance_{mode}'))}%</code>):")
    await cb.answer()


@router.message(TgAdminFSM.edit_inf_ch)
async def fsm_atg_infch(m: Message, state: FSMContext):
    mode = (await state.get_data())["mode"]
    await state.clear()
    try:
        ch = parse_float(m.text)
        if not (0.0 <= ch <= 100.0):
            raise ValueError
    except ValueError:
        await m.answer("❌ От 0 до 100.")
        return
    await db.set_setting(f"tg_inf_chance_{mode}", str(ch))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:name")
async def cb_atg_name(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_name)
    await cb.message.answer("✏️ Новое название ивента:")
    await cb.answer()


@router.message(TgAdminFSM.edit_name)
async def fsm_atg_name(m: Message, state: FSMContext):
    await state.clear()
    if (m.text or "").strip():
        await db.set_setting("tg_name", m.text.strip())
    await render_adm_tg_home(m)


@router.callback_query(F.data.startswith("atg:en:"))
async def cb_atg_en(cb: CallbackQuery):
    _, _, mode, p = cb.data.split(":")
    await render_adm_tg_enemies(cb, mode, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:et:"))
async def cb_atg_et(cb: CallbackQuery):
    _, _, mode, cid_s, p = cb.data.split(":")
    key = f"tg_enemies_{mode}"
    ids = cfg_id_list(key)
    cid = int(cid_s)
    if cid in ids:
        ids.remove(cid)
    else:
        ids.append(cid)
    await db.set_setting(key, json.dumps(ids))
    await render_adm_tg_enemies(cb, mode, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:eall:"))
async def cb_atg_eall(cb: CallbackQuery):
    _, _, mode, p = cb.data.split(":")
    await db.set_setting(f"tg_enemies_{mode}", json.dumps([c["id"] for c in await db.list_cards()]))
    await render_adm_tg_enemies(cb, mode, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:eclr:"))
async def cb_atg_eclr(cb: CallbackQuery):
    _, _, mode, p = cb.data.split(":")
    await db.set_setting(f"tg_enemies_{mode}", "[]")
    await render_adm_tg_enemies(cb, mode, int(p))
    await cb.answer()


@router.callback_query(F.data == "atg:cr")
async def cb_atg_cr(cb: CallbackQuery):
    crates = await db.list_crates()
    cur_tg = cfg_int("tg_crate_id")
    curs = {c["id"]: c["name"] for c in await db.list_currencies()}
    rows = [[InlineKeyboardButton(text="❌ Сбросить", callback_data="atg:crset:0")]]
    for c in crates:
        mark = "✅ " if c["id"] == cur_tg else ""
        cn = "💰" if c["currency_id"] == 0 else ("💎" if c["currency_id"] == -1 else curs.get(c["currency_id"], "💰"))
        rows.append([InlineKeyboardButton(text=f"{mark}📦 {c['name']} ({c['price']} {cn})", callback_data=f"atg:crset:{c['id']}")])
    rows.append([InlineKeyboardButton(text="🔙 К Thanksgiving", callback_data="adm:tg")])
    await render_view(cb, "📦 <b>ВЫБОР ИВЕНТОВОГО КРЕЙТА</b>:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:crset:"))
async def cb_atg_crset(cb: CallbackQuery):
    await db.set_setting("tg_crate_id", cb.data.split(":")[2])
    await render_adm_tg_home(cb)
    await cb.answer("✅ Обновлено!")


@router.callback_query(F.data == "atg:cur")
async def cb_atg_cur(cb: CallbackQuery):
    curs = await db.list_currencies()
    cur_tg = cfg_int("tg_currency_id")
    rows = [[InlineKeyboardButton(text=("✅ " if cur_tg == 0 else "") + "💰 Монеты", callback_data="atg:curset:0")]]
    for c in curs:
        rows.append([InlineKeyboardButton(text=f"{'✅ ' if c['id'] == cur_tg else ''}{c['name']}", callback_data=f"atg:curset:{c['id']}")])
    rows.append([InlineKeyboardButton(text="🔙 К Thanksgiving", callback_data="adm:tg")])
    await render_view(cb, "🪙 <b>ВАЛЮТА ИВЕНТА</b>:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:curset:"))
async def cb_atg_curset(cb: CallbackQuery):
    await db.set_setting("tg_currency_id", cb.data.split(":")[2])
    await render_adm_tg_home(cb)
    await cb.answer("✅ Обновлено!")


@router.callback_query(F.data.startswith("atg:rew:"))
async def cb_atg_rew(cb: CallbackQuery, state: FSMContext):
    mode = cb.data.split(":")[2]
    await state.set_state(TgAdminFSM.edit_rew)
    await state.update_data(mode=mode)
    await cb.message.answer(f"🍗 Награда {TG_MODES.get(mode, mode)} — введите <code>мин макс</code>:")
    await cb.answer()


@router.message(TgAdminFSM.edit_rew)
async def fsm_atg_rew(m: Message, state: FSMContext):
    mode = (await state.get_data())["mode"]
    await state.clear()
    p = (m.text or "").split()
    try:
        mn, mx = int(p[0]), int(p[1])
        if mn < 1 or mx < mn:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>25 40</code>")
        return
    await db.set_setting(f"tg_rew_{mode}_min", str(mn))
    await db.set_setting(f"tg_rew_{mode}_max", str(mx))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:mult")
async def cb_atg_mult(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_mult)
    await cb.message.answer("⚖️ Введите множители ИИ <code>Easy Med Hard</code>:")
    await cb.answer()


@router.message(TgAdminFSM.edit_mult)
async def fsm_atg_mult(m: Message, state: FSMContext):
    await state.clear()
    p = (m.text or "").split()
    try:
        e, md, h = parse_float(p[0]), parse_float(p[1]), parse_float(p[2])
        if min(e, md, h) <= 0:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>0.70 0.90 1.10</code>")
        return
    await db.set_setting("tg_mult_easy", str(e))
    await db.set_setting("tg_mult_med", str(md))
    await db.set_setting("tg_mult_hard", str(h))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:team")
async def cb_atg_team(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_team)
    await cb.message.answer("👥 Введите кол-во врагов (1..4) <code>Easy Med Hard</code>:")
    await cb.answer()


@router.message(TgAdminFSM.edit_team)
async def fsm_atg_team(m: Message, state: FSMContext):
    await state.clear()
    p = (m.text or "").split()
    try:
        e, md, h = int(p[0]), int(p[1]), int(p[2])
        if not (1 <= e <= 4 and 1 <= md <= 4 and 1 <= h <= 4):
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>2 3 4</code>")
        return
    await db.set_setting("tg_team_easy", str(e))
    await db.set_setting("tg_team_med", str(md))
    await db.set_setting("tg_team_hard", str(h))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:ann")
async def cb_atg_ann(cb: CallbackQuery, bot: Bot):
    tg_name = GAME_SETTINGS.get("tg_name", "🦃 Thanksgiving Event")
    uids = await db.get_active_uids()
    await cb.answer(f"📢 Рассылаю анонс ({len(uids)} игрокам)...", show_alert=True)
    for uid in uids:
        try:
            await bot.send_message(uid, f"🦃🎉 <b>{esc(tg_name.upper())} АКТИВЕН!</b>\nЖми «🦃 Ивент» в меню (/start)!")
            await asyncio.sleep(0.03)
        except Exception:
            pass


# --- АДМИН: РЕДКОСТИ, ДОЧЕРНИЕ БОТЫ, КАРТЫ, ВАЛЮТЫ, КРЕЙТЫ, БУСТЫ, НАСТРОЙКИ ---

async def render_adm_rarities(target: Message | CallbackQuery):
    rars = sorted_rarities(reverse=True)
    rows = [[InlineKeyboardButton(text="➕ Создать Редкость", callback_data="arar:new")]]
    for r in rars:
        ser = " #️⃣" if r["has_serial"] else ""
        rows.append([InlineKeyboardButton(text=f"{r['emoji']} {r['name']} (W:{r['weight']} | 🦠{fmt_pct(r['infect_chance'])}%{ser})", callback_data=f"arar:ed:{r['key']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"🌟 <b>РЕДКОСТИ</b> ({len(rars)})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_rarity_editor(target: Message | CallbackQuery, r_key: str):
    if r_key not in RARITIES_CACHE:
        await render_adm_rarities(target)
        return
    r = RARITIES_CACHE[r_key]
    txt = f"🌟 <b>{r['emoji']} {esc(r['name'])}</b> [<code>{r['key']}</code>]\nВес: <b>{r['weight']}</b> | 🦠 <b>{fmt_pct(r['infect_chance'])}%</b> | #️⃣ <b>{'ВКЛ' if r['has_serial'] else 'ВЫКЛ'}</b>"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Name", callback_data=f"arar:f:{r_key}:name"), InlineKeyboardButton(text="😀 Emoji", callback_data=f"arar:f:{r_key}:emoji")],
        [InlineKeyboardButton(text="⚖️ Weight", callback_data=f"arar:f:{r_key}:weight"), InlineKeyboardButton(text="🦠 Infect %", callback_data=f"arar:f:{r_key}:infect_chance")],
        [InlineKeyboardButton(text=f"#️⃣ Серийники: {'ВКЛ' if r['has_serial'] else 'ВЫКЛ'}", callback_data=f"arar:ser:{r_key}"), InlineKeyboardButton(text="🗑 Удалить", callback_data=f"arar:del:{r_key}")],
        [InlineKeyboardButton(text="🔙 К редкостям", callback_data="adm:rar:0")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data.startswith("adm:rar:"))
async def cb_adm_rar(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_rarities"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_rarities(cb)
    await cb.answer()


@router.callback_query(F.data == "arar:new")
async def cb_arar_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(RarityFSM.create)
    await cb.message.answer("🌟 <code>Name | Emoji | Weight | InfectChance% | Serial(0/1)</code>")
    await cb.answer()


@router.message(RarityFSM.create)
async def fsm_arar_create(m: Message, state: FSMContext):
    await state.clear()
    parts = [p.strip() for p in (m.text or "").split("|")]
    try:
        name = parts[0]
        emoji = parts[1] if len(parts) > 1 and parts[1] else "✨"
        weight = int(parts[2]) if len(parts) > 2 else (max((r["weight"] for r in RARITIES_CACHE.values()), default=0) + 1)
        inf_ch = parse_float(parts[3]) if len(parts) > 3 else 0.01
        has_ser = 1 if (len(parts) > 4 and parts[4] == "1") else 0
        key = re.sub(r"[^a-z0-9_]", "", name.lower().replace(" ", "_")) or f"rar_{int(time.time())}"
        if key in RARITIES_CACHE or not (0.0 <= inf_ch <= 100.0):
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Неверный формат.")
        return
    await db.create_rarity(key, name, emoji, weight, inf_ch, has_ser)
    await render_adm_rarities(m)


@router.callback_query(F.data.startswith("arar:ed:"))
async def cb_arar_ed(cb: CallbackQuery):
    await render_adm_rarity_editor(cb, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("arar:ser:"))
async def cb_arar_ser(cb: CallbackQuery):
    rk = cb.data.split(":")[2]
    await db.update_rarity(rk, has_serial=0 if get_rarity(rk)["has_serial"] else 1)
    await render_adm_rarity_editor(cb, rk)
    await cb.answer()


@router.callback_query(F.data.startswith("arar:f:"))
async def cb_arar_f(cb: CallbackQuery, state: FSMContext):
    _, _, rk, fld = cb.data.split(":")
    await state.set_state(RarityFSM.edit_val)
    await state.update_data(rk=rk, fld=fld)
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:")
    await cb.answer()


@router.message(RarityFSM.edit_val)
async def fsm_arar_ed_val(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    rk, fld = d["rk"], d["fld"]
    try:
        raw = (m.text or "").strip()
        val: Any = int(raw) if fld == "weight" else (parse_float(raw) if fld == "infect_chance" else raw)
    except ValueError:
        await m.answer("❌ Неверный формат.")
        return
    await db.update_rarity(rk, **{fld: val})
    await render_adm_rarity_editor(m, rk)


@router.callback_query(F.data.startswith("arar:del:"))
async def cb_arar_del(cb: CallbackQuery):
    rk = cb.data.split(":")[2]
    if len(RARITIES_CACHE) <= 1 or any(c["rarity"] == rk for c in await db.list_cards()):
        await cb.answer("Редкость используется!", show_alert=True)
        return
    await db.delete_rarity(rk)
    await cb.answer("🗑 Удалено!", show_alert=True)
    await render_adm_rarities(cb)


# --- ДОЧЕРНИЕ БОТЫ ---

async def render_adm_child_bots(target: Message | CallbackQuery, page: int = 0):
    all_bots = await db.list_child_bots()
    running = sum(1 for b in all_bots if child_manager.is_running(b["id"]))
    allow = GAME_SETTINGS.get("allow_child_bots", "1") == "1"
    per = 6
    tp = max(1, (len(all_bots) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="▶️ Запустить все", callback_data="acb:all:start"), InlineKeyboardButton(text="⏹ Стоп все", callback_data="acb:all:stop")],
        [InlineKeyboardButton(text=f"🔓 /linkbot: {'ВКЛ' if allow else 'ВЫКЛ'}", callback_data="acb:tgl_allow")],
    ]
    for b in all_bots[page * per : (page + 1) * per]:
        st = "🚫" if b["is_banned"] else ("🟢" if child_manager.is_running(b["id"]) else "🔴")
        rows.append([InlineKeyboardButton(text=f"{st} @{b['username'] or b['id']} | 👤{b['owner_id']}", callback_data=f"acb:v:{b['id']}:{page}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:cbots:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:cbots:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]])
    await render_view(target, f"🤖 <b>ДОЧЕРНИЕ БОТЫ</b> ({len(all_bots)} | 🟢 {running})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_child_bot_detail(target: Message | CallbackQuery, cb_id: int, page: int):
    b = await db.get_child_bot(cb_id)
    if not b:
        await render_adm_child_bots(target, page)
        return
    is_run = child_manager.is_running(cb_id)
    txt = f"🤖 <b>Бот #{b['id']}</b> (@{esc(b['username'] or '—')})\nВладелец: <code>{b['owner_id']}</code> | Апдейтов: <b>{b['updates_count']}</b>"
    rows = [
        [InlineKeyboardButton(text="⏹ Стоп" if is_run else "▶️ Старт", callback_data=f"acb:{'stop' if is_run else 'start'}:{cb_id}:{page}"), InlineKeyboardButton(text="✅ Разбан" if b["is_banned"] else "🚫 Бан", callback_data=f"acb:ban:{cb_id}:{page}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"acb:del:{cb_id}:{page}"), InlineKeyboardButton(text="🔙 Назад", callback_data=f"adm:cbots:{page}")],
    ]
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("adm:cbots:"))
async def cb_adm_cbots(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_child_bots"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_child_bots(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "acb:tgl_allow")
async def cb_acb_allow(cb: CallbackQuery):
    await db.set_setting("allow_child_bots", "0" if GAME_SETTINGS.get("allow_child_bots", "1") == "1" else "1")
    await render_adm_child_bots(cb, 0)
    await cb.answer()


@router.callback_query(F.data.startswith("acb:all:"))
async def cb_acb_all(cb: CallbackQuery):
    if cb.data.split(":")[2] == "start":
        cnt = await child_manager.start_all_active()
        await cb.answer(f"▶️ Запущено: {cnt}", show_alert=True)
    else:
        await child_manager.stop_all(mark_db_inactive=True)
        await cb.answer("⏹ Остановлены!", show_alert=True)
    await render_adm_child_bots(cb, 0)


@router.callback_query(F.data.startswith("acb:v:"))
async def cb_acb_v(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await render_adm_child_bot_detail(cb, int(cid_s), int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acb:start:"))
async def cb_acb_start(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    row = await db.get_child_bot(int(cid_s))
    if row:
        ok, msg = await child_manager.start_bot(row)
        await cb.answer(msg, show_alert=not ok)
    await render_adm_child_bot_detail(cb, int(cid_s), int(p_s))


@router.callback_query(F.data.startswith("acb:stop:"))
async def cb_acb_stop(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await child_manager.stop_bot(int(cid_s), mark_db_inactive=True)
    await render_adm_child_bot_detail(cb, int(cid_s), int(p_s))
    await cb.answer("⏹ Остановлен!")


@router.callback_query(F.data.startswith("acb:ban:"))
async def cb_acb_ban(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    cid = int(cid_s)
    row = await db.get_child_bot(cid)
    if row:
        nxt = 0 if row["is_banned"] else 1
        if nxt == 1:
            await child_manager.stop_bot(cid, mark_db_inactive=True)
        await db.update_child_bot(cid, is_banned=nxt)
    await render_adm_child_bot_detail(cb, cid, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acb:del:"))
async def cb_acb_del(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await child_manager.stop_bot(int(cid_s), mark_db_inactive=False)
    await db.delete_child_bot(int(cid_s))
    await cb.answer("🗑 Удалён!", show_alert=True)
    await render_adm_child_bots(cb, int(p_s))


# --- КАРТЫ (КНОПОЧНЫЕ МУЛЬТИКЛАССЫ / РЕДКОСТЬ + СТАРТОВЫЙ ЮНИТ) ---

async def render_adm_cards(target: Message | CallbackQuery, page: int = 0):
    cards = await db.list_cards()
    per = 6
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    st_id = cfg_int("starter_card_id")
    st_card = await db.get_card(st_id) if st_id > 0 else None
    rows = [
        [InlineKeyboardButton(text="➕ Создать карту", callback_data="ac:new")],
        [InlineKeyboardButton(text=f"🎁 Стартовый: {st_card['name'] if st_card else 'Нет'}", callback_data="ast:list:0")],
    ]
    for c in cards[page * per : (page + 1) * per]:
        rows.append([InlineKeyboardButton(text=f"{get_rarity(c['rarity'])['emoji']}{format_classes_icons(c['class_type'])} #{c['id']} {c['name']} (❤️{c['hp']} ⚔️{c['atk']})", callback_data=f"ac:ed:{c['id']}:{page}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:cards:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:cards:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]])
    await render_view(target, f"🃏 <b>КАРТЫ</b> ({len(cards)})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_starter_picker(target: Message | CallbackQuery, page: int = 0):
    cards = await db.list_cards()
    st_id = cfg_int("starter_card_id")
    cur_c = await db.get_card(st_id) if st_id > 0 else None
    per = 7
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="❌ Без стартового", callback_data="ast:set:0")]]
    if cur_c:
        rows.append([InlineKeyboardButton(text="📨 Выдать всем без карт", callback_data="ast:give_empty")])
    for c in cards[page * per : (page + 1) * per]:
        rows.append([InlineKeyboardButton(text=f"{'✅ ' if c['id'] == st_id else ''}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"ast:set:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"ast:list:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"ast:list:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К картам", callback_data="adm:cards:0")]])
    await render_view(target, f"🎁 <b>СТАРТОВЫЙ ЮНИТ</b>: {esc(cur_c['name']) if cur_c else 'Нет'}", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("ast:list:"))
async def cb_ast_list(cb: CallbackQuery):
    await render_adm_starter_picker(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("ast:set:"))
async def cb_ast_set(cb: CallbackQuery):
    await db.set_setting("starter_card_id", cb.data.split(":")[2])
    await render_adm_starter_picker(cb, 0)
    await cb.answer("✅ Обновлено!")


@router.callback_query(F.data == "ast:give_empty")
async def cb_ast_give_empty(cb: CallbackQuery):
    sid = cfg_int("starter_card_id")
    if sid <= 0:
        return
    empty_uids = await db.get_users_without_cards()
    for uid in empty_uids:
        inv_id, _ = await db.give_card(uid, sid)
        await db.set_equip_slot(uid, inv_id, 1)
    await cb.answer(f"✅ Выдано {len(empty_uids)} игрокам!", show_alert=True)


@router.callback_query(F.data.startswith("adm:cards:"))
async def cb_adm_cards(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_cards"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_cards(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "ac:new")
async def cb_ac_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(CardFSM.name)
    await cb.message.answer("🃏 Введите <b>название</b> карты:")
    await cb.answer()


@router.message(CardFSM.name)
async def fsm_ac_name(m: Message, state: FSMContext):
    await state.update_data(name=(m.text or "").strip())
    await state.set_state(CardFSM.faction)
    await m.answer("🏷 Фракция:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=v, callback_data=f"acf:{k}")] for k, v in FACTIONS.items()]))


@router.callback_query(CardFSM.faction, F.data.startswith("acf:"))
async def fsm_ac_fac(cb: CallbackQuery, state: FSMContext):
    fac = cb.data.split(":")[1]
    await state.update_data(faction=fac, hide_from_ai=1 if fac in ("skibidi", "astro", "infected") else 0)
    await state.set_state(CardFSM.rarity)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{r['emoji']} {r['name']}", callback_data=f"acrar:{r['key']}")] for r in sorted_rarities()])
    await render_view(cb, "🌟 Выберите Rarity:", kb)
    await cb.answer()


async def _render_create_cls_picker(target: Message | CallbackQuery, selected: List[str]):
    sel_txt = ", ".join(selected) if selected else "<i>ничего</i>"
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if k in selected else '⬜ '}{ico} {k} — {desc[:26]}", callback_data=f"acc:t:{k}")] for k, (ico, desc) in CARD_CLASSES.items()]
    if selected:
        rows.append([InlineKeyboardButton(text=f"➡️ Готово ({len(selected)} кл.)", callback_data="acc:done")])
    await render_view(target, f"⚔️ <b>Выберите классы:</b> {esc(sel_txt)}", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(CardFSM.rarity, F.data.startswith("acrar:"))
async def fsm_ac_rar(cb: CallbackQuery, state: FSMContext):
    await state.update_data(rarity=cb.data.split(":")[1], cls_list=[])
    await state.set_state(CardFSM.cls)
    await _render_create_cls_picker(cb, [])
    await cb.answer()


@router.callback_query(CardFSM.cls, F.data.startswith("acc:t:"))
async def fsm_ac_cls_toggle(cb: CallbackQuery, state: FSMContext):
    cls = cb.data.split(":")[2]
    d = await state.get_data()
    sel = list(d.get("cls_list") or [])
    if cls in sel:
        sel.remove(cls)
    elif cls in CARD_CLASSES:
        sel.append(cls)
    await state.update_data(cls_list=sel)
    await _render_create_cls_picker(cb, sel)
    await cb.answer()


@router.callback_query(CardFSM.cls, F.data == "acc:done")
async def fsm_ac_cls_done(cb: CallbackQuery, state: FSMContext):
    sel = list((await state.get_data()).get("cls_list") or [])
    if not sel:
        await cb.answer("Выберите хотя бы 1 класс!", show_alert=True)
        return
    await state.update_data(class_type=", ".join(sel))
    await state.set_state(CardFSM.stats)
    await cb.message.answer("❤️⚔️ Введите <b>HP</b> и <b>ATK</b> через пробел (напр. <code>250 75</code>):")
    await cb.answer()


@router.message(CardFSM.stats)
async def fsm_ac_stats(m: Message, state: FSMContext):
    p = (m.text or "").split()
    try:
        hp, atk = int(p[0]), int(p[1])
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>250 75</code>")
        return
    await state.update_data(hp=hp, atk=atk)
    if has_class((await state.get_data()).get("class_type", ""), "Booster"):
        await state.set_state(CardFSM.boost)
        await m.answer("✨ Введите множители <b>ATK</b> и <b>HP</b> баффа (напр. <code>1.25 1.15</code>):")
    else:
        await state.set_state(CardFSM.desc)
        await m.answer("📝 Введите описание (или <code>-</code>):")


@router.message(CardFSM.boost)
async def fsm_ac_boost(m: Message, state: FSMContext):
    p = (m.text or "").split()
    try:
        await state.update_data(booster_dmg_mult=parse_float(p[0]), booster_hp_mult=parse_float(p[1]))
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>1.25 1.15</code>")
        return
    await state.set_state(CardFSM.desc)
    await m.answer("📝 Введите описание (или <code>-</code>):")


@router.message(CardFSM.desc)
async def fsm_ac_desc(m: Message, state: FSMContext):
    t = (m.text or "").strip()
    await state.update_data(description="" if t == "-" else t)
    await state.set_state(CardFSM.photo)
    await m.answer("🖼 Отправьте фото карты (или <code>-</code>):")


@router.message(CardFSM.photo)
async def fsm_ac_photo(m: Message, state: FSMContext):
    await state.update_data(photo_id=m.photo[-1].file_id if m.photo else "")
    d = await state.get_data()
    cid = await db.create_card(d)
    await db.log_admin(m.from_user.id, f"Создал карту #{cid} {d['name']}")
    await state.clear()
    await render_adm_card_editor(m, cid, 0)


async def render_adm_card_editor(target: Message | CallbackQuery, cid: int, page: int):
    c = await db.get_card(cid)
    if not c:
        await render_adm_cards(target, page)
        return
    fake = {**c, "level": 1, "xp": 0, "is_shiny": 0, "is_infected": 0, "serial_number": 0, "sign_type": "none", "signed_by": "", "equip_slot": 0}
    ai_st = "Скрыта от ИИ" if c["hide_from_ai"] else "Враг ИИ"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Имя", callback_data=f"ac:f:{cid}:name:{page}"), InlineKeyboardButton(text="🖼 Фото", callback_data=f"ac:f:{cid}:photo_id:{page}")],
        [InlineKeyboardButton(text="❤️ HP", callback_data=f"ac:f:{cid}:hp:{page}"), InlineKeyboardButton(text="⚔️ ATK", callback_data=f"ac:f:{cid}:atk:{page}")],
        [InlineKeyboardButton(text="🌟 Rarity", callback_data=f"ac:rarm:{cid}:{page}"), InlineKeyboardButton(text="🎯 Классы", callback_data=f"ac:clsm:{cid}:{page}")],
        [InlineKeyboardButton(text="📝 Описание", callback_data=f"ac:f:{cid}:description:{page}"), InlineKeyboardButton(text="✨ Buff", callback_data=f"ac:f:{cid}:boost:{page}")],
        [InlineKeyboardButton(text=f"🤖 ИИ: {ai_st}", callback_data=f"ac:ai:{cid}:{page}"), InlineKeyboardButton(text="🗑 Удалить", callback_data=f"ac:del:{cid}:{page}")],
        [InlineKeyboardButton(text="🔙 К картам", callback_data=f"adm:cards:{page}")],
    ])
    await render_view(target, f"🛠 <b>КАРТА #{cid}</b> ({ai_st})\n" + format_card_info(fake), kb, photo=c.get("photo_id") or None)


async def render_adm_card_cls_picker(target: Message | CallbackQuery, cid: int, page: int):
    c = await db.get_card(cid)
    if not c:
        return
    sel = parse_card_classes(c["class_type"])
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if k in sel else '⬜ '}{ico} {k} — {desc[:26]}", callback_data=f"ac:clst:{cid}:{k}:{page}")] for k, (ico, desc) in CARD_CLASSES.items()]
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data=f"ac:ed:{cid}:{page}")])
    await render_view(target, f"🎯 <b>КЛАССЫ #{cid} {esc(c['name'])}</b>\nНадето: <b>{esc(format_classes_label(sel))}</b>", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_card_rar_picker(target: Message | CallbackQuery, cid: int, page: int):
    c = await db.get_card(cid)
    if not c:
        return
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if r['key'] == c['rarity'] else ''}{r['emoji']} {r['name']}", callback_data=f"ac:rset:{cid}:{r['key']}:{page}")] for r in sorted_rarities()]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"ac:ed:{cid}:{page}")])
    await render_view(target, f"🌟 <b>RARITY #{cid} {esc(c['name'])}</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("ac:clsm:"))
async def cb_ac_clsm(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await render_adm_card_cls_picker(cb, int(cid_s), int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("ac:clst:"))
async def cb_ac_clst(cb: CallbackQuery):
    _, _, cid_s, cls_name, p_s = cb.data.split(":")
    cid, page = int(cid_s), int(p_s)
    c = await db.get_card(cid)
    if not c or cls_name not in CARD_CLASSES:
        return
    cur = parse_card_classes(c["class_type"])
    if cls_name in cur:
        if len(cur) <= 1:
            await cb.answer("Должен остаться хотя бы 1 класс!", show_alert=True)
            return
        cur.remove(cls_name)
    else:
        cur.append(cls_name)
    await db.update_card(cid, class_type=", ".join(cur))
    await render_adm_card_cls_picker(cb, cid, page)
    await cb.answer()


@router.callback_query(F.data.startswith("ac:rarm:"))
async def cb_ac_rarm(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await render_adm_card_rar_picker(cb, int(cid_s), int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("ac:rset:"))
async def cb_ac_rset(cb: CallbackQuery):
    _, _, cid_s, r_key, p_s = cb.data.split(":")
    await db.update_card(int(cid_s), rarity=r_key)
    await render_adm_card_editor(cb, int(cid_s), int(p_s))
    await cb.answer("✅ Обновлено!")


@router.callback_query(F.data.startswith("ac:ed:"))
async def cb_ac_ed(cb: CallbackQuery):
    _, _, c, p = cb.data.split(":")
    await render_adm_card_editor(cb, int(c), int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("ac:ai:"))
async def cb_ac_ai(cb: CallbackQuery):
    _, _, c, p = cb.data.split(":")
    card = await db.get_card(int(c))
    await db.update_card(int(c), hide_from_ai=0 if card["hide_from_ai"] else 1)
    await render_adm_card_editor(cb, int(c), int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("ac:f:"))
async def cb_ac_f(cb: CallbackQuery, state: FSMContext):
    _, _, c, fld, p = cb.data.split(":")
    await state.set_state(CardFSM.edit_val)
    await state.update_data(cid=int(c), fld=fld, page=int(p))
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:")
    await cb.answer()


@router.message(CardFSM.edit_val)
async def fsm_ac_ed_val(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    cid, fld, page = d["cid"], d["fld"], d["page"]
    try:
        if fld == "photo_id":
            await db.update_card(cid, photo_id=m.photo[-1].file_id if m.photo else "")
        elif fld == "boost":
            parts = (m.text or "").split()
            await db.update_card(cid, booster_dmg_mult=parse_float(parts[0]), booster_hp_mult=parse_float(parts[1]))
        elif fld in ("hp", "atk"):
            await db.update_card(cid, **{fld: int((m.text or "").strip())})
        else:
            raw = (m.text or "").strip()
            await db.update_card(cid, **{fld: "" if (fld == "description" and raw == "-") else raw})
    except (ValueError, IndexError):
        await m.answer("❌ Неверное значение.")
        return
    await render_adm_card_editor(m, cid, page)


@router.callback_query(F.data.startswith("ac:del:"))
async def cb_ac_del(cb: CallbackQuery):
    _, _, c, p = cb.data.split(":")
    await db.delete_card(int(c))
    await cb.answer("🗑 Удалено!", show_alert=True)
    await render_adm_cards(cb, int(p))


# --- ВАЛЮТЫ, КРЕЙТЫ, БУСТЫ, НАСТРОЙКИ ---

async def render_adm_currencies(target: Message | CallbackQuery):
    curs = await db.list_currencies()
    rows = [[InlineKeyboardButton(text="➕ Создать валюту", callback_data="acu:new")]]
    for c in curs:
        dr = f"🟢 {fmt_pct(c['drop_chance'])}% ({c['drop_min']}-{c['drop_max']})" if c["drop_in_battles"] else "🔴 без дропа"
        rows.append([InlineKeyboardButton(text=f"🪙 {c['name']} | {dr}", callback_data=f"acu:ed:{c['id']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"🪙 <b>ВАЛЮТЫ</b> ({len(curs)})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_currency_editor(target: Message | CallbackQuery, cid: int):
    c = await db.get_currency(cid)
    if not c:
        await render_adm_currencies(target)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔴 Выкл дроп" if c["drop_in_battles"] else "🟢 Вкл дроп", callback_data=f"acu:tgl:{cid}"), InlineKeyboardButton(text="🎲 Шанс/кол-во", callback_data=f"acu:cfg:{cid}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"acu:del:{cid}"), InlineKeyboardButton(text="🔙 К валютам", callback_data="adm:cur")],
    ])
    await render_view(target, f"🪙 <b>{esc(c['name'])}</b> | Дроп: {'ВКЛ' if c['drop_in_battles'] else 'ВЫКЛ'} ({fmt_pct(c['drop_chance'])}%, {c['drop_min']}–{c['drop_max']})", kb)


@router.callback_query(F.data == "adm:cur")
async def cb_adm_cur(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_currencies"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_currencies(cb)
    await cb.answer()


@router.callback_query(F.data == "acu:new")
async def cb_acu_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(CurFSM.name)
    await cb.message.answer("🪙 Название валюты:")
    await cb.answer()


@router.message(CurFSM.name)
async def fsm_acu_name(m: Message, state: FSMContext):
    await state.clear()
    try:
        await db.create_currency((m.text or "").strip())
        await render_adm_currencies(m)
    except Exception:
        await m.answer("❌ Уже существует.")


@router.callback_query(F.data.startswith("acu:ed:"))
async def cb_acu_ed(cb: CallbackQuery):
    await render_adm_currency_editor(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("acu:tgl:"))
async def cb_acu_tgl(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    c = await db.get_currency(cid)
    if c:
        await db.update_currency(cid, drop_in_battles=0 if c["drop_in_battles"] else 1)
    await render_adm_currency_editor(cb, cid)
    await cb.answer()


@router.callback_query(F.data.startswith("acu:cfg:"))
async def cb_acu_cfg(cb: CallbackQuery, state: FSMContext):
    await state.set_state(CurFSM.drop_cfg)
    await state.update_data(cid=int(cb.data.split(":")[2]))
    await cb.message.answer("🎲 <code>шанс% мин макс</code>:")
    await cb.answer()


@router.message(CurFSM.drop_cfg)
async def fsm_acu_cfg(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    p = (m.text or "").split()
    try:
        ch, mn, mx = parse_float(p[0]), int(p[1]), int(p[2])
        if not (0.0 <= ch <= 100.0) or mn < 1 or mx < mn:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>5% 1 5</code>")
        return
    await db.update_currency(d["cid"], drop_chance=ch, drop_min=mn, drop_max=mx, drop_in_battles=1)
    await render_adm_currency_editor(m, d["cid"])


@router.callback_query(F.data.startswith("acu:del:"))
async def cb_acu_del(cb: CallbackQuery):
    await db.delete_currency(int(cb.data.split(":")[2]))
    await cb.answer("🗑 Удалено!", show_alert=True)
    await render_adm_currencies(cb)


async def render_adm_crates(target: Message | CallbackQuery):
    crates = await db.list_crates()
    curs = {c["id"]: c["name"] for c in await db.list_currencies()}
    tg_cid = cfg_int("tg_crate_id")
    rows = [[InlineKeyboardButton(text="➕ Создать Крейт", callback_data="acr:new")]]
    for c in crates:
        cn = "💰" if c["currency_id"] == 0 else ("💎" if c["currency_id"] == -1 else curs.get(c["currency_id"], "💰"))
        rows.append([InlineKeyboardButton(text=f"{'🟢' if c['active'] else '🔴'} {c['name']}{' 🦃' if c['id'] == tg_cid else ''} ({c['price']} {cn})", callback_data=f"acr:ed:{c['id']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"📦 <b>КРЕЙТЫ</b> ({len(crates)})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_crate_editor(target: Message | CallbackQuery, cid: int):
    c = await db.get_crate(cid)
    if not c:
        await render_adm_crates(target)
        return
    cur_obj = await db.get_currency(c["currency_id"]) if c["currency_id"] else None
    cur_name = cur_obj["name"] if cur_obj else "💰 Монеты"
    all_c = {str(x["id"]): x for x in await db.list_cards()}
    cmap = c["cards"]
    tot_w = sum(float(v) for v in cmap.values() if float(v) > 0)
    lines = [f"📦 <b>КРЕЙТ #{cid}: {esc(c['name'])}</b>", f"Статус: {'🟢' if c['active'] else '🔴'} | Цена: <b>{c['price']} {esc(cur_name)}</b>", ""]
    for k, w in sorted(cmap.items(), key=lambda kv: float(kv[1]), reverse=True):
        co = all_c.get(str(k))
        lines.append(f"• {get_rarity(co['rarity'])['emoji'] if co else '❓'} <b>{esc(co['name']) if co else k}</b> — {fmt_pct(w)} ({fmt_pct(float(w) / tot_w * 100)}%)")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Название", callback_data=f"acre:f:{cid}:name"), InlineKeyboardButton(text="📝 Описание", callback_data=f"acre:f:{cid}:description")],
        [InlineKeyboardButton(text="💵 Цена", callback_data=f"acre:f:{cid}:price"), InlineKeyboardButton(text="🪙 Валюта", callback_data=f"acre:cur:{cid}")],
        [InlineKeyboardButton(text="🖼 Фото", callback_data=f"acre:f:{cid}:photo_id"), InlineKeyboardButton(text="🎲 Карты и шансы", callback_data=f"acre:cards:{cid}:0")],
        [InlineKeyboardButton(text="🔴 Выкл" if c["active"] else "🟢 Вкл", callback_data=f"acr:tgl:{cid}"), InlineKeyboardButton(text="🗑 Удалить", callback_data=f"acr:del:{cid}")],
        [InlineKeyboardButton(text="🔙 К крейтам", callback_data="adm:cr")],
    ])
    await render_view(target, "\n".join(lines), kb, photo=c.get("photo_id") or None)


async def render_adm_crate_cards(target: Message | CallbackQuery, cid: int, page: int = 0):
    c = await db.get_crate(cid)
    if not c:
        return
    all_c = {str(x["id"]): x for x in await db.list_cards()}
    items = sorted(c["cards"].items(), key=lambda kv: float(kv[1]), reverse=True)
    tot_w = sum(float(v) for _, v in items if float(v) > 0)
    per = 7
    tp = max(1, (len(items) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Добавить карту", callback_data=f"acre:cadd:{cid}:0")]]
    for k, w in items[page * per : (page + 1) * per]:
        co = all_c.get(str(k))
        pct = (float(w) / tot_w * 100.0) if tot_w > 0 else 0.0
        rows.append([
            InlineKeyboardButton(text=f"{get_rarity(co['rarity'])['emoji'] if co else '❓'} {(co['name'] if co else k)[:14]} | {fmt_pct(w)} ({fmt_pct(pct)}%)", callback_data=f"acre:cw:{cid}:{k}"),
            InlineKeyboardButton(text="🗑", callback_data=f"acre:cdel:{cid}:{k}:{page}"),
        ])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"acre:cards:{cid}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"acre:cards:{cid}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К крейту", callback_data=f"acr:ed:{cid}")]])
    await render_view(target, f"🎲 <b>КАРТЫ В «{esc(c['name'])}»</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_crate_add_card(target: Message | CallbackQuery, cid: int, page: int = 0):
    c = await db.get_crate(cid)
    if not c:
        return
    cards = await db.list_cards()
    per = 10
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows, row = [], []
    for card in cards[page * per : (page + 1) * per]:
        mark = "✅ " if str(card["id"]) in c["cards"] else ""
        row.append(InlineKeyboardButton(text=f"{mark}{get_rarity(card['rarity'])['emoji']}{card['name'][:12]}", callback_data=f"acre:cw:{cid}:{card['id']}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"acre:cadd:{cid}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"acre:cadd:{cid}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К составу", callback_data=f"acre:cards:{cid}:0")]])
    await render_view(target, f"➕ <b>Добавить карту в «{esc(c['name'])}»</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:cr")
async def cb_adm_cr(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_crates"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_crates(cb)
    await cb.answer()


@router.callback_query(F.data == "acr:new")
async def cb_acr_new(cb: CallbackQuery, state: FSMContext):
    await state.set_state(CrateFSM.name)
    await state.update_data(cards={}, bpage=0)
    await cb.message.answer("📦 Название крейта:")
    await cb.answer()


@router.message(CrateFSM.name)
async def fsm_acr_name(m: Message, state: FSMContext):
    await state.update_data(name=(m.text or "").strip())
    await state.set_state(CrateFSM.curr)
    curs = await db.list_currencies()
    rows = [[InlineKeyboardButton(text="💰 Монеты", callback_data="acrc:0"), InlineKeyboardButton(text="💎 Gems", callback_data="acrc:-1")]] + [[InlineKeyboardButton(text=c["name"], callback_data=f"acrc:{c['id']}")] for c in curs]
    await m.answer("🪙 Валюта крейта:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(CrateFSM.curr, F.data.startswith("acrc:"))
async def fsm_acr_cur(cb: CallbackQuery, state: FSMContext):
    await state.update_data(currency_id=int(cb.data.split(":")[1]))
    await state.set_state(CrateFSM.price)
    await cb.message.answer("💵 <code>цена | описание</code>:")
    await cb.answer()


@router.message(CrateFSM.price)
async def fsm_acr_price(m: Message, state: FSMContext):
    p = (m.text or "").split("|", 1)
    try:
        pr = int(p[0].strip())
    except ValueError:
        await m.answer("❌ Пример: <code>250 | Описание</code>")
        return
    await state.update_data(price=pr, desc=p[1].strip() if len(p) > 1 else "")
    await state.set_state(CrateFSM.photo)
    await m.answer("🖼 Фото крейта (или <code>-</code>):")


@router.message(CrateFSM.photo)
async def fsm_acr_photo(m: Message, state: FSMContext):
    await state.update_data(photo_id=m.photo[-1].file_id if m.photo else "")
    await _show_cr_builder(m, state, 0)


async def _show_cr_builder(target: Message | CallbackQuery, state: FSMContext, page: Optional[int] = None):
    d = await state.get_data()
    page = int(d.get("bpage", 0)) if page is None else page
    await state.update_data(bpage=page)
    cmap = d.get("cards", {})
    all_c = await db.list_cards()
    per = 10
    tp = max(1, (len(all_c) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows, row = [], []
    for c in all_c[page * per : (page + 1) * per]:
        mark = "✅ " if str(c["id"]) in cmap else ""
        row.append(InlineKeyboardButton(text=f"{mark}{c['name'][:13]}", callback_data=f"acrb:c:{c['id']}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"acrb:p:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"acrb:p:{page + 1}"))
    rows.append(nav)
    if cmap:
        rows.append([InlineKeyboardButton(text="💾 Сохранить Крейт", callback_data="acrb:save")])
    await state.set_state(CrateFSM.builder)
    await render_view(target, f"📦 <b>Состав «{esc(d['name'])}»</b> (выбрано {len(cmap)}):", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(CrateFSM.builder, F.data.startswith("acrb:p:"))
async def cb_acrb_p(cb: CallbackQuery, state: FSMContext):
    await _show_cr_builder(cb, state, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(CrateFSM.builder, F.data.startswith("acrb:c:"))
async def cb_acrb_c(cb: CallbackQuery, state: FSMContext):
    await state.update_data(sel_c=cb.data.split(":")[2])
    await state.set_state(CrateFSM.weight)
    await cb.message.answer("⚖️ Вес / шанс:")
    await cb.answer()


@router.message(CrateFSM.weight)
async def fsm_acrb_w(m: Message, state: FSMContext):
    try:
        w = parse_float(m.text)
        if w <= 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ Число > 0.")
        return
    d = await state.get_data()
    cm = dict(d.get("cards", {}))
    cm[d["sel_c"]] = w
    await state.update_data(cards=cm)
    await _show_cr_builder(m, state)


@router.callback_query(CrateFSM.builder, F.data == "acrb:save")
async def cb_acrb_save(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    cid = await db.create_crate(d["name"], d["desc"], d["currency_id"], d["price"], d["cards"], d["photo_id"])
    await state.clear()
    await render_adm_crate_editor(cb, cid)
    await cb.answer("✅ Создан!")


@router.callback_query(F.data.startswith("acr:ed:"))
async def cb_acr_ed(cb: CallbackQuery):
    await render_adm_crate_editor(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("acr:tgl:"))
async def cb_acr_tgl(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    c = await db.get_crate(cid)
    if c:
        await db.update_crate(cid, active=0 if c["active"] else 1)
    await render_adm_crate_editor(cb, cid)
    await cb.answer()


@router.callback_query(F.data.startswith("acr:del:"))
async def cb_acr_del(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    if cfg_int("tg_crate_id") == cid:
        await db.set_setting("tg_crate_id", "0")
    await db.delete_crate(cid)
    await cb.answer("🗑 Удалён!", show_alert=True)
    await render_adm_crates(cb)


@router.callback_query(F.data.startswith("acre:f:"))
async def cb_acre_f(cb: CallbackQuery, state: FSMContext):
    _, _, cid_s, fld = cb.data.split(":")
    await state.set_state(CrateFSM.edit_field)
    await state.update_data(cid=int(cid_s), fld=fld)
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:")
    await cb.answer()


@router.message(CrateFSM.edit_field)
async def fsm_acre_f_save(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    cid, fld = d["cid"], d["fld"]
    try:
        if fld == "photo_id":
            val: Any = m.photo[-1].file_id if m.photo else ""
        elif fld == "price":
            val = max(1, int((m.text or "").strip()))
        else:
            t = (m.text or "").strip()
            val = "" if (fld == "description" and t == "-") else t
    except ValueError:
        await m.answer("❌ Неверный формат.")
        return
    await db.update_crate(cid, **{fld: val})
    await render_adm_crate_editor(m, cid)


@router.callback_query(F.data.startswith("acre:cur:"))
async def cb_acre_cur(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    curs = await db.list_currencies()
    rows = [[InlineKeyboardButton(text="💰 Монеты", callback_data=f"acre:setcur:{cid}:0"), InlineKeyboardButton(text="💎 Gems", callback_data=f"acre:setcur:{cid}:-1")]] + [[InlineKeyboardButton(text=cur["name"], callback_data=f"acre:setcur:{cid}:{cur['id']}")] for cur in curs]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"acr:ed:{cid}")])
    await render_view(cb, "🪙 Валюта:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("acre:setcur:"))
async def cb_acre_setcur(cb: CallbackQuery):
    _, _, cid_s, cur_s = cb.data.split(":")
    await db.update_crate(int(cid_s), currency_id=int(cur_s))
    await render_adm_crate_editor(cb, int(cid_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acre:cards:"))
async def cb_acre_cards(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await render_adm_crate_cards(cb, int(cid_s), int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acre:cadd:"))
async def cb_acre_cadd(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await render_adm_crate_add_card(cb, int(cid_s), int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acre:cw:"))
async def cb_acre_cw(cb: CallbackQuery, state: FSMContext):
    _, _, cid_s, card_s = cb.data.split(":")
    await state.set_state(CrateFSM.edit_weight)
    await state.update_data(cid=int(cid_s), card_id=str(card_s))
    await cb.message.answer("⚖️ Вес/шанс (<code>0</code> — убрать):")
    await cb.answer()


@router.message(CrateFSM.edit_weight)
async def fsm_acre_cw_save(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    cid, card_s = d["cid"], d["card_id"]
    try:
        w = parse_float(m.text)
        if w < 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ >= 0.")
        return
    c = await db.get_crate(cid)
    if not c:
        return
    cmap = dict(c["cards"])
    if w == 0:
        cmap.pop(card_s, None)
    else:
        cmap[card_s] = w
    await db.update_crate(cid, cards=cmap)
    await render_adm_crate_cards(m, cid, 0)


@router.callback_query(F.data.startswith("acre:cdel:"))
async def cb_acre_cdel(cb: CallbackQuery):
    _, _, cid_s, card_s, p_s = cb.data.split(":")
    c = await db.get_crate(int(cid_s))
    if c:
        cmap = dict(c["cards"])
        cmap.pop(card_s, None)
        await db.update_crate(int(cid_s), cards=cmap)
    await render_adm_crate_cards(cb, int(cid_s), int(p_s))
    await cb.answer()


# --- БУСТЫ И 42 НАСТРОЙКИ БАЛАНСА ---

async def render_adm_events(target: Message | CallbackQuery):
    lm, ls, cm, cs = get_active_events()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🍀 Запустить Luck", callback_data="aev:luck"), InlineKeyboardButton(text="💰 Запустить Coins", callback_data="aev:coin")],
        [InlineKeyboardButton(text="🛑 Остановить бусты", callback_data="aev:stop")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, f"🎉 <b>БУСТЫ</b>\n🍀 Luck: <b>x{lm}</b> ({ls // 60}м)\n💰 Coins: <b>x{cm}</b> ({cs // 60}м)", kb)


@router.callback_query(F.data == "adm:ev")
async def cb_adm_ev(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_events(cb)
    await cb.answer()


@router.callback_query(F.data == "aev:stop")
async def cb_aev_stop(cb: CallbackQuery):
    await db.set_setting("luck_event_end", "0")
    await db.set_setting("coin_event_end", "0")
    await render_adm_events(cb)
    await cb.answer("🛑 Остановлено!")


@router.callback_query(F.data.in_({"aev:luck", "aev:coin"}))
async def cb_aev_start(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.ev_cfg)
    await state.update_data(ev_type=cb.data.split(":")[1])
    await cb.message.answer("🎉 <code>множитель минуты</code> (напр. <code>2 60</code>):")
    await cb.answer()


@router.message(AdminFSM.ev_cfg)
async def fsm_aev_save(m: Message, state: FSMContext, bot: Bot):
    d = await state.get_data()
    await state.clear()
    p = (m.text or "").split()
    try:
        mult, mins = parse_float(p[0]), int(p[1])
        if mult < 1.0 or mins <= 0:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>2 60</code>")
        return
    end_ts = str(int(time.time()) + mins * 60)
    if d["ev_type"] == "luck":
        await db.set_setting("luck_event_mult", str(mult))
        await db.set_setting("luck_event_end", end_ts)
        ann = f"🍀 <b>ГЛОБАЛЬНЫЙ БУСТ УДАЧИ x{mult}</b> на {mins} мин.!"
    else:
        await db.set_setting("coin_event_mult", str(mult))
        await db.set_setting("coin_event_end", end_ts)
        ann = f"💰 <b>ГЛОБАЛЬНЫЙ БУСТ МОНЕТ x{mult}</b> на {mins} мин.!"
    await m.answer("✅ Буст запущен!")
    for uid in await db.get_active_uids():
        try:
            await bot.send_message(uid, ann)
            await asyncio.sleep(0.03)
        except Exception:
            pass


async def render_adm_settings(target: Message | CallbackQuery, page: int = 0):
    keys = list(SETTING_META.keys())
    per = 7
    tp = max(1, (len(keys) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows = [[InlineKeyboardButton(text=f"{SETTING_META[k][0]}: {GAME_SETTINGS.get(k, DEFAULT_SETTINGS[k])}", callback_data=f"aset:{k}:{page}")] for k in keys[page * per : (page + 1) * per]]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:set:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:set:{page + 1}"))
    rows.extend([
        nav,
        [InlineKeyboardButton(text="🔄 Сбросить к стандарту v3.2", callback_data="aset_reset")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, f"🎛 <b>НАСТРОЙКИ БАЛАНСА ({len(keys)} параметров)</b> — стр. {page + 1}/{tp}", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("adm:set:"))
async def cb_adm_set(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_settings(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "aset_reset")
async def cb_aset_reset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        return
    for k in SETTING_META:
        await db.set_setting(k, DEFAULT_SETTINGS[k])
    await cb.answer("✅ Сброшено!", show_alert=True)
    await render_adm_settings(cb, 0)


@router.callback_query(F.data.startswith("aset:"))
async def cb_aset(cb: CallbackQuery, state: FSMContext):
    _, k, p = cb.data.split(":")
    title, vt, mn, mx = SETTING_META[k]
    await state.set_state(AdminFSM.set_val)
    await state.update_data(k=k, p=int(p))
    await cb.message.answer(f"🎛 <b>{title}</b>\nТекущее: <code>{GAME_SETTINGS.get(k, DEFAULT_SETTINGS[k])}</code>\nНовое ({vt}, {mn}..{mx}):")
    await cb.answer()


@router.message(AdminFSM.set_val)
async def fsm_aset(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    k, p = d["k"], d["p"]
    _, vt, mn, mx = SETTING_META[k]
    try:
        num = int(parse_float(m.text)) if vt == "int" else parse_float(m.text)
        if not (mn <= num <= mx):
            raise ValueError
    except ValueError:
        await m.answer(f"❌ От {mn} до {mx}.")
        return
    await db.set_setting(k, str(num))
    await render_adm_settings(m, p)


# --- АДМИН: ИГРОКИ (+ ВЫДАЧА 🎫 ГЕЙМПАССОВ И 💎 GEMS) ---

@router.callback_query(F.data == "adm:users")
async def cb_adm_u(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.find_u)
    await cb.message.answer("👥 Введите <b>@username</b> или <b>ID</b> игрока:")
    await cb.answer()


@router.message(AdminFSM.find_u)
async def fsm_adm_u(m: Message, state: FSMContext):
    await state.clear()
    u = await db.find_user(m.text or "")
    if not u:
        await m.answer("❌ Не найден.")
        return
    await render_adm_user_card(m, u["user_id"])


async def render_adm_user_card(target: Message | CallbackQuery, t_uid: int):
    u = await db.get_user(t_uid)
    txt = await build_profile_text(u, False) + f"\n\n🚫 Бан: <b>{'ДА' if u['is_banned'] else 'НЕТ'}</b>"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 +/- Монеты", callback_data=f"au:c:{t_uid}"), InlineKeyboardButton(text="💎 +/- Gems", callback_data=f"au:g:{t_uid}")],
        [InlineKeyboardButton(text="🏆 +/- Кубки", callback_data=f"au:tr:{t_uid}"), InlineKeyboardButton(text="🪙 Валюта", callback_data=f"au:cur:{t_uid}")],
        [InlineKeyboardButton(text="🎁 Выдать Карту", callback_data=f"au:gc:{t_uid}:0"), InlineKeyboardButton(text="🎫 Выдать Геймпасс", callback_data=f"au:gp:{t_uid}")],
        [InlineKeyboardButton(text="🦠 +5 Паразитов", callback_data=f"au:p:elite:{t_uid}"), InlineKeyboardButton(text="✅ Разбан" if u["is_banned"] else "🚫 Бан", callback_data=f"au:ban:{t_uid}")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data.startswith("au:gp:"))
async def cb_au_gp(cb: CallbackQuery):
    t = int(cb.data.split(":")[2])
    rows = [[InlineKeyboardButton(text=f"🎫 Выдать ваучер {title}", callback_data=f"au:gpdo:{t}:{pk}")] for pk, (title, _, _) in GAMEPASSES.items()]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"au:view:{t}")])
    await render_view(cb, f"🎫 Выдать ваучер Геймпасса игроку <code>{t}</code>:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("au:gpdo:"))
async def cb_au_gpdo(cb: CallbackQuery):
    _, _, t_s, pk = cb.data.split(":")
    t = int(t_s)
    if pk in GAMEPASSES:
        await db.give_voucher(t, pk)
        await db.log_admin(cb.from_user.id, f"Выдал ваучер {pk} игроку {t}")
        await cb.answer(f"✅ Выдан ваучер {GAMEPASSES[pk][0]}!", show_alert=True)
    await render_adm_user_card(cb, t)


@router.callback_query(F.data.startswith("au:view:"))
async def cb_au_view(cb: CallbackQuery):
    await render_adm_user_card(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("au:c:"))
async def cb_auc(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.u_coins)
    await state.update_data(t=int(cb.data.split(":")[2]))
    await cb.message.answer("💰 Сумма монет (+/-):")
    await cb.answer()


@router.message(AdminFSM.u_coins)
async def fsm_auc(m: Message, state: FSMContext):
    t = (await state.get_data())["t"]
    await state.clear()
    try:
        await db.add_coins(t, int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Число.")
        return
    await render_adm_user_card(m, t)


@router.callback_query(F.data.startswith("au:g:"))
async def cb_aug(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_gems)
    await state.update_data(t=int(cb.data.split(":")[2]))
    await cb.message.answer("💎 Сумма Gems (+/-):")
    await cb.answer()


@router.message(TgAdminFSM.edit_gems)
async def fsm_aug(m: Message, state: FSMContext):
    t = (await state.get_data())["t"]
    await state.clear()
    try:
        await db.add_gems(t, int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Число.")
        return
    await render_adm_user_card(m, t)


@router.callback_query(F.data.startswith("au:tr:"))
async def cb_autr(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_trophies)
    await state.update_data(t=int(cb.data.split(":")[2]))
    await cb.message.answer("🏆 Изменение кубков (+/-):")
    await cb.answer()


@router.message(TgAdminFSM.edit_trophies)
async def fsm_autr(m: Message, state: FSMContext):
    t = (await state.get_data())["t"]
    await state.clear()
    try:
        await db.add_trophies(t, int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Число.")
        return
    await render_adm_user_card(m, t)


@router.callback_query(F.data.startswith("au:cur:"))
async def cb_au_cur(cb: CallbackQuery):
    t = int(cb.data.split(":")[2])
    curs = await db.list_currencies()
    rows = [[InlineKeyboardButton(text=c["name"], callback_data=f"au:cs:{t}:{c['id']}")] for c in curs]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"au:view:{t}")])
    await render_view(cb, "Валюта:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("au:cs:"))
async def cb_au_cs(cb: CallbackQuery, state: FSMContext):
    _, _, t, cid = cb.data.split(":")
    await state.set_state(CurFSM.give_amt)
    await state.update_data(t=int(t), cid=int(cid))
    await cb.message.answer("🔢 Сколько выдать (+/-)?")
    await cb.answer()


@router.message(CurFSM.give_amt)
async def fsm_au_cs(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    try:
        await db.add_user_currency(d["t"], d["cid"], int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Число.")
        return
    await render_adm_user_card(m, d["t"])


@router.callback_query(F.data.startswith("au:p:"))
async def cb_aup(cb: CallbackQuery):
    _, _, pk, t = cb.data.split(":")
    await db.add_parasite(int(t), "common", 5)
    await db.add_parasite(int(t), pk, 5)
    await cb.answer("✅ +5 паразитов!", show_alert=True)
    await render_adm_user_card(cb, int(t))


@router.callback_query(F.data.startswith("au:ban:"))
async def cb_auban(cb: CallbackQuery):
    t = int(cb.data.split(":")[2])
    if t == OWNER_ID:
        await cb.answer("Нельзя забанить владельца!", show_alert=True)
        return
    u = await db.get_user(t)
    await db.update_user(t, is_banned=0 if u["is_banned"] else 1)
    await render_adm_user_card(cb, t)
    await cb.answer()


@router.callback_query(F.data.startswith("au:gc:"))
async def cb_augc(cb: CallbackQuery):
    parts = cb.data.split(":")
    t, page = int(parts[2]), (int(parts[3]) if len(parts) > 3 else 0)
    cards = await db.list_cards()
    per = 10
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows = [[InlineKeyboardButton(text=f"#{c['id']} {c['name']}", callback_data=f"au:gdo:{t}:{c['id']}")] for c in cards[page * per : (page + 1) * per]]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"au:gc:{t}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"au:gc:{t}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 Назад", callback_data=f"au:view:{t}")]])
    await render_view(cb, f"🎁 Выдать карту <code>{t}</code>:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("au:gdo:"))
async def cb_augdo(cb: CallbackQuery):
    _, _, t, cid = cb.data.split(":")
    _, sn = await db.give_card(int(t), int(cid))
    await cb.answer(f"✅ Выдано!{f' [#{sn:04d}]' if sn else ''}", show_alert=True)
    await render_adm_user_card(cb, int(t))


# --- РАССЫЛКА, АДМИНЫ, ПАРТНЁРЫ, ТЕХРАБОТЫ, ЛОГИ ---

@router.callback_query(F.data == "adm:bcast")
async def cb_bcast(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "broadcast"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(AdminFSM.bcast)
    await cb.message.answer("📢 Отправьте сообщение для рассылки:")
    await cb.answer()


@router.message(AdminFSM.bcast)
async def fsm_bcast(m: Message, state: FSMContext):
    await state.clear()
    uids = await db.get_active_uids()
    ok = 0
    for uid in uids:
        try:
            await m.send_copy(uid)
            ok += 1
            await asyncio.sleep(0.04)
        except Exception:
            pass
    await m.answer(f"✅ Доставлено: <b>{ok}/{len(uids)}</b>")


async def render_admins(target: Message | CallbackQuery):
    adms = await db.list_admins()
    rows = [[InlineKeyboardButton(text="➕ Добавить админа", callback_data="aa:add")]]
    for a in adms:
        rows.append([InlineKeyboardButton(text=f"👮 {a['full_name'] or a['user_id']} ({a['user_id']})", callback_data=f"aa:ed:{a['user_id']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"👮 <b>АДМИНЫ</b> (Owner: <code>{OWNER_ID}</code>)", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_perms(target: Message | CallbackQuery, tid: int):
    p = await db.get_admin_perms(tid)
    rows = [[InlineKeyboardButton(text=f"{'✅' if p.get(k) else '❌'} {lbl}", callback_data=f"aa:t:{tid}:{k}")] for k, lbl in ADMIN_PERMS.items()]
    rows.extend([[InlineKeyboardButton(text="🗑 Снять", callback_data=f"aa:d:{tid}")], [InlineKeyboardButton(text="🔙 К списку", callback_data="adm:admins")]])
    await render_view(target, f"👮 <b>Права <code>{tid}</code></b>:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:admins")
async def cb_admins(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_admins"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_admins(cb)
    await cb.answer()


@router.callback_query(F.data == "aa:add")
async def cb_aa_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.add_adm)
    await cb.message.answer("👮 ID или @username:")
    await cb.answer()


@router.message(AdminFSM.add_adm)
async def fsm_aa_add(m: Message, state: FSMContext):
    await state.clear()
    u = await db.find_user(m.text or "")
    tid = u["user_id"] if u else (int(m.text.strip()) if (m.text or "").strip().isdigit() else 0)
    if not tid or tid == OWNER_ID:
        await m.answer("❌ Неверный ID.")
        return
    await db.add_admin(tid, m.from_user.id)
    await render_adm_perms(m, tid)


@router.callback_query(F.data.startswith("aa:ed:"))
async def cb_aa_ed(cb: CallbackQuery):
    await render_adm_perms(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("aa:t:"))
async def cb_aa_t(cb: CallbackQuery):
    _, _, t, k = cb.data.split(":")
    await db.toggle_admin_perm(int(t), k)
    await render_adm_perms(cb, int(t))
    await cb.answer()


@router.callback_query(F.data.startswith("aa:d:"))
async def cb_aa_d(cb: CallbackQuery):
    await db.remove_admin(int(cb.data.split(":")[2]))
    await cb.answer("🗑 Снят!", show_alert=True)
    await render_admins(cb)


@router.callback_query(F.data == "adm:sgn")
async def cb_adm_sgn(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_admins"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    sgns = await db.list_signers()
    rows = [[InlineKeyboardButton(text="➕ Добавить Партнёра", callback_data="asg:add")]] + [
        [InlineKeyboardButton(text=f"❌ {s['full_name'] or s['user_id']}", callback_data=f"asg:d:{s['user_id']}")] for s in sgns
    ] + [[InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]]
    await render_view(cb, "🤝 <b>ПАРТНЁРЫ-СИГНЕРЫ</b> (+5% ATK/HP):", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data == "asg:add")
async def cb_asg_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.add_sgn)
    await cb.message.answer("🤝 ID или @username Партнёра:")
    await cb.answer()


@router.message(AdminFSM.add_sgn)
async def fsm_asg_add(m: Message, state: FSMContext):
    await state.clear()
    u = await db.find_user(m.text or "")
    tid = u["user_id"] if u else (int(m.text.strip()) if (m.text or "").strip().isdigit() else 0)
    if not tid:
        await m.answer("❌ Не найден.")
        return
    await db.set_signer(tid, "partner", m.from_user.id)
    await m.answer(f"✅ Партнёр <code>{tid}</code> добавлен!")


@router.callback_query(F.data.startswith("asg:d:"))
async def cb_asg_d(cb: CallbackQuery):
    await db.remove_signer(int(cb.data.split(":")[2]))
    await cb.answer("Снят!", show_alert=True)
    await cb_adm_sgn(cb)


@router.callback_query(F.data == "adm:maint")
async def cb_maint(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_admins"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    nxt = "0" if GAME_SETTINGS.get("maintenance") == "1" else "1"
    await db.set_setting("maintenance", nxt)
    await cb.answer("🛠 Техработы ВКЛ" if nxt == "1" else "🟢 ВЫКЛ", show_alert=True)
    await render_admin_home(cb, cb.from_user.id)


@router.callback_query(F.data == "adm:logs")
async def cb_logs(cb: CallbackQuery):
    lgs = await db.get_admin_logs(15)
    lines = ["📋 <b>ЛОГИ АДМИНОВ</b>", "━━━━━━━━━━━━━━━━━━"] + [
        f"• [{datetime.fromtimestamp(x['created_at']).strftime('%d.%m %H:%M')}] <b>{esc(x['full_name'] or x['admin_id'])}</b>: {esc(x['action'])}"
        for x in lgs
    ]
    await render_view(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data="adm:home")]]))
    await cb.answer()


# ==============================================================================
# 10.5 ОНЛАЙН-БЭКАП, УМНОЕ ВОССТАНОВЛЕНИЕ И ОТКАТ БД (ПРИОРИТЕТНЫЙ РОУТЕР)
# ==============================================================================

db_upload_router = Router()
PENDING_DB_UPLOADS: Dict[str, Dict[str, Any]] = {}


def _is_db_document(m: Message) -> bool:
    return bool(m.document and (m.document.file_name or "").lower().endswith((".db", ".sqlite", ".sqlite3")))


async def _inspect_sqlite_stats(path: str) -> Dict[str, int]:
    res = {"users": 0, "inventory": 0, "child_bots": 0, "cards": 0, "rarities": 0, "crates": 0, "currencies": 0}
    if not os.path.exists(path):
        return res
    async with aiosqlite.connect(path) as conn:
        tables = {r[0] for r in await (await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        for tbl in res:
            if tbl in tables:
                row = await (await conn.execute(f"SELECT COUNT(*) FROM {tbl}")).fetchone()
                res[tbl] = int(row[0]) if row else 0
    return res


async def _backup_prev_if_valuable() -> None:
    prev_path = f"{DB_PATH}.prev_bak"
    if not os.path.exists(DB_PATH):
        return
    cur_st = await _inspect_sqlite_stats(DB_PATH)
    if (cur_st["users"] > 0 or cur_st["child_bots"] > 0) or not os.path.exists(prev_path):
        try:
            await db.backup_to_file(prev_path)
        except Exception:
            pass


async def _merge_content_into_current_db(src_path: str) -> Dict[str, int]:
    stats = {"rarities": 0, "cards_upd": 0, "cards_add": 0, "crates": 0}
    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(DB_PATH) as dst:
        src.row_factory = aiosqlite.Row
        dst.row_factory = aiosqlite.Row
        src_tables = {r[0] for r in await (await src.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}

        if "rarities" in src_tables:
            for r in await (await src.execute("SELECT * FROM rarities")).fetchall():
                await dst.execute(
                    "INSERT OR REPLACE INTO rarities (key, name, emoji, weight, infect_chance, has_serial) VALUES (?, ?, ?, ?, ?, ?)",
                    (r["key"], r["name"], r["emoji"], r["weight"], r["infect_chance"], r["has_serial"]),
                )
                stats["rarities"] += 1

        cur_id_map: Dict[int, int] = {0: 0, -1: -1}
        if "currencies" in src_tables:
            for c in await (await src.execute("SELECT * FROM currencies")).fetchall():
                ex = await (await dst.execute("SELECT id FROM currencies WHERE LOWER(name) = LOWER(?) LIMIT 1", (c["name"],))).fetchone()
                if ex:
                    cur_id_map[int(c["id"])] = int(ex["id"])
                else:
                    ins = await dst.execute(
                        "INSERT INTO currencies (name, drop_in_battles, drop_chance, drop_min, drop_max) VALUES (?, ?, ?, ?, ?)",
                        (c["name"], c["drop_in_battles"], c["drop_chance"], c["drop_min"], c["drop_max"]),
                    )
                    cur_id_map[int(c["id"])] = int(ins.lastrowid)

        card_id_map: Dict[int, int] = {}
        if "cards" in src_tables:
            for c in await (await src.execute("SELECT * FROM cards ORDER BY id ASC")).fetchall():
                ex = await (await dst.execute("SELECT id, photo_id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (c["name"],))).fetchone()
                if ex:
                    cid = int(ex["id"])
                    photo_keep = ex["photo_id"] if ex["photo_id"] else (c["photo_id"] or "")
                    await dst.execute(
                        "UPDATE cards SET faction=?, rarity=?, class_type=?, hp=?, atk=?, booster_dmg_mult=?, booster_hp_mult=?, hide_from_ai=?, description=?, photo_id=? WHERE id=?",
                        (c["faction"], c["rarity"], c["class_type"], c["hp"], c["atk"], c["booster_dmg_mult"], c["booster_hp_mult"], c["hide_from_ai"], c["description"], photo_keep, cid),
                    )
                    card_id_map[int(c["id"])] = cid
                    stats["cards_upd"] += 1
                else:
                    ins = await dst.execute(
                        "INSERT INTO cards (name, faction, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult, hide_from_ai, description, photo_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (c["name"], c["faction"], c["rarity"], c["class_type"], c["hp"], c["atk"], c["booster_dmg_mult"], c["booster_hp_mult"], c["hide_from_ai"], c["description"], c["photo_id"] or ""),
                    )
                    card_id_map[int(c["id"])] = int(ins.lastrowid)
                    stats["cards_add"] += 1

        if "crates" in src_tables:
            for cr in await (await src.execute("SELECT * FROM crates ORDER BY id ASC")).fetchall():
                try:
                    raw_map = json.loads(cr["cards_json"] or "{}")
                except Exception:
                    raw_map = {}
                remapped = {str(card_id_map[int(k)]) if (str(k).isdigit() and int(k) in card_id_map) else str(k): float(w) for k, w in raw_map.items()}
                new_cur_id = cur_id_map.get(int(cr["currency_id"] or 0), 0)
                ex = await (await dst.execute("SELECT id FROM crates WHERE LOWER(name) = LOWER(?) LIMIT 1", (cr["name"],))).fetchone()
                if ex:
                    await dst.execute("UPDATE crates SET cards_json = ?, active = ? WHERE id = ?", (json.dumps(remapped, ensure_ascii=False), cr["active"], ex["id"]))
                else:
                    await dst.execute(
                        "INSERT INTO crates (name, description, currency_id, price, cards_json, photo_id, active) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (cr["name"], cr["description"], new_cur_id, cr["price"], json.dumps(remapped, ensure_ascii=False), cr["photo_id"] or "", cr["active"]),
                    )
                stats["crates"] += 1

        if "settings" in src_tables:
            for s in await (await src.execute("SELECT key, value FROM settings")).fetchall():
                await dst.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (s["key"], s["value"]))

        await dst.commit()

    await db.init()
    return stats


async def _merge_players_from_db(src_path: str) -> Dict[str, int]:
    await child_manager.stop_all(mark_db_inactive=False)
    await _backup_prev_if_valuable()

    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(DB_PATH) as dst:
        src.row_factory = aiosqlite.Row
        dst.row_factory = aiosqlite.Row
        src_tables = {r[0] for r in await (await src.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}

        async def copy_table_common_cols(table: str, remap_fn=None) -> int:
            if table not in src_tables:
                return 0
            src_cols = [r[1] for r in await (await src.execute(f"PRAGMA table_info({table})")).fetchall()]
            dst_cols = {r[1] for r in await (await dst.execute(f"PRAGMA table_info({table})")).fetchall()}
            cols = [c for c in src_cols if c in dst_cols]
            if not cols:
                return 0
            rows = await (await src.execute(f"SELECT {', '.join(cols)} FROM {table}")).fetchall()
            ph = ", ".join("?" for _ in cols)
            col_sql = ", ".join(cols)
            cnt = 0
            for r in rows:
                d = dict(r)
                if remap_fn:
                    d = remap_fn(d)
                    if d is None:
                        continue
                await dst.execute(f"INSERT OR REPLACE INTO {table} ({col_sql}) VALUES ({ph})", [d[c] for c in cols])
                cnt += 1
            return cnt

        card_id_map: Dict[int, int] = {}
        if "cards" in src_tables:
            for c in await (await src.execute("SELECT * FROM cards ORDER BY id ASC")).fetchall():
                ex = await (await dst.execute("SELECT id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (c["name"],))).fetchone()
                if ex:
                    card_id_map[int(c["id"])] = int(ex["id"])
                else:
                    ins = await dst.execute(
                        "INSERT INTO cards (name, faction, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult, hide_from_ai, description, photo_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (c["name"], c["faction"], c["rarity"], c["class_type"], c["hp"], c["atk"], c["booster_dmg_mult"], c["booster_hp_mult"], c["hide_from_ai"], c["description"], c["photo_id"] or ""),
                    )
                    card_id_map[int(c["id"])] = int(ins.lastrowid)

        cur_id_map: Dict[int, int] = {0: 0, -1: -1}
        if "currencies" in src_tables:
            for c in await (await src.execute("SELECT * FROM currencies")).fetchall():
                ex = await (await dst.execute("SELECT id FROM currencies WHERE LOWER(name) = LOWER(?) LIMIT 1", (c["name"],))).fetchone()
                if ex:
                    cur_id_map[int(c["id"])] = int(ex["id"])
                else:
                    ins = await dst.execute(
                        "INSERT INTO currencies (name, drop_in_battles, drop_chance, drop_min, drop_max) VALUES (?, ?, ?, ?, ?)",
                        (c["name"], c["drop_in_battles"], c["drop_chance"], c["drop_min"], c["drop_max"]),
                    )
                    cur_id_map[int(c["id"])] = int(ins.lastrowid)

        dst_tables = {r[0] for r in await (await dst.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        for tbl in (
            "plaza_booths", "trade_board", "market", "gamepass_vouchers", "user_active_passes",
            "promo_uses", "inventory", "user_discovered", "user_currencies", "user_quests",
            "users", "child_bots", "admins", "signers",
        ):
            if tbl in dst_tables:
                await dst.execute(f"DELETE FROM {tbl}")

        u_cnt = await copy_table_common_cols("users")
        cb_cnt = await copy_table_common_cols("child_bots")
        await copy_table_common_cols("admins")
        await copy_table_common_cols("signers")
        await copy_table_common_cols("user_quests")
        await copy_table_common_cols("gamepass_vouchers")
        await copy_table_common_cols("user_active_passes")
        await copy_table_common_cols("promo_uses")
        await copy_table_common_cols("trade_board")

        def _rm_card(d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            cid = int(d["card_id"])
            if cid in card_id_map:
                d["card_id"] = card_id_map[cid]
            return d

        def _rm_cur(d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            cid = int(d["currency_id"])
            if cid in cur_id_map:
                d["currency_id"] = cur_id_map[cid]
            return d

        inv_cnt = await copy_table_common_cols("inventory", _rm_card)
        await copy_table_common_cols("user_discovered", _rm_card)
        await copy_table_common_cols("user_currencies", _rm_cur)
        await copy_table_common_cols("plaza_booths")
        await copy_table_common_cols("market")

        await dst.commit()

    await db.init()
    started_cb = await child_manager.start_all_active()
    return {"users": u_cnt, "inventory": inv_cnt, "child_bots": cb_cnt, "started_cb": started_cb}


async def _replace_db_file(src_path: str, keep_src: bool = False) -> None:
    await child_manager.stop_all(mark_db_inactive=False)
    await _backup_prev_if_valuable()

    for suffix in ("-wal", "-shm", "-journal"):
        jpath = DB_PATH + suffix
        if os.path.exists(jpath):
            try:
                os.remove(jpath)
            except Exception:
                pass

    if not keep_src:
        try:
            os.replace(src_path, DB_PATH)
            return
        except OSError as exc:
            logger.warning("os.replace failed (%s), using SQLite backup API", exc)

    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(DB_PATH) as dst:
        await src.backup(dst)
    if not keep_src and os.path.exists(src_path):
        try:
            os.remove(src_path)
        except Exception:
            pass


async def _perform_rollback(target: Message | CallbackQuery) -> None:
    prev_path = f"{DB_PATH}.prev_bak"
    if not os.path.exists(prev_path):
        await render_view(target, "❌ Файл <code>.prev_bak</code> на сервере не найден.")
        return
    try:
        async with aiosqlite.connect(prev_path) as chk:
            res = await (await chk.execute("PRAGMA integrity_check")).fetchone()
            if not res or res[0] != "ok":
                await render_view(target, f"❌ Файл <code>.prev_bak</code> повреждён: <code>{esc(res)}</code>")
                return
        await _replace_db_file(prev_path, keep_src=True)
        await db.init()
        started_cb = await child_manager.start_all_active()
        st = await db.get_stats()
        await render_view(
            target,
            f"⏪✅ <b>БД ОТКАЧЕНА ИЗ .prev_bak!</b>\n👥 Игроков: <b>{st['users']}</b> | 🃏 Карт: <b>{st['cards']}</b> | 🤖 Ботов: <b>{started_cb}/{st['child_bots']}</b>",
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]]),
        )
    except Exception as exc:
        logger.exception("Rollback failed: %s", exc)
        await render_view(target, f"❌ Ошибка отката: <code>{esc(str(exc)[:200])}</code>")


@db_upload_router.message(StateFilter("*"), Command("rollback_db"))
async def cmd_rollback_db(m: Message, state: FSMContext):
    if m.from_user.id != OWNER_ID:
        return
    await state.clear()
    await _perform_rollback(m)


@router.callback_query(F.data == "adm:rbak")
async def cb_adm_rbak(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        await cb.answer("Только для Владельца!", show_alert=True)
        return
    prev_path = f"{DB_PATH}.prev_bak"
    if not os.path.exists(prev_path):
        await cb.answer("Файл .prev_bak не найден!", show_alert=True)
        return
    pst = await _inspect_sqlite_stats(prev_path)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⏪ Да, откатить БД", callback_data="adm:rbak_go")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(
        cb,
        f"⏪ <b>ОТКАТ К .prev_bak</b>\nИгроков: <b>{pst['users']}</b> | Инвентарь: <b>{pst['inventory']}</b> | Ботов: <b>{pst['child_bots']}</b>",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data == "adm:rbak_go")
async def cb_adm_rbak_go(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        return
    await cb.answer("⏳ Откатываю...")
    await _perform_rollback(cb)


@router.callback_query(F.data == "adm:bak")
async def cb_bak(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_admins"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    tmp_bak = f"{DB_PATH}.snap_{int(time.time())}.db"
    try:
        await db.backup_to_file(tmp_bak)
        await cb.message.answer_document(
            FSInputFile(tmp_bak, filename="skibidi_cards_v32_backup.db"),
            caption="💾 <b>Чистый онлайн-бэкап БД Skibidi Verse v3.2.</b>",
        )
        await cb.answer("Бэкап отправлен!")
    except Exception as exc:
        await cb.answer(f"Ошибка бэкапа: {exc}", show_alert=True)
    finally:
        if os.path.exists(tmp_bak):
            try:
                os.remove(tmp_bak)
            except Exception:
                pass


@db_upload_router.message(StateFilter("*"), _is_db_document)
async def handle_db_upload(m: Message, bot: Bot, state: FSMContext):
    if m.from_user.id != OWNER_ID:
        if await db.is_admin(m.from_user.id):
            await m.answer(f"❌ Загружать БД может только Владелец (<code>{OWNER_ID}</code>).")
        return

    await state.clear()
    wait_msg = await m.answer("⏳ Скачиваю и проверяю базу данных...")
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    tmp_in = f"{DB_PATH}.incoming_{int(time.time())}_{uuid.uuid4().hex[:6]}"

    try:
        f = await bot.get_file(m.document.file_id)
        await bot.download_file(f.file_path, tmp_in)
        with open(tmp_in, "rb") as fp:
            if fp.read(16) != b"SQLite format 3\x00":
                os.remove(tmp_in)
                await wait_msg.edit_text("❌ Файл не является SQLite 3!")
                return
        async with aiosqlite.connect(tmp_in) as chk:
            res = await (await chk.execute("PRAGMA integrity_check")).fetchone()
            if not res or res[0] != "ok":
                os.remove(tmp_in)
                await wait_msg.edit_text(f"❌ База повреждена: <code>{esc(res)}</code>")
                return

        in_st = await _inspect_sqlite_stats(tmp_in)
        cur_st = await _inspect_sqlite_stats(DB_PATH)
        tok = uuid.uuid4().hex[:8]
        PENDING_DB_UPLOADS[tok] = {"path": tmp_in, "ts": time.time()}

        rows = [
            [InlineKeyboardButton(text="✅ Полная замена БД", callback_data=f"dbup:full:{tok}")],
            [InlineKeyboardButton(text="🧩 Влить ТОЛЬКО контент (карты/крейты)", callback_data=f"dbup:content:{tok}")],
        ]
        if in_st["users"] > 0 or in_st["child_bots"] > 0:
            rows.append([InlineKeyboardButton(text="👥 Вернуть ТОЛЬКО игроков и ботов", callback_data=f"dbup:players:{tok}")])
        rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data=f"dbup:cancel:{tok}")])

        txt = (
            f"📥 <b>ЗАГРУЖЕНА БД:</b> <code>{esc(m.document.file_name or 'db')}</code>\n━━━━━━━━━━━━━━━━━━\n"
            f"📦 Новый файл: 👥 <b>{in_st['users']}</b> | 🎒 <b>{in_st['inventory']}</b> | 🃏 <b>{in_st['cards']}</b> | 🤖 <b>{in_st['child_bots']}</b>\n"
            f"💾 В боте сейчас: 👥 <b>{cur_st['users']}</b> | 🎒 <b>{cur_st['inventory']}</b> | 🃏 <b>{cur_st['cards']}</b> | 🤖 <b>{cur_st['child_bots']}</b>\n\n"
            f"👇 Выберите режим применения:"
        )
        await wait_msg.edit_text(txt, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    except Exception as exc:
        if os.path.exists(tmp_in):
            try:
                os.remove(tmp_in)
            except Exception:
                pass
        await wait_msg.edit_text(f"❌ Ошибка: <code>{esc(str(exc)[:220])}</code>")


@db_upload_router.callback_query(StateFilter("*"), F.data.startswith("dbup:"))
async def cb_dbup(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        return
    _, action, tok = cb.data.split(":")
    info = PENDING_DB_UPLOADS.pop(tok, None)
    if not info:
        await cb.answer("⏳ Сессия истекла — отправьте файл заново.", show_alert=True)
        return
    src_path = info.get("path", "")
    if action == "cancel":
        if src_path and os.path.exists(src_path):
            os.remove(src_path)
        await render_view(cb, "❌ Загрузка БД отменена.")
        await cb.answer()
        return

    await cb.answer("⏳ Применяю БД...")
    try:
        if action == "full":
            await _replace_db_file(src_path, keep_src=False)
            await db.init()
            started_cb = await child_manager.start_all_active()
            st = await db.get_stats()
            await render_view(
                cb,
                f"✅ <b>БД ЗАМЕНЕНА И ОБНОВЛЕНА ДО v3.2!</b>\n"
                f"👥 Игроков: <b>{st['users']}</b> | 🃏 Карт: <b>{st['cards']}</b> | 🏢 HQ: <b>{st['hq_enemies']}</b>\n"
                f"📦 Крейтов: <b>{st['crates']}</b> | 🤖 Ботов: <b>{started_cb}/{st['child_bots']}</b>",
            )
        elif action == "content":
            await _backup_prev_if_valuable()
            res = await _merge_content_into_current_db(src_path)
            await render_view(cb, f"🧩✅ Контент влит! Карт +{res['cards_add']} / обн. {res['cards_upd']} | Крейтов: {res['crates']}")
        elif action == "players":
            res = await _merge_players_from_db(src_path)
            await render_view(cb, f"👥✅ Игроки восстановлены: <b>{res['users']}</b> | Инвентарь: <b>{res['inventory']}</b> | Ботов: <b>{res['started_cb']}/{res['child_bots']}</b>")
    except Exception as exc:
        logger.exception("DB apply error: %s", exc)
        await render_view(cb, f"❌ Ошибка: <code>{esc(str(exc)[:220])}</code>")
    finally:
        if src_path and os.path.exists(src_path):
            try:
                os.remove(src_path)
            except Exception:
                pass


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer()


# ==============================================================================
# 11. ФОНОВЫЕ ЗАДАЧИ (АВТОБЭКАП + ТАЙМЕР ПОБЕГА МИРОВОГО БОССА) И ЗАПУСК БОТА
# ==============================================================================

async def auto_backup_task(bot: Bot) -> None:
    while True:
        await asyncio.sleep(12 * 3600)
        tmp_bak = f"{DB_PATH}.auto_{int(time.time())}.db"
        try:
            await db.backup_to_file(tmp_bak)
            await bot.send_document(OWNER_ID, FSInputFile(tmp_bak, filename="skibidi_cards_v32_auto_backup.db"), caption="🕒 Автобэкап БД v3.2 (12ч).")
        except Exception as exc:
            logger.warning("Backup error: %s", exc)
        finally:
            if os.path.exists(tmp_bak):
                try:
                    os.remove(tmp_bak)
                except Exception:
                    pass


async def wb_expiry_watcher_task(bot: Bot) -> None:
    """Раз в минуту проверяет таймер побега Мирового Босса и раздаёт утешительные монеты при побеге."""
    while True:
        await asyncio.sleep(60)
        try:
            wb = await db.get_world_boss()
            if wb and wb.get("expires_at") and int(time.time()) >= int(wb["expires_at"]):
                top = await db.get_wb_top(wb["id"], 200)
                top1 = top[0] if top else None
                await db.finalize_world_boss(
                    wb["id"],
                    "escaped",
                    top1["user_id"] if top1 else 0,
                    (top1["full_name"] or str(top1["user_id"])) if top1 else "—",
                    top1["damage"] if top1 else 0.0,
                )
                for p in top:
                    p_uid = p["user_id"]
                    cons_coins = max(50, min(500, int(p["damage"] / 25)))
                    await db.add_coins(p_uid, cons_coins)
                    try:
                        await bot.send_message(
                            p_uid,
                            f"⏳💨 <b>МИРОВОЙ БОСС {esc(wb['name'])} СБЕЖАЛ!</b>\n"
                            f"Время вышло. За ваш вклад в бою начислено утешительное вознаграждение: <b>+{cons_coins:,} 💰</b>!",
                        )
                    except Exception:
                        pass
                logger.info("⏳ Мировой Босс #%s (%s) сбежал по таймеру.", wb["id"], wb["name"])
        except Exception as exc:
            logger.warning("WB expiry watcher error: %s", exc)


async def main() -> None:
    global MAIN_BOT, MAIN_DP
    await db.init()

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    MAIN_BOT = bot
    MAIN_DP = dp

    mw = AccessMiddleware()
    dp.message.outer_middleware(mw)
    dp.callback_query.outer_middleware(mw)
    dp.include_router(db_upload_router)
    dp.include_router(router)

    await bot.set_my_commands(BOT_COMMANDS_LIST)
    asyncio.create_task(auto_backup_task(bot))
    asyncio.create_task(wb_expiry_watcher_task(bot))

    started_children = await child_manager.start_all_active()
    me = await bot.get_me()
    logger.info("🚀 Главный бот @%s (v3.2) запущен! Владелец: %s | Дочерних ботов запущено: %s", me.username, OWNER_ID, started_children)

    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await child_manager.stop_all(mark_db_inactive=False)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 Бот остановлен.")
