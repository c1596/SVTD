"""
Skibidi Verse: Cards & Infection — Telegram Card RPG Bot (Update v4.0, Часть 1 из 5)
Стек: Python 3.10+, aiogram 3.x, aiosqlite, Pillow (автоматическая установка при запуске).

Сборка файла:
Скопируй подряд Часть 1 + Часть 2 + Часть 3 + Часть 4 + Часть 5 в один файл bot.py.

Что нового в v4.0:
1. 🏰 Кланы: роли, казна, 8 веток апгрейдов до 10-го уровня, 4 часовых клан-буста,
   еженедельные Клановые Войны (Топ-10, бонус MVP, 4 личные вехи).
2. 🧬 28 уникальных Трейтов для юнитов (от Common до 🌀 Ethereal Overlord 0.1%),
   крутка за 💎 Gems или 🧬 Токены трейтов, защита от случайной перекрутки редких.
3. 🕵️‍♂️ Странствующий Торговец: 1 раз в день на 10 минут, 8 лотов (включая 2 случайных
   крейта со скидкой 50% с открытием пачками и очень дорогой лимитированный юнит).
4. 💀 Скрытое усложнение каток на 5 000+ кубков без случайных эффектов (рост статов,
   умный фокус ИИ, плотные отряды и повышенная награда + 2x CP в Клановую Войну).
5. ⚙️ Удобная Админ-панель (кнопочный редактор Мирового Босса + пресеты, настройки по
   категориям, кнопка «❌ Отмена», управление Торговцем, Кланами, Трейтами и Брендингом).
6. 🤖 Новый /linkbot — конструктор собственного бота с нуля с изолированной БД и
   полной настройкой названия, приветствия и кнопок меню.
"""

import asyncio
import contextvars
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
from dataclasses import dataclass, field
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
from aiogram.filters import BaseFilter, Command, CommandStart, StateFilter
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
# 1. КОНФИГУРАЦИЯ, МУЛЬТИ-БОТ КОНТЕКСТ (/linkbot С НУЛЯ), ТРЕЙТЫ, КЛАНЫ И БАЛАНС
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

CHILD_DBS_DIR = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "child_dbs")

MAX_DECK_SIZE = 4
MAX_ACTIVE_MODS = 4
MAX_BOOSTERS_IN_DECK = 2
MAX_CARD_LEVEL = 50
DAILY_COOLDOWN = 86400
MAX_CHILD_BOTS_PER_USER = 2
INITIAL_COINS = 100
STALE_MSG_SECONDS = 25

CLAN_LEAVE_COOLDOWN = 12 * 3600
CLAN_BOOST_DURATION = 3600
CLAN_BOOST_COOLDOWN = 24 * 3600
CLAN_MAX_OFFICERS = 4
CLAN_WAR_MIN_CP = 100
MERCHANT_DURATION_SEC = 600  # 10 минут

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("skibidi_cards")

# Дефолтные подписи кнопок главного меню (владельцы ботов могут переименовать любую!)
DEFAULT_MENU_BUTTONS: Dict[str, str] = {
    "deck": "🛡 Колода",
    "play": "⚔️ Играть",
    "inv": "🎒 Инвентарь",
    "profile": "👤 Профиль",
    "crates": "📦 Крейты",
    "index": "📖 Индекс",
    "tree": "🌳 Дерево",
    "bp": "🎟 Батлпасс",
    "ev_shop": "🏪 Ивент-Магазин",
    "ev_report": "📜 Баг-репорт",
    "plaza": "🏛 Плаза",
    "traits": "🧬 Трейты",
    "quests": "📜 Квесты",
    "top": "🏆 Лидерборд",
    "admin": "⚙️ Админ-панель",
    "mp": "🌐 Мультиплеер",
    "event": "🦃 Ивент",
    "exit_event": "🔙 Выйти из ивента",
}

# 3 торгуемых Геймпасса-ваучера за 💎 Gems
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
    "premium_bp": (
        "👑 Premium BP",
        "Открывает 👑 Premium ветку текущего Battle Pass (можно активировать или продать на Плазе)",
        "bp_premium_price",
    ),
}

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


# ==============================================================================
# 1.1 СИСТЕМА 28 УНИКАЛЬНЫХ ТРЕЙТОВ (СУММА ШАНСОВ = 100.0%, OVERLORD = 0.1%)
# ==============================================================================
# key -> {name, tier, emoji, chance, desc, effects...}

TRAITS: Dict[str, Dict[str, Any]] = {
    # --- Common (44.44%) ---
    "brawler_1":     {"name": "Brawler I",     "tier": "common",    "emoji": "⚪️", "chance": 7.5,  "desc": "+8% ATK", "atk_pct": 8},
    "vitality_1":    {"name": "Vitality I",    "tier": "common",    "emoji": "⚪️", "chance": 7.5,  "desc": "+10% HP", "hp_pct": 10},
    "balanced_1":    {"name": "Balanced I",    "tier": "common",    "emoji": "⚪️", "chance": 6.8,  "desc": "+5% ATK и +6% HP", "atk_pct": 5, "hp_pct": 6},
    "scholar":       {"name": "Scholar",       "tier": "common",    "emoji": "⚪️", "chance": 6.0,  "desc": "+35% XP после боя", "xp_pct": 35},
    "brawler_2":     {"name": "Brawler II",    "tier": "common",    "emoji": "⚪️", "chance": 5.5,  "desc": "+14% ATK", "atk_pct": 14},
    "vitality_2":    {"name": "Vitality II",   "tier": "common",    "emoji": "⚪️", "chance": 5.5,  "desc": "+18% HP", "hp_pct": 18},
    "sturdy":        {"name": "Sturdy",        "tier": "common",    "emoji": "⚪️", "chance": 5.64, "desc": "+12% HP и -5% вх. урона", "hp_pct": 12, "dmg_red": 5},
    # --- Uncommon (24.0%) ---
    "sharp":         {"name": "Sharp",         "tier": "uncommon",  "emoji": "🟢", "chance": 4.5,  "desc": "+12% крит (x1.5)", "crit_ch": 12, "crit_mult": 1.5},
    "armored":       {"name": "Armored",       "tier": "uncommon",  "emoji": "🟢", "chance": 4.2,  "desc": "-12% входящего урона", "dmg_red": 12},
    "thorns":        {"name": "Thorns",        "tier": "uncommon",  "emoji": "🟢", "chance": 3.8,  "desc": "Отражает 15% урона", "thorns_pct": 15},
    "pyro":          {"name": "Pyro",          "tier": "uncommon",  "emoji": "🟢", "chance": 3.8,  "desc": "+15% шанс поджечь цель", "burn_ch": 15},
    "regenerator":   {"name": "Regenerator",   "tier": "uncommon",  "emoji": "🟢", "chance": 3.7,  "desc": "Реген 5% HP/ход (+15% хил)", "regen_pct": 5, "heal_pct": 15},
    "fury":          {"name": "Fury",          "tier": "uncommon",  "emoji": "🟢", "chance": 4.0,  "desc": "+10% ATK и +8% крит (x1.5)", "atk_pct": 10, "crit_ch": 8, "crit_mult": 1.5},
    # --- Rare (16.7%) ---
    "vampiric":      {"name": "Vampiric",      "tier": "rare",      "emoji": "🔵", "chance": 2.8,  "desc": "Вампиризм 18% от урона", "lifesteal": 18},
    "agile":         {"name": "Agile",         "tier": "rare",      "emoji": "🔵", "chance": 2.6,  "desc": "+15% уклонение", "dodge_pct": 15},
    "executioner":   {"name": "Executioner",   "tier": "rare",      "emoji": "🔵", "chance": 2.4,  "desc": "+30% урона по целям <40% HP", "exec_pct": 30},
    "berserker":     {"name": "Berserker",     "tier": "rare",      "emoji": "🔵", "chance": 2.3,  "desc": "До +35% ATK при потере HP", "berserk_pct": 35},
    "shieldbreaker": {"name": "Shieldbreaker", "tier": "rare",      "emoji": "🔵", "chance": 2.1,  "desc": "+35% по щиту Босса, пробивает броню", "shield_pct": 35, "pierce": True},
    "sniper":        {"name": "Sniper",        "tier": "rare",      "emoji": "🔵", "chance": 2.3,  "desc": "+20% ATK, игнорирует 50% уклонения", "atk_pct": 20, "dodge_ignore": 50},
    "leech":         {"name": "Leech",         "tier": "rare",      "emoji": "🔵", "chance": 2.2,  "desc": "+10% HP, 15% вампиризм и 10% отражение", "hp_pct": 10, "lifesteal": 15, "thorns_pct": 10},
    # --- Epic (8.4% — усиленный нерф v4.0.2) ---
    "deadly":        {"name": "Deadly",        "tier": "epic",      "emoji": "🟣", "chance": 1.7,  "desc": "+16% крит (x1.5)", "crit_ch": 16, "crit_mult": 1.5},
    "titan_slayer":  {"name": "Titan Slayer",  "tier": "epic",      "emoji": "🟣", "chance": 1.5,  "desc": "+22% по Боссу и Мификам+", "boss_pct": 22},
    "fortress":      {"name": "Fortress",      "tier": "epic",      "emoji": "🟣", "chance": 1.4,  "desc": "+16% HP и -10% вх. урона", "hp_pct": 16, "dmg_red": 10},
    "tactician":     {"name": "Tactician",     "tier": "epic",      "emoji": "🟣", "chance": 1.3,  "desc": "+20% CP в Клан-Войне, +10% ATK и +6% HP", "cp_pct": 20, "atk_pct": 10, "hp_pct": 6},
    "phoenix":       {"name": "Phoenix",       "tier": "epic",      "emoji": "🟣", "chance": 1.2,  "desc": "Возрождается 1 раз (25% HP) и +8% ATK", "revive_pct": 25, "revive_atk_pct": 8},
    "guardian":      {"name": "Guardian",      "tier": "epic",      "emoji": "🟣", "chance": 1.3,  "desc": "+12% HP, аура -5% вх. урона (не стак.)", "hp_pct": 12, "team_dmg_red": 5},
    # --- Legendary (4.0% — усиленный нерф v4.0.2) ---
    "golden":        {"name": "Golden",        "tier": "legendary", "emoji": "🟡", "chance": 1.2,  "desc": "+12% 💰 монет, +6% ATK и +6% HP", "coins_pct": 12, "atk_pct": 6, "hp_pct": 6},
    "swift_strike":  {"name": "Swift Strike",  "tier": "legendary", "emoji": "🟡", "chance": 1.0,  "desc": "15% шанс доп. атаки и +6% ATK", "extra_hit": 15, "atk_pct": 6},
    "commander":     {"name": "Commander",     "tier": "legendary", "emoji": "🟡", "chance": 0.9,  "desc": "Аура +6% ATK и +6% HP всей колоде (не стак.)", "aura_pct": 6},
    "bloodlust":     {"name": "Bloodlust",     "tier": "legendary", "emoji": "🟡", "chance": 0.9,  "desc": "+12% ATK, 14% вампиризм, +5% ATK за килл", "atk_pct": 12, "lifesteal": 14, "kill_atk_pct": 5},
    # --- Mythic (2.2% — усиленный нерф v4.0.2) ---
    "plague":        {"name": "Plague",        "tier": "mythic",    "emoji": "🔴", "chance": 0.7,  "desc": "+18% зараж., +14% ATK, +10% HP, 15% 🧬 метка", "infect_pct": 18, "atk_pct": 14, "hp_pct": 10, "plague_mark_ch": 15},
    "crystal_miner": {"name": "Crystal Miner", "tier": "mythic",    "emoji": "🔴", "chance": 0.6,  "desc": "+8% шанс 💎, +1 💎, +12% ATK и +12% HP", "gem_ch": 8, "gem_flat": 1, "atk_pct": 12, "hp_pct": 12},
    "chronos":       {"name": "Chronos",       "tier": "mythic",    "emoji": "🔴", "chance": 0.5,  "desc": "+16% ATK, +14% HP, 18% доп. удар, -10% КД Босса", "atk_pct": 16, "hp_pct": 14, "extra_hit": 18, "boss_cd_red": 10},
    "reaper":        {"name": "Reaper",        "tier": "mythic",    "emoji": "🔴", "chance": 0.4,  "desc": "+20% ATK, +12% крит x1.5, казнь <15%, +8% хил/килл", "atk_pct": 20, "crit_ch": 12, "crit_mult": 1.5, "reap_pct": 15, "kill_heal_pct": 8},
    # --- Ethereal (0.2% — усиленный нерф v4.0.2) ---
    "overlord":      {
        "name": "Overlord", "tier": "ethereal", "emoji": "🌀", "chance": 0.1,
        "desc": "+25% ATK/HP, +15% крит x1.5, 15% доп. удар, -8% вх. урон, +10% 💰",
        "atk_pct": 25, "hp_pct": 25, "crit_ch": 15, "crit_mult": 1.5,
        "extra_hit": 15, "dmg_red": 8, "coins_pct": 10,
    },
    "celestial":     {
        "name": "Celestial", "tier": "ethereal", "emoji": "🌀", "chance": 0.1,
        "desc": "+20% ATK/HP, аура +8% ATK/HP, возр. 25% HP, +10% 💰 / +8% 💎 / +15% 🦠",
        "atk_pct": 20, "hp_pct": 20, "aura_pct": 8, "revive_pct": 25,
        "coins_pct": 10, "gem_ch": 8, "infect_pct": 15,
    },
    # --- Cosmic (0.05% — NEW v4.0.2) ---
    "singularity":   {
        "name": "Singularity", "tier": "cosmic", "emoji": "🌌", "chance": 0.05,
        "desc": "+32% ATK/HP, +20% крит x1.6, 20% доп. удар, пробитие +50% точн., +25% по Боссу, +12% 💰 / +8% 💎",
        "atk_pct": 32, "hp_pct": 32, "crit_ch": 20, "crit_mult": 1.6,
        "extra_hit": 20, "pierce": True, "dodge_ignore": 50, "boss_pct": 25,
        "coins_pct": 12, "gem_ch": 8,
    },
    # --- Apex (0.01% — NEW v4.0.2) ---
    "sovereign":     {
        "name": "Sovereign", "tier": "apex", "emoji": "👑", "chance": 0.01,
        "desc": "+42% ATK/HP, аура +12%, +25% крит x1.65, 25% доп. удар, -12% вх. урон, возр. 35%, +15%💰/+10%💎/+20%🦠",
        "atk_pct": 42, "hp_pct": 42, "aura_pct": 12, "crit_ch": 25, "crit_mult": 1.65,
        "extra_hit": 25, "dmg_red": 12, "revive_pct": 35,
        "coins_pct": 15, "gem_ch": 10, "infect_pct": 20,
    },
}

TRAIT_TIER_RANK: Dict[str, int] = {
    "common": 1, "uncommon": 2, "rare": 3, "epic": 4, "legendary": 5,
    "mythic": 6, "ethereal": 7, "cosmic": 8, "apex": 9,
}
TRAIT_STOP_OPTIONS: List[Tuple[str, str]] = [
    ("epic", "🟣 Epic+"),
    ("legendary", "🟡 Legendary+"),
    ("mythic", "🔴 Mythic+"),
    ("ethereal", "🌀 Ethereal+"),
    ("cosmic", "🌌 Cosmic+"),
]
RARE_TRAIT_TIERS: Set[str] = {"legendary", "mythic", "ethereal", "cosmic", "apex"}
_TRAIT_KEYS_LIST: List[str] = list(TRAITS.keys())
_TRAIT_WEIGHTS_LIST: List[float] = [float(TRAITS[k]["chance"]) for k in _TRAIT_KEYS_LIST]


def get_trait(key: Optional[str]) -> Optional[Dict[str, Any]]:
    return TRAITS.get(str(key or ""))


def get_trait_probs(trait_luck: float = 1.0) -> Dict[str, float]:
    """Честный расчёт шансов трейтов с учётом ветки Дерева Trait Luck (x1.1–x1.5)."""
    luck = max(1.0, float(trait_luck))
    if luck <= 1.0:
        return {k: float(v["chance"]) for k, v in TRAITS.items()}
    rare_sum = sum(float(v["chance"]) * luck for v in TRAITS.values() if v["tier"] != "common")
    common_base = sum(float(v["chance"]) for v in TRAITS.values() if v["tier"] == "common")
    rem_common = max(5.0, 100.0 - rare_sum)
    scale_rare = (100.0 - rem_common) / rare_sum if rare_sum > 95.0 else 1.0
    out: Dict[str, float] = {}
    for k, v in TRAITS.items():
        ch = float(v["chance"])
        if v["tier"] != "common":
            out[k] = round(ch * luck * scale_rare, 4)
        else:
            out[k] = round((ch / common_base) * rem_common if common_base > 0 else 0.0, 4)
    return out


def roll_random_trait(trait_luck: float = 1.0) -> str:
    if trait_luck <= 1.0:
        return random.choices(_TRAIT_KEYS_LIST, weights=_TRAIT_WEIGHTS_LIST, k=1)[0]
    probs = get_trait_probs(trait_luck)
    weights = [probs[k] for k in _TRAIT_KEYS_LIST]
    return random.choices(_TRAIT_KEYS_LIST, weights=weights, k=1)[0]


def fmt_trait_short(key: Optional[str]) -> str:
    t = get_trait(key)
    return f"{t['emoji']} {t['name']}" if t else "Нет"


# ==============================================================================
# 1.2 КЛАНЫ: 8 АПГРЕЙДОВ (LVL 1–10), 4 БУСТА И НАГРАДЫ КЛАНОВЫХ ВОЙН (БЕЗ ЗНАЧКА)
# ==============================================================================
# key: (Название, описание за 1 ур., макс_ур, баз_монеты, баз_гемы, шаг_бонуса)

# Кланы v4.0.2: нерф зданий и бустов (~x2), удорожание апгрейдов x2.5 и БАФФ наград Клановых Войн!
CLAN_UPGRADES: Dict[str, Tuple[str, str, int, int, int, float]] = {
    "barracks": ("🏠 Казармы",       "+2 места в клане за ур. (до 30)",   10, 3750, 100, 2.0),
    "gold":     ("💰 Золотая жила",  "+1% 💰 монет за ур. (до +10%)",     10, 4500, 125, 1.0),
    "gems":     ("💎 Кристал-шахта", "+0.5% шанс и +1% кол-во 💎 за ур.", 10, 5500, 185, 0.5),
    "infect":   ("🦠 Инфект-лаба",   "+1.2% шанс заражения за ур.",       10, 5000, 160, 1.2),
    "luck":     ("🍀 Алтарь Удачи",  "+0.015x Luck в крейтах за ур.",     10, 6250, 225, 0.015),
    "xp":       ("⭐ Тренировка",    "+2% XP картам за ур. (до +20%)",    10, 3500,  90, 2.0),
    "armory":   ("⚔️ Оружейная",     "+0.5% ATK и +0.5% HP за ур.",       10, 6500, 240, 0.5),
    "raid":     ("👹 Штаб Рейдов",   "+1.5% урона по Боссу и -1% КД",     10, 5500, 175, 1.5),
}

CLAN_BOOSTS: Dict[str, Tuple[str, str, int, int]] = {
    "gold":   ("💰 Золотой час", "+15% 💰 монет на 1 час",          4000,  90),
    "luck":   ("🍀 Час Удачи",   "+0.15x Luck в крейтах на 1 час",  4500, 120),
    "infect": ("🦠 Эпидемия",    "+12% к шансу заражения на 1 час", 4000, 100),
    "boss":   ("⚔️ Боевой клич", "+10% урона по Боссу на 1 час",    3000,  80),
}

# Личные вехи Клановой Войны (БАФФ v4.0.2!)
CLAN_WAR_MILESTONES: List[Tuple[str, int, int, int, int, str, int]] = [
    ("m_100",  100,  500,   0, 2, "",         0),
    ("m_300",  300,    0,  50, 1, "upgraded", 3),
    ("m_700",  700,    0, 110, 4, "",         0),
    ("m_1500", 1500,   0, 220, 7, "elite",    3),
]

# Награды Топ-10 кланов (БАФФ v4.0.2!)
CLAN_WAR_RANK_REWARDS: List[Tuple[int, int, int, int, str, int, bool]] = [
    (1,  550, 7500, 15, "elite",    6, True),
    (2,  350, 4500, 10, "elite",    4, False),
    (3,  220, 3000,  7, "elite",    3, False),
    (5,  140, 1800,  4, "upgraded", 3, False),
    (10,  75, 1000,  2, "common",   3, False),
]


def parse_clan_upgrades(raw: Any) -> Dict[str, int]:
    try:
        d = json.loads(raw or "{}") if isinstance(raw, str) else (raw or {})
        if isinstance(d, dict):
            return {k: max(0, min(CLAN_UPGRADES[k][2], int(d.get(k, 0)))) for k in CLAN_UPGRADES}
    except Exception:
        pass
    return {k: 0 for k in CLAN_UPGRADES}


def parse_clan_boosts(raw: Any) -> Dict[str, int]:
    try:
        d = json.loads(raw or "{}") if isinstance(raw, str) else (raw or {})
        if isinstance(d, dict):
            return {k: int(d.get(k, 0)) for k in CLAN_BOOSTS}
    except Exception:
        pass
    return {k: 0 for k in CLAN_BOOSTS}


def calc_clan_upgrade_cost(up_key: str, cur_lvl: int) -> Tuple[int, int]:
    _, _, _, bc, bg, _ = CLAN_UPGRADES[up_key]
    mult = 1.0 + cur_lvl * 0.65
    return int(round(bc * mult)), int(round(bg * mult))


def calc_clan_bonuses(clan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Считает суммарные пассивные + активные буст-бонусы клана (сбалансировано в v4.0.2)."""
    if not clan:
        return {
            "max_members": 10, "coins_mult": 1.0, "gem_ch_add": 0.0, "gem_amt_mult": 1.0,
            "infect_bonus_pct": 0.0, "crate_luck_add": 0.0, "xp_mult": 1.0,
            "combat_stat_mult": 1.0, "boss_dmg_mult": 1.0, "boss_cd_mult": 1.0,
            "active_boosts": [], "upgrades": {k: 0 for k in CLAN_UPGRADES},
        }
    ups = parse_clan_upgrades(clan.get("upgrades_json"))
    boosts = parse_clan_boosts(clan.get("boosts_json"))
    now = int(time.time())
    act = [k for k, end_ts in boosts.items() if end_ts > now]

    coins_m = 1.0 + (ups["gold"] * 0.01) + (0.15 if "gold" in act else 0.0)
    inf_b = (ups["infect"] * 1.2) + (12.0 if "infect" in act else 0.0)
    luck_add = round(ups["luck"] * 0.015 + (0.15 if "luck" in act else 0.0), 4)
    boss_dmg = 1.0 + (ups["raid"] * 0.015) + (0.10 if "boss" in act else 0.0)
    boss_cd = max(0.85, 1.0 - ups["raid"] * 0.01)

    return {
        "max_members": 10 + ups["barracks"] * 2,
        "coins_mult": round(coins_m, 4),
        "gem_ch_add": round(ups["gems"] * 0.5, 2),
        "gem_amt_mult": round(1.0 + ups["gems"] * 0.01, 4),
        "infect_bonus_pct": round(inf_b, 2),
        "crate_luck_add": luck_add,
        "xp_mult": round(1.0 + ups["xp"] * 0.02, 4),
        "combat_stat_mult": round(1.0 + ups["armory"] * 0.005, 4),
        "boss_dmg_mult": round(boss_dmg, 4),
        "boss_cd_mult": round(boss_cd, 4),
        "active_boosts": act,
        "upgrades": ups,
    }



# ==============================================================================
# 1.3 ДЕРЕВО НАВЫКОВ, КВЕСТЫ, АПДЕЙТ-ЛОГИ (БЕЗ УПОМИНАНИЯ АДМИНКИ!), HQ И НАСТРОЙКИ
# ==============================================================================

UPGRADE_TREE_NODES: Dict[str, Dict[str, Any]] = {
    "start":   {"title": "Start",        "desc": "Открыть Дерево навыков (Бесплатно)",          "cost": 0,    "req": None,      "pos": (0.0, 0.0),     "branch": "start",      "color": (255, 188, 52), "rim": (215, 222, 232), "icon": "start",      "val": 1.0},
    # Верхняя центральная (Фиолетовая): Действия Слота #1 + 5-й слот колоды!
    "act_1":   {"title": "2x Slot #1",   "desc": "Юнит в Слоте #1 делает 2 действия за ход",    "cost": 800,  "req": "start",   "pos": (0.0, -1.18),   "branch": "actions",    "color": (158, 66, 235), "rim": (205, 125, 255), "icon": "actions",    "val": 2},
    "act_2":   {"title": "3x Slot #1",   "desc": "Юнит в Слоте #1 делает 3 действия за ход",    "cost": 2000, "req": "act_1",   "pos": (0.0, -2.36),   "branch": "actions",    "color": (132, 42, 222), "rim": (222, 145, 255), "icon": "actions",    "val": 3},
    "slot_5":  {"title": "+1 Unit Slot", "desc": "Открывает 5-й слот в боевой колоде (5×4)!",   "cost": 5000, "req": "act_2",   "pos": (0.0, -3.54),   "branch": "unit_slot",  "color": (98, 32, 188),  "rim": (255, 218, 92),  "icon": "unit_slot",  "val": 5},
    # Верхняя левая-верх (Изумрудная — NEW v5.0): Скидка на крейты и крутку трейтов
    "cost_1":  {"title": "-5% Cost",     "desc": "-5% к цене крейтов и крутки трейтов за 💎",   "cost": 600,  "req": "luck_1",  "pos": (-1.15, -1.76), "branch": "cost",       "color": (34, 152, 82),  "rim": (118, 242, 162), "icon": "cost",       "val": 5},
    "cost_2":  {"title": "-10% Cost",    "desc": "-10% к цене крейтов и крутки трейтов за 💎",  "cost": 1500, "req": "cost_1",  "pos": (-2.25, -2.42), "branch": "cost",       "color": (34, 152, 82),  "rim": (118, 242, 162), "icon": "cost",       "val": 10},
    "cost_3":  {"title": "-15% Cost",    "desc": "-15% к цене крейтов и крутки трейтов за 💎",  "cost": 3000, "req": "cost_2",  "pos": (-3.35, -1.76), "branch": "cost",       "color": (34, 152, 82),  "rim": (118, 242, 162), "icon": "cost",       "val": 15},
    # Верхняя левая (Зелёная): Crate Luck
    "luck_1":  {"title": "x1.1 Luck",    "desc": "x1.1 Удача в крейтах (не влияет на Shiny)",   "cost": 100,  "req": "start",   "pos": (-1.15, -0.52), "branch": "luck",       "color": (58, 205, 58),  "rim": (132, 248, 102), "icon": "luck",       "val": 1.1},
    "luck_2":  {"title": "x1.2 Luck",    "desc": "x1.2 Удача в крейтах (не влияет на Shiny)",   "cost": 200,  "req": "luck_1",  "pos": (-2.25, -1.18), "branch": "luck",       "color": (58, 205, 58),  "rim": (132, 248, 102), "icon": "luck",       "val": 1.2},
    "luck_3":  {"title": "x1.3 Luck",    "desc": "x1.3 Удача в крейтах (не влияет на Shiny)",   "cost": 400,  "req": "luck_2",  "pos": (-3.35, -0.52), "branch": "luck",       "color": (58, 205, 58),  "rim": (132, 248, 102), "icon": "luck",       "val": 1.3},
    "luck_4":  {"title": "x1.4 Luck",    "desc": "x1.4 Удача в крейтах (не влияет на Shiny)",   "cost": 700,  "req": "luck_3",  "pos": (-4.45, -1.18), "branch": "luck",       "color": (58, 205, 58),  "rim": (132, 248, 102), "icon": "luck",       "val": 1.4},
    "luck_5":  {"title": "x1.5 Luck",    "desc": "x1.5 Удача в крейтах (не влияет на Shiny)",   "cost": 1200, "req": "luck_4",  "pos": (-5.55, -0.52), "branch": "luck",       "color": (58, 205, 58),  "rim": (132, 248, 102), "icon": "luck",       "val": 1.5},
    # Средняя левая (Оранжевая): Infect / Capture Luck
    "inf_1":   {"title": "x1.1 Infect",  "desc": "x1.1 Шанс захвата/заражения врагов в бою",    "cost": 100,  "req": "start",   "pos": (-1.15, 0.72),  "branch": "infect",     "color": (232, 138, 28), "rim": (255, 192, 85),  "icon": "infect",     "val": 1.1},
    "inf_2":   {"title": "x1.2 Infect",  "desc": "x1.2 Шанс захвата/заражения врагов в бою",    "cost": 200,  "req": "inf_1",   "pos": (-2.25, 1.38),  "branch": "infect",     "color": (232, 138, 28), "rim": (255, 192, 85),  "icon": "infect",     "val": 1.2},
    "inf_3":   {"title": "x1.3 Infect",  "desc": "x1.3 Шанс захвата/заражения врагов в бою",    "cost": 400,  "req": "inf_2",   "pos": (-3.35, 0.72),  "branch": "infect",     "color": (232, 138, 28), "rim": (255, 192, 85),  "icon": "infect",     "val": 1.3},
    "inf_4":   {"title": "x1.4 Infect",  "desc": "x1.4 Шанс захвата/заражения врагов в бою",    "cost": 700,  "req": "inf_3",   "pos": (-4.45, 1.38),  "branch": "infect",     "color": (232, 138, 28), "rim": (255, 192, 85),  "icon": "infect",     "val": 1.4},
    "inf_5":   {"title": "x1.5 Infect",  "desc": "x1.5 Шанс захвата/заражения врагов в бою",    "cost": 1200, "req": "inf_4",   "pos": (-5.55, 0.72),  "branch": "infect",     "color": (232, 138, 28), "rim": (255, 192, 85),  "icon": "infect",     "val": 1.5},
    # Нижняя левая (Бирюзовая): Trait Luck
    "tluck_1": {"title": "x1.1 Traits",  "desc": "x1.1 Шанс редких Трейтов (от Uncommon до Apex)", "cost": 120,  "req": "start",   "pos": (-1.15, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.1},
    "tluck_2": {"title": "x1.2 Traits",  "desc": "x1.2 Шанс редких Трейтов",                    "cost": 250,  "req": "tluck_1", "pos": (-2.25, 2.62), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.2},
    "tluck_3": {"title": "x1.3 Traits",  "desc": "x1.3 Шанс редких Трейтов",                    "cost": 450,  "req": "tluck_2", "pos": (-3.35, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.3},
    "tluck_4": {"title": "x1.4 Traits",  "desc": "x1.4 Шанс редких Трейтов",                    "cost": 800,  "req": "tluck_3", "pos": (-4.45, 2.62), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.4},
    "tluck_5": {"title": "x1.5 Traits",  "desc": "x1.5 Шанс редких Трейтов (0.1% -> 0.15%!)",   "cost": 1400, "req": "tluck_4", "pos": (-5.55, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.5},
    # Верхняя правая-верх (Салатовая — NEW v5.0): Бонус лута (Gems и материалы)
    "loot_1":  {"title": "x1.15 Loot",   "desc": "x1.15 к дропу 💎 Gems и материалов в боях",   "cost": 200,  "req": "coin_1",  "pos": (1.15, -1.76),  "branch": "loot",       "color": (52, 168, 92),  "rim": (148, 252, 168), "icon": "loot",       "val": 1.15},
    "loot_2":  {"title": "x1.3 Loot",    "desc": "x1.30 к дропу 💎 Gems и материалов в боях",   "cost": 450,  "req": "loot_1",  "pos": (2.25, -2.42),  "branch": "loot",       "color": (52, 168, 92),  "rim": (148, 252, 168), "icon": "loot",       "val": 1.30},
    "loot_3":  {"title": "x1.45 Loot",   "desc": "x1.45 к дропу 💎 Gems и материалов в боях",   "cost": 900,  "req": "loot_2",  "pos": (3.35, -1.76),  "branch": "loot",       "color": (52, 168, 92),  "rim": (148, 252, 168), "icon": "loot",       "val": 1.45},
    "loot_4":  {"title": "x1.65 Loot",   "desc": "x1.65 к дропу 💎 Gems и материалов в боях",   "cost": 1600, "req": "loot_3",  "pos": (4.45, -2.42),  "branch": "loot",       "color": (52, 168, 92),  "rim": (148, 252, 168), "icon": "loot",       "val": 1.65},
    # Верхняя правая (Золотая): Coins
    "coin_1":  {"title": "x1.1 Coins",   "desc": "x1.1 Монет за бои и ежедневку",               "cost": 100,  "req": "start",   "pos": (1.15, -0.52),  "branch": "coins",      "color": (240, 208, 35), "rim": (255, 240, 115), "icon": "coins",      "val": 1.1},
    "coin_2":  {"title": "x1.2 Coins",   "desc": "x1.2 Монет за бои и ежедневку",               "cost": 200,  "req": "coin_1",  "pos": (2.25, -1.18),  "branch": "coins",      "color": (240, 208, 35), "rim": (255, 240, 115), "icon": "coins",      "val": 1.2},
    "coin_3":  {"title": "x1.3 Coins",   "desc": "x1.3 Монет за бои и ежедневку",               "cost": 400,  "req": "coin_2",  "pos": (3.35, -0.52),  "branch": "coins",      "color": (240, 208, 35), "rim": (255, 240, 115), "icon": "coins",      "val": 1.3},
    "coin_4":  {"title": "x1.4 Coins",   "desc": "x1.4 Монет за бои и ежедневку",               "cost": 700,  "req": "coin_3",  "pos": (4.45, -1.18),  "branch": "coins",      "color": (240, 208, 35), "rim": (255, 240, 115), "icon": "coins",      "val": 1.4},
    "coin_5":  {"title": "x1.5 Coins",   "desc": "x1.5 Монет за бои и ежедневку",               "cost": 1200, "req": "coin_4",  "pos": (5.55, -0.52),  "branch": "coins",      "color": (240, 208, 35), "rim": (255, 240, 115), "icon": "coins",      "val": 1.5},
    # Средняя правая (Красная): Speed
    "spd_1":   {"title": "x1.25 Speed",  "desc": "x1.25 Скорость раундов и КД Мирового Босса",  "cost": 200,  "req": "start",   "pos": (1.15, 0.72),   "branch": "speed",      "color": (222, 42, 42),  "rim": (255, 110, 110), "icon": "speed",      "val": 1.25},
    "spd_2":   {"title": "x1.5 Speed",   "desc": "x1.5 Скорость раундов и КД Мирового Босса",   "cost": 500,  "req": "spd_1",   "pos": (2.25, 1.38),   "branch": "speed",      "color": (222, 42, 42),  "rim": (255, 110, 110), "icon": "speed",      "val": 1.5},
    "spd_3":   {"title": "x1.75 Speed",  "desc": "x1.75 Скорость раундов и КД Мирового Босса",  "cost": 1100, "req": "spd_2",   "pos": (3.35, 0.72),   "branch": "speed",      "color": (222, 42, 42),  "rim": (255, 110, 110), "icon": "speed",      "val": 1.75},
    "spd_4":   {"title": "x2 Speed",     "desc": "x2 Скорость раундов и КД Мирового Босса",     "cost": 2000, "req": "spd_3",   "pos": (4.45, 1.38),   "branch": "speed",      "color": (222, 42, 42),  "rim": (255, 110, 110), "icon": "speed",      "val": 2.0},
    # Нижняя правая (Малиновая): Squad Power (+ATK/+HP всей колоде)
    "pwr_1":   {"title": "+3% Power",    "desc": "+3% ATK и +3% HP всем юнитам колоды",         "cost": 150,  "req": "start",   "pos": (1.15, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.03},
    "pwr_2":   {"title": "+6% Power",    "desc": "+6% ATK и +6% HP всем юнитам колоды",         "cost": 300,  "req": "pwr_1",   "pos": (2.25, 2.62),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.06},
    "pwr_3":   {"title": "+9% Power",    "desc": "+9% ATK и +9% HP всем юнитам колоды",         "cost": 550,  "req": "pwr_2",   "pos": (3.35, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.09},
    "pwr_4":   {"title": "+12% Power",   "desc": "+12% ATK и +12% HP всем юнитам колоды",       "cost": 950,  "req": "pwr_3",   "pos": (4.45, 2.62),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.12},
    "pwr_5":   {"title": "+15% Power",   "desc": "+15% ATK и +15% HP всем юнитам колоды",       "cost": 1600, "req": "pwr_4",   "pos": (5.55, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.15},
    # Нижняя центральная (Синяя — NEW v5.0): Cooldown Босса и Крит
    "cd_1":    {"title": "-3% CD",       "desc": "-3% КД Мирового Босса и +3% крит в бою",      "cost": 300,  "req": "start",   "pos": (0.0, 1.24),    "branch": "cd",         "color": (38, 122, 212), "rim": (122, 206, 255), "icon": "cd",         "val": 3},
    "cd_2":    {"title": "-6% CD",       "desc": "-6% КД Мирового Босса и +6% крит в бою",      "cost": 700,  "req": "cd_1",    "pos": (0.0, 2.48),    "branch": "cd",         "color": (38, 122, 212), "rim": (122, 206, 255), "icon": "cd",         "val": 6},
    "cd_3":    {"title": "-10% CD",      "desc": "-10% КД Мирового Босса и +10% крит в бою",    "cost": 1500, "req": "cd_2",    "pos": (0.0, 3.72),    "branch": "cd",         "color": (38, 122, 212), "rim": (122, 206, 255), "icon": "cd",         "val": 10},
    # Нижняя левая боевая (Бордовая — NEW v5.0): Damage (+ATK колоде)
    "dmg_1":   {"title": "x1.05 DMG",    "desc": "+5% ATK всем юнитам в бою",                   "cost": 300,  "req": "cd_2",    "pos": (-1.15, 3.22),  "branch": "dmg",        "color": (186, 36, 42),  "rim": (255, 118, 118), "icon": "dmg",        "val": 1.05},
    "dmg_2":   {"title": "x1.1 DMG",     "desc": "+10% ATK всем юнитам в бою",                  "cost": 700,  "req": "dmg_1",   "pos": (-2.25, 3.88),  "branch": "dmg",        "color": (186, 36, 42),  "rim": (255, 118, 118), "icon": "dmg",        "val": 1.10},
    "dmg_3":   {"title": "x1.15 DMG",    "desc": "+15% ATK всем юнитам в бою",                  "cost": 1400, "req": "dmg_2",   "pos": (-1.15, 4.46),  "branch": "dmg",        "color": (186, 36, 42),  "rim": (255, 118, 118), "icon": "dmg",        "val": 1.15},
    "dmg_4":   {"title": "x1.2 DMG",     "desc": "+20% ATK всем юнитам в бою",                  "cost": 2500, "req": "dmg_3",   "pos": (-2.25, 5.12),  "branch": "dmg",        "color": (186, 36, 42),  "rim": (255, 118, 118), "icon": "dmg",        "val": 1.20},
    # Нижняя правая боевая (Янтарная — NEW v5.0): Vitality (+HP колоде)
    "vit_1":   {"title": "x1.05 HP",     "desc": "+5% HP всем юнитам в бою",                    "cost": 300,  "req": "cd_2",    "pos": (1.15, 3.22),   "branch": "vit",        "color": (196, 114, 24), "rim": (255, 198, 96),  "icon": "vit",        "val": 1.05},
    "vit_2":   {"title": "x1.1 HP",      "desc": "+10% HP всем юнитам в бою",                   "cost": 700,  "req": "vit_1",   "pos": (2.25, 3.88),   "branch": "vit",        "color": (196, 114, 24), "rim": (255, 198, 96),  "icon": "vit",        "val": 1.10},
    "vit_3":   {"title": "x1.15 HP",     "desc": "+15% HP всем юнитам в бою",                   "cost": 1400, "req": "vit_2",   "pos": (1.15, 4.46),   "branch": "vit",        "color": (196, 114, 24), "rim": (255, 198, 96),  "icon": "vit",        "val": 1.15},
}


DAILY_QUESTS: List[Tuple[str, str, str, int, int, int]] = [
    ('d_wins_3', 'wins', '⚔️ Одержать 3 победы в боях', 3, 35, 150),
    ('d_wins_8', 'wins', '🏆 Одержать 8 побед в боях', 8, 80, 350),
    ('d_dmg_5k', 'damage', '💥 Нанести 5 000 урона', 5000, 45, 200),
    ('d_crate_2', 'crates', '📦 Открыть 2 крейта', 2, 40, 150),
    ('d_sell_3', 'sells', '💵 Продать 3 юнитов', 3, 35, 100),
]

WEEKLY_QUESTS: List[Tuple[str, str, str, int, int, int]] = [
    ('w_wins_25', 'wins', '⚔️ Одержать 25 побед за неделю', 25, 240, 1000),
    ('w_dmg_50k', 'damage', '💥 Нанести 50 000 урона за неделю', 50000, 310, 1200),
    ('w_crate_15', 'crates', '📦 Открыть 15 крейтов за неделю', 15, 210, 800),
    ('w_inf_2', 'infects', '🦠 Заразить 2 врагов за неделю', 2, 350, 1500),
    ('w_sell_15', 'sells', '💵 Продать 15 юнитов за неделю', 15, 180, 600),
]

# История обновлений для игроков (строго без упоминания изменений Админ-панели!)
INITIAL_UPDATE_LOGS: List[Tuple[str, str, str]] = [
    (
        "v2.0",
        "🦃 Thanksgiving Event & Казуальный баланс",
        "• Добавлена вкладка «🦃 Ивент» со сменой меню и 3 ивентовыми модами (Easy / Medium / Hard).\n"
        "• Добавлена валюта 🍗 Turkey Legs и эксклюзивный ивентовый крейт.\n"
        "• Исправлен Luck (честный x2: 0.3% ➔ 0.6%) и переработан баланс ИИ.\n"
        "• Прокачка уровней карт теперь даёт и +ATK, и +HP за каждый уровень.",
    ),
    (
        "v2.5",
        "🌳 Дерево навыков, 🤝 Трейды, 📜 Квесты и 💵 Продажа",
        "• Добавлено «🌳 Дерево навыков» с живой генерацией PNG-картинки за 💎 Gems!\n"
        "• Ветки дерева: 🟣 2x/3x действий Слота #1, 🟢 Luck (только для крейтов), 🟠 Infect Luck, 🟡 Coins и 🔴 Speed.\n"
        "• Добавлены «🤝 Трейды» между игроками, «📜 Квесты» и быстрая продажа юнитов.",
    ),
    (
        "v3.0",
        "🕷💚🦠 Новые классы, Мультиклассы, Ethereal & Legendary Crate",
        "• Добавлены 3 новых боевых класса: 🕷 Movable, 💚 Medic и 🦠 Infect.\n"
        "• Включена система мультиклассов на картах.\n"
        "• Добавлены редкости 🌀 Ethereal и 🩷 Exclusive, 7 новых юнитов и Legendary Crate.",
    ),
    (
        "v3.1",
        "🏢 Cameraman HQ & Speakerman HQ, Инфект Агентов и 💵 Автопродажа",
        "• Добавлены 2 штаба: 📷 Cameraman HQ и 🔊 Speakerman HQ (5 сложностей: Easy → Crazy) и 10 Infected Agents.\n"
        "• В 🦃 Thanksgiving Event добавлены заражённые награды за Easy / Medium / Hard.\n"
        "• В крейтах появилась 💵 Автопродажа юнитов с защитой ✨ Shiny.",
    ),
    (
        "v3.2",
        "👹 Реворк Мирового Босса, 🏛 Трейд Плаза, 🎫 Геймпассы и 🎟 Промокоды",
        "• 💎 Ребаланс экономики гемов и добавление 3 торгуемых Геймпассов-ваучеров: ⚡ Open25, 🍀 Double Lucky и 💰 Double Coins.\n"
        "• 🏛 Открыта «Трейд Плаза»: Стенды за 💰/💎, Доска офферов (LF/FT) и обновлённые P2P-трейды.\n"
        "• 👹 Полный реворк Мирового Босса: уязвимость (+35%), Щит на 50% HP, Контратака, Серверное комбо до x1.5, Вехи 75/50/25%, Ярость <25%, Last Hit и Зал Славы.\n"
        "• 🎟 Добавлены промокоды (/promo) и лимит не более 2 Бустеров в колоде.",
    ),
    (
        "v4.0",
        "🏰 Кланы, 🧬 28 Трейтов, 🕵️‍♂️ Странствующий Торговец и Новый /linkbot",
        "• 🏰 Добавлены Кланы: тег [TAG], роли, казна, 8 веток апгрейдов (до 10 ур.), 4 часовых клан-буста и еженедельные Клановые Войны с наградами для Топ-10, бонусом MVP и 4 личными вехами!\n"
        "• 🧬 Добавлено 28 уникальных Трейтов для юнитов (от Common до 🌀 Ethereal Overlord 0.1%): крутка за 💎 Gems или 🧬 Токены трейтов с защитой от случайной перекрутки редких.\n"
        "• 🕵️‍♂️ Появился Странствующий Торговец (раз в день на 10 минут): 2 случайных крейта со скидкой 50% с открытием пачками, паки токенов/паразитов, обмен монет, скидочный Геймпасс и редкий лимитированный юнит со стоком на весь сервер!\n"
        "• 💀 Повышена сложность боёв на высоких рангах (5 000+ 🏆): более серьёзные и тактичные противники, повышенный доход монет и x2 очков Клановой Войны.\n"
        "• 🤖 Полностью переработан /linkbot: теперь каждый игрок может создать своего собственного бота с нуля — со своей изолированной базой данных и настройкой названия и меню!",
    ),
    (
        "v4.0.1",
        "🧬 38 Трейтов + крутка x5/x10, 🧪 12 Модификаторов, 🌳 32 узла Дерева и Конструктор /linkbot",
        "• 🧬 Ребаланс и расширение Трейтов (28 ➔ 36): усилены Tactician, Phoenix, Golden, Swift Strike, Commander, Plague, Crystal Miner и Reaper! Добавлены 8 новых трейтов: Sturdy, Fury, Sniper, Leech, Guardian, Bloodlust, Chronos (0.5%) и второй Ethereal — 🌀 Celestial (0.1%)!\n"
        "• 🎲 Массовая крутка трейтов x5 / x10 с умным Авто-стопом: при выпадении редкого трейта крутка мгновенно останавливается, а оставшиеся токены или гемы не списываются!\n"
        "• 🧪 Расширены модификаторы боя (5 ➔ 12): +5 хардкорных дебаффов с жирными наградами (Крит врагов, Вампиризм, Проклятие, Огненная арена, Стеклянная пушка) и +2 тактических баффа (Броня отряда, Тренировка +50% XP) + кнопка сброса.\n"
        "• 🌳 Обновлено Дерево навыков (22 ➔ 32 узла): добавлены 2 новые ветки — 🧬 Trait Luck (x1.1–x1.5 к шансам редких трейтов) и ⚔️ Squad Power (+3%–+15% ATK/HP всей колоде)!\n"
        "• 🤖 Глобальный реворк /linkbot: чистый шаблон под любую тематику, свои фракции/ранги/стороны боя, отключаемая и переименовываемая механика захвата и свободное создание/удаление мап (локаций)!",
    ),
    (
        "v4.0.2",
        "💸 Ребаланс экономики, 🌌👑 2 Ультра-трейта (0.05% / 0.01%), 🔥 Бафф Клан-Войн и 🤖 Анти-кликер",
        "• 💸 Исправлена инфляция монет: формула наград переведена на сложение (без мультипликативного взрыва), смягчён потолок бонуса рангов (x4.0), перебалансированы здания кланов и скидка Торговца.\n"
        "• 🔴 Все 8 дебафф-модификаторов боя стали заметно сложнее (2.2x HP, 1.65x статы ИИ, 12% реген, 40% крит x1.8, 40% вампиризм, -75% хил/вамп, Огненная арена 10%/2% и Стеклянная пушка x2.1 с первым ходом врага).\n"
        "• 🧬 Усиленный нерф 16 старших трейтов + анти-стак аур и капы на колоду (+20% 💰, +10%/+2 💎, +25% 🦠) + 2 новых ультра-редких трейта (всего 38): 🌌 Cosmic Singularity (0.05%) и 👑 Apex Sovereign (0.01%)!\n"
        "• 🔥 Бафф наград Клановых Войн: повышены награды Топ-10, бонус MVP (+150💎/+5🧬) и все 4 личные вехи!\n"
        "• 🦃 Ребаланс Upgraded Turkey Toilet: стал в 3 раза реже (0.35%) и значительно сильнее по статам.\n"
        "• 🤖 Добавлена трёхуровневая защита от автокликеров: плавающая кнопка «Ещё бой», детектор ровных интервалов и быстрая 1-клик Эмодзи-капча!",
    ),
    (
        "v4.5",
        "🪲 Bug Event, 🎟 Battle Pass (PNG), 💬 Дуэли и Боссы в чатах, 🏆 Престиж и ♻️ Кузница Пыли",
        "• 🪲 Новый ивент «Bug Event»: 30% шанс случайных «Багов боя» (🐞 Золотой Жук, 💾 Сбой Дюпа x2, 🔀 Инверсия Кода), 🏪 Ивент-Магазин с гарантированным юнитом и 📜 ежедневный Баг-репорт!\n"
        "• 🎟 Первый Battle Pass + 👑 Premium Pass на 30 уровней с живой PNG-лентой (поддерживает темы Престижа!), сбором всех наград в 1 клик и торгуемым ваучером 👑 Premium BP на Плазе!\n"
        "• 💬 Мультиплеер в групповых чатах: ⚔️ дуэли /duel (обычные и ⚖️ Fair Mode на 1-м уровне), 🐞 внезапные Glitch-дропы и 👹 совместные мини-рейды /chatboss с защитой от абуза!\n"
        "• 🏆 Еженедельный мягкий сброс Топ-15 кубков + Лига Престижа (🌟 Звёзды, значок недели, 1 активный титул, 4 PNG-темы и сезонная карта)!\n"
        "• ♻️ Кузница Пыли (переплавка дубликатов в ✨ Пыль ➔ 📘 Книги XP и 🧬 Токены), 🚀 x2 XP / +25% BP XP буст новичкам до 1 500 🏆 и раздел 📺 Verse Talk!",
    ),
    (
        "v4.6",
        "🛠 QoL (Пресеты, Замок, История), 🐷 Копилка БП, 🧬 Пити, 🔥 Винстрик, 💀 Insane Event и ⚖️ Ребаланс",
        "• 🗂 Пресеты колод (5 слотов): сохраняйте, переименовывайте и переключайте сборки в 1 клик!\n"
        "• 🔒 Замок на карты: защищает любимые карты от продажи, переплавки в ✨ Пыль, Плазы и трейда.\n"
        "• 📜 История Трейд Плазы (20 сделок) + исправленный 📖 Индекс (враги Альянса скрыты).\n"
        "• 🧬 Пити на Трейты: гарант 🟣 Epic+ на 35-й крутке и 🟡 Legendary+ на 100-й (работает с x5/x10)!\n"
        "• 🐷 Бесконечная Копилка Battle Pass: после 30 ур. каждые 1 500 BP XP дают награду (x2 для 👑 Premium)!\n"
        "• 🔥 Винстрик (+0.1% к 💰/XP/BP за каждую победу подряд) и 💀 Hardcore Bug Event + 💀 Insane!",
    ),
    (
        "v5.0",
        "📺 TV Man Invasion, ⚒ 7 Крафтов, 🌳 Дерево 2.0 (5 слотов), 🏛 Плаза 2.0, 💸 Экономика 2.0 и 🤝 Рефералы",
        "• ⚡💵 2 новых боевых класса: ⚡ Stun (20% оглушение врага) и 💵 Farm (+20% 💰 и +15% лут за победу)!\n"
        "• 🌳 Дерево навыков 2.0 (50 узлов, новый PNG 1560×1040): 🟣 +1 Unit Slot (5-й слот колоды 5×4!), 🟢 Скидки -5..-15%, 🟡 Лут x1.15..1.65, 🔵 КД/Крит, 🔴 DMG и 🟠 HP!\n"
        "• ⚒ Мастерская Крафтов (/crafts): 8 материалов с дропом в боях и на Боссе + 7 рецептов (включая Camo 2.0, Infected Titan Cinemaman, Hexa Claw и 🌀 Infected Titan Trio)!\n"
        "• 🏛 Трейд Плаза 2.0: вкладка «🔩 Ресурсы» (материалы, 📘 Книги XP и 🧬 Токены), кнопка «➕ Выставить товар», 📊 Средние цены (Avg Price), комиссия 5% и порог 10 побед.\n"
        "• 💸 Экономика 2.0: 💱 Ежедневный обменник монет (/exchange: 10k💰➔50💎, 15k💰➔3🧬), бафф Квестов (35–80 / 180–350 💎) и Ежедневки!\n"
        "• 🤝 Реферальная система (/ref): стартовый бонус другу, награда за 10 побед друга и 4 вехи (до 1 000 💎, 🎫 Ваучера, титула «🤝 Амбассадор» и 👑 Эксклюзивного юнита)!",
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
    {"name": "Infected Chef Cameraman",         "faction": "infected", "rarity": "epic",      "class_type": "Splash, Fire",    "hp": 295, "atk": 78,  "description": "🦃🦠 Заражённый Повар Камерамен из Thanksgiving Event (Easy)."},
    {"name": "Infected Waiter Speakerman",      "faction": "infected", "rarity": "legendary", "class_type": "Movable, Single", "hp": 380, "atk": 118, "description": "🦃🦠 Заражённый Официант Спикермен из Thanksgiving Event (Medium)."},
    {"name": "Infected Turkey Titan Cameraman", "faction": "infected", "rarity": "mythic",    "class_type": "AOE, Fire",       "hp": 560, "atk": 148, "description": "🦃🦠 Заражённый Индейка-Титан Камерамен из Thanksgiving Event (Hard)."},
]

HQ_V32_GEMS_BY_DIFF: Dict[str, Tuple[int, int]] = {
    "easy": (2, 5), "med": (4, 8), "hard": (6, 11), "insane": (9, 15), "crazy": (12, 22),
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

WB_WEAKNESS_CLASSES: Tuple[str, ...] = ("Single", "AOE", "Splash", "Fire", "Movable", "Infect", "Stun")

DEFAULT_SETTINGS: Dict[str, str] = {
    "maintenance": "0",
    "allow_child_bots": "1",
    "starter_card_id": "0",
    "starter_coins": str(INITIAL_COINS),
    # Брендинг бота (меняется владельцем, в т.ч. в дочерних ботах /linkbot)
    "brand_name": "Skibidi Verse: Cards & Infection",
    "brand_welcome": "",
    "brand_placeholder": "Меню Skibidi Verse v5.0...",
    "brand_buttons_json": "{}",
    "factions_json": "{}",
    "rank_leagues_json": "[]",
    "battle_player_side": "",
    "battle_enemy_side": "",
    "capture_enabled": "1",
    "capture_name": "Заражение",
    "capture_emoji": "🦠",
    "capture_item_name": "Паразит",
    "capture_status_label": "Infected",
    "hq_zones_seeded": "0",
    # Кланы, Трейты, Торговец и скрытый 5k+ эндгейм
    "clan_create_coins": "5000",
    "clan_create_gems": "250",
    "last_clan_war_week": "",
    "last_trophy_reset_week": "",
    "prestige_card_id": "0",
    "prestige_card_cost": "35",
    "bp_season_num": "1",
    "bp_season_name": "Season 1: Bugged Out",
    "bp_premium_price": "2000",
    "bp_free_card_id": "0",
    "bp_prem_card_id": "0",
    "bug_chance_pct": "30",
    "bug_shop_card_id": "0",
    "bug_shop_card_price": "1500",
    "vt_title": "",
    "vt_url": "",
    "vt_desc": "",
    "chat_mp_enabled": "1",
    "chat_drop_cd_min": "20",
    "chat_boss_cd_min": "180",
    "trait_roll_gems": "25",
    "merchant_enabled": "1",
    "merchant_last_day": "",
    "merchant_next_ts": "0",
    "merchant_limited_ids": "[]",
    "merchant_limited_price_gems": "15000",
    "merchant_limited_stock": "2",
    "merchant_crate_discount_pct": "50",
    "endgame_threshold": "5000",
    "endgame_hp_base_pct": "15",
    "endgame_atk_base_pct": "12",
    "endgame_step_pct": "10",
    "endgame_smart_focus_pct": "55",
    # Основные модификаторы и цены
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
    "anti_autoclicker": "1",
    "anticlick_min_battles": "12",
    "anticlick_max_battles": "18",
    "wb_cooldown_sec": "60",
    "wb_power_hit_gems": "15",
    "wb_reset_cd_gems": "10",
    "gp_open25_price": "7000",
    "gp_double_lucky_price": "8600",
    "gp_double_coins_price": "10000",
    "ai_easy_mult": "0.70",
    "ai_med_mult": "0.88",
    "ai_hard_mult": "1.08",
    "ai_nightmare_mult": "1.35",
    "ai_crazy_mult": "2.8",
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
    "gem_drop_chance_pct": "45",
    "gem_drop_min": "6",
    "gem_drop_max": "14",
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
    "tg_enemies_insane": "[]",
    "tg_mult_insane": "2.15",
    "tg_team_insane": "4",
    "tg_rew_insane_min": "190",
    "tg_rew_insane_max": "300",
    "tg_inf_card_insane": "0",
    "tg_inf_chance_insane": "0.03",
    "bot_visits": "0",
    "plaza_fee_pct": "5",
    "plaza_min_wins": "10",
    "ref_min_wins": "10",
    "ref_reward_card_id": "0",
}

# Категории настроек для удобной Админ-панели v4.0
SETTING_CATEGORIES: Dict[str, Tuple[str, List[str]]] = {
    "combat": (
        "⚔️ Бои, ИИ и 5k+",
        [
            "ai_easy_mult", "ai_med_mult", "ai_hard_mult", "ai_nightmare_mult", "ai_crazy_mult",
            "ai_rank_exp", "endgame_threshold", "endgame_hp_base_pct", "endgame_atk_base_pct",
            "endgame_step_pct", "endgame_smart_focus_pct", "battle_delay_sec", "anti_autoclicker", "anticlick_min_battles", "anticlick_max_battles",
            "chat_mp_enabled", "chat_drop_cd_min", "chat_boss_cd_min",
            "single_dmg_mult", "splash_side_pct", "aoe_dmg_pct", "movable_dodge_pct",
            "infect_reanim_pct", "infect_mark_bonus",
        ],
    ),
    "econ": (
        "💎 Гемы, XP и Экономика",
        [
            "gem_drop_chance_pct", "gem_drop_min", "gem_drop_max",
            "battle_coins_mult", "battle_trophies_mult", "daily_base_coins",
            "market_comm_pct", "starter_coins", "lvl_atk_pct", "lvl_hp_pct", "xp_per_damage",
        ],
    ),
    "mut": (
        "🦠 Паразиты и Мутации",
        [
            "infected_mult", "shiny_chance_pct", "shiny_bonus_pct",
            "admin_sign_pct", "partner_sign_pct",
            "p_common_price", "p_common_bonus", "p_upgraded_price", "p_upgraded_bonus",
            "p_elite_price", "p_elite_bonus", "pity_step", "pity_max",
        ],
    ),
    "boss": (
        "👹 Мировой Босс",
        ["wb_cooldown_sec", "wb_power_hit_gems", "wb_reset_cd_gems"],
    ),
    "clans_traits": (
        "🏰 Кланы и 🧬 Трейты",
        ["clan_create_coins", "clan_create_gems", "trait_roll_gems"],
    ),
    "shop": (
        "🕵️‍♂️ Торговец и 🎫 Геймпассы",
        [
            "gp_open25_price", "gp_double_lucky_price", "gp_double_coins_price", "bp_premium_price",
            "merchant_limited_price_gems", "merchant_limited_stock", "merchant_crate_discount_pct",
        ],
    ),
}

SETTING_META: Dict[str, Tuple[str, str, float, float]] = {
    "gp_open25_price": ("⚡ Цена Open25 (💎)", "int", 10, 500000),
    "gp_double_lucky_price": ("🍀 Цена Double Lucky (💎)", "int", 10, 500000),
    "gp_double_coins_price": ("💰 Цена Double Coins (💎)", "int", 10, 500000),
    "bp_premium_price": ("👑 Цена Premium Battle Pass (💎)", "int", 50, 500000),
    "merchant_limited_price_gems": ("👑 Цена лимит-юнита Торговца (💎)", "int", 100, 1000000),
    "merchant_limited_stock": ("👑 Сток лимит-юнита (шт.)", "int", 1, 50),
    "merchant_crate_discount_pct": ("📦 Скидка на крейты Торговца (%)", "int", 5, 90),
    "clan_create_coins": ("🏰 Цена создания клана (💰)", "int", 100, 500000),
    "clan_create_gems": ("🏰 Цена создания клана (💎)", "int", 10, 50000),
    "trait_roll_gems": ("🧬 Цена крутки Трейта (💎)", "int", 1, 5000),
    "endgame_threshold": ("💀 Порог усложнения (🏆)", "int", 1000, 50000),
    "endgame_hp_base_pct": ("💀 База +HP ИИ на 5k+ (%)", "float", 0.0, 200.0),
    "endgame_atk_base_pct": ("💀 База +ATK ИИ на 5k+ (%)", "float", 0.0, 200.0),
    "endgame_step_pct": ("💀 Шаг +статов за 1500🏆 (%)", "float", 0.0, 100.0),
    "endgame_smart_focus_pct": ("💀 Шанс умного фокуса ИИ (%)", "float", 0.0, 100.0),
    "starter_coins": ("🎁 Стартовые монеты (💰)", "int", 0, 100000),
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
    "anti_autoclicker": ("🤖 Защита от автокликера (1=ВКЛ, 0=ВЫКЛ)", "int", 0, 1),
    "anticlick_min_battles": ("🤖 Капча: мин. боёв до проверки", "int", 5, 100),
    "anticlick_max_battles": ("🤖 Капча: макс. боёв до проверки", "int", 6, 150),
    "wb_cooldown_sec": ("🌍 КД Мирового Босса (сек)", "int", 5, 600),
    "chat_mp_enabled": ("💬 Чат-мультиплеер (1=ВКЛ, 0=ВЫКЛ)", "int", 0, 1),
    "chat_drop_cd_min": ("🐞 КД Glitch-дропа в чате (мин)", "int", 5, 240),
    "chat_boss_cd_min": ("👹 КД /chatboss в группе (мин)", "int", 10, 720),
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
    "Stun": ("⚡", "20% шанс оглушить цель (пропуск следующего хода)"),
    "Farm": ("💵", "+20% 💰 монет и +15% лута за победу (не стак. >1 в колоде)"),
}

_CARD_CLASSES_LOWER: Dict[str, str] = {k.lower(): k for k in CARD_CLASSES}

PARASITES: Dict[str, Tuple[str, str]] = {
    "common": ("🦠 Обычный паразит", "p_common"),
    "upgraded": ("☣️ Улучшенный паразит", "p_upgraded"),
    "elite": ("💎 Элитный паразит", "p_elite"),
}

SKIBIDI_RANKS: List[Tuple[str, int, float, float, int]] = [
    ("🚽 Skibidi Rookie I", 0, 0.80, 1.00, 0),
    ("🚽 Skibidi Rookie II", 50, 0.85, 1.10, 2),
    ("🚽 Skibidi Rookie III", 100, 0.90, 1.20, 4),
    ("🚽 Skibidi Rookie IV", 150, 0.95, 1.30, 6),
    ("🪖 Skibidi Trooper I", 200, 1.00, 1.40, 10),
    ("🪖 Skibidi Trooper II", 300, 1.05, 1.50, 13),
    ("🪖 Skibidi Trooper III", 400, 1.10, 1.60, 16),
    ("🪖 Skibidi Trooper IV", 500, 1.15, 1.70, 20),
    ("🦾 Skibidi Mutant I", 650, 1.20, 1.80, 25),
    ("🦾 Skibidi Mutant II", 800, 1.30, 1.90, 30),
    ("🦾 Skibidi Mutant III", 950, 1.40, 2.00, 35),
    ("🦾 Skibidi Mutant IV", 1100, 1.50, 2.10, 40),
    ("🧪 Skibidi Scientist I", 1300, 1.80, 2.20, 45),
    ("🧪 Skibidi Scientist II", 1500, 2.50, 2.30, 50),
    ("🧪 Skibidi Scientist III", 1700, 3.20, 2.40, 55),
    ("🧪 Skibidi Scientist IV", 1900, 4.00, 2.50, 60),
    ("🕶 G-Squad I", 2200, 5.00, 2.60, 70),
    ("🕶 G-Squad II", 2500, 6.50, 2.70, 75),
    ("🕶 G-Squad III", 2800, 8.00, 2.80, 80),
    ("🕶 G-Squad IV", 3100, 10.00, 2.90, 90),
    ("👑 G-Toilet I", 3500, 13.00, 3.00, 100),
    ("👑 G-Toilet II", 4000, 15.00, 3.10, 110),
    ("👑 G-Toilet III", 4500, 17.00, 3.20, 120),
    ("👑 G-Toilet IV", 5000, 20.00, 3.30, 135),
    ("🌌 Astro Skibidi I", 5700, 24.00, 3.40, 150),
    ("🌌 Astro Skibidi II", 6500, 28.00, 3.50, 165),
    ("🌌 Astro Skibidi III", 7400, 32.00, 3.60, 180),
    ("🌌 Astro Skibidi IV", 8400, 36.00, 3.70, 200),
    ("🌌 Astro Skibidi V", 9500, 40.00, 3.80, 225),
    ("🌌 Astro Skibidi VI", 10000, 60.00, 3.90, 250),
    ("🌌 Astro Skibidi VII", 15000, 72.00, 4.00, 300),
]

DIFFICULTIES: Dict[str, Tuple[str, str, float, int, int]] = {
    "easy": ("🟢 Easy", "ai_easy_mult", 0.65, -1, 0),
    "med": ("🟡 Medium", "ai_med_mult", 1.0, 0, 5),
    "hard": ("🔴 Hard", "ai_hard_mult", 1.4, 1, 12),
    "nightmare": ("☠️ Nightmare", "ai_nightmare_mult", 1.8, 2, 22),
    "crazy": ("🤯 Crazy", "ai_crazy_mult", 2.5, 3, 35),
}

TG_MODES: Dict[str, str] = {"easy": "🟢 Easy", "med": "🟡 Medium", "hard": "🔴 Hard", "insane": "💀 Insane"}

# 12 модификаторов боя:
# key -> (label, coin_delta, trophy_delta, infect_bonus, extra_dict)
# 12 модификаторов боя (v4.0.2 — хардкорные дебаффы и сбалансированные бонусы)
BATTLE_MODS: Dict[str, Tuple[str, float, float, int, Dict[str, float]]] = {
    "mod_enemy_hp":     ("🔴 2.2x HP врагов (+15%💰/🏆, +6%🦠)",               0.15, 0.15, 6, {}),
    "mod_enemy_stats":  ("🔴 1.65x Статы ИИ (+18%💰/🏆, +6%🦠)",               0.18, 0.18, 6, {}),
    "mod_enemy_regen":  ("🔴 Реген врагов 12%/ход (+15%💰/🏆, +5%🦠)",         0.15, 0.15, 5, {}),
    "mod_enemy_crit":   ("🔴 💥 Крит врагов 40% x1.8 (+15%💰/🏆, +5%🦠)",      0.15, 0.15, 5, {}),
    "mod_enemy_vamp":   ("🔴 🩸 Вампиризм врагов 40% (+15%💰/🏆, +6%🦠)",      0.15, 0.15, 6, {}),
    "mod_curse_heal":   ("🔴 ☠️ Проклятие: хил/вамп -75% (+15%💰/🏆, +4%💎)",  0.15, 0.15, 0, {"gem_ch": 4.0}),
    "mod_fire_arena":   ("🔴 🔥 Огн. арена 10%/2% (+15%💰, +20%⭐XP)",         0.15, 0.00, 0, {"xp": 0.20}),
    "mod_glass_cannon": ("🔴 ⚡ Пушка: враг x2.1 1-м, ты x1.1 (+20%💰,+6%🦠)", 0.20, 0.00, 6, {"xp": 0.15}),
    "mod_player_hp":    ("🟢 1.3x HP вашей колоды (-30%💰)",                  -0.30, 0.00, 0, {}),
    "mod_player_crit":  ("🟢 +20% Крит игрока (-25%💰)",                      -0.25, 0.00, 0, {}),
    "mod_player_armor": ("🟢 🛡 Броня отряда -20% ур. (-25%💰)",              -0.25, 0.00, 0, {}),
    "mod_training_xp":  ("🟢 ⭐ Тренировка +50% XP (-20%💰)",                 -0.20, 0.00, 0, {"xp": 0.50}),
}

CLEAN_FACTIONS: Dict[str, str] = {
    "heroes": "⚔️ Герои",
    "dark": "🌑 Тьма",
    "defenders": "🛡 Защитники",
    "special": "✨ Особые",
}

SKIBIDI_RANK_LEAGUES: List[str] = [
    "🚽 Skibidi Rookie",
    "🪖 Skibidi Trooper",
    "🦾 Skibidi Mutant",
    "🧪 Skibidi Scientist",
    "🕶 G-Squad",
    "👑 G-Toilet",
    "🌌 Astro Skibidi",
    "🌌 Astro Skibidi",
]

CLEAN_RANK_LEAGUES: List[str] = [
    "🌱 Новичок",
    "⚔️ Боец",
    "🛡 Ветеран",
    "🔥 Мастер",
    "💎 Элита",
    "👑 Чемпион",
    "⚡ Титан",
    "🌌 Легенда",
]

ADMIN_PERMS: Dict[str, str] = {
    "manage_cards": "🃏 Карты (создание/редактор/удаление/старт)",
    "manage_rarities": "🌟 Редкости (создание/редактор/удаление)",
    "manage_crates": "📦 Крейты (создание/редактор/шансы)",
    "manage_currencies": "🪙 Валюты и дроп из боёв",
    "manage_events": "🎉 Ивенты, Штабы HQ, Промокоды, Торговец и Логи",
    "manage_settings": "🎛 Настройки баланса, Геймпассов и Брендинга",
    "manage_bosses": "👹 Мировой Босс (спавн, награды, анонс)",
    "manage_economy": "💰 Выдача ресурсов, карт, Токенов и Геймпассов",
    "manage_users": "👥 Игроки, Кланы и баны",
    "broadcast": "📢 Рассылка",
    "sign_admin": "👑 Админ-сигна (+10% ATK/HP)",
    "manage_child_bots": "🤖 Управление дочерними ботами",
    "manage_admins": "👮 Админы, Партнёры, техработы, БД",
}

# ==============================================================================
# 1.4 ИЗОЛИРОВАННЫЙ РАНТАЙМ-КОНТЕКСТ ДЛЯ КАЖДОГО БОТА (ГЛАВНОГО И ДОЧЕРНИХ)
# ==============================================================================

@dataclass
class BotRuntimeContext:
    """Хранит полностью изолированное состояние одного бота (своя БД, настройки, бои, трейды)."""
    db_path: str
    owner_id: int
    is_child: bool = False
    child_db_id: int = 0
    template: str = "skibidi"
    hq_zones: List[Dict[str, Any]] = field(default_factory=list)
    settings: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SETTINGS))
    rarities: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_battles: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    users_in_battle: Set[int] = field(default_factory=set)
    user_battle_locks: Dict[int, asyncio.Lock] = field(default_factory=dict)
    user_trait_locks: Dict[int, asyncio.Lock] = field(default_factory=dict)
    ac_state: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    user_last_battle_ts: Dict[int, float] = field(default_factory=dict)
    active_trades: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    wb_hit_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    chat_duels: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    chat_drops: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    chat_bosses: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    chat_msg_counters: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    chat_member_count_cache: Dict[int, Tuple[int, float]] = field(default_factory=dict)
    chat_drop_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    chat_boss_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_active_ts: Dict[int, float] = field(default_factory=dict)
    shadow_cache: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    shadow_farm_tasks: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    pending_db_uploads: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    db: Any = None


MAIN_CTX = BotRuntimeContext(db_path=DB_PATH, owner_id=OWNER_ID, is_child=False, child_db_id=0)
CURRENT_CTX: contextvars.ContextVar[BotRuntimeContext] = contextvars.ContextVar("bot_ctx", default=MAIN_CTX)
BOT_CONTEXTS: Dict[int, BotRuntimeContext] = {}  # bot_id -> BotRuntimeContext
MAIN_BOT: Optional[Bot] = None
MAIN_DP: Optional[Dispatcher] = None


def get_ctx() -> BotRuntimeContext:
    return CURRENT_CTX.get()


def get_owner_id() -> int:
    return get_ctx().owner_id


class _DBProxy:
    """Прозрачно направляет все вызовы `db.*` в изолированную БД текущего активного бота."""
    def __getattr__(self, name: str) -> Any:
        return getattr(get_ctx().db, name)


db: Any = _DBProxy()


def get_user_battle_lock(uid: int) -> asyncio.Lock:
    locks = get_ctx().user_battle_locks
    lock = locks.get(uid)
    if lock is None:
        lock = asyncio.Lock()
        locks[uid] = lock
    return lock


def cfg_str(k: str) -> str:
    return str(get_ctx().settings.get(k, DEFAULT_SETTINGS.get(k, "")))


def cfg_float(k: str) -> float:
    try:
        return float(get_ctx().settings.get(k, DEFAULT_SETTINGS[k]))
    except (ValueError, TypeError):
        return float(DEFAULT_SETTINGS[k])


def cfg_int(k: str) -> int:
    try:
        return int(float(get_ctx().settings.get(k, DEFAULT_SETTINGS[k])))
    except (ValueError, TypeError):
        return int(float(DEFAULT_SETTINGS[k]))


def cfg_id_list(k: str) -> List[int]:
    raw = get_ctx().settings.get(k, DEFAULT_SETTINGS.get(k, "[]"))
    try:
        arr = json.loads(raw)
        if isinstance(arr, list):
            return [int(x) for x in arr]
    except Exception:
        pass
    return []


def get_brand_buttons() -> Dict[str, str]:
    raw = cfg_str("brand_buttons_json")
    try:
        d = json.loads(raw or "{}")
        if isinstance(d, dict):
            return {k: str(d.get(k) or v)[:26] for k, v in DEFAULT_MENU_BUTTONS.items()}
    except Exception:
        pass
    return dict(DEFAULT_MENU_BUTTONS)


def get_menu_btn(key: str) -> str:
    return get_brand_buttons().get(key, DEFAULT_MENU_BUTTONS.get(key, key))


def get_gamepass_price(pass_key: str) -> int:
    return max(1, cfg_int(GAMEPASSES[pass_key][2])) if pass_key in GAMEPASSES else 999999


def parse_float(raw: Optional[str]) -> float:
    s = (raw or "").strip().replace("%", "").replace("x", "").replace("х", "").replace(",", ".").strip()
    val = float(s)
    if val != val or val in (float("inf"), float("-inf")):
        raise ValueError("Invalid float")
    return val


def parse_card_classes(raw: Any) -> List[str]:
    if isinstance(raw, dict):
        raw = raw.get("class_type", "")
    parts = [str(x).strip() for x in raw] if isinstance(raw, (list, tuple, set)) else [
        p.strip() for p in re.split(r"[,/|;+]+", str(raw or "")) if p.strip()
    ]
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


def get_rarity(key: str) -> Dict[str, Any]:
    r_cache = get_ctx().rarities
    if key in r_cache:
        return r_cache[key]
    return {"key": key, "name": key.capitalize(), "emoji": "⚪️", "weight": 1, "infect_chance": 1.0, "has_serial": 0}


def sorted_rarities(reverse: bool = False) -> List[Dict[str, Any]]:
    return sorted(get_ctx().rarities.values(), key=lambda r: (r["weight"], r["name"]), reverse=reverse)


def get_active_events() -> Tuple[float, int, float, int]:
    now = int(time.time())
    l_end, c_end = cfg_int("luck_event_end"), cfg_int("coin_event_end")
    l_mult = cfg_float("luck_event_mult") if l_end > now else 1.0
    c_mult = cfg_float("coin_event_mult") if c_end > now else 1.0
    return l_mult, max(0, l_end - now), c_mult, max(0, c_end - now)


def get_factions() -> Dict[str, str]:
    """Возвращает кастомные фракции текущего бота (или дефолтные)."""
    raw = cfg_str("factions_json")
    if raw and raw != "{}":
        try:
            d = json.loads(raw)
            if isinstance(d, dict) and d:
                return {str(k): str(v) for k, v in d.items()}
        except Exception:
            pass
    return dict(CLEAN_FACTIONS if (get_ctx().is_child and get_ctx().template == "clean") else FACTIONS)


def is_capture_enabled() -> bool:
    """Проверяет, включена ли механика захвата/заражения в текущем боте."""
    return cfg_str("capture_enabled") != "0"


def get_capture_meta() -> Dict[str, str]:
    """Возвращает настроенные названия механики захвата под тематику бота."""
    return {
        "name": cfg_str("capture_name") or "Заражение",
        "emoji": cfg_str("capture_emoji") or "🦠",
        "item": cfg_str("capture_item_name") or "Паразит",
        "status": cfg_str("capture_status_label") or "Infected",
    }


def get_battle_sides() -> Tuple[str, str]:
    p_side = cfg_str("battle_player_side")
    e_side = cfg_str("battle_enemy_side")
    if not p_side:
        p_side = "Ваша команда" if (get_ctx().is_child and get_ctx().template == "clean") else "Skibidi"
    if not e_side:
        e_side = "Противники" if (get_ctx().is_child and get_ctx().template == "clean") else "Alliance"
    return p_side, e_side


def get_rank_leagues() -> List[str]:
    raw = cfg_str("rank_leagues_json")
    if raw and raw != "[]":
        try:
            arr = json.loads(raw)
            if isinstance(arr, list) and len(arr) >= 7:
                return [str(x) for x in arr[:8]]
        except Exception:
            pass
    return list(CLEAN_RANK_LEAGUES if (get_ctx().is_child and get_ctx().template == "clean") else SKIBIDI_RANK_LEAGUES)


def get_hq_zones(active_only: bool = False) -> List[Dict[str, Any]]:
    zones = list(get_ctx().hq_zones)
    return [z for z in zones if z.get("active", 1)] if active_only else zones


def get_hq_zone(zone_key: str) -> Optional[Dict[str, Any]]:
    for z in get_ctx().hq_zones:
        if z["zone_key"] == zone_key:
            return z
    return None


def get_rank_info(trophies: int) -> Tuple[int, str, float, float, int]:
    leagues = get_rank_leagues()
    roman_4 = ("I", "II", "III", "IV")
    roman_7 = ("I", "II", "III", "IV", "V", "VI", "VII")
    res_idx = 0
    for idx, (_, req, _, _, _) in enumerate(SKIBIDI_RANKS):
        if trophies >= req:
            res_idx = idx
        else:
            break
    _, _, dm, rm, ib = SKIBIDI_RANKS[res_idx]
    if res_idx < 24:
        lg = leagues[res_idx // 4]
        rn = f"{lg} {roman_4[res_idx % 4]}"
    else:
        lg = leagues[6] if len(leagues) > 6 else leagues[-1]
        rn = f"{lg} {roman_7[min(6, res_idx - 24)]}"
    return (res_idx, rn, dm, rm, ib)


def get_parasite_info(p_key: str) -> Tuple[str, str, int, float]:
    cm = get_capture_meta()
    item_word = cm["item"]
    emo = cm["emoji"]
    labels = {
        "common": (f"{emo} Обычный ({item_word})", "p_common"),
        "upgraded": (f"☣️ Улучшенный ({item_word})", "p_upgraded"),
        "elite": (f"💎 Элитный ({item_word})", "p_elite"),
    }
    name, col = labels.get(p_key, PARASITES[p_key])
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
    luck = infect = coins = speed = trait_luck = squad_power = 1.0
    loot_mult = dmg_mult = hp_mult = 1.0
    slot1_actions = 1
    max_deck_size = MAX_DECK_SIZE
    cost_disc_pct = 0.0
    cd_red_pct = 0.0
    cap_on = is_capture_enabled()
    for nk in unlocked:
        nd = UPGRADE_TREE_NODES.get(nk)
        if not nd:
            continue
        br, val = nd["branch"], nd["val"]
        if br == "luck":
            luck = max(luck, float(val))
        elif br == "infect" and cap_on:
            infect = max(infect, float(val))
        elif br == "coins":
            coins = max(coins, float(val))
        elif br == "speed":
            speed = max(speed, float(val))
        elif br == "actions":
            slot1_actions = max(slot1_actions, int(val))
        elif br == "unit_slot":
            max_deck_size = max(max_deck_size, int(val))
        elif br == "trait_luck":
            trait_luck = max(trait_luck, float(val))
        elif br == "power":
            squad_power = max(squad_power, float(val))
        elif br == "cost":
            cost_disc_pct = max(cost_disc_pct, float(val))
        elif br == "loot":
            loot_mult = max(loot_mult, float(val))
        elif br == "dmg":
            dmg_mult = max(dmg_mult, float(val))
        elif br == "vit":
            hp_mult = max(hp_mult, float(val))
        elif br == "cd":
            cd_red_pct = max(cd_red_pct, float(val))
    return {
        "luck": luck,
        "infect": infect,
        "coins": coins,
        "speed": speed,
        "slot1_actions": slot1_actions,
        "max_deck_size": max_deck_size,
        "trait_luck": trait_luck,
        "squad_power": squad_power,
        "cost_disc_pct": cost_disc_pct,
        "loot_mult": loot_mult,
        "dmg_mult": dmg_mult,
        "hp_mult": hp_mult,
        "cd_red_pct": cd_red_pct,
        "unlocked": unlocked,
    }


def get_user_max_deck_size(u: Optional[Dict[str, Any]]) -> int:
    """Возвращает лимит слотов колоды игрока (4 базово, 5 при открытом узле +1 Unit Slot)."""
    return int(get_user_tree_bonuses(u)["max_deck_size"])


def apply_tree_discount(price: int, disc_pct: float) -> int:
    """Применяет скидку ветки Cost Дерева навыков (-5% / -10% / -15%)."""
    p = max(1, int(price))
    d = max(0.0, min(50.0, float(disc_pct)))
    return max(1, int(round(p * (1.0 - d / 100.0)))) if d > 0 else p


def get_deck_farm_bonuses(deck: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Бонусы нового класса 💵 Farm (+20% монет и +15% дропа лута, не стакается >1 в колоде)."""
    has_farm = any(has_class(c, "Farm") for c in (deck or []))
    return {
        "has_farm": has_farm,
        "coins_bonus": 0.20 if has_farm else 0.0,
        "loot_bonus": 0.15 if has_farm else 0.0,
        "gem_ch_bonus": 5.0 if has_farm else 0.0,
    }


# ==============================================================================
# v5.0 ЭТАП 2: ⚒ МАСТЕРСКАЯ КРАФТОВ (8 МАТЕРИАЛОВ + 7 РЕЦЕПТОВ)
# ==============================================================================

MAX_ACTIVE_CRAFTS = 3
CRAFT_SPEEDUP_GEMS_PER_HOUR = 15

# key -> (emoji, name, where_to_get)
CRAFT_MATERIALS: Dict[str, Tuple[str, str, str]] = {
    "metal_plate": ("🔩", "Metal Plate", "Падает за победы во всех боях и на Мировом Боссе"),
    "halo":        ("😇", "Halo",        "Арена Easy/Medium и Cameraman HQ"),
    "toilet_head": ("🚽", "Toilet Head", "Арена Easy/Medium и Speakerman HQ"),
    "laser":       ("🔫", "Laser",       "Арена Hard+, Bug Event и Мировой Босс"),
    "jetpack":     ("🚀", "Jetpack",     "Арена Hard+, Cameraman HQ и Мировой Босс"),
    "speaker":     ("🔊", "Speaker",     "Speakerman HQ и Мировой Босс"),
    "glasses":     ("🕶", "Glasses",     "Арена Hard+, TV Man HQ и Мировой Босс"),
    "claw":        ("🦾", "Claw",        "Арена Nightmare+, TV Man HQ и Мировой Босс"),
}

# 7 рецептов Мастерской Крафтов (все со скриншотов + 🌀 Infected Titan Trio)
CRAFT_RECIPES: Dict[str, Dict[str, Any]] = {
    "holy_toilet": {
        "title": "Holy Toilet",
        "result_name": "Holy Toilet",
        "rarity": "epic",
        "is_infected": 0,
        "duration_sec": 3 * 3600,
        "coins": 2000,
        "cards": [
            {"name": "Skibidi toilet", "qty": 5, "min_lvl": 5},
        ],
        "mats": {"halo": 3, "metal_plate": 5},
    },
    "hydra_spider": {
        "title": "Hydra Spider Toilet",
        "result_name": "Hydra Spider Toilet",
        "rarity": "epic",
        "is_infected": 0,
        "duration_sec": 3 * 3600,
        "coins": 2000,
        "cards": [
            {"name": "Strider Toilet", "qty": 3, "min_lvl": 10},
        ],
        "mats": {"toilet_head": 3, "metal_plate": 5},
    },
    "camo_20": {
        "title": "Camo Toilet 2.0",
        "result_name": "Camo Toilet 2.0",
        "rarity": "legendary",
        "is_infected": 0,
        "duration_sec": 6 * 3600,
        "coins": 5000,
        "cards": [
            {"name": "Camo toilet", "qty": 5, "min_lvl": 12},
        ],
        "mats": {"laser": 3, "metal_plate": 20},
    },
    "gtoilet_20": {
        "title": "G-toilet 2.0",
        "result_name": "G-toilet 2.0",
        "rarity": "mythic",
        "is_infected": 0,
        "duration_sec": 12 * 3600,
        "coins": 20000,
        "cards": [
            {"name": "G-toilet", "qty": 3, "min_lvl": 20},
        ],
        "mats": {"laser": 5, "jetpack": 4, "metal_plate": 50},
    },
    "inf_titan_cinema": {
        "title": "Infected Titan Cinemaman",
        "result_name": "Infected Titan Cinemaman",
        "rarity": "mythic",
        "is_infected": 1,
        "duration_sec": 12 * 3600,
        "coins": 50000,
        "cards": [
            {"name": "Infected Titan TV Man", "qty": 1, "min_lvl": 50},
        ],
        "mats": {"speaker": 3, "jetpack": 5, "metal_plate": 100},
    },
    "hexa_claw": {
        "title": "Hexa Claw Toilet",
        "result_name": "Hexa Claw Toilet",
        "rarity": "exclusive",
        "is_infected": 0,
        "duration_sec": 12 * 3600,
        "coins": 45000,
        "cards": [
            {"name": "Claw Wheeler Toilet", "qty": 5, "min_lvl": 25},
        ],
        "mats": {"claw": 5, "glasses": 10, "metal_plate": 100},
    },
    "inf_titan_trio": {
        "title": "Infected Titan Trio",
        "result_name": "Infected Titan Trio",
        "rarity": "ethereal",
        "is_infected": 1,
        "duration_sec": 12 * 3600,
        "coins": 100000,
        "cards": [
            {"name": "Infected Titan Cameraman", "qty": 1, "min_lvl": 35},
            {"name": "Infected Titan Speakerman", "qty": 1, "min_lvl": 35},
            {"name": "Infected Titan TV Man", "qty": 1, "min_lvl": 35},
        ],
        "mats": {"speaker": 5, "jetpack": 5, "laser": 5, "metal_plate": 150},
    },
}


def fmt_material_short(mat_key: str, qty: int = 1) -> str:
    ico, name, _ = CRAFT_MATERIALS.get(mat_key, ("🔩", mat_key, ""))
    return f"{ico} {name} x{qty}"


def format_materials_inline(mats: Dict[str, int]) -> str:
    parts = [fmt_material_short(k, v) for k, v in mats.items() if v > 0 and k in CRAFT_MATERIALS]
    return ", ".join(parts)


def roll_battle_materials(
    source: str,
    mode_tag: str,
    loot_mult: float = 1.0,
    farm_bonus: float = 0.0,
) -> Dict[str, int]:
    """
    Генерирует дроп материалов крафта за победу в бою или добивание Мирового Босса.
    Учитывает ветку Дерева 2.0 `loot_mult` и бонус класса `💵 Farm`.
    """
    eff_m = max(1.0, float(loot_mult)) * (1.0 + max(0.0, float(farm_bonus)))
    drops: Dict[str, int] = {}

    def _try(mkey: str, chance_pct: float, mn: int, mx: int) -> None:
        if (random.random() * 100.0) < min(98.0, chance_pct * eff_m):
            base_q = random.randint(mn, max(mn, mx))
            qty = max(1, int(round(base_q * (1.0 + (eff_m - 1.0) * 0.5))))
            drops[mkey] = drops.get(mkey, 0) + qty

    if source == "arena":
        if mode_tag in ("easy", "med"):
            _try("metal_plate", 65.0, 1, 2)
            _try("halo", 16.0 if mode_tag == "easy" else 22.0, 1, 1)
            _try("toilet_head", 16.0 if mode_tag == "easy" else 22.0, 1, 1)
        elif mode_tag == "hard":
            _try("metal_plate", 80.0, 2, 4)
            _try("laser", 20.0, 1, 1)
            _try("jetpack", 18.0, 1, 1)
            _try("glasses", 16.0, 1, 1)
        else:  # nightmare / crazy
            _try("metal_plate", 92.0, 3, 5)
            _try("claw", 22.0 if mode_tag == "nightmare" else 28.0, 1, 1)
            _try("laser", 22.0, 1, 1)
            _try("jetpack", 22.0, 1, 1)
            _try("glasses", 20.0, 1, 1)
    elif source == "hq":
        z_parts = mode_tag.split(":", 1)
        zone = z_parts[0] if z_parts else "cam"
        diff = z_parts[1] if len(z_parts) > 1 else "easy"
        hi = diff in ("hard", "insane", "crazy")
        _try("metal_plate", 85.0 if hi else 70.0, 2 if hi else 1, 5 if hi else 3)
        if zone == "cam":
            _try("halo", 26.0, 1, 1)
            if hi:
                _try("jetpack", 26.0 if diff != "crazy" else 34.0, 1, 1)
        elif zone == "spk":
            _try("toilet_head", 26.0, 1, 1)
            if hi:
                _try("speaker", 26.0 if diff != "crazy" else 34.0, 1, 1)
        elif zone == "tv":
            _try("glasses", 30.0 if hi else 20.0, 1, 1)
            if hi:
                _try("claw", 28.0 if diff != "crazy" else 36.0, 1, 1)
        else:
            _try(random.choice(("laser", "jetpack", "speaker", "glasses", "claw")), 24.0 if hi else 14.0, 1, 1)
    elif source == "event":
        hi = mode_tag in ("hard", "insane")
        _try("metal_plate", 85.0 if hi else 68.0, 2 if hi else 1, 5 if mode_tag == "insane" else 3)
        _try("laser", 30.0 if hi else 18.0, 1, 1)
        if hi:
            _try("jetpack", 24.0, 1, 1)
            _try("glasses", 22.0, 1, 1)
            if mode_tag == "insane":
                _try("claw", 28.0, 1, 1)
    elif source == "wb_hit":
        _try("metal_plate", 35.0, 1, 2)
    elif source == "wb_kill":
        _try("metal_plate", 100.0, 12, 24)
        for rk in random.sample(["speaker", "jetpack", "laser", "glasses", "claw"], k=2):
            _try(rk, 100.0, 1, 2)
    return drops


# ==============================================================================
# v5.0 ЭТАП 3: 🏛 ТРЕЙД ПЛАЗА 2.0 (РЕСУРСЫ + AVG PRICE) И 💸 ЭКОНОМИКА 2.0
# ==============================================================================

PLAZA_RES_MAX_LOTS_PER_USER = 8

# Каталог торгуемых на Плазе ресурсов: res_key -> (emoji, name, category)
# category: "mat" (материалы крафта) | "cons" (расходники)
PLAZA_RES_CATALOG: Dict[str, Tuple[str, str, str]] = {
    "mat:metal_plate": ("🔩", "Metal Plate",     "mat"),
    "mat:halo":        ("😇", "Halo",            "mat"),
    "mat:toilet_head": ("🚽", "Toilet Head",     "mat"),
    "mat:laser":       ("🔫", "Laser",           "mat"),
    "mat:jetpack":     ("🚀", "Jetpack",         "mat"),
    "mat:speaker":     ("🔊", "Speaker",         "mat"),
    "mat:glasses":     ("🕶", "Glasses",         "mat"),
    "mat:claw":        ("🦾", "Claw",            "mat"),
    "xp_books":        ("📘", "Книга XP",        "cons"),
    "trait_tokens":    ("🧬", "Токен трейтов",   "cons"),
}

# 💱 Ежедневный обменник монет в Лабе (вывод лишних монет у топов):
# offer_key -> {title, cost_coins, rew_kind, rew_qty, daily_limit}
COIN_EXCHANGE_OFFERS: Dict[str, Dict[str, Any]] = {
    "c2g": {
        "title": "10 000 💰 ➔ 50 💎",
        "cost_coins": 10000,
        "rew_kind": "gems",
        "rew_qty": 50,
        "daily_limit": 3,
    },
    "c2t": {
        "title": "15 000 💰 ➔ 3x 🧬 Токена",
        "cost_coins": 15000,
        "rew_kind": "tokens",
        "rew_qty": 3,
        "daily_limit": 2,
    },
}


def fmt_plaza_res(res_key: str, qty: int = 1) -> str:
    ico, name, _ = PLAZA_RES_CATALOG.get(res_key, ("📦", res_key, "mat"))
    return f"{ico} {name} x{qty}" if qty > 1 else f"{ico} {name}"


def get_plaza_fee_pct_v50() -> float:
    """Возвращает процент комиссии Трейд Плазы (по умолчанию 5%)."""
    for k in ("plaza_fee_pct", "market_fee_pct", "booth_fee_pct"):
        raw = cfg_str(k)
        if raw != "":
            try:
                return max(0.0, min(50.0, float(raw)))
            except ValueError:
                pass
    return 5.0


def fmt_unit_price_num(val: float) -> str:
    if val >= 100:
        return f"{int(round(val)):,}"
    if abs(val - round(val)) < 0.05:
        return f"{int(round(val)):,}"
    return f"{val:.1f}"


# ==============================================================================
# v5.0 ЭТАП 4: 🤝 РЕФЕРАЛЬНАЯ СИСТЕМА И ВЕХИ НАГРАД
# ==============================================================================

REF_FRIEND_START_BONUS: Dict[str, int] = {
    "coins": 500,
    "gems": 30,
    "xp_books": 1,
}

REF_INVITER_ACTIVE_REWARD: Dict[str, int] = {
    "gems": 150,
    "tokens": 2,
    "coins": 1500,
    "bp_xp": 50,
}

# Вехи за количество активных друзей (прошедших порог ref_min_wins побед):
# (need_active_refs, key, title, spec_dict)
REF_MILESTONES: List[Tuple[int, str, str, Dict[str, Any]]] = [
    (1,  "m1",  "1 друг: +100💎, +2📘",                      {"gems": 100,  "xp_books": 2}),
    (3,  "m3",  "3 друга: +250💎, +5🧬, +5📘",               {"gems": 250,  "tokens": 5,  "xp_books": 5}),
    (5,  "m5",  "5 друзей: +500💎, +10🧬, +1🎫 Ваучер",      {"gems": 500,  "tokens": 10, "voucher": True}),
    (10, "m10", "10 друзей: +1000💎, 🏷 Титул + 👑 Юнит",    {"gems": 1000, "title": "t_ref_amb", "exclusive_card": True}),
]

V50_UPDATE_LOG_TUPLE = (
    "v5.0",
    "📺 TV Man Invasion, ⚒ 7 Крафтов, 🌳 Дерево 2.0 (5 слотов), 🏛 Плаза 2.0, 💸 Экономика 2.0 и 🤝 Рефералы",
    "• ⚡💵 2 новых боевых класса: ⚡ Stun (20% оглушение врага) и 💵 Farm (+20% 💰 и +15% лут за победу)!\n"
    "• 🌳 Дерево навыков 2.0 (50 узлов, новый PNG 1560×1040): 🟣 +1 Unit Slot (5-й слот колоды 5×4!), 🟢 Скидки -5..-15%, 🟡 Лут x1.15..1.65, 🔵 КД/Крит, 🔴 DMG и 🟠 HP!\n"
    "• ⚒ Мастерская Крафтов (/crafts): 8 материалов с дропом в боях и на Боссе + 7 рецептов (включая Camo 2.0, Infected Titan Cinemaman, Hexa Claw и 🌀 Infected Titan Trio)!\n"
    "• 🏛 Трейд Плаза 2.0: вкладка «🔩 Ресурсы» (материалы, 📘 Книги XP и 🧬 Токены), кнопка «➕ Выставить товар», 📊 Средние цены (Avg Price), комиссия 5% и порог 10 побед.\n"
    "• 💸 Экономика 2.0: 💱 Ежедневный обменник монет (/exchange: 10k💰➔50💎, 15k💰➔3🧬), бафф Квестов (35–80 / 180–350 💎) и Ежедневки!\n"
    "• 🤝 Реферальная система (/ref): стартовый бонус другу, награда за 10 побед друга и 4 вехи (до 1 000 💎, 🎫 Ваучера, титула «🤝 Амбассадор» и 👑 Эксклюзивного юнита)!",
)






def _visible_tree_nodes() -> Dict[str, Dict[str, Any]]:
    cap_on = is_capture_enabled()
    return {k: v for k, v in UPGRADE_TREE_NODES.items() if cap_on or v["branch"] != "infect"}


def get_available_tree_nodes(unlocked: Set[str]) -> List[str]:
    vis = _visible_tree_nodes()
    return [nk for nk, nd in vis.items() if nk not in unlocked and (nd["req"] is None or nd["req"] in unlocked)]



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


def calc_crate_luck(event_luck: float, tree_luck: float, gp_lucky: Any = 1.0, clan_luck_add: float = 0.0) -> float:
    """Аддитивное сложение удачи в крейтах (Дерево x1.5 + Double Lucky x2 = x2.5 + Клан)."""
    gp_val = 2.0 if gp_lucky is True else (1.0 if gp_lucky is False else float(gp_lucky))
    bonus = (
        max(0.0, float(event_luck) - 1.0)
        + max(0.0, float(tree_luck) - 1.0)
        + max(0.0, gp_val - 1.0)
        + max(0.0, float(clan_luck_add))
    )
    return round(1.0 + bonus, 4)


def calc_crate_probs(
    cards_map: Dict[str, Any],
    all_cards_by_id: Dict[str, Dict[str, Any]],
    luck_mult: float = 1.0,
) -> List[Tuple[Dict[str, Any], float]]:
    """Точный расчёт шансов крейта с приоритетом от самых редких карт вниз (Ethereal 0.1% * 2.5 = ровно 0.25%)."""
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

    base_entries = [(co, (wf / tot_w) * 100.0) for co, wf in raw]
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

    groups: Dict[Tuple[int, float], List[Tuple[Dict[str, Any], float]]] = {}
    for co, p in rare_items:
        groups.setdefault((int(get_rarity(co["rarity"])["weight"]), round(p, 6)), []).append((co, p))

    max_rare_budget, used_budget = 95.0, 0.0
    boosted_rare: List[Tuple[Dict[str, Any], float]] = []
    for gk in sorted(groups.keys(), key=lambda x: (-x[0], x[1])):
        entries = groups[gk]
        want_sum = sum(p * luck_mult for _, p in entries)
        rem_budget = max(0.0, max_rare_budget - used_budget)
        if rem_budget <= 0.0:
            boosted_rare.extend((co, 0.0) for co, _ in entries)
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

    rem_common = max(0.0, 100.0 - used_budget)
    c_sum = sum(p for _, p in common_items)
    adj_common = [(co, round((p / c_sum) * rem_common, 6) if c_sum > 0 else 0.0) for co, p in common_items]
    return boosted_rare + adj_common


def fmt_pct(v: float) -> str:
    return f"{float(v):.6f}".rstrip("0").rstrip(".") or "0"


def fmt_time_left(sec: int) -> str:
    if sec <= 0:
        return "0м"
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}ч {m}м" if h > 0 else (f"{m}м {s}с" if m > 0 else f"{s}с")


def xp_needed(level: int) -> float:
    return 0.0 if level >= MAX_CARD_LEVEL else round(45.0 * (level ** 1.35), 1)


def apply_card_xp(level: int, xp: float, gained: float) -> Tuple[int, float, int]:
    if level >= MAX_CARD_LEVEL or gained <= 0:
        return min(level, MAX_CARD_LEVEL), (0.0 if level >= MAX_CARD_LEVEL else xp), 0
    xp, ups = round(xp + gained, 2), 0
    while level < MAX_CARD_LEVEL:
        need = xp_needed(level)
        if xp >= need:
            xp, level, ups = round(xp - need, 2), level + 1, ups + 1
        else:
            break
    return level, (0.0 if level >= MAX_CARD_LEVEL else xp), ups


def current_daily_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def current_weekly_key() -> str:
    iso = datetime.now(timezone.utc).isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


# ==============================================================================
# 1.5 ГЕНЕРАТОР PNG-КАРТИНКИ ДЕРЕВА НАВЫКОВ (PILLOW)
# ==============================================================================

_FONT_CACHE: Dict[int, Any] = {}


def _get_font(size: int) -> Any:
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/verdanab.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ):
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


def _hex_points(cx: float, cy: float, r: float) -> List[Tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(60 * i)), cy + r * math.sin(math.radians(60 * i))) for i in range(6)]


def _draw_text_outlined(draw: ImageDraw.ImageDraw, pos: Tuple[float, float], text: str, font: Any, fill: Tuple[int, int, int], outline: Tuple[int, int, int] = (18, 18, 22), anchor: str = "mm", stroke: int = 2) -> None:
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
        draw.rounded_rectangle([cx - 20, cy - 18, cx + 20, cy + 18], radius=9, fill=tone((255, 195, 55)), outline=tone((150, 85, 10)), width=3)
        draw.ellipse([cx - 12, cy - 8, cx - 3, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx + 3, cy - 8, cx + 12, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx - 8, cy - 4, cx - 5, cy + 1], fill=(20, 20, 35))
        draw.ellipse([cx + 5, cy - 4, cx + 8, cy + 1], fill=(20, 20, 35))
        draw.arc([cx - 6, cy + 4, cx + 6, cy + 12], start=15, end=165, fill=(40, 25, 10), width=3)
    elif icon == "luck":
        draw.arc([cx - 16, cy - 14, cx + 16, cy + 18], start=330, end=210, fill=tone((235, 175, 25)), width=7)
        draw.arc([cx - 16, cy - 14, cx + 16, cy + 18], start=330, end=210, fill=tone((255, 225, 95)), width=3)
    elif icon == "coins":
        draw.ellipse([cx - 18, cy - 18, cx + 18, cy + 18], fill=tone((255, 205, 35)), outline=tone((150, 105, 10)), width=3)
        _draw_text_outlined(draw, (cx, cy + 1), "$", _get_font(18), tone((255, 245, 170)), stroke=1)
    elif icon == "infect":
        draw.ellipse([cx - 16, cy - 13, cx + 16, cy + 16], fill=tone((48, 48, 56)), outline=tone((20, 20, 25)), width=3)
        for ox, oy in ((-6, -3), (6, -3), (0, 5), (-10, 6), (10, 6)):
            draw.ellipse([cx + ox - 3, cy + oy - 3, cx + ox + 3, cy + oy + 3], fill=tone((235, 35, 35)))
    elif icon == "speed":
        draw.polygon([(cx + 3, cy - 20), (cx - 12, cy + 2), (cx - 1, cy + 2), (cx - 5, cy + 20), (cx + 12, cy - 3), (cx + 1, cy - 3)], fill=tone((65, 205, 255)), outline=tone((15, 60, 120)))
    elif icon == "actions":
        draw.polygon([(cx - 14, cy + 13), (cx + 10, cy - 15), (cx + 15, cy - 10), (cx - 10, cy + 17)], fill=tone((220, 235, 255)), outline=tone((40, 20, 80)))
        draw.polygon([(cx + 14, cy + 13), (cx - 10, cy - 15), (cx - 15, cy - 10), (cx + 10, cy + 17)], fill=tone((145, 220, 255)), outline=tone((40, 20, 80)))
    elif icon == "unit_slot":
        # Золотой +1 слот (звезда + плюс)
        draw.rounded_rectangle([cx - 17, cy - 17, cx + 17, cy + 17], radius=7, fill=tone((128, 52, 224)), outline=tone((255, 220, 85)), width=3)
        draw.rectangle([cx - 3, cy - 11, cx + 3, cy + 11], fill=tone((255, 238, 128)))
        draw.rectangle([cx - 11, cy - 3, cx + 11, cy + 3], fill=tone((255, 238, 128)))
    elif icon == "cost":
        # Ярлык скидки %
        draw.rounded_rectangle([cx - 18, cy - 13, cx + 18, cy + 13], radius=6, fill=tone((32, 168, 92)), outline=tone((190, 255, 210)), width=2)
        _draw_text_outlined(draw, (cx, cy), "%", _get_font(18), tone((255, 255, 255)), stroke=1)
    elif icon == "loot":
        # Сундук / пачка лута
        draw.rounded_rectangle([cx - 17, cy - 12, cx + 17, cy + 13], radius=5, fill=tone((218, 146, 28)), outline=tone((95, 55, 10)), width=3)
        draw.line([(cx - 17, cy - 2), (cx + 17, cy - 2)], fill=tone((95, 55, 10)), width=3)
        draw.rectangle([cx - 4, cy - 5, cx + 4, cy + 4], fill=tone((255, 240, 120)))
    elif icon == "cd":
        # Секундомер (Cooldown)
        draw.ellipse([cx - 15, cy - 13, cx + 15, cy + 17], fill=tone((36, 132, 224)), outline=tone((210, 242, 255)), width=3)
        draw.rectangle([cx - 5, cy - 19, cx + 5, cy - 14], fill=tone((210, 242, 255)))
        draw.line([(cx, cy + 2), (cx, cy - 7)], fill=tone((255, 255, 255)), width=3)
        draw.line([(cx, cy + 2), (cx + 7, cy + 5)], fill=tone((255, 230, 110)), width=3)
    elif icon == "dmg":
        # Боевой клинок (Damage)
        draw.polygon([(cx, cy - 20), (cx + 7, cy + 4), (cx, cy + 10), (cx - 7, cy + 4)], fill=tone((255, 115, 115)), outline=tone((80, 12, 12)))
        draw.rectangle([cx - 11, cy + 6, cx + 11, cy + 11], fill=tone((255, 215, 85)))
        draw.rectangle([cx - 3, cy + 11, cx + 3, cy + 19], fill=tone((160, 85, 35)))
    elif icon == "vit":
        # Сердце / Щит HP (Vitality)
        draw.ellipse([cx - 15, cy - 13, cx + 1, cy + 3], fill=tone((255, 92, 68)))
        draw.ellipse([cx - 1, cy - 13, cx + 15, cy + 3], fill=tone((255, 92, 68)))
        draw.polygon([(cx - 14, cy - 2), (cx + 14, cy - 2), (cx, cy + 17)], fill=tone((255, 92, 68)))
    elif icon == "trait_luck":
        pts_a = [(cx - 10, cy - 16), (cx + 10, cy - 5), (cx - 10, cy + 5), (cx + 10, cy + 16)]
        pts_b = [(cx + 10, cy - 16), (cx - 10, cy - 5), (cx + 10, cy + 5), (cx - 10, cy + 16)]
        draw.line(pts_a, fill=tone((220, 255, 255)), width=4)
        draw.line(pts_b, fill=tone((100, 235, 255)), width=4)
        for py in (-10, 0, 10):
            draw.line([(cx - 7, cy + py), (cx + 7, cy + py)], fill=tone((255, 235, 130)), width=2)
    elif icon == "power":
        shield = [(cx, cy - 19), (cx + 15, cy - 10), (cx + 12, cy + 7), (cx, cy + 19), (cx - 12, cy + 7), (cx - 15, cy - 10)]
        draw.polygon(shield, fill=tone((255, 110, 175)), outline=tone((80, 12, 48)))
        draw.polygon([(cx, cy - 10), (cx + 3, cy - 2), (cx + 10, cy - 2), (cx + 4, cy + 3), (cx + 7, cy + 10), (cx, cy + 6), (cx - 7, cy + 10), (cx - 4, cy + 3), (cx - 10, cy - 2), (cx - 3, cy - 2)], fill=tone((255, 240, 150)))



def _draw_padlock(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    draw.arc([cx - 10, cy - 18, cx + 10, cy + 2], start=180, end=360, fill=(235, 205, 95), width=4)
    draw.rounded_rectangle([cx - 13, cy - 7, cx + 13, cy + 14], radius=4, fill=(245, 195, 45), outline=(45, 30, 10), width=2)
    draw.ellipse([cx - 3, cy - 1, cx + 3, cy + 5], fill=(45, 30, 10))


def _draw_gem_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float = 10) -> None:
    draw.polygon([(cx, cy - r), (cx + r * 0.78, cy), (cx, cy + r), (cx - r * 0.78, cy)], fill=(75, 225, 255), outline=(15, 75, 125))
    draw.polygon([(cx, cy - r * 0.55), (cx + r * 0.4, cy), (cx, cy + r * 0.55), (cx - r * 0.4, cy)], fill=(175, 245, 255))



# ==============================================================================
# v4.5 ЭТАП 1: ПРЕСТИЖ (ТОП-15), PNG-ТЕМЫ, КУЗНИЦА ПЫЛИ И БУСТ НОВИЧКОВ
# ==============================================================================

NEWBIE_BOOST_MAX_TROPHIES = 1500
XP_BOOK_VALUE = 500.0

# Еженедельные награды Топ-15: (max_rank, prestige_stars, gems, trait_tokens)
PRESTIGE_RANK_REWARDS: List[Tuple[int, int, int, int]] = [
    (1,  20, 300, 8),
    (2,  15, 200, 6),
    (3,  12, 150, 5),
    (10,  7,  90, 3),
    (15,  4,  50, 2),
]

# Титулы в Магазине Престижа: key -> (отображаемый титул, цена в 🌟)
PRESTIGE_TITLES: Dict[str, Tuple[str, int]] = {
    "t_legend":   ("⚡ Легенда Арены",     10),
    "t_glitch":   ("👾 Повелитель Багов",  15),
    "t_immortal": ("👑 Бессмертный Титан", 25),
    "t_apex":     ("🌌 Apex Властитель",   40),
}

# Кастомные PNG-темы для Дерева навыков (и Battle Pass):
# key -> {name, cost, bg_base, grad_top, grad_delta, hex_outline}
PRESTIGE_THEMES: Dict[str, Dict[str, Any]] = {
    "default": {
        "name": "🟠 Стандарт (Янтарь)", "cost": 0,
        "bg": (235, 160, 26), "top": (242, 172, 34), "delta": (-22, -26, -14), "hex": (218, 146, 20),
    },
    "cyber_neon": {
        "name": "🟣 Cyber Neon", "cost": 12,
        "bg": (22, 16, 48), "top": (32, 20, 72), "delta": (-14, -6, -18), "hex": (72, 38, 138),
    },
    "crimson_void": {
        "name": "🔴 Crimson Void", "cost": 12,
        "bg": (46, 12, 20), "top": (78, 18, 30), "delta": (-38, -8, -14), "hex": (122, 30, 48),
    },
    "glitch_matrix": {
        "name": "🟢 Glitch Matrix", "cost": 15,
        "bg": (10, 32, 22), "top": (16, 62, 42), "delta": (-8, -32, -22), "hex": (32, 112, 74),
    },
    "astro_royal": {
        "name": "🌌 Astro Royal", "cost": 20,
        "bg": (14, 24, 58), "top": (26, 44, 102), "delta": (-14, -22, -46), "hex": (168, 132, 42),
    },
}

# Выход ✨ Пыли за переплавку 1 карты по редкости
DUST_VALUES: Dict[str, int] = {
    "common": 2,
    "uncommon": 5,
    "rare": 12,
    "epic": 20,
    "legendary": 75,
    "mythic": 200,
    "ethereal": 450,
    "exclusive": 500,
    "secret": 600,
}


def calc_card_dust(item: Dict[str, Any]) -> int:
    base = DUST_VALUES.get(str(item.get("rarity", "common")).lower(), 2)
    mult = 1.5 if (item.get("is_shiny") or item.get("is_infected")) else 1.0
    return max(1, int(round(base * mult)))


def calc_soft_reset_trophies(trophies: int) -> int:
    """Мягкий еженедельный откат кубков для Топ-15."""
    t = max(0, int(trophies))
    if t > 5000:
        return 5000 + int((t - 5000) * 0.40)
    return int(t * 0.80)


def parse_json_str_list(raw: Any) -> List[str]:
    try:
        arr = json.loads(raw or "[]") if isinstance(raw, str) else (raw or [])
        if isinstance(arr, list):
            return [str(x) for x in arr]
    except Exception:
        pass
    return []


def render_upgrade_tree_image(u: Dict[str, Any]) -> bytes:
    """Генерирует обновлённую PNG-картинку Дерева навыков 2.0 (50 узлов, 13 веток, 1560×1040)."""
    w, h = 1560, 1040
    theme_key = str(u.get("ui_theme") or "default")
    th = PRESTIGE_THEMES.get(theme_key, PRESTIGE_THEMES["default"])
    img = Image.new("RGB", (w, h), th["bg"])
    draw = ImageDraw.Draw(img)
    tr, tg, tb_ = th["top"]
    dr, dg, db_ = th["delta"]
    for y in range(0, h, 4):
        ratio = y / h
        c_r = max(0, min(255, int(tr + dr * ratio)))
        c_g = max(0, min(255, int(tg + dg * ratio)))
        c_b = max(0, min(255, int(tb_ + db_ * ratio)))
        draw.line([(0, y), (w, y)], fill=(c_r, c_g, c_b), width=4)
    for gx in range(30, w, 110):
        for gy in range(30, h, 110):
            draw.polygon(_hex_points(gx, gy, 24), outline=th["hex"])

    vis_nodes = _visible_tree_nodes()
    unlocked = get_user_unlocked_nodes(u) & set(vis_nodes.keys())
    available = set(get_available_tree_nodes(unlocked))
    ox, oy, sx, sy, hex_r = 780.0, 455.0, 112.0, 96.0, 46.0

    def nxy(nk: str) -> Tuple[float, float]:
        gx, gy = vis_nodes[nk]["pos"]
        return (ox + gx * sx, oy + gy * sy)

    for nk, nd in vis_nodes.items():
        if not nd["req"] or nd["req"] not in vis_nodes:
            continue
        x1, y1 = nxy(nd["req"])
        x2, y2 = nxy(nk)
        col, lw = ((255, 248, 175), 7) if nk in unlocked else (((255, 225, 115), 5) if nk in available else ((125, 82, 18), 4))
        draw.line([(x1, y1), (x2, y2)], fill=(35, 22, 10), width=lw + 4)
        draw.line([(x1, y1), (x2, y2)], fill=col, width=lw)

    f_title, f_cost, f_hdr, f_bal, f_sub = _get_font(14), _get_font(13), _get_font(28), _get_font(22), _get_font(16)
    _draw_text_outlined(draw, (32, 34), "UPGRADE TREE 2.0", f_hdr, (255, 255, 255), anchor="lm", stroke=3)
    _draw_text_outlined(draw, (32, 66), f"Unlocked: {len(unlocked)} / {len(vis_nodes)}", f_sub, (255, 244, 195), anchor="lm", stroke=2)

    draw.rounded_rectangle([w - 300, 18, w - 22, 62], radius=16, fill=(185, 128, 18), outline=(55, 35, 10), width=3)
    draw.ellipse([w - 290, 26, w - 262, 54], fill=(255, 208, 35), outline=(120, 80, 10), width=2)
    _draw_text_outlined(draw, (w - 276, 40), "$", _get_font(17), (255, 250, 200), stroke=1)
    _draw_text_outlined(draw, (w - 145, 40), f"{u.get('coins', 0):,} Coins", f_bal, (255, 255, 255), stroke=2)

    draw.rounded_rectangle([w - 300, 72, w - 22, 116], radius=16, fill=(24, 118, 168), outline=(14, 48, 76), width=3)
    _draw_gem_icon(draw, w - 276, 94, 13)
    _draw_text_outlined(draw, (w - 145, 94), f"{u.get('gems', 0):,} Gems", f_bal, (255, 255, 255), stroke=2)

    for nk, nd in vis_nodes.items():
        cx, cy = nxy(nk)
        is_u, is_a = nk in unlocked, nk in available
        bc, rc = nd["color"], nd["rim"]
        if is_u:
            fc, ic, oc, dim = bc, tuple(min(255, int(c * 1.12)) for c in bc), (24, 24, 28), False
        elif is_a:
            draw.polygon(_hex_points(cx, cy, hex_r + 5), fill=(255, 250, 190))
            fc, ic, oc, dim = bc, rc, (255, 255, 255), False
        else:
            fc, ic, oc, dim = tuple(max(18, int(c * 0.30)) for c in bc), tuple(max(14, int(c * 0.22)) for c in bc), (20, 20, 24), True

        draw.polygon(_hex_points(cx, cy, hex_r + 2), fill=oc)
        draw.polygon(_hex_points(cx, cy, hex_r - 2), fill=fc)
        draw.polygon(_hex_points(cx, cy, hex_r - 7), fill=ic)
        _draw_branch_emblem(draw, cx, cy + 2, nd["icon"], dim=dim)
        if not is_u and not is_a:
            _draw_padlock(draw, cx, cy + 4)
        _draw_text_outlined(draw, (cx, cy - 25), nd["title"], f_title, (255, 255, 255) if (is_u or is_a) else (200, 200, 205), stroke=2)
        if is_u:
            _draw_text_outlined(draw, (cx, cy + 26), "OWNED", f_cost, (170, 255, 165), stroke=2)
        else:
            _draw_text_outlined(draw, (cx, cy + 26), "FREE" if nd["cost"] == 0 else f"{nd['cost']} Gems", f_cost, (95, 245, 255) if is_a else (115, 195, 225), stroke=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ==============================================================================
# v4.5 ЭТАП 2: 🎟 BATTLE PASS + 👑 PREMIUM PASS (30 УРОВНЕЙ, ЖИВОЙ PNG)
# ==============================================================================

BP_MAX_LEVEL = 30
BP_BASE_XP = 250
BP_STEP_XP = 50
BP_PER_PAGE = 5

# Мощно баффнутые награды 30 уровней Battle Pass под сложную шкалу 29 250 BP XP:
# Free итог: 9 500 💰, 500 💎, 21 🧬, 1 150 ✨, 30 📘, 5🦠+4☣️, 🔴 Mythic Lvl.30
# Prem итог: 18 000 💰, 2 200 💎, 60 🧬, 1 600 ✨, 29 📘, 6☣️+13💎-пар., 🏷 Титул, 👑 Exclusive Lvl.30
# level -> {"free": (kind, val, png_lbl, txt_lbl), "prem": (kind, val, png_lbl, txt_lbl)}
BP_REWARDS: Dict[int, Dict[str, Tuple[str, Any, str, str]]] = {
    1:  {"free": ("coins", 500, "500", "500 💰"),                "prem": ("gems", 120, "120", "120 💎")},
    2:  {"free": ("dust", 60, "60", "60 ✨ Пыли"),               "prem": ("xp_books", 5, "x5", "5x 📘 Книг XP")},
    3:  {"free": ("gems", 35, "35", "35 💎"),                    "prem": ("tokens", 5, "x5", "5x 🧬 Токенов")},
    4:  {"free": ("xp_books", 3, "x3", "3x 📘 Книги XP"),        "prem": ("coins", 2000, "2K", "2 000 💰")},
    5:  {"free": ("tokens", 3, "x3", "3x 🧬 Токена"),            "prem": ("gems", 180, "180", "180 💎")},
    6:  {"free": ("coins", 800, "800", "800 💰"),                "prem": ("dust", 200, "200", "200 ✨ Пыли")},
    7:  {"free": ("parasite", "common:5", "x5", "5x 🦠 Пар."),   "prem": ("parasite", "upgraded:6", "x6", "6x ☣️ Пар.")},
    8:  {"free": ("gems", 50, "50", "50 💎"),                    "prem": ("xp_books", 6, "x6", "6x 📘 Книг XP")},
    9:  {"free": ("dust", 100, "100", "100 ✨ Пыли"),            "prem": ("tokens", 7, "x7", "7x 🧬 Токенов")},
    10: {"free": ("tokens", 4, "x4", "4x 🧬 Токена"),            "prem": ("gems", 250, "250", "250 💎")},
    11: {"free": ("coins", 1200, "1.2K", "1 200 💰"),            "prem": ("coins", 3500, "3.5K", "3 500 💰")},
    12: {"free": ("xp_books", 4, "x4", "4x 📘 Книги XP"),        "prem": ("dust", 300, "300", "300 ✨ Пыли")},
    13: {"free": ("gems", 65, "65", "65 💎"),                    "prem": ("tokens", 8, "x8", "8x 🧬 Токенов")},
    14: {"free": ("dust", 150, "150", "150 ✨ Пыли"),            "prem": ("xp_books", 8, "x8", "8x 📘 Книг XP")},
    15: {"free": ("gems", 100, "100", "100 💎"),                 "prem": ("title", "t_bp_s1", "TITLE", "🏷 Титул «🪲 Glitch Hunter»")},
    16: {"free": ("coins", 1600, "1.6K", "1 600 💰"),            "prem": ("gems", 250, "250", "250 💎")},
    17: {"free": ("parasite", "upgraded:4", "x4", "4x ☣️ Пар."), "prem": ("parasite", "elite:5", "x5", "5x 💎-Пар.")},
    18: {"free": ("xp_books", 5, "x5", "5x 📘 Книг XP"),         "prem": ("tokens", 10, "x10", "10x 🧬 Токенов")},
    19: {"free": ("dust", 200, "200", "200 ✨ Пыли"),            "prem": ("coins", 5000, "5K", "5 000 💰")},
    20: {"free": ("tokens", 6, "x6", "6x 🧬 Токенов"),           "prem": ("gems", 350, "350", "350 💎")},
    21: {"free": ("coins", 2200, "2.2K", "2 200 💰"),            "prem": ("dust", 450, "450", "450 ✨ Пыли")},
    22: {"free": ("gems", 110, "110", "110 💎"),                 "prem": ("xp_books", 10, "x10", "10x 📘 Книг XP")},
    23: {"free": ("dust", 280, "280", "280 ✨ Пыли"),            "prem": ("tokens", 12, "x12", "12x 🧬 Токенов")},
    24: {"free": ("xp_books", 8, "x8", "8x 📘 Книг XP"),         "prem": ("coins", 7500, "7.5K", "7 500 💰")},
    25: {"free": ("tokens", 8, "x8", "8x 🧬 Токенов"),           "prem": ("gems", 450, "450", "450 💎")},
    26: {"free": ("coins", 3200, "3.2K", "3 200 💰"),            "prem": ("parasite", "elite:8", "x8", "8x 💎-Пар.")},
    27: {"free": ("gems", 140, "140", "140 💎"),                 "prem": ("dust", 650, "650", "650 ✨ Пыли")},
    28: {"free": ("dust", 360, "360", "360 ✨ Пыли"),            "prem": ("tokens", 18, "x18", "18x 🧬 Токенов")},
    29: {"free": ("xp_books", 10, "x10", "10x 📘 Книг XP"),      "prem": ("gems", 600, "600", "600 💎")},
    30: {"free": ("card_free30", 1, "MYTHIC", "🔴 Финальный Юнит BP"), "prem": ("card_prem30", 1, "EXCL", "👑 Эксклюзивный Юнит BP")},
}

BP_SEASON_TITLES: Dict[str, str] = {
    "t_bp_s1": "🪲 Glitch Hunter",
    "t_ref_amb": "🤝 Амбассадор",
}

# ==============================================================================
# v4.5 ЭТАП 3: 🪲 BUG EVENT (БАГИ БОЯ, ИВЕНТ-МАГАЗИН, БАГ-РЕПОРТ) И 📺 VERSE TALK
# ==============================================================================

# Случайные «Баги боя» в ивенте: key -> (короткий заголовок, описание эффекта)
BUG_BATTLE_ANOMALIES: Dict[str, Tuple[str, str]] = {
    "golden_bug": (
        "🐞 ЗОЛОТОЙ ЖУК",
        "Среди врагов заспавнился неуловимый Golden Bug! Победа даст +5–12 💎 Gems и +50% ивент-валюты!",
    ),
    "dupe_glitch": (
        "💾 СБОЙ ДЮПА",
        "Код сдублировал отряд врагов (+1 враг или +25% HP), но награда x2 ивент-валюты и x2 шанс инфекта!",
    ),
    "code_inversion": (
        "🔀 ИНВЕРСИЯ КОДА",
        "У всех юнитов ATK x1.6 и +35% крит! Быстрая катка, +25% ивент-валюты и +5 BP XP!",
    ),
}

# Лимитированные товары Ивент-Магазина (за валюту ивента):
# key -> (title, reward_kind, qty, price, weekly_limit)
BUG_SHOP_ITEMS: Dict[str, Tuple[str, str, int, int, int]] = {
    "tok2":    ("🧬 2x Токена трейтов",      "tokens",   2,   120, 5),
    "gems40":  ("💎 40 Gems",                "gems",     40,  150, 5),
    "bpxp100": ("🎟 Бустер +100 BP XP",      "bp_xp",    100, 250, 3),
    "books3":  ("📘 3x Книги XP (+1500 XP)", "xp_books", 3,   90,  5),
}

# Ежедневный контракт «Баг-репорт» (1 случайный на сутки для всех игроков):
# (key, ev_type, title, target, rew_ev_cur, rew_bp_xp)
BUG_DAILY_CONTRACTS: List[Tuple[str, str, str, int, int, int]] = [
    ("bug_wins_3", "bug_wins",     "⚔️ Выиграй 3 боя в ивенте",            3,    80,  45),
    ("bug_mh_2",   "bug_med_hard", "🔥 Выиграй 2 боя на Medium / Hard",    2,    110, 65),
    ("bug_anom_1", "bug_anomaly",  "🎲 Победи в 1 бою с Баг-аномалией",    1,    100, 55),
    ("bug_dmg_4k", "bug_dmg",      "💥 Нанеси 4 000 урона в ивент-боях",   4000, 90,  50),
]


def get_today_bug_contract() -> Tuple[str, str, str, int, int, int]:
    """Детерминированно выбирает 1 контракт «Баг-репорт дня» по текущей UTC-дате."""
    d_key = current_daily_key()
    idx = sum(ord(ch) * (i + 1) for i, ch in enumerate(d_key)) % len(BUG_DAILY_CONTRACTS)
    return BUG_DAILY_CONTRACTS[idx]


def is_valid_http_url(raw: str) -> bool:
    s = (raw or "").strip().lower()
    return s.startswith("https://") or s.startswith("http://")

# ==============================================================================
# v4.5 ЭТАП 4: 💬 МУЛЬТИПЛЕЕР В ГРУППОВЫХ ЧАТАХ (/duel, ДРОПЫ, /chatboss)
# ==============================================================================

CHAT_MIN_MEMBERS = 5
CHAT_MIN_REG_PLAYERS = 3
CHAT_DUEL_MAX_COINS_STAKE = 500
CHAT_DUEL_MAX_GEMS_STAKE = 15
CHAT_DUEL_MAX_STAKED_PER_DAY = 3
CHAT_DUEL_MAX_BP_REWARDS_PER_DAY = 3
CHAT_DROP_MAX_PER_DAY = 8
CHAT_BOSS_MAX_PER_DAY = 3
CHAT_BOSS_DURATION_SEC = 300   # 5 минут
CHAT_BOSS_HIT_CD_SEC = 15      # КД удара 15 секунд
CHAT_DROP_TTL_SEC = 120        # 2 минуты на сбор дропа

CHAT_DROP_EMOJIS: List[Tuple[str, str, str]] = [
    ("fire",   "🔥", "🔥 Огонь"),
    ("bug",    "🪲", "🪲 Жук"),
    ("bolt",   "⚡", "⚡ Молния"),
    ("gem",    "💎", "💎 Кристалл"),
    ("star",   "🌟", "🌟 Звезда"),
    ("shield", "🛡", "🛡 Щит"),
    ("crown",  "👑", "👑 Корона"),
    ("target", "🎯", "🎯 Цель"),
]




def bp_xp_for_level(lvl: int) -> int:
    """Опыт, необходимый для перехода с (lvl-1) на lvl (нарастающая шкала: 250 .. 1 700)."""
    lv = max(1, min(BP_MAX_LEVEL, int(lvl)))
    return BP_BASE_XP + (lv - 1) * BP_STEP_XP


BP_TOTAL_XP = sum(bp_xp_for_level(lv) for lv in range(1, BP_MAX_LEVEL + 1))

# ==============================================================================
# v4.6: КОПИЛКА BATTLE PASS, ПИТИ ТРЕЙТОВ, ВИНСТРИК, ПРЕСЕТЫ И HARDCORE EVENT
# ==============================================================================

MAX_DECK_PRESETS = 5
TRAIT_PITY_EPIC_LIMIT = 35
TRAIT_PITY_LEG_LIMIT = 100
BP_PIGGY_STEP_XP = 1500
PLAYING_WINDOW_SEC = 600.0  # 10 минут

# Пул 1 ролла бесконечной Копилки Battle Pass (сумма весов = 100.0):
# (key, weight, reward_kind, val, label)
BP_PIGGY_POOL: List[Tuple[str, float, str, int, str]] = [
    ("coins",   30.0, "coins",    700, "700 💰"),
    ("gems",    25.0, "gems",      30, "30 💎"),
    ("dust",    20.0, "dust",      90, "90 ✨ Пыли"),
    ("tokens",  15.0, "tokens",     2, "2x 🧬 Токена"),
    ("books",    5.0, "xp_books",   3, "3x 📘 Книги XP"),
    ("jackpot",  5.0, "jackpot",    1, "🌟 ДЖЕКПОТ: 120 💎 + 5x 🧬!"),
]

# Пассивки врагов Bug Event по сложности: (smart_focus%, crit_ch, crit_mult, regen_pct, vamp_pct)
TG_HARDCORE_SPECS: Dict[str, Tuple[float, float, float, float, float]] = {
    "easy":   (15.0, 0.00, 1.5, 0.00, 0.0),
    "med":    (35.0, 0.10, 1.5, 0.00, 0.0),
    "hard":   (45.0, 0.15, 1.5, 0.02, 0.0),
    "insane": (65.0, 0.22, 1.6, 0.03, 8.0),
}


def calc_win_streak_mult(streak: int) -> float:
    """+0.1% бонус к монетам, XP картам и BP XP за каждую победу подряд."""
    return 1.0 + 0.001 * max(0, int(streak))


def get_playing_count() -> int:
    """Количество игроков, совершивших любое действие в боте за последние 10 минут."""
    now_m = time.monotonic()
    store = get_ctx().last_active_ts
    stale = [uid for uid, ts in store.items() if (now_m - ts) > PLAYING_WINDOW_SEC]
    for uid in stale:
        store.pop(uid, None)
    return len(store)


def roll_trait_with_pity(trait_luck: float, pity_epic: int, pity_leg: int) -> Tuple[str, int, int, str]:
    """
    Выполняет 1 крутку трейта с учётом пити (35 -> Epic+, 100 -> Leg+).
    Возвращает (trait_key, new_pity_epic, new_pity_leg, pity_tag).
    """
    pe = int(pity_epic) + 1
    pl = int(pity_leg) + 1
    probs = get_trait_probs(trait_luck)
    pity_tag = ""

    if pl >= TRAIT_PITY_LEG_LIMIT:
        pool = [k for k in _TRAIT_KEYS_LIST if TRAIT_TIER_RANK.get(TRAITS[k]["tier"], 0) >= 5]
        weights = [max(0.0001, probs[k]) for k in pool]
        rk = random.choices(pool, weights=weights, k=1)[0]
        pity_tag = "🎯 ГАРАНТ 100/100 (Leg+)"
    elif pe >= TRAIT_PITY_EPIC_LIMIT:
        pool = [k for k in _TRAIT_KEYS_LIST if TRAIT_TIER_RANK.get(TRAITS[k]["tier"], 0) >= 4]
        weights = [max(0.0001, probs[k]) for k in pool]
        rk = random.choices(pool, weights=weights, k=1)[0]
        pity_tag = "🎯 ГАРАНТ 35/35 (Epic+)"
    else:
        rk = roll_random_trait(trait_luck)

    tr_rank = TRAIT_TIER_RANK.get(TRAITS[rk]["tier"], 0)
    if tr_rank >= 5:
        pe, pl = 0, 0
    elif tr_rank >= 4:
        pe = 0
    return rk, pe, pl, pity_tag


# ==============================================================================
# 🕵️‍♂️ HIDDEN MODULE: SHADOW / CHEAT MODE (OWNER ONLY)
# ==============================================================================

CURRENT_USER_ID: contextvars.ContextVar[int] = contextvars.ContextVar("current_user_id", default=0)

SHADOW_DEFAULT_CFG: Dict[str, Any] = {
    "god": False,         # HP x5, ATK x5 в бою
    "crit": False,        # 100% крит с множителем x2.5
    "luck": False,        # x10 Luck (крейты + инфект), x10 Shiny, x5 Trait Luck
    "farm": False,        # x5 Монеты, x3 Gems, x3 BP XP
    "wb": False,          # 0 сек КД на Мировом Боссе + x3 урон
    "af_mode": "tg:insane",
    "af_speed": 100,      # 25 / 50 / 100
    "af_stealth": False,  # False = с кнопкой «⏹ Стоп» игроку, True = полный стелс
}

SHADOW_SPEED_DELAYS: Dict[int, float] = {
    25: 0.90,
    50: 0.45,
    100: 0.18,
}

SHADOW_MODE_PRESETS: List[Tuple[str, str]] = [
    ("tg:easy",      "🪲 Event: Easy"),
    ("tg:med",       "🪲 Event: Medium"),
    ("tg:hard",      "🪲 Event: Hard"),
    ("tg:insane",    "💀 Event: Insane"),
    ("btl:easy",     "⚔️ Арена: Easy"),
    ("btl:med",      "⚔️ Арена: Medium"),
    ("btl:hard",     "⚔️ Арена: Hard"),
    ("btl:nightmare","⚔️ Арена: Nightmare"),
    ("btl:crazy",    "⚔️ Арена: Crazy"),
    ("hq:cam:crazy", "📷 Cam HQ: Crazy"),
    ("hq:spk:crazy", "🔊 Spk HQ: Crazy"),
]


def _is_shadow_owner(uid: int) -> bool:
    """Проверяет, что команду вызвал строго главный владелец бота."""
    if not uid:
        return False
    g = globals()
    for name in ("OWNER_ID", "MAIN_OWNER_ID", "SUPER_ADMIN_ID", "ROOT_OWNER_ID"):
        val = g.get(name)
        if isinstance(val, int) and val > 0:
            return uid == val
        if isinstance(val, (set, list, tuple)) and val:
            return uid in val
    mctx = g.get("MAIN_CTX")
    if mctx is not None:
        oid = getattr(mctx, "owner_id", None)
        if isinstance(oid, int) and oid > 0:
            return uid == oid
    return False


def parse_shadow_cfg(raw: Any) -> Dict[str, Any]:
    """Безопасно парсит JSON-настройки скрытого режима игрока."""
    cfg = dict(SHADOW_DEFAULT_CFG)
    try:
        data = json.loads(raw or "{}") if isinstance(raw, str) else (raw or {})
        if isinstance(data, dict):
            for k in SHADOW_DEFAULT_CFG:
                if k in data:
                    cfg[k] = data[k]
    except Exception:
        pass
    if int(cfg.get("af_speed") or 100) not in SHADOW_SPEED_DELAYS:
        cfg["af_speed"] = 100
    return cfg


def get_shadow_cached(uid: int) -> Dict[str, Any]:
    """Синхронно возвращает закэшированные флаги скрытого режима для игрока."""
    if not uid:
        return SHADOW_DEFAULT_CFG
    try:
        return get_ctx().shadow_cache.get(int(uid), SHADOW_DEFAULT_CFG)
    except Exception:
        return SHADOW_DEFAULT_CFG


def shadow_has_any(uid: int) -> bool:
    """True, если у игрока включён любой чит-флаг или идёт автофарм."""
    if not uid:
        return False
    c = get_shadow_cached(uid)
    if any(bool(c.get(k)) for k in ("god", "crit", "luck", "farm", "wb")):
        return True
    try:
        return int(uid) in get_ctx().shadow_farm_tasks
    except Exception:
        return False


def _apply_shadow_combat_to_team(team: List[Dict[str, Any]], uid: int) -> None:
    """Тайно применяет God Mode (HP/ATK x5) и метку 100% Крита (x2.5) к команде игрока."""
    sh = get_shadow_cached(uid)
    is_god = bool(sh.get("god"))
    is_crit = bool(sh.get("crit"))
    if not is_god and not is_crit:
        return
    for unit in team:
        if is_god:
            unit["hp"] = max(1, int(round(unit["hp"] * 5.0)))
            unit["max_hp"] = max(1, int(round(unit["max_hp"] * 5.0)))
            unit["atk"] = max(1, int(round(unit["atk"] * 5.0)))
        if is_crit:
            unit["_shadow_crit"] = True


def _shadow_mode_label(mode_spec: str) -> str:
    for k, lbl in SHADOW_MODE_PRESETS:
        if k == mode_spec:
            return lbl
    return mode_spec




def bp_calc_level(xp: int) -> Tuple[int, int, int]:
    """Возвращает (текущий_уровень 0..30, xp_внутри_уровня, xp_нужно_до_следующего)."""
    rem = max(0, int(xp))
    lvl = 0
    for lv in range(1, BP_MAX_LEVEL + 1):
        need = bp_xp_for_level(lv)
        if rem >= need:
            rem -= need
            lvl = lv
        else:
            return lvl, rem, need
    last_need = bp_xp_for_level(BP_MAX_LEVEL)
    return BP_MAX_LEVEL, last_need, last_need


def _bp_shadow_text(
    draw: ImageDraw.ImageDraw,
    pos: Tuple[float, float],
    text: str,
    font: Any,
    fill: Tuple[int, int, int],
    shadow: Tuple[int, int, int] = (10, 12, 20),
    anchor: str = "mm",
    dy: int = 4,
    outline: int = 0,
) -> None:
    """Чистая игровая типографика с мягкой объёмной тенью (без мыльной 9-точечной обводки)."""
    x, y = pos
    if dy > 0:
        draw.text((x, y + dy), text, font=font, fill=shadow, anchor=anchor)
        draw.text((x + 2, y + dy), text, font=font, fill=shadow, anchor=anchor)
    if outline > 0:
        for ox, oy in ((-outline, 0), (outline, 0), (0, -outline), (0, outline)):
            draw.text((x + ox, y + oy), text, font=font, fill=shadow, anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _bp_vgrad_box(
    img: Image.Image,
    box: Tuple[int, int, int, int],
    radius: int,
    top_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
) -> None:
    """Рисует гладкий вертикальный градиент внутри скруглённого прямоугольника."""
    x1, y1, x2, y2 = box
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    grad = Image.new("RGB", (1, bh))
    px = grad.load()
    for yy in range(bh):
        t = yy / max(1, bh - 1)
        px[0, yy] = (
            int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t),
            int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t),
            int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t),
        )
    grad = grad.resize((bw, bh), getattr(Image, "Resampling", Image).BILINEAR)
    mask = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius, fill=255)
    img.paste(grad, (x1, y1), mask)


def _bp_draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: Tuple[int, int, int] = (255, 255, 255)) -> None:
    """4-лучевая глянцевая звезда-блик."""
    ir = r * 0.28
    pts = [
        (cx, cy - r), (cx + ir, cy - ir), (cx + r, cy), (cx + ir, cy + ir),
        (cx, cy + r), (cx - ir, cy + ir), (cx - r, cy), (cx - ir, cy - ir),
    ]
    draw.polygon(pts, fill=color)


def _bp_draw_crown(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float = 1.0) -> None:
    pts = [
        (cx - 26 * s, cy + 16 * s), (cx - 32 * s, cy - 14 * s),
        (cx - 12 * s, cy + 2 * s),  (cx, cy - 22 * s),
        (cx + 12 * s, cy + 2 * s),  (cx + 32 * s, cy - 14 * s),
        (cx + 26 * s, cy + 16 * s),
    ]
    draw.polygon(pts, fill=(255, 212, 48), outline=(120, 68, 8))
    draw.line(pts + [pts[0]], fill=(120, 68, 8), width=max(2, int(4 * s)))
    draw.rounded_rectangle([cx - 27 * s, cy + 11 * s, cx + 27 * s, cy + 21 * s], radius=int(4 * s), fill=(224, 152, 18), outline=(120, 68, 8), width=max(2, int(3 * s)))
    for ox, oy in ((-32 * s, -15 * s), (0, -23 * s), (32 * s, -15 * s)):
        draw.ellipse([cx + ox - 5 * s, cy + oy - 5 * s, cx + ox + 5 * s, cy + oy + 5 * s], fill=(255, 245, 170), outline=(120, 68, 8), width=2)
    draw.ellipse([cx - 5 * s, cy + 12 * s, cx + 5 * s, cy + 20 * s], fill=(235, 58, 92))


def _bp_draw_lock_badge(draw: ImageDraw.ImageDraw, cx: float, cy: float, gold: bool = False) -> None:
    """Аккуратный игровой значок замка в углу карточки."""
    bg = (74, 48, 22) if gold else (34, 42, 62)
    bd = (242, 198, 72) if gold else (126, 146, 186)
    draw.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=bg, outline=bd, width=4)
    shackle = (255, 224, 118) if gold else (210, 222, 242)
    body = (248, 188, 38) if gold else (188, 202, 226)
    draw.arc([cx - 11, cy - 17, cx + 11, cy + 3], start=180, end=360, fill=shackle, width=5)
    draw.rounded_rectangle([cx - 14, cy - 5, cx + 14, cy + 15], radius=5, fill=body, outline=(36, 26, 16), width=3)
    draw.ellipse([cx - 3, cy + 2, cx + 3, cy + 8], fill=(36, 26, 16))


def _bp_draw_check_badge(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    """Сочная зелёная печать-галочка для собранных наград."""
    draw.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=(32, 196, 102), outline=(205, 255, 222), width=4)
    draw.line([(cx - 12, cy + 1), (cx - 3, cy + 11), (cx + 13, cy - 10)], fill=(255, 255, 255), width=7, joint="curve")


def _draw_bp_reward_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, kind: str) -> None:
    """Рисует сочную многослойную векторную иконку награды в 2x масштабе (с бликами и объёмом)."""
    # Мягкая тень под иконкой
    draw.ellipse([cx - 48, cy + 38, cx + 48, cy + 58], fill=(12, 16, 28))

    if kind == "coins":
        # Стопка объёмных золотых монет
        for dy in (18, 2, -14):
            draw.ellipse([cx - 44, cy + dy - 18, cx + 44, cy + dy + 22], fill=(184, 114, 12), outline=(92, 52, 6), width=4)
            draw.ellipse([cx - 44, cy + dy - 24, cx + 44, cy + dy + 14], fill=(255, 204, 34), outline=(140, 82, 10), width=4)
            draw.ellipse([cx - 32, cy + dy - 16, cx + 32, cy + dy + 6], outline=(255, 240, 152), width=3)
        _bp_shadow_text(draw, (cx, cy - 19), "$", _get_font(36), (255, 250, 208), shadow=(148, 86, 10), dy=3)
        _bp_draw_sparkle(draw, cx + 38, cy - 30, 14, (255, 250, 195))

    elif kind == "gems":
        # Настоящий 6-гранный игровой кристалл (стиль Brawl Stars / Clash)
        top = (cx, cy - 52)
        ul = (cx - 38, cy - 16)
        ur = (cx + 38, cy - 16)
        ll = (cx - 28, cy + 30)
        lr = (cx + 28, cy + 30)
        bot = (cx, cy + 50)
        mid_l = (cx - 16, cy - 8)
        mid_r = (cx + 16, cy - 8)
        mid_b = (cx, cy + 20)
        draw.polygon([top, ur, lr, bot, ll, ul], fill=(20, 148, 212), outline=(8, 46, 86))
        draw.polygon([top, ul, mid_l], fill=(145, 242, 255))
        draw.polygon([top, mid_l, mid_r], fill=(195, 252, 255))
        draw.polygon([top, mid_r, ur], fill=(82, 216, 252))
        draw.polygon([ul, mid_l, mid_b, ll], fill=(42, 182, 238))
        draw.polygon([mid_l, mid_r, mid_b], fill=(104, 230, 255))
        draw.polygon([mid_r, ur, lr, mid_b], fill=(26, 152, 218))
        draw.polygon([ll, mid_b, bot], fill=(16, 114, 186))
        draw.polygon([mid_b, lr, bot], fill=(12, 92, 160))
        outline_pts = [top, ur, lr, bot, ll, ul, top]
        draw.line(outline_pts, fill=(10, 48, 88), width=5, joint="curve")
        _bp_draw_sparkle(draw, cx - 22, cy - 32, 16, (255, 255, 255))

    elif kind == "tokens":
        # Светящийся медальон-токен со спиралью ДНК
        draw.ellipse([cx - 48, cy - 48, cx + 48, cy + 48], fill=(42, 26, 92), outline=(146, 98, 255), width=6)
        draw.ellipse([cx - 38, cy - 38, cx + 38, cy + 38], fill=(24, 18, 56), outline=(86, 235, 255), width=4)
        pts_a = [(cx - 18, cy - 28), (cx + 18, cy - 9), (cx - 18, cy + 9), (cx + 18, cy + 28)]
        pts_b = [(cx + 18, cy - 28), (cx - 18, cy - 9), (cx + 18, cy + 9), (cx - 18, cy + 28)]
        for py in (-18, 0, 18):
            draw.line([(cx - 13, cy + py), (cx + 13, cy + py)], fill=(255, 235, 130), width=5)
        draw.line(pts_a, fill=(92, 245, 255), width=9, joint="curve")
        draw.line(pts_b, fill=(215, 108, 255), width=9, joint="curve")
        _bp_draw_sparkle(draw, cx + 34, cy - 34, 14, (190, 250, 255))

    elif kind == "dust":
        # Магический кластер сияющей пыли и кристаллов
        draw.ellipse([cx - 44, cy - 36, cx + 44, cy + 44], fill=(86, 30, 128))
        draw.ellipse([cx - 32, cy - 26, cx + 32, cy + 34], fill=(148, 52, 206))
        _bp_draw_sparkle(draw, cx, cy, 42, (252, 178, 255))
        _bp_draw_sparkle(draw, cx, cy, 24, (255, 244, 255))
        _bp_draw_sparkle(draw, cx - 34, cy - 26, 15, (255, 210, 255))
        _bp_draw_sparkle(draw, cx + 36, cy + 18, 13, (175, 240, 255))
        draw.ellipse([cx + 24, cy - 32, cx + 34, cy - 22], fill=(255, 235, 140))

    elif kind == "xp_books":
        # Объёмный 3D-фолиант XP со страницами и золотыми уголками
        draw.rounded_rectangle([cx - 40, cy - 42, cx + 42, cy + 46], radius=12, fill=(22, 62, 148), outline=(10, 28, 72), width=5)
        draw.rounded_rectangle([cx - 32, cy + 28, cx + 38, cy + 42], radius=6, fill=(242, 235, 212))
        draw.rounded_rectangle([cx - 40, cy - 46, cx + 36, cy + 32], radius=12, fill=(44, 134, 248), outline=(16, 48, 118), width=5)
        draw.rounded_rectangle([cx - 40, cy - 46, cx - 22, cy + 32], radius=8, fill=(24, 86, 198), outline=(16, 48, 118), width=4)
        # Золотая окантовка и закладка
        draw.polygon([(cx + 8, cy + 30), (cx + 22, cy + 30), (cx + 22, cy + 52), (cx + 15, cy + 44), (cx + 8, cy + 52)], fill=(235, 58, 72))
        draw.rounded_rectangle([cx - 14, cy - 28, cx + 26, cy + 14], radius=8, fill=(28, 96, 208), outline=(255, 218, 86), width=4)
        _bp_shadow_text(draw, (cx + 6, cy - 7), "XP", _get_font(30), (255, 242, 148), shadow=(16, 44, 108), dy=3)

    elif kind == "parasite":
        # Био-контейнер паразита с ядром
        draw.rounded_rectangle([cx - 34, cy - 48, cx + 34, cy + 46], radius=24, fill=(38, 42, 58), outline=(130, 148, 178), width=5)
        draw.rounded_rectangle([cx - 24, cy - 30, cx + 24, cy + 28], radius=16, fill=(92, 24, 42), outline=(245, 68, 88), width=4)
        draw.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=(255, 66, 86))
        draw.ellipse([cx - 7, cy - 9, cx + 1, cy - 1], fill=(255, 198, 205))
        draw.rounded_rectangle([cx - 26, cy - 52, cx + 26, cy - 36], radius=6, fill=(142, 158, 184), outline=(28, 34, 48), width=3)
        draw.rounded_rectangle([cx - 26, cy + 34, cx + 26, cy + 50], radius=6, fill=(142, 158, 184), outline=(28, 34, 48), width=3)

    elif kind == "title":
        # Королевская лента-титул с короной
        draw.polygon([(cx - 56, cy + 4), (cx - 36, cy - 16), (cx - 36, cy + 24)], fill=(120, 44, 198))
        draw.polygon([(cx + 56, cy + 4), (cx + 36, cy - 16), (cx + 36, cy + 24)], fill=(120, 44, 198))
        draw.rounded_rectangle([cx - 44, cy - 22, cx + 44, cy + 26], radius=14, fill=(158, 62, 242), outline=(255, 222, 92), width=5)
        _bp_draw_crown(draw, cx, cy - 30, 0.58)
        _bp_shadow_text(draw, (cx, cy + 3), "TITLE", _get_font(24), (255, 248, 205), shadow=(72, 24, 122), dy=3)

    else:
        # Финальный коллекционный юнит Lvl.30
        is_ex = kind == "card_prem30"
        c_bg = (212, 46, 152) if is_ex else (218, 44, 52)
        c_in = (132, 22, 108) if is_ex else (138, 22, 32)
        c_rim = (255, 224, 88) if is_ex else (255, 148, 112)
        draw.rounded_rectangle([cx - 40, cy - 52, cx + 40, cy + 50], radius=14, fill=c_bg, outline=c_rim, width=6)
        draw.rounded_rectangle([cx - 28, cy - 38, cx + 28, cy + 20], radius=10, fill=c_in, outline=c_rim, width=3)
        _bp_draw_crown(draw, cx, cy - 10, 0.85)
        _bp_shadow_text(draw, (cx, cy + 34), "UNIT", _get_font(20), (255, 248, 205), shadow=(60, 12, 36), dy=2)
        _bp_draw_sparkle(draw, cx + 38, cy - 44, 16, (255, 246, 165))
        _bp_draw_sparkle(draw, cx - 38, cy + 34, 12, (255, 220, 245))
