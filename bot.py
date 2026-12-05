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
    "act_1":   {"title": "2x Slot #1",   "desc": "Юнит в Слоте #1 делает 2 действия за ход",    "cost": 800,  "req": "start",   "pos": (0.0, -1.18),   "branch": "actions",    "color": (158, 66, 235), "rim": (205, 125, 255), "icon": "actions",    "val": 2},
    "act_2":   {"title": "3x Slot #1",   "desc": "Юнит в Слоте #1 делает 3 действия за ход",    "cost": 2000, "req": "act_1",   "pos": (0.0, -2.36),   "branch": "actions",    "color": (132, 42, 222), "rim": (222, 145, 255), "icon": "actions",    "val": 3},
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
    # Нижняя левая (Бирюзовая — NEW v4.0.2): Trait Luck
    "tluck_1": {"title": "x1.1 Traits",  "desc": "x1.1 Шанс редких Трейтов (от Uncommon до Ethereal)", "cost": 120,  "req": "start",   "pos": (-1.15, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.1},
    "tluck_2": {"title": "x1.2 Traits",  "desc": "x1.2 Шанс редких Трейтов",                    "cost": 250,  "req": "tluck_1", "pos": (-2.25, 2.62), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.2},
    "tluck_3": {"title": "x1.3 Traits",  "desc": "x1.3 Шанс редких Трейтов",                    "cost": 450,  "req": "tluck_2", "pos": (-3.35, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.3},
    "tluck_4": {"title": "x1.4 Traits",  "desc": "x1.4 Шанс редких Трейтов",                    "cost": 800,  "req": "tluck_3", "pos": (-4.45, 2.62), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.4},
    "tluck_5": {"title": "x1.5 Traits",  "desc": "x1.5 Шанс редких Трейтов (0.1% -> 0.15%!)",   "cost": 1400, "req": "tluck_4", "pos": (-5.55, 1.96), "branch": "trait_luck", "color": (26, 188, 195), "rim": (110, 245, 248), "icon": "trait_luck", "val": 1.5},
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
    # Нижняя правая (Малиновая — NEW v4.0.2): Squad Power (+ATK/+HP всей колоде)
    "pwr_1":   {"title": "+3% Power",    "desc": "+3% ATK и +3% HP всем юнитам колоды",         "cost": 150,  "req": "start",   "pos": (1.15, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.03},
    "pwr_2":   {"title": "+6% Power",    "desc": "+6% ATK и +6% HP всем юнитам колоды",         "cost": 300,  "req": "pwr_1",   "pos": (2.25, 2.62),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.06},
    "pwr_3":   {"title": "+9% Power",    "desc": "+9% ATK и +9% HP всем юнитам колоды",         "cost": 550,  "req": "pwr_2",   "pos": (3.35, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.09},
    "pwr_4":   {"title": "+12% Power",   "desc": "+12% ATK и +12% HP всем юнитам колоды",       "cost": 950,  "req": "pwr_3",   "pos": (4.45, 2.62),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.12},
    "pwr_5":   {"title": "+15% Power",   "desc": "+15% ATK и +15% HP всем юнитам колоды",       "cost": 1600, "req": "pwr_4",   "pos": (5.55, 1.96),   "branch": "power",      "color": (215, 45, 125), "rim": (255, 128, 190), "icon": "power",      "val": 1.15},
}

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

WB_WEAKNESS_CLASSES: Tuple[str, ...] = ("Single", "AOE", "Splash", "Fire", "Movable", "Infect")

DEFAULT_SETTINGS: Dict[str, str] = {
    "maintenance": "0",
    "allow_child_bots": "1",
    "starter_card_id": "0",
    "starter_coins": str(INITIAL_COINS),
    # Брендинг бота (меняется владельцем, в т.ч. в дочерних ботах /linkbot)
    "brand_name": "Skibidi Verse: Cards & Infection",
    "brand_welcome": "",
    "brand_placeholder": "Меню Skibidi Verse v4.6...",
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
    "trait_roll_gems": "35",
    "merchant_enabled": "1",
    "merchant_last_day": "",
    "merchant_next_ts": "0",
    "merchant_limited_ids": "[]",
    "merchant_limited_price_gems": "15000",
    "merchant_limited_stock": "2",
    "merchant_crate_discount_pct": "35",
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
    "tg_enemies_insane": "[]",
    "tg_mult_insane": "2.85",
    "tg_team_insane": "4",
    "tg_rew_insane_min": "240",
    "tg_rew_insane_max": "380",
    "tg_inf_card_insane": "0",
    "tg_inf_chance_insane": "0.03",
    "bot_visits": "0",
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
    slot1_actions = 1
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
        elif br == "trait_luck":
            trait_luck = max(trait_luck, float(val))
        elif br == "power":
            squad_power = max(squad_power, float(val))
    return {
        "luck": luck,
        "infect": infect,
        "coins": coins,
        "speed": speed,
        "slot1_actions": slot1_actions,
        "trait_luck": trait_luck,
        "squad_power": squad_power,
        "unlocked": unlocked,
    }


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
        draw.rounded_rectangle([cx - 22, cy - 20, cx + 22, cy + 20], radius=10, fill=tone((255, 195, 55)), outline=tone((150, 85, 10)), width=3)
        draw.ellipse([cx - 13, cy - 9, cx - 3, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx + 3, cy - 9, cx + 13, cy + 3], fill=(255, 255, 255))
        draw.ellipse([cx - 9, cy - 5, cx - 5, cy + 1], fill=(20, 20, 35))
        draw.ellipse([cx + 5, cy - 5, cx + 9, cy + 1], fill=(20, 20, 35))
        draw.arc([cx - 7, cy + 4, cx + 7, cy + 13], start=15, end=165, fill=(40, 25, 10), width=3)
    elif icon == "luck":
        draw.arc([cx - 18, cy - 16, cx + 18, cy + 20], start=330, end=210, fill=tone((235, 175, 25)), width=8)
        draw.arc([cx - 18, cy - 16, cx + 18, cy + 20], start=330, end=210, fill=tone((255, 225, 95)), width=4)
    elif icon == "coins":
        draw.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], fill=tone((255, 205, 35)), outline=tone((150, 105, 10)), width=3)
        _draw_text_outlined(draw, (cx, cy + 1), "$", _get_font(20), tone((255, 245, 170)), stroke=1)
    elif icon == "infect":
        draw.ellipse([cx - 18, cy - 14, cx + 18, cy + 18], fill=tone((48, 48, 56)), outline=tone((20, 20, 25)), width=3)
        for ox, oy in ((-7, -3), (7, -3), (0, 6), (-11, 7), (11, 7)):
            draw.ellipse([cx + ox - 4, cy + oy - 4, cx + ox + 4, cy + oy + 4], fill=tone((235, 35, 35)))
    elif icon == "speed":
        draw.polygon([(cx + 4, cy - 22), (cx - 13, cy + 2), (cx - 1, cy + 2), (cx - 6, cy + 22), (cx + 14, cy - 3), (cx + 1, cy - 3)], fill=tone((65, 205, 255)), outline=tone((15, 60, 120)))
    elif icon == "actions":
        draw.polygon([(cx - 16, cy + 15), (cx + 11, cy - 17), (cx + 17, cy - 11), (cx - 11, cy + 19)], fill=tone((220, 235, 255)), outline=tone((40, 20, 80)))
        draw.polygon([(cx + 16, cy + 15), (cx - 11, cy - 17), (cx - 17, cy - 11), (cx + 11, cy + 19)], fill=tone((145, 220, 255)), outline=tone((40, 20, 80)))
    elif icon == "trait_luck":
        # ДНК-спираль (Бирюзовая ветка Trait Luck)
        pts_a = [(cx - 12, cy - 18), (cx + 12, cy - 6), (cx - 12, cy + 6), (cx + 12, cy + 18)]
        pts_b = [(cx + 12, cy - 18), (cx - 12, cy - 6), (cx + 12, cy + 6), (cx - 12, cy + 18)]
        draw.line(pts_a, fill=tone((220, 255, 255)), width=5)
        draw.line(pts_b, fill=tone((100, 235, 255)), width=5)
        for py in (-12, 0, 12):
            draw.line([(cx - 8, cy + py), (cx + 8, cy + py)], fill=tone((255, 235, 130)), width=3)
    elif icon == "power":
        # Боевой щит со звездой (Малиновая ветка Squad Power)
        shield = [(cx, cy - 21), (cx + 17, cy - 12), (cx + 14, cy + 8), (cx, cy + 21), (cx - 14, cy + 8), (cx - 17, cy - 12)]
        draw.polygon(shield, fill=tone((255, 110, 175)), outline=tone((80, 12, 48)))
        draw.polygon([(cx, cy - 11), (cx + 4, cy - 2), (cx + 12, cy - 2), (cx + 5, cy + 4), (cx + 8, cy + 12), (cx, cy + 7), (cx - 8, cy + 12), (cx - 5, cy + 4), (cx - 12, cy - 2), (cx - 4, cy - 2)], fill=tone((255, 240, 150)))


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
    """Генерирует обновлённую PNG-картинку Дерева навыков с поддержкой тем Магазина Престижа."""
    w, h = 1420, 800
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
    ox, oy, sx, sy, hex_r = 710.0, 415.0, 110.0, 104.0, 52.0

    def nxy(nk: str) -> Tuple[float, float]:
        gx, gy = vis_nodes[nk]["pos"]
        return (ox + gx * sx, oy + gy * sy)

    for nk, nd in vis_nodes.items():
        if not nd["req"] or nd["req"] not in vis_nodes:
            continue
        x1, y1 = nxy(nd["req"])
        x2, y2 = nxy(nk)
        col, lw = ((255, 248, 175), 8) if nk in unlocked else (((255, 225, 115), 6) if nk in available else ((125, 82, 18), 5))
        draw.line([(x1, y1), (x2, y2)], fill=(35, 22, 10), width=lw + 4)
        draw.line([(x1, y1), (x2, y2)], fill=col, width=lw)

    f_title, f_cost, f_hdr, f_bal, f_sub = _get_font(16), _get_font(14), _get_font(28), _get_font(22), _get_font(16)
    _draw_text_outlined(draw, (32, 34), "UPGRADE TREE", f_hdr, (255, 255, 255), anchor="lm", stroke=3)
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
            draw.polygon(_hex_points(cx, cy, hex_r + 6), fill=(255, 250, 190))
            fc, ic, oc, dim = bc, rc, (255, 255, 255), False
        else:
            fc, ic, oc, dim = tuple(max(18, int(c * 0.30)) for c in bc), tuple(max(14, int(c * 0.22)) for c in bc), (20, 20, 24), True

        draw.polygon(_hex_points(cx, cy, hex_r + 2), fill=oc)
        draw.polygon(_hex_points(cx, cy, hex_r - 2), fill=fc)
        draw.polygon(_hex_points(cx, cy, hex_r - 8), fill=ic)
        _draw_branch_emblem(draw, cx, cy + 2, nd["icon"], dim=dim)
        if not is_u and not is_a:
            _draw_padlock(draw, cx, cy + 4)
        _draw_text_outlined(draw, (cx, cy - 28), nd["title"], f_title, (255, 255, 255) if (is_u or is_a) else (200, 200, 205), stroke=2)
        if is_u:
            _draw_text_outlined(draw, (cx, cy + 30), "OWNED", f_cost, (170, 255, 165), stroke=2)
        else:
            _draw_text_outlined(draw, (cx, cy + 30), "FREE" if nd["cost"] == 0 else f"{nd['cost']} Gems", f_cost, (95, 245, 255) if is_a else (115, 195, 225), stroke=2)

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
    "easy":   (15.0, 0.00, 1.5, 0.00,  0.0),
    "med":    (35.0, 0.10, 1.5, 0.00,  0.0),
    "hard":   (60.0, 0.20, 1.5, 0.04,  0.0),
    "insane": (80.0, 0.30, 1.7, 0.06, 15.0),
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


def render_battle_pass_image(u: Dict[str, Any], bp_st: Dict[str, Any], page: int = 0) -> bytes:
    """
    Генерирует сочную игровую PNG-ленту Battle Pass с 2x суперсэмплингом (антиалиасинг),
    центральной шкалой уровней между Free и Premium и 3D-карточками наград.
    """
    W, H = 2840, 1520
    theme_key = str(u.get("ui_theme") or "default")
    th = PRESTIGE_THEMES.get(theme_key, PRESTIGE_THEMES["default"])

    # 1. Яркий игровой фон выбранной темы Престижа с диагональными полосами
    img = Image.new("RGB", (W, H), th["bg"])
    tr, tg, tb_ = th["top"]
    dr, dg, db_ = th["delta"]
    bot_c = (
        max(0, min(255, tr + dr)),
        max(0, min(255, tg + dg)),
        max(0, min(255, tb_ + db_)),
    )
    _bp_vgrad_box(img, (0, 0, W, H), 0, (tr, tg, tb_), bot_c)
    draw = ImageDraw.Draw(img)

    # Диагональные игровые полосы и тонкая гекс-сетка на фоне
    stripe_c = tuple(max(0, min(255, int(c * 0.90))) for c in th["bg"])
    for sx in range(-H, W + H, 220):
        draw.polygon([(sx, 0), (sx + 95, 0), (sx - H + 95, H), (sx - H, H)], fill=stripe_c)
    for gx in range(80, W, 220):
        for gy in range(80, H, 220):
            draw.polygon(_hex_points(gx, gy, 44), outline=th["hex"])

    cur_lvl = int(bp_st["level"])
    xp_in = int(bp_st["xp_in_lvl"])
    xp_nx = int(bp_st["xp_next"])
    is_prem = bool(bp_st["premium"])
    c_free: Set[int] = set(bp_st["claimed_free"])
    c_prem: Set[int] = set(bp_st["claimed_prem"])
    s_name = (cfg_str("bp_season_name") or "SEASON 1: BUGGED OUT").upper()[:28]

    # 2. Верхняя игровая шапка-баннер (с 3D-тенью и золотой кромкой)
    draw.rounded_rectangle([54, 46, W - 54, 294], radius=36, fill=(10, 14, 24))
    _bp_vgrad_box(img, (54, 36, W - 54, 282), 36, (30, 42, 74), (16, 22, 42))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([54, 36, W - 54, 282], radius=36, outline=(255, 206, 68), width=6)

    # Крупный 3D-гексагон текущего уровня слева в шапке
    lv_cx, lv_cy = 186, 158
    draw.polygon(_hex_points(lv_cx, lv_cy + 10, 88), fill=(12, 16, 28))
    draw.polygon(_hex_points(lv_cx, lv_cy, 88), fill=(255, 210, 58))
    draw.polygon(_hex_points(lv_cx, lv_cy, 76), fill=(36, 168, 248) if not is_prem else (228, 144, 18))
    _bp_shadow_text(draw, (lv_cx, lv_cy - 22), "LEVEL", _get_font(24), (225, 245, 255), dy=3)
    _bp_shadow_text(draw, (lv_cx, lv_cy + 18), f"{cur_lvl}", _get_font(60), (255, 255, 255), dy=5)

    # Заголовок сезона и страница
    _bp_shadow_text(draw, (308, 102), f"BATTLE PASS  •  {s_name}", _get_font(56), (255, 255, 255), anchor="lm", dy=5)
    _bp_shadow_text(
        draw, (308, 158),
        f"TIER {cur_lvl} / {BP_MAX_LEVEL}    •    PAGE {page + 1} / {BP_MAX_LEVEL // BP_PER_PAGE}",
        _get_font(32), (168, 228, 255), anchor="lm", dy=3,
    )

    # 3D-полоса опыта BP XP
    bx1, by1, bx2, by2 = 308, 198, W - 640, 252
    draw.rounded_rectangle([bx1, by1 + 4, bx2, by2 + 6], radius=26, fill=(8, 12, 22))
    draw.rounded_rectangle([bx1, by1, bx2, by2], radius=26, fill=(22, 30, 52), outline=(88, 118, 174), width=4)
    ratio_xp = 1.0 if cur_lvl >= BP_MAX_LEVEL else max(0.0, min(1.0, xp_in / max(1, xp_nx)))
    fw = int((bx2 - bx1 - 12) * ratio_xp)
    if fw > 24:
        _bp_vgrad_box(img, (bx1 + 6, by1 + 6, bx1 + 6 + fw, by2 - 6), 20, (92, 248, 156), (28, 184, 96))
        draw = ImageDraw.Draw(img)
    if cur_lvl >= BP_MAX_LEVEL:
        _p_rem = int(bp_st.get("piggy_rem", 0))
        _p_av = int(bp_st.get("piggy_avail", 0))
        xp_lbl = f"PIGGY BANK 31+: {_p_rem} / {BP_PIGGY_STEP_XP} XP  •  READY: {_p_av}"
    else:
        xp_lbl = f"{xp_in} / {xp_nx} BP XP  →  LVL {cur_lvl + 1}"
    _bp_shadow_text(draw, ((bx1 + bx2) / 2, (by1 + by2) / 2), xp_lbl, _get_font(28), (255, 255, 255), dy=3)

    # Статус-бейдж справа в шапке
    sx1, sy1, sx2, sy2 = W - 596, 84, W - 92, 232
    draw.rounded_rectangle([sx1, sy1 + 10, sx2, sy2 + 10], radius=28, fill=(10, 12, 22))
    if is_prem:
        _bp_vgrad_box(img, (sx1, sy1, sx2, sy2), 28, (255, 210, 62), (206, 122, 14))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([sx1, sy1, sx2, sy2], radius=28, outline=(255, 246, 176), width=5)
        _bp_draw_crown(draw, sx1 + 66, (sy1 + sy2) / 2 - 4, 0.9)
        _bp_shadow_text(draw, (sx1 + 300, sy1 + 54), "PREMIUM", _get_font(44), (255, 255, 255), shadow=(112, 58, 6), dy=4)
        _bp_shadow_text(draw, (sx1 + 300, sy1 + 106), "PASS ACTIVE", _get_font(26), (255, 245, 195), shadow=(112, 58, 6), dy=3)
    else:
        _bp_vgrad_box(img, (sx1, sy1, sx2, sy2), 28, (54, 92, 162), (30, 52, 102))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([sx1, sy1, sx2, sy2], radius=28, outline=(146, 196, 255), width=5)
        _bp_shadow_text(draw, ((sx1 + sx2) / 2, sy1 + 56), "FREE PASS", _get_font(44), (255, 255, 255), dy=4)
        _bp_shadow_text(draw, ((sx1 + sx2) / 2, sy1 + 108), "UPGRADE FOR PREMIUM", _get_font(22), (255, 226, 118), dy=3)

    # 3. Координаты двух треков + ЦЕНТРАЛЬНОЙ ДОРОЖКИ УРОВНЕЙ МЕЖДУ НИМИ
    free_y1, free_y2 = 336, 766
    mid_y = 856
    prem_y1, prem_y2 = 946, 1436

    # Левые ярлыки рядов (сочные 3D-плашки)
    # FREE TRACK
    draw.rounded_rectangle([54, free_y1 + 12, 332, free_y2 + 12], radius=30, fill=(14, 34, 72))
    _bp_vgrad_box(img, (54, free_y1, 332, free_y2), 30, (48, 134, 242), (24, 74, 168))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([54, free_y1, 332, free_y2], radius=30, outline=(156, 216, 255), width=5)
    _bp_shadow_text(draw, (193, (free_y1 + free_y2) / 2 - 24), "FREE", _get_font(54), (255, 255, 255), shadow=(12, 38, 92), dy=5)
    _bp_shadow_text(draw, (193, (free_y1 + free_y2) / 2 + 34), "REWARDS", _get_font(28), (195, 232, 255), shadow=(12, 38, 92), dy=3)

    # PREMIUM TRACK
    draw.rounded_rectangle([54, prem_y1 + 12, 332, prem_y2 + 12], radius=30, fill=(68, 34, 8))
    if is_prem:
        _bp_vgrad_box(img, (54, prem_y1, 332, prem_y2), 30, (248, 186, 36), (176, 94, 12))
    else:
        _bp_vgrad_box(img, (54, prem_y1, 332, prem_y2), 30, (124, 58, 168), (64, 28, 102))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([54, prem_y1, 332, prem_y2], radius=30, outline=(255, 224, 96), width=6)
    _bp_draw_crown(draw, 193, prem_y1 + 122, 1.35)
    _bp_shadow_text(draw, (193, prem_y1 + 242), "PREMIUM", _get_font(44), (255, 246, 196), shadow=(56, 22, 68), dy=5)
    _bp_shadow_text(draw, (193, prem_y1 + 298), "PASS TRACK", _get_font(26), (255, 218, 118), shadow=(56, 22, 68), dy=3)

    # 4. 5 колонок уровней
    start_lvl = page * BP_PER_PAGE + 1
    col_x0, col_step, card_w = 382, 486, 446

    # Центральная шкала прогресса между Free и Premium
    bar_x1 = col_x0 + card_w / 2
    bar_x2 = col_x0 + 4 * col_step + card_w / 2
    draw.rounded_rectangle([bar_x1 - 24, mid_y - 22, bar_x2 + 24, mid_y + 22], radius=22, fill=(14, 18, 32), outline=(66, 82, 124), width=4)
    for i in range(4):
        lv_a = start_lvl + i
        x_a = col_x0 + i * col_step + card_w / 2
        x_b = col_x0 + (i + 1) * col_step + card_w / 2
        if cur_lvl >= lv_a + 1:
            draw.rectangle([x_a, mid_y - 12, x_b, mid_y + 12], fill=(64, 232, 134))
        elif cur_lvl == lv_a and cur_lvl < BP_MAX_LEVEL:
            prog_w = (x_b - x_a) * (xp_in / max(1, xp_nx))
            if prog_w > 4:
                draw.rectangle([x_a, mid_y - 12, x_a + prog_w, mid_y + 12], fill=(64, 212, 255))

    kind_meta = {
        "coins":       ("COINS",     (248, 188, 28)),
        "gems":        ("GEMS",      (42, 196, 248)),
        "tokens":      ("TOKENS",    (168, 92, 255)),
        "dust":        ("DUST",      (226, 98, 248)),
        "xp_books":    ("XP BOOK",   (66, 152, 255)),
        "parasite":    ("PARASITE",  (238, 68, 86)),
        "title":       ("TITLE",     (198, 88, 255)),
        "card_free30": ("MYTHIC",    (242, 62, 68)),
        "card_prem30": ("EXCLUSIVE", (255, 86, 196)),
    }

    for i in range(BP_PER_PAGE):
        lv = start_lvl + i
        if lv > BP_MAX_LEVEL:
            continue
        x1 = col_x0 + i * col_step
        cx = x1 + card_w / 2
        reached = cur_lvl >= lv
        is_milestone = (lv % 5 == 0)

        # Объёмный гексагон уровня на центральной дорожке
        draw.polygon(_hex_points(cx, mid_y + 7, 58), fill=(10, 14, 24))
        if reached:
            draw.polygon(_hex_points(cx, mid_y, 58), fill=(198, 255, 220))
            draw.polygon(_hex_points(cx, mid_y, 50), fill=(36, 198, 108))
        elif lv == cur_lvl + 1:
            draw.polygon(_hex_points(cx, mid_y, 58), fill=(162, 238, 255))
            draw.polygon(_hex_points(cx, mid_y, 50), fill=(38, 146, 232))
        else:
            draw.polygon(_hex_points(cx, mid_y, 58), fill=(255, 212, 74) if is_milestone else (112, 128, 168))
            draw.polygon(_hex_points(cx, mid_y, 50), fill=(52, 62, 92))
        _bp_shadow_text(draw, (cx, mid_y), f"{lv}", _get_font(42), (255, 255, 255), dy=4)

        spec = BP_REWARDS[lv]
        for track_key, y1, y2, claimed_set, need_prem in (
            ("free", free_y1, free_y2, c_free, False),
            ("prem", prem_y1, prem_y2, c_prem, True),
        ):
            kind, _, png_lbl, _ = spec[track_key]
            k_title, accent = kind_meta.get(kind, ("REWARD", (120, 180, 255)))
            is_claimed = lv in claimed_set
            can_claim = reached and (not is_claimed) and (is_prem or not need_prem)
            is_locked = (not reached) or (need_prem and not is_prem)

            # Палитра 3D-карточки (сочная, объёмная, без унылой черноты!)
            if is_claimed:
                top_bg, bot_bg = (28, 92, 64), (18, 56, 40)
                rim_col = (92, 242, 152)
                pill_top, pill_bot, pill_txt = (38, 184, 98), (24, 132, 68), "CLAIMED"
            elif can_claim:
                top_bg, bot_bg = ((132, 86, 24), (72, 42, 14)) if need_prem else ((44, 102, 168), (24, 58, 108))
                rim_col = (255, 224, 72)
                pill_top, pill_bot, pill_txt = (74, 228, 118), (36, 174, 78), "CLAIM!"
            else:
                if need_prem:
                    top_bg, bot_bg = (68, 42, 92), (38, 22, 58)
                    rim_col = (242, 192, 68) if is_milestone else (188, 144, 62)
                    pill_top, pill_bot, pill_txt = (128, 68, 172), (82, 40, 118), "PREMIUM"
                else:
                    top_bg, bot_bg = (40, 62, 104), (24, 38, 68)
                    rim_col = (128, 198, 255) if is_milestone else (86, 118, 168)
                    pill_top, pill_bot, pill_txt = (58, 78, 118), (38, 52, 84), f"LVL {lv}"

            # Внешняя 3D-фаска и ореол готовности
            if can_claim:
                draw.rounded_rectangle([x1 - 10, y1 - 10, x1 + card_w + 10, y2 + 12], radius=34, fill=(255, 214, 58))
            draw.rounded_rectangle([x1, y1 + 12, x1 + card_w, y2 + 12], radius=28, fill=(10, 14, 26))
            _bp_vgrad_box(img, (x1, y1, x1 + card_w, y2), 28, top_bg, bot_bg)
            draw = ImageDraw.Draw(img)

            # Цветная верхняя акцентная полоска карточки (индикатор категории награды)
            _bp_vgrad_box(img, (x1 + 18, y1 + 14, x1 + card_w - 18, y1 + 32), 9, accent, tuple(max(0, int(c * 0.72)) for c in accent))
            draw = ImageDraw.Draw(img)

            # Мягкий глянцевый блик за иконкой
            icon_y = y1 + (156 if not need_prem else 178)
            glow_r = 76
            glow_c = tuple(min(255, int(top_bg[j] * 0.65 + accent[j] * 0.35)) for j in range(3))
            draw.ellipse([cx - glow_r, icon_y - glow_r, cx + glow_r, icon_y + glow_r], fill=glow_c)

            draw.rounded_rectangle([x1, y1, x1 + card_w, y2], radius=28, outline=rim_col, width=6 if (can_claim or is_milestone) else 4)

            # Сочная иконка награды (всегда яркая и вкусная!)
            _draw_bp_reward_icon(draw, cx, icon_y, kind)

            # Угловой статус-бейдж (замочек или зелёная печать)
            if is_claimed:
                _bp_draw_check_badge(draw, x1 + card_w - 44, y1 + 56)
            elif is_locked:
                _bp_draw_lock_badge(draw, x1 + card_w - 44, y1 + 56, gold=need_prem)
            elif can_claim:
                _bp_draw_sparkle(draw, x1 + card_w - 42, y1 + 56, 20, (255, 245, 145))

            # Крупная подпись количества и типа награды
            val_y = y1 + (266 if not need_prem else 306)
            _bp_shadow_text(draw, (cx, val_y), png_lbl, _get_font(48), (255, 255, 255), dy=4)
            _bp_shadow_text(draw, (cx, val_y + 44), k_title, _get_font(24), (218, 234, 255) if not need_prem else (255, 230, 165), dy=3)

            # Нижняя 3D-пилюля статуса
            px1, py1, px2, py2 = x1 + 48, y2 - 74, x1 + card_w - 48, y2 - 20
            draw.rounded_rectangle([px1, py1 + 5, px2, py2 + 5], radius=20, fill=(10, 14, 24))
            _bp_vgrad_box(img, (px1, py1, px2, py2), 20, pill_top, pill_bot)
            draw = ImageDraw.Draw(img)
            _bp_shadow_text(draw, (cx, (py1 + py2) / 2), pill_txt, _get_font(26), (255, 255, 255), dy=3)

    # 5. Даунскейл 2x -> 1x (идеальное сглаживание всех краёв и шрифтов)
    resample_lanczos = getattr(Image, "Resampling", Image).LANCZOS
    final_img = img.resize((1420, 760), resample_lanczos)
    buf = io.BytesIO()
    final_img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ==============================================================================
# 2. БАЗА ДАННЫХ v4.0 (ИЗОЛИРОВАННЫЙ КОНТЕКСТ, КЛАНЫ, ТРЕЙТЫ, ТОРГОВЕЦ, ПЛАЗА)
# ==============================================================================

def esc(v: Any) -> str:
    return html.escape(str(v or ""))


class Database:
    """
    Универсальная асинхронная БД для главного бота и каждого изолированного
    дочернего бота (/linkbot). Все настройки и редкости привязаны к self.ctx.
    """

    def __init__(self, ctx: BotRuntimeContext):
        self.ctx = ctx
        self.path = ctx.db_path
        self.is_child = ctx.is_child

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
                    trait_tokens INTEGER DEFAULT 0,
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
                    in_event_mode INTEGER DEFAULT 0,
                    clan_id INTEGER DEFAULT 0,
                    clan_role TEXT DEFAULT 'member',
                    clan_joined_at INTEGER DEFAULT 0,
                    clan_leave_until INTEGER DEFAULT 0,
                    clan_donated_coins INTEGER DEFAULT 0,
                    clan_donated_gems INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS clans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    tag TEXT NOT NULL UNIQUE,
                    description TEXT DEFAULT '',
                    leader_id INTEGER NOT NULL,
                    join_mode TEXT DEFAULT 'open',
                    bank_coins INTEGER DEFAULT 0,
                    bank_gems INTEGER DEFAULT 0,
                    upgrades_json TEXT DEFAULT '{{}}',
                    boosts_json TEXT DEFAULT '{{}}',
                    boosts_cd_json TEXT DEFAULT '{{}}',
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS clan_requests (
                    clan_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    created_at INTEGER DEFAULT 0,
                    PRIMARY KEY (clan_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS clan_war_scores (
                    week_key TEXT NOT NULL,
                    clan_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    cp INTEGER DEFAULT 0,
                    PRIMARY KEY (week_key, clan_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS clan_war_claims (
                    week_key TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    milestone_key TEXT NOT NULL,
                    PRIMARY KEY (week_key, user_id, milestone_key)
                );

                CREATE TABLE IF NOT EXISTS merchant_visits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    starts_at INTEGER NOT NULL,
                    ends_at INTEGER NOT NULL,
                    items_json TEXT DEFAULT '[]',
                    active INTEGER DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS merchant_purchases (
                    visit_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    slot_id TEXT NOT NULL,
                    qty INTEGER DEFAULT 0,
                    PRIMARY KEY (visit_id, user_id, slot_id)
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

                CREATE TABLE IF NOT EXISTS hq_zones (
                    zone_key TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    enemy_side_label TEXT NOT NULL,
                    active INTEGER DEFAULT 1,
                    sort_order INTEGER DEFAULT 0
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

                CREATE TABLE IF NOT EXISTS chat_daily_limits (
                    day_key TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    cnt INTEGER DEFAULT 0,
                    PRIMARY KEY (day_key, user_id, kind)
                );

                CREATE TABLE IF NOT EXISTS chat_duel_stake_pairs (
                    day_key TEXT NOT NULL,
                    pair_key TEXT NOT NULL,
                    PRIMARY KEY (day_key, pair_key)
                );

                CREATE TABLE IF NOT EXISTS chat_meta (
                    chat_id INTEGER PRIMARY KEY,
                    last_drop_at INTEGER DEFAULT 0,
                    last_boss_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS chat_known_players (
                    chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    PRIMARY KEY (chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS event_shop_purchases (
                    period_key TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    item_key TEXT NOT NULL,
                    qty INTEGER DEFAULT 0,
                    PRIMARY KEY (period_key, user_id, item_key)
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
                    db_path TEXT DEFAULT '',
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
                    trait TEXT DEFAULT '',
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

                CREATE TABLE IF NOT EXISTS deck_presets (
                    user_id INTEGER NOT NULL,
                    slot_num INTEGER NOT NULL,
                    name TEXT DEFAULT '',
                    inv_ids_json TEXT DEFAULT '[]',
                    PRIMARY KEY (user_id, slot_num)
                );

                CREATE TABLE IF NOT EXISTS plaza_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deal_type TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    seller_id INTEGER DEFAULT 0,
                    buyer_id INTEGER DEFAULT 0,
                    created_at INTEGER DEFAULT 0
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

            # Базовые редкости сидятся и в главный, и в новый пустой дочерний бот
            r_cnt = (await (await conn.execute("SELECT COUNT(*) FROM rarities")).fetchone())[0]
            if r_cnt == 0:
                for rk, rn, re_, rw, rich, rser in DEFAULT_RARITIES:
                    await conn.execute(
                        "INSERT OR IGNORE INTO rarities (key, name, emoji, weight, infect_chance, has_serial) VALUES (?, ?, ?, ?, ?, ?)",
                        (rk, rn, re_, rw, rich, rser),
                    )

            # Перенос старых лотов market -> plaza_booths (если восстанавливается старый бэкап)
            old_mkt = await (await conn.execute("SELECT * FROM market")).fetchall()
            if old_mkt:
                for lot in old_mkt:
                    ex_b = await (await conn.execute(
                        "SELECT 1 FROM plaza_booths WHERE item_type = 'card' AND inv_id = ?", (lot["inv_id"],)
                    )).fetchone()
                    if not ex_b:
                        await conn.execute(
                            "INSERT INTO plaza_booths (seller_id, item_type, inv_id, voucher_id, currency, price, created_at) VALUES (?, 'card', ?, 0, 'coins', ?, ?)",
                            (lot["seller_id"], lot["inv_id"], lot["price"], lot["created_at"]),
                        )
                await conn.execute("DELETE FROM market")

            hq_seeded_r = await (await conn.execute("SELECT value FROM settings WHERE key = 'hq_zones_seeded'")).fetchone()
            hq_seeded = bool(hq_seeded_r and str(hq_seeded_r[0]) == "1")
            if self.is_child:
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('v32_gems_denominated', '1')")
                if not hq_seeded:
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('tg_enabled', '0')")
                    if self.ctx.template == "clean":
                        await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('factions_json', ?)", (json.dumps(CLEAN_FACTIONS, ensure_ascii=False),))
                        await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('rank_leagues_json', ?)", (json.dumps(CLEAN_RANK_LEAGUES, ensure_ascii=False),))
                        await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('battle_player_side', 'Ваша команда')")
                        await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('battle_enemy_side', 'Противники')")
                    else:
                        for idx_z, (zk, (zt, zs)) in enumerate(HQ_ZONES.items(), 1):
                            await conn.execute("INSERT OR IGNORE INTO hq_zones (zone_key, title, enemy_side_label, active, sort_order) VALUES (?, ?, ?, 1, ?)", (zk, zt, zs, idx_z))
                            for dk in HQ_DIFFS:
                                await conn.execute(
                                    "INSERT OR IGNORE INTO hq_stages (zone, diff, enemy_ids_json, team_size, stat_mult, reward_card_id, infect_chance) VALUES (?, ?, '[]', 2, 0.8, 0, 5.0)",
                                    (zk, dk),
                                )
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('hq_zones_seeded', '1')")
            else:
                # Главный бот: одноразовая деноминация v3.2 + автодозаполнение логов + HQ + Thanksgiving
                v32_flag = await (await conn.execute("SELECT value FROM settings WHERE key = 'v32_gems_denominated'")).fetchone()
                if not v32_flag or str(v32_flag["value"]) != "1":
                    await conn.execute("UPDATE users SET gems = CASE WHEN gems > 0 THEN MAX(10, gems / 10) ELSE 0 END")
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_chance_pct', '25.0')")
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_min', '3')")
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gem_drop_max', '8')")
                    for dk, (gmn, gmx) in HQ_V32_GEMS_BY_DIFF.items():
                        await conn.execute("UPDATE hq_stages SET gems_min = ?, gems_max = ? WHERE diff = ?", (gmn, gmx, dk))
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('v32_gems_denominated', '1')")

                now = int(time.time())
                for idx, (ver, title, body) in enumerate(INITIAL_UPDATE_LOGS):
                    ex_ul = await (await conn.execute("SELECT 1 FROM update_logs WHERE LOWER(version) = LOWER(?) LIMIT 1", (ver,))).fetchone()
                    if not ex_ul:
                        await conn.execute(
                            "INSERT INTO update_logs (version, title, body, created_at) VALUES (?, ?, ?, ?)",
                            (ver, title, body, now - (len(INITIAL_UPDATE_LOGS) - idx) * 60),
                        )

                cur_row = await (await conn.execute("SELECT id FROM currencies WHERE LOWER(name) LIKE '%turkey legs%' LIMIT 1")).fetchone()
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
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('tg_currency_id', ?)", (str(tg_cur_id),))

                infected_ids_by_name: Dict[str, int] = {}
                for spec in DEFAULT_INFECTED_AGENTS:
                    ex_c = await (await conn.execute("SELECT id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (spec["name"],))).fetchone()
                    if ex_c:
                        infected_ids_by_name[spec["name"]] = int(ex_c["id"])
                    else:
                        ins_c = await conn.execute(
                            "INSERT INTO cards (name, faction, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult, hide_from_ai, description, photo_id) VALUES (?, ?, ?, ?, ?, ?, 1.15, 1.15, 1, ?, '')",
                            (spec["name"], spec["faction"], spec["rarity"], spec["class_type"], spec["hp"], spec["atk"], spec["description"]),
                        )
                        infected_ids_by_name[spec["name"]] = int(ins_c.lastrowid)

                if not hq_seeded:
                    for idx_z, (zk, (zt, zs)) in enumerate(HQ_ZONES.items(), 1):
                        await conn.execute("INSERT OR IGNORE INTO hq_zones (zone_key, title, enemy_side_label, active, sort_order) VALUES (?, ?, ?, 1, ?)", (zk, zt, zs, idx_z))
                    await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('hq_zones_seeded', '1')")
                existing_zkeys = {r[0] for r in await (await conn.execute("SELECT zone_key FROM hq_zones")).fetchall()}
                hq_en_cnt = (await (await conn.execute("SELECT COUNT(*) FROM hq_enemies")).fetchone())[0]
                if not hq_seeded and hq_en_cnt == 0:
                    for en in DEFAULT_HQ_ENEMIES:
                        if en["zone"] in existing_zkeys:
                            await conn.execute(
                                "INSERT INTO hq_enemies (zone, name, rarity, class_type, hp, atk, booster_dmg_mult, booster_hp_mult) VALUES (?, ?, ?, ?, ?, ?, 1.15, 1.15)",
                                (en["zone"], en["name"], en["rarity"], en["class_type"], en["hp"], en["atk"]),
                            )

                hq_en_rows = await (await conn.execute("SELECT id, zone, name FROM hq_enemies")).fetchall()
                hq_en_map = {(r["zone"], r["name"].lower()): int(r["id"]) for r in hq_en_rows}

                for z, df, en_names, tsz, smult, rew_name, inf_ch, cmin, cmax, gmin, gmax, trw, trl in DEFAULT_HQ_STAGE_SPECS:
                    if z not in existing_zkeys:
                        continue
                    ex_st = await (await conn.execute("SELECT 1 FROM hq_stages WHERE zone = ? AND diff = ?", (z, df))).fetchone()
                    if not ex_st:
                        eids = [hq_en_map[(z, nm.lower())] for nm in en_names if (z, nm.lower()) in hq_en_map]
                        rew_cid = infected_ids_by_name.get(rew_name, 0)
                        await conn.execute(
                            "INSERT INTO hq_stages (zone, diff, enemy_ids_json, team_size, stat_mult, reward_card_id, infect_chance, coins_min, coins_max, gems_min, gems_max, trophies_win, trophies_lose) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (z, df, json.dumps(eids), tsz, smult, rew_cid, inf_ch, cmin, cmax, gmin, gmax, trw, trl),
                        )

                for skey, cname in (
                    ("tg_inf_card_easy", "infected chef cameraman"),
                    ("tg_inf_card_med", "infected waiter speakerman"),
                    ("tg_inf_card_hard", "infected turkey titan cameraman"),
                ):
                    srow = await (await conn.execute("SELECT value FROM settings WHERE key = ?", (skey,))).fetchone()
                    if not srow or str(srow["value"]) in ("0", ""):
                        cr = await (await conn.execute("SELECT id FROM cards WHERE LOWER(name) = ? LIMIT 1", (cname,))).fetchone()
                        if cr:
                            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (skey, str(cr["id"])))

            await conn.commit()

        await self.reload_settings()
        await self.reload_rarities()
        await self.reload_hq_zones()

    async def _auto_migrate(self, conn: aiosqlite.Connection) -> None:
        expected: Dict[str, List[Tuple[str, str]]] = {
            "users": [
                ("username", "TEXT DEFAULT ''"),
                ("full_name", "TEXT DEFAULT 'Игрок'"),
                ("coins", f"INTEGER DEFAULT {INITIAL_COINS}"),
                ("gems", "INTEGER DEFAULT 0"),
                ("trait_tokens", "INTEGER DEFAULT 0"),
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
                ("mod_enemy_crit", "INTEGER DEFAULT 0"),
                ("mod_enemy_vamp", "INTEGER DEFAULT 0"),
                ("mod_curse_heal", "INTEGER DEFAULT 0"),
                ("mod_fire_arena", "INTEGER DEFAULT 0"),
                ("mod_glass_cannon", "INTEGER DEFAULT 0"),
                ("mod_player_armor", "INTEGER DEFAULT 0"),
                ("mod_training_xp", "INTEGER DEFAULT 0"),
                ("trait_stop_tier", "TEXT DEFAULT 'legendary'"),
                ("in_event_mode", "INTEGER DEFAULT 0"),
                ("clan_id", "INTEGER DEFAULT 0"),
                ("clan_role", "TEXT DEFAULT 'member'"),
                ("clan_joined_at", "INTEGER DEFAULT 0"),
                ("clan_leave_until", "INTEGER DEFAULT 0"),
                ("clan_donated_coins", "INTEGER DEFAULT 0"),
                ("clan_donated_gems", "INTEGER DEFAULT 0"),
                ("prestige_stars", "INTEGER DEFAULT 0"),
                ("dust", "INTEGER DEFAULT 0"),
                ("xp_books", "INTEGER DEFAULT 0"),
                ("prestige_title", "TEXT DEFAULT ''"),
                ("prestige_titles_json", "TEXT DEFAULT '[]'"),
                ("prestige_badge", "TEXT DEFAULT ''"),
                ("ui_theme", "TEXT DEFAULT 'default'"),
                ("ui_themes_json", "TEXT DEFAULT '[]'"),
                ("bp_season", "INTEGER DEFAULT 1"),
                ("bp_xp", "INTEGER DEFAULT 0"),
                ("bp_premium", "INTEGER DEFAULT 0"),
                ("bp_claimed_free", "TEXT DEFAULT '[]'"),
                ("bp_claimed_prem", "TEXT DEFAULT '[]'"),
                ("bp_piggy_claimed_free", "INTEGER DEFAULT 0"),
                ("bp_piggy_claimed_prem", "INTEGER DEFAULT 0"),
                ("win_streak", "INTEGER DEFAULT 0"),
                ("best_win_streak", "INTEGER DEFAULT 0"),
                ("trait_pity_epic", "INTEGER DEFAULT 0"),
                ("trait_pity_leg", "INTEGER DEFAULT 0"),
            ],
            "inventory": [
                ("level", "INTEGER DEFAULT 1"),
                ("xp", "REAL DEFAULT 0"),
                ("is_shiny", "INTEGER DEFAULT 0"),
                ("is_infected", "INTEGER DEFAULT 0"),
                ("serial_number", "INTEGER DEFAULT 0"),
                ("sign_type", "TEXT DEFAULT 'none'"),
                ("signed_by", "TEXT DEFAULT ''"),
                ("trait", "TEXT DEFAULT ''"),
                ("equip_slot", "INTEGER DEFAULT 0"),
                ("acquired_at", "INTEGER DEFAULT 0"),
                ("is_locked", "INTEGER DEFAULT 0"),
            ],
            "child_bots": [
                ("bot_id", "INTEGER DEFAULT 0"),
                ("username", "TEXT DEFAULT ''"),
                ("title", "TEXT DEFAULT ''"),
                ("db_path", "TEXT DEFAULT ''"),
                ("template", "TEXT DEFAULT 'clean'"),
                ("is_active", "INTEGER DEFAULT 1"),
                ("is_banned", "INTEGER DEFAULT 0"),
                ("updates_count", "INTEGER DEFAULT 0"),
                ("last_error", "TEXT DEFAULT ''"),
                ("created_at", "INTEGER DEFAULT 0"),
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
            "world_boss_hits": [("stun_until", "INTEGER DEFAULT 0")],
            "rarities": [
                ("name", "TEXT DEFAULT 'Common'"),
                ("emoji", "TEXT DEFAULT '⚪️'"),
                ("weight", "INTEGER DEFAULT 1"),
                ("infect_chance", "REAL DEFAULT 1.0"),
                ("has_serial", "INTEGER DEFAULT 0"),
            ],
            "cards": [
                ("faction", "TEXT DEFAULT 'skibidi'"),
                ("rarity", "TEXT DEFAULT 'common'"),
                ("class_type", "TEXT DEFAULT 'Single'"),
                ("booster_dmg_mult", "REAL DEFAULT 1.15"),
                ("booster_hp_mult", "REAL DEFAULT 1.15"),
                ("hide_from_ai", "INTEGER DEFAULT 0"),
                ("hide_from_index", "INTEGER DEFAULT 0"),
                ("description", "TEXT DEFAULT ''"),
                ("photo_id", "TEXT DEFAULT ''"),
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
        self.ctx.settings.clear()
        self.ctx.settings.update(DEFAULT_SETTINGS)
        async with aiosqlite.connect(self.path) as conn:
            for k, v in await (await conn.execute("SELECT key, value FROM settings")).fetchall():
                self.ctx.settings[k] = str(v)

    async def set_setting(self, key: str, value: str) -> None:
        self.ctx.settings[key] = str(value)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
            await conn.commit()

    # -------------------- 🧬 Трейты и Токены трейтов --------------------

    async def add_trait_tokens(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET trait_tokens = MAX(0, trait_tokens + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def set_inv_trait(self, inv_id: int, trait_key: str) -> None:
        """Сохраняет выкрученный трейт на конкретный экземпляр карты."""
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE inventory SET trait = ? WHERE id = ?", (str(trait_key or ""), inv_id))
            await conn.commit()

    async def roll_item_trait(self, uid: int, inv_id: int, pay_mode: str = "auto") -> Tuple[bool, str, str]:
        """Крутит случайный трейт на карте (за 1 🧬 Токен или за trait_roll_gems 💎)."""
        cost_gems = max(1, cfg_int("trait_roll_gems"))
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            it = await (await conn.execute(
                "SELECT i.id, i.user_id, i.trait, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type='card' AND pb.inv_id=i.id LIMIT 1) AS bid FROM inventory i WHERE i.id = ?",
                (inv_id,),
            )).fetchone()
            if not it or it["user_id"] != uid:
                return False, "Карта не найдена.", ""
            if it["bid"]:
                return False, "Снимите карту со стенда Трейд Плазы!", ""
            u = await (await conn.execute("SELECT gems, trait_tokens FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u:
                return False, "Игрок не найден.", ""

            use_token = False
            if pay_mode == "token":
                if u["trait_tokens"] < 1:
                    return False, "У вас нет 🧬 Токенов трейтов!", ""
                use_token = True
            elif pay_mode == "gems":
                if u["gems"] < cost_gems:
                    return False, f"Недостаточно гемов! Нужно {cost_gems} 💎.", ""
            else:
                if u["trait_tokens"] >= 1:
                    use_token = True
                elif u["gems"] < cost_gems:
                    return False, f"Нужен 1 🧬 Токен или {cost_gems} 💎 (у вас {u['gems']} 💎).", ""

            new_key = roll_random_trait()
            if use_token:
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens - 1 WHERE user_id = ?", (uid,))
                paid_s = "1 🧬 Токен"
            else:
                await conn.execute("UPDATE users SET gems = gems - ? WHERE user_id = ?", (cost_gems, uid))
                paid_s = f"{cost_gems} 💎"
            await conn.execute("UPDATE inventory SET trait = ? WHERE id = ?", (new_key, inv_id))
            await conn.commit()
            td = TRAITS[new_key]
            return True, f"🧬 Выпал трейт {td['emoji']} {td['name']} ({td['desc']}) за {paid_s}!", new_key


    # -------------------- 🏰 Кланы и Клановые Войны --------------------

    def _hydrate_clan_row(
        self,
        row: Any,
        war_cp: int = 0,
        members_cnt: Optional[int] = None,
        member_row: Optional[Any] = None,
        member_cp: int = 0,
    ) -> Dict[str, Any]:
        """Приводит строку клана к единому формату полей для всех экранов UI."""
        d = dict(row)
        d["coins"] = int(d.get("bank_coins") or 0)
        d["gems"] = int(d.get("bank_gems") or 0)
        d["open_join"] = 1 if d.get("join_mode", "open") == "open" else 0
        d["war_cp"] = int(war_cp)
        d["week_cp"] = int(war_cp)
        if members_cnt is not None:
            d["members_cnt"] = int(members_cnt)
        cds = parse_clan_boosts(d.get("boosts_cd_json"))
        max_cd = max(cds.values(), default=0)
        d["last_boost_at"] = max(0, max_cd - CLAN_BOOST_COOLDOWN) if max_cd > 0 else 0
        if member_row is not None:
            d["member_role"] = member_row["clan_role"] or "member"
            d["member_donated_coins"] = int(member_row["clan_donated_coins"] or 0)
            d["member_donated_gems"] = int(member_row["clan_donated_gems"] or 0)
            d["member_cp"] = int(member_cp)
        return d

    async def get_clan(self, clan_id: int) -> Optional[Dict[str, Any]]:
        if not clan_id:
            return None
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM users u WHERE u.clan_id = c.id) AS members_cnt,
                       COALESCE((SELECT SUM(s.cp) FROM clan_war_scores s WHERE s.week_key = ? AND s.clan_id = c.id), 0) AS week_cp
                FROM clans c WHERE c.id = ?
                """,
                (wk, clan_id),
            )).fetchone()
            return self._hydrate_clan_row(r, war_cp=r["week_cp"], members_cnt=r["members_cnt"]) if r else None

    async def get_user_clan(self, uid: int) -> Optional[Dict[str, Any]]:
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(
                "SELECT clan_id, clan_role, clan_donated_coins, clan_donated_gems FROM users WHERE user_id = ?",
                (uid,),
            )).fetchone()
            if not u or not u["clan_id"]:
                return None
            cid = int(u["clan_id"])
            c = await (await conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM users u2 WHERE u2.clan_id = c.id) AS members_cnt,
                       COALESCE((SELECT SUM(s.cp) FROM clan_war_scores s WHERE s.week_key = ? AND s.clan_id = c.id), 0) AS week_cp
                FROM clans c WHERE c.id = ?
                """,
                (wk, cid),
            )).fetchone()
            if not c:
                return None
            mcp_r = await (await conn.execute(
                "SELECT COALESCE(SUM(cp), 0) FROM clan_war_scores WHERE week_key = ? AND clan_id = ? AND user_id = ?",
                (wk, cid, uid),
            )).fetchone()
            return self._hydrate_clan_row(
                c,
                war_cp=c["week_cp"],
                members_cnt=c["members_cnt"],
                member_row=u,
                member_cp=int(mcp_r[0] or 0) if mcp_r else 0,
            )

    async def find_clan_by_tag(self, tag: str) -> Optional[Dict[str, Any]]:
        clean = re.sub(r"[^A-Za-z0-9А-Яа-яЁё_-]", "", (tag or "").strip().strip("[]")).upper()
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM users u WHERE u.clan_id = c.id) AS members_cnt,
                       COALESCE((SELECT SUM(s.cp) FROM clan_war_scores s WHERE s.week_key = ? AND s.clan_id = c.id), 0) AS week_cp
                FROM clans c WHERE UPPER(c.tag) = ?
                """,
                (wk, clean),
            )).fetchone()
            return self._hydrate_clan_row(r, war_cp=r["week_cp"], members_cnt=r["members_cnt"]) if r else None

    async def list_clans(self, order_by: str = "war_cp", limit: int = 50) -> List[Dict[str, Any]]:
        wk = current_weekly_key()
        order_sql = {
            "war_cp": "week_cp DESC, members_cnt DESC, c.id ASC",
            "members": "members_cnt DESC, week_cp DESC, c.id ASC",
            "coins": "c.bank_coins DESC, week_cp DESC",
            "id": "c.id DESC",
        }.get(order_by, "week_cp DESC, members_cnt DESC, c.id ASC")
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                f"""
                SELECT c.*,
                       (SELECT COUNT(*) FROM users u WHERE u.clan_id = c.id) AS members_cnt,
                       COALESCE((SELECT SUM(s.cp) FROM clan_war_scores s WHERE s.week_key = ? AND s.clan_id = c.id), 0) AS week_cp
                FROM clans c
                ORDER BY {order_sql}
                LIMIT ?
                """,
                (wk, limit),
            )).fetchall()
            return [self._hydrate_clan_row(r, war_cp=r["week_cp"], members_cnt=r["members_cnt"]) for r in rows]

    async def get_clan_members(self, clan_id: int) -> List[Dict[str, Any]]:
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                """
                SELECT u.user_id, u.username, u.full_name, u.trophies,
                       u.clan_role, u.clan_role AS role,
                       u.clan_donated_coins, u.clan_donated_coins AS donated_coins,
                       u.clan_donated_gems, u.clan_donated_gems AS donated_gems,
                       u.clan_joined_at,
                       COALESCE((SELECT s.cp FROM clan_war_scores s WHERE s.week_key = ? AND s.clan_id = u.clan_id AND s.user_id = u.user_id), 0) AS week_cp
                FROM users u
                WHERE u.clan_id = ?
                ORDER BY CASE u.clan_role WHEN 'leader' THEN 0 WHEN 'officer' THEN 1 ELSE 2 END, week_cp DESC, u.trophies DESC
                """,
                (wk, clan_id),
            )).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["weekly_cp"] = int(d.get("week_cp") or 0)
                out.append(d)
            return out

    async def create_clan(
        self, uid: int, name: str, tag: str, desc: str = "", pay_currency: str = "coins"
    ) -> Tuple[bool, str, int]:
        # Обратная совместимость на случай вызова с 4 аргументами (uid, name, tag, 'coins'|'gems')
        if desc in ("coins", "gems") and pay_currency == "coins":
            pay_currency = desc
            desc = ""
        name = name.strip()[:24]
        tag = re.sub(r"[^A-Za-z0-9_-]", "", tag.strip().strip("[]")).upper()
        desc = (desc or "").strip()[:120]
        if len(name) < 3:
            return False, "Название клана должно быть от 3 до 24 символов.", 0
        if not (2 <= len(tag) <= 5):
            return False, "Тег [TAG] должен содержать от 2 до 5 латинских букв/цифр.", 0
        now = int(time.time())
        cost_col = "gems" if pay_currency == "gems" else "coins"
        cost_val = cfg_int("clan_create_gems") if cost_col == "gems" else cfg_int("clan_create_coins")

        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT clan_id, clan_leave_until, coins, gems FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u:
                return False, "Игрок не найден.", 0
            if u["clan_id"]:
                return False, "Вы уже состоите в клане!", 0
            if u["clan_leave_until"] > now:
                return False, f"⏳ КД после выхода из прошлого клана: {fmt_time_left(u['clan_leave_until'] - now)}.", 0
            if u[cost_col] < cost_val:
                ico = "💎" if cost_col == "gems" else "💰"
                return False, f"Недостаточно средств! Нужно {cost_val:,} {ico}.", 0
            ex = await (await conn.execute("SELECT 1 FROM clans WHERE LOWER(name) = LOWER(?) OR UPPER(tag) = ?", (name, tag))).fetchone()
            if ex:
                return False, "Клан с таким названием или [TAG] уже существует!", 0

            await conn.execute(f"UPDATE users SET {cost_col} = {cost_col} - ? WHERE user_id = ?", (cost_val, uid))
            cur = await conn.execute(
                "INSERT INTO clans (name, tag, description, leader_id, join_mode, bank_coins, bank_gems, upgrades_json, boosts_json, boosts_cd_json, created_at) VALUES (?, ?, ?, ?, 'open', 0, 0, '{}', '{}', '{}', ?)",
                (name, tag, desc, uid, now),
            )
            cid = int(cur.lastrowid)
            await conn.execute(
                "UPDATE users SET clan_id = ?, clan_role = 'leader', clan_joined_at = ?, clan_donated_coins = 0, clan_donated_gems = 0 WHERE user_id = ?",
                (cid, now, uid),
            )
            await conn.execute("DELETE FROM clan_requests WHERE user_id = ?", (uid,))
            await conn.commit()
            return True, f"🏰 Клан [{tag}] {name} успешно создан!", cid

    async def join_or_request_clan(self, uid: int, clan_id: int) -> Tuple[bool, str]:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT clan_id, clan_leave_until FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or u["clan_id"]:
                return False, "Вы уже состоите в клане!"
            if u["clan_leave_until"] > now:
                return False, f"⏳ После выхода из клана нужно подождать ещё {fmt_time_left(u['clan_leave_until'] - now)}."
            c = await (await conn.execute("SELECT * FROM clans WHERE id = ?", (clan_id,))).fetchone()
            if not c:
                return False, "Клан не найден."
            bon = calc_clan_bonuses(dict(c))
            cnt = (await (await conn.execute("SELECT COUNT(*) FROM users WHERE clan_id = ?", (clan_id,))).fetchone())[0]
            if cnt >= bon["max_members"]:
                return False, f"В клане нет свободных мест ({cnt}/{bon['max_members']})."
            if c["join_mode"] == "closed":
                return False, "Набор в этот клан закрыт."
            if c["join_mode"] == "request":
                await conn.execute("INSERT OR IGNORE INTO clan_requests (clan_id, user_id, created_at) VALUES (?, ?, ?)", (clan_id, uid, now))
                await conn.commit()
                return True, f"📨 Заявка в клан [{c['tag']}] {c['name']} отправлена!"

            await conn.execute(
                "UPDATE users SET clan_id = ?, clan_role = 'member', clan_joined_at = ?, clan_donated_coins = 0, clan_donated_gems = 0 WHERE user_id = ?",
                (clan_id, now, uid),
            )
            await conn.execute("DELETE FROM clan_requests WHERE user_id = ?", (uid,))
            await conn.commit()
            return True, f"✅ Вы вступили в клан [{c['tag']}] {c['name']}!"

    async def join_clan(self, uid: int, clan_id: int) -> Tuple[bool, str]:
        return await self.join_or_request_clan(uid, clan_id)

    async def list_clan_requests(self, clan_id: int) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT r.*, u.username, u.full_name, u.trophies FROM clan_requests r JOIN users u ON r.user_id = u.user_id WHERE r.clan_id = ? ORDER BY r.created_at ASC",
                (clan_id,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def process_clan_request(self, clan_id: int, target_uid: int, approve: bool) -> Tuple[bool, str]:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("DELETE FROM clan_requests WHERE clan_id = ? AND user_id = ?", (clan_id, target_uid))
            if not approve:
                await conn.commit()
                return True, "❌ Заявка отклонена."
            c = await (await conn.execute("SELECT * FROM clans WHERE id = ?", (clan_id,))).fetchone()
            u = await (await conn.execute("SELECT clan_id, clan_leave_until FROM users WHERE user_id = ?", (target_uid,))).fetchone()
            if not c or not u or u["clan_id"] or u["clan_leave_until"] > now:
                await conn.commit()
                return False, "Игрок уже в другом клане или на КД."
            bon = calc_clan_bonuses(dict(c))
            cnt = (await (await conn.execute("SELECT COUNT(*) FROM users WHERE clan_id = ?", (clan_id,))).fetchone())[0]
            if cnt >= bon["max_members"]:
                await conn.commit()
                return False, "В клане закончились места!"
            await conn.execute(
                "UPDATE users SET clan_id = ?, clan_role = 'member', clan_joined_at = ?, clan_donated_coins = 0, clan_donated_gems = 0 WHERE user_id = ?",
                (clan_id, now, target_uid),
            )
            await conn.execute("DELETE FROM clan_requests WHERE user_id = ?", (target_uid,))
            await conn.commit()
            return True, "✅ Игрок принят в клан!"

    async def handle_clan_request(self, actor_uid: int, target_uid: int, approve: bool) -> Tuple[bool, str]:
        clan = await self.get_user_clan(actor_uid)
        if not clan or clan.get("member_role") not in ("leader", "officer"):
            return False, "Нет прав!"
        return await self.process_clan_request(clan["id"], target_uid, approve)

    async def leave_clan(self, uid: int) -> Tuple[bool, str]:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or not u["clan_id"]:
                return False, "Вы не состоите в клане."
            cid = int(u["clan_id"])
            if u["clan_role"] == "leader":
                others = await (await conn.execute(
                    "SELECT user_id FROM users WHERE clan_id = ? AND user_id != ? ORDER BY CASE clan_role WHEN 'officer' THEN 0 ELSE 1 END, clan_joined_at ASC LIMIT 1",
                    (cid, uid),
                )).fetchone()
                if others:
                    new_ldr = int(others["user_id"])
                    await conn.execute("UPDATE users SET clan_role = 'leader' WHERE user_id = ?", (new_ldr,))
                    await conn.execute("UPDATE clans SET leader_id = ? WHERE id = ?", (new_ldr, cid))
                else:
                    await conn.execute("DELETE FROM clan_requests WHERE clan_id = ?", (cid,))
                    await conn.execute("DELETE FROM clans WHERE id = ?", (cid,))
            await conn.execute(
                "UPDATE users SET clan_id = 0, clan_role = 'member', clan_leave_until = ? WHERE user_id = ?",
                (now + CLAN_LEAVE_COOLDOWN, uid),
            )
            await conn.commit()
            return True, "🚪 Вы покинули клан (КД на вступление в новый: 12 ч)."

    async def kick_clan_member(self, actor_uid: int, target_uid: int) -> Tuple[bool, str]:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            a = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (actor_uid,))).fetchone()
            t = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (target_uid,))).fetchone()
            if not a or not t or not a["clan_id"] or a["clan_id"] != t["clan_id"]:
                return False, "Игрок не в вашем клане."
            if a["clan_role"] == "member" or t["clan_role"] == "leader" or (a["clan_role"] == "officer" and t["clan_role"] == "officer"):
                return False, "Недостаточно прав для исключения этого участника."
            await conn.execute(
                "UPDATE users SET clan_id = 0, clan_role = 'member', clan_leave_until = ? WHERE user_id = ?",
                (now + CLAN_LEAVE_COOLDOWN, target_uid),
            )
            await conn.commit()
            return True, "👢 Участник исключён из клана."

    async def set_clan_member_role(self, leader_uid: int, target_uid: int, new_role: str) -> Tuple[bool, str]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            ldr = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (leader_uid,))).fetchone()
            tgt = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (target_uid,))).fetchone()
            if not ldr or ldr["clan_role"] != "leader" or not tgt or tgt["clan_id"] != ldr["clan_id"] or leader_uid == target_uid:
                return False, "Действие доступно только Лидеру клана."
            cid = int(ldr["clan_id"])
            if new_role == "officer":
                ocnt = (await (await conn.execute("SELECT COUNT(*) FROM users WHERE clan_id = ? AND clan_role = 'officer'", (cid,))).fetchone())[0]
                if ocnt >= CLAN_MAX_OFFICERS and tgt["clan_role"] != "officer":
                    return False, f"Максимум {CLAN_MAX_OFFICERS} Офицера в клане!"
                await conn.execute("UPDATE users SET clan_role = 'officer' WHERE user_id = ?", (target_uid,))
                msg = "⭐️ Участник повышен до Офицера!"
            elif new_role == "member":
                await conn.execute("UPDATE users SET clan_role = 'member' WHERE user_id = ?", (target_uid,))
                msg = "👤 Офицер понижен до Участника."
            elif new_role == "leader":
                await conn.execute("UPDATE users SET clan_role = 'officer' WHERE user_id = ?", (leader_uid,))
                await conn.execute("UPDATE users SET clan_role = 'leader' WHERE user_id = ?", (target_uid,))
                await conn.execute("UPDATE clans SET leader_id = ? WHERE id = ?", (target_uid, cid))
                msg = "👑 Лидерство клана передано!"
            else:
                return False, "Неизвестная роль."
            await conn.commit()
            return True, msg

    async def update_clan_meta(self, clan_id: int, **kw: Any) -> None:
        if "open_join" in kw:
            oj = kw.pop("open_join")
            kw["join_mode"] = "open" if int(oj) else "request"
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE clans SET {cols} WHERE id = ?", [*kw.values(), clan_id])
            await conn.commit()

    async def update_clan_settings(self, clan_id: int, **kw: Any) -> None:
        await self.update_clan_meta(clan_id, **kw)

    async def disband_clan(self, clan_id: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET clan_id = 0, clan_role = 'member' WHERE clan_id = ?", (clan_id,))
            await conn.execute("DELETE FROM clan_requests WHERE clan_id = ?", (clan_id,))
            await conn.execute("DELETE FROM clans WHERE id = ?", (clan_id,))
            await conn.commit()

    async def delete_clan(self, clan_id: int) -> None:
        await self.disband_clan(clan_id)

    async def donate_to_clan(self, uid: int, currency: str, amount: int) -> Tuple[bool, str]:
        if amount <= 0:
            return False, "Сумма должна быть больше 0."
        col = "gems" if currency == "gems" else "coins"
        bcol = "bank_gems" if col == "gems" else "bank_coins"
        dcol = "clan_donated_gems" if col == "gems" else "clan_donated_coins"
        ico = "💎" if col == "gems" else "💰"
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(f"SELECT clan_id, {col} FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or not u["clan_id"]:
                return False, "Вы не состоите в клане."
            if u[col] < amount:
                return False, f"Недостаточно средств (у вас {u[col]:,} {ico})."
            await conn.execute(f"UPDATE users SET {col} = {col} - ?, {dcol} = {dcol} + ? WHERE user_id = ?", (amount, amount, uid))
            await conn.execute(f"UPDATE clans SET {bcol} = {bcol} + ? WHERE id = ?", (amount, u["clan_id"]))
            await conn.commit()
            return True, f"✅ Внесено +{amount:,} {ico} в казну клана!"

    async def upgrade_clan_building(self, uid: int, up_key: str) -> Tuple[bool, str]:
        if up_key not in CLAN_UPGRADES:
            return False, "Апгрейд не найден."
        title, _, max_lvl, _, _, _ = CLAN_UPGRADES[up_key]
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or not u["clan_id"] or u["clan_role"] not in ("leader", "officer"):
                return False, "Улучшать базу могут только Лидер и Офицеры!"
            c = await (await conn.execute("SELECT * FROM clans WHERE id = ?", (u["clan_id"],))).fetchone()
            if not c:
                return False, "Клан не найден."
            ups = parse_clan_upgrades(c["upgrades_json"])
            cur_lvl = ups[up_key]
            if cur_lvl >= max_lvl:
                return False, f"{title} уже максимального уровня ({max_lvl})!"
            need_c, need_g = calc_clan_upgrade_cost(up_key, cur_lvl)
            if c["bank_coins"] < need_c or c["bank_gems"] < need_g:
                return False, f"Не хватает в казне! Нужно {need_c:,} 💰 и {need_g:,} 💎."
            ups[up_key] = cur_lvl + 1
            await conn.execute(
                "UPDATE clans SET bank_coins = bank_coins - ?, bank_gems = bank_gems - ?, upgrades_json = ? WHERE id = ?",
                (need_c, need_g, json.dumps(ups), c["id"]),
            )
            await conn.commit()
            return True, f"🏗 {title} улучшено до Lvl.{cur_lvl + 1}!"

    async def buy_clan_upgrade(self, uid: int, up_key: str) -> Tuple[bool, str]:
        return await self.upgrade_clan_building(uid, up_key)

    async def activate_clan_boost(self, uid: int, b_key: str) -> Tuple[bool, str]:
        if b_key not in CLAN_BOOSTS:
            return False, "Буст не найден."
        title, _, need_c, need_g = CLAN_BOOSTS[b_key]
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT clan_id, clan_role FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or not u["clan_id"] or u["clan_role"] not in ("leader", "officer"):
                return False, "Запускать клан-бусты могут только Лидер и Офицеры!"
            c = await (await conn.execute("SELECT * FROM clans WHERE id = ?", (u["clan_id"],))).fetchone()
            if not c:
                return False, "Клан не найден."
            boosts = parse_clan_boosts(c["boosts_json"])
            cds = parse_clan_boosts(c["boosts_cd_json"])
            if boosts.get(b_key, 0) > now:
                return False, f"Этот буст уже активен ({fmt_time_left(boosts[b_key] - now)})!"
            if cds.get(b_key, 0) > now:
                return False, f"⏳ Буст на перезарядке ({fmt_time_left(cds[b_key] - now)})!"
            if c["bank_coins"] < need_c or c["bank_gems"] < need_g:
                return False, f"Не хватает в казне! Нужно {need_c:,} 💰 и {need_g:,} 💎."
            boosts[b_key] = now + CLAN_BOOST_DURATION
            cds[b_key] = now + CLAN_BOOST_COOLDOWN
            await conn.execute(
                "UPDATE clans SET bank_coins = bank_coins - ?, bank_gems = bank_gems - ?, boosts_json = ?, boosts_cd_json = ? WHERE id = ?",
                (need_c, need_g, json.dumps(boosts), json.dumps(cds), c["id"]),
            )
            await conn.commit()
            return True, f"⚡ Клан-буст «{title}» активирован на 1 час!"

    async def add_clan_cp(self, uid: int, base_cp: int) -> int:
        if base_cp <= 0:
            return 0
        u = await self.get_user(uid)
        if not u or not u.get("clan_id"):
            return 0
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO clan_war_scores (week_key, clan_id, user_id, cp) VALUES (?, ?, ?, ?) ON CONFLICT(week_key, clan_id, user_id) DO UPDATE SET cp = cp + excluded.cp",
                (wk, int(u["clan_id"]), uid, int(base_cp)),
            )
            await conn.commit()
        return int(base_cp)

    async def add_clan_war_cp(self, uid: int, base_cp: int) -> int:
        return await self.add_clan_cp(uid, base_cp)

    async def reset_clan_war_scores(self) -> None:
        wk = current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM clan_war_scores WHERE week_key = ?", (wk,))
            await conn.execute("DELETE FROM clan_war_claims WHERE week_key = ?", (wk,))
            await conn.commit()

    async def get_user_war_cp(self, uid: int, week_key: Optional[str] = None) -> int:
        wk = week_key or current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT COALESCE(SUM(cp), 0) FROM clan_war_scores WHERE week_key = ? AND user_id = ?", (wk, uid)
            )).fetchone()
            return int(r[0] or 0)

    async def get_user_claimed_war_milestones(self, uid: int, week_key: Optional[str] = None) -> Set[str]:
        wk = week_key or current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT milestone_key FROM clan_war_claims WHERE week_key = ? AND user_id = ?", (wk, uid)
            )).fetchall()
            return {r[0] for r in rows}

    async def get_clan_war_user_milestones(self, uid: int, week_key: Optional[str] = None) -> Set[str]:
        return await self.get_user_claimed_war_milestones(uid, week_key)

    async def claim_war_milestone(self, uid: int, m_key: str) -> Tuple[bool, str]:
        mdef = next((m for m in CLAN_WAR_MILESTONES if m[0] == m_key), None)
        if not mdef:
            return False, "Веха не найдена."
        _, req_cp, rc, rg, rtok, pkey, pqty = mdef
        wk = current_weekly_key()
        cur_cp = await self.get_user_war_cp(uid, wk)
        if cur_cp < req_cp:
            return False, f"Нужно {req_cp} CP (у вас {cur_cp} CP)."
        async with aiosqlite.connect(self.path) as conn:
            ex = await (await conn.execute(
                "SELECT 1 FROM clan_war_claims WHERE week_key = ? AND user_id = ? AND milestone_key = ?", (wk, uid, m_key)
            )).fetchone()
            if ex:
                return False, "Награда за эту веху уже получена!"
            await conn.execute("INSERT INTO clan_war_claims (week_key, user_id, milestone_key) VALUES (?, ?, ?)", (wk, uid, m_key))
            if rc:
                await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (rc, uid))
            if rg:
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (rg, uid))
            if rtok:
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens + ? WHERE user_id = ?", (rtok, uid))
            if pkey and pqty and pkey in PARASITES:
                pcol = PARASITES[pkey][1]
                await conn.execute(f"UPDATE users SET {pcol} = {pcol} + ? WHERE user_id = ?", (pqty, uid))
            await conn.commit()
        parts = []
        if rc:
            parts.append(f"+{rc:,}💰")
        if rg:
            parts.append(f"+{rg}💎")
        if rtok:
            parts.append(f"+{rtok}🧬")
        if pkey and pqty:
            parts.append(f"+{pqty}x {PARASITES[pkey][0]}")
        return True, "🎁 Забрано: " + ", ".join(parts)

    async def claim_clan_war_milestone(self, uid: int, m_key: str) -> Tuple[bool, str]:
        return await self.claim_war_milestone(uid, m_key)

    async def get_clan_war_leaderboard(self, week_key: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
        wk = week_key or current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                """
                SELECT c.id, c.name, c.tag, COALESCE(SUM(s.cp), 0) AS total_cp,
                       (SELECT COUNT(*) FROM users u WHERE u.clan_id = c.id) AS members_cnt
                FROM clan_war_scores s
                JOIN clans c ON c.id = s.clan_id
                WHERE s.week_key = ?
                GROUP BY c.id
                HAVING total_cp > 0
                ORDER BY total_cp DESC
                LIMIT ?
                """,
                (wk, limit),
            )).fetchall()
            return [dict(r) for r in rows]

    async def finalize_clan_war_week(self, week_key: str, bot: Optional[Bot] = None) -> int:
        top_clans = await self.get_clan_war_leaderboard(week_key, limit=10)
        if not top_clans:
            return 0
        rewarded = 0
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            for rank, cl in enumerate(top_clans, 1):
                spec = next((r for r in CLAN_WAR_RANK_REWARDS if rank <= r[0]), None)
                if not spec:
                    continue
                _, r_gems, r_coins, r_toks, p_key, p_qty, give_gp = spec
                members = await (await conn.execute(
                    """
                    SELECT s.user_id, s.cp
                    FROM clan_war_scores s
                    JOIN users u ON u.user_id = s.user_id
                    WHERE s.week_key = ? AND s.clan_id = ? AND u.clan_id = ? AND s.cp >= ?
                    ORDER BY s.cp DESC
                    """,
                    (week_key, cl["id"], cl["id"], CLAN_WAR_MIN_CP),
                )).fetchall()
                mvp_uid = int(members[0]["user_id"]) if (members and rank <= 5) else 0
                for m in members:
                    uid = int(m["user_id"])
                    is_mvp = uid == mvp_uid
                    tot_g = r_gems + (150 if is_mvp else 0)
                    tot_tok = r_toks + (5 if is_mvp else 0)
                    await conn.execute(
                        "UPDATE users SET coins = coins + ?, gems = gems + ?, trait_tokens = trait_tokens + ? WHERE user_id = ?",
                        (r_coins, tot_g, tot_tok, uid),
                    )
                    if p_key in PARASITES and p_qty > 0:
                        pcol = PARASITES[p_key][1]
                        await conn.execute(f"UPDATE users SET {pcol} = {pcol} + ? WHERE user_id = ?", (p_qty, uid))
                    if give_gp:
                        pk = random.choice(list(GAMEPASSES.keys()))
                        await conn.execute("INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)", (uid, pk, now))
                    rewarded += 1
            await conn.commit()
        return rewarded


    # -------------------- 🕵️‍♂️ Странствующий Торговец (10 минут, 8 лотов) --------------------

    def _hydrate_merchant_visit(self, row: Any) -> Dict[str, Any]:
        d = dict(row)
        try:
            raw_lots = json.loads(d.get("items_json") or "[]")
        except Exception:
            raw_lots = []
        for lot in raw_lots:
            if "type" not in lot and "kind" in lot:
                lot["type"] = lot["kind"]
            if "kind" not in lot and "type" in lot:
                lot["kind"] = lot["type"]
            if "currency" not in lot:
                lot["currency"] = "gems" if int(lot.get("currency_id", 0)) == -1 else "coins"
        d["items"] = raw_lots
        d["lots"] = raw_lots
        d["expires_at"] = int(d.get("ends_at") or 0)
        return d

    async def get_active_merchant(self) -> Optional[Dict[str, Any]]:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT * FROM merchant_visits WHERE active = 1 AND ends_at > ? ORDER BY id DESC LIMIT 1", (now,)
            )).fetchone()
            if not r:
                await conn.execute("UPDATE merchant_visits SET active = 0 WHERE active = 1 AND ends_at <= ?", (now,))
                await conn.commit()
                return None
            return self._hydrate_merchant_visit(r)

    async def spawn_merchant_visit(self, duration_sec: int = MERCHANT_DURATION_SEC) -> Dict[str, Any]:
        """Генерирует 10-минутный визит Торговца с 8 лотами (2 крейта -50%, паки, обмен, пасс, дорогой лимит)."""
        now = int(time.time())
        ends = now + max(60, int(duration_sec))
        disc = max(5, min(90, cfg_int("merchant_crate_discount_pct")))
        disc_mult = (100 - disc) / 100.0
        items: List[Dict[str, Any]] = []

        # 1–2. Два случайных активных крейта за монеты/гемы со скидкой 50%
        tg_cid = cfg_int("tg_crate_id")
        crates = [
            c for c in await self.list_crates(active_only=True)
            if c["cards"] and c["id"] != tg_cid and int(c.get("currency_id") or 0) in (0, -1)
        ]
        random.shuffle(crates)
        for idx, cr in enumerate(crates[:2], 1):
            sale_p = max(1, int(round(cr["price"] * disc_mult)))
            cur_id = int(cr.get("currency_id") or 0)
            items.append({
                "slot": f"crate_{idx}",
                "kind": "crate",
                "type": "crate",
                "title": cr["name"],
                "crate_id": cr["id"],
                "currency_id": cur_id,
                "currency": "gems" if cur_id == -1 else "coins",
                "discount": disc,
                "orig_price": cr["price"],
                "price": sale_p,
                "user_limit": 25,
                "global_stock": -1,
            })

        # 3. Пак 5x Токенов трейтов (-40%)
        tok_price = max(25, int(round(cfg_int("trait_roll_gems") * 5 * 0.60)))
        items.append({
            "slot": "tokens_pack", "kind": "trait_tokens", "type": "trait_tokens",
            "title": "🧬 5x Токенов трейтов (-40%)", "qty": 5, "currency": "gems",
            "price": tok_price, "user_limit": 2, "global_stock": -1,
        })

        if is_capture_enabled():
            cm = get_capture_meta()
            el_p = max(50, int(round(cfg_int("p_elite_price") * 5 * 0.50)))
            items.append({
                "slot": "elite_par", "kind": "parasite", "type": "parasite",
                "title": f"💎 5x Элит. {cm['item']} (-50%)", "p_key": "elite", "qty": 5,
                "currency": "coins", "price": el_p, "user_limit": 2, "global_stock": -1,
            })
            up_p = max(50, int(round(cfg_int("p_upgraded_price") * 10 * 0.50)))
            items.append({
                "slot": "upg_par", "kind": "parasite", "type": "parasite",
                "title": f"☣️ 10x Улучш. {cm['item']} (-50%)", "p_key": "upgraded", "qty": 10,
                "currency": "coins", "price": up_p, "user_limit": 2, "global_stock": -1,
            })
        else:
            items.append({
                "slot": "tokens_pack2", "kind": "trait_tokens", "type": "trait_tokens",
                "title": "🧬 3x Токена трейтов за монеты", "qty": 3, "currency": "coins",
                "price": 1800, "user_limit": 2, "global_stock": -1,
            })

        # 6. Обмен 2 500 💰 -> 60 💎
        items.append({
            "slot": "coin_to_gem", "kind": "gems", "type": "gems",
            "title": "💱 60 💎 Gems за монеты", "qty": 60,
            "currency": "coins", "price": 2500, "user_limit": 2, "global_stock": -1,
        })

        # 7. Скидочный Геймпасс-ваучер (-25%, шанс 35%)
        if random.random() < 0.35:
            pk = random.choice(list(GAMEPASSES.keys()))
            gp_p = max(500, int(round(get_gamepass_price(pk) * 0.75)))
            items.append({
                "slot": "gp_sale", "kind": "gamepass", "type": "gamepass",
                "title": f"🎫 {GAMEPASSES[pk][0]} (-25%)", "pass_key": pk,
                "currency": "gems", "price": gp_p, "user_limit": 1, "global_stock": -1,
            })

        # 8. Очень дорогой лимитированный юнит со строгим глобальным стоком
        lim_ids = cfg_id_list("merchant_limited_ids")
        all_cards = await self.list_cards()
        by_id = {c["id"]: c for c in all_cards}
        lim_pool = [by_id[i] for i in lim_ids if i in by_id]
        if not lim_pool and all_cards:
            lim_pool = sorted(all_cards, key=lambda c: (get_rarity(c["rarity"])["weight"], c["hp"] + c["atk"] * 4), reverse=True)[:5]
        if lim_pool:
            chosen = random.choice(lim_pool)
            r_ico = get_rarity(chosen["rarity"])["emoji"]
            items.append({
                "slot": "limited_unit", "kind": "card", "type": "card",
                "title": f"👑 {r_ico} {chosen['name']} (ЛИМИТ)", "card_id": chosen["id"],
                "currency": "gems", "price": max(100, cfg_int("merchant_limited_price_gems")),
                "user_limit": 1, "global_stock": max(1, cfg_int("merchant_limited_stock")),
            })

        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE merchant_visits SET active = 0 WHERE active = 1")
            cur = await conn.execute(
                "INSERT INTO merchant_visits (starts_at, ends_at, items_json, active) VALUES (?, ?, ?, 1)",
                (now, ends, json.dumps(items, ensure_ascii=False)),
            )
            vid = int(cur.lastrowid)
            await conn.commit()
        return {"id": vid, "starts_at": now, "ends_at": ends, "expires_at": ends, "items": items, "lots": items, "active": 1}

    async def stop_merchant(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE merchant_visits SET active = 0 WHERE active = 1")
            await conn.commit()

    async def get_merchant_user_bought(self, visit_id: int, uid: int) -> Dict[str, int]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT slot_id, qty FROM merchant_purchases WHERE visit_id = ? AND user_id = ?", (visit_id, uid)
            )).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    async def buy_merchant_lot(self, visit_id: int, uid: int, lot_idx: int, qty: int = 1) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Универсальная атомарная покупка любого лота Торговца (включая пачки скидочных крейтов)."""
        qty = max(1, int(qty))
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            v = await (await conn.execute(
                "SELECT * FROM merchant_visits WHERE id = ? AND active = 1 AND ends_at > ?", (visit_id, now)
            )).fetchone()
            if not v:
                return False, "🕵️‍♂️ Торговец уже уехал!", None
            lots = json.loads(v["items_json"] or "[]")
            if not (0 <= lot_idx < len(lots)):
                return False, "Лот не найден.", None
            lot = lots[lot_idx]
            ltype = lot.get("type") or lot.get("kind") or ""
            slot_key = str(lot_idx)

            bought_r = await (await conn.execute(
                "SELECT qty FROM merchant_purchases WHERE visit_id = ? AND user_id = ? AND slot_id = ?",
                (visit_id, uid, slot_key),
            )).fetchone()
            bought = int(bought_r["qty"]) if bought_r else 0
            ulim = int(lot.get("user_limit", 1))
            if bought + qty > ulim:
                return False, f"Лимит на этот лот: осталось {max(0, ulim - bought)} шт.!", None
            gstock = int(lot.get("global_stock", -1))
            if gstock >= 0 and gstock < qty:
                return False, "🚫 Товар уже раскуплен на всём сервере!", None

            cur_col = "gems" if lot.get("currency") == "gems" else "coins"
            ico = "💎" if cur_col == "gems" else "💰"
            total_cost = int(lot["price"]) * qty
            u = await (await conn.execute(f"SELECT {cur_col} FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or u[cur_col] < total_cost:
                return False, f"Недостаточно средств! Нужно {total_cost:,} {ico}.", None

            await conn.execute(f"UPDATE users SET {cur_col} = {cur_col} - ? WHERE user_id = ?", (total_cost, uid))
            await conn.execute(
                "INSERT INTO merchant_purchases (visit_id, user_id, slot_id, qty) VALUES (?, ?, ?, ?) ON CONFLICT(visit_id, user_id, slot_id) DO UPDATE SET qty = qty + excluded.qty",
                (visit_id, uid, slot_key, qty),
            )
            if gstock >= 0:
                lot["global_stock"] = gstock - qty
                await conn.execute("UPDATE merchant_visits SET items_json = ? WHERE id = ?", (json.dumps(lots, ensure_ascii=False), visit_id))

            if ltype == "crate":
                await conn.commit()
                return True, "✅ Крейты куплены!", {"open_crate_id": int(lot["crate_id"])}
            if ltype == "trait_tokens":
                q = int(lot["qty"]) * qty
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens + ? WHERE user_id = ?", (q, uid))
                msg = f"✅ Куплено +{q} 🧬 Токенов трейтов за {total_cost:,} {ico}!"
            elif ltype == "parasite":
                pcol = PARASITES[lot["p_key"]][1]
                q = int(lot["qty"]) * qty
                await conn.execute(f"UPDATE users SET {pcol} = {pcol} + ? WHERE user_id = ?", (q, uid))
                msg = f"✅ Куплено +{q}x {PARASITES[lot['p_key']][0]} за {total_cost:,} {ico}!"
            elif ltype == "gems":
                q = int(lot["qty"]) * qty
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (q, uid))
                msg = f"✅ Обменяно +{q} 💎 Gems за {total_cost:,} {ico}!"
            elif ltype == "gamepass":
                pk = lot["pass_key"]
                for _ in range(qty):
                    await conn.execute("INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)", (uid, pk, now))
                msg = f"✅ Куплен ваучер {GAMEPASSES[pk][0]} за {total_cost:,} {ico}!"
            elif ltype == "card":
                cid = int(lot["card_id"])
                card = await (await conn.execute("SELECT id, name, rarity FROM cards WHERE id = ?", (cid,))).fetchone()
                rar = get_rarity(card["rarity"]) if card else get_rarity("exclusive")
                serial = 0
                if rar.get("has_serial"):
                    srow = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (cid,))).fetchone()
                    serial = (srow[0] or 0) + 1
                await conn.execute(
                    "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 0, ?)",
                    (uid, cid, serial, now),
                )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, cid))
                sn_s = f" [#{serial:04d}]" if serial else ""
                msg = f"👑 Куплен лимитированный юнит {card['name'] if card else cid}{sn_s} за {total_cost:,} {ico}!"
            else:
                msg = "✅ Покупка завершена!"
            await conn.commit()
            return True, msg, None


    # -------------------- 🎫 Геймпассы (Ваучеры + Активные) --------------------

    async def get_active_passes(self, uid: int) -> Set[str]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute("SELECT pass_key FROM user_active_passes WHERE user_id = ?", (uid,))).fetchall()
            return {r[0] for r in rows}

    async def has_pass(self, uid: int, pass_key: str) -> bool:
        async with aiosqlite.connect(self.path) as conn:
            return (await (await conn.execute("SELECT 1 FROM user_active_passes WHERE user_id = ? AND pass_key = ?", (uid, pass_key))).fetchone()) is not None

    async def list_vouchers(self, uid: int, only_free: bool = False) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            where = "v.user_id = ?" + (" AND pb.id IS NULL" if only_free else "")
            rows = await (await conn.execute(
                f"SELECT v.id, v.user_id, v.pass_key, v.created_at, pb.id AS booth_id FROM gamepass_vouchers v LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id WHERE {where} ORDER BY v.id DESC",
                (uid,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def get_voucher(self, vid: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT v.id, v.user_id, v.pass_key, v.created_at, pb.id AS booth_id FROM gamepass_vouchers v LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id WHERE v.id = ?",
                (vid,),
            )).fetchone()
            return dict(r) if r else None

    async def give_voucher(self, uid: int, pass_key: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute("INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)", (uid, pass_key, int(time.time())))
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
            cur = await conn.execute("INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)", (uid, pass_key, int(time.time())))
            await conn.commit()
            return True, f"✅ Куплен ваучер {GAMEPASSES[pass_key][0]}!", cur.lastrowid

    async def activate_voucher(self, uid: int, vid: int) -> Tuple[bool, str]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            v = await (await conn.execute(
                "SELECT v.id, v.user_id, v.pass_key, pb.id AS booth_id FROM gamepass_vouchers v LEFT JOIN plaza_booths pb ON pb.item_type = 'gamepass' AND pb.voucher_id = v.id WHERE v.id = ?",
                (vid,),
            )).fetchone()
            if not v or v["user_id"] != uid:
                return False, "Ваучер не найден."
            if v["booth_id"]:
                return False, "Сначала снимите ваучер со стенда на Трейд Плазе!"
            pk = v["pass_key"]
            if pk == "premium_bp":
                cur_s = max(1, cfg_int("bp_season_num"))
                u = await (await conn.execute("SELECT bp_season, bp_premium FROM users WHERE user_id = ?", (uid,))).fetchone()
                if u and int(u["bp_season"] or 1) == cur_s and int(u["bp_premium"] or 0) == 1:
                    return False, "👑 Premium Battle Pass уже активирован в этом сезоне!"
                if not u or int(u["bp_season"] or 1) != cur_s:
                    await conn.execute(
                        "UPDATE users SET bp_season = ?, bp_xp = 0, bp_premium = 1, bp_claimed_free = '[]', bp_claimed_prem = '[]' WHERE user_id = ?",
                        (cur_s, uid),
                    )
                else:
                    await conn.execute("UPDATE users SET bp_premium = 1 WHERE user_id = ?", (uid,))
                await conn.execute("DELETE FROM gamepass_vouchers WHERE id = ?", (vid,))
                await conn.commit()
                return True, f"👑 Premium Battle Pass активирован на «{cfg_str('bp_season_name') or 'Season 1'}»!"
            if await (await conn.execute("SELECT 1 FROM user_active_passes WHERE user_id = ? AND pass_key = ?", (uid, pk))).fetchone():
                return False, "Этот геймпасс уже активирован на вашем аккаунте!"
            await conn.execute("INSERT INTO user_active_passes (user_id, pass_key, activated_at) VALUES (?, ?, ?)", (uid, pk, int(time.time())))
            await conn.execute("DELETE FROM gamepass_vouchers WHERE id = ?", (vid,))
            await conn.commit()
            return True, f"🎉 Геймпасс {GAMEPASSES.get(pk, (pk,))[0]} активирован навсегда!"

    # -------------------- 🏛 Трейд Плаза (Стенды + Доска LF/FT) --------------------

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
                       i.level, i.xp, i.is_shiny, i.is_infected, i.serial_number, i.sign_type, i.signed_by, i.trait,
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
            return [
                dict(r) for r in rows
                if (r["item_type"] == "card" and r["card_name"]) or (r["item_type"] == "gamepass" and r["pass_key"])
            ]

    async def get_plaza_booth(self, booth_id: int) -> Optional[Dict[str, Any]]:
        return next((x for x in await self.list_plaza_booths("all") if x["booth_id"] == booth_id), None)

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
                v_r = await (await conn.execute("SELECT user_id, pass_key FROM gamepass_vouchers WHERE id = ?", (lot["voucher_id"],))).fetchone()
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
                await conn.execute(f"UPDATE users SET {cur_col} = {cur_col} + ? WHERE user_id = ?", (comm, self.ctx.owner_id))
            await conn.execute("DELETE FROM plaza_booths WHERE id = ?", (booth_id,))
            await conn.commit()
            res = dict(lot)
            res.update({"item_title": item_title, "payout": payout, "cur_ico": cur_ico, "seller_pct": 100 - comm_pct})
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
                "SELECT tb.*, u.full_name, u.username FROM trade_board tb LEFT JOIN users u ON tb.user_id = u.user_id ORDER BY tb.id DESC LIMIT ?",
                (limit,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def create_trade_board_post(self, uid: int, offer_text: str, want_text: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            old = await (await conn.execute("SELECT id FROM trade_board WHERE user_id = ? ORDER BY id DESC", (uid,))).fetchall()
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
            cur = (
                await conn.execute("DELETE FROM trade_board WHERE id = ?", (post_id,))
                if is_admin
                else await conn.execute("DELETE FROM trade_board WHERE id = ? AND user_id = ?", (post_id, uid))
            )
            await conn.commit()
            return cur.rowcount > 0

    # -------------------- 🎟 Промокоды (+ Токены трейтов) --------------------

    async def list_promocodes(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT * FROM promocodes ORDER BY created_at DESC")).fetchall()]

    async def create_promocode(self, code: str, reward_type: str, reward_val: str, reward_qty: int, max_uses: int, expires_at: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO promocodes (code, reward_type, reward_val, reward_qty, max_uses, used_count, expires_at, active, created_at) VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?)",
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
            if await (await conn.execute("SELECT 1 FROM promo_uses WHERE code = ? AND user_id = ?", (pc["code"], uid))).fetchone():
                return False, "⚠️ Вы уже активировали этот промокод!"

            rtype, rval, rqty = pc["reward_type"], pc["reward_val"], max(1, int(pc["reward_qty"] or 1))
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
            elif rtype == "trait_tokens":
                amt = int(rval)
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens + ? WHERE user_id = ?", (amt, uid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>+{amt:,} 🧬 Токенов трейтов</b>!"
            elif rtype == "parasite" and rval in PARASITES:
                col = PARASITES[rval][1]
                await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (rqty, uid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>+{rqty}x {PARASITES[rval][0]}</b>!"
            elif rtype == "gamepass" and rval in GAMEPASSES:
                for _ in range(rqty):
                    await conn.execute("INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)", (uid, rval, now))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>{rqty}x ваучер {GAMEPASSES[rval][0]}</b>!"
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
                        srow = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (cid,))).fetchone()
                        serial = (srow[0] or 0) + 1
                    await conn.execute(
                        "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 0, ?)",
                        (uid, cid, serial, now),
                    )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, cid))
                msg = f"🎉 Промокод <b>{pc['code']}</b> активирован!\nПолучено: <b>{rqty}x {esc(card['name'])}</b>!"
            else:
                await conn.rollback()
                return False, "❌ Некорректный тип награды в промокоде."
            await conn.commit()
            return True, msg

    # -------------------- Автопродажа, HQ, Update Logs, Квесты, Дерево --------------------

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

    async def reload_hq_zones(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute("SELECT * FROM hq_zones ORDER BY sort_order ASC, zone_key ASC")).fetchall()
            self.ctx.hq_zones = [dict(r) for r in rows]

    async def create_hq_zone(self, title: str, enemy_side_label: str) -> str:
        base = re.sub(r"[^a-z0-9]", "", title.lower())[:10] or "map"
        zkey = f"{base}_{uuid.uuid4().hex[:4]}"
        async with aiosqlite.connect(self.path) as conn:
            mx = (await (await conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM hq_zones")).fetchone())[0]
            await conn.execute(
                "INSERT INTO hq_zones (zone_key, title, enemy_side_label, active, sort_order) VALUES (?, ?, ?, 1, ?)",
                (zkey, title[:32], (enemy_side_label or title)[:24], int(mx) + 1),
            )
            stage_defaults = [
                ("easy",   2, 0.72, 8.0,  50,  95,  2,  5,  5, 2),
                ("med",    3, 0.90, 4.5, 110, 180,  4,  8,  8, 3),
                ("hard",   3, 1.08, 2.5, 190, 290,  6, 11, 12, 4),
                ("insane", 4, 1.32, 1.2, 310, 460,  9, 15, 16, 5),
                ("crazy",  4, 1.65, 0.5, 500, 760, 12, 22, 22, 6),
            ]
            for dk, tsz, sm, ich, cmin, cmax, gmin, gmax, trw, trl in stage_defaults:
                await conn.execute(
                    "INSERT OR IGNORE INTO hq_stages (zone, diff, enemy_ids_json, team_size, stat_mult, reward_card_id, infect_chance, coins_min, coins_max, gems_min, gems_max, trophies_win, trophies_lose) VALUES (?, ?, '[]', ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)",
                    (zkey, dk, tsz, sm, ich, cmin, cmax, gmin, gmax, trw, trl),
                )
            await conn.commit()
        await self.reload_hq_zones()
        return zkey

    async def update_hq_zone(self, zone_key: str, **kw: Any) -> None:
        if not kw:
            return
        cols = ", ".join(f"{k} = ?" for k in kw)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(f"UPDATE hq_zones SET {cols} WHERE zone_key = ?", [*kw.values(), zone_key])
            await conn.commit()
        await self.reload_hq_zones()

    async def delete_hq_zone(self, zone_key: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM hq_enemies WHERE zone = ?", (zone_key,))
            await conn.execute("DELETE FROM hq_stages WHERE zone = ?", (zone_key,))
            await conn.execute("DELETE FROM hq_zones WHERE zone_key = ?", (zone_key,))
            await conn.commit()
        await self.reload_hq_zones()

    async def list_hq_enemies(self, zone: Optional[str] = None) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = (
                await (await conn.execute("SELECT * FROM hq_enemies WHERE zone = ? ORDER BY id ASC", (zone,))).fetchall()
                if zone
                else await (await conn.execute("SELECT * FROM hq_enemies ORDER BY zone ASC, id ASC")).fetchall()
            )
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
            for z, df, raw in await (await conn.execute("SELECT zone, diff, enemy_ids_json FROM hq_stages")).fetchall():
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
            stages = [self._hydrate_hq_stage(r) for r in await (await conn.execute("SELECT * FROM hq_stages WHERE zone = ?", (zone,))).fetchall()]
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

    async def list_update_logs(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute("SELECT * FROM update_logs ORDER BY id DESC")).fetchall()]

    async def add_update_log(self, version: str, title: str, body: str) -> int:
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute("INSERT INTO update_logs (version, title, body, created_at) VALUES (?, ?, ?, ?)", (version, title, body, int(time.time())))
            await conn.commit()
            return cur.lastrowid

    async def delete_update_log(self, log_id: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM update_logs WHERE id = ?", (log_id,))
            await conn.commit()

    async def add_quest_progress(self, uid: int, stat_event: str, delta: int) -> None:
        if delta <= 0:
            return
        d_key, w_key = current_daily_key(), current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            for ptype, pkey, qlist in (("daily", d_key, DAILY_QUESTS), ("weekly", w_key, WEEKLY_QUESTS)):
                for qk, ev, _, target, _, _ in qlist:
                    if ev == stat_event:
                        await conn.execute(
                            "INSERT INTO user_quests (user_id, period_type, period_key, quest_key, progress, claimed) VALUES (?, ?, ?, ?, MIN(?, ?), 0) ON CONFLICT(user_id, period_type, period_key, quest_key) DO UPDATE SET progress = MIN(?, progress + ?)",
                            (uid, ptype, pkey, qk, target, delta, target, delta),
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
        qdef = next((q for q in (DAILY_QUESTS if period_type == "daily" else WEEKLY_QUESTS) if q[0] == quest_key), None)
        if not qdef:
            return False, 0, 0
        _, _, _, target, rg, rc = qdef
        pkey = current_daily_key() if period_type == "daily" else current_weekly_key()
        async with aiosqlite.connect(self.path) as conn:
            row = await (await conn.execute(
                "SELECT progress, claimed FROM user_quests WHERE user_id = ? AND period_type = ? AND period_key = ? AND quest_key = ?",
                (uid, period_type, pkey, quest_key),
            )).fetchone()
            if not row or row[0] < target or row[1] == 1:
                return False, 0, 0
            await conn.execute("UPDATE user_quests SET claimed = 1 WHERE user_id = ? AND period_type = ? AND period_key = ? AND quest_key = ?", (uid, period_type, pkey, quest_key))
            await conn.execute("UPDATE users SET gems = gems + ?, coins = coins + ? WHERE user_id = ?", (rg, rc, uid))
            await conn.commit()
            return True, rg, rc

    async def unlock_tree_node(self, uid: int, node_key: str) -> Tuple[bool, str]:
        nd = UPGRADE_TREE_NODES.get(node_key)
        if not nd:
            return False, "Узел не найден."
        if nd["branch"] == "infect" and not is_capture_enabled():
            return False, "Эта ветка отключена в настройках бота."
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
                return False, f"Сначала откройте: {UPGRADE_TREE_NODES[nd['req']]['title']}!"
            cost = int(nd["cost"])
            if u["gems"] < cost:
                return False, f"Недостаточно гемов! Нужно {cost} 💎 (у вас {u['gems']} 💎)."
            unlocked.add(node_key)
            await conn.execute("UPDATE users SET gems = gems - ?, tree_json = ? WHERE user_id = ?", (cost, json.dumps(sorted(unlocked)), uid))
            await conn.commit()
            return True, f"✅ Открыто: {nd['title']}!"

    # -------------------- Редкости и Дочерние боты --------------------

    async def reload_rarities(self) -> None:
        self.ctx.rarities.clear()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            for r in await (await conn.execute("SELECT * FROM rarities ORDER BY weight ASC, name ASC")).fetchall():
                self.ctx.rarities[r["key"]] = dict(r)

    async def create_rarity(self, key: str, name: str, emoji: str, weight: int, infect_chance: float, has_serial: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("INSERT INTO rarities (key, name, emoji, weight, infect_chance, has_serial) VALUES (?, ?, ?, ?, ?, ?)", (key, name, emoji, weight, infect_chance, has_serial))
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

    async def create_child_bot(
        self, owner_id: int, token: str, bot_id: int, username: str, title: str, db_path: str = "", template: str = "clean"
    ) -> int:
        final_db = db_path or os.path.join(CHILD_DBS_DIR, f"bot_{bot_id}.db")
        tpl = "skibidi" if template == "skibidi" else "clean"
        async with aiosqlite.connect(self.path) as conn:
            cur = await conn.execute(
                "INSERT INTO child_bots (owner_id, token, bot_id, username, title, db_path, template, is_active, is_banned, updates_count, last_error, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, 0, '', ?)",
                (owner_id, token, bot_id, username, title, final_db, tpl, int(time.time())),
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

    # -------------------- Пользователи, Валюты, Админы, Сигнеры --------------------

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
                st_coins = max(0, int(self.ctx.settings.get("starter_coins", str(INITIAL_COINS))))
                await conn.execute(
                    "INSERT INTO users (user_id, username, full_name, coins, gems, trait_tokens, tree_json, autosell_json, created_at) VALUES (?, ?, ?, ?, 0, 0, '[]', '{}', ?)",
                    (uid, uname, fname, st_coins, now),
                )
                starter_id = int(float(self.ctx.settings.get("starter_card_id", "0") or 0))
                if starter_id > 0:
                    st_card = await (await conn.execute("SELECT id, rarity FROM cards WHERE id = ?", (starter_id,))).fetchone()
                    if st_card:
                        rar_info = self.ctx.rarities.get(st_card["rarity"], {"has_serial": 0})
                        serial = 0
                        if rar_info.get("has_serial"):
                            srow = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (starter_id,))).fetchone()
                            serial = (srow[0] or 0) + 1
                        await conn.execute(
                            "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 1, ?)",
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
            rows = await (await conn.execute("SELECT u.user_id FROM users u LEFT JOIN inventory i ON u.user_id = i.user_id WHERE i.id IS NULL")).fetchall()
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
            cur = await conn.execute("INSERT INTO currencies (name, drop_in_battles, drop_chance, drop_min, drop_max) VALUES (?, 0, 10.0, 1, 5)", (name,))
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
            return [dict(r) for r in await (await conn.execute(
                "SELECT c.id, c.name, COALESCE(uc.amount, 0) AS amount FROM currencies c LEFT JOIN user_currencies uc ON uc.currency_id = c.id AND uc.user_id = ? ORDER BY c.id ASC",
                (uid,),
            )).fetchall()]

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

    async def is_admin(self, uid: int) -> bool:
        if uid == self.ctx.owner_id:
            return True
        async with aiosqlite.connect(self.path) as conn:
            return (await (await conn.execute("SELECT 1 FROM admins WHERE user_id = ?", (uid,))).fetchone()) is not None

    async def get_admin_perms(self, uid: int) -> Dict[str, bool]:
        if uid == self.ctx.owner_id:
            return {k: (False if (k == "manage_child_bots" and self.is_child) else True) for k in ADMIN_PERMS}
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT perms_json FROM admins WHERE user_id = ?", (uid,))).fetchone()
            if not r:
                return {k: False for k in ADMIN_PERMS}
            try:
                saved = json.loads(r[0] or "{}")
            except json.JSONDecodeError:
                saved = {}
            return {k: (False if (k == "manage_child_bots" and self.is_child) else bool(saved.get(k, False))) for k in ADMIN_PERMS}

    async def has_perm(self, uid: int, perm: str) -> bool:
        return (await self.get_admin_perms(uid)).get(perm, False)

    async def get_signer_role(self, uid: int) -> Optional[str]:
        if uid == self.ctx.owner_id or await self.has_perm(uid, "sign_admin"):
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

    # -------------------- Карточки, Инвентарь (с Трейтами), Крейты --------------------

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
                    d["name"], d["faction"], d["rarity"], d["class_type"], int(d["hp"]), int(d["atk"]),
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
                (cid, self.ctx.owner_id),
            )).fetchone()
            return (r[0] or 0, r[1] or 0, r[2] or 0) if r else (0, 0, 0)

    async def get_discovered_ids(self, uid: int) -> Set[int]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT card_id FROM user_discovered WHERE user_id = ? UNION SELECT DISTINCT card_id FROM inventory WHERE user_id = ?",
                (uid, uid),
            )).fetchall()
            return {r[0] for r in rows}

    async def give_card(
        self, uid: int, card_id: int, is_shiny: int = 0, is_infected: int = 0, sign_type: str = "none", signed_by: str = "", trait: str = ""
    ) -> Tuple[int, int]:
        card = await self.get_card(card_id)
        rar_info = get_rarity(card["rarity"]) if card else get_rarity("common")
        async with aiosqlite.connect(self.path) as conn:
            serial = 0
            if rar_info.get("has_serial"):
                row = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?", (card_id, is_shiny))).fetchone()
                serial = (row[0] or 0) + 1
            cur = await conn.execute(
                "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) VALUES (?, ?, 1, 0, ?, ?, ?, ?, ?, ?, 0, ?)",
                (uid, card_id, is_shiny, is_infected, serial, sign_type, signed_by, trait, int(time.time())),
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
                       i.serial_number, i.sign_type, i.signed_by, i.trait, i.equip_slot, i.is_locked,
                       c.name, c.faction, c.rarity, c.class_type, c.hp, c.atk,
                       c.booster_dmg_mult, c.booster_hp_mult, c.description, c.photo_id,
                       (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS market_id
                FROM inventory i JOIN cards c ON i.card_id = c.id
                WHERE {where} ORDER BY {order}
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
                       i.serial_number, i.sign_type, i.signed_by, i.trait, i.equip_slot, i.is_locked,
                       c.name, c.faction, c.rarity, c.class_type, c.hp, c.atk,
                       c.booster_dmg_mult, c.booster_hp_mult, c.description, c.photo_id,
                       (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type = 'card' AND pb.inv_id = i.id LIMIT 1) AS market_id
                FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?
                """,
                (inv_id,),
            )).fetchone()
            return dict(r) if r else None

    async def set_equip_slot(self, uid: int, inv_id: int, slot: int) -> Tuple[bool, str]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if slot > 0:
                target = await (await conn.execute(
                    "SELECT i.id, i.user_id, c.class_type FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?", (inv_id,)
                )).fetchone()
                if not target or target["user_id"] != uid:
                    return False, "Карта не найдена."
                if has_class(target["class_type"], "Booster"):
                    other_eq = await (await conn.execute(
                        "SELECT c.class_type FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.user_id = ? AND i.equip_slot > 0 AND i.equip_slot != ? AND i.id != ?",
                        (uid, slot, inv_id),
                    )).fetchall()
                    if sum(1 for r in other_eq if has_class(r["class_type"], "Booster")) >= MAX_BOOSTERS_IN_DECK:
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
                "SELECT i.id, i.user_id, i.equip_slot, i.is_locked, c.name, c.rarity, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type='card' AND pb.inv_id=i.id LIMIT 1) AS market_id FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?",
                (inv_id,),
            )).fetchone()
            if not row or row["user_id"] != uid:
                return False, "Карта не найдена.", 0
            if row["is_locked"]:
                return False, "🔒 Карта защищена замком! Сначала снимите замок.", 0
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
                WHERE i.user_id = ? AND LOWER(c.rarity) = LOWER(?)
                  AND i.equip_slot = 0 AND pb.id IS NULL
                  AND i.is_shiny = 0 AND i.is_infected = 0 AND i.sign_type = 'none' AND COALESCE(i.trait, '') = '' AND COALESCE(i.is_locked, 0) = 0
                """,
                (uid, rarity_key),
            )).fetchall()
            ids = [r[0] for r in rows]
            if not ids:
                return 0, 0
            await conn.execute(f"DELETE FROM inventory WHERE id IN ({','.join('?' for _ in ids)})", ids)
            total_coins = len(ids) * price_each
            await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (total_coins, uid))
            await conn.commit()
            return len(ids), total_coins

    async def execute_trade_swap(
        self, uid_a: int, cards_a: List[int], vouchers_a: List[int], coins_a: int, gems_a: int,
        uid_b: int, cards_b: List[int], vouchers_b: List[int], coins_b: int, gems_b: int,
    ) -> Tuple[bool, str]:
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
                        "SELECT i.user_id, i.equip_slot, i.is_locked, i.card_id, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type='card' AND pb.inv_id=i.id LIMIT 1) AS bid FROM inventory i WHERE i.id = ?", (iid,)
                    )).fetchone()
                    if not r or r["user_id"] != owner_id or r["equip_slot"] > 0 or r["bid"] or r["is_locked"]:
                        return False, "Одна из карт в трейде уже недоступна (или под 🔒 замком)."
            for owner_id, v_list in ((uid_a, vouchers_a), (uid_b, vouchers_b)):
                for vid in v_list:
                    vr = await (await conn.execute(
                        "SELECT v.user_id, (SELECT pb.id FROM plaza_booths pb WHERE pb.item_type='gamepass' AND pb.voucher_id=v.id LIMIT 1) AS bid FROM gamepass_vouchers v WHERE v.id = ?", (vid,)
                    )).fetchone()
                    if not vr or vr["user_id"] != owner_id or vr["bid"]:
                        return False, "Один из ваучеров уже недоступен."
            for col, amt_a, amt_b in (("coins", coins_a, coins_b), ("gems", gems_a, gems_b)):
                if amt_a > 0:
                    await conn.execute(f"UPDATE users SET {col} = {col} - ? WHERE user_id = ?", (amt_a, uid_a))
                    await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (amt_a, uid_b))
                if amt_b > 0:
                    await conn.execute(f"UPDATE users SET {col} = {col} - ? WHERE user_id = ?", (amt_b, uid_b))
                    await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (amt_b, uid_a))
            for src_list, dst_uid in ((cards_a, uid_b), (cards_b, uid_a)):
                for iid in src_list:
                    cid = (await (await conn.execute("SELECT card_id FROM inventory WHERE id = ?", (iid,))).fetchone())[0]
                    await conn.execute("UPDATE inventory SET user_id = ?, equip_slot = 0 WHERE id = ?", (dst_uid, iid))
                    await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (dst_uid, cid))
            for src_v, dst_uid in ((vouchers_a, uid_b), (vouchers_b, uid_a)):
                for vid in src_v:
                    await conn.execute("UPDATE gamepass_vouchers SET user_id = ? WHERE id = ?", (dst_uid, vid))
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

    # -------------------- 👹 Мировой Босс + Зал Славы --------------------

    def _hydrate_wb(self, r: aiosqlite.Row) -> Dict[str, Any]:
        d = dict(r)
        for col, target in (("milestones_json", "milestones"), ("recent_hits_json", "recent_hits")):
            try:
                d[target] = json.loads(d.get(col) or "[]")
            except Exception:
                d[target] = []
        return d

    async def get_world_boss(self) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT wb.*, c.name, c.rarity, c.photo_id FROM world_boss wb JOIN cards c ON wb.card_id = c.id WHERE wb.active = 1 ORDER BY wb.id DESC LIMIT 1"
            )).fetchone()
            return self._hydrate_wb(r) if r else None

    async def spawn_world_boss(
        self, card_id: int, max_hp: int, duration_hours: int = 24, drop_chance: float = 5.0,
        top1_coins: int = 1500, top2_coins: int = 1000, top3_coins: int = 650,
        top1_gems: int = 80, top2_gems: int = 50, top3_gems: int = 30,
        last_hit_coins: int = 500, last_hit_gems: int = 25, weakness_class: str = "",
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
                    card_id, max_hp, current_hp, active, created_at, weakness_class, shield_max, shield_hp, shield_triggered,
                    combo_count, last_server_hit, milestones_json, expires_at,
                    reward_top1_coins, reward_top2_coins, reward_top3_coins,
                    reward_top1_gems, reward_top2_gems, reward_top3_gems,
                    last_hit_coins, last_hit_gems, drop_chance, status, recent_hits_json
                ) VALUES (?, ?, ?, 1, ?, ?, ?, 0, 0, 0, 0, '[]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', '[]')
                """,
                (card_id, max_hp, max_hp, now, weak, sh_max, exp, top1_coins, top2_coins, top3_coins, top1_gems, top2_gems, top3_gems, last_hit_coins, last_hit_gems, float(drop_chance)),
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
            await conn.execute("UPDATE world_boss_hits SET last_hit = 0, stun_until = 0 WHERE boss_id = ? AND user_id = ?", (bid, uid))
            await conn.commit()

    async def record_wb_hit_full(
        self, bid: int, uid: int, dmg_to_score: float, new_hp: int, new_shield_hp: int,
        shield_triggered: int, combo_count: int, milestones: List[int], recent_hits: List[str], stun_until: int,
    ) -> None:
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO world_boss_hits (boss_id, user_id, damage, last_hit, stun_until) VALUES (?, ?, ?, ?, ?) ON CONFLICT(boss_id, user_id) DO UPDATE SET damage = damage + excluded.damage, last_hit = excluded.last_hit, stun_until = excluded.stun_until",
                (bid, uid, dmg_to_score, now, stun_until),
            )
            await conn.execute(
                "UPDATE world_boss SET current_hp = ?, shield_hp = ?, shield_triggered = ?, combo_count = ?, last_server_hit = ?, milestones_json = ?, recent_hits_json = ? WHERE id = ?",
                (max(0, int(new_hp)), max(0, int(new_shield_hp)), int(shield_triggered), int(combo_count), now, json.dumps(milestones), json.dumps(recent_hits[-5:]), bid),
            )
            await conn.commit()

    async def finalize_world_boss(
        self, bid: int, status: str, top1_uid: int, top1_name: str, top1_dmg: float, last_uid: int = 0, last_name: str = ""
    ) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "UPDATE world_boss SET active = 0, status = ?, top1_uid = ?, top1_name = ?, top1_dmg = ?, last_hit_uid = ?, last_hit_name = ?, ended_at = ? WHERE id = ?",
                (status, top1_uid, top1_name, float(top1_dmg), last_uid, last_name, int(time.time()), bid),
            )
            await conn.commit()

    async def get_wb_top(self, bid: int, limit: int = 100) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(
                "SELECT h.user_id, h.damage, u.username, u.full_name, c.tag AS clan_tag FROM world_boss_hits h LEFT JOIN users u ON h.user_id = u.user_id LEFT JOIN clans c ON u.clan_id = c.id WHERE h.boss_id = ? ORDER BY h.damage DESC LIMIT ?",
                (bid, limit),
            )).fetchall()]

    async def get_wb_history(self, limit: int = 5) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(
                "SELECT wb.*, c.name, c.rarity FROM world_boss wb JOIN cards c ON wb.card_id = c.id WHERE wb.active = 0 AND wb.status IN ('defeated', 'escaped') ORDER BY wb.id DESC LIMIT ?",
                (limit,),
            )).fetchall()]

    # -------------------- Лидерборд и Статистика --------------------

    async def get_leaderboard(self, col: str, limit: int = 10) -> List[Dict[str, Any]]:
        c = col if col in {"trophies", "wins", "infections_success", "total_damage", "coins", "gems", "prestige_stars"} else "trophies"
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(
                f"SELECT u.user_id, u.username, u.full_name, u.prestige_badge, u.prestige_title, u.{c} AS val, cl.tag AS clan_tag "
                f"FROM users u LEFT JOIN clans cl ON u.clan_id = cl.id "
                f"WHERE u.is_banned = 0 ORDER BY u.{c} DESC LIMIT ?",
                (limit,),
            )).fetchall()]

    async def get_top_trophy_users(self, limit: int = 15) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(
                "SELECT user_id, username, full_name, trophies FROM users "
                "WHERE is_banned = 0 AND trophies > 0 ORDER BY trophies DESC LIMIT ?",
                (limit,),
            )).fetchall()]

    async def add_prestige_stars(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET prestige_stars = MAX(0, prestige_stars + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def add_dust(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET dust = MAX(0, dust + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def add_xp_books(self, uid: int, delta: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET xp_books = MAX(0, xp_books + ?) WHERE user_id = ?", (delta, uid))
            await conn.commit()

    async def clear_all_prestige_badges(self) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET prestige_badge = ''")
            await conn.commit()

    async def smelt_inv_item(self, uid: int, inv_id: int) -> Tuple[bool, str, int]:
        """Переплавляет 1 карту игрока в ✨ Пыль."""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            row = await (await conn.execute(
                "SELECT i.id, i.user_id, i.equip_slot, i.is_locked, i.is_shiny, i.is_infected, c.name, c.rarity, "
                "(SELECT pb.id FROM plaza_booths pb WHERE pb.item_type='card' AND pb.inv_id=i.id LIMIT 1) AS market_id "
                "FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?",
                (inv_id,),
            )).fetchone()
            if not row or row["user_id"] != uid:
                return False, "Карта не найдена.", 0
            if row["is_locked"]:
                return False, "🔒 Карта защищена замком! Сначала снимите замок.", 0
            if row["market_id"]:
                return False, "Сначала снимите карту со стенда Трейд Плазы.", 0
            if row["equip_slot"] > 0:
                return False, "Сначала снимите карту из колоды.", 0
            dust_amt = calc_card_dust(dict(row))
            await conn.execute("DELETE FROM inventory WHERE id = ? AND user_id = ?", (inv_id, uid))
            await conn.execute("UPDATE users SET dust = dust + ? WHERE user_id = ?", (dust_amt, uid))
            await conn.commit()
            return True, f"♻️ Переплавлено {row['name']} ➔ +{dust_amt} ✨ Пыли!", dust_amt

    async def bulk_smelt_by_rarity(self, uid: int, rarity_key: str) -> Tuple[int, int]:
        """Массовая переплавка дубликатов одной редкости (защищает колоду, Плазу, Shiny, Infected, Сигны и Трейты)."""
        dust_each = DUST_VALUES.get(str(rarity_key).lower(), 2)
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                """
                SELECT i.id FROM inventory i
                JOIN cards c ON i.card_id = c.id
                LEFT JOIN plaza_booths pb ON pb.item_type = 'card' AND pb.inv_id = i.id
                WHERE i.user_id = ? AND LOWER(c.rarity) = LOWER(?)
                  AND i.equip_slot = 0 AND pb.id IS NULL
                  AND i.is_shiny = 0 AND i.is_infected = 0 AND i.sign_type = 'none' AND COALESCE(i.trait, '') = '' AND COALESCE(i.is_locked, 0) = 0
                """,
                (uid, rarity_key),
            )).fetchall()
            ids = [r[0] for r in rows]
            if not ids:
                return 0, 0
            await conn.execute(f"DELETE FROM inventory WHERE id IN ({','.join('?' for _ in ids)})", ids)
            tot_dust = len(ids) * dust_each
            await conn.execute("UPDATE users SET dust = dust + ? WHERE user_id = ?", (tot_dust, uid))
            await conn.commit()
            return len(ids), tot_dust

    async def craft_with_dust(self, uid: int, recipe: str) -> Tuple[bool, str]:
        """Крафтит предметы в Кузнице Пыли за ✨ Пыль."""
        recipes = {
            "book1":   (40,  "xp_books",     1, "📘 1x Книга XP (+500 XP)"),
            "book5":   (180, "xp_books",     5, "📘 5x Книг XP (+2 500 XP)"),
            "tok1":    (120, "trait_tokens", 1, "🧬 1x Токен трейтов"),
            "tok5":    (550, "trait_tokens", 5, "🧬 5x Токенов трейтов"),
            "pelite1": (90,  "p_elite",      1, "💎 1x Элитный паразит"),
        }
        if recipe not in recipes:
            return False, "Неизвестный рецепт."
        if recipe == "pelite1" and not is_capture_enabled():
            return False, "Механика захвата отключена."
        cost, col, qty, label = recipes[recipe]
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT dust FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or u["dust"] < cost:
                return False, f"Недостаточно ✨ Пыли! Нужно {cost} ✨ (у вас {u['dust'] if u else 0} ✨)."
            await conn.execute(f"UPDATE users SET dust = dust - ?, {col} = {col} + ? WHERE user_id = ?", (cost, qty, uid))
            await conn.commit()
            return True, f"✅ Скрафчено: {label} за {cost} ✨!"

    async def use_xp_books_on_card(self, uid: int, inv_id: int, qty: int = 1) -> Tuple[bool, str]:
        """Применяет 1 или несколько 📘 Книг XP (+500 XP каждая) к выбранной карте."""
        qty = max(1, int(qty))
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT xp_books FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or u["xp_books"] < 1:
                return False, "У вас нет 📘 Книг XP! Скрафтите их в «♻️ Кузница Пыли»."
            use_n = min(qty, int(u["xp_books"]))
            it = await (await conn.execute(
                "SELECT i.id, i.user_id, i.level, i.xp, c.name FROM inventory i JOIN cards c ON i.card_id = c.id WHERE i.id = ?",
                (inv_id,),
            )).fetchone()
            if not it or it["user_id"] != uid:
                return False, "Карта не найдена."
            if int(it["level"]) >= MAX_CARD_LEVEL:
                return False, f"Карта {it['name']} уже максимального {MAX_CARD_LEVEL} уровня!"
            gained = XP_BOOK_VALUE * use_n
            nl, nx, ups = apply_card_xp(int(it["level"]), float(it["xp"]), gained)
            await conn.execute("UPDATE users SET xp_books = xp_books - ? WHERE user_id = ?", (use_n, uid))
            await conn.execute("UPDATE inventory SET level = ?, xp = ? WHERE id = ?", (nl, nx, inv_id))
            await conn.commit()
            up_s = f" ➔ Lvl.{nl} (+{ups} ур.)!" if ups > 0 else f" (Lvl.{nl}, {nx:.0f} XP)"
            return True, f"📘 Использовано {use_n}x Книг XP (+{int(gained):,} XP) на {it['name']}{up_s}"

    async def buy_or_equip_prestige(self, uid: int, kind: str, key: str) -> Tuple[bool, str]:
        """Покупка/экипировка титулов, PNG-тем, паков и сезонной карты за 🌟 Звёзды Престижа."""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(
                "SELECT prestige_stars, prestige_titles_json, ui_themes_json FROM users WHERE user_id = ?",
                (uid,),
            )).fetchone()
            if not u:
                return False, "Игрок не найден."
            stars = int(u["prestige_stars"] or 0)

            if kind == "title":
                if key == "none":
                    await conn.execute("UPDATE users SET prestige_title = '' WHERE user_id = ?", (uid,))
                    await conn.commit()
                    return True, "✅ Титул снят."
                cur_row = await (await conn.execute("SELECT prestige_title FROM users WHERE user_id = ?", (uid,))).fetchone()
                cur_eq = str((cur_row["prestige_title"] if cur_row else "") or "")
                owned = parse_json_str_list(u["prestige_titles_json"])
                if key in BP_SEASON_TITLES:
                    if key not in owned:
                        return False, "Этот сезонный титул открывается в Battle Pass!"
                    title_lbl = BP_SEASON_TITLES[key]
                    if cur_eq == title_lbl:
                        await conn.execute("UPDATE users SET prestige_title = '' WHERE user_id = ?", (uid,))
                        await conn.commit()
                        return True, f"➖ Титул «{title_lbl}» снят."
                    await conn.execute("UPDATE users SET prestige_title = ? WHERE user_id = ?", (title_lbl, uid))
                    await conn.commit()
                    swap_s = " (предыдущий снят — активен только 1 титул)" if cur_eq else ""
                    return True, f"✅ Надет титул: «{title_lbl}»{swap_s}!"
                if key not in PRESTIGE_TITLES:
                    return False, "Титул не найден."
                title_lbl, cost = PRESTIGE_TITLES[key]
                if key in owned:
                    if cur_eq == title_lbl:
                        await conn.execute("UPDATE users SET prestige_title = '' WHERE user_id = ?", (uid,))
                        await conn.commit()
                        return True, f"➖ Титул «{title_lbl}» снят."
                    await conn.execute("UPDATE users SET prestige_title = ? WHERE user_id = ?", (title_lbl, uid))
                    await conn.commit()
                    swap_s = " (предыдущий снят — активен только 1 титул)" if cur_eq else ""
                    return True, f"✅ Надет титул: «{title_lbl}»{swap_s}!"
                if stars < cost:
                    return False, f"Недостаточно 🌟! Нужно {cost} 🌟 (у вас {stars} 🌟)."
                owned.append(key)
                await conn.execute(
                    "UPDATE users SET prestige_stars = prestige_stars - ?, prestige_titles_json = ?, prestige_title = ? WHERE user_id = ?",
                    (cost, json.dumps(owned), title_lbl, uid),
                )
                await conn.commit()
                swap_s = " (предыдущий заменён — активен только 1 титул)" if cur_eq else ""
                return True, f"🎉 Куплен и надет титул «{title_lbl}» за {cost} 🌟{swap_s}!"

            if kind == "theme":
                if key not in PRESTIGE_THEMES:
                    return False, "Тема не найдена."
                th = PRESTIGE_THEMES[key]
                cost = int(th["cost"])
                owned = parse_json_str_list(u["ui_themes_json"])
                if key == "default" or key in owned:
                    await conn.execute("UPDATE users SET ui_theme = ? WHERE user_id = ?", (key, uid))
                    await conn.commit()
                    return True, f"🎨 Включена тема: {th['name']}!"
                if stars < cost:
                    return False, f"Недостаточно 🌟! Нужно {cost} 🌟 (у вас {stars} 🌟)."
                owned.append(key)
                await conn.execute(
                    "UPDATE users SET prestige_stars = prestige_stars - ?, ui_themes_json = ?, ui_theme = ? WHERE user_id = ?",
                    (cost, json.dumps(owned), key, uid),
                )
                await conn.commit()
                return True, f"🎨 Куплена и включена тема «{th['name']}» за {cost} 🌟!"

            if kind == "pack":
                packs = {
                    "tok5":  (8, "trait_tokens", 5, "🧬 5x Токенов трейтов"),
                    "book5": (5, "xp_books",     5, "📘 5x Книг XP (+2 500 XP)"),
                }
                if key not in packs:
                    return False, "Пак не найден."
                cost, col, qty, lbl = packs[key]
                if stars < cost:
                    return False, f"Недостаточно 🌟! Нужно {cost} 🌟 (у вас {stars} 🌟)."
                await conn.execute(f"UPDATE users SET prestige_stars = prestige_stars - ?, {col} = {col} + ? WHERE user_id = ?", (cost, qty, uid))
                await conn.commit()
                return True, f"🎁 Куплено: {lbl} за {cost} 🌟!"

            if kind == "card":
                cid = cfg_int("prestige_card_id")
                cost = max(1, cfg_int("prestige_card_cost"))
                if cid <= 0:
                    return False, "Сезонная карта Престижа ещё не выбрана."
                card = await (await conn.execute("SELECT id, name, rarity FROM cards WHERE id = ?", (cid,))).fetchone()
                if not card:
                    return False, "Карта не найдена."
                if stars < cost:
                    return False, f"Недостаточно 🌟! Нужно {cost} 🌟 (у вас {stars} 🌟)."
                rar_info = get_rarity(card["rarity"])
                serial = 0
                if rar_info.get("has_serial"):
                    srow = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (cid,))).fetchone()
                    serial = (srow[0] or 0) + 1
                await conn.execute("UPDATE users SET prestige_stars = prestige_stars - ? WHERE user_id = ?", (cost, uid))
                await conn.execute(
                    "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) "
                    "VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 0, ?)",
                    (uid, cid, serial, int(time.time())),
                )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, cid))
                await conn.commit()
                sn_s = f" [#{serial:04d}]" if serial else ""
                return True, f"👑 Куплена карта Престижа: {card['name']}{sn_s} за {cost} 🌟!"

            return False, "Неизвестный товар."


    # -------------------- 🎟 BATTLE PASS (ЭТАП 2 v4.5) --------------------

    async def _sync_user_bp_season(self, conn: aiosqlite.Connection, uid: int) -> Dict[str, Any]:
        cur_s = max(1, cfg_int("bp_season_num"))
        u = await (await conn.execute(
            "SELECT trophies, win_streak, bp_season, bp_xp, bp_premium, bp_claimed_free, bp_claimed_prem, bp_piggy_claimed_free, bp_piggy_claimed_prem FROM users WHERE user_id = ?",
            (uid,),
        )).fetchone()
        if not u:
            return {
                "trophies": 0, "win_streak": 0, "bp_season": cur_s, "bp_xp": 0, "bp_premium": 0,
                "bp_claimed_free": "[]", "bp_claimed_prem": "[]",
                "bp_piggy_claimed_free": 0, "bp_piggy_claimed_prem": 0,
            }
        d = dict(u)
        if int(d.get("bp_season") or 1) != cur_s:
            await conn.execute(
                "UPDATE users SET bp_season = ?, bp_xp = 0, bp_premium = 0, bp_claimed_free = '[]', bp_claimed_prem = '[]', bp_piggy_claimed_free = 0, bp_piggy_claimed_prem = 0 WHERE user_id = ?",
                (cur_s, uid),
            )
            d.update({
                "bp_season": cur_s, "bp_xp": 0, "bp_premium": 0,
                "bp_claimed_free": "[]", "bp_claimed_prem": "[]",
                "bp_piggy_claimed_free": 0, "bp_piggy_claimed_prem": 0,
            })
        return d


    async def get_bp_state(self, uid: int) -> Dict[str, Any]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            d = await self._sync_user_bp_season(conn, uid)
            await conn.commit()
        xp = int(d.get("bp_xp") or 0)
        lvl, xp_in, xp_nx = bp_calc_level(xp)
        is_prem = bool(d.get("bp_premium"))
        c_free = {int(x) for x in parse_json_str_list(d.get("bp_claimed_free")) if str(x).isdigit()}
        c_prem = {int(x) for x in parse_json_str_list(d.get("bp_claimed_prem")) if str(x).isdigit()}
        unclaimed = 0
        for lv in range(1, lvl + 1):
            if lv not in c_free:
                unclaimed += 1
            if is_prem and lv not in c_prem:
                unclaimed += 1
        piggy_xp = max(0, xp - BP_TOTAL_XP)
        piggy_total = piggy_xp // BP_PIGGY_STEP_XP
        piggy_rem = piggy_xp % BP_PIGGY_STEP_XP
        pf_cl = int(d.get("bp_piggy_claimed_free") or 0)
        pp_cl = int(d.get("bp_piggy_claimed_prem") or 0)
        piggy_avail = max(0, piggy_total - pf_cl) + (max(0, piggy_total - pp_cl) if is_prem else 0)
        return {
            "season": int(d["bp_season"]),
            "xp": xp,
            "level": lvl,
            "xp_in_lvl": xp_in,
            "xp_next": xp_nx,
            "premium": is_prem,
            "claimed_free": sorted(c_free),
            "claimed_prem": sorted(c_prem),
            "unclaimed": unclaimed,
            "piggy_xp": piggy_xp,
            "piggy_rem": piggy_rem,
            "piggy_total": piggy_total,
            "piggy_avail": piggy_avail,
        }


    async def is_bp_premium(self, uid: int) -> bool:
        return bool((await self.get_bp_state(uid))["premium"])

    async def add_bp_xp(self, uid: int, base_xp: int, apply_streak: bool = False) -> Tuple[int, int, int]:
        """Начисляет BP XP (без потолка — сверх 30 ур. капает в 🐷 Копилку!). Возвращает (получено_xp, стар_ур, нов_ур)."""
        if base_xp <= 0:
            return 0, 0, 0
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            d = await self._sync_user_bp_season(conn, uid)
            mult = 1.25 if int(d.get("trophies") or 0) < NEWBIE_BOOST_MAX_TROPHIES else 1.0
            if apply_streak:
                mult *= calc_win_streak_mult(int(d.get("win_streak") or 0))
            gained = max(1, int(round(base_xp * mult)))
            old_xp = int(d.get("bp_xp") or 0)
            new_xp = old_xp + gained
            old_lvl = bp_calc_level(old_xp)[0]
            new_lvl = bp_calc_level(new_xp)[0]
            await conn.execute("UPDATE users SET bp_xp = ? WHERE user_id = ?", (new_xp, uid))
            await conn.commit()
            return gained, old_lvl, new_lvl


    async def buy_bp_premium_direct(self, uid: int) -> Tuple[bool, str]:
        price = max(1, cfg_int("bp_premium_price"))
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            d = await self._sync_user_bp_season(conn, uid)
            if d["bp_premium"]:
                return False, "👑 Premium Battle Pass уже куплен в этом сезоне!"
            u = await (await conn.execute("SELECT gems FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or int(u["gems"]) < price:
                return False, f"Недостаточно гемов! Нужно {price:,} 💎 (у вас {u['gems'] if u else 0:,} 💎)."
            await conn.execute("UPDATE users SET gems = gems - ?, bp_premium = 1 WHERE user_id = ?", (price, uid))
            await conn.commit()
            return True, f"👑 Premium Battle Pass открыт за {price:,} 💎! Заберите награды нижней ветки!"

    async def claim_bp_rewards(self, uid: int) -> Tuple[int, List[str]]:
        """Забирает все доступные открытые награды Free и Premium Battle Pass."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            d = await self._sync_user_bp_season(conn, uid)
            lvl = bp_calc_level(int(d["bp_xp"]))[0]
            is_prem = bool(d["bp_premium"])
            c_free = {int(x) for x in parse_json_str_list(d.get("bp_claimed_free")) if str(x).isdigit()}
            c_prem = {int(x) for x in parse_json_str_list(d.get("bp_claimed_prem")) if str(x).isdigit()}

            tot = {"coins": 0, "gems": 0, "tokens": 0, "dust": 0, "xp_books": 0}
            pars: Dict[str, int] = {}
            extra_notes: List[str] = []
            claimed_cnt = 0

            async def _grant_one(kind: str, val: Any) -> None:
                if kind in tot:
                    tot[kind] += int(val)
                elif kind == "parasite":
                    pk, q_s = str(val).split(":")
                    q = int(q_s)
                    if is_capture_enabled() and pk in PARASITES:
                        pars[pk] = pars.get(pk, 0) + q
                    else:
                        tot["dust"] += 35 * q
                elif kind == "title":
                    tkey = str(val)
                    tlbl = BP_SEASON_TITLES.get(tkey, "🪲 Glitch Hunter")
                    u_r = await (await conn.execute("SELECT prestige_title, prestige_titles_json FROM users WHERE user_id = ?", (uid,))).fetchone()
                    owned_t = parse_json_str_list(u_r["prestige_titles_json"] if u_r else "[]")
                    cur_t = str((u_r["prestige_title"] if u_r else "") or "")
                    if tkey not in owned_t:
                        owned_t.append(tkey)
                    new_t = cur_t if cur_t else tlbl
                    await conn.execute(
                        "UPDATE users SET prestige_titles_json = ?, prestige_title = ? WHERE user_id = ?",
                        (json.dumps(owned_t), new_t, uid),
                    )
                    eq_hint = " (надет)" if not cur_t else " (доступен в Престиже — носится 1 титул)"
                    extra_notes.append(f"🏷 Титул: <b>{esc(tlbl)}</b>{eq_hint}")
                elif kind in ("card_free30", "card_prem30"):
                    is_p30 = kind == "card_prem30"
                    cid = cfg_int("bp_prem_card_id" if is_p30 else "bp_free_card_id")
                    card = await (await conn.execute("SELECT id, name, rarity FROM cards WHERE id = ?", (cid,))).fetchone() if cid > 0 else None
                    if not card:
                        # Автоподбор достойной карты из БД, если админ ещё не назначил вручную
                        target_rars = ("exclusive", "ethereal", "mythic") if is_p30 else ("mythic", "legendary")
                        for rk in target_rars:
                            card = await (await conn.execute("SELECT id, name, rarity FROM cards WHERE LOWER(rarity) = ? ORDER BY id DESC LIMIT 1", (rk,))).fetchone()
                            if card:
                                break
                    if card:
                        rar = get_rarity(card["rarity"])
                        serial = 0
                        if rar.get("has_serial"):
                            srow = await (await conn.execute("SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0", (card["id"],))).fetchone()
                            serial = (srow[0] or 0) + 1
                        await conn.execute(
                            "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at) "
                            "VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 0, ?)",
                            (uid, card["id"], serial, now),
                        )
                        await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, card["id"]))
                        sn_s = f" [#{serial:04d}]" if serial else ""
                        extra_notes.append(f"{rar['emoji']} Юнит: <b>{esc(card['name'])}{sn_s}</b>")
                    else:
                        fg, ft = (1500, 35) if is_p30 else (700, 18)
                        tot["gems"] += fg
                        tot["tokens"] += ft
                        extra_notes.append(f"🎁 Компенсация Lvl.30: +{fg}💎 +{ft}🧬")

            for lv in range(1, lvl + 1):
                spec = BP_REWARDS[lv]
                if lv not in c_free:
                    c_free.add(lv)
                    claimed_cnt += 1
                    await _grant_one(spec["free"][0], spec["free"][1])
                if is_prem and lv not in c_prem:
                    c_prem.add(lv)
                    claimed_cnt += 1
                    await _grant_one(spec["prem"][0], spec["prem"][1])

            if claimed_cnt == 0:
                await conn.commit()
                return 0, []

            await conn.execute(
                "UPDATE users SET coins = coins + ?, gems = gems + ?, trait_tokens = trait_tokens + ?, dust = dust + ?, xp_books = xp_books + ?, "
                "bp_claimed_free = ?, bp_claimed_prem = ? WHERE user_id = ?",
                (
                    tot["coins"], tot["gems"], tot["tokens"], tot["dust"], tot["xp_books"],
                    json.dumps(sorted(c_free)), json.dumps(sorted(c_prem)), uid,
                ),
            )
            for pk, qty in pars.items():
                pcol = PARASITES[pk][1]
                await conn.execute(f"UPDATE users SET {pcol} = {pcol} + ? WHERE user_id = ?", (qty, uid))
            await conn.commit()

        summary: List[str] = []
        if tot["coins"]:
            summary.append(f"💰 +{tot['coins']:,} Монет")
        if tot["gems"]:
            summary.append(f"💎 +{tot['gems']:,} Gems")
        if tot["tokens"]:
            summary.append(f"🧬 +{tot['tokens']} Токенов")
        if tot["dust"]:
            summary.append(f"✨ +{tot['dust']:,} Пыли")
        if tot["xp_books"]:
            summary.append(f"📘 +{tot['xp_books']} Книг XP")
        for pk, qty in pars.items():
            summary.append(f"{PARASITES[pk][0]} x{qty}")
        summary.extend(extra_notes)
        return claimed_cnt, summary


    # -------------------- 🪲 BUG EVENT: МАГАЗИН И БАГ-РЕПОРТ ДНЯ (ЭТАП 3 v4.5) --------------------

    async def get_event_shop_bought(self, uid: int, period_key: str) -> Dict[str, int]:
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT item_key, qty FROM event_shop_purchases WHERE period_key = ? AND user_id = ?",
                (period_key, uid),
            )).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    async def resolve_bug_shop_guaranteed_card(self) -> Optional[Dict[str, Any]]:
        """Возвращает гарантированного ивент-юнита (назначенного админом или редчайшего из ивент-крейта)."""
        cid = cfg_int("bug_shop_card_id")
        if cid > 0:
            c = await self.get_card(cid)
            if c:
                return c
        tg_cr_id = cfg_int("tg_crate_id")
        if tg_cr_id > 0:
            cr = await self.get_crate(tg_cr_id)
            if cr and cr.get("cards"):
                best_k = min(cr["cards"].items(), key=lambda kv: float(kv[1]))[0]
                if str(best_k).isdigit():
                    c = await self.get_card(int(best_k))
                    if c:
                        return c
        cards = sorted(await self.list_cards(), key=lambda x: (get_rarity(x["rarity"])["weight"], x["id"]), reverse=True)
        return cards[0] if cards else None

    async def buy_event_shop_item(self, uid: int, item_key: str) -> Tuple[bool, str]:
        """Покупка товара в Ивент-Магазине за ивент-валюту (с лимитами и гарантированным юнитом)."""
        ev_cur_id = cfg_int("tg_currency_id")
        cur_obj = await self.get_currency(ev_cur_id) if ev_cur_id else None
        cur_name = cur_obj["name"] if cur_obj else "💰 Монет"
        bal = await self.get_user_currency_bal(uid, ev_cur_id)

        if item_key == "unit_guar":
            card = await self.resolve_bug_shop_guaranteed_card()
            if not card:
                return False, "Гарантированный ивент-юнит ещё не настроен."
            price = max(50, cfg_int("bug_shop_card_price"))
            pkey = f"season_{cfg_int('bp_season_num')}"
            bought = (await self.get_event_shop_bought(uid, pkey)).get("unit_guar", 0)
            if bought >= 1:
                return False, "👑 Вы уже забрали гарантированного ивент-юнита в этом сезоне!"
            if bal < price:
                return False, f"Недостаточно средств! Нужно {price:,} {cur_name} (у вас {bal:,})."
            await self.add_user_currency(uid, ev_cur_id, -price)
            sh = roll_shiny()
            _, sn = await self.give_card(uid, card["id"], is_shiny=sh)
            async with aiosqlite.connect(self.path) as conn:
                await conn.execute(
                    "INSERT INTO event_shop_purchases (period_key, user_id, item_key, qty) VALUES (?, ?, 'unit_guar', 1) "
                    "ON CONFLICT(period_key, user_id, item_key) DO UPDATE SET qty = qty + 1",
                    (pkey, uid),
                )
                await conn.commit()
            sn_s = f" [#{sn:04d}]" if sn else ""
            sh_s = " ✨SHINY!" if sh else ""
            return True, f"👑 Получен гарантированный юнит: {card['name']}{sn_s}{sh_s} за {price:,} {cur_name}!"

        if item_key not in BUG_SHOP_ITEMS:
            return False, "Товар не найден."
        title, rkind, qty, price, wlim = BUG_SHOP_ITEMS[item_key]
        wk = current_weekly_key()
        bought = (await self.get_event_shop_bought(uid, wk)).get(item_key, 0)
        if bought >= wlim:
            return False, f"Лимит на этой неделе исчерпан ({bought}/{wlim})!"
        if bal < price:
            return False, f"Недостаточно средств! Нужно {price:,} {cur_name} (у вас {bal:,})."

        await self.add_user_currency(uid, ev_cur_id, -price)
        if rkind == "tokens":
            await self.add_trait_tokens(uid, qty)
        elif rkind == "gems":
            await self.add_gems(uid, qty)
        elif rkind == "bp_xp":
            await self.add_bp_xp(uid, qty)
        elif rkind == "xp_books":
            await self.add_xp_books(uid, qty)

        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO event_shop_purchases (period_key, user_id, item_key, qty) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(period_key, user_id, item_key) DO UPDATE SET qty = qty + 1",
                (wk, uid, item_key),
            )
            await conn.commit()
        return True, f"✅ Куплено: {title} за {price:,} {cur_name}!"

    async def get_bug_daily_state(self, uid: int) -> Dict[str, Any]:
        qk, ev_t, title, tgt, rew_ev, rew_bp = get_today_bug_contract()
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT progress, claimed FROM user_quests WHERE user_id = ? AND period_type = 'bug_daily' AND period_key = ? AND quest_key = ?",
                (uid, dkey, qk),
            )).fetchone()
        prog = int(r[0]) if r else 0
        claimed = bool(r[1]) if r else False
        return {
            "key": qk, "ev_type": ev_t, "title": title, "target": tgt,
            "rew_ev": rew_ev, "rew_bp": rew_bp, "progress": prog, "claimed": claimed,
        }

    async def add_bug_daily_progress(self, uid: int, ev_type: str, delta: int) -> None:
        if delta <= 0:
            return
        qk, active_ev, _, tgt, _, _ = get_today_bug_contract()
        if ev_type != active_ev:
            return
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO user_quests (user_id, period_type, period_key, quest_key, progress, claimed) "
                "VALUES (?, 'bug_daily', ?, ?, MIN(?, ?), 0) "
                "ON CONFLICT(user_id, period_type, period_key, quest_key) DO UPDATE SET progress = MIN(?, progress + ?)",
                (uid, dkey, qk, tgt, delta, tgt, delta),
            )
            await conn.commit()

    async def claim_bug_daily_contract(self, uid: int) -> Tuple[bool, str]:
        st = await self.get_bug_daily_state(uid)
        if st["claimed"]:
            return False, "Вы уже забрали награду за сегодняшний Баг-репорт!"
        if st["progress"] < st["target"]:
            return False, f"Контракт ещё не выполнен ({st['progress']}/{st['target']})."
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "UPDATE user_quests SET claimed = 1 WHERE user_id = ? AND period_type = 'bug_daily' AND period_key = ? AND quest_key = ?",
                (uid, dkey, st["key"]),
            )
            await conn.commit()
        ev_cur_id = cfg_int("tg_currency_id")
        cur_obj = await self.get_currency(ev_cur_id) if ev_cur_id else None
        cur_name = cur_obj["name"] if cur_obj else "💰 Монет"
        await self.add_user_currency(uid, ev_cur_id, st["rew_ev"])
        bp_g, _, _ = await self.add_bp_xp(uid, st["rew_bp"])
        return True, f"📜🎁 Баг-репорт сдан! Получено +{st['rew_ev']} {cur_name} и +{bp_g} 🎟 BP XP!"


    # -------------------- 💬 МУЛЬТИПЛЕЕР В ЧАТАХ (ЭТАП 4 v4.5) --------------------

    async def get_chat_daily_count(self, uid: int, kind: str) -> int:
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT cnt FROM chat_daily_limits WHERE day_key = ? AND user_id = ? AND kind = ?",
                (dkey, uid, kind),
            )).fetchone()
            return int(r[0]) if r else 0

    async def inc_chat_daily_count(self, uid: int, kind: str, delta: int = 1) -> int:
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO chat_daily_limits (day_key, user_id, kind, cnt) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(day_key, user_id, kind) DO UPDATE SET cnt = cnt + excluded.cnt",
                (dkey, uid, kind, int(delta)),
            )
            await conn.commit()
            r = await (await conn.execute(
                "SELECT cnt FROM chat_daily_limits WHERE day_key = ? AND user_id = ? AND kind = ?",
                (dkey, uid, kind),
            )).fetchone()
            return int(r[0]) if r else int(delta)

    async def has_staked_duel_pair_today(self, u1: int, u2: int) -> bool:
        dkey = current_daily_key()
        pkey = f"{min(u1, u2)}:{max(u1, u2)}"
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT 1 FROM chat_duel_stake_pairs WHERE day_key = ? AND pair_key = ?",
                (dkey, pkey),
            )).fetchone()
            return r is not None

    async def mark_staked_duel_pair_today(self, u1: int, u2: int) -> None:
        dkey = current_daily_key()
        pkey = f"{min(u1, u2)}:{max(u1, u2)}"
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT OR IGNORE INTO chat_duel_stake_pairs (day_key, pair_key) VALUES (?, ?)",
                (dkey, pkey),
            )
            await conn.commit()

    async def register_chat_player(self, chat_id: int, uid: int) -> int:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT OR IGNORE INTO chat_known_players (chat_id, user_id) VALUES (?, ?)",
                (int(chat_id), int(uid)),
            )
            await conn.commit()
            r = await (await conn.execute(
                "SELECT COUNT(*) FROM chat_known_players WHERE chat_id = ?", (int(chat_id),)
            )).fetchone()
            return int(r[0]) if r else 0

    async def count_chat_known_players(self, chat_id: int) -> int:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT COUNT(*) FROM chat_known_players WHERE chat_id = ?", (int(chat_id),)
            )).fetchone()
            return int(r[0]) if r else 0

    async def get_chat_meta(self, chat_id: int) -> Dict[str, int]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT last_drop_at, last_boss_at FROM chat_meta WHERE chat_id = ?", (int(chat_id),)
            )).fetchone()
            return {"last_drop_at": int(r["last_drop_at"]), "last_boss_at": int(r["last_boss_at"])} if r else {"last_drop_at": 0, "last_boss_at": 0}

    async def set_chat_meta(self, chat_id: int, last_drop_at: Optional[int] = None, last_boss_at: Optional[int] = None) -> None:
        cur = await self.get_chat_meta(chat_id)
        nd = cur["last_drop_at"] if last_drop_at is None else int(last_drop_at)
        nb = cur["last_boss_at"] if last_boss_at is None else int(last_boss_at)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO chat_meta (chat_id, last_drop_at, last_boss_at) VALUES (?, ?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET last_drop_at = excluded.last_drop_at, last_boss_at = excluded.last_boss_at",
                (int(chat_id), nd, nb),
            )
            await conn.commit()

    async def transfer_duel_stake(self, winner_uid: int, loser_uid: int, currency: str, amount: int) -> Tuple[bool, str]:
        if amount <= 0:
            return True, ""
        col = "gems" if currency == "gems" else "coins"
        ico = "💎" if col == "gems" else "💰"
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            w = await (await conn.execute(f"SELECT {col} FROM users WHERE user_id = ?", (winner_uid,))).fetchone()
            l = await (await conn.execute(f"SELECT {col} FROM users WHERE user_id = ?", (loser_uid,))).fetchone()
            if not w or not l or int(w[col]) < amount or int(l[col]) < amount:
                return False, f"⚠️ Ставка отменена (у одного из игроков не хватило {amount:,} {ico})."
            await conn.execute(f"UPDATE users SET {col} = {col} - ? WHERE user_id = ?", (amount, loser_uid))
            await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (amount, winner_uid))
            await conn.commit()
            return True, f"💰 Банк ставки: <b>+{amount:,} {ico}</b> переходит победителю!"


    # -------------------- 🛠 v4.6: ПРЕСЕТЫ, ЗАМОК, ИСТОРИЯ, КОПИЛКА, ВИНСТРИК, VISITS --------------------

    async def inc_setting_int(self, key: str, delta: int = 1) -> int:
        cur = int(float(self.ctx.settings.get(key, DEFAULT_SETTINGS.get(key, "0")) or 0))
        nxt = max(0, cur + int(delta))
        await self.set_setting(key, str(nxt))
        return nxt

    async def toggle_inv_lock(self, uid: int, inv_id: int) -> Tuple[bool, int]:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT is_locked FROM inventory WHERE id = ? AND user_id = ?", (inv_id, uid))).fetchone()
            if not r:
                return False, 0
            nxt = 0 if int(r[0] or 0) else 1
            await conn.execute("UPDATE inventory SET is_locked = ? WHERE id = ? AND user_id = ?", (nxt, inv_id, uid))
            await conn.commit()
            return True, nxt

    async def list_deck_presets(self, uid: int) -> Dict[int, Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT slot_num, name, inv_ids_json FROM deck_presets WHERE user_id = ? ORDER BY slot_num ASC",
                (uid,),
            )).fetchall()
            out: Dict[int, Dict[str, Any]] = {}
            for r in rows:
                try:
                    ids = [int(x) for x in json.loads(r["inv_ids_json"] or "[]")]
                except Exception:
                    ids = []
                out[int(r["slot_num"])] = {"slot_num": int(r["slot_num"]), "name": str(r["name"] or f"Пресет #{r['slot_num']}"), "inv_ids": ids}
            return out

    async def save_deck_preset(self, uid: int, slot_num: int, name: Optional[str] = None) -> Tuple[bool, str]:
        deck = await self.get_inventory(uid, only_equipped=True)
        if not deck:
            return False, "Ваша текущая колода пуста! Сначала наденьте карты."
        ids = [int(c["inv_id"]) for c in deck[:MAX_DECK_SIZE]]
        async with aiosqlite.connect(self.path) as conn:
            old = await (await conn.execute("SELECT name FROM deck_presets WHERE user_id = ? AND slot_num = ?", (uid, slot_num))).fetchone()
            final_name = (name.strip()[:24] if name else (old[0] if old and old[0] else f"Пресет #{slot_num}"))
            await conn.execute(
                "INSERT INTO deck_presets (user_id, slot_num, name, inv_ids_json) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, slot_num) DO UPDATE SET name = excluded.name, inv_ids_json = excluded.inv_ids_json",
                (uid, slot_num, final_name, json.dumps(ids)),
            )
            await conn.commit()
            return True, f"💾 Колода ({len(ids)} карт) сохранена в «{final_name}»!"

    async def rename_deck_preset(self, uid: int, slot_num: int, new_name: str) -> None:
        clean = (new_name or "").strip()[:24] or f"Пресет #{slot_num}"
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO deck_presets (user_id, slot_num, name, inv_ids_json) VALUES (?, ?, ?, '[]') "
                "ON CONFLICT(user_id, slot_num) DO UPDATE SET name = excluded.name",
                (uid, slot_num, clean),
            )
            await conn.commit()

    async def delete_deck_preset(self, uid: int, slot_num: int) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("DELETE FROM deck_presets WHERE user_id = ? AND slot_num = ?", (uid, slot_num))
            await conn.commit()

    async def load_deck_preset(self, uid: int, slot_num: int) -> Tuple[bool, str]:
        presets = await self.list_deck_presets(uid)
        pr = presets.get(slot_num)
        if not pr or not pr["inv_ids"]:
            return False, "Этот пресет пустой!"
        inv = {int(c["inv_id"]): c for c in await self.get_inventory(uid) if not c.get("market_id")}
        valid: List[Dict[str, Any]] = []
        boosters = 0
        skipped = 0
        for iid in pr["inv_ids"]:
            c = inv.get(int(iid))
            if not c:
                skipped += 1
                continue
            if has_class(c, "Booster"):
                if boosters >= MAX_BOOSTERS_IN_DECK:
                    skipped += 1
                    continue
                boosters += 1
            valid.append(c)
            if len(valid) >= MAX_DECK_SIZE:
                break
        if not valid:
            return False, "Ни одна карта из этого пресета сейчас недоступна (проданы или на Плазе)."
        await self.clear_equip(uid)
        for idx, c in enumerate(valid, 1):
            await self.set_equip_slot(uid, c["inv_id"], idx)
        note = f" (пропущено недоступных: {skipped})" if skipped else ""
        return True, f"✅ Загружен пресет «{pr['name']}» ({len(valid)} карт){note}!"

    async def log_plaza_history(self, deal_type: str, summary: str, seller_id: int = 0, buyer_id: int = 0) -> None:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO plaza_history (deal_type, summary, seller_id, buyer_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (deal_type, summary[:280], int(seller_id), int(buyer_id), int(time.time())),
            )
            await conn.execute(
                "DELETE FROM plaza_history WHERE id NOT IN (SELECT id FROM plaza_history ORDER BY id DESC LIMIT 100)"
            )
            await conn.commit()

    async def list_plaza_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            return [dict(r) for r in await (await conn.execute(
                "SELECT * FROM plaza_history ORDER BY id DESC LIMIT ?", (limit,)
            )).fetchall()]

    async def apply_win_streak(self, uid: int, won: bool) -> Tuple[int, int, int]:
        """Обновляет винстрик игрока. Возвращает (old_streak, new_streak, best_streak)."""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute("SELECT win_streak, best_win_streak FROM users WHERE user_id = ?", (uid,))).fetchone()
            old_ws = int(u["win_streak"] or 0) if u else 0
            best_ws = int(u["best_win_streak"] or 0) if u else 0
            if won:
                new_ws = old_ws + 1
                new_best = max(best_ws, new_ws)
            else:
                new_ws = 0
                new_best = best_ws
            await conn.execute(
                "UPDATE users SET win_streak = ?, best_win_streak = ? WHERE user_id = ?",
                (new_ws, new_best, uid),
            )
            await conn.commit()
            return old_ws, new_ws, new_best

    async def claim_bp_piggy(self, uid: int) -> Tuple[int, List[str]]:
        """Забирает все накопленные срабатывания бесконечной 🐷 Копилки Battle Pass."""
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            d = await self._sync_user_bp_season(conn, uid)
            xp = int(d.get("bp_xp") or 0)
            is_prem = bool(d.get("bp_premium"))
            pf_claimed = int(d.get("bp_piggy_claimed_free") or 0)
            pp_claimed = int(d.get("bp_piggy_claimed_prem") or 0)

            piggy_total = max(0, xp - BP_TOTAL_XP) // BP_PIGGY_STEP_XP
            avail_f = max(0, piggy_total - pf_claimed)
            avail_p = max(0, piggy_total - pp_claimed) if is_prem else 0
            tot_rolls = avail_f + avail_p
            if tot_rolls <= 0:
                await conn.commit()
                return 0, []

            weights = [x[1] for x in BP_PIGGY_POOL]
            tot = {"coins": 0, "gems": 0, "dust": 0, "tokens": 0, "xp_books": 0}
            jackpots = 0
            for _ in range(tot_rolls):
                picked = random.choices(BP_PIGGY_POOL, weights=weights, k=1)[0]
                rkind, val = picked[2], picked[3]
                if rkind == "jackpot":
                    tot["gems"] += 120
                    tot["tokens"] += 5
                    jackpots += 1
                else:
                    tot[rkind] += val

            await conn.execute(
                "UPDATE users SET coins = coins + ?, gems = gems + ?, dust = dust + ?, trait_tokens = trait_tokens + ?, xp_books = xp_books + ?, "
                "bp_piggy_claimed_free = ?, bp_piggy_claimed_prem = ? WHERE user_id = ?",
                (
                    tot["coins"], tot["gems"], tot["dust"], tot["tokens"], tot["xp_books"],
                    pf_claimed + avail_f, pp_claimed + avail_p, uid,
                ),
            )
            await conn.commit()

        parts: List[str] = []
        if tot["coins"]:
            parts.append(f"💰 +{tot['coins']:,} Монет")
        if tot["gems"]:
            parts.append(f"💎 +{tot['gems']:,} Gems")
        if tot["dust"]:
            parts.append(f"✨ +{tot['dust']:,} Пыли")
        if tot["tokens"]:
            parts.append(f"🧬 +{tot['tokens']} Токенов")
        if tot["xp_books"]:
            parts.append(f"📘 +{tot['xp_books']} Книг XP")
        if jackpots:
            parts.append(f"🌟 Джекпотов поймано: <b>x{jackpots}</b>!")
        return tot_rolls, parts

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
                "clans": (await (await conn.execute("SELECT COUNT(*) FROM clans")).fetchone())[0],
                "child_bots": (await (await conn.execute("SELECT COUNT(*) FROM child_bots")).fetchone())[0],
                "update_logs": (await (await conn.execute("SELECT COUNT(*) FROM update_logs")).fetchone())[0],
                "hq_enemies": (await (await conn.execute("SELECT COUNT(*) FROM hq_enemies")).fetchone())[0],
            }


MAIN_CTX.db = Database(MAIN_CTX)


def main_db() -> Database:
    """Всегда возвращает БД главного бота (для реестра дочерних ботов /linkbot)."""
    return MAIN_CTX.db


# ==============================================================================
# 3. НОВЫЙ МЕНЕДЖЕР ДОЧЕРНИХ БОТОВ (/linkbot v4.0 — ИЗОЛИРОВАННЫЙ БОТ С НУЛЯ)
# ==============================================================================

BOT_COMMANDS_LIST = [
    BotCommand(command="start", description="Главное меню / Показать кнопки"),
    BotCommand(command="updatelog", description="История обновлений"),
    BotCommand(command="promo", description="Активировать промокод"),
    BotCommand(command="plaza", description="Трейд Плаза (Стенды, LF/FT, Трейды, Геймпассы)"),
    BotCommand(command="traits", description="Трейты юнитов (крутка и список)"),
    BotCommand(command="merchant", description="Странствующий Торговец"),
    BotCommand(command="quests", description="Ежедневные и еженедельные квесты"),
    BotCommand(command="bp", description="Battle Pass (живой PNG, 30 уровней)"),
    BotCommand(command="tree", description="Дерево навыков (Upgrade Tree)"),
    BotCommand(command="trade", description="Прямой обмен с игроком"),
    BotCommand(command="duel", description="Дуэль в групповом чате (ответом на сообщение)"),
    BotCommand(command="chatboss", description="Совместный мини-босс в групповом чате"),
    BotCommand(command="stats", description="Статистика онлайна и визитов бота"),
    BotCommand(command="linkbot", description="Создать своего бота с нуля"),
]


class ChildBotManager:
    """
    Запускает дочерние боты игроков, создавая для КАЖДОГО собственную изолированную
    базу данных (`child_dbs/bot_<bot_id>.db`) и отдельный BotRuntimeContext.
    Создатель дочернего бота автоматически становится его полноправным OWNER_ID!
    """

    def __init__(self) -> None:
        self.tasks: Dict[int, asyncio.Task] = {}
        self.bots: Dict[int, Bot] = {}
        self.contexts: Dict[int, BotRuntimeContext] = {}

    def is_running(self, cb_id: int) -> bool:
        t = self.tasks.get(cb_id)
        return bool(t and not t.done())

    def resolve_child_db_path(self, cb_row: Dict[str, Any], bot_id: int) -> str:
        saved = (cb_row.get("db_path") or "").strip()
        if saved:
            return saved
        os.makedirs(CHILD_DBS_DIR, exist_ok=True)
        return os.path.join(CHILD_DBS_DIR, f"bot_{bot_id or cb_row['id']}.db")

    async def get_child_users_count(self, cb_row: Dict[str, Any]) -> int:
        p = self.resolve_child_db_path(cb_row, int(cb_row.get("bot_id") or 0))
        if not os.path.exists(p):
            return 0
        try:
            async with aiosqlite.connect(p) as conn:
                r = await (await conn.execute("SELECT COUNT(*) FROM users")).fetchone()
                return int(r[0] or 0)
        except Exception:
            return 0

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
            await bot.set_my_commands([c for c in BOT_COMMANDS_LIST if c.command != "linkbot"])
            await bot.delete_webhook(drop_pending_updates=True)

            child_db_path = self.resolve_child_db_path(cb_row, me.id)
            child_ctx = BotRuntimeContext(
                db_path=child_db_path,
                owner_id=int(cb_row["owner_id"]),
                is_child=True,
                child_db_id=cb_id,
                template=str(cb_row.get("template") or "clean"),
            )
            child_ctx.db = Database(child_ctx)
            await child_ctx.db.init()
            # Если бот новый — ставим его имя как название проекта по умолчанию
            if child_ctx.settings.get("brand_name") == DEFAULT_SETTINGS["brand_name"] and me.full_name:
                await child_ctx.db.set_setting("brand_name", me.full_name[:40])
                await child_ctx.db.set_setting("brand_placeholder", f"Меню {me.full_name[:22]}...")

            BOT_CONTEXTS[me.id] = child_ctx
            self.contexts[cb_id] = child_ctx
            await main_db().update_child_bot(
                cb_id, bot_id=me.id, username=me.username or "", title=me.full_name or "",
                db_path=child_db_path, is_active=1, last_error="",
            )
        except Exception as exc:
            await bot.session.close()
            err = str(exc)[:180]
            await main_db().update_child_bot(cb_id, is_active=0, last_error=err)
            return False, f"Ошибка запуска: {err}"

        self.bots[cb_id] = bot
        self.tasks[cb_id] = asyncio.create_task(self._poll_loop(cb_id, bot, cb_row["owner_id"], self.contexts[cb_id]))
        logger.info("🤖 Изолированный дочерний бот #%s (@%s, owner=%s) запущен!", cb_id, me.username, cb_row["owner_id"])
        return True, f"Бот @{me.username} запущен с собственной базой данных!"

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
            BOT_CONTEXTS.pop(bot.id, None)
            try:
                await bot.session.close()
            except Exception:
                pass
        self.contexts.pop(cb_id, None)
        if mark_db_inactive:
            await main_db().update_child_bot(cb_id, is_active=0)

    async def start_all_active(self) -> int:
        started = 0
        for row in await main_db().list_child_bots():
            if row["is_active"] and not row["is_banned"]:
                ok, _ = await self.start_bot(row)
                if ok:
                    started += 1
        return started

    async def stop_all(self, mark_db_inactive: bool = False) -> None:
        for cb_id in list(self.tasks.keys()):
            await self.stop_bot(cb_id, mark_db_inactive=mark_db_inactive)

    async def _safe_feed(self, bot: Bot, update: Any, ctx: BotRuntimeContext) -> None:
        tok = CURRENT_CTX.set(ctx)
        try:
            if MAIN_DP:
                await MAIN_DP.feed_update(bot, update)
        except Exception as exc:
            logger.exception("Child bot #%s update error: %s", ctx.child_db_id, exc)
        finally:
            CURRENT_CTX.reset(tok)

    async def _poll_loop(self, cb_id: int, bot: Bot, owner_id: int, ctx: BotRuntimeContext) -> None:
        offset = 0
        allowed = MAIN_DP.resolve_used_update_types() if MAIN_DP else ["message", "callback_query"]
        try:
            while True:
                try:
                    updates = await bot.get_updates(offset=offset, timeout=25, allowed_updates=allowed)
                    if updates:
                        await main_db().inc_child_bot_updates(cb_id, len(updates))
                    for upd in updates:
                        offset = upd.update_id + 1
                        asyncio.create_task(self._safe_feed(bot, upd, ctx))
                except TelegramUnauthorizedError:
                    await main_db().update_child_bot(cb_id, is_active=0, last_error="Токен отозван или недействителен")
                    if MAIN_BOT:
                        try:
                            await MAIN_BOT.send_message(owner_id, f"⚠️ Ваш бот #{cb_id} остановлен: токен недействителен.")
                        except Exception:
                            pass
                    break
                except TelegramConflictError:
                    await main_db().update_child_bot(cb_id, last_error="Конфликт polling (бот запущен где-то ещё)")
                    await asyncio.sleep(5)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    await main_db().update_child_bot(cb_id, last_error=str(exc)[:180])
                    await asyncio.sleep(3)
        except asyncio.CancelledError:
            pass
        finally:
            self.tasks.pop(cb_id, None)
            self.bots.pop(cb_id, None)
            self.contexts.pop(cb_id, None)
            BOT_CONTEXTS.pop(bot.id, None)
            try:
                await bot.session.close()
            except Exception:
                pass


child_manager = ChildBotManager()
# ==============================================================================
# 4. СТАТЫ, 28 ТРЕЙТОВ, СКРЫТОЕ УСЛОЖНЕНИЕ 5K+, БОЕВОЙ ДВИЖОК 4×4 И БРЕНДИНГ-UI
# ==============================================================================

def esc(v: Any) -> str:
    return html.escape(str(v or ""))


def fmt_user(u: Dict[str, Any], clan_tag: str = "") -> str:
    tag_s = f"[<code>{esc(clan_tag)}</code>] " if clan_tag else ""
    p_badge = f" [{esc(u['prestige_badge'])}]" if u.get("prestige_badge") else ""
    n = esc(u.get("full_name") or "Игрок")
    return (
        f"{tag_s}<b>{n}</b>{p_badge} (@{esc(u['username'])})"
        if u.get("username")
        else f"{tag_s}<b>{n}</b>{p_badge} [<code>{u.get('user_id')}</code>]"
    )



def make_bar(cur: float, mx: float, length: int = 8, fill: str = "🟩", empty: str = "⬜") -> str:
    if mx <= 0:
        return fill * length
    f = int(round(max(0.0, min(1.0, cur / mx)) * length))
    return fill * f + empty * (length - f)


def roll_shiny() -> int:
    """Шанс Shiny строго базовый — Luck, Double Lucky и Кланы НЕ влияют на Shiny."""
    chance = min(100.0, cfg_float("shiny_chance_pct"))
    return 1 if (random.random() * 100.0) < chance else 0


def card_badges(item: Dict[str, Any]) -> str:
    b = "🔒" if item.get("is_locked") else ""
    if item.get("is_shiny"):
        b += "✨"
    if item.get("is_infected"):
        b += "🦠"
    if item.get("sign_type") == "admin":
        b += "👑"
    elif item.get("sign_type") == "partner":
        b += "🤝"
    tr = get_trait(item.get("trait"))
    if tr:
        b += tr["emoji"]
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


def calc_card_stats(item: Dict[str, Any], clan_stat_mult: float = 1.0) -> Dict[str, Any]:
    """Считает статы карты с учётом уровня, Shiny, Infected, Сигны, Трейта и Оружейной клана."""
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

    tr = get_trait(item.get("trait"))
    tr_atk_mult = 1.0 + (float(tr.get("atk_pct", 0)) / 100.0) if tr else 1.0
    tr_hp_mult = 1.0 + (float(tr.get("hp_pct", 0)) / 100.0) if tr else 1.0

    hp = max(1, int(round(item["hp"] * lvl_hp_mult * sh_mult * inf_mult * sgn_mult * tr_hp_mult * clan_stat_mult)))
    atk = max(1, int(round(item["atk"] * lvl_atk_mult * sh_mult * inf_mult * sgn_mult * tr_atk_mult * clan_stat_mult)))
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
    f_name = get_factions().get(item["faction"], item["faction"])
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

    tr = get_trait(item.get("trait"))
    trait_line = f"{tr['emoji']} <b>{esc(tr['name'])}</b> — <i>{esc(tr['desc'])}</i>" if tr else "Нет <i>(можно выкрутить 🧬)</i>"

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
        "✨ <b>МОДИФИКАТОРЫ И ТРЕЙТ:</b>",
        f"• 🧬 Трейт: {trait_line}",
        f"• Мутация: <b>{sh_t}</b>" + (f" | {esc(get_capture_meta()['name'])}: <b>{inf_t}</b>" if is_capture_enabled() else ""),
        f"• Сигна: {get_sign_text(item)}",
        f"• 🌍 Exist: <b>{ex_tot}</b> (✨ Shiny: <b>{ex_sh}</b>" + (f" | {get_capture_meta()['emoji']} {esc(get_capture_meta()['status'])}: <b>{ex_inf}</b>" if is_capture_enabled() else "") + ")",
        (f"• {get_capture_meta()['emoji']} Баз. шанс ({get_capture_meta()['name']}): <b>{fmt_pct(r['infect_chance'])}%</b>" if is_capture_enabled() else ""),
    ])
    if item.get("description"):
        lines.append(f"\n📝 <i>{esc(item['description'])}</i>")
    return "\n".join(x for x in lines if x != "")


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


def calc_hidden_endgame_factors(trophies: int) -> Tuple[float, float, float, float]:
    """
    Скрытое усложнение каток на 5 000+ кубков (без случайных эффектов боя):
    возвращает (hp_mult, atk_mult, extra_shiny_chance, smart_focus_pct).
    До порога возвращает (1.0, 1.0, 0.0, 0.0).
    """
    thr = max(1000, cfg_int("endgame_threshold"))
    if trophies < thr:
        return 1.0, 1.0, 0.0, 0.0
    steps = max(0.0, (trophies - thr) / 1500.0)
    hp_pct = cfg_float("endgame_hp_base_pct") + steps * cfg_float("endgame_step_pct")
    atk_pct = cfg_float("endgame_atk_base_pct") + steps * cfg_float("endgame_step_pct")
    extra_shiny = min(0.18, 0.06 + steps * 0.03)
    smart_focus = min(90.0, cfg_float("endgame_smart_focus_pct"))
    return (1.0 + hp_pct / 100.0), (1.0 + atk_pct / 100.0), extra_shiny, smart_focus


def _make_enemy_unit(
    chosen: Dict[str, Any],
    hp_scale: float,
    atk_scale: float,
    enemy_shiny_ch: float = 0.0,
    card_id_override: Optional[int] = None,
) -> Dict[str, Any]:
    is_sh = 1 if (enemy_shiny_ch > 0 and random.random() < enemy_shiny_ch) else 0
    sh_m = (1.0 + cfg_float("shiny_bonus_pct") / 100.0) if is_sh else 1.0
    hp = max(30, int(round(chosen["hp"] * hp_scale * sh_m)))
    atk = max(8, int(round(chosen["atk"] * atk_scale * sh_m)))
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
        "trait": "",
        "burn": 0,
        "heal_eff": 1.0,
        "inv_id": 0,
        "equip_slot": 0,
        "infect_mark": False,
        "is_converted": False,
        "revived": False,
    }


async def generate_enemy_team(rank_idx: int, diff_key: str, player_trophies: int = 0) -> List[Dict[str, Any]]:
    """Генерирует отряд врагов для Арены со скрытым усложнением на 5 000+ 🏆."""
    _, d_mult_key, _, _, _ = DIFFICULTIES[diff_key]
    d_mult = cfg_float(d_mult_key)
    rank_exp = cfg_float("ai_rank_exp")
    r_diff_mult = SKIBIDI_RANKS[rank_idx][2]
    eg_hp, eg_atk, eg_shiny, _ = calc_hidden_endgame_factors(player_trophies)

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

    # На 5k+ кубков немного сдвигаем вес к старшим тирам врагов
    if player_trophies >= cfg_int("endgame_threshold"):
        boosted_dist: Dict[int, float] = {}
        for t, w in raw_dist.items():
            nt = min(6, t + 1) if t < 6 else 6
            boosted_dist[t] = boosted_dist.get(t, 0.0) + w * 0.65
            boosted_dist[nt] = boosted_dist.get(nt, 0.0) + w * 0.35
        raw_dist = boosted_dist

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

    base_scale = max(0.55, (r_diff_mult ** rank_exp) * d_mult)
    hp_scale = base_scale * eg_hp
    atk_scale = base_scale * eg_atk
    league = min(6, max(0, rank_idx // 4))
    enemy_shiny_ch = (0.0 if (diff_key == "easy" and league < 3) else min(0.08, 0.01 * d_mult)) + eg_shiny
    team_size = _enemy_team_size(rank_idx)

    team: List[Dict[str, Any]] = []
    used: Set[int] = set()
    for _ in range(team_size):
        pick_idx = random.choices(allowed_indices, weights=allowed_weights, k=1)[0]
        tier_cards = by_rar.get(rar_keys[pick_idx]) or all_ai
        fresh = [c for c in tier_cards if c["id"] not in used]
        chosen = dict(random.choice(fresh if fresh else tier_cards))
        used.add(chosen["id"])
        team.append(_make_enemy_unit(chosen, hp_scale, atk_scale, enemy_shiny_ch))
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
        team.append(_make_enemy_unit(chosen, stat_scale, stat_scale, 0.0))
    return team


async def generate_hq_enemy_team(stage: Dict[str, Any], player_trophies: int = 0) -> List[Dict[str, Any]]:
    zone = stage["zone"]
    all_hq = await db.list_hq_enemies(zone=zone)
    if not all_hq:
        return []
    by_id = {e["id"]: e for e in all_hq}
    pool = [by_id[eid] for eid in stage.get("enemy_ids", []) if eid in by_id]
    if not pool:
        pool = all_hq

    eg_hp, eg_atk, _, _ = calc_hidden_endgame_factors(player_trophies)
    # В HQ мягкий 50% эффект от скрытого скейлинга 5k+, чтобы Crazy оставался вызовом
    hq_hp_m = 1.0 + (eg_hp - 1.0) * 0.5
    hq_atk_m = 1.0 + (eg_atk - 1.0) * 0.5

    team_size = max(1, min(MAX_DECK_SIZE, int(stage.get("team_size", 3))))
    stat_scale = max(0.30, float(stage.get("stat_mult", 1.0)))
    team: List[Dict[str, Any]] = []
    used: Set[int] = set()
    for _ in range(team_size):
        fresh = [e for e in pool if e["id"] not in used]
        chosen = dict(random.choice(fresh if fresh else pool))
        used.add(chosen["id"])
        team.append(_make_enemy_unit(chosen, stat_scale * hq_hp_m, stat_scale * hq_atk_m, 0.0, card_id_override=0))
    return team


def build_player_unit(item: Dict[str, Any], hp_mult: float = 1.0, clan_stat_mult: float = 1.0) -> Dict[str, Any]:
    st = calc_card_stats(item, clan_stat_mult=clan_stat_mult)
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
        "trait": item.get("trait") or "",
        "burn": 0,
        "heal_eff": 1.0,
        "infect_mark": False,
        "is_converted": False,
        "revived": False,
    }


def apply_boosters_team(team: List[Dict[str, Any]], label: str, logs: List[str]) -> None:
    """Применяет до 2 Бустеров + ТОЛЬКО 1 сильнейшую ауру трейта (Sovereign / Celestial / Commander)."""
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

    # Анти-стак аур v4.0.2: работает только 1 сильнейшая аура ATK/HP в команде
    best_aura_u = None
    best_aura_pct = 0.0
    for u in team:
        tr = get_trait(u.get("trait"))
        if tr and float(tr.get("aura_pct", 0)) > best_aura_pct:
            best_aura_pct = float(tr["aura_pct"])
            best_aura_u = (u, tr)
    if best_aura_u and best_aura_pct > 0:
        au, atr = best_aura_u
        am = 1.0 + best_aura_pct / 100.0
        for ally in team:
            ally["hp"] = int(ally["hp"] * am)
            ally["max_hp"] = ally["hp"]
            if parse_card_classes(ally["class_type"]) != ["Booster"]:
                ally["atk"] = int(ally["atk"] * am)
        logs.append(f"{atr['emoji']} {esc(label)}: <b>{esc(au['name'])}</b> [{atr['name']}] усиливает команду (+{int(best_aura_pct)}%)!")



def fmt_combat_unit(idx: int, u: Dict[str, Any], slot1_actions: int = 1) -> str:
    if u["hp"] <= 0:
        return f"{idx}. 💀 <s>{esc(u['name'])}</s>"
    r_ico = get_rarity(u["rarity"])["emoji"]
    classes = parse_card_classes(u["class_type"])
    c_ico = format_classes_icons(classes)
    tr = get_trait(u.get("trait"))
    b = ("🔄" if u.get("is_converted") else "") + ("✨" if u.get("is_shiny") else "") + ("🦠" if u.get("is_infected") else "") + (tr["emoji"] if tr else "")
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
    enemy_side_label: str = "",
    slot1_actions: int = 1,
) -> str:
    p_side, def_e_side = get_battle_sides()
    e_lbl = enemy_side_label or def_e_side
    cm = get_capture_meta()
    p_txt = "\n".join(fmt_combat_unit(i, u, slot1_actions) for i, u in enumerate(t1, 1))
    e_txt = "\n".join(fmt_combat_unit(i, u, 1) for i, u in enumerate(t2, 1))
    ev = "\n".join(f"• {l}" for l in logs[-4:]) if logs else "• <i>Бой начинается...</i>"
    inf_tag = f" | {cm['emoji']} {cm['status']}: <b>{inf_cnt}</b>" if inf_cnt else ""
    return (
        f"{title} | <b>Раунд {rnd}</b>{inf_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔵 <b>{esc(p_name)} ({esc(p_side)}):</b>\n{p_txt}\n\n"
        f"🔴 <b>{esc(e_name)} ({esc(e_lbl)} — {len(t2)}):</b>\n{e_txt}\n"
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
    smart_focus_pct: float = 0.0,
    battle_flags: Optional[Dict[str, Any]] = None,
) -> None:
    """Выполняет ход команды: все классы, 38 Трейтов (вкл. Singularity & Sovereign), анти-стак Guardian и 12 модов v4.0.2."""
    bf = battle_flags or {}
    cap_enabled = allow_infect and is_capture_enabled()
    dodge_base = cfg_float("movable_dodge_pct")
    reanim_ch = cfg_float("infect_reanim_pct")
    mark_bonus = cfg_float("infect_mark_bonus")

    # Анти-стак Guardian: берём только 1 сильнейшую ауру снижения урона у защищающейся команды
    def_team_red = max(
        (float((get_trait(u.get("trait")) or {}).get("team_dmg_red", 0)) for u in def_team if u["hp"] > 0),
        default=0.0,
    )
    if (not is_player) and bf.get("player_armor"):
        def_team_red += 20.0
    def_team_red = min(50.0, def_team_red)

    def try_phoenix_revive(unit: Dict[str, Any]) -> bool:
        tr = get_trait(unit.get("trait"))
        if tr and tr.get("revive_pct") and not unit.get("revived"):
            unit["revived"] = True
            unit["hp"] = max(15, int(unit["max_hp"] * float(tr["revive_pct"]) / 100.0))
            unit["burn"] = 0
            if tr.get("revive_atk_pct"):
                unit["atk"] = int(round(unit["atk"] * (1.0 + float(tr["revive_atk_pct"]) / 100.0)))
            logs.append(f"{tr['emoji']}🔥 <b>{esc(unit['name'])}</b> [{tr['name']}] возрождается (❤️{unit['hp']})!")
            return True
        return False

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
                "inv_id": 0, "card_id": dead_enemy["card_id"], "equip_slot": 0,
                "name": dead_enemy["name"], "rarity": dead_enemy["rarity"],
                "class_type": dead_enemy["class_type"], "hp": c_hp, "max_hp": c_hp,
                "atk": c_atk, "b_dmg": dead_enemy.get("b_dmg", 1.15), "b_hp": dead_enemy.get("b_hp", 1.15),
                "is_shiny": 0, "is_infected": 1, "sign_type": "none", "trait": "",
                "burn": 0, "heal_eff": 1.0, "infect_mark": False, "is_converted": True, "revived": True,
            })
            logs.append(f"🦠🔄 <b>{esc(dead_enemy['name'])}</b> переманен в бой (❤️{c_hp})!")

    # Регенерация (Regenerator), Огненная арена (игрок 10% / враг 2%) и тики горения
    heal_curse_mult = 0.25 if (is_player and bf.get("curse_heal")) else 1.0
    for u in atk_team:
        if u["hp"] <= 0:
            continue
        utr = get_trait(u.get("trait"))
        if utr and utr.get("regen_pct") and u["hp"] < u["max_hp"]:
            rg = max(1, int(u["max_hp"] * float(utr["regen_pct"]) / 100.0 * heal_curse_mult))
            u["hp"] = min(u["max_hp"], u["hp"] + rg)
        if bf.get("fire_arena"):
            fa_pct = 0.10 if is_player else 0.02
            fa_d = max(5, int(u["max_hp"] * fa_pct))
            u["hp"] = max(0, u["hp"] - fa_d)
            if u["hp"] <= 0 and not try_phoenix_revive(u):
                logs.append(f"🔥 <b>{esc(u['name'])}</b> сгорел на арене (-{fa_d}) ☠️")
                if not is_player and cap_enabled and not u.get("is_converted"):
                    extra_b = mark_bonus if u.get("infect_mark") else 0.0
                    _try_infect_enemy(u, infected_drops, infect_bonus_pct + extra_b, infect_mult, logs)
                continue
        if u["burn"] > 0:
            bd = u["burn"]
            u["hp"] = max(0, u["hp"] - bd)
            u["burn"] = 0
            if u["hp"] <= 0 and not try_phoenix_revive(u):
                logs.append(f"🔥 <b>{esc(u['name'])}</b> сгорел (-{bd}) ☠️")
                if not is_player and cap_enabled and not u.get("is_converted"):
                    extra_b = mark_bonus if u.get("infect_mark") else 0.0
                    _try_infect_enemy(u, infected_drops, infect_bonus_pct + extra_b, infect_mult, logs)

    atk_alive = [u for u in atk_team if u["hp"] > 0]
    def_alive = [u for u in def_team if u["hp"] > 0]
    if not atk_alive or not def_alive:
        return

    actor = random.choice(atk_alive)
    actor_tr = get_trait(actor.get("trait")) or {}
    actions_cnt = slot1_actions if (is_player and actor.get("equip_slot") == 1 and slot1_actions > 1) else 1
    if actor_tr.get("extra_hit") and (random.random() * 100.0) < float(actor_tr["extra_hit"]):
        actions_cnt += 1

    for act_i in range(actions_cnt):
        def_alive = [u for u in def_team if u["hp"] > 0]
        atk_alive = [u for u in atk_team if u["hp"] > 0]
        if not def_alive or actor["hp"] <= 0:
            break

        classes = parse_card_classes(actor["class_type"])
        eff_crit_ch = crit_chance + (float(actor_tr.get("crit_ch", 0)) / 100.0)
        eff_crit_mult = float(bf.get("enemy_crit_mult", 1.5)) if (not is_player and bf.get("enemy_crit_mult")) else max(1.5, float(actor_tr.get("crit_mult", 1.5)))
        is_crit = eff_crit_ch > 0 and random.random() < eff_crit_ch

        berserk_m = 1.0
        if actor_tr.get("berserk_pct") and actor["max_hp"] > 0:
            lost_ratio = max(0.0, 1.0 - (actor["hp"] / actor["max_hp"]))
            berserk_m = 1.0 + (float(actor_tr["berserk_pct"]) / 100.0) * lost_ratio

        # Стеклянная пушка v4.0.2: враги бьют x2.1, игрок x1.1
        gc_mult = (1.1 if is_player else 2.1) if bf.get("glass_cannon") else 1.0
        base_dmg = max(1, int(actor["atk"] * berserk_m * gc_mult * (eff_crit_mult if is_crit else 1.0)))
        crit_tag = " 💥CRIT!" if is_crit else ""
        multi_tag = f" ⚡[{act_i + 1}/{actions_cnt}]" if actions_cnt > 1 else ""

        def record_dmg(dealt: int) -> None:
            if is_player and actor.get("inv_id"):
                dmg_tracker[actor["inv_id"]] = dmg_tracker.get(actor["inv_id"], 0.0) + dealt

        def pick_primary_target(pool: List[Dict[str, Any]]) -> Dict[str, Any]:
            if "Movable" in classes:
                return min(pool, key=lambda x: x["hp"])
            if (not is_player) and smart_focus_pct > 0 and (random.random() * 100.0) < smart_focus_pct:
                healers = [x for x in pool if has_class(x, "Medic") or has_class(x, "Healer")]
                if healers:
                    return min(healers, key=lambda x: x["hp"])
                return min(pool, key=lambda x: x["hp"])
            return random.choice(pool)

        def hit_target(target: Dict[str, Any], amount: int, apply_burn: bool = False) -> Tuple[bool, bool]:
            tgt_tr = get_trait(target.get("trait")) or {}
            tot_dodge = (dodge_base if has_class(target, "Movable") else 0.0) + float(tgt_tr.get("dodge_pct", 0))
            if actor_tr.get("dodge_ignore"):
                tot_dodge *= max(0.0, 1.0 - float(actor_tr["dodge_ignore"]) / 100.0)
            if tot_dodge > 0 and (random.random() * 100.0) < min(75.0, tot_dodge):
                return False, True

            dmg_calc = float(amount)
            if actor_tr.get("exec_pct") and target["max_hp"] > 0 and (target["hp"] / target["max_hp"]) < 0.40:
                dmg_calc *= 1.0 + float(actor_tr["exec_pct"]) / 100.0
            if actor_tr.get("boss_pct") and get_rarity(target["rarity"])["weight"] >= 6:
                dmg_calc *= 1.0 + float(actor_tr["boss_pct"]) / 100.0
            total_red = (float(tgt_tr.get("dmg_red", 0)) if not actor_tr.get("pierce") else 0.0) + def_team_red
            if total_red > 0:
                dmg_calc *= max(0.35, 1.0 - min(60.0, total_red) / 100.0)

            real = min(target["hp"], max(1, int(round(dmg_calc))))
            target["hp"] = max(0, target["hp"] - real)
            record_dmg(real)

            if target["hp"] > 0 and actor_tr.get("reap_pct") and target["max_hp"] > 0:
                if (target["hp"] / target["max_hp"]) * 100.0 < float(actor_tr["reap_pct"]):
                    extra_exec = target["hp"]
                    target["hp"] = 0
                    record_dmg(extra_exec)
                    logs.append(f"🔴💀 <b>{esc(actor['name'])}</b> [Reaper] казнит {esc(target['name'])}!")

            # Вампиризм (у игрока режется Проклятием -75%; у врагов мод 40% вампиризм!)
            ls_pct = float(actor_tr.get("lifesteal", 0)) + (40.0 if ((not is_player) and bf.get("enemy_vamp")) else 0.0) + (float(bf.get("enemy_vamp_pct", 0.0)) if (not is_player) else 0.0)
            if ls_pct > 0 and actor["hp"] > 0:
                ls_mult = 0.25 if (is_player and bf.get("curse_heal")) else 1.0
                vh = max(1, int(real * (ls_pct / 100.0) * ls_mult))
                actor["hp"] = min(actor["max_hp"], actor["hp"] + vh)

            if tgt_tr.get("thorns_pct") and actor["hp"] > 0:
                refl = max(1, int(real * float(tgt_tr["thorns_pct"]) / 100.0))
                actor["hp"] = max(0, actor["hp"] - refl)
                if actor["hp"] <= 0:
                    try_phoenix_revive(actor)

            should_burn = apply_burn or (bool(actor_tr.get("burn_ch")) and (random.random() * 100.0) < float(actor_tr["burn_ch"]))
            if should_burn and target["hp"] > 0:
                target["burn"] += max(5, int(real * 0.45))

            if "Infect" in classes or (actor_tr.get("plague_mark_ch") and (random.random() * 100.0) < float(actor_tr["plague_mark_ch"])):
                target["infect_mark"] = True

            if target["hp"] <= 0:
                if try_phoenix_revive(target):
                    return False, False
                if actor_tr.get("kill_atk_pct") and actor["hp"] > 0:
                    actor["atk"] = int(round(actor["atk"] * (1.0 + float(actor_tr["kill_atk_pct"]) / 100.0)))
                if actor_tr.get("kill_heal_pct") and actor["hp"] > 0:
                    kh_m = 0.25 if (is_player and bf.get("curse_heal")) else 1.0
                    kh = max(1, int(actor["max_hp"] * float(actor_tr["kill_heal_pct"]) / 100.0 * kh_m))
                    actor["hp"] = min(actor["max_hp"], actor["hp"] + kh)
                if is_player and not target.get("is_converted"):
                    if cap_enabled:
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

        heal_bonus = (1.0 + (float(actor_tr.get("heal_pct", 0)) / 100.0)) * heal_curse_mult
        if has_medic:
            allies = sorted([a for a in atk_alive if a["hp"] > 0], key=lambda x: x["hp"] / max(1, x["max_hp"]))
            others = [a for a in allies if a is not actor]
            pool = others if others else allies
            max_targets = 2 if has_attack_cls else 3
            heal_ratio = 0.35 if has_attack_cls else 0.55
            heal_val = max(3, int(base_dmg * heal_ratio * actor["heal_eff"] * heal_bonus))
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
                heal = max(3, int(base_dmg * heal_ratio * actor["heal_eff"] * heal_bonus))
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


class MenuBtnFilter(BaseFilter):
    """Фильтр для динамических кнопок нижнего меню (поддерживает кастомные подписи в /linkbot)."""

    def __init__(self, key: str, extra: Optional[Set[str]] = None) -> None:
        self.key = key
        self.extra = extra or set()

    async def __call__(self, message: Message) -> bool:
        txt = (message.text or "").strip()
        if not txt:
            return False
        return txt == get_menu_btn(self.key) or txt == DEFAULT_MENU_BUTTONS.get(self.key) or txt in self.extra


def main_reply_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Главное меню v4.0 (с кнопкой 🏰 Кланы и поддержкой кастомного брендинга)."""
    b = get_brand_buttons()
    row4 = [KeyboardButton(text=b["top"])]
    if is_admin:
        row4.append(KeyboardButton(text=b["admin"]))
    row4.append(KeyboardButton(text=b["mp"]))

    rows = [
        [KeyboardButton(text=b["deck"]), KeyboardButton(text=b["play"]), KeyboardButton(text=b["inv"])],
        [KeyboardButton(text=b["profile"]), KeyboardButton(text=b["crates"]), KeyboardButton(text=b["index"])],
        [KeyboardButton(text=b["tree"]), KeyboardButton(text=b["plaza"]), KeyboardButton(text=b["traits"])],
        [KeyboardButton(text=b["quests"]), *row4[:2]] if len(row4) == 2 else [KeyboardButton(text=b["quests"]), row4[0]],
    ]
    if len(row4) == 3:
        rows.append([row4[1], row4[2]])
    if cfg_str("tg_enabled") == "1":
        rows.append([KeyboardButton(text=b["event"])])

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=False,
        input_field_placeholder=cfg_str("brand_placeholder") or "Меню Skibidi Verse v4.6...",
    )


def event_reply_kb(is_admin: bool = False) -> ReplyKeyboardMarkup:
    """Отдельная клавиатура внутри ивента: Бои, Крейт, Батлпасс, Ивент-Магазин, Баг-репорт и базовые кнопки."""
    b = get_brand_buttons()
    rows = [
        [KeyboardButton(text=b.get("play", "⚔️ Играть")), KeyboardButton(text=b.get("crates", "📦 Крейты"))],
        [KeyboardButton(text=b.get("bp", "🎟 Батлпасс")), KeyboardButton(text=b.get("ev_shop", "🏪 Ивент-Магазин"))],
        [KeyboardButton(text=b.get("ev_report", "📜 Баг-репорт")), KeyboardButton(text=b.get("deck", "🛡 Колода"))],
        [KeyboardButton(text=b.get("inv", "🎒 Инвентарь")), KeyboardButton(text=b.get("profile", "👤 Профиль"))],
    ]
    exit_row = [KeyboardButton(text=b.get("exit_event", "🔙 Выйти из ивента"))]
    if is_admin:
        exit_row.append(KeyboardButton(text=b.get("admin", "⚙️ Админ-панель")))
    rows.append(exit_row)
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder=f"{cfg_str('tg_name') or '🪲 Bug Event'}...",
    )



def is_user_in_event(u: Optional[Dict[str, Any]]) -> bool:
    return bool(u and u.get("in_event_mode") and cfg_str("tg_enabled") == "1")


def fsm_cancel_kb(back_cb: str = "fsm:cancel") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data=back_cb)]])


class AccessMiddleware(BaseMiddleware):
    """Переключает изолированный контекст БД под текущего бота, проверяет бан, техработы, устаревшие клики и групповой режим."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        bot_obj: Optional[Bot] = data.get("bot")
        ctx = BOT_CONTEXTS.get(bot_obj.id, MAIN_CTX) if bot_obj else MAIN_CTX
        token = CURRENT_CTX.set(ctx)
        try:
            tg_user = data.get("event_from_user") or getattr(event, "from_user", None)
            if tg_user and not tg_user.is_bot:
                ctx.last_active_ts[tg_user.id] = time.monotonic()
            is_group_msg = bool(
                isinstance(event, Message)
                and event.chat
                and event.chat.type in ("group", "supergroup")
            )
            txt_val = (event.text or "").strip() if isinstance(event, Message) else ""

            # Не-командные сообщения в группах: кнопки меню работают для всех (как раньше), а обычную болтовню пускаем без регистрации зрителей
            if is_group_msg and not txt_val.startswith("/"):
                existing_u = await db.get_user(tg_user.id) if (tg_user and not tg_user.is_bot) else None
                is_menu_press = bool(
                    txt_val and (
                        txt_val in get_brand_buttons().values()
                        or txt_val in DEFAULT_MENU_BUTTONS.values()
                        or txt_val in {"🦃 Ивент", "🪲 Ивент", "🎟 Батлпасс", "🎟 Battle Pass", "🏪 Ивент-Магазин", "📜 Баг-репорт"}
                    )
                )
                if not existing_u and is_menu_press and tg_user and not tg_user.is_bot:
                    existing_u, _ = await db.ensure_user(tg_user.id, tg_user.username, tg_user.full_name)
                if existing_u:
                    is_adm = await db.is_admin(tg_user.id)
                    if (not existing_u.get("is_banned") or is_adm) and (cfg_str("maintenance") != "1" or is_adm):
                        if existing_u.get("in_event_mode") and cfg_str("tg_enabled") != "1":
                            await db.update_user(tg_user.id, in_event_mode=0)
                            existing_u["in_event_mode"] = 0
                        data["db_user"] = existing_u
                        data["is_admin"] = is_adm
                        return await handler(event, data)
                return

            if tg_user and not tg_user.is_bot:
                user, _ = await db.ensure_user(tg_user.id, tg_user.username, tg_user.full_name)
                is_adm = await db.is_admin(tg_user.id)
                if user["is_banned"] and not is_adm:
                    if isinstance(event, Message) and not is_group_msg:
                        await event.answer("🚫 Ваш аккаунт заблокирован.")
                    elif isinstance(event, CallbackQuery):
                        await event.answer("🚫 Вы заблокированы.", show_alert=True)
                    return
                if cfg_str("maintenance") == "1" and not is_adm:
                    if isinstance(event, Message) and not is_group_msg:
                        await event.answer("🛠 <b>Идут техработы!</b> Скоро вернёмся.")
                    elif isinstance(event, CallbackQuery):
                        await event.answer("🛠 Техработы.", show_alert=True)
                    return

                if isinstance(event, Message) and (not is_group_msg) and event.date and not event.document:
                    age = time.time() - event.date.timestamp()
                    if age > STALE_MSG_SECONDS and not txt_val.startswith(("/start", "/rollback_db")):
                        try:
                            await event.answer("📡 <i>Похоже, у вас пропадал интернет — устаревший запрос отклонён. Повторите действие!</i>")
                        except Exception:
                            pass
                        return

                if user.get("in_event_mode") and cfg_str("tg_enabled") != "1":
                    await db.update_user(tg_user.id, in_event_mode=0)
                    user["in_event_mode"] = 0
                data["db_user"] = user
                data["is_admin"] = is_adm
            return await handler(event, data)
        finally:
            CURRENT_CTX.reset(token)



# ==============================================================================
# 5. FSM СОСТОЯНИЯ v4.0 (ВСЕ РАЗДЕЛЫ + КЛАНЫ, ТОРГОВЕЦ, БРЕНДИНГ)
# ==============================================================================

class PlayerFSM(StatesGroup):
    search = State()
    link_bot_token = State()
    promo_code = State()
    trade_target = State()
    trade_coins = State()
    trade_gems = State()
    preset_name = State()


class ClanFSM(StatesGroup):
    create_name = State()
    create_tag = State()
    create_desc = State()
    donate_amt = State()
    search_tag = State()
    edit_desc = State()


class PlazaFSM(StatesGroup):
    booth_price = State()
    board_offer = State()
    board_want = State()


class BrandFSM(StatesGroup):
    edit_text = State()
    edit_btn = State()
    fac_add = State()
    fac_rename = State()
    edit_sides = State()
    edit_ranks = State()
    edit_capture = State()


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
    edit_tokens = State()
    add_ulog = State()


class HqAdminFSM(StatesGroup):
    en_create = State()
    en_edit_val = State()
    st_edit_val = State()
    zone_create = State()
    zone_rename = State()


class PromoAdminFSM(StatesGroup):
    code = State()
    val = State()
    limits = State()


class WbAdminFSM(StatesGroup):
    spawn_custom_hp = State()
    edit_single_field = State()


class MerchantAdminFSM(StatesGroup):
    edit_val = State()


class PrestigeAdminFSM(StatesGroup):
    edit_cost = State()


class BpAdminFSM(StatesGroup):
    edit_name = State()
    edit_price = State()


class BugEventAdminFSM(StatesGroup):
    edit_val = State()


class VerseTalkAdminFSM(StatesGroup):
    edit_field = State()


class AdminFSM(StatesGroup):
    add_adm = State()
    add_sgn = State()
    find_u = State()
    u_coins = State()
    bcast = State()
    set_val = State()
    ev_cfg = State()


# ==============================================================================
# 6. ОСНОВНОЙ РОУТЕР: /start, ИВЕНТ, /updatelog, /promo, ДЕРЕВО, КВЕСТЫ, /linkbot, ПРОФИЛЬ, КОЛОДА, ИНВЕНТАРЬ + ТРЕЙТЫ, ИНДЕКС
# ==============================================================================

router = Router()


@router.callback_query(StateFilter("*"), F.data == "fsm:cancel")
async def cb_fsm_cancel(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await render_view(cb, "❌ Действие отменено.")
    await cb.answer("Отменено!")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, is_admin: bool, bot: Bot):
    await state.clear()
    if message.chat.type in ("group", "supergroup"):
        await db.register_chat_player(message.chat.id, message.from_user.id)
    _, is_new = await db.ensure_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    await db.inc_setting_int("bot_visits", 1)
    await db.update_user(message.from_user.id, in_event_mode=0)
    brand_name = cfg_str("brand_name") or "Skibidi Verse: Cards & Infection"
    custom_welcome = cfg_str("brand_welcome").strip()
    start_c = cfg_int("starter_coins")

    gift = ""
    if is_new:
        st_id = cfg_int("starter_card_id")
        st_card = await db.get_card(st_id) if st_id > 0 else None
        st_txt = f" и стартовый юнит <b>{esc(st_card['name'])}</b> (уже в слоте #1)!" if st_card else "!"
        _cap_gift = f", 2 {get_capture_meta()['emoji']} {get_capture_meta()['item']}" if is_capture_enabled() else ""
        gift = f"\n\n🎁 <b>Стартовый набор:</b> {start_c:,} 💰{_cap_gift}{st_txt}"

    tg_note = (
        f"\n• 🎉 Активен <b>{esc(cfg_str('tg_name') or '🪲 Bug Event')}</b> — жми «{esc(get_menu_btn('event'))}» снизу!"
        if cfg_str("tg_enabled") == "1"
        else ""
    )
    merch = await db.get_active_merchant()
    merch_btn = [InlineKeyboardButton(text="🕵️‍♂️ Торговец ЗДЕСЬ!", callback_data="merch:home")] if merch else []

    kb_rows = [
        [InlineKeyboardButton(text="📰 Апдейт-логи (/updatelog)", callback_data="ulog:0"), InlineKeyboardButton(text="🎟 Промокод", callback_data="promo:ask")],
    ]
    if merch_btn:
        kb_rows.append(merch_btn)
    vt_t = cfg_str("vt_title").strip()
    if vt_t:
        kb_rows.insert(0, [InlineKeyboardButton(text=f"📺 {vt_t[:30]}", callback_data="vt:view")])
    kb_rows.append([InlineKeyboardButton(text="🔽 Скрыть нижнее меню", callback_data="ui:hide_menu")])

    if custom_welcome:
        body = f"<b>{esc(brand_name)}</b>\n━━━━━━━━━━━━━━━━━━\n{esc(custom_welcome)}{tg_note}{gift}"
    elif get_ctx().is_child and get_ctx().template == "clean":
        body = (
            f"⚔️ <b>{esc(brand_name)}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Собирай колоду 4×4, сражайся и поднимайся по рангам!\n"
            f"• Качай <b>🌳 Дерево навыков</b>, крути <b>🧬 Трейты</b> и открывай <b>📦 Крейты</b>!\n"
            f"• Вступай в <b>🏰 Кланы</b> и торгуй на <b>🏛 Плазе</b>!{tg_note}{gift}\n\n"
            f"👇 Используй меню снизу (вернуть меню — /start)."
        )
    else:
        body = (
            f"🚽 <b>{esc(brand_name)} (v4.6)</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Сражайся 4×4, штурмуй <b>📷 Cam HQ / 🔊 Spk HQ</b> и бей <b>👹 Мирового Босса</b>!\n"
            f"• Вступай в <b>🏰 Кланы</b> (в «<b>🌐 Мультиплеер</b>»), качай 8 клановых зданий и побеждай в <b>🔥 Клановых Войнах</b>!\n"
            f"• Крути <b>🧬 38 Трейтов</b> (вплоть до 🌌 Singularity 0.05% & 👑 Sovereign 0.01%) и лови <b>🕵️‍♂️ Странствующего Торговца</b> (раз в день на 10 мин., крейты -50%)!\n"
            f"• Заходи в <b>🏛 Трейд Плазу</b> (Стенды, LF/FT, Трейды, 🎫 Геймпассы) и вводи промокоды через /promo!"
            f"{tg_note}{gift}\n\n"
            f"👇 Используй меню снизу (вернуть меню — /start)."
        )

    await message.answer(body, reply_markup=main_reply_kb(is_admin))
    await message.answer("⚙️ <i>Быстрые действия:</i>", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@router.callback_query(F.data == "ui:hide_menu")
async def cb_hide_menu(cb: CallbackQuery):
    await cb.message.answer("🔽 Нижнее меню скрыто. Чтобы вернуть его обратно — нажмите /start.", reply_markup=ReplyKeyboardRemove())
    await cb.answer("Меню скрыто!")


# -------------------- ВКЛАДКА «🦃 ИВЕНТ» --------------------

@router.message(MenuBtnFilter("event", {"🦃 Ивент", "🪲 Ивент"}))
async def menu_enter_event(message: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    if cfg_str("tg_enabled") != "1":
        await message.answer("🔒 Ивент сейчас не активен.", reply_markup=main_reply_kb(is_admin))
        return
    uid = message.from_user.id
    await db.update_user(uid, in_event_mode=1)

    tg_name = cfg_str("tg_name") or "🦃 Thanksgiving Event"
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
        f"⚡ Добро пожаловать в ивентовый режим!\n\n"
        f"• «<b>{esc(get_menu_btn('play'))}</b>» — 4 ивентовых мода (Easy / Med / Hard / 💀 Insane) + 🎲 <b>{fmt_pct(cfg_float('bug_chance_pct'))}% шанс Бага боя</b>!\n"
        f"• «<b>{esc(get_menu_btn('crates'))}</b>» — ивентовый крейт: {cr_txt}\n"
        f"• «<b>{esc(get_menu_btn('bp'))}</b>» — Battle Pass на 30 уровней (живой PNG)\n"
        f"• «<b>{esc(get_menu_btn('ev_shop'))}</b>» — паки и 👑 Гарантированный юнит (баланс: <b>{bal:,} {esc(cur_name)}</b>)\n"
        f"• «<b>{esc(get_menu_btn('ev_report'))}</b>» — ежедневный контракт дня и эффекты багов\n\n"
        f"👇 Вернуться обратно — «<b>{esc(get_menu_btn('exit_event'))}</b>».",
        reply_markup=event_reply_kb(is_admin),
    )


@router.message(MenuBtnFilter("exit_event"))
async def menu_exit_event(message: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    await db.update_user(message.from_user.id, in_event_mode=0)
    await message.answer(f"🏠 Вы вернулись в обычный режим <b>{esc(cfg_str('brand_name') or 'Skibidi Verse')}</b>!", reply_markup=main_reply_kb(is_admin))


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
        "📢 Актуальные промокоды публикуются в <b>@ggtdcardsnews</b>!\n\n"
        "Введите <b>промокод</b>:",
        reply_markup=fsm_cancel_kb(),
    )


@router.callback_query(F.data == "promo:ask")
async def cb_promo_ask(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PlayerFSM.promo_code)
    await cb.message.answer(
        "🎟 <b>АКТИВАЦИЯ ПРОМОКОДА</b>\n"
        "📢 Актуальные промокоды публикуются в <b>@ggtdcardsnews</b>!\n\n"
        "Введите <b>промокод</b>:",
        reply_markup=fsm_cancel_kb(),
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
    ul_rows = [nav]
    vt_t = cfg_str("vt_title").strip()
    if vt_t:
        ul_rows.append([InlineKeyboardButton(text=f"📺 {vt_t[:30]}", callback_data="vt:view")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=ul_rows))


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
    vis = _visible_tree_nodes()
    unlocked = bon["unlocked"] & set(vis.keys())
    avail = get_available_tree_nodes(unlocked)
    gems = int(u.get("gems", 0))
    pwr_pct = int(round((bon["squad_power"] - 1.0) * 100))

    inf_part = f" | 🟠 Захват: <b>x{bon['infect']}</b>" if is_capture_enabled() else ""
    lines = [
        "🌳 <b>ДЕРЕВО НАВЫКОВ (UPGRADE TREE)</b>",
        f"💎 Гемы: <b>{gems:,}</b> | Открыто: <b>{len(unlocked)}/{len(vis)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🟣 Слот #1 за ход: <b>x{bon['slot1_actions']}</b> | ⚔️ Отряд: <b>+{pwr_pct}% ATK/HP</b>",
        f"🟢 Крейты: <b>x{bon['luck']}</b> | 🧬 Трейты: <b>x{bon['trait_luck']}</b>{inf_part}",
        f"🟡 Монеты: <b>x{bon['coins']}</b> | 🔴 Скорость: <b>x{bon['speed']}</b>",
    ]
    lines.append("\n👇 <b>Доступно для открытия прямо сейчас:</b>" if avail else "\n🏆 <b>ВСЕ НАВЫКИ ДЕРЕВА ПОЛНОСТЬЮ ОТКРЫТЫ!</b>")

    rows: List[List[InlineKeyboardButton]] = []
    avail_sorted = sorted(avail, key=lambda k: (0 if k == "start" else 1, vis[k]["cost"]))
    for nk in avail_sorted:
        nd = vis[nk]
        cost = int(nd["cost"])
        mark = "🟢" if gems >= cost else "🔒"
        cost_txt = "FREE" if cost == 0 else f"{cost}💎"
        rows.append([InlineKeyboardButton(text=f"{mark} {nd['title']} ({cost_txt}) — {nd['desc'][:26]}", callback_data=f"tree:buy:{nk}")])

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


@router.message(MenuBtnFilter("tree", {"🌳 Дерево навыков"}))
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

    for qk, qev, qtitle, tgt, rg, rc in defs:
        if qev == "infects" and not is_capture_enabled():
            continue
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


@router.message(MenuBtnFilter("quests"))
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
    bp_q, _, _ = await db.add_bp_xp(cb.from_user.id, 30 if period == "daily" else 100)
    await cb.answer(f"🎁 Получено +{rg} 💎, +{rc} 💰 и +{bp_q} 🎟BP XP!", show_alert=True)
    await render_quests(cb, cb.from_user.id, period)


# -------------------- 🤖 НОВЫЙ /linkbot — КОНСТРУКТОР СОБСТВЕННОГО БОТА С НУЛЯ --------------------

async def render_user_linkbot(target: Message | CallbackQuery, uid: int):
    if get_ctx().is_child:
        await render_view(
            target,
            "🤖 <b>КОНСТРУКТОР БОТОВ (/linkbot)</b>\n━━━━━━━━━━━━━━━━━━\n"
            "Этот бот создан через конструктор! Управлять своими ботами и создавать новые можно в главном боте.",
        )
        return

    my_bots = await MAIN_CTX.db.list_child_bots(owner_id=uid)
    allow = MAIN_CTX.settings.get("allow_child_bots", "1") == "1"
    lines = [
        f"🤖 <b>КОНСТРУКТОР СОБСТВЕННЫХ БОТОВ ({len(my_bots)}/{MAX_CHILD_BOTS_PER_USER})</b>",
        "━━━━━━━━━━━━━━━━━━",
        "Создайте до <b>2</b> собственных Telegram-ботов на нашем движке — <b>полностью с нуля</b>!\n"
        "• У каждого бота своя <b>отдельная чистая база данных</b> (свои игроки, карты, крейты, кланы и экономика).\n"
        "• Вы становитесь <b>Владельцем</b> своего бота и получаете полную Админ-панель.\n"
        "• В разделе «<b>🎨 Внешний вид бота</b>» можно поменять название игры, приветствие и названия кнопок меню!\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    if not my_bots:
        lines.append("<i>У вас пока нет созданных ботов.</i>")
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
            btn_row.append(InlineKeyboardButton(text="🗑 Удалить", callback_data=f"lb:del:{b['id']}"))
            rows.append(btn_row)

    if len(my_bots) < MAX_CHILD_BOTS_PER_USER and allow:
        rows.append([InlineKeyboardButton(text="➕ Создать своего бота (токен @BotFather)", callback_data="lb:add")])
    elif not allow:
        lines.append("\n🔒 <i>Создание новых ботов временно отключено администрацией.</i>")

    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.message(Command("linkbot"))
async def cmd_linkbot(m: Message, state: FSMContext):
    await state.clear()
    await render_user_linkbot(m, m.from_user.id)


@router.callback_query(F.data == "lb:add")
async def cb_lb_add(cb: CallbackQuery, state: FSMContext):
    if get_ctx().is_child:
        await cb.answer("Доступно только в главном боте!", show_alert=True)
        return
    uid = cb.from_user.id
    if MAIN_CTX.settings.get("allow_child_bots", "1") != "1":
        await cb.answer("Создание новых ботов отключено!", show_alert=True)
        return
    if len(await MAIN_CTX.db.list_child_bots(owner_id=uid)) >= MAX_CHILD_BOTS_PER_USER:
        await cb.answer(f"Максимум {MAX_CHILD_BOTS_PER_USER} бота!", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✨ Чистый шаблон (под свою тему)", callback_data="lb:tpl:clean")],
        [InlineKeyboardButton(text="🚽 Шаблон Skibidi Verse", callback_data="lb:tpl:skibidi")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="prof:bots")],
    ])
    await render_view(
        cb,
        "🤖 <b>ВЫБОР ШАБЛОНА ДЛЯ ВАШЕГО БОТА</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "• <b>✨ Чистый шаблон</b> — чистая БД <b>без Skibidi-юнитов</b>, без Cam/Spk HQ, с нейтральными рангами (Новичок ➔ Легенда), нейтральными фракциями и настраиваемым/отключаемым захватом!\n"
        "• <b>🚽 Шаблон Skibidi Verse</b> — готовые фракции, ранги и локации в стиле Skibidi.\n\n"
        "👇 Выберите основу для своего проекта:",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data.startswith("lb:tpl:"))
async def cb_lb_tpl(cb: CallbackQuery, state: FSMContext):
    tpl = cb.data.split(":")[2]
    if tpl not in ("clean", "skibidi"):
        tpl = "clean"
    await state.set_state(PlayerFSM.link_bot_token)
    await state.update_data(template=tpl)
    tpl_lbl = "✨ Чистый шаблон (под свою тему)" if tpl == "clean" else "🚽 Шаблон Skibidi Verse"
    await cb.message.answer(
        f"🔑 Шаблон: <b>{tpl_lbl}</b>\n\n"
        f"Отправьте <b>API-токен</b> вашего нового бота от @BotFather.\n"
        f"<i>Сразу после привязки бот запустится с собственной БД, а вы станете его Владельцем!</i>",
        reply_markup=fsm_cancel_kb(),
    )
    await cb.answer()


@router.message(PlayerFSM.link_bot_token)
async def fsm_lb_token(m: Message, state: FSMContext):
    token = (m.text or "").strip()
    tpl = (await state.get_data()).get("template", "clean")
    uid = m.from_user.id
    await state.clear()
    try:
        await m.delete()
    except Exception:
        pass

    if get_ctx().is_child:
        return
    if len(await MAIN_CTX.db.list_child_bots(owner_id=uid)) >= MAX_CHILD_BOTS_PER_USER:
        await m.answer(f"❌ Достигнут лимит: максимум {MAX_CHILD_BOTS_PER_USER} бота.")
        return
    if not re.match(r"^\d{5,}:[A-Za-z0-9_-]{20,}$", token):
        await m.answer("❌ Некорректный формат токена!")
        return
    if token == BOT_TOKEN or await MAIN_CTX.db.get_child_bot_by_token(token):
        await m.answer("❌ Этот бот уже привязан в системе!")
        return

    wait_msg = await m.answer("⏳ Проверяю токен, создаю изолированную БД и запускаю вашего бота...")
    test_bot = Bot(token=token)
    try:
        me = await test_bot.get_me()
    except Exception as exc:
        await wait_msg.edit_text(f"❌ Токен не прошёл проверку Telegram: <code>{esc(str(exc)[:150])}</code>")
        return
    finally:
        await test_bot.session.close()

    cb_id = await MAIN_CTX.db.create_child_bot(uid, token, me.id, me.username or "", me.full_name or "", template=tpl)
    row = await MAIN_CTX.db.get_child_bot(cb_id)
    ok, msg_txt = await child_manager.start_bot(row)
    if ok:
        tpl_s = "✨ Чистый шаблон" if tpl == "clean" else "🚽 Skibidi Verse"
        await wait_msg.edit_text(
            f"🎉 <b>Ваш собственный бот @{esc(me.username)} успешно создан ({tpl_s})!</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"• Перейдите в @{esc(me.username)} и нажмите /start — откроется полная <b>⚙️ Админ-панель</b>.\n"
            f"• В «<b>🎨 Внешний вид</b>» можно настроить фракции, ранги, стороны боя и включить/выключить механику захвата.\n"
            f"• В «<b>🗺 Локации / Мапы (HQ)</b>» можно создавать и удалять любые свои локации!"
        )
    else:
        await wait_msg.edit_text(f"⚠️ Бот сохранён, но не запустился: {esc(msg_txt)}")



@router.callback_query(F.data.startswith("lb:start:"))
async def cb_lb_start(cb: CallbackQuery):
    if get_ctx().is_child:
        return
    cb_id = int(cb.data.split(":")[2])
    row = await MAIN_CTX.db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    ok, msg_txt = await child_manager.start_bot(row)
    await cb.answer(msg_txt, show_alert=not ok)
    await render_user_linkbot(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("lb:stop:"))
async def cb_lb_stop(cb: CallbackQuery):
    if get_ctx().is_child:
        return
    cb_id = int(cb.data.split(":")[2])
    row = await MAIN_CTX.db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    await child_manager.stop_bot(cb_id, mark_db_inactive=True)
    await cb.answer("⏹ Бот остановлен.")
    await render_user_linkbot(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("lb:del:"))
async def cb_lb_del(cb: CallbackQuery):
    if get_ctx().is_child:
        return
    cb_id = int(cb.data.split(":")[2])
    row = await MAIN_CTX.db.get_child_bot(cb_id)
    if not row or row["owner_id"] != cb.from_user.id:
        await cb.answer("Бот не найден.", show_alert=True)
        return
    await child_manager.stop_bot(cb_id, mark_db_inactive=False)
    await MAIN_CTX.db.delete_child_bot(cb_id)
    await cb.answer("🗑 Бот отвязан!", show_alert=True)
    await render_user_linkbot(cb, cb.from_user.id)


# -------------------- 👤 ПРОФИЛЬ (С КЛАНОМ, ТОКЕНАМИ ТРЕЙТОВ И ГЕЙМПАССАМИ) --------------------

async def build_profile_text(u: Dict[str, Any], is_self: bool = True) -> str:
    uid = u["user_id"]
    clan = await db.get_user_clan(uid)
    c_tag = clan["tag"] if clan else ""
    c_bon = calc_clan_bonuses(clan)
    inv = await db.get_inventory(uid)
    eq = [c for c in inv if c["equip_slot"] > 0]
    power = sum(calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * get_user_tree_bonuses(u)["squad_power"])["power"] for c in eq)
    _, r_name, _, r_rew, r_inf = get_rank_info(u["trophies"])
    shiny_c = sum(1 for c in inv if c["is_shiny"])
    inf_c = sum(1 for c in inv if c["is_infected"])
    s_role = await db.get_signer_role(uid)
    badge = " | 👑 Admin Signer" if s_role == "admin" else (" | 🤝 Partner Signer" if s_role == "partner" else "")
    tb = get_user_tree_bonuses(u)
    active_gp = await db.get_active_passes(uid)
    vouchers = await db.list_vouchers(uid)
    bp_p_st = await db.get_bp_state(uid)
    gp_names = ", ".join(GAMEPASSES[pk][0] for pk in active_gp if pk in GAMEPASSES) or "Нет"
    clan_line = f"🏰 Клан: <b>[{esc(clan['tag'])}] {esc(clan['name'])}</b>\n" if clan else "🏰 Клан: <i>не состоит</i>\n"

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
    mode_tag = f"\n🦃 Режим: <b>{esc(cfg_str('tg_name') or 'Thanksgiving Event')}</b>" if is_user_in_event(u) else ""

    return (
        f"{'👤 <b>ВАШ ПРОФИЛЬ</b>' if is_self else '🔎 <b>ПРОФИЛЬ ИГРОКА</b>'}{mode_tag}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🪪 {fmt_user(u, c_tag)}{badge}\n"
        f"{clan_line}"
        f"🎖 Rank: <b>{r_name}</b> (🏆 {u['trophies']})\n"
        f"   └ Награды: <b>x{r_rew}</b>" + (f" | {get_capture_meta()['emoji']} {esc(get_capture_meta()['name'])}: <b>+{r_inf}%</b>" if is_capture_enabled() else "") + "\n\n"
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b> | 🧬 Токены: <b>{u.get('trait_tokens', 0)}</b>{cur_block}\n"
        f"🌟 Престиж: <b>{u.get('prestige_stars', 0):,}</b> | ✨ Пыль: <b>{u.get('dust', 0):,}</b> | 📘 Книги XP: <b>{u.get('xp_books', 0)}</b>\n"
        f"🎟 Battle Pass: <b>Lvl.{bp_p_st['level']}/{BP_MAX_LEVEL}</b> ({'👑 Premium' if bp_p_st['premium'] else '🆓 Free'})\n"
        + (f"🏷 Титул: <b>{esc(u['prestige_title'])}</b>\n" if u.get("prestige_title") else "")
        + ("🚀 <b>Буст новичка (&lt;1500 🏆): x2 XP картам и +25% BP XP!</b>\n" if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else "")
        + (f"{get_capture_meta()['emoji']} {esc(get_capture_meta()['item'])}: Обыч. <b>{u['p_common']}</b> | Улучш. <b>{u['p_upgraded']}</b> | Элит. <b>{u['p_elite']}</b>\n" if is_capture_enabled() else "")
        + f"🎫 Геймпассы: <b>{gp_names}</b> (Ваучеров: <b>{len(vouchers)}</b>)\n"
        f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | ⚔️<b>+{int(round((tb['squad_power'] - 1) * 100))}%</b> | 🧬<b>x{tb['trait_luck']}</b> | 🟢<b>x{tb['luck']}</b> | 🟡<b>x{tb['coins']}</b> | 🔴<b>x{tb['speed']}</b>\n\n"
        f"🛡 Колода: <b>{len(eq)}/{MAX_DECK_SIZE}</b> (⚡ Power: <b>{power:,}</b>)\n"
        f"🃏 Карт: <b>{len(inv)}</b> (✨Shiny: {shiny_c}" + (f" | {get_capture_meta()['emoji']}{esc(get_capture_meta()['status'])}: {inf_c}" if is_capture_enabled() else "") + ")\n"
        f"📊 Бои: <b>{u['wins']}W / {u['losses']}L</b> | 💥 Урон: <b>{int(u['total_damage']):,}</b>\n"
        f"🔥 Винстрик: <b>{int(u.get('win_streak') or 0)}</b> (Рекорд: <b>{int(u.get('best_win_streak') or 0)}</b> | +{int(u.get('win_streak') or 0) * 0.1:.1f}% 💰/XP/BP)\n"
        + (f"{get_capture_meta()['emoji']} {esc(get_capture_meta()['name'])}: <b>{u['infections_success']}</b> | 🎯 Пити: <b>+{u['pity_bonus']}%</b> | " if is_capture_enabled() else "")
        + f"🔥 Входы: <b>{u['daily_streak']} дн.</b>{ev_line}"
    )


def profile_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🎁 Ежедневка", callback_data="prof:daily"), InlineKeyboardButton(text="🎟 Промокод", callback_data="promo:ask")],
        [InlineKeyboardButton(text="🎟 Battle Pass (живой PNG)", callback_data="bp:home")],
        [InlineKeyboardButton(text="🌟 Магазин Престижа", callback_data="prs:shop"), InlineKeyboardButton(text="♻️ Кузница Пыли", callback_data="dust:home")],
        [InlineKeyboardButton(text="📜 Квесты", callback_data="q:tab:daily"), InlineKeyboardButton(text="🧬 Моды боя", callback_data="prof:mods")],
        [InlineKeyboardButton(text="🔎 Найти игрока", callback_data="prof:search"), InlineKeyboardButton(text="🕵️‍♂️ Торговец", callback_data="merch:home")],
        [InlineKeyboardButton(text="📰 Апдейт-логи", callback_data="ulog:0"), InlineKeyboardButton(text="🔄 Обновить", callback_data="prof:ref")],
    ]
    if not get_ctx().is_child:
        rows.append([InlineKeyboardButton(text="🤖 Мои боты (/linkbot)", callback_data="prof:bots"), InlineKeyboardButton(text="🔽 Скрыть меню", callback_data="ui:hide_menu")])
    else:
        rows.append([InlineKeyboardButton(text="🔽 Скрыть меню", callback_data="ui:hide_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(MenuBtnFilter("profile"))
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
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
    base_d = cfg_int("daily_base_coins")
    coins = calc_additive_coins(base_coins=(base_d + min(streak, 10) * 35), gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"], event_coins=c_mult)
    gems_won = 8 + min(streak, 7) * 3
    tok_bonus = 1 if streak % 7 == 0 else 0
    await db.update_user(uid, last_daily=now, daily_streak=streak)
    await db.add_coins(uid, coins)
    await db.add_gems(uid, gems_won)
    bp_g, _, _ = await db.add_bp_xp(uid, 25)
    if tok_bonus:
        await db.add_trait_tokens(uid, tok_bonus)
    par_txt = ""
    if is_capture_enabled():
        p_key = "upgraded" if streak % 3 == 0 else "common"
        await db.add_parasite(uid, p_key, 1)
        par_txt = f" + 1 {get_parasite_info(p_key)[0]}"
    extra_tok = " + 1 🧬 Токен!" if tok_bonus else ""
    await cb.answer(f"🎁 +{coins:,} 💰, +{gems_won} 💎, +{bp_g} 🎟BP XP{par_txt}{extra_tok} (День {streak})", show_alert=True)
    await render_view(cb, await build_profile_text(await db.get_user(uid), True), profile_kb())


@router.callback_query(F.data == "prof:search")
async def cb_prof_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(PlayerFSM.search)
    await cb.message.answer("🔎 Введите <b>@username</b> или <b>ID</b> игрока:", reply_markup=fsm_cancel_kb())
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
    """Меню выбора модификаторов боя (максимум MAX_ACTIVE_MODS = 4 одновременно)."""
    u = await db.get_user(uid)
    active_cnt = sum(1 for k in BATTLE_MODS if u.get(k))
    cap_on = is_capture_enabled()
    cm = sum(v[1] for k, v in BATTLE_MODS.items() if u.get(k))
    tm = sum(v[2] for k, v in BATTLE_MODS.items() if u.get(k))
    im = sum(v[3] for k, v in BATTLE_MODS.items() if u.get(k)) if cap_on else 0
    xm = sum(v[4].get("xp", 0.0) for k, v in BATTLE_MODS.items() if u.get(k))
    gm = sum(v[4].get("gem_ch", 0.0) for k, v in BATTLE_MODS.items() if u.get(k))

    stats_parts = [
        f"💰 Монеты <b>{max(0.2, 1.0 + cm):.2f}x</b>",
        f"🏆 Кубки <b>{max(0.5, 1.0 + tm):.2f}x</b>",
    ]
    if cap_on:
        stats_parts.append(f"{get_capture_meta()['emoji']} <b>+{im}%</b>")
    if xm > 0:
        stats_parts.append(f"⭐ XP <b>+{int(round(xm * 100))}%</b>")
    if gm > 0:
        stats_parts.append(f"💎 <b>+{fmt_pct(gm)}%</b>")

    txt = (
        f"🧪 <b>МОДИФИКАТОРЫ БОЯ (обычная арена)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Надето: <b>{active_cnt} / {MAX_ACTIVE_MODS}</b> <i>(максимум {MAX_ACTIVE_MODS} одновременно)</i>\n"
        f"🔴 Дебаффы усложняют бой, но повышают награды.\n"
        f"🟢 Баффы упрощают бой, но снижают монеты.\n"
        f"<i>⚠️ В локациях (HQ) и Ивенте модификаторы отключены.</i>\n\n"
        f"📊 Итог: " + " | ".join(stats_parts)
    )
    rows = [
        [InlineKeyboardButton(text=f"{'✅' if u.get(k) else '❌'} {v[0]}", callback_data=f"mod:{k}:{back_cb}")]
        for k, v in BATTLE_MODS.items()
    ]
    ctrl: List[InlineKeyboardButton] = []
    if active_cnt > 0:
        ctrl.append(InlineKeyboardButton(text="🧹 Сбросить все", callback_data=f"mod:clear:{back_cb}"))
    ctrl.append(InlineKeyboardButton(text="🔙 Назад", callback_data=back_cb))
    rows.append(ctrl)
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))



@router.callback_query(F.data == "prof:mods")
async def cb_prof_mods(cb: CallbackQuery):
    await render_mods(cb, cb.from_user.id, "prof:ref")
    await cb.answer()


@router.callback_query(F.data.startswith("mod:"))
async def cb_mod_toggle(cb: CallbackQuery):
    """Переключает модификатор боя с жёстким лимитом MAX_ACTIVE_MODS = 4."""
    _, k, back = cb.data.split(":", 2)
    uid = cb.from_user.id
    if k in ("clear", "reset"):
        await db.update_user(uid, **{mk: 0 for mk in BATTLE_MODS})
        await render_mods(cb, uid, back)
        await cb.answer("🧹 Все модификаторы сброшены!")
        return
    if k not in BATTLE_MODS:
        await cb.answer("Неизвестный модификатор.")
        return
    u = await db.get_user(uid)
    if not u.get(k):
        active_cnt = sum(1 for mk in BATTLE_MODS if u.get(mk))
        if active_cnt >= MAX_ACTIVE_MODS:
            await cb.answer(
                f"❌ Можно надеть максимум {MAX_ACTIVE_MODS} модификатора! Сначала снимите один из активных.",
                show_alert=True,
            )
            return
        await db.update_user(uid, **{k: 1})
    else:
        await db.update_user(uid, **{k: 0})
    await render_mods(cb, uid, back)
    await cb.answer()




# -------------------- 🛡 КОЛОДА (МАКС. 2 БУСТЕРА + ОТОБРАЖЕНИЕ ТРЕЙТОВ И КЛАНА) --------------------

async def render_deck(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    inv = await db.get_inventory(uid)
    smap = {c["equip_slot"]: c for c in inv if c["equip_slot"] > 0}
    pwr = sum(calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"])["power"] for c in smap.values())
    b_cnt = sum(1 for c in smap.values() if has_class(c, "Booster"))
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣"]
    s1_hint = f" | ⚡ Слот #1: <b>x{tb['slot1_actions']} действ./ход</b>" if tb["slot1_actions"] > 1 else ""
    cl_hint = f" | 🏰 +{int(round((c_bon['combat_stat_mult'] - 1) * 100))}% стат." if c_bon["combat_stat_mult"] > 1.0 else ""
    lines = [
        f"🛡 <b>БОЕВАЯ КОЛОДА ({len(smap)}/{MAX_DECK_SIZE})</b> | ⚡ Power: <b>{pwr:,}</b>{s1_hint}{cl_hint}",
        f"✨ Бустеров надето: <b>{b_cnt}/{MAX_BOOSTERS_IN_DECK}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    s_btns = []
    for s in range(1, MAX_DECK_SIZE + 1):
        c = smap.get(s)
        if c:
            st = calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"])
            r_ico = get_rarity(c["rarity"])["emoji"]
            classes = parse_card_classes(c["class_type"])
            c_ico = format_classes_icons(classes)
            stat = (
                f"✨x{st['b_dmg']}/x{st['b_hp']}"
                if classes == ["Booster"]
                else (f"💗{st['atk']} ❤️{st['hp']}" if all(x in ("Healer", "Medic") for x in classes) else f"⚔️{st['atk']} ❤️{st['hp']}")
            )
            act_mark = f" ⚡x{tb['slot1_actions']}" if (s == 1 and tb["slot1_actions"] > 1) else ""
            tr_obj = get_trait(c.get("trait"))
            tr_tag = f" <i>[{esc(tr_obj['name'])}]</i>" if tr_obj else ""
            lines.append(f"{nums[s - 1]} {r_ico}{c_ico} <b>{esc(c['name'])}</b>{fmt_serial(c)}{card_badges(c)}{tr_tag}{act_mark} Lvl.{c['level']} [{stat}]")
            s_btns.append(InlineKeyboardButton(text=f"{nums[s - 1]} {c['name'][:12]}", callback_data=f"eq:slot:{s}:0"))
        else:
            lines.append(f"{nums[s - 1]} ⬜ <i>[Пустой слот]</i>")
            s_btns.append(InlineKeyboardButton(text=f"{nums[s - 1]} Пусто", callback_data=f"eq:slot:{s}:0"))

    rows = [
        s_btns[:2], s_btns[2:],
        [InlineKeyboardButton(text="🗂 Пресеты колод (5 слотов)", callback_data="dpr:home")],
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
        rows.append([InlineKeyboardButton(text="ℹ️ Инфо / 🧬 Трейт", callback_data=f"c:v:{cur['inv_id']}:deck:0"), InlineKeyboardButton(text="➖ Освободить", callback_data=f"eq:un:{cur['inv_id']}")])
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


# -------------------- 🎒 ИНВЕНТАРЬ, 🧬 КРУТКА ТРЕЙТОВ И ПРОДАЖА --------------------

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
        if c["equip_slot"] > 0 or c.get("market_id") or c["serial_number"] > 0 or c["sign_type"] != "none" or c.get("trait"):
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
            1 if x[0].get("trait") else 0,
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
        f"💰 <b>{u['coins']:,}</b> | 💎 <b>{u.get('gems', 0):,}</b> | 🧬 <b>{u.get('trait_tokens', 0)}</b>",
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
            tr_obj = get_trait(c.get("trait"))
            tr_s = f" <i>[{esc(tr_obj['name'])}]</i>" if tr_obj else ""
            sgn_str = f" <i>(✍️ {esc(c['signed_by'])})</i>" if c["sign_type"] != "none" and c.get("signed_by") else ""
            lines.append(f"{idx}. {tag}{r_ico}{c_ico} <b>{esc(c['name'])}</b>{sn}{b}{tr_s}{sgn_str} [Lvl.{c['level']}] — <b>{qty} шт.</b>")

    lines.append("\n👇 <i>Выберите карту ниже (можно крутить 🧬 Трейт!):</i>")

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
        InlineKeyboardButton(text="💵 Продать", callback_data="sell:menu"),
        InlineKeyboardButton(text="♻️ Кузница Пыли", callback_data="dust:home"),
        InlineKeyboardButton(text="🛡 Колода", callback_data="eq:home"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_bulk_sell_menu(target: Message | CallbackQuery, uid: int):
    inv = await db.get_inventory(uid)
    sellable: Dict[str, int] = {}
    for c in inv:
        if (
            c["equip_slot"] == 0
            and not c.get("market_id")
            and not c["is_shiny"]
            and not c["is_infected"]
            and c["sign_type"] == "none"
            and not c.get("trait")
            and not c.get("is_locked")
        ):
            rk = str(c["rarity"]).lower()
            sellable[rk] = sellable.get(rk, 0) + 1

    lines = [
        "💵 <b>МАССОВАЯ ПРОДАЖА ЮНИТОВ</b>",
        "━━━━━━━━━━━━━━━━━━",
        "Цены продажи за 1 шт.:",
        "• ⚪️ Common — <b>5 💰</b> | 🟢 Uncommon — <b>15 💰</b>",
        "• 🟣 Epic — <b>50 💰</b> | 🟡 Legendary — <b>200 💰</b> | 🔴 Mythic — <b>500 💰</b>",
        "",
        "🛡 <i>Карты в колоде, на стенде, ✨ Shiny, 🦠 Infected, с 🧬 Трейтом и с ✍️ Сигной НЕ продаются массово!</i>",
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

        rows.append([InlineKeyboardButton(text=f"🧬 Трейт ({fmt_trait_short(item.get('trait'))})", callback_data=f"c:tr:{inv_id}:{flt}:{page}")])
        u_card_v = await db.get_user(uid)
        books_cnt = int((u_card_v or {}).get("xp_books", 0))
        v45_card_row: List[InlineKeyboardButton] = []
        if int(item["level"]) < MAX_CARD_LEVEL:
            v45_card_row.append(InlineKeyboardButton(text=f"📘 +500 XP ({books_cnt})", callback_data=f"c:xpb:{inv_id}:{flt}:{page}"))
        if item["equip_slot"] == 0:
            v45_card_row.append(InlineKeyboardButton(text=f"♻️ В Пыль (+{calc_card_dust(item)}✨)", callback_data=f"c:sm:{inv_id}:{flt}:{page}"))
        if v45_card_row:
            rows.append(v45_card_row)
        is_lck = bool(item.get("is_locked"))
        rows.append([InlineKeyboardButton(text="🔓 Снять замок" if is_lck else "🔒 Защитить замком", callback_data=f"c:lck:{inv_id}:{flt}:{page}")])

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


# -------------------- 🧬 МЕНЮ КРУТКИ ТРЕЙТОВ (28 ТРЕЙТОВ + ЗАЩИТА РЕДКИХ) --------------------

# -------------------- 🧬 ХАБ «ТРЕЙТЫ» (ОТДЕЛЬНАЯ КНОПКА МЕНЮ) И КРУТКА --------------------

async def render_traits_hub(target: Message | CallbackQuery, uid: int, flt: str = "deck", page: int = 0):
    """Отдельный раздел «🧬 Трейты» из главного меню: выбор юнита, крутка и справочник 28 трейтов."""
    u = await db.get_user(uid)
    inv_all = [c for c in await db.get_inventory(uid) if not c.get("market_id")]
    if flt == "deck":
        pool = [c for c in inv_all if c["equip_slot"] > 0]
        if not pool and inv_all:
            flt = "all"
            pool = inv_all
    elif flt == "has":
        pool = [c for c in inv_all if c.get("trait")]
    else:
        pool = inv_all

    pool.sort(
        key=lambda x: (
            1 if x["equip_slot"] > 0 else 0,
            1 if x.get("trait") else 0,
            get_rarity(x["rarity"])["weight"],
            x["is_shiny"],
            x["level"],
        ),
        reverse=True,
    )

    per = 8
    tp = max(1, (len(pool) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    chunk = pool[page * per : (page + 1) * per]
    roll_gems = cfg_int("trait_roll_gems")
    tokens = int(u.get("trait_tokens", 0))
    flt_lbl = {"deck": "🛡 Колода", "all": "🎒 Все карты", "has": "🧬 С трейтом"}.get(flt, "Все")

    lines = [
        f"🧬 <b>МАСТЕРСКАЯ ТРЕЙТОВ — {flt_lbl} ({page + 1}/{tp})</b>",
        f"💎 Gems: <b>{u['gems']:,}</b> | 🧬 Токены: <b>{tokens}</b> | Цена: <b>{roll_gems} 💎</b> или <b>1 🧬</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"<i>Нажмите на юнита, чтобы выкрутить один из {len(TRAITS)} трейтов (x1 / x5 / x10 с Авто-стопом, до 🌌 Singularity 0.05% & 👑 Sovereign 0.01%)!</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• 🛡 Колода •" if flt == "deck" else "🛡 Колода", callback_data="trh:hub:deck:0"),
        InlineKeyboardButton(text="• 🎒 Все •" if flt == "all" else "🎒 Все", callback_data="trh:hub:all:0"),
        InlineKeyboardButton(text="• 🧬 С трейтом •" if flt == "has" else "🧬 С трейтом", callback_data="trh:hub:has:0"),
    ]]

    if not chunk:
        lines.append("<i>Нет подходящих карт в этом фильтре.</i>")
    else:
        for idx, c in enumerate(chunk, page * per + 1):
            r_ico = get_rarity(c["rarity"])["emoji"]
            slot_s = f"✅#{c['equip_slot']} " if c["equip_slot"] > 0 else ""
            tr_obj = get_trait(c.get("trait"))
            tr_txt = f"{tr_obj['emoji']} <b>{esc(tr_obj['name'])}</b>" if tr_obj else "<i>нет</i>"
            lines.append(f"{idx}. {slot_s}{r_ico} <b>{esc(c['name'])}</b>{fmt_serial(c)} [Lvl.{c['level']}] — {tr_txt}")
            btn_tr = f" [{tr_obj['emoji']}{tr_obj['name'][:10]}]" if tr_obj else " [Нет]"
            rows.append([
                InlineKeyboardButton(
                    text=f"{idx}. {r_ico} {c['name'][:15]}{btn_tr}",
                    callback_data=f"trh:pick:{c['inv_id']}:{flt}:{page}",
                )
            ])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"trh:hub:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"trh:hub:{flt}:{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton(text=f"📋 Все {len(TRAITS)} трейтов и шансы", callback_data=f"trh:all28:{flt}:{page}")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(MenuBtnFilter("traits"))
@router.message(Command("traits"))
async def menu_traits(m: Message, state: FSMContext):
    await state.clear()
    await render_traits_hub(m, m.from_user.id, "deck", 0)


@router.callback_query(F.data.startswith("trh:hub:"))
async def cb_trh_hub(cb: CallbackQuery):
    _, _, flt, p = cb.data.split(":")
    await render_traits_hub(cb, cb.from_user.id, flt, int(p))
    await cb.answer()


@router.callback_query(F.data.startswith("trh:pick:"))
async def cb_trh_pick(cb: CallbackQuery):
    _, _, iid_s, flt, p = cb.data.split(":")
    await render_trait_reroll_menu(cb, cb.from_user.id, int(iid_s), f"trh_{flt}", int(p), confirm_rare=False)
    await cb.answer()


@router.callback_query(F.data.startswith("trh:all28:"))
async def cb_trh_all28(cb: CallbackQuery):
    _, _, flt, p = cb.data.split(":")
    u = await db.get_user(cb.from_user.id)
    t_luck = float(get_user_tree_bonuses(u)["trait_luck"])
    probs = get_trait_probs(t_luck)
    hdr = f"🧬 <b>ВСЕ {len(TRAITS)} ТРЕЙТОВ И ШАНСЫ</b>" + (f" (🍀 x{t_luck})" if t_luck > 1.0 else "")
    lines = [hdr, "━━━━━━━━━━━━━━━━━━"]
    for k, t in TRAITS.items():
        lines.append(f"{t['emoji']} <b>{esc(t['name'])}</b> ({fmt_pct(probs[k])}%) — <i>{esc(t['desc'])}</i>")
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 В Мастерскую трейтов", callback_data=f"trh:hub:{flt}:{p}")]])
    await render_view(cb, "\n".join(lines), kb)
    await cb.answer()



async def render_trait_reroll_menu(
    target: Message | CallbackQuery,
    uid: int,
    inv_id: int,
    flt: str,
    page: int,
    confirm_rare: bool = False,
    batch_log: Optional[List[str]] = None,
):
    item = await db.get_inv_item(inv_id)
    if not item or item["user_id"] != uid or item.get("market_id"):
        if flt.startswith("trh_"):
            await render_traits_hub(target, uid, flt[4:], 0)
        else:
            await render_inventory(target, uid, "all", 0)
        return
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    t_luck = float(tb["trait_luck"])
    cur_tr = get_trait(item.get("trait"))
    roll_gems = cfg_int("trait_roll_gems")
    tokens = int(u.get("trait_tokens", 0))
    p_ep = int(u.get("trait_pity_epic", 0))
    p_lg = int(u.get("trait_pity_leg", 0))
    stop_tier = str(u.get("trait_stop_tier") or "legendary")
    stop_lbl = dict(TRAIT_STOP_OPTIONS).get(stop_tier, "🟡 Legendary+")

    cur_txt = f"{cur_tr['emoji']} <b>{esc(cur_tr['name'])}</b> ({cur_tr['chance']}%)\n   └ <i>{esc(cur_tr['desc'])}</i>" if cur_tr else "<i>Нет трейта</i>"
    luck_line = f" | 🍀 Trait Luck: <b>x{t_luck}</b>" if t_luck > 1.0 else ""
    warn = "\n⚠️ <b>ВНИМАНИЕ!</b> У карты редкий трейт! Нажмите повторно для подтверждения перекрутки." if confirm_rare else ""
    log_blk = ("\n\n🎲 <b>Итог серии круток:</b>\n" + "\n".join(batch_log)) if batch_log else ""

    txt = (
        f"🧬 <b>КРУТКА ТРЕЙТА — {esc(item['name'])}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Текущий трейт: {cur_txt}\n\n"
        f"💎 Гемы: <b>{u['gems']:,}</b> | 🧬 Токены: <b>{tokens}</b>{luck_line}\n"
        f"🎯 Пити: 🟣 Epic+ <b>{p_ep}/{TRAIT_PITY_EPIC_LIMIT}</b> | 🟡 Leg+ <b>{p_lg}/{TRAIT_PITY_LEG_LIMIT}</b>\n"
        f"Цена 1 крутки: <b>{roll_gems} 💎</b> или <b>1 🧬 Токен</b>\n"
        f"🛑 Авто-стоп (для x5/x10): <b>{stop_lbl}</b> <i>(остаток не списывается!)</i>"
        f"{warn}{log_blk}"
    )
    flag = "1" if confirm_rare else "0"
    rows: List[List[InlineKeyboardButton]] = []
    if tokens > 0:
        if confirm_rare:
            rows.append([InlineKeyboardButton(text="⚠️ ПОДТВЕРДИТЬ: 🧬 Токен x1", callback_data=f"trr:go:{inv_id}:tok:1:1:{flt}:{page}")])
        else:
            t_row = [InlineKeyboardButton(text="🧬 x1 (1🧬)", callback_data=f"trr:go:{inv_id}:tok:1:{flag}:{flt}:{page}")]
            if tokens >= 2:
                t_row.append(InlineKeyboardButton(text=f"x5 ({min(5, tokens)}🧬)", callback_data=f"trr:go:{inv_id}:tok:5:{flag}:{flt}:{page}"))
            if tokens >= 6:
                t_row.append(InlineKeyboardButton(text=f"x10 ({min(10, tokens)}🧬)", callback_data=f"trr:go:{inv_id}:tok:10:{flag}:{flt}:{page}"))
            rows.append(t_row)
    if confirm_rare:
        rows.append([InlineKeyboardButton(text=f"⚠️ ПОДТВЕРДИТЬ: 💎 x1 ({roll_gems}💎)", callback_data=f"trr:go:{inv_id}:gem:1:1:{flt}:{page}")])
    else:
        rows.append([
            InlineKeyboardButton(text=f"💎 x1 ({roll_gems})", callback_data=f"trr:go:{inv_id}:gem:1:{flag}:{flt}:{page}"),
            InlineKeyboardButton(text=f"x5 ({roll_gems * 5})", callback_data=f"trr:go:{inv_id}:gem:5:{flag}:{flt}:{page}"),
            InlineKeyboardButton(text=f"x10 ({roll_gems * 10})", callback_data=f"trr:go:{inv_id}:gem:10:{flag}:{flt}:{page}"),
        ])
    rows.append([
        InlineKeyboardButton(text=f"🛑 Авто-стоп: {stop_lbl}", callback_data=f"trr:stop:{inv_id}:{flt}:{page}"),
        InlineKeyboardButton(text=f"📋 Все {len(TRAITS)} трейтов", callback_data=f"trr:list:{inv_id}:{flt}:{page}"),
    ])
    if flt.startswith("trh_"):
        rows.append([InlineKeyboardButton(text="🔙 К выбору карты", callback_data=f"trh:hub:{flt[4:]}:{page}")])
    else:
        rows.append([InlineKeyboardButton(text="🔙 К карте", callback_data=f"c:v:{inv_id}:{flt}:{page}")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))



@router.callback_query(F.data.startswith("trr:stop:"))
async def cb_trr_stop(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    uid = cb.from_user.id
    u = await db.get_user(uid)
    cur = str(u.get("trait_stop_tier") or "legendary")
    keys = [k for k, _ in TRAIT_STOP_OPTIONS]
    nxt = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else "legendary"
    await db.update_user(uid, trait_stop_tier=nxt)
    lbl = dict(TRAIT_STOP_OPTIONS)[nxt]
    await cb.answer(f"🛑 Авто-стоп: {lbl}!", show_alert=False)
    await render_trait_reroll_menu(cb, uid, int(iid_s), flt, int(p_s), confirm_rare=False)




@router.callback_query(F.data.startswith("c:tr:"))
async def cb_c_trait(cb: CallbackQuery):
    _, _, iid, flt, p = cb.data.split(":")
    await render_trait_reroll_menu(cb, cb.from_user.id, int(iid), flt, int(p), confirm_rare=False)
    await cb.answer()


@router.callback_query(F.data.startswith("trr:list:"))
async def cb_trr_list(cb: CallbackQuery):
    _, _, iid, flt, p = cb.data.split(":")
    u = await db.get_user(cb.from_user.id)
    t_luck = float(get_user_tree_bonuses(u)["trait_luck"])
    probs = get_trait_probs(t_luck)
    hdr = f"🧬 <b>ВСЕ {len(TRAITS)} ТРЕЙТОВ И ШАНСЫ</b>" + (f" (🍀 x{t_luck})" if t_luck > 1.0 else "")
    lines = [hdr, "━━━━━━━━━━━━━━━━━━"]
    for k, t in TRAITS.items():
        lines.append(f"{t['emoji']} <b>{esc(t['name'])}</b> ({fmt_pct(probs[k])}%) — <i>{esc(t['desc'])}</i>")
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 К крутке", callback_data=f"c:tr:{iid}:{flt}:{p}")]])
    await render_view(cb, "\n".join(lines), kb)
    await cb.answer()


@router.callback_query(F.data.startswith("trr:go:"))
async def cb_trr_go(cb: CallbackQuery):
    uid = cb.from_user.id
    locks = get_ctx().user_trait_locks
    tlock = locks.get(uid)
    if tlock is None:
        tlock = asyncio.Lock()
        locks[uid] = tlock
    if tlock.locked():
        await cb.answer("⏳ Крутка уже выполняется, подождите секунду!", show_alert=False)
        return

    async with tlock:
        parts = cb.data.split(":")
        if len(parts) == 8:
            _, _, iid_s, pay_mode, cnt_s, confirmed, flt, p_s = parts
            want_cnt = max(1, min(10, int(cnt_s)))
        else:
            _, _, iid_s, pay_mode, confirmed, flt, p_s = parts
            want_cnt = 1
        iid, page = int(iid_s), int(p_s)
        item = await db.get_inv_item(iid)
        if not item or item["user_id"] != uid or item.get("market_id"):
            await cb.answer("Карта недоступна.", show_alert=True)
            return

        u = await db.get_user(uid)
        stop_tier = str(u.get("trait_stop_tier") or "legendary")
        stop_rank = TRAIT_TIER_RANK.get(stop_tier, 5)

        cur_tr = get_trait(item.get("trait"))
        if cur_tr and TRAIT_TIER_RANK.get(cur_tr["tier"], 0) >= min(5, stop_rank) and confirmed != "1":
            await render_trait_reroll_menu(cb, uid, iid, flt, page, confirm_rare=True)
            await cb.answer("⚠️ У карты редкий трейт! Подтвердите перекрутку.", show_alert=True)
            return

        tb = get_user_tree_bonuses(u)
        t_luck = float(tb["trait_luck"])
        roll_gems = max(1, cfg_int("trait_roll_gems"))
        p_ep = int(u.get("trait_pity_epic", 0))
        p_lg = int(u.get("trait_pity_leg", 0))

        if pay_mode == "tok":
            avail = int(u.get("trait_tokens", 0))
            if avail <= 0:
                await cb.answer("Нет 🧬 Токенов трейтов!", show_alert=True)
                return
            max_rolls = min(want_cnt, avail)
        else:
            avail_g = int(u.get("gems", 0))
            if avail_g < roll_gems:
                await cb.answer(f"Недостаточно гемов! Нужно минимум {roll_gems} 💎.", show_alert=True)
                return
            max_rolls = min(want_cnt, avail_g // roll_gems)

        rolled: List[Tuple[str, str]] = []
        stopped_early = False
        for _ in range(max_rolls):
            rk, p_ep, p_lg, ptag = roll_trait_with_pity(t_luck, p_ep, p_lg)
            rolled.append((rk, ptag))
            if want_cnt > 1 and TRAIT_TIER_RANK.get(TRAITS[rk]["tier"], 0) >= stop_rank:
                stopped_early = True
                break

        used = len(rolled)
        if pay_mode == "tok":
            await db.add_trait_tokens(uid, -used)
            spent_s = f"{used} 🧬"
        else:
            await db.add_gems(uid, -(used * roll_gems))
            spent_s = f"{used * roll_gems:,} 💎"

        await db.update_user(uid, trait_pity_epic=p_ep, trait_pity_leg=p_lg)
        best_key, best_ptag = (
            max(rolled, key=lambda x: (TRAIT_TIER_RANK.get(TRAITS[x[0]]["tier"], 0), -float(TRAITS[x[0]]["chance"])))
            if want_cnt > 1
            else rolled[-1]
        )
        await db.set_inv_trait(iid, best_key)
        bt = TRAITS[best_key]

        if want_cnt == 1:
            p_note = f" [{best_ptag}]" if best_ptag else ""
            await cb.answer(f"🧬 Выпал: {bt['emoji']} {bt['name']} ({bt['desc']}){p_note}", show_alert=True)
            await render_trait_reroll_menu(cb, uid, iid, flt, page, confirm_rare=False)
            return

        log_lines = [
            f"{i}. {TRAITS[k]['emoji']} <b>{esc(TRAITS[k]['name'])}</b>" + (f" <i>({pt})</i>" if pt else "")
            for i, (k, pt) in enumerate(rolled, 1)
        ]
        saved_cnt = want_cnt - used
        if stopped_early:
            log_lines.append(f"🛑 <b>АВТО-СТОП на {used}-й крутке!</b> Потрачено {spent_s} (сэкономлено {saved_cnt} крут.)")
        else:
            log_lines.append(f"✅ Оставлен лучший: {bt['emoji']} <b>{esc(bt['name'])}</b> (потрачено {spent_s})")

        await cb.answer(f"🧬 Итог ({used} крут.): {bt['emoji']} {bt['name']}!", show_alert=stopped_early)
        await render_trait_reroll_menu(cb, uid, iid, flt, page, confirm_rare=False, batch_log=log_lines)





# -------------------- 📖 ИНДЕКС КАРТ (С УЧЁТОМ DOUBLE LUCKY И АЛТАРЯ КЛАНА) --------------------

async def render_index(target: Message | CallbackQuery, uid: int, page: int = 0):
    raw_cards = await db.list_cards()
    all_cards = [c for c in raw_cards if not int(c.get("hide_from_index") or 0) and str(c.get("faction") or "").lower() != "alliance"]
    if not all_cards:
        await render_view(
            target,
            "📖 <b>INDEX КАРТ</b>\n━━━━━━━━━━━━━━━━━━━━━━━━\n<i>В базе пока нет ни одного юнита.</i>",
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🛡 Колода", callback_data="eq:home")]]),
        )
        return

    discovered = (await db.get_discovered_ids(uid)) & {c["id"] for c in all_cards}
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    gp_lucky = 2.0 if has_lucky2 else 1.0
    _, _, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_crate_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky, c_bon["crate_luck_add"])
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
    for zobj in get_hq_zones(active_only=True):
        zk, ztitle = zobj["zone_key"], zobj["title"]
        for st in await db.list_hq_stages(zk):
            rcid = int(st.get("reward_card_id") or 0)
            if rcid > 0:
                dlbl = HQ_DIFFS.get(st["diff"], (st["diff"], 0))[0].split()[-1]
                ch = fmt_pct(float(st["infect_chance"]))
                special_sources.setdefault(rcid, []).append(f"{ztitle} {dlbl} ({ch}%)")
    if cfg_str("tg_enabled") == "1":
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
            + (" (вкл. 🎫 Double Lucky)" if has_lucky2 else "")
            + (f" (+{c_bon['crate_luck_add']} 🏰)" if c_bon["crate_luck_add"] > 0 else "")
            + "\n"
        )

    for idx, c in enumerate(chunk, page * per + 1):
        ex_t, ex_s, ex_i = await db.get_card_exist_stats(c["id"])
        r = get_rarity(c["rarity"])
        classes = parse_card_classes(c["class_type"])
        c_ico = format_classes_icons(classes)
        c_lbl = format_classes_label(classes)
        eff_inf = calc_infect_chance(float(r["infect_chance"]), r_inf + c_bon["infect_bonus_pct"], eff_inf_mult)

        mut_parts = []
        if ex_s > 0:
            mut_parts.append(f"✨ Shiny: {ex_s}")
        if ex_i > 0:
            mut_parts.append(f"🦠 Infected: {ex_i}")
        mut_str = f" ({', '.join(mut_parts)})" if mut_parts else ""

        src_parts = []
        if not c["hide_from_ai"] and is_capture_enabled():
            src_parts.append(f"{get_capture_meta()['emoji']} {get_capture_meta()['name']}: {fmt_pct(eff_inf)}%")
        if c["id"] in special_sources:
            _sp_ico = (get_capture_meta()["emoji"] + " ") if is_capture_enabled() else "🗺 "
            src_parts.append(_sp_ico + ", ".join(special_sources[c["id"]][:2]))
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


@router.message(MenuBtnFilter("deck"))
async def menu_deck(m: Message, state: FSMContext):
    await state.clear()
    await render_deck(m, m.from_user.id)


@router.message(MenuBtnFilter("inv"))
async def menu_inventory(m: Message, state: FSMContext):
    await state.clear()
    await render_inventory(m, m.from_user.id, "all", 0)


@router.message(MenuBtnFilter("index"))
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
    if it.get("is_locked"):
        await cb.answer("🔒 Карта защищена замком! Сначала снимите замок.", show_alert=True)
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
    if it.get("is_locked"):
        await cb.answer("🔒 Карта защищена замком! Сначала снимите замок.", show_alert=True)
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
        f"<i>После продажи вы получите <b>{100 - comm}%</b>.</i>",
        reply_markup=fsm_cancel_kb(),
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
# 7. 🏰 КЛАНЫ (8 АПГРЕЙДОВ, 4 БУСТА, КАЗНА) И 🔥 КЛАНОВЫЕ ВОЙНЫ (ТОП-10 + ВЕХИ)
# ==============================================================================

def _clan_role_label(role: str) -> str:
    return {"leader": "👑 Лидер", "officer": "⭐️ Офицер", "member": "👤 Участник"}.get(role, "👤 Участник")


async def _award_clan_war_cp_with_traits(uid: int, base_cp: int, deck: Optional[List[Dict[str, Any]]] = None) -> int:
    """Начисляет CP в Клановую Войну с учётом трейта 🟣 Tactician (+25% CP за каждого в колоде)."""
    if base_cp <= 0:
        return 0
    bonus_pct = 0.0
    if deck:
        for c in deck:
            tr = get_trait(c.get("trait"))
            if tr and tr.get("cp_pct"):
                bonus_pct += float(tr["cp_pct"])
    final_cp = max(1, int(round(base_cp * (1.0 + bonus_pct / 100.0))))
    added = await db.add_clan_war_cp(uid, final_cp)
    return final_cp if added else 0


async def render_clan_hub(target: Message | CallbackQuery, uid: int):
    clan = await db.get_user_clan(uid)
    if not clan:
        top_clans = await db.list_clans(order_by="war_cp", limit=10)
        c_coins, c_gems = cfg_int("clan_create_coins"), cfg_int("clan_create_gems")
        lines = [
            "🏰 <b>КЛАНЫ И КЛАНОВЫЕ ВОЙНЫ</b>",
            "━━━━━━━━━━━━━━━━━━",
            "Вы пока не состоите в клане. Вступите в существующий или создайте свой!",
            f"• Создание клана: <b>{c_coins:,} 💰</b> или <b>{c_gems:,} 💎</b>",
            "• 8 зданий (до 10 ур.): места, 💰 монеты, 💎 гемы, 🦠 инфект, 🍀 удача, ⭐ XP, ⚔️ статы, 👹 Босс!",
            "• 🔥 Еженедельные Клановые Войны с наградами для Топ-10 + 4 личные вехи!\n",
            "🏆 <b>Топ активных кланов недели:</b>",
        ]
        rows: List[List[InlineKeyboardButton]] = [
            [
                InlineKeyboardButton(text="➕ Создать клан", callback_data="cl:create"),
                InlineKeyboardButton(text="🔎 Поиск по [TAG]", callback_data="cl:search"),
            ],
            [InlineKeyboardButton(text="🔥 Таблица Клановых Войн", callback_data="cl:war")],
        ]
        if not top_clans:
            lines.append("<i>Кланов пока нет — создайте первый!</i>")
        else:
            for idx, c in enumerate(top_clans[:8], 1):
                bon = calc_clan_bonuses(c)
                lock_ico = "🔓" if c["open_join"] else "🔒"
                lines.append(
                    f"{idx}. {lock_ico} [<code>{esc(c['tag'])}</code>] <b>{esc(c['name'])}</b> — "
                    f"🔥<b>{c['war_cp']} CP</b> | 👥 {c['members_cnt']}/{bon['max_members']}"
                )
                rows.append([
                    InlineKeyboardButton(
                        text=f"{lock_ico} [{c['tag']}] {c['name'][:16]} ({c['members_cnt']}/{bon['max_members']})",
                        callback_data=f"cl:view:{c['id']}",
                    )
                ])
        rows.append([InlineKeyboardButton(text="🔙 В Мультиплеер", callback_data="mp:hub")])
        await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))
        return

    bon = calc_clan_bonuses(clan)
    role = clan.get("member_role", "member")
    members = await db.get_clan_members(clan["id"])
    reqs = await db.list_clan_requests(clan["id"]) if role in ("leader", "officer") else []
    now = int(time.time())
    boosts_raw = parse_clan_boosts(clan.get("boosts_json"))
    act_lines = [
        f"{CLAN_BOOSTS[bk][0]} ({fmt_time_left(boosts_raw[bk] - now)})"
        for bk in bon["active_boosts"]
        if bk in CLAN_BOOSTS
    ]
    boost_txt = ", ".join(act_lines) if act_lines else "нет"
    ups = bon["upgrades"]
    tot_lvl = sum(ups.values())

    lines = [
        f"🏰 <b>[{esc(clan['tag'])}] {esc(clan['name'])}</b>",
        f"<i>{esc(clan['description'])}</i>" if clan.get("description") else "",
        "━━━━━━━━━━━━━━━━━━",
        f"👤 Ваша роль: <b>{_clan_role_label(role)}</b> | Ваш вклад CP: <b>{clan.get('member_cp', 0):,}</b>",
        f"👥 Участники: <b>{len(members)}/{bon['max_members']}</b> | Вход: <b>{'🔓 Открыт' if clan['open_join'] else '🔒 По заявкам'}</b>",
        f"💰 Казна: <b>{clan['coins']:,} 💰</b> | <b>{clan['gems']:,} 💎</b>",
        f"🔥 Клановая Война (неделя): <b>{clan['war_cp']:,} CP</b>",
        f"🏗 Сумма уровней зданий: <b>{tot_lvl}/80</b>",
        f"⚡ Активные бусты: <b>{boost_txt}</b>",
        "",
        "✨ <b>Пассивные бонусы клана:</b>",
        f"• 💰 Монеты: <b>x{bon['coins_mult']:.3g}</b> | 💎 Gems: <b>+{bon['gem_ch_add']:.0f}% шанс</b> | 🍀 Luck: <b>+{bon['crate_luck_add']}</b>",
        f"• 🦠 Инфект: <b>+{bon['infect_bonus_pct']:.1f}%</b> | ⭐ XP: <b>x{bon['xp_mult']:.2f}</b> | ⚔️ Статы: <b>+{int(round((bon['combat_stat_mult'] - 1) * 100))}%</b>",
        f"• 👹 Урон по Боссу: <b>x{bon['boss_dmg_mult']:.3g}</b> (КД x{bon['boss_cd_mult']:.2f})",
    ]
    rows = [
        [
            InlineKeyboardButton(text="🏗 Апгрейды (8)", callback_data="cl:ups"),
            InlineKeyboardButton(text="⚡ Клан-бусты", callback_data="cl:boosts"),
        ],
        [
            InlineKeyboardButton(text="🔥 Клан-Война и Вехи", callback_data="cl:war"),
            InlineKeyboardButton(text="💰 Пополнить казну", callback_data="cl:donate"),
        ],
        [
            InlineKeyboardButton(text=f"👥 Участники ({len(members)})", callback_data="cl:mems:0"),
            InlineKeyboardButton(text=f"📩 Заявки ({len(reqs)})", callback_data="cl:reqs") if role in ("leader", "officer") else InlineKeyboardButton(text="🔄 Обновить", callback_data="cl:home"),
        ],
    ]
    if role == "leader":
        rows.append([
            InlineKeyboardButton(text="🔓/🔒 Тип входа", callback_data="cl:tgl_open"),
            InlineKeyboardButton(text="✏️ Описание", callback_data="cl:desc"),
        ])
    rows.append([
        InlineKeyboardButton(text="🚪 Распустить клан" if role == "leader" else "🚪 Выйти из клана", callback_data="cl:leave_ask"),
        InlineKeyboardButton(text="🔙 В Мультиплеер", callback_data="mp:hub"),
    ])
    await render_view(target, "\n".join(x for x in lines if x != ""), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(F.text == "🏰 Кланы")
@router.message(Command("clan", "clans"))
async def menu_clans(m: Message, state: FSMContext, is_admin: bool):
    await state.clear()
    await m.answer(
        "🏰 Раздел <b>Кланы</b> перенесён в «<b>🌐 Мультиплеер</b>» (только там они теперь доступны)!\n"
        "🧬 В главном меню теперь отдельная кнопка «<b>🧬 Трейты</b>» — клавиатура обновлена!",
        reply_markup=main_reply_kb(is_admin),
    )



@router.callback_query(F.data == "cl:home")
async def cb_cl_home(cb: CallbackQuery):
    await render_clan_hub(cb, cb.from_user.id)
    await cb.answer()


# --- Создание клана ---

@router.callback_query(F.data == "cl:create")
async def cb_cl_create(cb: CallbackQuery, state: FSMContext):
    if await db.get_user_clan(cb.from_user.id):
        await cb.answer("Вы уже состоите в клане!", show_alert=True)
        return
    await state.set_state(ClanFSM.create_name)
    await cb.message.answer(
        "🏰 <b>СОЗДАНИЕ КЛАНА (Шаг 1/3)</b>\n"
        "Введите <b>название клана</b> (от 3 до 24 символов):",
        reply_markup=fsm_cancel_kb(),
    )
    await cb.answer()


@router.message(ClanFSM.create_name)
async def fsm_cl_name(m: Message, state: FSMContext):
    nm = (m.text or "").strip()
    if not (3 <= len(nm) <= 24):
        await m.answer("❌ Название должно быть от 3 до 24 символов.")
        return
    await state.update_data(name=nm)
    await state.set_state(ClanFSM.create_tag)
    await m.answer(
        "🏷 <b>Шаг 2/3: Тег клана [TAG]</b>\n"
        "Введите уникальный тег (2–5 латинских букв/цифр, напр. <code>GSQ</code> или <code>TITAN</code>):",
        reply_markup=fsm_cancel_kb(),
    )


@router.message(ClanFSM.create_tag)
async def fsm_cl_tag(m: Message, state: FSMContext):
    tag = re.sub(r"[^A-Za-z0-9]", "", (m.text or "").strip()).upper()
    if not (2 <= len(tag) <= 5):
        await m.answer("❌ Тег должен содержать 2–5 латинских букв/цифр.")
        return
    if await db.find_clan_by_tag(tag):
        await m.answer(f"❌ Тег [<code>{tag}</code>] уже занят! Введите другой:")
        return
    await state.update_data(tag=tag)
    await state.set_state(ClanFSM.create_desc)
    await m.answer(
        "📝 <b>Шаг 3/3: Описание клана</b>\n"
        "Введите короткое описание (до 120 символов, или <code>-</code> чтобы пропустить):",
        reply_markup=fsm_cancel_kb(),
    )


@router.message(ClanFSM.create_desc)
async def fsm_cl_desc(m: Message, state: FSMContext):
    raw = (m.text or "").strip()
    desc = "" if raw == "-" else raw[:120]
    await state.update_data(desc=desc)
    d = await state.get_data()
    c_coins, c_gems = cfg_int("clan_create_coins"), cfg_int("clan_create_gems")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=f"💰 Оплатить {c_coins:,} монет", callback_data="cl:mk:coins"),
            InlineKeyboardButton(text=f"💎 Оплатить {c_gems:,} Gems", callback_data="cl:mk:gems"),
        ],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")],
    ])
    await m.answer(
        f"🏰 <b>ПОДТВЕРЖДЕНИЕ СОЗДАНИЯ КЛАНА</b>\n"
        f"• Название: <b>{esc(d['name'])}</b>\n"
        f"• Тег: [<code>{esc(d['tag'])}</code>]\n"
        f"• Описание: <i>{esc(desc or '—')}</i>\n\n"
        f"Выберите способ оплаты:",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("cl:mk:"))
async def cb_cl_make(cb: CallbackQuery, state: FSMContext):
    pay = cb.data.split(":")[2]
    d = await state.get_data()
    await state.clear()
    if not d.get("name") or not d.get("tag"):
        await cb.answer("Сессия создания истекла — начните заново.", show_alert=True)
        return
    ok, msg, _ = await db.create_clan(cb.from_user.id, d["name"], d["tag"], d.get("desc", ""), pay)
    await cb.answer(msg, show_alert=True)
    await render_clan_hub(cb, cb.from_user.id)


# --- Поиск и просмотр чужого клана ---

@router.callback_query(F.data == "cl:search")
async def cb_cl_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(ClanFSM.search_tag)
    await cb.message.answer("🔎 Введите <b>[TAG]</b> или часть названия клана:", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(ClanFSM.search_tag)
async def fsm_cl_search(m: Message, state: FSMContext):
    await state.clear()
    q = (m.text or "").strip().strip("[]")
    if not q:
        return
    clan = await db.find_clan_by_tag(q)
    if not clan:
        all_c = await db.list_clans(limit=50)
        clan = next((c for c in all_c if q.lower() in c["name"].lower() or q.lower() == c["tag"].lower()), None)
    if not clan:
        await m.answer("❌ Клан не найден.")
        return
    await _render_clan_public_view(m, m.from_user.id, clan["id"])


async def _render_clan_public_view(target: Message | CallbackQuery, uid: int, clan_id: int):
    clan = await db.get_clan(clan_id)
    if not clan:
        await render_clan_hub(target, uid)
        return
    bon = calc_clan_bonuses(clan)
    members = await db.get_clan_members(clan_id)
    my_clan = await db.get_user_clan(uid)
    tot_lvl = sum(bon["upgrades"].values())
    leader = next((m for m in members if m["role"] == "leader"), None)
    txt = (
        f"🏰 <b>[{esc(clan['tag'])}] {esc(clan['name'])}</b>\n"
        f"<i>{esc(clan['description'])}</i>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👑 Лидер: {fmt_user(leader) if leader else '—'}\n"
        f"👥 Участники: <b>{len(members)}/{bon['max_members']}</b> | Вход: <b>{'🔓 Открыт' if clan['open_join'] else '🔒 По заявкам'}</b>\n"
        f"🔥 Очки Клан-Войны: <b>{clan['war_cp']:,} CP</b> | 🏗 Здания: <b>{tot_lvl}/80</b>"
    )
    rows: List[List[InlineKeyboardButton]] = []
    if not my_clan:
        btn_txt = "✅ Вступить в клан" if clan["open_join"] else "📩 Подать заявку"
        rows.append([InlineKeyboardButton(text=btn_txt, callback_data=f"cl:join:{clan_id}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="cl:home")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("cl:view:"))
async def cb_cl_view(cb: CallbackQuery):
    await _render_clan_public_view(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("cl:join:"))
async def cb_cl_join(cb: CallbackQuery):
    ok, msg = await db.join_clan(cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer(msg, show_alert=True)
    await render_clan_hub(cb, cb.from_user.id)


# --- Казна клана ---

@router.callback_query(F.data == "cl:donate")
async def cb_cl_donate(cb: CallbackQuery):
    clan = await db.get_user_clan(cb.from_user.id)
    if not clan:
        await cb.answer("Вы не в клане.", show_alert=True)
        return
    u = await db.get_user(cb.from_user.id)
    txt = (
        f"💰 <b>КАЗНА КЛАНА [{esc(clan['tag'])}]</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"В казне: <b>{clan['coins']:,} 💰</b> | <b>{clan['gems']:,} 💎</b>\n"
        f"У вас: <b>{u['coins']:,} 💰</b> | <b>{u['gems']:,} 💎</b>\n"
        f"Ваш вклад: <b>{clan.get('member_donated_coins', 0):,} 💰</b> | <b>{clan.get('member_donated_gems', 0):,} 💎</b>\n\n"
        f"👇 Выберите взнос (или введите свою сумму):"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="+500 💰", callback_data="cl:don:coins:500"),
            InlineKeyboardButton(text="+2 000 💰", callback_data="cl:don:coins:2000"),
            InlineKeyboardButton(text="+5 000 💰", callback_data="cl:don:coins:5000"),
        ],
        [
            InlineKeyboardButton(text="+25 💎", callback_data="cl:don:gems:25"),
            InlineKeyboardButton(text="+100 💎", callback_data="cl:don:gems:100"),
            InlineKeyboardButton(text="+250 💎", callback_data="cl:don:gems:250"),
        ],
        [
            InlineKeyboardButton(text="✏️ Своя сумма 💰", callback_data="cl:donask:coins"),
            InlineKeyboardButton(text="✏️ Своя сумма 💎", callback_data="cl:donask:gems"),
        ],
        [InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")],
    ])
    await render_view(cb, txt, kb)
    await cb.answer()


@router.callback_query(F.data.startswith("cl:don:"))
async def cb_cl_don_quick(cb: CallbackQuery):
    _, _, cur, amt_s = cb.data.split(":")
    ok, msg = await db.donate_to_clan(cb.from_user.id, cur, int(amt_s))
    await cb.answer(msg, show_alert=True)
    if ok:
        await cb_cl_donate(cb)


@router.callback_query(F.data.startswith("cl:donask:"))
async def cb_cl_don_ask(cb: CallbackQuery, state: FSMContext):
    cur = cb.data.split(":")[2]
    await state.set_state(ClanFSM.donate_amt)
    await state.update_data(cur=cur)
    ico = "💎 Gems" if cur == "gems" else "💰 Монет"
    await cb.message.answer(f"💰 Введите сумму <b>{ico}</b> для взноса в казну клана:", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(ClanFSM.donate_amt)
async def fsm_cl_don_amt(m: Message, state: FSMContext):
    cur = (await state.get_data()).get("cur", "coins")
    await state.clear()
    try:
        amt = int((m.text or "").strip())
        if amt <= 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ Введите положительное число.")
        return
    _, msg = await db.donate_to_clan(m.from_user.id, cur, amt)
    await m.answer(msg)
    await render_clan_hub(m, m.from_user.id)


# --- 8 веток апгрейдов клана (до 10 уровня) ---

async def render_clan_upgrades(target: Message | CallbackQuery, uid: int):
    clan = await db.get_user_clan(uid)
    if not clan:
        await render_clan_hub(target, uid)
        return
    bon = calc_clan_bonuses(clan)
    ups = bon["upgrades"]
    role = clan.get("member_role", "member")
    can_buy = role in ("leader", "officer")

    lines = [
        f"🏗 <b>БАЗА КЛАНА [{esc(clan['tag'])}] — 8 ЗДАНИЙ (LVL 1–10)</b>",
        f"💰 Казна: <b>{clan['coins']:,} 💰</b> | <b>{clan['gems']:,} 💎</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for k, (title, desc, mx, _, _, _) in CLAN_UPGRADES.items():
        lvl = ups[k]
        if lvl >= mx:
            lines.append(f"• <b>{title}</b> [<code>MAX {mx}/{mx}</code>] — <i>{desc}</i>")
            rows.append([InlineKeyboardButton(text=f"✅ {title} (MAX)", callback_data="noop")])
        else:
            cc, cg = calc_clan_upgrade_cost(k, lvl)
            lines.append(f"• <b>{title}</b> [<code>Lvl.{lvl}/{mx}</code>] — <i>{desc}</i>\n   └ След. ур.: <b>{cc:,}💰 + {cg}💎</b>")
            if can_buy:
                rows.append([InlineKeyboardButton(text=f"⬆️ {title} L.{lvl}➔{lvl + 1} ({cc:,}💰+{cg}💎)", callback_data=f"cl:up:{k}")])
    if not can_buy:
        lines.append("\n<i>⚠️ Прокачивать здания могут 👑 Лидер и ⭐️ Офицеры.</i>")
    rows.append([InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "cl:ups")
async def cb_cl_ups(cb: CallbackQuery):
    await render_clan_upgrades(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("cl:up:"))
async def cb_cl_up_buy(cb: CallbackQuery):
    ok, msg = await db.buy_clan_upgrade(cb.from_user.id, cb.data.split(":")[2])
    await cb.answer(msg, show_alert=True)
    await render_clan_upgrades(cb, cb.from_user.id)


# --- 4 активируемых часовых клан-буста ---

async def render_clan_boosts(target: Message | CallbackQuery, uid: int):
    clan = await db.get_user_clan(uid)
    if not clan:
        await render_clan_hub(target, uid)
        return
    role = clan.get("member_role", "member")
    can_buy = role in ("leader", "officer")
    boosts = parse_clan_boosts(clan.get("boosts_json"))
    now = int(time.time())
    last_ts = int(clan.get("last_boost_at") or 0)
    cd_left = max(0, (last_ts + CLAN_BOOST_COOLDOWN) - now)

    lines = [
        f"⚡ <b>КЛАН-БУСТЫ [{esc(clan['tag'])}] (на 1 час, КД 24ч)</b>",
        f"💰 Казна: <b>{clan['coins']:,} 💰</b> | <b>{clan['gems']:,} 💎</b>",
        f"⏳ Статус КД запуска: <b>{f'осталось {fmt_time_left(cd_left)}' if cd_left > 0 else '🟢 Готов к запуску!'}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for bk, (title, desc, cc, cg) in CLAN_BOOSTS.items():
        end_ts = boosts.get(bk, 0)
        act_s = f" 🟢(ост. {fmt_time_left(end_ts - now)})" if end_ts > now else ""
        lines.append(f"• <b>{title}</b>{act_s} — <i>{desc}</i>\n   └ Цена из казны: <b>{cc:,}💰 + {cg}💎</b>")
        if can_buy:
            rows.append([InlineKeyboardButton(text=f"⚡ Запустить {title} ({cc:,}💰+{cg}💎)", callback_data=f"cl:bst:{bk}")])
    rows.append([InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "cl:boosts")
async def cb_cl_boosts(cb: CallbackQuery):
    await render_clan_boosts(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("cl:bst:"))
async def cb_cl_bst_run(cb: CallbackQuery, bot: Bot):
    bk = cb.data.split(":")[2]
    ok, msg = await db.activate_clan_boost(cb.from_user.id, bk)
    await cb.answer(msg, show_alert=True)
    if ok:
        clan = await db.get_user_clan(cb.from_user.id)
        if clan:
            b_title, b_desc, _, _ = CLAN_BOOSTS[bk]
            for m_row in await db.get_clan_members(clan["id"]):
                if m_row["user_id"] != cb.from_user.id:
                    try:
                        await bot.send_message(
                            m_row["user_id"],
                            f"⚡🏰 В вашем клане <b>[{esc(clan['tag'])}]</b> активирован буст <b>{b_title}</b>!\n<i>{b_desc}</i>",
                        )
                    except Exception:
                        pass
    await render_clan_boosts(cb, cb.from_user.id)


# --- 🔥 Клановые Войны (Топ-10 кланов + 4 личные вехи + награды без значка чемпиона) ---

async def render_clan_war(target: Message | CallbackQuery, uid: int):
    wk = current_weekly_key()
    top = await db.list_clans(order_by="war_cp", limit=10)
    my_clan = await db.get_user_clan(uid)
    my_cp = int(my_clan.get("member_cp", 0)) if my_clan else 0
    claimed = await db.get_clan_war_user_milestones(uid, wk)

    meds = ["🥇", "🥈", "🥉"]
    lines = [
        f"🔥 <b>КЛАНОВАЯ ВОЙНА — НЕДЕЛЯ <code>{wk}</code></b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>CP начисляются за победы (+10 CP, на 5k+ 🏆 +20 CP), заражения (+25 CP), удары по Боссу (+15 CP / 10k урона) и крейты (+5 CP).</i>\n",
        "🏆 <b>Топ-10 кланов недели:</b>",
    ]
    if not top:
        lines.append("<i>Пока нет участвующих кланов.</i>")
    else:
        for i, c in enumerate(top, 1):
            m = meds[i - 1] if i <= 3 else f"<b>{i}.</b>"
            me_mark = " ◀️" if (my_clan and c["id"] == my_clan["id"]) else ""
            lines.append(f"{m} [<code>{esc(c['tag'])}</code>] <b>{esc(c['name'])}</b> — <b>{c['war_cp']:,} CP</b>{me_mark}")

    lines.extend([
        "",
        "🎁 <b>Награды конца недели (при вкладе ≥ 100 CP):</b>",
        "• 🥇 1 место: +550💎, +7500💰, 15🧬, 6💎-пар., 1🎫 Ваучер",
        "• 🥈 2 место: +350💎, +4500💰, 10🧬, 4💎-пар.",
        "• 🥉 3 место: +220💎, +3000💰, 7🧬, 3💎-пар.",
        "• 4–5: +140💎 +1800💰 +4🧬 | 6–10: +75💎 +1000💰 +2🧬",
        "• 🏆 MVP клана (#1 внутри Топ-5): +150💎 и +5🧬!",
        "",
        f"🎯 <b>Ваши личные вехи недели</b> (ваш вклад: <b>{my_cp:,} CP</b>):",
    ])
    rows: List[List[InlineKeyboardButton]] = []
    for mk, req_cp, rc, rg, rtok, rpk, rpq in CLAN_WAR_MILESTONES:
        parts = []
        if rc:
            parts.append(f"+{rc}💰")
        if rg:
            parts.append(f"+{rg}💎")
        if rtok:
            parts.append(f"+{rtok}🧬")
        if rpk and rpq:
            parts.append(f"+{rpq}x {PARASITES[rpk][0].split()[0]}")
        rew_s = " ".join(parts)
        if mk in claimed:
            lines.append(f"• ✅ <b>{req_cp} CP</b> ({rew_s}) — <i>Забрано</i>")
        elif my_cp >= req_cp and my_clan:
            lines.append(f"• 🎁 <b>{req_cp} CP</b> ({rew_s}) — <b>ГОТОВО!</b>")
            rows.append([InlineKeyboardButton(text=f"🎁 Забрать веху {req_cp} CP ({rew_s})", callback_data=f"cl:wcl:{mk}")])
        else:
            lines.append(f"• ⬜ <b>{req_cp} CP</b> ({rew_s}) — {min(my_cp, req_cp)}/{req_cp}")

    rows.append([InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "cl:war")
async def cb_cl_war(cb: CallbackQuery):
    await render_clan_war(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("cl:wcl:"))
async def cb_cl_war_claim(cb: CallbackQuery):
    ok, msg = await db.claim_clan_war_milestone(cb.from_user.id, cb.data.split(":")[2])
    await cb.answer(msg, show_alert=True)
    await render_clan_war(cb, cb.from_user.id)


# --- Участники, Заявки, Настройки и Выход ---

async def render_clan_members(target: Message | CallbackQuery, uid: int, page: int = 0):
    clan = await db.get_user_clan(uid)
    if not clan:
        await render_clan_hub(target, uid)
        return
    role = clan.get("member_role", "member")
    mems = await db.get_clan_members(clan["id"])
    per = 8
    tp = max(1, (len(mems) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    lines = [f"👥 <b>УЧАСТНИКИ [{esc(clan['tag'])}] ({len(mems)})</b> — стр. {page + 1}/{tp}", "━━━━━━━━━━━━━━━━━━"]
    rows: List[List[InlineKeyboardButton]] = []
    for m in mems[page * per : (page + 1) * per]:
        lines.append(
            f"• {_clan_role_label(m['role'])} {fmt_user(m)} — 🔥<b>{m['weekly_cp']} CP</b> | 💰{m['donated_coins']:,} 💎{m['donated_gems']:,}"
        )
        if m["user_id"] != uid and role in ("leader", "officer"):
            if role == "leader" or m["role"] == "member":
                brow = []
                if role == "leader":
                    nxt_r = "member" if m["role"] == "officer" else "officer"
                    lbl_r = "⬇️ Участник" if nxt_r == "member" else "⭐️ Офицер"
                    brow.append(InlineKeyboardButton(text=f"{lbl_r} {(m['full_name'] or '')[:9]}", callback_data=f"cl:role:{m['user_id']}:{nxt_r}:{page}"))
                brow.append(InlineKeyboardButton(text=f"👢 Кик {(m['full_name'] or '')[:9]}", callback_data=f"cl:kick:{m['user_id']}:{page}"))
                rows.append(brow)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"cl:mems:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"cl:mems:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")]])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("cl:mems:"))
async def cb_cl_mems(cb: CallbackQuery):
    await render_clan_members(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("cl:role:"))
async def cb_cl_role(cb: CallbackQuery):
    _, _, t_s, nr, p_s = cb.data.split(":")
    ok, msg = await db.set_clan_member_role(cb.from_user.id, int(t_s), nr)
    await cb.answer(msg, show_alert=True)
    await render_clan_members(cb, cb.from_user.id, int(p_s))


@router.callback_query(F.data.startswith("cl:kick:"))
async def cb_cl_kick(cb: CallbackQuery):
    _, _, t_s, p_s = cb.data.split(":")
    ok, msg = await db.kick_clan_member(cb.from_user.id, int(t_s))
    await cb.answer(msg, show_alert=True)
    await render_clan_members(cb, cb.from_user.id, int(p_s))


@router.callback_query(F.data == "cl:reqs")
async def cb_cl_reqs(cb: CallbackQuery):
    clan = await db.get_user_clan(cb.from_user.id)
    if not clan or clan.get("member_role") not in ("leader", "officer"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    reqs = await db.list_clan_requests(clan["id"])
    lines = [f"📩 <b>ЗАЯВКИ В КЛАН [{esc(clan['tag'])}] ({len(reqs)})</b>", "━━━━━━━━━━━━━━━━━━"]
    rows: List[List[InlineKeyboardButton]] = []
    if not reqs:
        lines.append("<i>Активных заявок нет.</i>")
    else:
        for r in reqs[:10]:
            lines.append(f"• {fmt_user(r)} (🏆 {r['trophies']})")
            rows.append([
                InlineKeyboardButton(text=f"✅ Принять {(r['full_name'] or '')[:11]}", callback_data=f"cl:rq:1:{r['user_id']}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"cl:rq:0:{r['user_id']}"),
            ])
    rows.append([InlineKeyboardButton(text="🔙 В клан", callback_data="cl:home")])
    await render_view(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("cl:rq:"))
async def cb_cl_rq_handle(cb: CallbackQuery):
    _, _, acc_s, t_s = cb.data.split(":")
    ok, msg = await db.handle_clan_request(cb.from_user.id, int(t_s), acc_s == "1")
    await cb.answer(msg, show_alert=True)
    await cb_cl_reqs(cb)


@router.callback_query(F.data == "cl:tgl_open")
async def cb_cl_tgl_open(cb: CallbackQuery):
    clan = await db.get_user_clan(cb.from_user.id)
    if not clan or clan.get("member_role") != "leader":
        await cb.answer("Только Лидер!", show_alert=True)
        return
    nxt = 0 if clan["open_join"] else 1
    await db.update_clan_settings(clan["id"], open_join=nxt)
    await cb.answer("🔓 Вход открыт!" if nxt else "🔒 Вход по заявкам!", show_alert=True)
    await render_clan_hub(cb, cb.from_user.id)


@router.callback_query(F.data == "cl:desc")
async def cb_cl_desc(cb: CallbackQuery, state: FSMContext):
    clan = await db.get_user_clan(cb.from_user.id)
    if not clan or clan.get("member_role") != "leader":
        await cb.answer("Только Лидер!", show_alert=True)
        return
    await state.set_state(ClanFSM.edit_desc)
    await state.update_data(clan_id=clan["id"])
    await cb.message.answer("✏️ Введите новое описание клана (до 120 символов, или <code>-</code>):", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(ClanFSM.edit_desc)
async def fsm_cl_edit_desc(m: Message, state: FSMContext):
    cid = (await state.get_data()).get("clan_id")
    await state.clear()
    raw = (m.text or "").strip()
    if cid:
        await db.update_clan_settings(cid, description="" if raw == "-" else raw[:120])
    await render_clan_hub(m, m.from_user.id)


@router.callback_query(F.data == "cl:leave_ask")
async def cb_cl_leave_ask(cb: CallbackQuery):
    clan = await db.get_user_clan(cb.from_user.id)
    if not clan:
        return
    is_l = clan.get("member_role") == "leader"
    warn = "Вы Лидер — клан и его казна будут <b>распущены</b> (если в клане остались люди, сначала передайте лидерство или кикните их, либо распустите)!" if is_l else "После выхода будет действовать КД 12 часов на вступление в другой клан."
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Да, подтверждаю", callback_data="cl:leave_ok"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="cl:home"),
    ]])
    await render_view(cb, f"⚠️ <b>{'РОСПУСК КЛАНА' if is_l else 'ВЫХОД ИЗ КЛАНА'}</b>\n{warn}", kb)
    await cb.answer()


@router.callback_query(F.data == "cl:leave_ok")
async def cb_cl_leave_ok(cb: CallbackQuery):
    ok, msg = await db.leave_clan(cb.from_user.id)
    await cb.answer(msg, show_alert=True)
    await render_clan_hub(cb, cb.from_user.id)


async def finish_clan_war_week(bot: Bot, force: bool = False) -> Tuple[bool, str]:
    """Подводит итоги Клановой Войны (Топ-10 + MVP Топ-5, БЕЗ значка чемпиона) и сбрасывает недельный CP."""
    wk = current_weekly_key()
    prev_wk = cfg_str("last_clan_war_week")
    if not force:
        if not prev_wk:
            await db.set_setting("last_clan_war_week", wk)
            return False, "Инициализирована текущая неделя."
        if prev_wk == wk:
            return False, "Неделя ещё не завершилась."

    top_clans = await db.list_clans(order_by="war_cp", limit=10)
    rewarded_users = 0
    for rank, clan in enumerate(top_clans, 1):
        if int(clan["war_cp"]) <= 0:
            continue
        rew = next((r for r in CLAN_WAR_RANK_REWARDS if rank <= r[0]), None)
        if not rew:
            continue
        _, rg, rc, rtok, rpk, rpq, rand_gp = rew
        mems = await db.get_clan_members(clan["id"])
        eligible = [m for m in mems if int(m["weekly_cp"]) >= CLAN_WAR_MIN_CP]
        mvp_uid = eligible[0]["user_id"] if (rank <= 5 and eligible) else 0

        for m in eligible:
            muid = m["user_id"]
            is_mvp = muid == mvp_uid
            tot_g = rg + (150 if is_mvp else 0)
            tot_c = rc
            tot_t = rtok + (5 if is_mvp else 0)
            await db.add_gems(muid, tot_g)
            await db.add_coins(muid, tot_c)
            await db.add_trait_tokens(muid, tot_t)
            if rpk and rpq > 0:
                await db.add_parasite(muid, rpk, rpq)
            gp_txt = ""
            if rand_gp:
                pk = random.choice(list(GAMEPASSES.keys()))
                await db.give_voucher(muid, pk)
                gp_txt = f"\n🎫 Бонус за 1-е место: ваучер <b>{GAMEPASSES[pk][0]}</b>!"
            mvp_txt = "\n🏆 <b>БОНУС MVP КЛАНА:</b> +150 💎 и +5 🧬 Токенов!" if is_mvp else ""
            rewarded_users += 1
            try:
                await bot.send_message(
                    muid,
                    f"🔥🏰 <b>ИТОГИ КЛАНОВОЙ ВОЙНЫ ({esc(prev_wk or wk)})!</b>\n"
                    f"Ваш клан <b>[{esc(clan['tag'])}] {esc(clan['name'])}</b> занял <b>#{rank} место</b> ({clan['war_cp']:,} CP)!\n"
                    f"🎁 Награда: <b>+{tot_g} 💎</b>, <b>+{tot_c:,} 💰</b>, <b>+{tot_t} 🧬 Токенов</b>, <b>+{rpq}x {PARASITES[rpk][0]}</b>"
                    f"{gp_txt}{mvp_txt}",
                )
            except Exception:
                pass

    await db.reset_clan_war_scores()
    await db.set_setting("last_clan_war_week", wk)
    return True, f"✅ Итоги Клановой Войны подведены! Награждено игроков: {rewarded_users}."


# ==============================================================================
# 8. 🕵️‍♂️ СТРАНСТВУЮЩИЙ ТОРГОВЕЦ (10 МИНУТ, 8 ЛОТОВ, КРЕЙТЫ -50% И ЛИМИТ-ЮНИТ)
# ==============================================================================

async def render_merchant_shop(target: Message | CallbackQuery, uid: int):
    visit = await db.get_active_merchant()
    if not visit:
        nxt = cfg_int("merchant_next_ts")
        now = int(time.time())
        hint = f"⏳ Ожидаемое прибытие примерно через: <b>{fmt_time_left(nxt - now)}</b>" if nxt > now else "<i>Прибывает 1 раз в день на 10 минут — следите за анонсом!</i>"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔄 Проверить", callback_data="merch:home")]])
        await render_view(target, f"🕵️‍♂️ <b>СТРАНСТВУЮЩИЙ ТОРГОВЕЦ</b>\n━━━━━━━━━━━━━━━━━━\nСейчас Торговец в пути.\n{hint}", kb)
        return

    now = int(time.time())
    left = max(0, int(visit["expires_at"]) - now)
    u = await db.get_user(uid)
    bought_map = await db.get_merchant_user_bought(visit["id"], uid)
    has_open25 = await db.has_pass(uid, "open25")
    lots = visit["lots"]

    lines = [
        f"🕵️‍♂️ <b>СТРАНСТВУЮЩИЙ ТОРГОВЕЦ ПРИБЫЛ!</b>",
        f"⏳ Уйдёт через: <b>{fmt_time_left(left)}</b>",
        f"💰 <b>{u['coins']:,}</b> | 💎 <b>{u['gems']:,}</b> | 🧬 <b>{u.get('trait_tokens', 0)}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = []

    for idx, lot in enumerate(lots):
        ltype = lot["type"]
        mine = int(bought_map.get(str(idx), 0))
        ulim = int(lot.get("user_limit", 1))
        gstock = int(lot.get("global_stock", -1))
        cur_ico = "💎" if lot["currency"] == "gems" else "💰"
        pr = int(lot["price"])

        if ltype == "crate":
            rem_u = max(0, ulim - mine)
            lines.append(
                f"{idx + 1}. 📦 <b>{esc(lot['title'])}</b> (-{lot.get('discount', 50)}%!) — <b>{pr:,} {cur_ico}</b>/шт. "
                f"(ост. <b>{rem_u}/{ulim}</b>)"
            )
            if rem_u > 0:
                c_btns = [InlineKeyboardButton(text=f"#{idx + 1} x1 ({pr:,}{cur_ico})", callback_data=f"merch:buy:{visit['id']}:{idx}:1")]
                if rem_u >= 5:
                    c_btns.append(InlineKeyboardButton(text=f"x5 ({pr * 5:,}{cur_ico})", callback_data=f"merch:buy:{visit['id']}:{idx}:5"))
                if rem_u >= 10:
                    c_btns.append(InlineKeyboardButton(text=f"x10 ({pr * 10:,}{cur_ico})", callback_data=f"merch:buy:{visit['id']}:{idx}:10"))
                rows.append(c_btns)
                if has_open25 and rem_u >= 25:
                    rows.append([InlineKeyboardButton(text=f"⚡ #{idx + 1} Открыть x25 ({pr * 25:,}{cur_ico})", callback_data=f"merch:buy:{visit['id']}:{idx}:25")])
        else:
            stock_s = f" | 🌍 Сток: <b>{gstock} шт.</b>" if gstock >= 0 else ""
            rem_s = f"({mine}/{ulim})"
            lines.append(f"{idx + 1}. <b>{esc(lot['title'])}</b> — <b>{pr:,} {cur_ico}</b> {rem_s}{stock_s}")
            can_b = (mine < ulim) and (gstock < 0 or gstock > 0)
            if can_b:
                rows.append([InlineKeyboardButton(text=f"🛒 Купить #{idx + 1}: {lot['title'][:22]} ({pr:,}{cur_ico})", callback_data=f"merch:buy:{visit['id']}:{idx}:1")])

    rows.append([InlineKeyboardButton(text="🔄 Обновить витрину", callback_data="merch:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("merchant"))
async def cmd_merchant(m: Message, state: FSMContext):
    await state.clear()
    await render_merchant_shop(m, m.from_user.id)


@router.callback_query(F.data == "merch:home")
async def cb_merch_home(cb: CallbackQuery):
    await render_merchant_shop(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("merch:buy:"))
async def cb_merch_buy(cb: CallbackQuery):
    _, _, vid_s, idx_s, qty_s = cb.data.split(":")
    vid, idx, qty = int(vid_s), int(idx_s), int(qty_s)
    uid = cb.from_user.id
    if qty == 25 and not await db.has_pass(uid, "open25"):
        await cb.answer("⚡ Для x25 нужен активированный Геймпасс Open25!", show_alert=True)
        return

    ok, msg, extra = await db.buy_merchant_lot(vid, uid, idx, qty)
    if not ok:
        await cb.answer(msg, show_alert=True)
        await render_merchant_shop(cb, uid)
        return

    # Если куплен скидочный крейт — мгновенно открываем qty штук с учётом Luck, клана и автопродажи!
    if extra and extra.get("open_crate_id"):
        cid = int(extra["open_crate_id"])
        txt, photo = await _execute_crate_roll(uid, cid, qty, pre_paid=True, title_prefix="🕵️‍♂️🔥 СКИДОЧНЫЙ ")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🕵️‍♂️ Назад к Торговцу", callback_data="merch:home")],
        ])
        await render_view(cb, txt, kb, photo=photo)
        await cb.answer("🎉 Открыто со скидкой 50%!")
        return

    await cb.answer(msg, show_alert=True)
    await render_merchant_shop(cb, uid)


# ==============================================================================
# 9. БОИ 4×4: АРЕНА (СКРЫТОЕ 5K+), ШТАБЫ (CAM HQ / SPK HQ) И THANKSGIVING EVENT
# ==============================================================================

def _play_zone_tabs(active_zone: str) -> List[List[InlineKeyboardButton]]:
    zones = get_hq_zones(active_only=True)
    if not zones:
        return []
    btns: List[InlineKeyboardButton] = [
        InlineKeyboardButton(text="• ⚔️ Арена •" if active_zone == "arena" else "⚔️ Арена", callback_data="btl:hub")
    ]
    for z in zones:
        zk = z["zone_key"]
        lbl = z["title"][:16]
        btns.append(InlineKeyboardButton(text=f"• {lbl} •" if active_zone == zk else lbl, callback_data=f"hq:hub:{zk}"))
    return [btns[i : i + 3] for i in range(0, len(btns), 3)]



async def render_battle_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_2x_coins = await db.has_pass(uid, "double_coins")
    cap_on = is_capture_enabled()
    cm = get_capture_meta()
    rank_idx, r_name, _, r_rew, r_inf = get_rank_info(u["trophies"])
    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if (cap_on and armed in PARASITES) else 0.0
    p_label = f"{get_parasite_info(armed)[0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Не выбран (+0%)"
    mod_inf = sum(v[3] for k, v in BATTLE_MODS.items() if u.get(k)) if cap_on else 0
    active_mods_cnt = sum(1 for k in BATTLE_MODS if u.get(k))
    l_mult, _, c_mult, _ = get_active_events()
    tot_bonus = r_inf + p_bonus + u["pity_bonus"] + mod_inf + c_bon["infect_bonus_pct"]
    eff_inf_mult = l_mult * tb["infect"]

    sample_rar = sorted_rarities(reverse=False)
    sample_line = ""
    if cap_on and sample_rar:
        low_r, high_r = sample_rar[0], sample_rar[-1]
        c_low = fmt_pct(calc_infect_chance(low_r["infect_chance"], tot_bonus, eff_inf_mult))
        c_high = fmt_pct(calc_infect_chance(high_r["infect_chance"], tot_bonus, eff_inf_mult))
        sample_line = f"📊 Шанс ({esc(cm['name'])}): {low_r['name']} <b>{c_low}%</b> | {high_r['name']} <b>{c_high}%</b>\n"

    enemy_cnt_hint = "1–2" if rank_idx == 0 else ("2" if rank_idx == 1 else ("2–3" if rank_idx == 2 else "4"))
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""
    inf_tree = f" | 🟠{cm['emoji']}x{tb['infect']}" if cap_on else ""
    tree_line = f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟡💰x{tb['coins']}{inf_tree} | 🔴⚡x{tb['speed']}{gp_c_tag}\n"
    rank_inf_part = f" | {cm['emoji']} +{r_inf}%" if cap_on else ""
    par_pity_lines = (
        f"{cm['emoji']} {esc(cm['item'])} на бой: <b>{p_label}</b>\n"
        f"🎯 Пити: <b>+{u['pity_bonus']}%</b> | 🧪 Модов: <b>{active_mods_cnt}/{MAX_ACTIVE_MODS}</b> ({cm['emoji']}+{mod_inf}%)\n"
        if cap_on
        else f"🧪 Активных модификаторов: <b>{active_mods_cnt}/{MAX_ACTIVE_MODS}</b>\n"
    )
    has_zones = bool(get_hq_zones(active_only=True))
    tail_hint = "👇 Выберите сложность отряда (или переключитесь на локацию сверху):" if has_zones else "👇 Выберите сложность отряда:"

    text = (
        f"⚔️ <b>БИТВА — ОБЫЧНАЯ АРЕНА (4×4)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🎖 Rank: <b>{r_name}</b> (🏆 {u['trophies']} | 💰 x{r_rew}{rank_inf_part})\n"
        f"👾 Врагов на ранге: <b>{enemy_cnt_hint} шт.</b> | 💎 Дроп гемов: <b>{fmt_pct(cfg_float('gem_drop_chance_pct') + c_bon['gem_ch_add'])}%</b> ({cfg_int('gem_drop_min')}–{cfg_int('gem_drop_max')}💎)\n"
        f"{par_pity_lines}{tree_line}{sample_line}"
        + (f"🎉 Бусты: 🍀x{l_mult} | 💰x{c_mult}\n" if (l_mult > 1 or c_mult > 1) else "")
        + f"\n{tail_hint}"
    )
    rows: List[List[InlineKeyboardButton]] = _play_zone_tabs("arena")
    for k, (name, _, sc, _, ib) in DIFFICULTIES.items():
        b_lbl = f"{name} (💰x{sc} | {cm['emoji']}+{ib}%)" if cap_on else f"{name} (💰x{sc})"
        rows.append([InlineKeyboardButton(text=b_lbl, callback_data=f"btl:go:{k}")])
    btl_ctrl = [InlineKeyboardButton(text=f"🧪 Модификаторы ({active_mods_cnt}/{MAX_ACTIVE_MODS})", callback_data="btl:mods")]
    if cap_on:
        btl_ctrl.insert(0, InlineKeyboardButton(text=f"{cm['emoji']} {cm['item']}", callback_data="btl:par"))
    rows.append(btl_ctrl)
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))



async def render_hq_battle_hub(target: Message | CallbackQuery, uid: int, zone: str):
    zobj = get_hq_zone(zone)
    if not zobj or not zobj.get("active", 1):
        await render_battle_hub(target, uid)
        return
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_2x_coins = await db.has_pass(uid, "double_coins")
    cap_on = is_capture_enabled()
    cm = get_capture_meta()
    _, r_name, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_inf_mult = l_mult * tb["infect"]

    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if (cap_on and armed in PARASITES) else 0.0
    p_label = f"{get_parasite_info(armed)[0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Не выбран (+0%)"
    tot_bonus = (r_inf + p_bonus + u["pity_bonus"] + c_bon["infect_bonus_pct"]) if cap_on else 0.0

    zone_title = zobj["title"]
    stages = await db.list_hq_stages(zone)
    all_hq_en = {e["id"]: e for e in await db.list_hq_enemies(zone=zone)}
    all_cards = {c["id"]: c for c in await db.list_cards()}
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""

    lines = [
        f"🗺 <b>{esc(zone_title.upper())} (4×4)</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    if cap_on:
        lines.append(f"🎖 Rank: <b>{r_name}</b> ({cm['emoji']} +{r_inf}%) | 🎯 Пити: <b>+{u['pity_bonus']}%</b>")
        lines.append(f"{cm['emoji']} {esc(cm['item'])} на бой: <b>{p_label}</b>")
        lines.append(f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟡💰x{tb['coins']} | 🟠{cm['emoji']}x{tb['infect']} | 🔴⚡x{tb['speed']}{gp_c_tag}")
    else:
        lines.append(f"🎖 Rank: <b>{r_name}</b> (🏆 {u['trophies']})")
        lines.append(f"🌳 Дерево: 🟣Слот#1 <b>x{tb['slot1_actions']}</b> | 🟡💰x{tb['coins']} | 🔴⚡x{tb['speed']}{gp_c_tag}")
    lines.append("🚫 Модификаторы боя: <b>отключены</b>\n")

    rows: List[List[InlineKeyboardButton]] = _play_zone_tabs(zone)
    for st in stages:
        dk = st["diff"]
        dlbl = HQ_DIFFS.get(dk, (dk, 0))[0]
        rew_card = all_cards.get(int(st["reward_card_id"]))
        rew_name = rew_card["name"] if rew_card else "Не выбрана"
        rew_ico = get_rarity(rew_card["rarity"])["emoji"] if rew_card else "❓"
        eff_ch = calc_infect_chance(float(st["infect_chance"]), tot_bonus, eff_inf_mult if cap_on else l_mult)
        en_names = [all_hq_en[eid]["name"] for eid in st["enemy_ids"] if eid in all_hq_en]
        en_preview = ", ".join(esc(x) for x in en_names[:3]) if en_names else "<i>не настроены</i>"
        rew_tag = f"{cm['emoji']} {esc(cm['name'])}" if cap_on else "🎁 Трофей"
        lines.append(
            f"• <b>{dlbl}</b> (👾 {st['team_size']} шт. x{fmt_pct(st['stat_mult'])} | 💰{st['coins_min']}–{st['coins_max']} 💎{st['gems_min']}–{st['gems_max']})\n"
            f"   └ Враги: {en_preview}\n"
            f"   └ {rew_tag}: {rew_ico} <b>{esc(rew_name)}</b> — <b>{fmt_pct(eff_ch)}%</b>"
        )
        rows.append([InlineKeyboardButton(text=f"{dlbl} — {rew_name[:18]} ({fmt_pct(eff_ch)}%)", callback_data=f"hq:go:{zone}:{dk}")])
    if cap_on:
        rows.append([InlineKeyboardButton(text=f"{cm['emoji']} {cm['item']}", callback_data=f"hq:par:{zone}")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))



async def render_tg_battle_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_2x_coins = await db.has_pass(uid, "double_coins")
    _, _, _, _, r_inf = get_rank_info(u["trophies"])
    l_mult, _, _, _ = get_active_events()
    eff_inf_mult = l_mult * tb["infect"]

    tg_name = cfg_str("tg_name") or "🪲 Bug Event"
    tg_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🪲 Bug Bytes"
    bal = await db.get_user_currency_bal(uid, tg_cur_id) if tg_cur_id else 0
    allow_inf = cfg_str("tg_allow_infect") == "1"
    bug_ch = cfg_float("bug_chance_pct")

    armed = u["armed_parasite"]
    if armed in PARASITES and u[PARASITES[armed][1]] <= 0:
        armed = "none"
        await db.update_user(uid, armed_parasite="none")
    p_bonus = cfg_float(f"p_{armed}_bonus") if armed in PARASITES else 0.0
    p_label = f"{PARASITES[armed][0]} (+{fmt_pct(p_bonus)}%)" if armed in PARASITES else "Без паразита (+0%)"
    tot_bonus = r_inf + p_bonus + u["pity_bonus"] + c_bon["infect_bonus_pct"]
    gp_c_tag = " | 🎫 <b>Double Coins x2</b>" if has_2x_coins else ""

    bq = await db.get_bug_daily_state(uid)
    bq_bar = make_bar(bq["progress"], bq["target"], 7)
    bq_st = "✅ Сдан!" if bq["claimed"] else ("🎁 ГОТОВ К СБОРУ!" if bq["progress"] >= bq["target"] else f"{bq['progress']}/{bq['target']}")

    all_c = {c["id"]: c for c in await db.list_cards()}
    lines = [
        f"⚔️ <b>{esc(tg_name)} — БОИ</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"Баланс: <b>{bal:,} {esc(cur_name)}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b>",
        f"🎲 Шанс «Бага боя»: <b>{fmt_pct(bug_ch)}%</b> <i>(🐞 Жук / 💾 Дюп x2 / 🔀 Инверсия)</i>",
        f"🌳 Дерево: 🟣 Слот #1 <b>x{tb['slot1_actions']}</b> | 🟠 🦠x{tb['infect']} | 🔴 ⚡x{tb['speed']}{gp_c_tag}",
        f"\n📜 <b>Баг-репорт дня:</b> {bq['title']}",
        f"   {bq_bar} <b>{bq_st}</b> (Награда: +{bq['rew_ev']} {esc(cur_name)}, +{bq['rew_bp']} 🎟 BP)",
    ]
    if allow_inf:
        lines.append(f"🦠 Паразит на бой: <b>{p_label}</b> | 🎯 Пити: <b>+{u['pity_bonus']}%</b>")
    lines.append("")

    rows: List[List[InlineKeyboardButton]] = []
    if not bq["claimed"] and bq["progress"] >= bq["target"]:
        rows.append([InlineKeyboardButton(text=f"🎁 Сдать Баг-репорт (+{bq['rew_ev']} | +{bq['rew_bp']} BP)", callback_data="evsh:bclaim")])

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
            inf_line = f"\n   └ 🦠 Инфект: {get_rarity(inf_card['rarity'])['emoji']} <b>{esc(inf_card['name'])}</b> — <b>{fmt_pct(eff_ch)}%</b>"
        lines.append(f"• <b>{mlabel}</b> (👾 {t_sz} шт., x{fmt_pct(mult)} | {r_min}–{r_max} {esc(cur_name)})\n   └ Враги: {e_preview}{inf_line}")
        rows.append([InlineKeyboardButton(text=f"{mlabel} — {r_min}–{r_max} {cur_name[:22]}", callback_data=f"tg:go:{mk}")])

    bot_row = [
        InlineKeyboardButton(text="🏪 Ивент-Магазин", callback_data="evsh:home"),
        InlineKeyboardButton(text="📦 Ивент-Крейт", callback_data="evcr:home"),
    ]
    if allow_inf:
        bot_row.append(InlineKeyboardButton(text="🦠 Паразит", callback_data="tg:par"))
    rows.append(bot_row)
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))



@router.message(MenuBtnFilter("play"))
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
    await render_hq_battle_hub(cb, cb.from_user.id, cb.data.split(":")[2])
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
        back_cb, set_pref = "tg:hub", "tg:setp:"
    elif cb.data.startswith("hq:par:"):
        z = cb.data.split(":")[2]
        back_cb, set_pref = f"hq:hub:{z}", f"hq:setp:{z}:"
    else:
        back_cb, set_pref = "btl:hub", "btl:setp:"
    u = await db.get_user(cb.from_user.id)
    cur = u["armed_parasite"]
    rows = [[InlineKeyboardButton(text=("✅ " if cur == "none" else "") + "Без паразита (+0%)", callback_data=f"{set_pref}none")]]
    for k in ("common", "upgraded", "elite"):
        name, col, _, bon = get_parasite_info(k)
        rows.append([InlineKeyboardButton(text=f"{'✅ ' if cur == k else ''}{name} (+{fmt_pct(bon)}%) — {u[col]} шт.", callback_data=f"{set_pref}{k}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=back_cb)])
    await render_view(cb, "🦠 <b>ВЫБОР ПАРАЗИТА НА БОЙ</b>\n1 паразит тратится в начале боя и усиливает шанс заражения.", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith(("btl:setp:", "tg:setp:", "hq:setp:")))
async def cb_btl_setp(cb: CallbackQuery):
    parts = cb.data.split(":")
    pref = parts[0]
    zone, pk = (parts[2], parts[3]) if pref == "hq" else ("", parts[2])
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
    st = get_ctx().active_battles.get(bid)
    if not st or st["uid"] != cb.from_user.id:
        await cb.answer("Бой завершён.")
        return
    st["surrendered"] = True
    await cb.answer("🏳️ Вы сдались!", show_alert=True)


def _cleanup_stale_user_battle(uid: int) -> None:
    ctx = get_ctx()
    now = time.monotonic()
    has_live = False
    for bid, st in list(ctx.active_battles.items()):
        if st.get("uid") == uid:
            if (now - st.get("started_at", now)) > 180.0:
                ctx.active_battles.pop(bid, None)
            else:
                has_live = True
    if not has_live:
        ctx.users_in_battle.discard(uid)


async def _try_reserve_battle_slot(cb: CallbackQuery) -> Optional[List[Dict[str, Any]]]:
    ctx = get_ctx()
    uid = cb.from_user.id
    lock = get_user_battle_lock(uid)
    async with lock:
        _cleanup_stale_user_battle(uid)
        if uid in ctx.users_in_battle:
            await cb.answer("⚔️ Вы уже в бою! Завершите текущий бой.", show_alert=True)
            return None
        now_m = time.monotonic()
        if (now_m - ctx.user_last_battle_ts.get(uid, 0.0)) < 2.5:
            await cb.answer("⏳ Не спешите! Подождите пару секунд.", show_alert=False)
            return None
        deck = await db.get_inventory(uid, only_equipped=True)
        if not deck:
            await cb.answer("Сначала наденьте карты в «🛡 Колода»!", show_alert=True)
            return None
        ctx.users_in_battle.add(uid)
        ctx.user_last_battle_ts[uid] = now_m
        return deck


async def _battle_sleep(st: Dict[str, Any], seconds: float) -> None:
    end_t = time.monotonic() + max(0.25, seconds)
    while time.monotonic() < end_t:
        if st.get("surrendered"):
            break
        await asyncio.sleep(min(0.25, max(0.05, end_t - time.monotonic())))


async def _deliver_battle_final(msg: Optional[Message], origin: Message, text: str, kb: InlineKeyboardMarkup, flood_until: float) -> None:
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


def _sum_deck_trait_bonuses(deck: List[Dict[str, Any]]) -> Dict[str, float]:
    """Считает экономические/инфект бонусы от трейтов в колоде с жёсткими капами v4.0.2."""
    coins_pct = infect_pct = gem_ch = gem_flat = 0.0
    for c in deck:
        tr = get_trait(c.get("trait"))
        if not tr:
            continue
        coins_pct += float(tr.get("coins_pct", 0))
        infect_pct += float(tr.get("infect_pct", 0))
        gem_ch += float(tr.get("gem_ch", 0))
        gem_flat += float(tr.get("gem_flat", 0))
    # Жёсткие потолки v4.0.2 на всю колоду: +20% 💰, +10% шанс / +2 💎, +25% 🦠
    coins_pct = min(20.0, coins_pct)
    gem_ch = min(10.0, gem_ch)
    gem_flat = min(2.0, gem_flat)
    infect_pct = min(25.0, infect_pct)
    return {"coins_mult": 1.0 + coins_pct / 100.0, "infect_pct": infect_pct, "gem_ch": gem_ch, "gem_flat": gem_flat}


def calc_additive_coins(
    base_coins: float,
    rank_mult: float = 1.0,
    diff_mult: float = 1.0,
    gp_coins: float = 1.0,
    tree_coins: float = 1.0,
    mod_coin_d: float = 0.0,
    clan_coins: float = 1.0,
    trait_coins: float = 1.0,
    event_coins: float = 1.0,
    is_endgame: bool = False,
) -> int:
    """
    Новая формула монет v4.0.2 (сложение вместо перемножения):
    Base * RankMult * DiffMult * DoubleCoins * max(0.25, 1 + SumBonuses) * battle_coins_mult.
    """
    sum_bonuses = (
        max(0.0, float(tree_coins) - 1.0)
        + float(mod_coin_d)
        + max(0.0, float(clan_coins) - 1.0)
        + max(0.0, float(trait_coins) - 1.0)
        + max(0.0, float(event_coins) - 1.0)
        + (0.15 if is_endgame else 0.0)
    )
    pool_mult = max(0.25, 1.0 + sum_bonuses)
    total = float(base_coins) * float(rank_mult) * float(diff_mult) * float(gp_coins) * pool_mult * cfg_float("battle_coins_mult")
    return max(10, int(round(total)))


# -------------------- 🤖 ТРЁХУРОВНЕВАЯ ЗАЩИТА ОТ АВТОКЛИКЕРОВ (v4.6) --------------------

AC_EMOJI_POOL: List[Tuple[str, str, str]] = [
    ("fire",   "🔥", "🔥 Огонь"),
    ("water",  "💧", "💧 Вода"),
    ("clover", "🍀", "🍀 Клевер"),
    ("bolt",   "⚡", "⚡ Молния"),
    ("shield", "🛡", "🛡 Щит"),
    ("skull",  "💀", "💀 Череп"),
    ("star",   "🌟", "🌟 Звезда"),
    ("target", "🎯", "🎯 Цель"),
    ("ice",    "❄️", "❄️ Лёд"),
    ("crown",  "👑", "👑 Корона"),
]


def _get_ac_state(uid: int) -> Dict[str, Any]:
    store = get_ctx().ac_state
    st = store.get(uid)
    if st is None:
        mn = max(5, cfg_int("anticlick_min_battles"))
        mx = max(mn + 1, cfg_int("anticlick_max_battles"))
        st = {
            "last_end_ts": 0.0,
            "intervals": [],
            "battles_since": 0,
            "next_check": random.randint(mn, mx),
            "cd_until": 0.0,
            "pending": None,
        }
        store[uid] = st
    return st


def _record_battle_end(uid: int) -> None:
    """Фиксирует момент завершения боя для детектора ровных интервалов."""
    _get_ac_state(uid)["last_end_ts"] = time.monotonic()


def build_battle_fin_kb(again_text: str, again_cb: str, back_text: str, back_cb: str) -> InlineKeyboardMarkup:
    """Уровень 1 анти-кликера: случайно меняет позицию кнопки «Ещё бой» и «В меню»."""
    btn_again = InlineKeyboardButton(text=again_text, callback_data=again_cb)
    btn_back = InlineKeyboardButton(text=back_text, callback_data=back_cb)
    if cfg_int("anti_autoclicker") != 1:
        return InlineKeyboardMarkup(inline_keyboard=[[btn_again, btn_back]])
    layout = random.randint(0, 3)
    if layout == 0:
        rows = [[btn_again, btn_back]]
    elif layout == 1:
        rows = [[btn_back, btn_again]]
    elif layout == 2:
        rows = [[btn_again], [btn_back]]
    else:
        rows = [[btn_back], [btn_again]]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _create_ac_captcha(st: Dict[str, Any], resume_cb: str, reason: str, attempts: int = 0) -> Tuple[str, InlineKeyboardMarkup]:
    chosen = random.sample(AC_EMOJI_POOL, 6)
    target = random.choice(chosen)
    random.shuffle(chosen)
    tok = uuid.uuid4().hex[:8]
    st["pending"] = {
        "token": tok,
        "target_key": target[0],
        "target_label": target[2],
        "attempts": attempts,
        "resume_cb": resume_cb,
        "reason": reason,
    }
    row1 = [InlineKeyboardButton(text=e[1], callback_data=f"ac:ans:{tok}:{e[0]}") for e in chosen[:3]]
    row2 = [InlineKeyboardButton(text=e[1], callback_data=f"ac:ans:{tok}:{e[0]}") for e in chosen[3:]]
    txt = (
        f"🤖 <b>ПРОВЕРКА АНТИ-АВТОКЛИКЕР</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Чтобы продолжить бой, нажмите на: <b>{target[2]}</b>\n"
        f"Попытка: <b>{attempts + 1} / 3</b>\n"
        f"<i>При 3 ошибках подряд бои блокируются на 10 минут.</i>"
    )
    return txt, InlineKeyboardMarkup(inline_keyboard=[row1, row2])


async def _check_anti_autoclicker(cb: CallbackQuery, resume_cb: str) -> bool:
    """
    Уровни 2 и 3 анти-кликера.
    Возвращает True, если можно сразу запускать бой, или False, если показана капча / действует КД.
    """
    if cfg_int("anti_autoclicker") != 1:
        return True
    uid = cb.from_user.id
    st = _get_ac_state(uid)
    now_e = time.time()
    if st["cd_until"] > now_e:
        left = int(st["cd_until"] - now_e)
        await cb.answer(
            f"🤖 Анти-кликер: бои заблокированы ещё на {fmt_time_left(left)}!",
            show_alert=True,
        )
        return False

    if st.get("pending"):
        p = st["pending"]
        txt, kb = _create_ac_captcha(st, resume_cb, p.get("reason", "check"), int(p.get("attempts", 0)))
        await render_view(cb, txt, kb)
        await cb.answer("🤖 Сначала пройдите короткую проверку!", show_alert=False)
        return False

    # Уровень 2: детектор подозрительно ровных интервалов (std < 0.70с за 5 боёв)
    now_m = time.monotonic()
    suspicious = False
    if st["last_end_ts"] > 0:
        gap = now_m - st["last_end_ts"]
        if 0.2 <= gap <= 90.0:
            st["intervals"].append(round(gap, 3))
            if len(st["intervals"]) > 5:
                st["intervals"] = st["intervals"][-5:]
            if len(st["intervals"]) >= 5:
                mean = sum(st["intervals"]) / len(st["intervals"])
                var = sum((x - mean) ** 2 for x in st["intervals"]) / len(st["intervals"])
                std = math.sqrt(var)
                if std < 0.70:
                    suspicious = True

    st["battles_since"] = int(st.get("battles_since", 0)) + 1
    if suspicious or st["battles_since"] >= int(st.get("next_check", 15)):
        reason = "ровные интервалы" if suspicious else "плановая проверка"
        txt, kb = _create_ac_captcha(st, resume_cb, reason, attempts=0)
        await render_view(cb, txt, kb)
        await cb.answer("🤖 Быстрая проверка в 1 клик!", show_alert=False)
        return False
    return True


async def _launch_battle_by_cb(cb: CallbackQuery, resume_cb: str) -> bool:
    """Запускает бой напрямую по сохранённому callback_data после успешной капчи."""
    parts = resume_cb.split(":")
    if parts[0] == "btl" and len(parts) >= 3:
        diff_key = parts[2]
        if diff_key not in DIFFICULTIES or not await db.list_cards():
            await cb.answer("Режим или карты недоступны!", show_alert=True)
            return False
        deck = await _try_reserve_battle_slot(cb)
        if deck:
            asyncio.create_task(run_4v4_battle_task(get_ctx(), cb.message, cb.from_user.id, diff_key, deck))
            return True
    elif parts[0] == "hq" and len(parts) >= 4:
        zone, diff_key = parts[2], parts[3]
        zobj = get_hq_zone(zone)
        if not zobj or not zobj.get("active", 1) or diff_key not in HQ_DIFFS:
            await cb.answer("Локация недоступна!", show_alert=True)
            return False
        stage = await db.get_hq_stage(zone, diff_key)
        if not stage or not await db.list_hq_enemies(zone=zone):
            await cb.answer("Этап локации или враги не настроены!", show_alert=True)
            return False
        deck = await _try_reserve_battle_slot(cb)
        if deck:
            asyncio.create_task(run_hq_battle_task(get_ctx(), cb.message, cb.from_user.id, zone, diff_key, deck))
            return True
    elif parts[0] == "tg" and len(parts) >= 3:
        mode_key = parts[2]
        if cfg_str("tg_enabled") != "1" or mode_key not in TG_MODES or not cfg_id_list(f"tg_enemies_{mode_key}"):
            await cb.answer("Ивент-режим недоступен!", show_alert=True)
            return False
        deck = await _try_reserve_battle_slot(cb)
        if deck:
            asyncio.create_task(run_tg_battle_task(get_ctx(), cb.message, cb.from_user.id, mode_key, deck))
            return True
    return False


@router.callback_query(F.data.startswith("ac:ans:"))
async def cb_ac_answer(cb: CallbackQuery):
    """Обработчик 1-клик Эмодзи-капчи анти-автокликера."""
    _, _, tok, picked = cb.data.split(":")
    uid = cb.from_user.id
    st = _get_ac_state(uid)
    pend = st.get("pending")
    if not pend or pend.get("token") != tok:
        await cb.answer("Проверка устарела — нажмите «Играть» снова.", show_alert=False)
        return

    if picked == pend["target_key"]:
        resume_cb = pend["resume_cb"]
        st["pending"] = None
        st["battles_since"] = 0
        st["intervals"] = []
        mn = max(5, cfg_int("anticlick_min_battles"))
        mx = max(mn + 1, cfg_int("anticlick_max_battles"))
        st["next_check"] = random.randint(mn, mx)
        if await _launch_battle_by_cb(cb, resume_cb):
            try:
                await cb.answer("✅ Проверка пройдена! Запускаем бой...")
            except Exception:
                pass
        return

    attempts = int(pend.get("attempts", 0)) + 1
    if attempts >= 3:
        st["pending"] = None
        st["cd_until"] = time.time() + 600.0
        st["intervals"] = []
        st["battles_since"] = 0
        try:
            await db.log_admin(uid, f"🤖 Анти-кликер: КД 10м игроку {uid} (3 промаха капчи, причина: {pend.get('reason', '')})")
        except Exception:
            pass
        await render_view(
            cb,
            "🚫 <b>СРАБОТАЛА ЗАЩИТА ОТ АВТОКЛИКЕРА!</b>\n"
            "Вы ошиблись 3 раза подряд. Доступ к боям временно ограничен на <b>10 минут</b>.",
        )
        await cb.answer("🚫 3 ошибки! КД на бои 10 минут.", show_alert=True)
        return

    txt, kb = _create_ac_captcha(st, pend["resume_cb"], pend.get("reason", "check"), attempts=attempts)
    await render_view(cb, txt, kb)
    await cb.answer(f"❌ Неверно! Осталось попыток: {3 - attempts}", show_alert=False)



@router.callback_query(F.data.startswith("btl:go:"))
async def cb_btl_go(cb: CallbackQuery):
    diff_key = cb.data.split(":")[2]
    if diff_key not in DIFFICULTIES:
        return
    if not await db.list_cards():
        await cb.answer("В базе пока нет ни одной карты!", show_alert=True)
        return
    if not await _check_anti_autoclicker(cb, cb.data):
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer("⚔️ Выходим на арену!")
    except Exception:
        pass
    ctx = get_ctx()
    asyncio.create_task(run_4v4_battle_task(ctx, cb.message, cb.from_user.id, diff_key, deck))


@router.callback_query(F.data.startswith("hq:go:"))
async def cb_hq_go(cb: CallbackQuery):
    _, _, zone, diff_key = cb.data.split(":")
    zobj = get_hq_zone(zone)
    if not zobj or not zobj.get("active", 1) or diff_key not in HQ_DIFFS:
        return
    stage = await db.get_hq_stage(zone, diff_key)
    if not stage or not await db.list_hq_enemies(zone=zone):
        await cb.answer("Этап локации или враги не настроены!", show_alert=True)
        return
    if not await _check_anti_autoclicker(cb, cb.data):
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer(f"🗺 Штурмуем {zobj['title']}!")
    except Exception:
        pass
    ctx = get_ctx()
    asyncio.create_task(run_hq_battle_task(ctx, cb.message, cb.from_user.id, zone, diff_key, deck))


@router.callback_query(F.data.startswith("tg:go:"))
async def cb_tg_go(cb: CallbackQuery):
    if cfg_str("tg_enabled") != "1":
        await cb.answer("Ивент сейчас не активен!", show_alert=True)
        return
    mode_key = cb.data.split(":")[2]
    if mode_key not in TG_MODES or not cfg_id_list(f"tg_enemies_{mode_key}"):
        await cb.answer("Враги для этой сложности ивента не настроены!", show_alert=True)
        return
    if not await _check_anti_autoclicker(cb, cb.data):
        return
    deck = await _try_reserve_battle_slot(cb)
    if not deck:
        return
    try:
        await cb.answer("🦃 Входим в ивентовый бой!")
    except Exception:
        pass
    ctx = get_ctx()
    asyncio.create_task(run_tg_battle_task(ctx, cb.message, cb.from_user.id, mode_key, deck))



async def run_4v4_battle_task(ctx: BotRuntimeContext, origin: Message, uid: int, diff_key: str, deck: List[Dict[str, Any]]) -> None:
    tok = CURRENT_CTX.set(ctx)
    bid = uuid.uuid4().hex[:10]
    ctx.active_battles[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        tr_bon = _sum_deck_trait_bonuses(deck)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        rank_idx, r_name, _, r_rew_mult, r_inf_bonus = get_rank_info(u["trophies"])
        d_name, _, d_rew_scale, _, d_inf_bonus = DIFFICULTIES[diff_key]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]
        is_endgame = u["trophies"] >= cfg_int("endgame_threshold")
        _, _, _, smart_focus = calc_hidden_endgame_factors(u["trophies"])

        armed = u["armed_parasite"]
        p_bonus, p_used_label = 0.0, ""
        if is_capture_enabled() and armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {get_parasite_info(armed)[0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        mods: Dict[str, int] = {}
        _m_cnt = 0
        for _mk in BATTLE_MODS:
            if u.get(_mk, 0) and _m_cnt < MAX_ACTIVE_MODS:
                mods[_mk] = 1
                _m_cnt += 1
            else:
                mods[_mk] = 0
        mod_coin_d = sum(v[1] for k, v in BATTLE_MODS.items() if mods.get(k))
        mod_tr_d = sum(v[2] for k, v in BATTLE_MODS.items() if mods.get(k))
        mod_inf_b = sum(v[3] for k, v in BATTLE_MODS.items() if mods.get(k)) if is_capture_enabled() else 0
        mod_xp_d = sum(v[4].get("xp", 0.0) for k, v in BATTLE_MODS.items() if mods.get(k))
        mod_gem_d = sum(v[4].get("gem_ch", 0.0) for k, v in BATTLE_MODS.items() if mods.get(k))
        enemy_crit_ch = 0.40 if mods.get("mod_enemy_crit") else 0.0
        battle_flags = {
            "enemy_crit_mult": 1.8 if mods.get("mod_enemy_crit") else 1.5,
            "enemy_vamp": bool(mods.get("mod_enemy_vamp")),
            "curse_heal": bool(mods.get("mod_curse_heal")),
            "fire_arena": bool(mods.get("mod_fire_arena")),
            "glass_cannon": bool(mods.get("mod_glass_cannon")),
            "player_armor": bool(mods.get("mod_player_armor")),
        }
        total_inf_bonus = r_inf_bonus + d_inf_bonus + p_bonus + u["pity_bonus"] + mod_inf_b + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"]

        t1 = [build_player_unit(c, 1.3 if mods.get("mod_player_hp") else 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"]) for c in deck]
        t2 = await generate_enemy_team(rank_idx, diff_key, player_trophies=u["trophies"])
        if not t2:
            await origin.answer("❌ В базе нет карт-врагов для боя!")
            return
        if mods.get("mod_enemy_hp"):
            for e in t2:
                e["hp"] = int(e["hp"] * 2.2)
                e["max_hp"] = e["hp"]
        if mods.get("mod_enemy_stats"):
            for e in t2:
                e["hp"] = int(e["hp"] * 1.65)
                e["max_hp"] = e["hp"]
                e["atk"] = int(e["atk"] * 1.65)

        logs: List[str] = []
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"{get_battle_sides()[1]} {d_name}", logs)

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

        last_edit_ts, edits_count, winner = time.monotonic(), 0, 0
        st = ctx.active_battles[bid]
        await _battle_sleep(st, min(delay, 1.3))

        for rnd in range(1, 36):
            if st["surrendered"] or not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            if mods.get("mod_glass_cannon"):
                # Стеклянная пушка v4.0.2: враги ходят ПЕРВЫМИ
                if mods.get("mod_enemy_regen"):
                    for e in t2:
                        if e["hp"] > 0 and e["hp"] < e["max_hp"]:
                            e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * 0.12)))
                perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, enemy_crit_ch, True, 1, smart_focus, battle_flags)
                if not any(x["hp"] > 0 for x in t1):
                    winner = 2
                    break
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, crit_ch, True, tb["slot1_actions"], 0.0, battle_flags)
                if not any(x["hp"] > 0 for x in t2):
                    winner = 1
                    break
            else:
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, crit_ch, True, tb["slot1_actions"], 0.0, battle_flags)
                if not any(x["hp"] > 0 for x in t2):
                    winner = 1
                    break
                if mods.get("mod_enemy_regen"):
                    for e in t2:
                        if e["hp"] > 0 and e["hp"] < e["max_hp"]:
                            e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * 0.12)))
                perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, enemy_crit_ch, True, 1, smart_focus, battle_flags)
                if not any(x["hp"] > 0 for x in t1):
                    winner = 2
                    break

            now_t = time.monotonic()
            min_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_gap:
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

        old_ws, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
        ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0
        newbie_xp_m = 2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0
        xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (1.0 + mod_xp_d) * newbie_xp_m * ws_mult
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)
        if winner == 1:
            coins_won = max(
                20,
                int(round(calc_additive_coins(
                    base_coins=random.randint(35, 80),
                    rank_mult=r_rew_mult,
                    diff_mult=d_rew_scale,
                    gp_coins=gp_coins,
                    tree_coins=tb["coins"],
                    mod_coin_d=mod_coin_d,
                    clan_coins=c_bon["coins_mult"],
                    trait_coins=tr_bon["coins_mult"],
                    event_coins=c_event_mult,
                    is_endgame=is_endgame,
                ) * ws_mult)),
            )
            base_tr = random.randint(1, 2) if rank_idx >= 29 else max(5, 18 - int((rank_idx / 28) * 11))
            tr_won = max(1, int(base_tr * d_rew_scale * max(0.5, 1.0 + mod_tr_d) * cfg_float("battle_trophies_mult")))
            await db.add_coins(uid, coins_won)
            await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, 10 if (is_endgame or diff_key in ("nightmare", "crazy")) else 6, apply_streak=True)

            cp_gained = await _award_clan_war_cp_with_traits(uid, 20 if is_endgame else 10, deck)

            gems_won = 0
            gem_ch = cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"] + mod_gem_d + (5.0 if is_endgame else 0.0)
            if (random.random() * 100.0) < gem_ch:
                g_min = max(1, cfg_int("gem_drop_min"))
                g_max = max(g_min, cfg_int("gem_drop_max"))
                gems_won = max(1, int(round(random.randint(g_min, g_max) * d_rew_scale * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"]))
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
                inf_lines.append(f"🦠 <b>{esc(d['name'])}</b>{f' <b>[#{sn:04d}]</b>' if sn else ''}{' ✨<b>SHINY!</b>' if sh else ''} ({fmt_pct(d['chance'])}%)")
            if infected_drops:
                await db.add_quest_progress(uid, "infects", len(infected_drops))
                cp_gained += await _award_clan_war_cp_with_traits(uid, 25 * len(infected_drops), deck)

            new_pity = 0 if infected_drops else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
            await db.update_user(
                uid,
                wins=fresh_u["wins"] + 1,
                total_damage=round(fresh_u["total_damage"] + total_dmg, 1),
                infections_success=fresh_u["infections_success"] + len(infected_drops),
                pity_bonus=new_pity,
            )

            _, new_r_name, _, _, _ = get_rank_info(fresh_u["trophies"] + tr_won)
            rank_up = f"\n🎉 <b>НОВЫЙ РАНГ: {new_r_name}!</b>" if new_r_name != r_name else ""
            res_lines = [
                f"🏆 <b>ПОБЕДА!</b> ({d_name})",
                "━━━━━━━━━━━━━━━━━━",
                f"💰 Монеты: <b>+{coins_won:,}</b>",
                f"🔥 Винстрик: <b>{new_ws}</b> (+{new_ws * 0.1:.1f}% 💰/XP/BP)",
                f"🏆 Кубки: <b>+{tr_won}</b> (Всего: {fresh_u['trophies'] + tr_won}){rank_up}",
                f"💥 Урон: <b>{int(total_dmg):,}</b> (+{round(total_dmg * xp_rate, 1)} XP картам)",
            ]
            if gems_won > 0:
                res_lines.append(f"💎 Дроп Gems: <b>+{gems_won}</b>")
            if cp_gained > 0:
                res_lines.append(f"🔥 Клановая Война: <b>+{cp_gained} CP</b>")
            bp_up_s = f" 🎉 <b>Lvl.{bp_nl}!</b>" if bp_nl > bp_ol else ""
            res_lines.append(f"🎟 Battle Pass: <b>+{bp_won} BP XP</b>{bp_up_s}")
            if cur_drops:
                res_lines.append("🪙 Дроп валют: <b>" + ", ".join(cur_drops) + "</b>")
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_lines:
                res_lines.append("\n🦠💥 <b>ЗАРАЖЁННЫЕ ТРОФЕИ:</b>\n" + "\n".join(inf_lines))
            elif is_capture_enabled():
                res_lines.append(f"\n🎯 Пити ({esc(get_capture_meta()['name'])}): <b>+{new_pity}%</b>")
        else:
            tr_lost = random.randint(25, 45) if rank_idx >= 29 else 4
            await db.add_trophies(uid, -tr_lost)
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            ws_lost = f"💔 Винстрик <b>{old_ws}</b> сгорел!" if old_ws > 0 else ""
            res_lines = [x for x in [
                f"💀 <b>ПОРАЖЕНИЕ ({d_name})</b>",
                "━━━━━━━━━━━━━━━━━━",
                f"🏆 Потеряно кубков: <b>-{tr_lost}</b>",
                ws_lost,
                f"💥 Урон: <b>{int(total_dmg):,}</b> (карты получили опыт!)",
            ] if x]

        _record_battle_end(uid)
        fin_kb = build_battle_fin_kb("⚔️ Ещё бой", f"btl:go:{diff_key}", "🔙 В меню боя", "btl:hub")
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("Battle error: %s", exc)
    finally:
        ctx.active_battles.pop(bid, None)
        ctx.users_in_battle.discard(uid)
        CURRENT_CTX.reset(tok)


async def run_hq_battle_task(ctx: BotRuntimeContext, origin: Message, uid: int, zone: str, diff_key: str, deck: List[Dict[str, Any]]) -> None:
    tok = CURRENT_CTX.set(ctx)
    bid = uuid.uuid4().hex[:10]
    ctx.active_battles[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        tr_bon = _sum_deck_trait_bonuses(deck)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, r_name, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        stage = await db.get_hq_stage(zone, diff_key)
        if not stage:
            return
        zobj = get_hq_zone(zone)
        zone_title, side_label = (zobj["title"], zobj["enemy_side_label"]) if zobj else (zone, zone)
        d_label = HQ_DIFFS[diff_key][0]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]
        is_endgame = u["trophies"] >= cfg_int("endgame_threshold")
        _, _, _, smart_focus = calc_hidden_endgame_factors(u["trophies"])

        armed = u["armed_parasite"]
        p_bonus, p_used_label = 0.0, ""
        if is_capture_enabled() and armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {get_parasite_info(armed)[0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        t1 = [build_player_unit(c, 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"]) for c in deck]
        t2 = await generate_hq_enemy_team(stage, player_trophies=u["trophies"])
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

        last_edit_ts, edits_count, winner = time.monotonic(), 0, 0
        st = ctx.active_battles[bid]
        await _battle_sleep(st, min(delay, 1.3))

        for rnd in range(1, 36):
            if st["surrendered"] or not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t1, t2, True, logs, dmg_tracker, dummy_drops, 0.0, 1.0, 0.0, False, tb["slot1_actions"], 0.0)
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t2, t1, False, logs, dmg_tracker, dummy_drops, 0.0, 1.0, 0.0, False, 1, smart_focus * 0.6)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break

            now_t = time.monotonic()
            min_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_gap:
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

        old_ws, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
        ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0
        xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0) * ws_mult
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)
        if winner == 1:
            c_min, c_max = max(1, int(stage["coins_min"])), max(1, int(stage["coins_max"]))
            coins_won = max(10, int(round(calc_additive_coins(
                base_coins=random.randint(c_min, max(c_min, c_max)),
                gp_coins=gp_coins,
                tree_coins=tb["coins"],
                clan_coins=c_bon["coins_mult"],
                trait_coins=tr_bon["coins_mult"],
                event_coins=c_event_mult,
            ) * ws_mult)))
            g_min, g_max = max(0, int(stage["gems_min"])), max(0, int(stage["gems_max"]))
            gems_won = int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"]) if g_max > 0 else 0
            tr_won = max(0, int(round(int(stage["trophies_win"]) * cfg_float("battle_trophies_mult"))))

            await db.add_coins(uid, coins_won)
            if gems_won > 0:
                await db.add_gems(uid, gems_won)
            if tr_won > 0:
                await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, 10 if diff_key in ("insane", "crazy") else 6, apply_streak=True)
            cp_gained = await _award_clan_war_cp_with_traits(uid, 20 if is_endgame else 10, deck)

            rew_cid = int(stage.get("reward_card_id") or 0)
            rew_card = await db.get_card(rew_cid) if rew_cid > 0 else None
            inf_success, inf_block = False, ""
            if rew_card:
                has_mark = any(e.get("infect_mark") for e in t2)
                mark_b = cfg_float("infect_mark_bonus") if has_mark else 0.0
                tot_bonus = r_inf_bonus + p_bonus + fresh_u["pity_bonus"] + mark_b + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"]
                eff_ch = calc_infect_chance(float(stage["infect_chance"]), tot_bonus, eff_inf_mult)
                _cap_on_hq = is_capture_enabled()
                _eff_hq_ch = eff_ch if _cap_on_hq else calc_infect_chance(float(stage["infect_chance"]), 0.0, l_mult)
                if (random.random() * 100.0) < _eff_hq_ch:
                    inf_success = True
                    sh = roll_shiny()
                    _, sn = await db.give_card(uid, rew_card["id"], is_shiny=sh, is_infected=(1 if _cap_on_hq else 0))
                    if _cap_on_hq:
                        await db.add_quest_progress(uid, "infects", 1)
                    cp_gained += await _award_clan_war_cp_with_traits(uid, 25, deck)
                    _hdr = f"{get_capture_meta()['emoji']}💥 <b>УСПЕШНО ({esc(get_capture_meta()['name']).upper()})!</b>" if _cap_on_hq else "🎁💥 <b>ВЫБИТ ТРОФЕЙ ЛОКАЦИИ!</b>"
                    inf_block = f"\n{_hdr}\n• {get_rarity(rew_card['rarity'])['emoji']} <b>{esc(rew_card['name'])}</b>{f' <b>[#{sn:04d}]</b>' if sn else ''}{' ✨<b>SHINY!</b>' if sh else ''} ({fmt_pct(_eff_hq_ch)}%)"
                else:
                    _miss_lbl = f"{get_capture_meta()['emoji']} {esc(get_capture_meta()['name'])}" if _cap_on_hq else "🎁 Трофей"
                    inf_block = f"\n{_miss_lbl} <b>{esc(rew_card['name'])}</b> не выпал (шанс {fmt_pct(_eff_hq_ch)}%)"

            new_pity = 0 if inf_success else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
            await db.update_user(uid, wins=fresh_u["wins"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1), infections_success=fresh_u["infections_success"] + (1 if inf_success else 0), pity_bonus=new_pity)

            _, new_r_name, _, _, _ = get_rank_info(fresh_u["trophies"] + tr_won)
            rank_up = f"\n🎉 <b>НОВЫЙ РАНГ: {new_r_name}!</b>" if new_r_name != r_name else ""
            res_lines = [
                f"🏆 <b>ПОБЕДА В {esc(zone_title.upper())}!</b> ({d_label})",
                "━━━━━━━━━━━━━━━━━━",
                f"💰 Монеты: <b>+{coins_won:,}</b>",
                f"🔥 Винстрик: <b>{new_ws}</b> (+{new_ws * 0.1:.1f}% 💰/XP/BP)",
                f"💎 Gems: <b>+{gems_won}</b>" if gems_won > 0 else "",
                f"🏆 Кубки: <b>+{tr_won}</b>{rank_up}" if tr_won > 0 else "",
                f"🔥 Клановая Война: <b>+{cp_gained} CP</b>" if cp_gained > 0 else "",
                f"🎟 Battle Pass: <b>+{bp_won} BP XP</b>" + (f" 🎉 <b>Lvl.{bp_nl}!</b>" if bp_nl > bp_ol else ""),
                f"💥 Урон: <b>{int(total_dmg):,}</b>",
            ]
            res_lines = [x for x in res_lines if x]
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_block:
                res_lines.append(inf_block)
            if not inf_success and is_capture_enabled():
                res_lines.append(f"🎯 Пити ({esc(get_capture_meta()['name'])}): <b>+{new_pity}%</b>")
        else:
            tr_lost = max(0, int(stage["trophies_lose"]))
            if tr_lost > 0:
                await db.add_trophies(uid, -tr_lost)
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            ws_lost = f"\n💔 Винстрик <b>{old_ws}</b> сгорел!" if old_ws > 0 else ""
            res_lines = [f"💀 <b>ПОРАЖЕНИЕ В {esc(zone_title.upper())} ({d_label})</b>", "━━━━━━━━━━━━━━━━━━", (f"🏆 Кубки: <b>-{tr_lost}</b>" if tr_lost else "🛡 Кубки не сняты.") + ws_lost, f"💥 Урон: <b>{int(total_dmg):,}</b>"]

        _record_battle_end(uid)
        fin_kb = build_battle_fin_kb("⚔️ Ещё штурм", f"hq:go:{zone}:{diff_key}", f"🔙 В {zone_title}", f"hq:hub:{zone}")
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("HQ battle error: %s", exc)
    finally:
        ctx.active_battles.pop(bid, None)
        ctx.users_in_battle.discard(uid)
        CURRENT_CTX.reset(tok)


async def run_tg_battle_task(ctx: BotRuntimeContext, origin: Message, uid: int, mode_key: str, deck: List[Dict[str, Any]]) -> None:
    tok = CURRENT_CTX.set(ctx)
    bid = uuid.uuid4().hex[:10]
    ctx.active_battles[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        tr_bon = _sum_deck_trait_bonuses(deck)
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, _, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        m_name = TG_MODES[mode_key]
        tg_name = cfg_str("tg_name") or "🪲 Bug Event"
        allow_inf = cfg_str("tg_allow_infect") == "1"
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"]

        tg_rew_cid = cfg_int(f"tg_inf_card_{mode_key}")
        use_stage_reward = bool(allow_inf and tg_rew_cid > 0)

        armed = u["armed_parasite"]
        p_bonus, p_used_label = 0.0, ""
        if allow_inf and armed in PARASITES and u[PARASITES[armed][1]] > 0:
            await db.add_parasite(uid, armed, -1)
            p_bonus = cfg_float(f"p_{armed}_bonus")
            p_used_label = f" | {PARASITES[armed][0]}"
            if u[PARASITES[armed][1]] - 1 <= 0:
                await db.update_user(uid, armed_parasite="none")

        mode_inf_bonus = {"easy": 0, "med": 5, "hard": 12, "insane": 20}.get(mode_key, 0)
        total_inf_bonus = r_inf_bonus + mode_inf_bonus + p_bonus + u["pity_bonus"] + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"]

        t1 = [build_player_unit(c, 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"]) for c in deck]
        t2 = await generate_tg_enemy_team(mode_key)
        if not t2:
            await origin.answer("❌ Для этой сложности Ивента не выбраны враги!")
            return

        # 💀 Скейлинг под топов на Hard & Insane (> 5 000 🏆: +10% HP / +8% ATK за каждые 5k, кап +60%/+45%)
        if mode_key in ("hard", "insane") and int(u["trophies"]) > 5000:
            steps_5k = (int(u["trophies"]) - 5000) / 5000.0
            sc_hp = 1.0 + min(0.60, steps_5k * 0.10)
            sc_atk = 1.0 + min(0.45, steps_5k * 0.08)
            for e in t2:
                e["hp"] = int(round(e["hp"] * sc_hp))
                e["max_hp"] = e["hp"]
                e["atk"] = int(round(e["atk"] * sc_atk))

        # 🎲 Случайный «Баг боя» (Bug Event, по умолчанию 30% шанс)
        bug_key: Optional[str] = None
        bug_ch = cfg_float("bug_chance_pct")
        if bug_ch > 0 and (random.random() * 100.0) < bug_ch:
            bug_key = random.choice(list(BUG_BATTLE_ANOMALIES.keys()))

        logs: List[str] = []
        bug_crit_bonus = 0.0
        enemy_goes_first = False
        if bug_key == "golden_bug":
            avg_hp = sum(e["hp"] for e in t2) / max(1, len(t2))
            avg_atk = sum(e["atk"] for e in t2) / max(1, len(t2))
            gb_hp = max(45, int(avg_hp * 0.45))
            gb_atk = max(10, int(avg_atk * 0.45))
            t2.append({
                "card_id": 0, "name": "🐞 Golden Bug", "rarity": "exclusive",
                "class_type": "Movable", "hp": gb_hp, "max_hp": gb_hp, "atk": gb_atk,
                "b_dmg": 1.0, "b_hp": 1.0, "is_shiny": 1, "is_infected": 0, "trait": "",
                "burn": 0, "heal_eff": 1.0, "inv_id": 0, "equip_slot": 0,
                "infect_mark": False, "is_converted": False, "revived": False, "is_golden_bug": True,
            })
            logs.append("🐞 <b>СБОЙ! Появился Золотой Жук (+💎 Gems и +50% лута)!</b>")
        elif bug_key == "dupe_glitch":
            if len(t2) < MAX_DECK_SIZE:
                clone = dict(random.choice(t2))
                t2.append(clone)
            else:
                for e in t2:
                    e["hp"] = int(round(e["hp"] * 1.40))
                    e["max_hp"] = e["hp"]
                    e["atk"] = int(round(e["atk"] * 1.20))
            logs.append("💾 <b>СБОЙ ДЮПА! Враги усилились (+40% HP/+20% ATK) — награда x2 и x2 шанс инфекта!</b>")
        elif bug_key == "code_inversion":
            for unit in t1 + t2:
                unit["atk"] = max(1, int(round(unit["atk"] * 1.60)))
            bug_crit_bonus = 0.35
            enemy_goes_first = mode_key in ("hard", "insane")
            first_s = " Враг бьёт ПЕРВЫМ!" if enemy_goes_first else ""
            logs.append(f"🔀 <b>ИНВЕРСИЯ КОДА! Всем ATK x1.6 и +35% крит!{first_s} (+25% лута, +5 BP)</b>")

        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"Event {m_name}", logs)

        e_focus, e_crit_base, e_crit_m, e_regen_pct, e_vamp_pct = TG_HARDCORE_SPECS.get(mode_key, (15.0, 0.0, 1.5, 0.0, 0.0))
        ev_battle_flags = {
            "enemy_crit_mult": e_crit_m,
            "enemy_vamp_pct": e_vamp_pct,
        }

        dmg_tracker: Dict[int, float] = {}
        infected_drops: List[Dict[str, Any]] = []
        delay = max(0.55, cfg_float("battle_delay_sec") / max(1.0, tb["speed"]))
        bug_ico = {"golden_bug": " 🐞", "dupe_glitch": " 💾x2", "code_inversion": " 🔀"}.get(bug_key or "", "")
        title = f"🪲 {m_name}{bug_ico}{p_used_label}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏳️ Сдаться", callback_data=f"btl:surr:{bid}")]])

        msg: Optional[Message] = None
        flood_until = 0.0
        init_text = render_battle_screen(title, u["full_name"], t1, m_name, t2, logs, 0, 0, enemy_side_label="Bug Event", slot1_actions=tb["slot1_actions"])
        for _ in range(2):
            try:
                msg = await asyncio.wait_for(origin.answer(init_text, reply_markup=kb), timeout=12.0)
                break
            except TelegramRetryAfter as e:
                flood_until = time.monotonic() + e.retry_after + 1.0
                await asyncio.sleep(min(e.retry_after + 0.5, 30.0))
            except Exception:
                break

        last_edit_ts, edits_count, winner = time.monotonic(), 0, 0
        st = ctx.active_battles[bid]
        await _battle_sleep(st, min(delay, 1.3))
        per_kill_inf = allow_inf and (not use_stage_reward)
        dupe_inf_mult = 2.0 if bug_key == "dupe_glitch" else 1.0

        for rnd in range(1, 36):
            if st["surrendered"] or not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

            if enemy_goes_first:
                if e_regen_pct > 0:
                    for e in t2:
                        if e["hp"] > 0 and e["hp"] < e["max_hp"]:
                            e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * e_regen_pct)))
                perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, e_crit_base + bug_crit_bonus, per_kill_inf, 1, e_focus, ev_battle_flags)
                if not any(x["hp"] > 0 for x in t1):
                    winner = 2
                    break
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult * dupe_inf_mult, bug_crit_bonus, per_kill_inf, tb["slot1_actions"], 0.0, ev_battle_flags)
                if not any(x["hp"] > 0 for x in t2):
                    winner = 1
                    break
            else:
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult * dupe_inf_mult, bug_crit_bonus, per_kill_inf, tb["slot1_actions"], 0.0, ev_battle_flags)
                if not any(x["hp"] > 0 for x in t2):
                    winner = 1
                    break
                if e_regen_pct > 0:
                    for e in t2:
                        if e["hp"] > 0 and e["hp"] < e["max_hp"]:
                            e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * e_regen_pct)))
                perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult, e_crit_base + bug_crit_bonus, per_kill_inf, 1, e_focus, ev_battle_flags)
                if not any(x["hp"] > 0 for x in t1):
                    winner = 2
                    break

            now_t = time.monotonic()
            min_gap = 1.4 if edits_count == 0 else max(delay, 3.0)
            if msg is not None and now_t >= flood_until and (now_t - last_edit_ts) >= min_gap:
                screen = render_battle_screen(title, u["full_name"], t1, m_name, t2, logs, rnd, len(infected_drops), enemy_side_label="Bug Event", slot1_actions=tb["slot1_actions"])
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

        old_ws, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
        ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0

        xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0) * ws_mult
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))
            await db.add_bug_daily_progress(uid, "bug_dmg", int(total_dmg))

        lvl_ups: List[str] = []
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if not it:
                continue
            tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
            nl, nx, ups = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
            await db.update_inv_xp(iid, nl, nx)
            if ups > 0:
                lvl_ups.append(f"⭐ {esc(it['name'])} ➔ Lvl.{nl}!")

        fresh_u = await db.get_user(uid)
        tg_cur_id = cfg_int("tg_currency_id")
        cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
        cur_name = cur_obj["name"] if cur_obj else "🪲 Bug Bytes"

        if winner == 1:
            r_min, r_max = max(1, cfg_int(f"tg_rew_{mode_key}_min")), max(1, cfg_int(f"tg_rew_{mode_key}_max"))
            bug_cur_mult = {"golden_bug": 1.5, "dupe_glitch": 2.0, "code_inversion": 1.25}.get(bug_key or "", 1.0)
            legs_won = max(1, int(round(random.randint(r_min, max(r_min, r_max)) * bug_cur_mult)))
            if tg_cur_id > 0:
                await db.add_user_currency(uid, tg_cur_id, legs_won)
            new_bal = await db.get_user_currency_bal(uid, tg_cur_id) if tg_cur_id > 0 else 0

            base_c = {"easy": 35, "med": 70, "hard": 130, "insane": 240}.get(mode_key, 40)
            coins_won = max(10, int(round(
                calc_additive_coins(base_coins=base_c, gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"], trait_coins=tr_bon["coins_mult"], event_coins=c_event_mult)
                * ws_mult
            )))
            await db.add_coins(uid, coins_won)
            await db.add_quest_progress(uid, "wins", 1)
            await db.add_bug_daily_progress(uid, "bug_wins", 1)
            if mode_key in ("med", "hard", "insane"):
                await db.add_bug_daily_progress(uid, "bug_med_hard", 1)
            if bug_key:
                await db.add_bug_daily_progress(uid, "bug_anomaly", 1)

            bp_base = {"easy": 8, "med": 10, "hard": 14, "insane": 20}.get(mode_key, 8) + (5 if bug_key == "code_inversion" else 0)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, bp_base, apply_streak=True)
            cp_gained = await _award_clan_war_cp_with_traits(uid, 20 if mode_key == "insane" else 10, deck)

            gems_won = 0
            if (random.random() * 100.0) < (cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"]):
                g_min, g_max = max(1, cfg_int("gem_drop_min")), max(1, cfg_int("gem_drop_max"))
                gems_won = int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"])
            gb_gems = 0
            if bug_key == "golden_bug":
                gb_gems = random.randint(5, 12)
                gems_won += gb_gems
            if gems_won > 0:
                await db.add_gems(uid, gems_won)

            inf_lines, inf_miss_line, got_inf_cnt = [], "", 0
            if use_stage_reward:
                rew_card = await db.get_card(tg_rew_cid)
                if rew_card:
                    has_mark = any(e.get("infect_mark") for e in t2)
                    mark_b = cfg_float("infect_mark_bonus") if has_mark else 0.0
                    eff_ch = calc_infect_chance(cfg_float(f"tg_inf_chance_{mode_key}"), r_inf_bonus + p_bonus + fresh_u["pity_bonus"] + mark_b + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"], eff_inf_mult * dupe_inf_mult)
                    if (random.random() * 100.0) < eff_ch:
                        sh = roll_shiny()
                        _, sn = await db.give_card(uid, rew_card["id"], is_shiny=sh, is_infected=1)
                        inf_lines.append(f"🦠 <b>{esc(rew_card['name'])}</b>{f' <b>[#{sn:04d}]</b>' if sn else ''}{' ✨<b>SHINY!</b>' if sh else ''} ({fmt_pct(eff_ch)}%)")
                        got_inf_cnt = 1
                    else:
                        inf_miss_line = f"\n🦠 Заражение <b>{esc(rew_card['name'])}</b> не сработало (шанс {fmt_pct(eff_ch)}%)"
            else:
                for d in infected_drops:
                    sh = roll_shiny()
                    _, sn = await db.give_card(uid, d["card_id"], is_shiny=sh, is_infected=1)
                    inf_lines.append(f"🦠 <b>{esc(d['name'])}</b>{f' <b>[#{sn:04d}]</b>' if sn else ''}{' ✨<b>SHINY!</b>' if sh else ''} ({fmt_pct(d['chance'])}%)")
                got_inf_cnt = len(infected_drops)

            if got_inf_cnt > 0:
                await db.add_quest_progress(uid, "infects", got_inf_cnt)
                cp_gained += await _award_clan_war_cp_with_traits(uid, 25 * got_inf_cnt, deck)

            new_pity = 0 if got_inf_cnt > 0 else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
            await db.update_user(uid, wins=fresh_u["wins"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1), infections_success=fresh_u["infections_success"] + got_inf_cnt, pity_bonus=new_pity)

            res_lines = [
                f"🏆 <b>ПОБЕДА В {esc(tg_name.upper())}!</b> ({m_name})",
                "━━━━━━━━━━━━━━━━━━",
            ]
            if bug_key:
                b_ttl, _ = BUG_BATTLE_ANOMALIES[bug_key]
                gb_s = f" (+{gb_gems} 💎 за Жука!)" if gb_gems > 0 else ""
                res_lines.append(f"🎲 <b>Сработал Баг: {b_ttl}</b>{gb_s}")
            res_lines.extend([
                f"Награда: <b>+{legs_won:,} {esc(cur_name)}</b> (Всего: <b>{new_bal:,}</b>)",
                f"💰 Монеты: <b>+{coins_won:,}</b>",
                f"🔥 Винстрик: <b>{new_ws}</b> (+{new_ws * 0.1:.1f}% 💰/XP/BP)",
                f"💥 Урон: <b>{int(total_dmg):,}</b>",
            ])
            if gems_won > 0:
                res_lines.append(f"💎 Дроп Gems: <b>+{gems_won}</b>")
            if cp_gained > 0:
                res_lines.append(f"🔥 Клановая Война: <b>+{cp_gained} CP</b>")
            res_lines.append(f"🎟 Battle Pass: <b>+{bp_won} BP XP</b>" + (f" 🎉 <b>Lvl.{bp_nl}!</b>" if bp_nl > bp_ol else ""))
            if lvl_ups:
                res_lines.append("📈 Прокачка: " + ", ".join(lvl_ups[:3]))
            if inf_lines:
                res_lines.append("\n🦠💥 <b>ЗАРАЖЁННЫЕ ТРОФЕИ:</b>\n" + "\n".join(inf_lines))
            elif inf_miss_line:
                res_lines.append(inf_miss_line)
        else:
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            ws_lost = f"\n💔 Винстрик <b>{old_ws}</b> сгорел!" if old_ws > 0 else ""
            res_lines = [f"💀 <b>ПОРАЖЕНИЕ В ИВЕНТЕ ({m_name})</b>", "━━━━━━━━━━━━━━━━━━", f"🛡 Кубки в ивенте не снимаются!{ws_lost}", f"💥 Урон: <b>{int(total_dmg):,}</b>"]

        _record_battle_end(uid)
        fin_kb = build_battle_fin_kb("⚔️ Ещё бой", f"tg:go:{mode_key}", "🔙 К ивент-боям", "tg:hub")
        await _deliver_battle_final(msg, origin, "\n".join(res_lines), fin_kb, flood_until)
    except Exception as exc:
        logger.exception("Event battle error: %s", exc)
    finally:
        ctx.active_battles.pop(bid, None)
        ctx.users_in_battle.discard(uid)
        CURRENT_CTX.reset(tok)




# ==============================================================================
# 10. КРЕЙТЫ (⚡ OPEN25, 🍀 DOUBLE LUCKY + КЛАН, 💵 АВТОПРОДАЖА ✨ SHINY) И ЛАБА
# ==============================================================================

async def _execute_crate_roll(uid: int, cid: int, amt: int, pre_paid: bool = False, title_prefix: str = "") -> Tuple[str, Optional[str]]:
    """Общий движок открытия крейта (для обычных крейтов и скидочных крейтов 🕵️‍♂️ Торговца)."""
    cr = await db.get_crate(cid)
    if not cr:
        return "❌ Крейт не найден.", None
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    gp_lucky = 2.0 if await db.has_pass(uid, "double_lucky") else 1.0
    as_ids = get_user_crate_autosell(u, cid)
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, _, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], gp_lucky, c_bon["crate_luck_add"])

    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    if not probs:
        return "❌ Крейт пуст!", None

    if not pre_paid:
        await db.add_user_currency(uid, cr["currency_id"], -(cr["price"] * amt))

    await db.add_quest_progress(uid, "crates", amt)
    await db.add_clan_war_cp(uid, 5 * amt)

    pool = [co for co, _ in probs]
    weights = [p for _, p in probs]
    dropped = random.choices(pool, weights=weights, k=amt)

    kept_summary: Dict[Tuple[str, str, int, int], int] = {}
    sold_summary: Dict[Tuple[str, str, int], int] = {}
    autosold_cnt = autosold_coins = shiny_saved = 0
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
                shiny_saved += 1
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
        f"🎉 <b>{title_prefix}ОТКРЫТО {amt}x «{esc(cr['name'])}»</b>",
        f"Остаток: <b>{new_bal:,} {esc(cur_name)}</b>" + (f" | 🍀 Luck x{eff_luck}" if eff_luck > 1.0 else ""),
        "━━━━━━━━━━━━━━━━━━",
    ]
    for (r_ico, name, sh, sn), cnt in kept_summary.items():
        lines.append(f"• {r_ico} {'✨<b>SHINY</b> ' if sh else ''}<b>{esc(name)}</b>{f' <b>[#{sn:04d}]</b>' if sn else ''} — x{cnt}")
    if sold_summary:
        lines.append(f"\n💵 <b>Автопродано: {autosold_cnt} шт. (+{autosold_coins:,} 💰):</b>")
        for (r_ico, name, pr), cnt in sold_summary.items():
            lines.append(f"   • {r_ico} <s>{esc(name)}</s> x{cnt} (+{pr * cnt:,} 💰)")
    if shiny_saved > 0:
        lines.append(f"\n✨ <b>Защита автопродажи:</b> {shiny_saved} ✨ Shiny сохранено в инвентарь!")
    return "\n".join(lines), photo


async def render_event_crate_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    has_open25 = await db.has_pass(uid, "open25")
    tg_name = cfg_str("tg_name") or "🦃 Thanksgiving Event"
    tg_cid = cfg_int("tg_crate_id")
    tg_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(tg_cur_id) if tg_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🍗 Turkey Legs"
    cur_bal = await db.get_user_currency_bal(uid, tg_cur_id)
    l_mult, l_sec, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], 2.0 if has_lucky2 else 1.0, c_bon["crate_luck_add"])

    cr = await db.get_crate(tg_cid) if tg_cid > 0 else None
    if not cr or not cr["active"]:
        await render_view(target, f"📦 <b>{esc(tg_name)} — ИВЕНТОВЫЙ КРЕЙТ</b>\nБаланс: <b>{cur_bal} {esc(cur_name)}</b>\n<i>Ивентовый крейт ещё не выбран.</i>", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔄 Обновить", callback_data="lab:home")]]))
        return

    cr_cur = await db.get_currency(cr["currency_id"]) if cr["currency_id"] else None
    cr_cur_name = cr_cur["name"] if cr_cur else "💰 Монет"
    bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    base_probs = {co["id"]: p for co, p in calc_crate_probs(cr["cards"], all_c, 1.0)}
    as_ids = get_user_crate_autosell(u, cr["id"])

    lines = [
        f"📦 <b>{esc(cr['name'])}</b>",
        f"<i>{esc(cr['description'])}</i>" if cr["description"] else "",
        f"💵 Цена: <b>{cr['price']} {esc(cr_cur_name)}</b> | Баланс: <b>{bal:,}</b>",
        f"✨ Шанс Shiny: <b>{fmt_pct(cfg_float('shiny_chance_pct'))}%</b> <i>(Luck не влияет)</i>",
    ]
    if eff_luck > 1.0:
        lines.append(f"🍀 <b>Общий Luck: x{eff_luck}</b>")
    if as_ids:
        lines.append(f"💵 <b>Автопродажа:</b> {len(as_ids)} юнит. <i>(✨ Shiny защищены)</i>")
    lines.extend(["━━━━━━━━━━━━━━━━━━", "🎲 <b>Шансы выпадения:</b>"])
    for co, p in sorted(probs, key=lambda x: x[1], reverse=True):
        bp = base_probs.get(co["id"], p)
        diff_tag = f" <i>(было {fmt_pct(bp)}%)</i>" if (eff_luck > 1.0 and abs(p - bp) > 1e-6) else ""
        lines.append(f"• {get_rarity(co['rarity'])['emoji']} <b>{esc(co['name'])}</b>{' 💵' if co['id'] in as_ids else ''} — <b>{fmt_pct(p)}%</b>{diff_tag}")

    rows = [[InlineKeyboardButton(text=f"x1 ({cr['price']})", callback_data=f"cr:o:{cr['id']}:1"), InlineKeyboardButton(text=f"x5 ({cr['price'] * 5})", callback_data=f"cr:o:{cr['id']}:5"), InlineKeyboardButton(text=f"x10 ({cr['price'] * 10})", callback_data=f"cr:o:{cr['id']}:10")]]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({cr['price'] * 25:,})", callback_data=f"cr:o:{cr['id']}:25")])
    rows.append([InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cr['id']}"), InlineKeyboardButton(text="🏪 Ивент-Магазин", callback_data="evsh:home")])
    rows.append([InlineKeyboardButton(text="⚔️ К ивент-боям", callback_data="tg:hub"), InlineKeyboardButton(text="🔄 Обновить", callback_data="evcr:home")])
    await render_view(target, "\n".join(x for x in lines if x != ""), InlineKeyboardMarkup(inline_keyboard=rows), photo=cr.get("photo_id") or None)


async def render_lab(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    if is_user_in_event(u):
        await render_event_crate_hub(target, uid)
        return

    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    all_crates = await db.list_crates(active_only=True)
    tg_enabled, tg_cid = cfg_str("tg_enabled") == "1", cfg_int("tg_crate_id")
    crates = [cr for cr in all_crates if not (tg_enabled and tg_cid > 0 and cr["id"] == tg_cid)]
    curs = {c["id"]: c["name"] for c in await db.list_currencies()}
    u_curs = await db.get_user_currencies(uid)
    l_mult, _, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], 2.0 if has_lucky2 else 1.0, c_bon["crate_luck_add"])

    cp, cb_ = cfg_int("p_common_price"), cfg_float("p_common_bonus")
    up, ub = cfg_int("p_upgraded_price"), cfg_float("p_upgraded_bonus")
    ep, eb = cfg_int("p_elite_price"), cfg_float("p_elite_bonus")
    extra_bal = " | ".join(f"{esc(c['name'])}: <b>{c['amount']}</b>" for c in u_curs)
    merch = await db.get_active_merchant()

    text = (
        f"📦 <b>КРЕЙТЫ И ЛАБОРАТОРИЯ</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u.get('gems', 0):,}</b>" + (f"\n🪙 {extra_bal}" if extra_bal else "") + "\n"
        + (f"{get_capture_meta()['emoji']} {esc(get_capture_meta()['item'])}: Обыч. <b>{u['p_common']}</b> | Улучш. <b>{u['p_upgraded']}</b> | Элит. <b>{u['p_elite']}</b>\n"
           f"🧪 <b>{esc(get_capture_meta()['item'])}:</b> {get_capture_meta()['emoji']} +{fmt_pct(cb_)}% ({cp}💰) | ☣️ +{fmt_pct(ub)}% ({up}💰) | 💎 +{fmt_pct(eb)}% ({ep}💰)\n\n" if is_capture_enabled() else "\n")
        + f"📦 <b>Крейты</b> (✨ Shiny: {fmt_pct(cfg_float('shiny_chance_pct'))}%):"
        + (f"\n🍀 <b>Ваш Luck в крейтах: x{eff_luck}</b>" if eff_luck > 1.0 else "")
        + ("\n🕵️‍♂️ <b>Странствующий Торговец на месте — крейты -50%!</b>" if merch else "")
    )
    rows: List[List[InlineKeyboardButton]] = []
    if merch:
        rows.append([InlineKeyboardButton(text="🕵️‍♂️ К Странствующему Торговцу (-50% крейты!)", callback_data="merch:home")])
    if is_capture_enabled():
        cm = get_capture_meta()
        rows.extend([
            [InlineKeyboardButton(text=f"{cm['emoji']} Обыч. ({cp}💰)", callback_data="lab:pview:common"), InlineKeyboardButton(text=f"☣️ Улучш. ({up}💰)", callback_data="lab:pview:upgraded")],
            [InlineKeyboardButton(text=f"💎 Элит. {cm['item'][:12]} ({ep}💰)", callback_data="lab:pview:elite")],
            [InlineKeyboardButton(text="⚗️ 3➔1 Улучш.", callback_data="lab:cr:upgraded:1"), InlineKeyboardButton(text="МАКС ➔ Улучш.", callback_data="lab:cr:upgraded:max")],
            [InlineKeyboardButton(text="⚗️ 3➔1 Элит.", callback_data="lab:cr:elite:1"), InlineKeyboardButton(text="МАКС ➔ Элит.", callback_data="lab:cr:elite:max")],
        ])
    for cr in crates:
        cname = "💰" if cr["currency_id"] == 0 else ("💎" if cr["currency_id"] == -1 else curs.get(cr["currency_id"], "💰"))
        rows.append([InlineKeyboardButton(text=f"📦 {cr['name']} — {cr['price']} {cname}", callback_data=f"cr:i:{cr['id']}")])
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_parasite_buy_menu(target: Message | CallbackQuery, uid: int, p_key: str):
    u = await db.get_user(uid)
    name, col, price, bon = get_parasite_info(p_key)
    max_can = u["coins"] // price if price > 0 else 0
    text = f"🧪 <b>ПОКУПКА: {name}</b>\n━━━━━━━━━━━━━━━━━━\n💰 Баланс: <b>{u['coins']:,}</b> | В наличии: <b>{u[col]}</b>\n🦠 Бонус: <b>+{fmt_pct(bon)}%</b> | Цена: <b>{price} 💰</b>"
    rows = [
        [InlineKeyboardButton(text=f"x1 ({price}💰)", callback_data=f"lab:b:{p_key}:1"), InlineKeyboardButton(text=f"x3 ({price * 3}💰)", callback_data=f"lab:b:{p_key}:3"), InlineKeyboardButton(text=f"x5 ({price * 5}💰)", callback_data=f"lab:b:{p_key}:5")],
        [InlineKeyboardButton(text=f"x10 ({price * 10}💰)", callback_data=f"lab:b:{p_key}:10"), InlineKeyboardButton(text=f"x25 ({price * 25}💰)", callback_data=f"lab:b:{p_key}:25")],
    ]
    if max_can > 0:
        rows.append([InlineKeyboardButton(text=f"🔥 Купить МАКС ({max_can} шт. = {max_can * price:,}💰)", callback_data=f"lab:b:{p_key}:max")])
    rows.append([InlineKeyboardButton(text="🔙 В Лабораторию", callback_data="lab:home")])
    await render_view(target, text, InlineKeyboardMarkup(inline_keyboard=rows))


async def render_crate_info_view(target: Message | CallbackQuery, uid: int, cid: int):
    cr = await db.get_crate(cid)
    if not cr or not cr["active"]:
        await render_lab(target, uid)
        return
    u = await db.get_user(uid)
    if is_user_in_event(u) and cid == cfg_int("tg_crate_id"):
        await render_event_crate_hub(target, uid)
        return

    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    has_lucky2 = await db.has_pass(uid, "double_lucky")
    has_open25 = await db.has_pass(uid, "open25")
    cur_obj = await db.get_currency(cr["currency_id"]) if cr["currency_id"] else None
    cur_name = cur_obj["name"] if cur_obj else "💰 Монет"
    bal = await db.get_user_currency_bal(uid, cr["currency_id"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, l_sec, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], 2.0 if has_lucky2 else 1.0, c_bon["crate_luck_add"])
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
        if c_bon["crate_luck_add"] > 0:
            src_parts.append(f"🏰 Клан +{c_bon['crate_luck_add']}")
        lines.append(f"🍀 <b>Общий Luck: x{eff_luck}</b> ({' + '.join(src_parts)})")
    if as_ids:
        lines.append(f"💵 <b>Автопродажа:</b> {len(as_ids)} юнит. <i>(✨ Shiny сохраняются!)</i>")
    lines.extend(["━━━━━━━━━━━━━━━━━━", "🎲 <b>Шансы выпадения:</b>"])
    for co, p in sorted(probs, key=lambda x: x[1], reverse=True):
        bp = base_probs.get(co["id"], p)
        diff_tag = f" <i>(было {fmt_pct(bp)}%)</i>" if (eff_luck > 1.0 and abs(p - bp) > 1e-6) else ""
        lines.append(f"• {get_rarity(co['rarity'])['emoji']} <b>{esc(co['name'])}</b>{' 💵' if co['id'] in as_ids else ''} — <b>{fmt_pct(p)}%</b>{diff_tag}")

    rows = [[InlineKeyboardButton(text=f"x1 ({cr['price']})", callback_data=f"cr:o:{cid}:1"), InlineKeyboardButton(text=f"x5 ({cr['price'] * 5})", callback_data=f"cr:o:{cid}:5"), InlineKeyboardButton(text=f"x10 ({cr['price'] * 10})", callback_data=f"cr:o:{cid}:10")]]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({cr['price'] * 25:,})", callback_data=f"cr:o:{cid}:25")])
    rows.append([InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cid}"), InlineKeyboardButton(text="🔙 Назад", callback_data="lab:home")])
    await render_view(target, "\n".join(x for x in lines if x != ""), InlineKeyboardMarkup(inline_keyboard=rows), photo=cr.get("photo_id") or None)


async def render_crate_autosell(target: Message | CallbackQuery, uid: int, cid: int):
    cr = await db.get_crate(cid)
    if not cr:
        await render_lab(target, uid)
        return
    u = await db.get_user(uid)
    as_ids = get_user_crate_autosell(u, cid)
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    crate_cards = sorted([all_c[str(k)] for k, w in cr["cards"].items() if str(k) in all_c and float(w) > 0], key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]))
    txt = f"💵 <b>АВТОПРОДАЖА: «{esc(cr['name'])}»</b>\n✨ <b>✨ Shiny никогда не продаются!</b>\nВыбрано: <b>{len(as_ids)} / {len(crate_cards)}</b>"
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="✅ Отметить всех", callback_data=f"cr:asall:{cid}"), InlineKeyboardButton(text="🧹 Снять всех", callback_data=f"cr:asclr:{cid}")]]
    for c in crate_cards:
        rows.append([InlineKeyboardButton(text=f"{'✅ ' if c['id'] in as_ids else '⬜ '}{get_rarity(c['rarity'])['emoji']} {c['name']} (+{get_unit_sell_price(c['rarity'])} 💰)", callback_data=f"cr:ast:{cid}:{c['id']}")])
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data=f"cr:i:{cid}")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(MenuBtnFilter("crates"))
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
    if pk in PARASITES:
        await render_parasite_buy_menu(cb, cb.from_user.id, pk)
    await cb.answer()


@router.callback_query(F.data.startswith("lab:b:"))
async def cb_lab_buy(cb: CallbackQuery):
    _, _, pk, amt_s = cb.data.split(":")
    if pk not in PARASITES:
        return
    name, _, price, _ = get_parasite_info(pk)
    u = await db.get_user(cb.from_user.id)
    amt = (u["coins"] // price if price > 0 else 0) if amt_s == "max" else max(1, int(amt_s))
    if amt <= 0 or u["coins"] < price * amt:
        await cb.answer("Недостаточно монет!", show_alert=True)
        return
    await db.add_coins(u["user_id"], -(price * amt))
    await db.add_parasite(u["user_id"], pk, amt)
    await cb.answer(f"✅ Куплено {amt}x {name}!", show_alert=True)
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
    await render_crate_info_view(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("cr:as:"))
async def cb_cr_autosell(cb: CallbackQuery):
    await render_crate_autosell(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("cr:ast:"))
async def cb_cr_autosell_toggle(cb: CallbackQuery):
    _, _, cid_s, card_s = cb.data.split(":")
    cid, card_id = int(cid_s), int(card_s)
    cur = get_user_crate_autosell(await db.get_user(cb.from_user.id), cid)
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
        await db.set_crate_autosell_ids(cb.from_user.id, cid, {int(k) for k, w in cr["cards"].items() if str(k).isdigit() and float(w) > 0})
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer("✅ Все отмечены!")


@router.callback_query(F.data.startswith("cr:asclr:"))
async def cb_cr_autosell_clr(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    await db.set_crate_autosell_ids(cb.from_user.id, cid, set())
    await render_crate_autosell(cb, cb.from_user.id, cid)
    await cb.answer("🧹 Очищено!")


@router.callback_query(F.data.startswith("cr:o:"))
async def cb_cr_open(cb: CallbackQuery):
    _, _, cid_s, amt_s = cb.data.split(":")
    cid, amt = int(cid_s), int(amt_s)
    uid = cb.from_user.id
    if amt not in (1, 5, 10, 25):
        return
    if amt == 25 and not await db.has_pass(uid, "open25"):
        await cb.answer("⚡ Для x25 нужен активированный Геймпасс Open25!", show_alert=True)
        return
    cr = await db.get_crate(cid)
    if not cr or not cr["active"]:
        await cb.answer("Крейт недоступен.", show_alert=True)
        return
    cost = cr["price"] * amt
    if await db.get_user_currency_bal(uid, cr["currency_id"]) < cost:
        await cb.answer(f"Недостаточно средств! Нужно {cost:,}.", show_alert=True)
        return

    txt, photo = await _execute_crate_roll(uid, cid, amt, pre_paid=False)
    as_ids = get_user_crate_autosell(await db.get_user(uid), cid)
    back_cr_cb = "evcr:home" if (cfg_str("tg_enabled") == "1" and cid == cfg_int("tg_crate_id")) else "lab:home"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🔁 Ещё x{amt}", callback_data=f"cr:o:{cid}:{amt}"), InlineKeyboardButton(text=f"💵 Автопродажа ({len(as_ids)})", callback_data=f"cr:as:{cid}")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data=back_cr_cb)],
    ])
    await render_view(cb, txt, kb, photo=photo)
    await cb.answer("🎉 Открыто!")
# ==============================================================================
# 11. 🏛 ТРЕЙД ПЛАЗА (СТЕНДЫ С ТРЕЙТАМИ, ДОСКА LF/FT, ГЕЙМПАССЫ И P2P-ТРЕЙДЫ)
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
        f"🎫 Геймпасса активировано: <b>{len(active_gp) + (1 if await db.is_bp_premium(uid) else 0)}/{len(GAMEPASSES)}</b> | Ваучеров: <b>{len(vouchers)}</b>\n\n"
        f"• 🏪 <b>Стенды ({len(booths)})</b> — покупка/продажа юнитов (с 🧬 Трейтами) и ваучеров Геймпассов за 💰 и 💎 (комиссия {comm}%).\n"
        f"• 📢 <b>Доска LF/FT ({len(board)})</b> — объявления «Отдаю → Ищу» с предложением трейда в 1 клик.\n"
        f"• 🤝 <b>Прямые P2P-трейды</b> — обмен картами, 🎫 ваучерами Геймпассов, 💰 и 💎 без комиссии!\n"
        f"• 🎫 <b>Геймпассы</b> — покупка торгуемых ваучеров за 💎 Gems и активация."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🏪 Стенды ({len(booths)})", callback_data="plaza:booths:all:0"), InlineKeyboardButton(text=f"📢 Доска LF/FT ({len(board)})", callback_data="plaza:board:0")],
        [InlineKeyboardButton(text="🤝 Прямые трейды", callback_data="tr:menu"), InlineKeyboardButton(text=f"🎫 Геймпассы ({len(vouchers)})", callback_data="plaza:gp")],
        [InlineKeyboardButton(text="📜 История сделок (20)", callback_data="plaza:hist")],
    ])
    await render_view(target, txt, kb)


@router.message(MenuBtnFilter("plaza", {"🤝 Трейды"}))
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
        "🎫 <b>ГЕЙМПАССЫ-ВАУЧЕРЫ (ЗА 💎 GEMS)</b>",
        f"💎 Ваш баланс: <b>{u['gems']:,} Gems</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>При покупке геймпасс падает в инвентарь как ваучер — его можно активировать навсегда ИЛИ обменять в трейде / продать на Стенде!</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []

    is_bp_prem_now = await db.is_bp_premium(uid)
    for pk, (title, desc, _) in GAMEPASSES.items():
        pr = get_gamepass_price(pk)
        _is_on = is_bp_prem_now if pk == "premium_bp" else (pk in active_gp)
        st_tag = "✅ <b>АКТИВЕН</b>" if _is_on else "🔒 Не активирован"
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
    already = (await db.is_bp_premium(cb.from_user.id)) if pk == "premium_bp" else await db.has_pass(cb.from_user.id, pk)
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
    _, msg = await db.activate_voucher(cb.from_user.id, vid)
    await cb.answer(msg, show_alert=True)
    await render_gamepasses_hub(cb, cb.from_user.id)


# -------------------- 🏪 СТЕНДЫ ТРЕЙД ПЛАЗЫ (С ОТОБРАЖЕНИЕМ 🧬 ТРЕЙТОВ) --------------------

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
            tr_obj = get_trait(lot.get("trait"))
            tr_s = f" [{tr_obj['name']}]" if tr_obj else ""
            lbl = f"{r_ico}{card_badges(lot)} {lot['card_name']}{sn}{tr_s} L.{lot['level']} — {lot['price']:,}{c_ico}{mine}"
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
        tr_obj = get_trait(lot.get("trait"))
        tr_line = f"{tr_obj['emoji']} <b>{esc(tr_obj['name'])}</b> (<i>{esc(tr_obj['desc'])}</i>)" if tr_obj else "Нет"
        photo = lot.get("photo_id") or None
        txt = (
            f"🏛 <b>СТЕНД #{bid}</b>\n━━━━━━━━━━━━━━━━━━\n"
            f"🃏 <b>{esc(lot['card_name'])}</b>{fmt_serial(lot)} {card_badges(lot)} (Lvl.{lot['level']})\n"
            f"Классы: <b>{esc(cls_lbl)}</b> | ⚔️ ATK: <b>{st['atk']}</b> | ❤️ HP: <b>{st['hp']}</b>\n"
            f"🧬 Трейт: {tr_line}\n"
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
        buyer_u = await db.get_user(cb.from_user.id)
        b_nm = esc((buyer_u or {}).get("full_name") or str(cb.from_user.id))
        await db.log_plaza_history(
            "booth",
            f"<b>{b_nm}</b> купил <b>{esc(lot['item_title'])}</b> за <b>{lot['price']:,} {lot['cur_ico']}</b>",
            seller_id=lot["seller_id"],
            buyer_id=cb.from_user.id,
        )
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
    await cb.message.answer("🟢 Что вы <b>отдаёте (FT)</b>? Напишите коротко (напр. <code>G-Toilet Overlord + 1500 Gems</code>):", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(PlazaFSM.board_offer)
async def fsm_plaza_boffer(m: Message, state: FSMContext):
    txt = (m.text or "").strip()
    if not txt:
        await m.answer("❌ Напишите текст.")
        return
    await state.update_data(offer=txt[:120])
    await state.set_state(PlazaFSM.board_want)
    await m.answer("🔵 Что вы <b>ищете (LF)</b>? (напр. <code>Ваучер Open25 или Flamethrower</code>):", reply_markup=fsm_cancel_kb())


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


# -------------------- 🤝 ПРЯМЫЕ P2P-ТРЕЙДЫ (КАРТЫ + 🧬 ТРЕЙТЫ + 🎫 ГЕЙМПАССЫ + 💰 + 💎) --------------------

def _find_user_trade(uid: int) -> Optional[Tuple[str, Dict[str, Any]]]:
    trades = get_ctx().active_trades
    now = time.time()
    for tid, tr_data in list(trades.items()):
        if (now - tr_data["created_at"]) > 900:
            trades.pop(tid, None)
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
    get_ctx().active_trades[tid] = {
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
        get_ctx().active_trades.pop(tid, None)
        return False, "❌ Не удалось отправить приглашение (возможно, игрок заблокировал бота).", None
    return True, f"📨 Запрос на трейд <b>#{tid}</b> отправлен игроку {fmt_user(target)}! Ожидаем принятия...", tid


async def _format_trade_panel(tid: str, viewer_uid: int) -> Tuple[str, InlineKeyboardMarkup]:
    tr_d = get_ctx().active_trades[tid]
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
                tr_obj = get_trait(it.get("trait"))
                tr_s = f" <i>[{esc(tr_obj['name'])}]</i>" if tr_obj else ""
                out.append(f"   • {r_ico} <b>{esc(it['name'])}</b>{fmt_serial(it)}{card_badges(it)}{tr_s} [Lvl.{it['level']}]")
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
    tr_d = get_ctx().active_trades.get(tid)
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
        "Обменивайтесь 🃏 картами (с 🧬 Трейтами), 🎫 ваучерами Геймпассов, 💰 монетами и 💎 гемами напрямую!",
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
    await cb.message.answer("🤝 Введите <b>@username</b> или <b>ID</b> игрока, которому хотите предложить обмен:", reply_markup=fsm_cancel_kb())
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
    tr_d = get_ctx().active_trades.get(tid)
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
    trades = get_ctx().active_trades
    tr_d = trades.get(tid)
    if not tr_d or cb.from_user.id not in (tr_d["u1"], tr_d["u2"]):
        await cb.answer("Трейд уже закрыт.")
        return
    trades.pop(tid, None)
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
    tr_d = get_ctx().active_trades.get(tid)
    uid = cb.from_user.id
    if not tr_d or tr_d["status"] != "active" or uid not in (tr_d["u1"], tr_d["u2"]):
        return
    my_list = tr_d["c1"] if uid == tr_d["u1"] else tr_d["c2"]
    inv = [c for c in await db.get_inventory(uid) if c["equip_slot"] == 0 and not c.get("market_id") and not c.get("is_locked")]
    inv.sort(key=lambda x: (get_rarity(x["rarity"])["weight"], x["is_shiny"], x["is_infected"], x["level"]), reverse=True)

    per = 8
    tp = max(1, (len(inv) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = []
    for c in inv[page * per : (page + 1) * per]:
        sel = "✅ " if c["inv_id"] in my_list else "⬜ "
        r_ico = get_rarity(c["rarity"])["emoji"]
        tr_obj = get_trait(c.get("trait"))
        tr_s = f" [{tr_obj['name'][:8]}]" if tr_obj else ""
        rows.append([InlineKeyboardButton(text=f"{sel}{r_ico}{card_badges(c)} {c['name']}{tr_s} L.{c['level']}"[:60], callback_data=f"tr:ct:{tid}:{c['inv_id']}:{page}")])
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
    tr_d = get_ctx().active_trades.get(tid)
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
    tr_d = get_ctx().active_trades.get(tid)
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
    tr_d = get_ctx().active_trades.get(tid)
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
    tr_d = get_ctx().active_trades.get(tid)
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
    if tid not in get_ctx().active_trades:
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    u = await db.get_user(cb.from_user.id)
    await state.set_state(PlayerFSM.trade_coins)
    await state.update_data(tid=tid)
    await cb.message.answer(f"💰 Введите сколько монет предложить в трейде (у вас: <b>{u['coins']:,}</b>, введите <code>0</code> чтобы убрать):", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(PlayerFSM.trade_coins)
async def fsm_tr_coins(m: Message, state: FSMContext, bot: Bot):
    tid = (await state.get_data()).get("tid")
    await state.clear()
    tr_d = get_ctx().active_trades.get(tid)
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
    if tid not in get_ctx().active_trades:
        await cb.answer("Трейд закрыт.", show_alert=True)
        return
    u = await db.get_user(cb.from_user.id)
    await state.set_state(PlayerFSM.trade_gems)
    await state.update_data(tid=tid)
    await cb.message.answer(f"💎 Введите сколько гемов предложить в трейде (у вас: <b>{u['gems']:,}</b>, введите <code>0</code> чтобы убрать):", reply_markup=fsm_cancel_kb())
    await cb.answer()


@router.message(PlayerFSM.trade_gems)
async def fsm_tr_gems(m: Message, state: FSMContext, bot: Bot):
    tid = (await state.get_data()).get("tid")
    await state.clear()
    tr_d = get_ctx().active_trades.get(tid)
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
    trades = get_ctx().active_trades
    tr_d = trades.get(tid)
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
        trades.pop(tid, None)
        if ok:
            await db.log_plaza_history(
                "trade",
                f"<b>{esc(tr_d['n1'])}</b> ({len(tr_d['c1'])}к/{len(tr_d['v1'])}🎫/{tr_d['coins1']:,}💰/{tr_d['gems1']:,}💎) ⇄ "
                f"<b>{esc(tr_d['n2'])}</b> ({len(tr_d['c2'])}к/{len(tr_d['v2'])}🎫/{tr_d['coins2']:,}💰/{tr_d['gems2']:,}💎)",
                seller_id=tr_d["u1"],
                buyer_id=tr_d["u2"],
            )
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
# 12. 🌐 МУЛЬТИПЛЕЕР (👹 МИРОВОЙ БОСС v4.0 С ТРЕЙТАМИ И КЛАНАМИ) И 🏆 ЛИДЕРБОРД
# ==============================================================================

async def check_wb_expiration(bot: Optional[Bot] = None) -> Optional[Dict[str, Any]]:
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
                        f"Утешительная награда за участие: <b>+{cons_coins:,} 💰</b>.",
                    )
                except Exception:
                    pass
        return None
    return wb


def mp_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👹 Мировой Босс (Общий рейд)", callback_data="mp:wb")],
        [InlineKeyboardButton(text="🕵️‍♂️ Странствующий Торговец", callback_data="merch:home"), InlineKeyboardButton(text="🏰 Кланы", callback_data="cl:home")],
        [InlineKeyboardButton(text="🏛 Зал Славы (Боссы)", callback_data="mp:wb:hof"), InlineKeyboardButton(text="🏛 Трейд Плаза", callback_data="plaza:home")],
    ])


@router.message(MenuBtnFilter("mp"))
async def menu_mp(m: Message, state: FSMContext, bot: Bot):
    await state.clear()
    wb = await check_wb_expiration(bot)
    merch = await db.get_active_merchant()
    st = f"🟢 {esc(wb['name'])} ({wb['current_hp']:,} HP)" if wb else "⚪️ Спит"
    m_st = f"🟢 На месте (ост. {fmt_time_left(merch['expires_at'] - int(time.time()))})" if merch else "⚪️ В пути"
    await m.answer(
        f"🌐 <b>МУЛЬТИПЛЕЕР ХАБ</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"👹 Мировой Босс: {st}\n"
        f"🕵️‍♂️ Торговец: {m_st}\n"
        f"🏰 Кланы, 🔥 Клановые Войны и 🏛 Трейд Плаза!",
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
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    prev = await db.get_wb_hit(wb["id"], uid)
    _wb_eq = await db.get_inventory(uid, only_equipped=True)
    _chr_m = max(0.55, 1.0 - sum(float((get_trait(c.get("trait")) or {}).get("boss_cd_red", 0)) for c in _wb_eq) / 100.0)
    base_cd = max(5, int(round((cfg_int("wb_cooldown_sec") / max(1.0, tb["speed"])) * c_bon["boss_cd_mult"] * _chr_m)))
    cd_left = 0
    if prev:
        cd_left = max(0, max(prev["last_hit"] + base_cd, int(prev.get("stun_until") or 0)) - now)

    hp_pct = (wb["current_hp"] / max(1, wb["max_hp"])) * 100.0
    is_rage = hp_pct < 25.0
    combo_active = wb["combo_count"] if (now - wb["last_server_hit"]) <= 120 else 0
    combo_mult = min(1.5, round(1.0 + max(0, combo_active - 1) * 0.05, 2)) if combo_active > 0 else 1.0
    weak = wb.get("weakness_class") or "Fire"
    weak_ico = CARD_CLASSES.get(weak, ("🎯", ""))[0]

    top_all = await db.get_wb_top(wb["id"], 200)
    top3_lines = []
    for i, t in enumerate(top_all[:3], 1):
        tcl = await db.get_user_clan(t["user_id"])
        top3_lines.append(f"{'🥇🥈🥉'[i - 1]} {fmt_user(t, tcl['tag'] if tcl else '')} — <b>{int(t['damage']):,}</b>")
    top3_txt = "\n".join(top3_lines) or "<i>Ударь первым!</i>"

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
        f"<i>   └ Обычный урон x0.5 | 🌪 AOE/🌊 Splash x2 | 🔵 Shieldbreaker +35%!</i>"
        if wb["shield_hp"] > 0
        else ""
    )
    rage_line = "\n🔥 <b>РЕЖИМ ЯРОСТИ (&lt;25% HP):</b> урон x1.25 и x1.5 монет за удар!" if is_rage else ""
    cd_line = f"⏳ Перезарядка: <b>{cd_left}с</b>" if cd_left > 0 else "🟢 <b>Готов к удару!</b>"
    cl_boss_line = f" | 🏰 Рейд: <b>x{c_bon['boss_dmg_mult']:.3g}</b>" if c_bon["boss_dmg_mult"] > 1.0 else ""

    txt = (
        f"👹 <b>МИРОВОЙ БОСС: {esc(wb['name'])}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{make_bar(wb['current_hp'], wb['max_hp'], 10, '🟥', '⬛')} <b>{hp_pct:.1f}%</b>\n"
        f"❤️ HP: <b>{wb['current_hp']:,} / {wb['max_hp']:,}</b> | ⏳ Побег через: <b>{left_txt}</b>"
        f"{shield_line}{rage_line}\n\n"
        f"🎯 Уязвимость: <b>{weak_ico} {weak} (+35% урона)</b>{cl_boss_line}\n"
        f"🔥 Серверное комбо: <b>x{combo_mult:.2f}</b> ({combo_active} уд.) | Вехи: {ms_line}\n"
        f"⚡ {cd_line} | {my_rank_txt}\n\n"
        f"🏆 <b>Топ-3 по урону:</b>\n{top3_txt}\n\n"
        f"📜 <b>Последние удары:</b>\n{recent_txt}\n"
        f"🎁 <i>Топ-1: {wb['reward_top1_coins']:,}💰+{wb['reward_top1_gems']}💎 | Last Hit: +{wb['last_hit_coins']}💰+{wb['last_hit_gems']}💎 | Дроп: {fmt_pct(wb['drop_chance'])}% (Топ-3 x2)!</i>"
    )
    p_gems = cfg_int("wb_power_hit_gems")
    r_gems = cfg_int("wb_reset_cd_gems")
    rows = [[
        InlineKeyboardButton(text="⚔️ Ударить колодой!", callback_data="mp:wb:hit:normal"),
        InlineKeyboardButton(text=f"⚡ x2 Удар ({p_gems}💎)", callback_data="mp:wb:hit:power"),
    ]]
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
    await cb.answer(f"⏱ Кулдаун сброшен за {cost} 💎!", show_alert=True)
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
        tcl = await db.get_user_clan(p["user_id"])
        lines.append(f"{m} {fmt_user(p, tcl['tag'] if tcl else '')} — <b>{int(p['damage']):,}</b> ({pct:.1f}%)")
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
    is_power = cb.data.split(":")[3] == "power"
    uid = cb.from_user.id
    ctx = get_ctx()

    async with ctx.wb_hit_lock:
        wb = await check_wb_expiration(bot)
        if not wb:
            await cb.answer("Босс уже повержен или сбежал!", show_alert=True)
            await render_wb(cb, uid, bot)
            return

        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        prev = await db.get_wb_hit(wb["id"], uid)
        _wb_eq = await db.get_inventory(uid, only_equipped=True)
        _chr_m = max(0.55, 1.0 - sum(float((get_trait(c.get("trait")) or {}).get("boss_cd_red", 0)) for c in _wb_eq) / 100.0)
        base_cd = max(5, int(round((cfg_int("wb_cooldown_sec") / max(1.0, tb["speed"])) * c_bon["boss_cd_mult"] * _chr_m)))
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

        weak = wb.get("weakness_class") or "Fire"
        booster_mult, b_applied = 1.0, 0
        max_aura_pct = 0.0
        for c in deck:
            if has_class(c, "Booster") and b_applied < MAX_BOOSTERS_IN_DECK:
                b_applied += 1
                booster_mult *= calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"])["b_dmg"]
            ctr = get_trait(c.get("trait"))
            if ctr and float(ctr.get("aura_pct", 0)) > max_aura_pct:
                max_aura_pct = float(ctr["aura_pct"])
        aura_mult = 1.0 + max_aura_pct / 100.0

        aoe_splash_dmg, other_dmg, shield_bonus_dmg = 0.0, 0.0, 0.0
        for c in deck:
            st = calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"])
            tr = get_trait(c.get("trait")) or {}
            acts = tb["slot1_actions"] if c["equip_slot"] == 1 else 1
            if tr.get("extra_hit") and (random.random() * 100.0) < float(tr["extra_hit"]):
                acts += 1
            unit_d = st["atk"] * booster_mult * aura_mult * acts * c_bon["boss_dmg_mult"]
            if has_class(c, weak):
                unit_d *= 1.35
            if has_class(c, "Fire"):
                unit_d *= 1.12
            if tr.get("boss_pct"):
                unit_d *= 1.0 + float(tr["boss_pct"]) / 100.0
            if tr.get("crit_ch") and (random.random() * 100.0) < float(tr["crit_ch"]):
                unit_d *= float(tr.get("crit_mult", 1.5))

            if tr.get("shield_pct"):
                shield_bonus_dmg += unit_d * (float(tr["shield_pct"]) / 100.0)
            if has_class(c, "AOE") or has_class(c, "Splash"):
                aoe_splash_dmg += unit_d
            else:
                other_dmg += unit_d

        combo_cnt = (wb["combo_count"] + 1) if (now - wb["last_server_hit"]) <= 120 else 1
        combo_mult = min(1.5, round(1.0 + max(0, combo_cnt - 1) * 0.05, 2))
        is_rage = (wb["current_hp"] / max(1, wb["max_hp"])) < 0.25
        is_crit = random.random() < 0.15
        total_mult = combo_mult * (1.25 if is_rage else 1.0) * (1.4 if is_crit else 1.0) * (2.0 if is_power else 1.0) * random.uniform(1.15, 1.45)

        aoe_part = aoe_splash_dmg * total_mult
        oth_part = other_dmg * total_mult
        sh_extra = shield_bonus_dmg * total_mult

        cur_hp, sh_hp, sh_trig = int(wb["current_hp"]), int(wb["shield_hp"]), int(wb["shield_triggered"])
        shield_note = ""
        if sh_hp > 0:
            eff_to_shield = aoe_part * 2.0 + oth_part * 0.5 + sh_extra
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
            if sh_trig == 0 and new_hp > 0 and (new_hp / max(1, wb["max_hp"])) <= 0.50:
                sh_trig = 1
                sh_hp = max(100, int(wb["shield_max"] or int(wb["max_hp"] * 0.20)))
                shield_note = f" 🛡БОСС ПОДНЯЛ ЩИТ ({sh_hp:,})!"

        has_counter_block = any(has_class(c, "Medic") or has_class(c, "Movable") for c in deck)
        stun_until, stun_note = 0, ""
        if new_hp > 0 and random.random() < 0.20:
            if has_counter_block:
                stun_note = " 🛡Контратака заблокирована!"
            else:
                stun_until = now + base_cd + 20
                stun_note = " ⚡Оглушение (+20с КД)!"

        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        hit_coins = int(round(max(10, min(120, score_dmg * 0.04)) * (1.5 if is_rage else 1.0) * gp_coins * c_bon["coins_mult"]))
        await db.add_coins(uid, hit_coins)

        # Начисление CP в Клановую Войну (+15 CP за каждые 10k урона, минимум +3 CP за удар)
        boss_cp_base = max(3, int((score_dmg / 10000.0) * 15))
        await _award_clan_war_cp_with_traits(uid, boss_cp_base, deck)
        await db.add_bp_xp(uid, 4)

        milestones = list(wb.get("milestones", []))
        newly_hit_ms = [ms for ms in (75, 50, 25) if ms not in milestones and ((new_hp / max(1, wb["max_hp"])) * 100.0) <= ms]
        milestones.extend(newly_hit_ms)

        recent = list(wb.get("recent_hits", []))
        tag_s = ("⚡x2 " if is_power else "") + ("💥CRIT " if is_crit else "")
        recent.append(f"<b>{esc(u['full_name'][:14])}</b>: {tag_s}-{int(score_dmg):,}{shield_note}")

        await db.record_wb_hit_full(wb["id"], uid, score_dmg, new_hp, sh_hp, sh_trig, combo_cnt, milestones, recent[-5:], stun_until)
        await db.add_quest_progress(uid, "damage", int(score_dmg))

        xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0)
        xp_each = round((score_dmg / len(deck)) * xp_rate, 2)
        for c in deck:
            nl, nx, _ = apply_card_xp(c["level"], c["xp"], xp_each)
            await db.update_inv_xp(c["inv_id"], nl, nx)

        if newly_hit_ms and new_hp > 0:
            participants = await db.get_wb_top(wb["id"], 200)
            for ms in newly_hit_ms:
                ms_c, ms_g = {75: (100, 5), 50: (180, 8), 25: (260, 12)}[ms]
                for p in participants:
                    await db.add_coins(p["user_id"], ms_c)
                    await db.add_gems(p["user_id"], ms_g)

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
                pc_bon = calc_clan_bonuses(await db.get_user_clan(p_uid))
                pgp = 2.0 if await db.has_pass(p_uid, "double_coins") else 1.0
                share_pct = min(1.0, p["damage"] / max(1, wb["max_hp"]))

                place_c = wb["reward_top1_coins"] if idx == 1 else (wb["reward_top2_coins"] if idx == 2 else (wb["reward_top3_coins"] if idx == 3 else 0))
                place_g = wb["reward_top1_gems"] if idx == 1 else (wb["reward_top2_gems"] if idx == 2 else (wb["reward_top3_gems"] if idx == 3 else 0))
                tot_c = int(round((place_c + max(60, int(share_pct * 800)) + (wb["last_hit_coins"] if p_uid == uid else 0)) * c_mult * ptb["coins"] * pgp * pc_bon["coins_mult"]))
                tot_g = int(place_g + max(3, int(share_pct * 30)) + (wb["last_hit_gems"] if p_uid == uid else 0))
                await db.add_coins(p_uid, tot_c)
                await db.add_gems(p_uid, tot_g)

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
            await cb.answer(f"⚔️ -{int(score_dmg):,} урона (+{hit_coins}💰 | Комбо x{combo_mult:.2f}){shield_note}{stun_note}{ms_alert}", show_alert=bool(shield_note or stun_note or newly_hit_ms))
        await render_wb(cb, uid, bot)


# -------------------- 🏆 ЛИДЕРБОРД (+ ВКЛАДКА 🏰 КЛАНЫ И ТЕГИ [TAG]) --------------------

async def render_top(target: Message | CallbackQuery, mode: str = "trophies"):
    meds = ["🥇", "🥈", "🥉"]
    if mode == "clans":
        clans = await db.list_clans(order_by="war_cp", limit=10)
        lines = ["🏰 <b>ТОП-10 КЛАНОВ (КЛАНОВАЯ ВОЙНА)</b>", "━━━━━━━━━━━━━━━━━━"]
        for i, c in enumerate(clans, 1):
            m = meds[i - 1] if i <= 3 else f"<b>{i}.</b>"
            bon = calc_clan_bonuses(c)
            lines.append(f"{m} [<code>{esc(c['tag'])}</code>] <b>{esc(c['name'])}</b> — 🔥<b>{c['war_cp']:,} CP</b> (👥 {c['members_cnt']}/{bon['max_members']})")
        if not clans:
            lines.append("<i>Кланов пока нет.</i>")
    else:
        meta = {
            "trophies": ("🏆 Топ по Кубкам (Ranks)", "🏆"),
            "prestige_stars": ("🌟 Топ по Звёздам Престижа", "🌟"),
            "infections_success": ("🦠 Топ по Заражениям", "infects"),
            "wins": ("⚔️ Топ по Победам", "wins"),
            "total_damage": ("💥 Топ по Урону", "dmg"),
            "coins": ("💰 Топ Богачей (Монеты)", "💰"),
            "gems": ("💎 Топ по Gems", "💎"),
        }
        title, unit = meta.get(mode, meta["trophies"])
        lim = 15 if mode == "trophies" else 10
        rows_db = await db.get_leaderboard(mode, lim)
        lines = [f"<b>{title}</b>", "━━━━━━━━━━━━━━━━━━"]
        for i, r in enumerate(rows_db, 1):
            m = meds[i - 1] if i <= 3 else f"<b>{i}.</b>"
            extra = f" <i>({get_rank_info(int(r['val']))[1]})</i>" if mode == "trophies" else ""
            lines.append(f"{m} {fmt_user(r, r.get('clan_tag') or '')} — <b>{int(r['val']):,}</b> {unit}{extra}")
        if mode == "trophies":
            lines.append(
                "\n♻️ <i>Раз в неделю у Топ-15 кубки мягко сбрасываются "
                "(от 5 000 🏆 сохраняется 40% запаса), а игроки получают "
                "<b>🌟 Звёзды Престижа</b>, 💎 Gems, 🧬 Токены и значок недели!</i>"
            )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🏆 Кубки (Топ-15)", callback_data="top:trophies"),
            InlineKeyboardButton(text="🌟 Престиж", callback_data="top:prestige_stars"),
            InlineKeyboardButton(text="🏰 Кланы", callback_data="top:clans"),
        ],
        [
            InlineKeyboardButton(text="⚔️ Победы", callback_data="top:wins"),
            InlineKeyboardButton(text="💥 Урон", callback_data="top:total_damage"),
        ] + ([InlineKeyboardButton(text=f"{get_capture_meta()['emoji']} {get_capture_meta()['name'][:8]}", callback_data="top:infections_success")] if is_capture_enabled() else []),
        [
            InlineKeyboardButton(text="💰 Монеты", callback_data="top:coins"),
            InlineKeyboardButton(text="💎 Gems", callback_data="top:gems"),
        ],
        [InlineKeyboardButton(text="🏛 Магазин Престижа (за 🌟)", callback_data="prs:shop")],
    ])
    await render_view(target, "\n".join(lines), kb)



@router.message(MenuBtnFilter("top"))
async def menu_top(m: Message, state: FSMContext):
    await state.clear()
    await render_top(m, "trophies")


@router.callback_query(F.data.startswith("top:"))
async def cb_top(cb: CallbackQuery):
    await render_top(cb, cb.data.split(":")[1])
    await cb.answer()


# ==============================================================================
# 13. ⚙️ УДОБНАЯ АДМИН-ПАНЕЛЬ v4.0 (ГЛАВНАЯ, БОСС С ПРЕСЕТАМИ, КАТЕГОРИИ, БРЕНДИНГ, ТОРГОВЕЦ, КЛАНЫ, ПРОМО)
# ==============================================================================

async def render_admin_home(target: Message | CallbackQuery, uid: int):
    ctx = get_ctx()
    perms = await db.get_admin_perms(uid)
    st = await db.get_stats()
    maint = "🔴 ВКЛ" if cfg_str("maintenance") == "1" else "🟢 ВЫКЛ"
    tg_on = "🟢 ВКЛ" if cfg_str("tg_enabled") == "1" else "🔴 ВЫКЛ"
    merch = await db.get_active_merchant()
    m_tag = "🟢 НА МЕСТЕ" if merch else "⚪️ нет"
    l_m, l_s, c_m, c_s = get_active_events()
    ev_s = f"🍀x{l_m} ({l_s // 60}м) | 💰x{c_m} ({c_s // 60}м)" if (l_m > 1 or c_m > 1) else "нет"
    brand = cfg_str("brand_name") or "Skibidi Verse"
    cb_line = (
        f"🤖 Дочерних ботов: <b>{st['child_bots']}</b> (🟢 <b>{sum(1 for cid in child_manager.tasks if child_manager.is_running(cid))}</b>)\n"
        if not ctx.is_child
        else "🤖 Режим: <b>Собственный бот (/linkbot) — изолированная БД</b>\n"
    )

    txt = (
        f"⚙️ <b>АДМИН-ПАНЕЛЬ — {esc(brand)} (v4.6)</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"🟢 Playing (10м): <b>{get_playing_count()}</b> | 👁 Visits: <b>{cfg_int('bot_visits'):,}</b>\n"
        f"👥 Игроков: <b>{st['users']}</b> | 🏰 Кланов: <b>{st['clans']}</b> | 🃏 Карт: <b>{st['cards']}</b>\n"
        f"📦 Крейтов: <b>{st['crates']}</b> | 🏛 Стендов: <b>{st['booths']}</b> | 🎟 Промо: <b>{st['promos']}</b>\n"
        f"{cb_line}"
        f"🕵️‍♂️ Торговец: <b>{m_tag}</b> | 🦃 Event: <b>{tg_on}</b> | 🎉 Бусты: <b>{ev_s}</b>\n"
        f"🛠 Техработы: <b>{maint}</b>"
    )
    rows = []
    if perms.get("manage_events"):
        rows.append([
            InlineKeyboardButton(text="🕵️‍♂️ Торговец", callback_data="adm:merch"),
            InlineKeyboardButton(text="🏰 Кланы", callback_data="adm:clans:0"),
            InlineKeyboardButton(text=f"🎟 Промо ({st['promos']})", callback_data="adm:promo"),
        ])
        rows.append([
            InlineKeyboardButton(text="🌟 Престиж / Топ-15", callback_data="adm:prestige"),
            InlineKeyboardButton(text="🎟 Battle Pass", callback_data="adm:bp"),
        ])
        rows.append([
            InlineKeyboardButton(text="🗺 Локации / HQ", callback_data="adm:hq"),
            InlineKeyboardButton(text=f"🪲 Event ({tg_on})", callback_data="adm:tg"),
            InlineKeyboardButton(text="📺 Verse Talk", callback_data="adm:vt"),
        ])
        rows.append([InlineKeyboardButton(text="📰 Апдейт-логи (/updatelog)", callback_data="adm:ulogs")])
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
    if perms.get("manage_settings"):
        r3.append(InlineKeyboardButton(text="🎛 Баланс (6 папок)", callback_data="adm:setcat"))
        r3.append(InlineKeyboardButton(text="🎨 Внешний вид", callback_data="adm:brand"))
    if r3:
        rows.append(r3)
    r4 = []
    if perms.get("manage_bosses"):
        r4.append(InlineKeyboardButton(text="👹 Мировой Босс", callback_data="adm:wb"))
    if perms.get("manage_events"):
        r4.append(InlineKeyboardButton(text="🎉 Бусты Luck/Coins", callback_data="adm:ev"))
    if r4:
        rows.append(r4)
    r5 = []
    if perms.get("manage_users") or perms.get("manage_economy"):
        r5.append(InlineKeyboardButton(text="👥 Игроки", callback_data="adm:users"))
    if (not ctx.is_child) and perms.get("manage_child_bots"):
        r5.append(InlineKeyboardButton(text=f"🤖 Дочерние боты ({st['child_bots']})", callback_data="adm:cbots:0"))
    if r5:
        rows.append(r5)
    if perms.get("broadcast"):
        rows.append([InlineKeyboardButton(text="📢 Рассылка", callback_data="adm:bcast")])
    if perms.get("manage_admins"):
        rows.append([InlineKeyboardButton(text="👮 Админы", callback_data="adm:admins"), InlineKeyboardButton(text="🤝 Партнёры", callback_data="adm:sgn")])
        rows.append([InlineKeyboardButton(text=f"🛠 Техработы ({maint})", callback_data="adm:maint"), InlineKeyboardButton(text="💾 Бэкап БД", callback_data="adm:bak")])
        rows.append([InlineKeyboardButton(text="⏪ Откат БД", callback_data="adm:rbak"), InlineKeyboardButton(text="📋 Логи админов", callback_data="adm:logs")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(MenuBtnFilter("admin"))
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


# --- АДМИН: 🎨 ВНЕШНИЙ ВИД И БРЕНДИНГ БОТА (ДЛЯ СВОЕГО БОТА /linkbot И ГЛАВНОГО) ---

# --- АДМИН: 🎨 ВНЕШНИЙ ВИД И ТЕМАТИКА (ФРАКЦИИ, РАНГИ, СТОРОНЫ БОЯ, ЗАХВАТ) ---

async def render_adm_brand(target: Message | CallbackQuery):
    b_name = cfg_str("brand_name") or "Card RPG Bot"
    b_welc = cfg_str("brand_welcome").strip() or "<i>(стандартное)</i>"
    b_ph = cfg_str("brand_placeholder") or "Меню..."
    p_side, e_side = get_battle_sides()
    cm = get_capture_meta()
    cap_s = f"🟢 ВКЛ ({cm['emoji']} {cm['name']} / {cm['item']})" if is_capture_enabled() else "🔴 ВЫКЛ (скрыта)"
    facs = get_factions()
    txt = (
        f"🎨 <b>ВНЕШНИЙ ВИД И ТЕМАТИКА БОТА</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• 🏷 Название: <b>{esc(b_name)}</b>\n"
        f"• 💬 Приветствие /start: {esc(b_welc[:90]) if b_welc != '<i>(стандартное)</i>' else b_welc}\n"
        f"• ⚔️ Стороны в бою: <b>{esc(p_side)}</b> vs <b>{esc(e_side)}</b>\n"
        f"• 🏷 Фракций: <b>{len(facs)}</b> ({', '.join(esc(v) for v in list(facs.values())[:4])})\n"
        f"• {cm['emoji']} Механика захвата: <b>{cap_s}</b>\n"
        f"• ⌨️ Подпись поля ввода: <code>{esc(b_ph)}</code>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏷 Название проекта", callback_data="abrd:t:brand_name"), InlineKeyboardButton(text="💬 Приветствие", callback_data="abrd:t:brand_welcome")],
        [InlineKeyboardButton(text="🏷 Фракции", callback_data="abrd:fac"), InlineKeyboardButton(text="⚔️ Стороны боя", callback_data="abrd:sides")],
        [InlineKeyboardButton(text="🎖 Линейка рангов (8)", callback_data="abrd:ranks"), InlineKeyboardButton(text=f"{cm['emoji']} Захват ({'ВКЛ' if is_capture_enabled() else 'ВЫКЛ'})", callback_data="abrd:cap")],
        [InlineKeyboardButton(text="🔘 Кнопки меню", callback_data="abrd:btns"), InlineKeyboardButton(text="⌨️ Подпись ввода", callback_data="abrd:t:brand_placeholder")],
        [InlineKeyboardButton(text="🔄 Сбросить брендинг", callback_data="abrd:reset")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, txt, kb)


async def render_adm_factions(target: Message | CallbackQuery):
    facs = get_factions()
    lines = ["🏷 <b>ФРАКЦИИ БОТА</b>", "━━━━━━━━━━━━━━━━━━"]
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Добавить фракцию", callback_data="abrd:facadd")]]
    for k, v in facs.items():
        lines.append(f"• <code>{esc(k)}</code> — <b>{esc(v)}</b>")
        rows.append([
            InlineKeyboardButton(text=f"✏️ {v[:18]}", callback_data=f"abrd:facren:{k}"),
            InlineKeyboardButton(text="🗑", callback_data=f"abrd:facdel:{k}"),
        ])
    rows.append([InlineKeyboardButton(text="🔙 К Внешнему виду", callback_data="adm:brand")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_capture(target: Message | CallbackQuery):
    en = is_capture_enabled()
    cm = get_capture_meta()
    txt = (
        f"{cm['emoji']} <b>МЕХАНИКА ЗАХВАТА / ЗАРАЖЕНИЯ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Статус: <b>{'🟢 ВКЛЮЧЕНА' if en else '🔴 ВЫКЛЮЧЕНА'}</b>\n"
        f"• Название механики: <b>{esc(cm['name'])}</b>\n"
        f"• Эмодзи: <b>{esc(cm['emoji'])}</b>\n"
        f"• Предмет-усилитель: <b>{esc(cm['item'])}</b>\n"
        f"• Статус на карте: <b>{esc(cm['status'])}</b>\n\n"
        f"<i>Если ВЫКЛ — захват, паразиты, ветка Infect в Дереве и квест на заражения полностью скрываются из бота!</i>\n"
        f"<i>Примеры тем: Поимка 🕸 / Ловушка, Вербовка 🤝 / Контракт, Призыв 🔮 / Кристалл.</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔴 Выключить механику" if en else "🟢 Включить механику", callback_data="abrd:captgl")],
        [InlineKeyboardButton(text="✏️ Название механики", callback_data="abrd:capf:capture_name"), InlineKeyboardButton(text="😀 Эмодзи", callback_data="abrd:capf:capture_emoji")],
        [InlineKeyboardButton(text="🧪 Название предмета", callback_data="abrd:capf:capture_item_name"), InlineKeyboardButton(text="🏷 Статус карты", callback_data="abrd:capf:capture_status_label")],
        [InlineKeyboardButton(text="🔙 К Внешнему виду", callback_data="adm:brand")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data == "abrd:fac")
async def cb_abrd_fac(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_factions(cb)
    await cb.answer()


@router.callback_query(F.data == "abrd:facadd")
async def cb_abrd_facadd(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(BrandFSM.fac_add)
    await cb.message.answer("➕ Введите новую фракцию (напр. <code>🐉 Драконы</code> или <code>ninja | 🥷 Ниндзя</code>):", reply_markup=fsm_cancel_kb("abrd:fac"))
    await cb.answer()


@router.message(BrandFSM.fac_add)
async def fsm_abrd_facadd(m: Message, state: FSMContext):
    await state.clear()
    raw = (m.text or "").strip()
    if not raw:
        return
    if "|" in raw:
        k_raw, lbl = [p.strip() for p in raw.split("|", 1)]
    else:
        k_raw, lbl = raw, raw
    key = re.sub(r"[^a-z0-9_]", "", k_raw.lower().replace(" ", "_"))[:16] or f"f_{uuid.uuid4().hex[:5]}"
    facs = get_factions()
    facs[key] = lbl[:28]
    await db.set_setting("factions_json", json.dumps(facs, ensure_ascii=False))
    await render_adm_factions(m)


@router.callback_query(F.data.startswith("abrd:facren:"))
async def cb_abrd_facren(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    fk = cb.data.split(":")[2]
    await state.set_state(BrandFSM.fac_rename)
    await state.update_data(fk=fk)
    await cb.message.answer(f"✏️ Новое отображаемое имя для фракции <code>{esc(fk)}</code>:", reply_markup=fsm_cancel_kb("abrd:fac"))
    await cb.answer()


@router.message(BrandFSM.fac_rename)
async def fsm_abrd_facren(m: Message, state: FSMContext):
    fk = (await state.get_data()).get("fk", "")
    await state.clear()
    raw = (m.text or "").strip()
    facs = get_factions()
    if fk in facs and raw:
        facs[fk] = raw[:28]
        await db.set_setting("factions_json", json.dumps(facs, ensure_ascii=False))
    await render_adm_factions(m)


@router.callback_query(F.data.startswith("abrd:facdel:"))
async def cb_abrd_facdel(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    fk = cb.data.split(":")[2]
    facs = get_factions()
    if len(facs) <= 1:
        await cb.answer("Должна остаться хотя бы 1 фракция!", show_alert=True)
        return
    facs.pop(fk, None)
    await db.set_setting("factions_json", json.dumps(facs, ensure_ascii=False))
    await cb.answer("🗑 Удалено!")
    await render_adm_factions(cb)


@router.callback_query(F.data == "abrd:sides")
async def cb_abrd_sides(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    p_s, e_s = get_battle_sides()
    await state.set_state(BrandFSM.edit_sides)
    await cb.message.answer(
        f"⚔️ <b>НАЗВАНИЯ СТОРОН В БОЮ</b>\nСейчас: <code>{esc(p_s)} | {esc(e_s)}</code>\n"
        f"Введите через <code>|</code>: <code>Сторона_игрока | Сторона_врагов</code>",
        reply_markup=fsm_cancel_kb("adm:brand"),
    )
    await cb.answer()


@router.message(BrandFSM.edit_sides)
async def fsm_abrd_sides(m: Message, state: FSMContext):
    await state.clear()
    parts = [p.strip() for p in (m.text or "").split("|", 1)]
    if len(parts) < 2 or not parts[0] or not parts[1]:
        await m.answer("❌ Пример: <code>Герои | Злодеи</code>")
        return
    await db.set_setting("battle_player_side", parts[0][:24])
    await db.set_setting("battle_enemy_side", parts[1][:24])
    await render_adm_brand(m)


@router.callback_query(F.data == "abrd:ranks")
async def cb_abrd_ranks(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    lgs = get_rank_leagues()
    lines = ["🎖 <b>ЛИНЕЙКА РАНГОВ (7 ЛИГ ➔ 31 РАНГ)</b>", "━━━━━━━━━━━━━━━━━━"]
    for i, lg in enumerate(lgs[:7], 1):
        lines.append(f"{i}. <b>{esc(lg)}</b>")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Ввести свои 7 лиг", callback_data="abrd:ranks_ed")],
        [InlineKeyboardButton(text="✨ Нейтральные лиги", callback_data="abrd:rank_p:clean"), InlineKeyboardButton(text="🚽 Skibidi лиги", callback_data="abrd:rank_p:skibidi")],
        [InlineKeyboardButton(text="🔙 К Внешнему виду", callback_data="adm:brand")],
    ])
    await render_view(cb, "\n".join(lines), kb)
    await cb.answer()


@router.callback_query(F.data.startswith("abrd:rank_p:"))
async def cb_abrd_rank_preset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    p = cb.data.split(":")[2]
    arr = CLEAN_RANK_LEAGUES if p == "clean" else SKIBIDI_RANK_LEAGUES
    await db.set_setting("rank_leagues_json", json.dumps(arr, ensure_ascii=False))
    await cb.answer("✅ Линейка рангов обновлена!", show_alert=True)
    await cb_abrd_ranks(cb)


@router.callback_query(F.data == "abrd:ranks_ed")
async def cb_abrd_ranks_ed(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(BrandFSM.edit_ranks)
    await cb.message.answer(
        "🎖 Отправьте <b>7 названий лиг</b> (каждая с новой строки или через <code>|</code>), от начальной до топовой:",
        reply_markup=fsm_cancel_kb("abrd:ranks"),
    )
    await cb.answer()


@router.message(BrandFSM.edit_ranks)
async def fsm_abrd_ranks_save(m: Message, state: FSMContext):
    await state.clear()
    raw = (m.text or "").strip()
    parts = [x.strip() for x in (raw.split("|") if "|" in raw else raw.splitlines()) if x.strip()]
    if len(parts) < 7:
        await m.answer("❌ Нужно ровно 7 названий лиг!")
        return
    arr = [p[:24] for p in parts[:7]] + [parts[6][:24]]
    await db.set_setting("rank_leagues_json", json.dumps(arr, ensure_ascii=False))
    await render_adm_brand(m)


@router.callback_query(F.data == "abrd:cap")
async def cb_abrd_cap(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_capture(cb)
    await cb.answer()


@router.callback_query(F.data == "abrd:captgl")
async def cb_abrd_captgl(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    nxt = "0" if is_capture_enabled() else "1"
    await db.set_setting("capture_enabled", nxt)
    await cb.answer("🟢 Захват ВКЛЮЧЁН!" if nxt == "1" else "🔴 Захват ВЫКЛЮЧЕН!", show_alert=True)
    await render_adm_capture(cb)


@router.callback_query(F.data.startswith("abrd:capf:"))
async def cb_abrd_capf(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    key = cb.data.split(":")[2]
    await state.set_state(BrandFSM.edit_capture)
    await state.update_data(key=key)
    await cb.message.answer(f"✏️ Введите новое значение для <code>{key}</code> (сейчас: <b>{esc(cfg_str(key))}</b>):", reply_markup=fsm_cancel_kb("abrd:cap"))
    await cb.answer()


@router.message(BrandFSM.edit_capture)
async def fsm_abrd_capf_save(m: Message, state: FSMContext):
    key = (await state.get_data()).get("key", "capture_name")
    await state.clear()
    raw = (m.text or "").strip()
    if raw:
        await db.set_setting(key, raw[:24])
    await render_adm_capture(m)



@router.callback_query(F.data == "adm:brand")
async def cb_adm_brand(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_brand(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("abrd:t:"))
async def cb_abrd_text(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[2]
    await state.set_state(BrandFSM.edit_text)
    await state.update_data(key=key)
    await cb.message.answer(f"✏️ Введите новое значение для <code>{key}</code> (или <code>-</code> для сброса):", reply_markup=fsm_cancel_kb("adm:brand"))
    await cb.answer()


@router.message(BrandFSM.edit_text)
async def fsm_abrd_text(m: Message, state: FSMContext):
    key = (await state.get_data()).get("key", "brand_name")
    await state.clear()
    raw = (m.text or "").strip()
    val = DEFAULT_SETTINGS.get(key, "") if raw == "-" else raw[:500]
    await db.set_setting(key, val)
    await m.answer("✅ Обновлено!")
    await render_adm_brand(m)


@router.callback_query(F.data == "abrd:btns")
async def cb_abrd_btns(cb: CallbackQuery):
    btns = get_brand_buttons()
    rows: List[List[InlineKeyboardButton]] = []
    cur_r: List[InlineKeyboardButton] = []
    for k, lbl in btns.items():
        cur_r.append(InlineKeyboardButton(text=f"{lbl[:15]} ({k})", callback_data=f"abrd:b:{k}"))
        if len(cur_r) == 2:
            rows.append(cur_r)
            cur_r = []
    if cur_r:
        rows.append(cur_r)
    rows.append([InlineKeyboardButton(text="🔙 К внешнему виду", callback_data="adm:brand")])
    await render_view(cb, "🔘 <b>ПЕРЕИМЕНОВАНИЕ КНОПОК НИЖНЕГО МЕНЮ</b>\nНажмите на любую кнопку, чтобы задать своё название:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("abrd:b:"))
async def cb_abrd_btn_pick(cb: CallbackQuery, state: FSMContext):
    bkey = cb.data.split(":")[2]
    await state.set_state(BrandFSM.edit_btn)
    await state.update_data(bkey=bkey)
    cur = get_menu_btn(bkey)
    await cb.message.answer(f"🔘 Кнопка <code>{bkey}</code> (сейчас: <b>{esc(cur)}</b>).\nВведите новое название (до 24 симв., или <code>-</code> для стандарта):", reply_markup=fsm_cancel_kb("abrd:btns"))
    await cb.answer()


@router.message(BrandFSM.edit_btn)
async def fsm_abrd_btn_save(m: Message, state: FSMContext):
    bkey = (await state.get_data()).get("bkey", "")
    await state.clear()
    raw = (m.text or "").strip()
    if bkey in DEFAULT_MENU_BUTTONS and raw:
        btns = get_brand_buttons()
        btns[bkey] = DEFAULT_MENU_BUTTONS[bkey] if raw == "-" else raw[:24]
        await db.set_setting("brand_buttons_json", json.dumps(btns, ensure_ascii=False))
        await m.answer(f"✅ Кнопка <code>{bkey}</code> ➔ <b>{esc(btns[bkey])}</b>! (Нажмите /start для обновления клавиатуры)")
    await render_adm_brand(m)


@router.callback_query(F.data == "abrd:reset")
async def cb_abrd_reset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    is_clean = get_ctx().is_child and get_ctx().template == "clean"
    for k in (
        "brand_name", "brand_welcome", "brand_placeholder", "brand_buttons_json",
        "factions_json", "rank_leagues_json", "battle_player_side", "battle_enemy_side",
        "capture_enabled", "capture_name", "capture_emoji", "capture_item_name", "capture_status_label",
    ):
        await db.set_setting(k, DEFAULT_SETTINGS[k])
    if is_clean:
        await db.set_setting("brand_name", "Card RPG Bot")
        await db.set_setting("brand_placeholder", "Меню...")
        await db.set_setting("factions_json", json.dumps(CLEAN_FACTIONS, ensure_ascii=False))
        await db.set_setting("rank_leagues_json", json.dumps(CLEAN_RANK_LEAGUES, ensure_ascii=False))
        await db.set_setting("battle_player_side", "Ваша команда")
        await db.set_setting("battle_enemy_side", "Противники")
    await cb.answer("🔄 Внешний вид сброшен!", show_alert=True)
    await render_adm_brand(cb)



# --- АДМИН: 🎛 НАСТРОЙКИ БАЛАНСА ПО 6 КАТЕГОРИЯМ ---

async def render_adm_settings_cats(target: Message | CallbackQuery):
    rows = [
        [InlineKeyboardButton(text=f"{title} ({len(keys)})", callback_data=f"asetc:{ck}:0")]
        for ck, (title, keys) in SETTING_CATEGORIES.items()
    ]
    rows.append([InlineKeyboardButton(text="🔄 Сбросить весь баланс v4.0", callback_data="aset_reset")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, "🎛 <b>НАСТРОЙКИ БАЛАНСА ПО КАТЕГОРИЯМ</b>\nВыберите нужную папку:", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_settings_cat_page(target: Message | CallbackQuery, cat_key: str, page: int = 0):
    title, keys = SETTING_CATEGORIES.get(cat_key, ("Настройки", list(SETTING_META.keys())))
    per = 7
    tp = max(1, (len(keys) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows = [
        [InlineKeyboardButton(text=f"{SETTING_META[k][0]}: {cfg_str(k)}", callback_data=f"aset:{cat_key}:{k}:{page}")]
        for k in keys[page * per : (page + 1) * per]
        if k in SETTING_META
    ]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"asetc:{cat_key}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"asetc:{cat_key}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К категориям", callback_data="adm:setcat")]])
    await render_view(target, f"🎛 <b>{title}</b> — стр. {page + 1}/{tp}", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:setcat")
async def cb_adm_setcat(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_settings_cats(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("asetc:"))
async def cb_adm_setc_page(cb: CallbackQuery):
    _, ck, p = cb.data.split(":")
    await render_adm_settings_cat_page(cb, ck, int(p))
    await cb.answer()


@router.callback_query(F.data == "aset_reset")
async def cb_aset_reset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_settings"):
        return
    for k in SETTING_META:
        await db.set_setting(k, DEFAULT_SETTINGS[k])
    await cb.answer("✅ Все настройки сброшены!", show_alert=True)
    await render_adm_settings_cats(cb)


@router.callback_query(F.data.startswith("aset:"))
async def cb_aset(cb: CallbackQuery, state: FSMContext):
    _, ck, k, p = cb.data.split(":")
    title, vt, mn, mx = SETTING_META[k]
    await state.set_state(AdminFSM.set_val)
    await state.update_data(ck=ck, k=k, p=int(p))
    await cb.message.answer(
        f"🎛 <b>{title}</b>\nТекущее: <code>{cfg_str(k)}</code>\nВведите новое ({vt}, {mn}..{mx}):",
        reply_markup=fsm_cancel_kb(f"asetc:{ck}:{p}"),
    )
    await cb.answer()


@router.message(AdminFSM.set_val)
async def fsm_aset(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    ck, k, p = d["ck"], d["k"], d["p"]
    _, vt, mn, mx = SETTING_META[k]
    try:
        num = int(parse_float(m.text)) if vt == "int" else parse_float(m.text)
        if not (mn <= num <= mx):
            raise ValueError
    except ValueError:
        await m.answer(f"❌ Число от {mn} до {mx}.")
        return
    await db.set_setting(k, str(num))
    await render_adm_settings_cat_page(m, ck, p)


# --- АДМИН: 👹 УДОБНЫЙ КНОПОЧНЫЙ РЕДАКТОР МИРОВОГО БОССА + 3 ПРЕСЕТА ---

WB_PRESETS: Dict[str, Tuple[str, int, int, float, int, int, int, int, int, int, int, int]] = {
    # key: (label, hp, hours, drop%, c1, c2, c3, g1, g2, g3, lc, lg)
    "easy": ("🟢 Лёгкий (25k HP, 12ч)",   25000,  12, 3.0,  800,  550,  350,  40, 25, 15, 250, 15),
    "med":  ("🟡 Средний (75k HP, 24ч)",  75000,  24, 5.0, 1800, 1200,  800,  90, 55, 35, 500, 25),
    "hard": ("🔴 Хардкор (250k HP, 36ч)", 250000, 36, 8.0, 4000, 2800, 1800, 180, 110, 70, 1000, 50),
}

WB_SINGLE_FIELDS: Dict[str, Tuple[str, str]] = {
    "reward_top1_coins": ("🥇 Топ-1 Монеты (💰)", "int"),
    "reward_top1_gems":  ("🥇 Топ-1 Gems (💎)", "int"),
    "reward_top2_coins": ("🥈 Топ-2 Монеты (💰)", "int"),
    "reward_top2_gems":  ("🥈 Топ-2 Gems (💎)", "int"),
    "reward_top3_coins": ("🥉 Топ-3 Монеты (💰)", "int"),
    "reward_top3_gems":  ("🥉 Топ-3 Gems (💎)", "int"),
    "last_hit_coins":    ("💀 Last Hit Монеты (💰)", "int"),
    "last_hit_gems":     ("💀 Last Hit Gems (💎)", "int"),
    "drop_chance":       ("🦠 Шанс дропа Босса (%)", "float"),
    "extend_hours":      ("⏳ Продлить таймер (часы от сейчас)", "hours"),
}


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
            f"• 🥇 Топ-1: <b>{wb['reward_top1_coins']:,}💰 / {wb['reward_top1_gems']}💎</b>\n"
            f"• 🥈 Топ-2: <b>{wb['reward_top2_coins']:,}💰 / {wb['reward_top2_gems']}💎</b>\n"
            f"• 🥉 Топ-3: <b>{wb['reward_top3_coins']:,}💰 / {wb['reward_top3_gems']}💎</b>\n"
            f"• 💀 Last Hit: <b>{wb['last_hit_coins']:,}💰 / {wb['last_hit_gems']}💎</b> | 🦠 Дроп: <b>{fmt_pct(wb['drop_chance'])}%</b>"
        )
        rows.append([
            InlineKeyboardButton(text="🎁 Настроить награды (кнопки)", callback_data="awb:rewmenu"),
            InlineKeyboardButton(text="🎯 Уязвимость", callback_data="awb:weak"),
        ])
        rows.append([
            InlineKeyboardButton(text="📣 Анонс босса", callback_data="awb:ann"),
            InlineKeyboardButton(text="🛑 Остановить Босса", callback_data="awb:stop"),
        ])
    else:
        st_txt = "⚪️ <i>Нет активного Босса. Выберите карту ниже — откроются удобные пресеты запуска:</i>"

    for c in cards[page * per : (page + 1) * per]:
        rows.append([InlineKeyboardButton(text=f"👹 Запустить: {get_rarity(c['rarity'])['emoji']} {c['name']}", callback_data=f"awb:pick:{c['id']}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"awb:p:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"awb:p:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]])
    await render_view(target, f"👹 <b>МИРОВОЙ БОСС v4.0</b>\n━━━━━━━━━━━━━━━━━━\n{st_txt}", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_wb_rew_menu(target: Message | CallbackQuery):
    wb = await db.get_world_boss()
    if not wb:
        await render_adm_wb(target, 0)
        return
    txt = (
        f"🎁 <b>КНОПОЧНЫЙ РЕДАКТОР НАГРАД: {esc(wb['name'])}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Нажмите на любую кнопку, чтобы поменять <b>одно конкретное число</b>:"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🥇 Топ-1 💰 ({wb['reward_top1_coins']:,})", callback_data="awb:sf:reward_top1_coins"), InlineKeyboardButton(text=f"🥇 Топ-1 💎 ({wb['reward_top1_gems']})", callback_data="awb:sf:reward_top1_gems")],
        [InlineKeyboardButton(text=f"🥈 Топ-2 💰 ({wb['reward_top2_coins']:,})", callback_data="awb:sf:reward_top2_coins"), InlineKeyboardButton(text=f"🥈 Топ-2 💎 ({wb['reward_top2_gems']})", callback_data="awb:sf:reward_top2_gems")],
        [InlineKeyboardButton(text=f"🥉 Топ-3 💰 ({wb['reward_top3_coins']:,})", callback_data="awb:sf:reward_top3_coins"), InlineKeyboardButton(text=f"🥉 Топ-3 💎 ({wb['reward_top3_gems']})", callback_data="awb:sf:reward_top3_gems")],
        [InlineKeyboardButton(text=f"💀 Last Hit 💰 ({wb['last_hit_coins']:,})", callback_data="awb:sf:last_hit_coins"), InlineKeyboardButton(text=f"💀 Last Hit 💎 ({wb['last_hit_gems']})", callback_data="awb:sf:last_hit_gems")],
        [InlineKeyboardButton(text=f"🦠 Дроп Босса ({fmt_pct(wb['drop_chance'])}%)", callback_data="awb:sf:drop_chance"), InlineKeyboardButton(text="⏳ Таймер (часы)", callback_data="awb:sf:extend_hours")],
        [InlineKeyboardButton(text="🔙 К Мировому Боссу", callback_data="adm:wb")],
    ])
    await render_view(target, txt, kb)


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


@router.callback_query(F.data.startswith("awb:pick:"))
async def cb_awb_pick(cb: CallbackQuery):
    cid = int(cb.data.split(":")[2])
    c = await db.get_card(cid)
    if not c:
        await cb.answer("Карта не найдена.", show_alert=True)
        return
    rows = [
        [InlineKeyboardButton(text=p[0], callback_data=f"awb:pre:{cid}:{pk}")]
        for pk, p in WB_PRESETS.items()
    ]
    rows.append([InlineKeyboardButton(text="✏️ Ввести своё HP", callback_data=f"awb:cust:{cid}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="adm:wb")])
    await render_view(
        cb,
        f"👹 <b>ЗАПУСК БОССА: {esc(c['name'])}</b>\n"
        f"Выберите готовый пресет (сразу поставит HP, таймер и награды — потом можно подправить любой пункт кнопками):",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("awb:pre:"))
async def cb_awb_preset(cb: CallbackQuery):
    _, _, cid_s, pk = cb.data.split(":")
    cid = int(cid_s)
    if pk not in WB_PRESETS:
        return
    _, hp, hrs, dch, c1, c2, c3, g1, g2, g3, lc, lg = WB_PRESETS[pk]
    await db.spawn_world_boss(cid, hp, hrs, dch, c1, c2, c3, g1, g2, g3, lc, lg)
    await db.log_admin(cb.from_user.id, f"Запустил Босса #{cid} пресетом {pk} ({hp} HP)")
    await cb.answer("👹 Босс запущен! Теперь можно подправить награды или нажать «📣 Анонс».", show_alert=True)
    await render_adm_wb(cb, 0)


@router.callback_query(F.data.startswith("awb:cust:"))
async def cb_awb_cust(cb: CallbackQuery, state: FSMContext):
    cid = int(cb.data.split(":")[2])
    await state.set_state(WbAdminFSM.spawn_custom_hp)
    await state.update_data(cid=cid)
    await cb.message.answer("❤️ Введите HP для Мирового Босса (напр. <code>100000</code>). Таймер и награды можно сразу настроить кнопками после запуска:", reply_markup=fsm_cancel_kb("adm:wb"))
    await cb.answer()


@router.message(WbAdminFSM.spawn_custom_hp)
async def fsm_awb_cust_hp(m: Message, state: FSMContext):
    cid = (await state.get_data()).get("cid", 0)
    await state.clear()
    try:
        hp = max(500, int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Введите целое число >= 500.")
        return
    await db.spawn_world_boss(cid, hp)
    await m.answer(f"👹 Босс запущен ({hp:,} HP)! Настройте награды кнопками ниже или отправьте анонс:")
    await render_adm_wb(m, 0)


@router.callback_query(F.data == "awb:rewmenu")
async def cb_awb_rewmenu(cb: CallbackQuery):
    await render_adm_wb_rew_menu(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("awb:sf:"))
async def cb_awb_sf(cb: CallbackQuery, state: FSMContext):
    fld = cb.data.split(":")[2]
    wb = await db.get_world_boss()
    if not wb or fld not in WB_SINGLE_FIELDS:
        await cb.answer("Нет активного босса.", show_alert=True)
        return
    label, _ = WB_SINGLE_FIELDS[fld]
    await state.set_state(WbAdminFSM.edit_single_field)
    await state.update_data(bid=wb["id"], fld=fld)
    await cb.message.answer(f"✏️ <b>{label}</b>\nВведите новое число:", reply_markup=fsm_cancel_kb("awb:rewmenu"))
    await cb.answer()


@router.message(WbAdminFSM.edit_single_field)
async def fsm_awb_sf(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    bid, fld = d["bid"], d["fld"]
    _, vtype = WB_SINGLE_FIELDS[fld]
    try:
        if vtype == "float":
            val = parse_float(m.text)
            if not (0.0 <= val <= 100.0):
                raise ValueError
            await db.update_world_boss(bid, **{fld: val})
        elif vtype == "hours":
            hrs = int((m.text or "").strip())
            if not (1 <= hrs <= 168):
                raise ValueError
            await db.update_world_boss(bid, expires_at=int(time.time()) + hrs * 3600)
        else:
            val = int((m.text or "").strip())
            if val < 0:
                raise ValueError
            await db.update_world_boss(bid, **{fld: val})
    except ValueError:
        await m.answer("❌ Неверное значение.")
        return
    await render_adm_wb_rew_menu(m)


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
        return
    rows = [[InlineKeyboardButton(text=f"{'✅ ' if wb['weakness_class'] == k else ''}{CARD_CLASSES[k][0]} {k} (+35%)", callback_data=f"awb:wset:{k}")] for k in WB_WEAKNESS_CLASSES]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="adm:wb")])
    await render_view(cb, "🎯 Уязвимость Босса:", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("awb:wset:"))
async def cb_awb_wset(cb: CallbackQuery):
    wk = cb.data.split(":")[2]
    wb = await db.get_world_boss()
    if wb and wk in WB_WEAKNESS_CLASSES:
        await db.update_world_boss(wb["id"], weakness_class=wk)
    await render_adm_wb(cb, 0)
    await cb.answer(f"✅ Уязвимость: {wk}!")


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
        f"🏆 Топ-1: <b>{wb['reward_top1_coins']:,} 💰 + {wb['reward_top1_gems']} 💎</b> | 💀 Last Hit: <b>+{wb['last_hit_coins']:,} 💰 +{wb['last_hit_gems']} 💎</b>\n"
        f"🦠 Шанс дропа: <b>{fmt_pct(wb['drop_chance'])}%</b> (Топ-3 x2)!\n\n"
        f"👇 Заходи в «<b>🌐 Мультиплеер → 👹 Мировой Босс</b>»!"
    )
    uids = await db.get_active_uids()
    await cb.answer(f"📣 Рассылаю анонс ({len(uids)} игрокам)...", show_alert=True)
    for uid in uids:
        try:
            await bot.send_message(uid, ann)
            await asyncio.sleep(0.03)
        except Exception:
            pass


# --- АДМИН: 🕵️‍♂️ СТРАНСТВУЮЩИЙ ТОРГОВЕЦ ---

async def render_adm_merchant(target: Message | CallbackQuery):
    visit = await db.get_active_merchant()
    en = cfg_str("merchant_enabled") == "1"
    lim_ids = cfg_id_list("merchant_limited_ids")
    all_c = {c["id"]: c["name"] for c in await db.list_cards()}
    lim_names = ", ".join(esc(all_c[i]) for i in lim_ids if i in all_c) or "<i>автовыбор (Ethereal/Exclusive/Mythic)</i>"
    st_s = f"🟢 <b>НА МЕСТЕ</b> (ост. {fmt_time_left(visit['expires_at'] - int(time.time()))})" if visit else "⚪️ Сейчас в пути"
    txt = (
        f"🕵️‍♂️ <b>УПРАВЛЕНИЕ СТРАНСТВУЮЩИМ ТОРГОВЦЕМ</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Автовизит (1 раз/день на 10 мин): <b>{'🟢 ВКЛ' if en else '🔴 ВЫКЛ'}</b>\n"
        f"• Статус сейчас: {st_s}\n"
        f"• 📦 Скидка на 2 случайных крейта: <b>-{cfg_int('merchant_crate_discount_pct')}%</b>\n"
        f"• 👑 Цена лимит-юнита: <b>{cfg_int('merchant_limited_price_gems'):,} 💎</b> | Сток: <b>{cfg_int('merchant_limited_stock')} шт.</b>\n"
        f"• 👑 Пул лимит-юнитов: {lim_names}"
    )
    rows = [
        [
            InlineKeyboardButton(text="🚀 Заспавнить на 10 мин (+анонс)", callback_data="amrc:spawn"),
            InlineKeyboardButton(text="🛑 Прогнать сейчас", callback_data="amrc:stop"),
        ],
        [
            InlineKeyboardButton(text=f"🔁 Автовизит: {'ВКЛ' if en else 'ВЫКЛ'}", callback_data="amrc:tgl"),
            InlineKeyboardButton(text="👑 Лимит-юниты (кнопки)", callback_data="amrc:lims:0"),
        ],
        [
            InlineKeyboardButton(text="💎 Цена лимит-юнита", callback_data="amrc:f:merchant_limited_price_gems"),
            InlineKeyboardButton(text="📦 Сток лимит-юнита", callback_data="amrc:f:merchant_limited_stock"),
        ],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ]
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


async def announce_merchant_arrival(bot: Bot, expires_at: int) -> None:
    left_m = max(1, (expires_at - int(time.time())) // 60)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🕵️‍♂️ Открыть лавку Торговца!", callback_data="merch:home")]])
    ann = (
        f"🕵️‍♂️✨ <b>ПРИБЫЛ СТРАНСТВУЮЩИЙ ТОРГОВЕЦ!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"⏳ Он пробудет ровно <b>{left_m} минут</b>!\n"
        f"• 2 случайных крейта со <b>скидкой 50%</b> (можно брать пачками!)\n"
        f"• Паки 🧬 Токенов трейтов, паразиты -50%, обмен 💰➔💎, Геймпасс со скидкой и <b>👑 Лимитированный юнит</b> с ограниченным стоком!\n\n"
        f"👇 Жми кнопку ниже или команду /merchant!"
    )
    for uid in await db.get_active_uids():
        try:
            await bot.send_message(uid, ann, reply_markup=kb)
            await asyncio.sleep(0.03)
        except Exception:
            pass


@router.callback_query(F.data == "adm:merch")
async def cb_adm_merch(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_merchant(cb)
    await cb.answer()


@router.callback_query(F.data == "amrc:spawn")
async def cb_amrc_spawn(cb: CallbackQuery, bot: Bot):
    visit = await db.spawn_merchant_visit(MERCHANT_DURATION_SEC)
    await db.log_admin(cb.from_user.id, f"Заспавнил Торговца #{visit['id']}")
    await cb.answer("🕵️‍♂️ Торговец прибыл на 10 минут! Рассылаю анонс...", show_alert=True)
    await render_adm_merchant(cb)
    asyncio.create_task(announce_merchant_arrival(bot, visit["expires_at"]))


@router.callback_query(F.data == "amrc:stop")
async def cb_amrc_stop(cb: CallbackQuery):
    await db.stop_merchant()
    await cb.answer("🛑 Торговец ушёл!", show_alert=True)
    await render_adm_merchant(cb)


@router.callback_query(F.data == "amrc:tgl")
async def cb_amrc_tgl(cb: CallbackQuery):
    await db.set_setting("merchant_enabled", "0" if cfg_str("merchant_enabled") == "1" else "1")
    await render_adm_merchant(cb)
    await cb.answer("Обновлено!")


@router.callback_query(F.data.startswith("amrc:f:"))
async def cb_amrc_f(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[2]
    await state.set_state(MerchantAdminFSM.edit_val)
    await state.update_data(key=key)
    await cb.message.answer(f"✏️ Введите новое число для <code>{key}</code> (сейчас: <code>{cfg_str(key)}</code>):", reply_markup=fsm_cancel_kb("adm:merch"))
    await cb.answer()


@router.message(MerchantAdminFSM.edit_val)
async def fsm_amrc_val(m: Message, state: FSMContext):
    key = (await state.get_data()).get("key", "")
    await state.clear()
    try:
        val = int((m.text or "").strip())
        if val <= 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ Введите положительное целое число.")
        return
    await db.set_setting(key, str(val))
    await render_adm_merchant(m)


@router.callback_query(F.data.startswith("amrc:lims:"))
async def cb_amrc_lims(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    sel = set(cfg_id_list("merchant_limited_ids"))
    per = 10
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows, row = [[InlineKeyboardButton(text="🧹 Очистить (автовыбор)", callback_data=f"amrc:lclr:{page}")]], []
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] in sel else "⬜ "
        row.append(InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']}{c['name'][:12]}", callback_data=f"amrc:lt:{c['id']}:{page}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"amrc:lims:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"amrc:lims:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Торговцу", callback_data="adm:merch")]])
    await render_view(cb, f"👑 <b>ПУЛ ЛИМИТИРОВАННЫХ ЮНИТОВ ТОРГОВЦА</b> (выбрано: {len(sel)}):", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("amrc:lt:"))
async def cb_amrc_lt(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    ids = cfg_id_list("merchant_limited_ids")
    cid = int(cid_s)
    if cid in ids:
        ids.remove(cid)
    else:
        ids.append(cid)
    await db.set_setting("merchant_limited_ids", json.dumps(ids))
    cb_copy_data = f"amrc:lims:{p_s}"
    # Перерисовываем текущую страницу выбора
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    sel = set(ids)
    page = int(p_s)
    per = 10
    tp = max(1, (len(cards) + per - 1) // per)
    rows, row = [[InlineKeyboardButton(text="🧹 Очистить (автовыбор)", callback_data=f"amrc:lclr:{page}")]], []
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] in sel else "⬜ "
        row.append(InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']}{c['name'][:12]}", callback_data=f"amrc:lt:{c['id']}:{page}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"amrc:lims:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"amrc:lims:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Торговцу", callback_data="adm:merch")]])
    await render_view(cb, f"👑 <b>ПУЛ ЛИМИТИРОВАННЫХ ЮНИТОВ ТОРГОВЦА</b> (выбрано: {len(sel)}):", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("amrc:lclr:"))
async def cb_amrc_lclr(cb: CallbackQuery):
    await db.set_setting("merchant_limited_ids", "[]")
    await cb.answer("🧹 Очищено!")
    await render_adm_merchant(cb)


# --- АДМИН: 🏰 УПРАВЛЕНИЕ КЛАНАМИ И ИТОГИ КЛАНОВОЙ ВОЙНЫ ---

async def render_adm_clans(target: Message | CallbackQuery, page: int = 0):
    clans = await db.list_clans(order_by="war_cp", limit=100)
    per = 8
    tp = max(1, (len(clans) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="🏆 Завершить неделю Клан-Войны (выдать награды)", callback_data="acl:finish_war")]
    ]
    for c in clans[page * per : (page + 1) * per]:
        rows.append([
            InlineKeyboardButton(text=f"[{c['tag']}] {c['name'][:14]} | 🔥{c['war_cp']} | 👥{c['members_cnt']}", callback_data=f"cl:view:{c['id']}"),
            InlineKeyboardButton(text="🗑", callback_data=f"acl:del:{c['id']}:{page}"),
        ])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:clans:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:clans:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]])
    await render_view(target, f"🏰 <b>УПРАВЛЕНИЕ КЛАНАМИ</b> (Всего: {len(clans)})", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("adm:clans:"))
async def cb_adm_clans(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_users"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_clans(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "acl:finish_war")
async def cb_acl_finish_war(cb: CallbackQuery, bot: Bot):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    _, msg = await finish_clan_war_week(bot, force=True)
    await db.log_admin(cb.from_user.id, f"Завершил Клан-Войну: {msg}")
    await cb.answer(msg, show_alert=True)
    await render_adm_clans(cb, 0)


@router.callback_query(F.data.startswith("acl:del:"))
async def cb_acl_del(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await db.delete_clan(int(cid_s))
    await db.log_admin(cb.from_user.id, f"Удалил клан #{cid_s}")
    await cb.answer("🗑 Клан распущен!", show_alert=True)
    await render_adm_clans(cb, int(p_s))


# --- АДМИН: 🎟 ПРОМОКОДЫ (С ПОДДЕРЖКОЙ 🧬 ТОКЕНОВ ТРЕЙТОВ) ---

async def _fmt_promo_reward(p: Dict[str, Any]) -> str:
    rt, rv, rq = p["reward_type"], p["reward_val"], int(p.get("reward_qty") or 1)
    if rt == "coins":
        return f"{int(rv):,} 💰"
    if rt == "gems":
        return f"{int(rv):,} 💎"
    if rt == "trait_tokens":
        return f"{int(rv):,} 🧬 Токенов"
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
    lines = [f"🎟 <b>ПРОМОКОДЫ (/promo)</b> (Всего: {len(promos)})", "━━━━━━━━━━━━━━━━━━"]
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Создать промокод", callback_data="aprm:new")]]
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
    await cb.message.answer("🎟 Введите текст нового промокода (латиница/цифры, напр. <code>UPDATE40</code>):", reply_markup=fsm_cancel_kb("adm:promo"))
    await cb.answer()


@router.message(PromoAdminFSM.code)
async def fsm_aprm_code(m: Message, state: FSMContext):
    code = re.sub(r"[^A-Za-z0-9_-]", "", (m.text or "").strip()).upper()
    if len(code) < 2 or len(code) > 32:
        await m.answer("❌ Код должен содержать 2–32 латинских букв/цифр.")
        return
    await state.update_data(code=code)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Монеты", callback_data="aprm:rt:coins"), InlineKeyboardButton(text="💎 Gems", callback_data="aprm:rt:gems")],
        [InlineKeyboardButton(text="🧬 Токены трейтов", callback_data="aprm:rt:trait_tokens"), InlineKeyboardButton(text="🎫 Геймпасс", callback_data="aprm:rt:gamepass")],
        [InlineKeyboardButton(text="🃏 Карта", callback_data="aprm:rt:card"), InlineKeyboardButton(text="🦠 Паразиты", callback_data="aprm:rt:parasite")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")],
    ])
    await m.answer(f"🎟 Код: <code>{code}</code>\nВыберите тип награды:", reply_markup=kb)


@router.callback_query(F.data.startswith("aprm:rt:"))
async def cb_aprm_rt(cb: CallbackQuery, state: FSMContext):
    rt = cb.data.split(":")[2]
    await state.update_data(reward_type=rt)
    if rt in ("coins", "gems", "trait_tokens"):
        await state.set_state(PromoAdminFSM.val)
        ico = {"coins": "💰 Монет", "gems": "💎 Gems", "trait_tokens": "🧬 Токенов трейтов"}[rt]
        await cb.message.answer(f"🔢 Введите количество <b>{ico}</b> за активацию:", reply_markup=fsm_cancel_kb("adm:promo"))
    elif rt == "gamepass":
        rows = [[InlineKeyboardButton(text=title, callback_data=f"aprm:rv:{pk}")] for pk, (title, _, _) in GAMEPASSES.items()]
        await render_view(cb, "🎫 Выберите ваучер Геймпасса:", InlineKeyboardMarkup(inline_keyboard=rows))
    elif rt == "parasite":
        rows = [[InlineKeyboardButton(text=name, callback_data=f"aprm:rv:{pk}")] for pk, (name, _) in PARASITES.items()]
        await render_view(cb, "🦠 Выберите тип паразита:", InlineKeyboardMarkup(inline_keyboard=rows))
    elif rt == "card":
        await state.set_state(PromoAdminFSM.val)
        await cb.message.answer("🃏 Введите <code>ID_карты количество</code> через пробел (напр. <code>12 1</code>):", reply_markup=fsm_cancel_kb("adm:promo"))
    await cb.answer()


@router.callback_query(F.data.startswith("aprm:rv:"))
async def cb_aprm_rv(cb: CallbackQuery, state: FSMContext):
    rv = cb.data.split(":")[2]
    rt = (await state.get_data()).get("reward_type")
    await state.update_data(reward_val=rv)
    if rt == "parasite":
        await state.set_state(PromoAdminFSM.val)
        await cb.message.answer("🔢 Сколько паразитов выдавать (напр. <code>3</code>)?", reply_markup=fsm_cancel_kb("adm:promo"))
    else:
        await state.update_data(reward_qty=1)
        await state.set_state(PromoAdminFSM.limits)
        await cb.message.answer("⚙️ Введите <code>лимит_активаций срок_в_часах</code> (<code>0 0</code> = безлимит):", reply_markup=fsm_cancel_kb("adm:promo"))
    await cb.answer()


@router.message(PromoAdminFSM.val)
async def fsm_aprm_val(m: Message, state: FSMContext):
    d = await state.get_data()
    rt = d.get("reward_type")
    parts = (m.text or "").split()
    try:
        if rt in ("coins", "gems", "trait_tokens"):
            amt = int(parts[0])
            if amt <= 0:
                raise ValueError
            await state.update_data(reward_val=str(amt), reward_qty=1)
        elif rt == "card":
            cid, qty = int(parts[0]), (int(parts[1]) if len(parts) > 1 else 1)
            if not await db.get_card(cid) or qty <= 0:
                raise ValueError
            await state.update_data(reward_val=str(cid), reward_qty=qty)
        elif rt == "parasite":
            qty = int(parts[0])
            if qty <= 0:
                raise ValueError
            await state.update_data(reward_qty=qty)
    except (ValueError, IndexError):
        await m.answer("❌ Неверный формат. Попробуйте ещё раз.")
        return
    await state.set_state(PromoAdminFSM.limits)
    await m.answer("⚙️ Введите <code>лимит_активаций срок_в_часах</code> (<code>0 0</code> = безлимит, <code>100 24</code> = 100 шт. / 24ч):", reply_markup=fsm_cancel_kb("adm:promo"))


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
    await db.create_promocode(d["code"], d["reward_type"], d["reward_val"], int(d.get("reward_qty", 1)), max_uses, exp_ts)
    await db.log_admin(m.from_user.id, f"Создал промокод {d['code']}")
    await m.answer(f"✅ Промокод <code>{esc(d['code'])}</code> создан!")
    await render_adm_promos(m)


@router.callback_query(F.data.startswith("aprm:tgl:"))
async def cb_aprm_tgl(cb: CallbackQuery):
    nxt = await db.toggle_promocode(cb.data.split(":")[2])
    await cb.answer("🟢 Включён!" if nxt else "🔴 Выключен!")
    await render_adm_promos(cb)


@router.callback_query(F.data.startswith("aprm:del:"))
async def cb_aprm_del(cb: CallbackQuery):
    code = cb.data.split(":")[2]
    await db.delete_promocode(code)
    await cb.answer("🗑 Промокод удалён!", show_alert=True)
    await render_adm_promos(cb)
# --- АДМИН: 🏢 ШТАБЫ HQ (УПРОЩЁННЫЕ РАЗДЕЛЬНЫЕ КНОПКИ НАГРАД 💰 / 💎 / 🏆) ---

# --- АДМИН: 🗺 ДИНАМИЧЕСКИЕ ЛОКАЦИИ / МАПЫ (HQ) — СОЗДАНИЕ, ПЕРЕИМЕНОВАНИЕ, УДАЛЕНИЕ ---

async def render_adm_hq_home(target: Message | CallbackQuery):
    zones = get_hq_zones(active_only=False)
    lines = [
        f"🗺 <b>ЛОКАЦИИ / МАПЫ (HQ) — Всего: {len(zones)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        "Свободно создавайте свои мапы (например, 🏰 Тёмный замок или 🌌 Космостанция), "
        "редактируйте этапы и удаляйте ненужные навсегда!\n",
    ]
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="➕ Создать новую мапу (HQ)", callback_data="ahq:znew")]]
    if not zones:
        lines.append("<i>Мап пока нет — в «⚔️ Играть» отображается только обычная арена.</i>")
    else:
        for z in zones:
            en_cnt = len(await db.list_hq_enemies(z["zone_key"]))
            st_ico = "🟢" if z.get("active", 1) else "🔴"
            lines.append(f"• {st_ico} <b>{esc(z['title'])}</b> — врагов: <b>{en_cnt}</b>")
            rows.append([InlineKeyboardButton(text=f"{st_ico} {z['title']} ({en_cnt} вр.)", callback_data=f"ahq:z:{z['zone_key']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_hq_zone(target: Message | CallbackQuery, zone: str):
    zobj = get_hq_zone(zone)
    if not zobj:
        await render_adm_hq_home(target)
        return
    ztitle = zobj["title"]
    is_act = bool(zobj.get("active", 1))
    stages = await db.list_hq_stages(zone)
    all_cards = {c["id"]: c for c in await db.list_cards()}
    en_cnt = len(await db.list_hq_enemies(zone))

    lines = [
        f"🗺 <b>{esc(ztitle.upper())}</b> ({'🟢 ВКЛ' if is_act else '🔴 ВЫКЛ'})",
        f"⚔️ Сторона врагов: <b>{esc(zobj['enemy_side_label'])}</b> | 👾 Врагов в пуле: <b>{en_cnt}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text=f"👾 Враги мапы ({en_cnt})", callback_data=f"ahq:ens:{zone}")],
        [
            InlineKeyboardButton(text="✏️ Переименовать", callback_data=f"ahq:zren:{zone}"),
            InlineKeyboardButton(text="🔴 Выключить" if is_act else "🟢 Включить", callback_data=f"ahq:ztgl:{zone}"),
        ],
    ]
    for st in stages:
        dk = st["diff"]
        dlbl = HQ_DIFFS.get(dk, (dk, 0))[0]
        rc = all_cards.get(int(st["reward_card_id"]))
        rname = rc["name"] if rc else "Нет награды"
        lines.append(
            f"• <b>{dlbl}</b>: {len(st['enemy_ids'])} вр., {st['team_size']} шт. x{fmt_pct(st['stat_mult'])} | "
            f"🎁 <b>{esc(rname)}</b> ({fmt_pct(st['infect_chance'])}%)"
        )
        rows.append([InlineKeyboardButton(text=f"⚙️ {dlbl} — {rname[:16]} ({fmt_pct(st['infect_chance'])}%)", callback_data=f"ahq:st:{zone}:{dk}")])
    rows.append([InlineKeyboardButton(text="🗑 Удалить мапу навсегда", callback_data=f"ahq:zdel:{zone}")])
    rows.append([InlineKeyboardButton(text="🔙 К списку мап", callback_data="adm:hq")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "ahq:znew")
async def cb_ahq_znew(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(HqAdminFSM.zone_create)
    await cb.message.answer(
        "🗺 <b>СОЗДАНИЕ НОВОЙ МАПЫ (HQ)</b>\n"
        "Введите название мапы (или <code>Название | Подпись врагов</code>):\n"
        "Пример: <code>🏰 Тёмный замок | 🏰 Гарнизон</code>",
        reply_markup=fsm_cancel_kb("adm:hq"),
    )
    await cb.answer()


@router.message(HqAdminFSM.zone_create)
async def fsm_ahq_znew(m: Message, state: FSMContext):
    await state.clear()
    raw = (m.text or "").strip()
    if not raw:
        return
    if "|" in raw:
        title, side = [p.strip() for p in raw.split("|", 1)]
    else:
        title, side = raw, raw
    zkey = await db.create_hq_zone(title, side)
    await db.log_admin(m.from_user.id, f"Создал мапу HQ {zkey} ({title})")
    await render_adm_hq_zone(m, zkey)


@router.callback_query(F.data.startswith("ahq:zren:"))
async def cb_ahq_zren(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    zone = cb.data.split(":")[2]
    await state.set_state(HqAdminFSM.zone_rename)
    await state.update_data(zone=zone)
    await cb.message.answer(
        "✏️ Введите новое название мапы (или <code>Название | Подпись врагов</code>):",
        reply_markup=fsm_cancel_kb(f"ahq:z:{zone}"),
    )
    await cb.answer()


@router.message(HqAdminFSM.zone_rename)
async def fsm_ahq_zren(m: Message, state: FSMContext):
    zone = (await state.get_data()).get("zone", "")
    await state.clear()
    raw = (m.text or "").strip()
    if zone and raw:
        if "|" in raw:
            t, s = [p.strip() for p in raw.split("|", 1)]
            await db.update_hq_zone(zone, title=t[:32], enemy_side_label=s[:24])
        else:
            await db.update_hq_zone(zone, title=raw[:32])
    await render_adm_hq_zone(m, zone)


@router.callback_query(F.data.startswith("ahq:ztgl:"))
async def cb_ahq_ztgl(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    zone = cb.data.split(":")[2]
    zobj = get_hq_zone(zone)
    if zobj:
        await db.update_hq_zone(zone, active=0 if zobj.get("active", 1) else 1)
    await render_adm_hq_zone(cb, zone)
    await cb.answer("Статус обновлён!")


@router.callback_query(F.data.startswith("ahq:zdel:"))
async def cb_ahq_zdel(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    zone = cb.data.split(":")[2]
    zobj = get_hq_zone(zone)
    if not zobj:
        await render_adm_hq_home(cb)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Да, удалить навсегда", callback_data=f"ahq:zdelok:{zone}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"ahq:z:{zone}"),
    ]])
    await render_view(cb, f"⚠️ Удалить мапу <b>{esc(zobj['title'])}</b>, все её 5 сложностей и всех её врагов навсегда?", kb)
    await cb.answer()


@router.callback_query(F.data.startswith("ahq:zdelok:"))
async def cb_ahq_zdelok(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    zone = cb.data.split(":")[2]
    await db.delete_hq_zone(zone)
    await db.log_admin(cb.from_user.id, f"Удалил мапу HQ {zone}")
    await cb.answer("🗑 Мапа удалена навсегда!", show_alert=True)
    await render_adm_hq_home(cb)



async def render_adm_hq_stage(target: Message | CallbackQuery, zone: str, diff: str):
    st = await db.get_hq_stage(zone, diff)
    if not st:
        await render_adm_hq_zone(target, zone)
        return
    _zo = get_hq_zone(zone)
    ztitle = _zo["title"] if _zo else zone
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
            InlineKeyboardButton(text=f"🎲 Шанс ({fmt_pct(st['infect_chance'])}%)", callback_data=f"ahq:stf:{zone}:{diff}:infect_chance"),
        ],
        [
            InlineKeyboardButton(text=f"💰 Монеты ({st['coins_min']}-{st['coins_max']})", callback_data=f"ahq:stf:{zone}:{diff}:coins"),
            InlineKeyboardButton(text=f"💎 Gems ({st['gems_min']}-{st['gems_max']})", callback_data=f"ahq:stf:{zone}:{diff}:gems"),
        ],
        [
            InlineKeyboardButton(text=f"🏆 Кубки (+{st['trophies_win']}/-{st['trophies_lose']})", callback_data=f"ahq:stf:{zone}:{diff}:trophies"),
            InlineKeyboardButton(text="👥 Кол-во и статы ИИ", callback_data=f"ahq:stf:{zone}:{diff}:team_mult"),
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
    await render_view(target, f"👾 <b>ВРАГИ {esc((get_hq_zone(zone) or {}).get('title', zone))} ({dlbl})</b>:", InlineKeyboardMarkup(inline_keyboard=rows))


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
    _zo = get_hq_zone(zone)
    ztitle = _zo["title"] if _zo else zone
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
        f"• Штаб: <b>{esc((get_hq_zone(e['zone']) or {}).get('title', e['zone']))}</b>\n"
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
    cancel_kb = fsm_cancel_kb(f"ahq:st:{zone}:{diff}")
    if fld == "infect_chance":
        await cb.message.answer(f"🎲 Введите новый шанс инфекта % (сейчас: <code>{fmt_pct(st['infect_chance'])}%</code>):", reply_markup=cancel_kb)
    elif fld == "team_mult":
        await cb.message.answer(f"👥 Введите <code>кол-во(1..4) множитель_ИИ</code> (сейчас: <code>{st['team_size']} {fmt_pct(st['stat_mult'])}</code>):", reply_markup=cancel_kb)
    elif fld == "coins":
        await cb.message.answer(f"💰 Введите <code>мин макс</code> монет (сейчас: <code>{st['coins_min']} {st['coins_max']}</code>):", reply_markup=cancel_kb)
    elif fld == "gems":
        await cb.message.answer(f"💎 Введите <code>мин макс</code> Gems (сейчас: <code>{st['gems_min']} {st['gems_max']}</code>):", reply_markup=cancel_kb)
    elif fld == "trophies":
        await cb.message.answer(f"🏆 Введите <code>за_победу за_поражение</code> кубков (сейчас: <code>{st['trophies_win']} {st['trophies_lose']}</code>):", reply_markup=cancel_kb)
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
        elif fld == "coins":
            mn, mx = int(p[0]), int(p[1])
            if mn < 1 or mx < mn:
                raise ValueError
            await db.update_hq_stage(zone, diff, coins_min=mn, coins_max=mx)
        elif fld == "gems":
            mn, mx = int(p[0]), int(p[1])
            if mn < 0 or mx < mn:
                raise ValueError
            await db.update_hq_stage(zone, diff, gems_min=mn, gems_max=mx)
        elif fld == "trophies":
            tw, tl = int(p[0]), int(p[1])
            if tw < 0 or tl < 0:
                raise ValueError
            await db.update_hq_stage(zone, diff, trophies_win=tw, trophies_lose=tl)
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
    await cb.message.answer(f"➕ Новый враг локации ({esc((get_hq_zone(zone) or {}).get('title', zone))})\nФормат: <code>Имя | HP | ATK</code>", reply_markup=fsm_cancel_kb(f"ahq:ens:{zone}"))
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
    await cb.message.answer(f"Введите новое значение для <b>{fld}</b>:", reply_markup=fsm_cancel_kb(f"ahq:ened:{eid_s}"))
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
    _zs = get_hq_zones()
    zone = e["zone"] if e else (_zs[0]["zone_key"] if _zs else "")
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
    await cb.message.answer("📰 Отправьте:\n<code>v4.1 | Заголовок</code>\n<code>• Пункт 1...</code>", reply_markup=fsm_cancel_kb("adm:ulogs"))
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
    tg_on = cfg_str("tg_enabled") == "1"
    tg_name = cfg_str("tg_name") or "🪲 Bug Event"
    cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(cur_id) if cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "Не выбрана"
    cr_id = cfg_int("tg_crate_id")
    cr_obj = await db.get_crate(cr_id) if cr_id else None
    cr_label = f"{cr_obj['name']} ({cr_obj['price']} {cur_name})" if cr_obj else "❌ Не выбран"
    allow_inf = cfg_str("tg_allow_infect") == "1"
    all_c = {c["id"]: c for c in await db.list_cards()}

    def _inf_txt(mk: str) -> str:
        c = all_c.get(cfg_int(f"tg_inf_card_{mk}"))
        ch = fmt_pct(cfg_float(f"tg_inf_chance_{mk}"))
        return f"🦠 {esc(c['name'])} ({ch}%)" if c else "🦠 по убитым"

    mode_lines = []
    for mk, mlbl in TG_MODES.items():
        mode_lines.append(
            f"• {mlbl}: {len(cfg_id_list(f'tg_enemies_{mk}'))} вр. | {cfg_int(f'tg_team_{mk}')} шт. x{cfg_float(f'tg_mult_{mk}')} | "
            f"{cfg_int(f'tg_rew_{mk}_min')}–{cfg_int(f'tg_rew_{mk}_max')} | {_inf_txt(mk)}"
        )

    txt = (
        f"🎉 <b>РЕДАКТОР ИВЕНТА — {esc(tg_name)}</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"• Статус: <b>{'🟢 ВКЛ' if tg_on else '🔴 ВЫКЛ'}</b> | <b>{esc(tg_name)}</b>\n"
        f"• Валюта: <b>{esc(cur_name)}</b> | Крейт: <b>{esc(cr_label)}</b>\n"
        f"• Заражение: <b>{'🟢 ВКЛ' if allow_inf else '🔴 ВЫКЛ'}</b>\n\n"
        + "\n".join(mode_lines)
    )
    rows = [
        [InlineKeyboardButton(text="🪲 Пресет: Bug Event (1 клик)", callback_data="atg:bugpreset")],
        [InlineKeyboardButton(text="🔴 Выключить" if tg_on else "🟢 Включить", callback_data="atg:tgl"), InlineKeyboardButton(text="✏️ Название", callback_data="atg:name")],
        [
            InlineKeyboardButton(text=f"🎲 Шанс бага ({cfg_str('bug_chance_pct')}%)", callback_data="atg:bugch"),
            InlineKeyboardButton(text="👑 Гарант-юнит", callback_data="atg:shopc:0"),
            InlineKeyboardButton(text=f"💰 Цена ({cfg_str('bug_shop_card_price')})", callback_data="atg:shopp"),
        ],
        [
            InlineKeyboardButton(text="👾 Easy", callback_data="atg:en:easy:0"),
            InlineKeyboardButton(text="👾 Med", callback_data="atg:en:med:0"),
            InlineKeyboardButton(text="👾 Hard", callback_data="atg:en:hard:0"),
            InlineKeyboardButton(text="👾 Insane", callback_data="atg:en:insane:0"),
        ],
        [
            InlineKeyboardButton(text="🦠 Easy", callback_data="atg:infc:easy:0"),
            InlineKeyboardButton(text="🦠 Med", callback_data="atg:infc:med:0"),
            InlineKeyboardButton(text="🦠 Hard", callback_data="atg:infc:hard:0"),
            InlineKeyboardButton(text="🦠 Insane", callback_data="atg:infc:insane:0"),
        ],
        [
            InlineKeyboardButton(text="🎲 %E", callback_data="atg:infch:easy"),
            InlineKeyboardButton(text="🎲 %M", callback_data="atg:infch:med"),
            InlineKeyboardButton(text="🎲 %H", callback_data="atg:infch:hard"),
            InlineKeyboardButton(text="🎲 %I", callback_data="atg:infch:insane"),
        ],
        [
            InlineKeyboardButton(text="🪲 E", callback_data="atg:rew:easy"),
            InlineKeyboardButton(text="🪲 M", callback_data="atg:rew:med"),
            InlineKeyboardButton(text="🪲 H", callback_data="atg:rew:hard"),
            InlineKeyboardButton(text="🪲 Insane", callback_data="atg:rew:insane"),
        ],
        [InlineKeyboardButton(text="📦 Крейт", callback_data="atg:cr"), InlineKeyboardButton(text="🪙 Валюта", callback_data="atg:cur")],
        [InlineKeyboardButton(text="⚖️ Статы ИИ (4)", callback_data="atg:mult"), InlineKeyboardButton(text="👥 Кол-во (4)", callback_data="atg:team")],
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
    nxt = "0" if cfg_str("tg_enabled") == "1" else "1"
    await db.set_setting("tg_enabled", nxt)
    if nxt == "0":
        await db.reset_all_event_modes()
    await cb.answer("🟢 ВКЛ!" if nxt == "1" else "🔴 ВЫКЛ!", show_alert=True)
    await render_adm_tg_home(cb)


@router.callback_query(F.data == "atg:inf")
async def cb_atg_inf(cb: CallbackQuery):
    nxt = "0" if cfg_str("tg_allow_infect") == "1" else "1"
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
    await cb.message.answer(f"🎲 Введите шанс инфекта (%) для {TG_MODES.get(mode, mode)}:", reply_markup=fsm_cancel_kb("adm:tg"))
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
    await cb.message.answer("✏️ Новое название ивента:", reply_markup=fsm_cancel_kb("adm:tg"))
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
    await cb.message.answer(f"🍗 Награда {TG_MODES.get(mode, mode)} — введите <code>мин макс</code>:", reply_markup=fsm_cancel_kb("adm:tg"))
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
    await cb.message.answer("⚖️ Введите множители ИИ <code>Easy Med Hard Insane</code>:", reply_markup=fsm_cancel_kb("adm:tg"))
    await cb.answer()


@router.message(TgAdminFSM.edit_mult)
async def fsm_atg_mult(m: Message, state: FSMContext):
    await state.clear()
    p = (m.text or "").split()
    try:
        e, md, h = parse_float(p[0]), parse_float(p[1]), parse_float(p[2])
        ins = parse_float(p[3]) if len(p) > 3 else cfg_float("tg_mult_insane")
        if min(e, md, h, ins) <= 0:
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>1.05 1.45 2.00 2.85</code>")
        return
    await db.set_setting("tg_mult_easy", str(e))
    await db.set_setting("tg_mult_med", str(md))
    await db.set_setting("tg_mult_hard", str(h))
    await db.set_setting("tg_mult_insane", str(ins))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:team")
async def cb_atg_team(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TgAdminFSM.edit_team)
    await cb.message.answer("👥 Введите кол-во врагов (1..4) <code>Easy Med Hard Insane</code>:", reply_markup=fsm_cancel_kb("adm:tg"))
    await cb.answer()


@router.message(TgAdminFSM.edit_team)
async def fsm_atg_team(m: Message, state: FSMContext):
    await state.clear()
    p = (m.text or "").split()
    try:
        e, md, h = int(p[0]), int(p[1]), int(p[2])
        ins = int(p[3]) if len(p) > 3 else cfg_int("tg_team_insane")
        if not (1 <= e <= 4 and 1 <= md <= 4 and 1 <= h <= 4 and 1 <= ins <= 4):
            raise ValueError
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>2 3 4 4</code>")
        return
    await db.set_setting("tg_team_easy", str(e))
    await db.set_setting("tg_team_med", str(md))
    await db.set_setting("tg_team_hard", str(h))
    await db.set_setting("tg_team_insane", str(ins))
    await render_adm_tg_home(m)


@router.callback_query(F.data == "atg:ann")
async def cb_atg_ann(cb: CallbackQuery, bot: Bot):
    tg_name = cfg_str("tg_name") or "🦃 Thanksgiving Event"
    uids = await db.get_active_uids()
    await cb.answer(f"📢 Рассылаю анонс ({len(uids)} игрокам)...", show_alert=True)
    for uid in uids:
        try:
            await bot.send_message(uid, f"🎉 <b>{esc(tg_name.upper())} АКТИВЕН!</b>\nЖми «{esc(get_menu_btn('event'))}» в меню (/start)!")
            await asyncio.sleep(0.03)
        except Exception:
            pass


# --- АДМИН: РЕДКОСТИ, ДОЧЕРНИЕ БОТЫ, КАРТЫ, ВАЛЮТЫ, КРЕЙТЫ, БУСТЫ ---

async def render_adm_rarities(target: Message | CallbackQuery):
    rars = sorted_rarities(reverse=True)
    rows = [[InlineKeyboardButton(text="➕ Создать Редкость", callback_data="arar:new")]]
    for r in rars:
        ser = " #️⃣" if r["has_serial"] else ""
        rows.append([InlineKeyboardButton(text=f"{r['emoji']} {r['name']} (W:{r['weight']} | 🦠{fmt_pct(r['infect_chance'])}%{ser})", callback_data=f"arar:ed:{r['key']}")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, f"🌟 <b>РЕДКОСТИ</b> ({len(rars)})", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_rarity_editor(target: Message | CallbackQuery, r_key: str):
    r_cache = get_ctx().rarities
    if r_key not in r_cache:
        await render_adm_rarities(target)
        return
    r = r_cache[r_key]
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
    await cb.message.answer("🌟 <code>Name | Emoji | Weight | InfectChance% | Serial(0/1)</code>", reply_markup=fsm_cancel_kb("adm:rar:0"))
    await cb.answer()


@router.message(RarityFSM.create)
async def fsm_arar_create(m: Message, state: FSMContext):
    await state.clear()
    r_cache = get_ctx().rarities
    parts = [p.strip() for p in (m.text or "").split("|")]
    try:
        name = parts[0]
        emoji = parts[1] if len(parts) > 1 and parts[1] else "✨"
        weight = int(parts[2]) if len(parts) > 2 else (max((r["weight"] for r in r_cache.values()), default=0) + 1)
        inf_ch = parse_float(parts[3]) if len(parts) > 3 else 0.01
        has_ser = 1 if (len(parts) > 4 and parts[4] == "1") else 0
        key = re.sub(r"[^a-z0-9_]", "", name.lower().replace(" ", "_")) or f"rar_{int(time.time())}"
        if key in r_cache or not (0.0 <= inf_ch <= 100.0):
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
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:", reply_markup=fsm_cancel_kb(f"arar:ed:{rk}"))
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
    if len(get_ctx().rarities) <= 1 or any(c["rarity"] == rk for c in await db.list_cards()):
        await cb.answer("Редкость используется!", show_alert=True)
        return
    await db.delete_rarity(rk)
    await cb.answer("🗑 Удалено!", show_alert=True)
    await render_adm_rarities(cb)


# --- ДОЧЕРНИЕ БОТЫ (КОНСТРУКТОР /linkbot — ТОЛЬКО ИЗ ГЛАВНОГО БОТА) ---

async def render_adm_child_bots(target: Message | CallbackQuery, page: int = 0):
    all_bots = await MAIN_CTX.db.list_child_bots()
    running = sum(1 for b in all_bots if child_manager.is_running(b["id"]))
    allow = MAIN_CTX.settings.get("allow_child_bots", "1") == "1"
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
    await render_view(target, f"🤖 <b>ДОЧЕРНИЕ БОТЫ (/linkbot — изолированные БД)</b>\nВсего: <b>{len(all_bots)}</b> | 🟢 Онлайн: <b>{running}</b>", InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_child_bot_detail(target: Message | CallbackQuery, cb_id: int, page: int):
    b = await MAIN_CTX.db.get_child_bot(cb_id)
    if not b:
        await render_adm_child_bots(target, page)
        return
    is_run = child_manager.is_running(cb_id)
    c_db_path = os.path.join(CHILD_DBS_DIR, f"bot_{b['bot_id'] or b['id']}.db")
    cst = await _inspect_sqlite_stats(c_db_path)
    txt = (
        f"🤖 <b>Бот #{b['id']}</b> (@{esc(b['username'] or '—')})\n"
        f"Владелец: <code>{b['owner_id']}</code> | Апдейтов: <b>{b['updates_count']}</b>\n"
        f"💾 Изолированная БД: 👥 <b>{cst['users']}</b> игр. | 🃏 <b>{cst['cards']}</b> карт | 📦 <b>{cst['crates']}</b> крейтов"
        + (f"\n⚠️ Ошибка: <code>{esc(b['last_error'])}</code>" if b.get("last_error") else "")
    )
    rows = [
        [InlineKeyboardButton(text="⏹ Стоп" if is_run else "▶️ Старт", callback_data=f"acb:{'stop' if is_run else 'start'}:{cb_id}:{page}"), InlineKeyboardButton(text="✅ Разбан" if b["is_banned"] else "🚫 Бан", callback_data=f"acb:ban:{cb_id}:{page}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"acb:del:{cb_id}:{page}"), InlineKeyboardButton(text="🔙 Назад", callback_data=f"adm:cbots:{page}")],
    ]
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("adm:cbots:"))
async def cb_adm_cbots(cb: CallbackQuery):
    if get_ctx().is_child or not await db.has_perm(cb.from_user.id, "manage_child_bots"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_child_bots(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "acb:tgl_allow")
async def cb_acb_allow(cb: CallbackQuery):
    if get_ctx().is_child:
        return
    await MAIN_CTX.db.set_setting("allow_child_bots", "0" if MAIN_CTX.settings.get("allow_child_bots", "1") == "1" else "1")
    await render_adm_child_bots(cb, 0)
    await cb.answer()


@router.callback_query(F.data.startswith("acb:all:"))
async def cb_acb_all(cb: CallbackQuery):
    if get_ctx().is_child:
        return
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
    row = await MAIN_CTX.db.get_child_bot(int(cid_s))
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
    row = await MAIN_CTX.db.get_child_bot(cid)
    if row:
        nxt = 0 if row["is_banned"] else 1
        if nxt == 1:
            await child_manager.stop_bot(cid, mark_db_inactive=True)
        await MAIN_CTX.db.update_child_bot(cid, is_banned=nxt)
    await render_adm_child_bot_detail(cb, cid, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("acb:del:"))
async def cb_acb_del(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    await child_manager.stop_bot(int(cid_s), mark_db_inactive=False)
    await MAIN_CTX.db.delete_child_bot(int(cid_s))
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
    await cb.message.answer("🃏 Введите <b>название</b> карты:", reply_markup=fsm_cancel_kb("adm:cards:0"))
    await cb.answer()


@router.message(CardFSM.name)
async def fsm_ac_name(m: Message, state: FSMContext):
    await state.update_data(name=(m.text or "").strip())
    await state.set_state(CardFSM.faction)
    await m.answer("🏷 Фракция:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=v, callback_data=f"acf:{k}")] for k, v in get_factions().items()]))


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
    await cb.message.answer("❤️⚔️ Введите <b>HP</b> и <b>ATK</b> через пробел (напр. <code>250 75</code>):", reply_markup=fsm_cancel_kb("adm:cards:0"))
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
        await m.answer("✨ Введите множители <b>ATK</b> и <b>HP</b> баффа (напр. <code>1.25 1.15</code>):", reply_markup=fsm_cancel_kb("adm:cards:0"))
    else:
        await state.set_state(CardFSM.desc)
        await m.answer("📝 Введите описание (или <code>-</code>):", reply_markup=fsm_cancel_kb("adm:cards:0"))


@router.message(CardFSM.boost)
async def fsm_ac_boost(m: Message, state: FSMContext):
    p = (m.text or "").split()
    try:
        await state.update_data(booster_dmg_mult=parse_float(p[0]), booster_hp_mult=parse_float(p[1]))
    except (ValueError, IndexError):
        await m.answer("❌ Пример: <code>1.25 1.15</code>")
        return
    await state.set_state(CardFSM.desc)
    await m.answer("📝 Введите описание (или <code>-</code>):", reply_markup=fsm_cancel_kb("adm:cards:0"))


@router.message(CardFSM.desc)
async def fsm_ac_desc(m: Message, state: FSMContext):
    t = (m.text or "").strip()
    await state.update_data(description="" if t == "-" else t)
    await state.set_state(CardFSM.photo)
    await m.answer("🖼 Отправьте фото карты (или <code>-</code>):", reply_markup=fsm_cancel_kb("adm:cards:0"))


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
    fake = {**c, "level": 1, "xp": 0, "is_shiny": 0, "is_infected": 0, "serial_number": 0, "sign_type": "none", "signed_by": "", "equip_slot": 0, "trait": ""}
    ai_st = "Скрыта от ИИ" if c["hide_from_ai"] else "Враг ИИ"
    idx_st = "НЕТ" if int(c.get("hide_from_index") or 0) else "ДА"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Имя", callback_data=f"ac:f:{cid}:name:{page}"), InlineKeyboardButton(text="🖼 Фото", callback_data=f"ac:f:{cid}:photo_id:{page}")],
        [InlineKeyboardButton(text="❤️ HP", callback_data=f"ac:f:{cid}:hp:{page}"), InlineKeyboardButton(text="⚔️ ATK", callback_data=f"ac:f:{cid}:atk:{page}")],
        [InlineKeyboardButton(text="🌟 Rarity", callback_data=f"ac:rarm:{cid}:{page}"), InlineKeyboardButton(text="🎯 Классы", callback_data=f"ac:clsm:{cid}:{page}")],
        [InlineKeyboardButton(text="📝 Описание", callback_data=f"ac:f:{cid}:description:{page}"), InlineKeyboardButton(text="✨ Buff", callback_data=f"ac:f:{cid}:boost:{page}")],
        [InlineKeyboardButton(text=f"🤖 ИИ: {ai_st}", callback_data=f"ac:ai:{cid}:{page}"), InlineKeyboardButton(text=f"📖 В Индексе: {idx_st}", callback_data=f"ac:hidx:{cid}:{page}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"ac:del:{cid}:{page}"), InlineKeyboardButton(text="🔙 К картам", callback_data=f"adm:cards:{page}")],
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
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:", reply_markup=fsm_cancel_kb(f"ac:ed:{c}:{p}"))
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


# --- ВАЛЮТЫ, КРЕЙТЫ, БУСТЫ ---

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
    await cb.message.answer("🪙 Название валюты:", reply_markup=fsm_cancel_kb("adm:cur"))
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
    cid = cb.data.split(":")[2]
    await state.set_state(CurFSM.drop_cfg)
    await state.update_data(cid=int(cid))
    await cb.message.answer("🎲 <code>шанс% мин макс</code>:", reply_markup=fsm_cancel_kb(f"acu:ed:{cid}"))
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
    await cb.message.answer("📦 Название крейта:", reply_markup=fsm_cancel_kb("adm:cr"))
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
    await cb.message.answer("💵 <code>цена | описание</code>:", reply_markup=fsm_cancel_kb("adm:cr"))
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
    await m.answer("🖼 Фото крейта (или <code>-</code>):", reply_markup=fsm_cancel_kb("adm:cr"))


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
    await cb.message.answer("⚖️ Вес / шанс:", reply_markup=fsm_cancel_kb("adm:cr"))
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
    await cb.message.answer(f"Новое значение для <b>{fld}</b>:", reply_markup=fsm_cancel_kb(f"acr:ed:{cid_s}"))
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
    await cb.message.answer("⚖️ Вес/шанс (<code>0</code> — убрать):", reply_markup=fsm_cancel_kb(f"acre:cards:{cid_s}:0"))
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


# --- ГЛОБАЛЬНЫЕ БУСТЫ LUCK / COINS ---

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
    await cb.message.answer("🎉 <code>множитель минуты</code> (напр. <code>2 60</code>):", reply_markup=fsm_cancel_kb("adm:ev"))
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


# --- АДМИН: ИГРОКИ (+ ВЫДАЧА 🧬 ТОКЕНОВ ТРЕЙТОВ, 🎫 ГЕЙМПАССОВ И 💎 GEMS) ---

@router.callback_query(F.data == "adm:users")
async def cb_adm_u(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFSM.find_u)
    await cb.message.answer("👥 Введите <b>@username</b> или <b>ID</b> игрока:", reply_markup=fsm_cancel_kb("adm:home"))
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
        [InlineKeyboardButton(text="🧬 +/- Токены", callback_data=f"au:tk:{t_uid}"), InlineKeyboardButton(text="🏆 +/- Кубки", callback_data=f"au:tr:{t_uid}")],
        [InlineKeyboardButton(text="🎁 Выдать Карту", callback_data=f"au:gc:{t_uid}:0"), InlineKeyboardButton(text="🎫 Выдать Геймпасс", callback_data=f"au:gp:{t_uid}")],
        [InlineKeyboardButton(text="🪙 Валюта", callback_data=f"au:cur:{t_uid}"), InlineKeyboardButton(text="🦠 +5 Паразитов", callback_data=f"au:p:elite:{t_uid}")],
        [InlineKeyboardButton(text="✅ Разбан" if u["is_banned"] else "🚫 Бан", callback_data=f"au:ban:{t_uid}"), InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data.startswith("au:tk:"))
async def cb_au_tk(cb: CallbackQuery, state: FSMContext):
    t = cb.data.split(":")[2]
    await state.set_state(TgAdminFSM.edit_tokens)
    await state.update_data(t=int(t))
    await cb.message.answer("🧬 Сумма Токенов трейтов (+/-):", reply_markup=fsm_cancel_kb(f"au:view:{t}"))
    await cb.answer()


@router.message(TgAdminFSM.edit_tokens)
async def fsm_au_tk(m: Message, state: FSMContext):
    t = (await state.get_data())["t"]
    await state.clear()
    try:
        await db.add_trait_tokens(t, int((m.text or "").strip()))
    except ValueError:
        await m.answer("❌ Число.")
        return
    await render_adm_user_card(m, t)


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
    t = cb.data.split(":")[2]
    await state.set_state(AdminFSM.u_coins)
    await state.update_data(t=int(t))
    await cb.message.answer("💰 Сумма монет (+/-):", reply_markup=fsm_cancel_kb(f"au:view:{t}"))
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
    t = cb.data.split(":")[2]
    await state.set_state(TgAdminFSM.edit_gems)
    await state.update_data(t=int(t))
    await cb.message.answer("💎 Сумма Gems (+/-):", reply_markup=fsm_cancel_kb(f"au:view:{t}"))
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
    t = cb.data.split(":")[2]
    await state.set_state(TgAdminFSM.edit_trophies)
    await state.update_data(t=int(t))
    await cb.message.answer("🏆 Изменение кубков (+/-):", reply_markup=fsm_cancel_kb(f"au:view:{t}"))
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
    await cb.message.answer("🔢 Сколько выдать (+/-)?", reply_markup=fsm_cancel_kb(f"au:view:{t}"))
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
    if t == get_owner_id():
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
    await cb.message.answer("📢 Отправьте сообщение для рассылки:", reply_markup=fsm_cancel_kb("adm:home"))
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
    await render_view(target, f"👮 <b>АДМИНЫ</b> (Owner: <code>{get_owner_id()}</code>)", InlineKeyboardMarkup(inline_keyboard=rows))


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
    await cb.message.answer("👮 ID или @username:", reply_markup=fsm_cancel_kb("adm:admins"))
    await cb.answer()


@router.message(AdminFSM.add_adm)
async def fsm_aa_add(m: Message, state: FSMContext):
    await state.clear()
    u = await db.find_user(m.text or "")
    tid = u["user_id"] if u else (int(m.text.strip()) if (m.text or "").strip().isdigit() else 0)
    if not tid or tid == get_owner_id():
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
    await cb.message.answer("🤝 ID или @username Партнёра:", reply_markup=fsm_cancel_kb("adm:sgn"))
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
    nxt = "0" if cfg_str("maintenance") == "1" else "1"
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
# 14. 💾 ИЗОЛИРОВАННЫЙ ОНЛАЙН-БЭКАП, ВОССТАНОВЛЕНИЕ И ОТКАТ БД (ДЛЯ ГЛАВНОГО И ДОЧЕРНИХ БОТОВ)
# ==============================================================================

db_upload_router = Router()


def _is_db_document(m: Message) -> bool:
    return bool(m.document and (m.document.file_name or "").lower().endswith((".db", ".sqlite", ".sqlite3")))


async def _inspect_sqlite_stats(path: str) -> Dict[str, int]:
    res = {"users": 0, "inventory": 0, "child_bots": 0, "cards": 0, "rarities": 0, "crates": 0, "currencies": 0}
    if not os.path.exists(path):
        return res
    try:
        async with aiosqlite.connect(path) as conn:
            tables = {r[0] for r in await (await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
            for tbl in res:
                if tbl in tables:
                    row = await (await conn.execute(f"SELECT COUNT(*) FROM {tbl}")).fetchone()
                    res[tbl] = int(row[0]) if row else 0
    except Exception:
        pass
    return res


async def _backup_prev_if_valuable() -> None:
    cur_path = get_ctx().db_path
    prev_path = f"{cur_path}.prev_bak"
    if not os.path.exists(cur_path):
        return
    cur_st = await _inspect_sqlite_stats(cur_path)
    if (cur_st["users"] > 0 or cur_st["child_bots"] > 0) or not os.path.exists(prev_path):
        try:
            await db.backup_to_file(prev_path)
        except Exception:
            pass


async def _merge_content_into_current_db(src_path: str) -> Dict[str, int]:
    cur_path = get_ctx().db_path
    stats = {"rarities": 0, "cards_upd": 0, "cards_add": 0, "crates": 0}
    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(cur_path) as dst:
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
    ctx = get_ctx()
    cur_path = ctx.db_path
    if not ctx.is_child:
        await child_manager.stop_all(mark_db_inactive=False)
    await _backup_prev_if_valuable()

    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(cur_path) as dst:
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
            "promo_uses", "clan_members", "clan_requests", "clan_war_scores", "clan_war_claims", "clans",
            "inventory", "user_discovered", "user_currencies", "user_quests",
            "users", "admins", "signers",
        ) + (("child_bots",) if not ctx.is_child else ()):
            if tbl in dst_tables:
                await dst.execute(f"DELETE FROM {tbl}")

        u_cnt = await copy_table_common_cols("users")
        cb_cnt = await copy_table_common_cols("child_bots") if not ctx.is_child else 0
        for t_plain in ("admins", "signers", "user_quests", "gamepass_vouchers", "user_active_passes", "promo_uses", "trade_board", "clans", "clan_members", "clan_requests", "clan_war_scores", "clan_war_claims"):
            await copy_table_common_cols(t_plain)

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
    started_cb = await child_manager.start_all_active() if not ctx.is_child else 0
    return {"users": u_cnt, "inventory": inv_cnt, "child_bots": cb_cnt, "started_cb": started_cb}


async def _replace_db_file(src_path: str, keep_src: bool = False) -> None:
    ctx = get_ctx()
    cur_path = ctx.db_path
    if not ctx.is_child:
        await child_manager.stop_all(mark_db_inactive=False)
    await _backup_prev_if_valuable()

    for suffix in ("-wal", "-shm", "-journal"):
        jpath = cur_path + suffix
        if os.path.exists(jpath):
            try:
                os.remove(jpath)
            except Exception:
                pass

    if not keep_src:
        try:
            os.replace(src_path, cur_path)
            return
        except OSError as exc:
            logger.warning("os.replace failed (%s), using SQLite backup API", exc)

    async with aiosqlite.connect(src_path) as src, aiosqlite.connect(cur_path) as dst:
        await src.backup(dst)
    if not keep_src and os.path.exists(src_path):
        try:
            os.remove(src_path)
        except Exception:
            pass


async def _perform_rollback(target: Message | CallbackQuery) -> None:
    ctx = get_ctx()
    prev_path = f"{ctx.db_path}.prev_bak"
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
        started_cb = await child_manager.start_all_active() if not ctx.is_child else 0
        st = await db.get_stats()
        await render_view(
            target,
            f"⏪✅ <b>БД ОТКАЧЕНА ИЗ .prev_bak!</b>\n👥 Игроков: <b>{st['users']}</b> | 🃏 Карт: <b>{st['cards']}</b>"
            + (f" | 🤖 Ботов: <b>{started_cb}/{st['child_bots']}</b>" if not ctx.is_child else ""),
            InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")]]),
        )
    except Exception as exc:
        logger.exception("Rollback failed: %s", exc)
        await render_view(target, f"❌ Ошибка отката: <code>{esc(str(exc)[:200])}</code>")


@db_upload_router.message(StateFilter("*"), Command("rollback_db"))
async def cmd_rollback_db(m: Message, state: FSMContext):
    if m.from_user.id != get_owner_id():
        return
    await state.clear()
    await _perform_rollback(m)


@router.callback_query(F.data == "adm:rbak")
async def cb_adm_rbak(cb: CallbackQuery):
    if cb.from_user.id != get_owner_id():
        await cb.answer("Только для Владельца!", show_alert=True)
        return
    prev_path = f"{get_ctx().db_path}.prev_bak"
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
        f"⏪ <b>ОТКАТ К .prev_bak</b>\nИгроков: <b>{pst['users']}</b> | Инвентарь: <b>{pst['inventory']}</b>",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data == "adm:rbak_go")
async def cb_adm_rbak_go(cb: CallbackQuery):
    if cb.from_user.id != get_owner_id():
        return
    await cb.answer("⏳ Откатываю...")
    await _perform_rollback(cb)


@router.callback_query(F.data == "adm:bak")
async def cb_bak(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_admins"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    cur_path = get_ctx().db_path
    tmp_bak = f"{cur_path}.snap_{int(time.time())}.db"
    fname = "my_bot_v40_backup.db" if get_ctx().is_child else "skibidi_cards_v40_backup.db"
    try:
        await db.backup_to_file(tmp_bak)
        await cb.message.answer_document(
            FSInputFile(tmp_bak, filename=fname),
            caption="💾 <b>Чистый онлайн-бэкап БД v4.0.</b>",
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
    owner_id = get_owner_id()
    if m.from_user.id != owner_id:
        if await db.is_admin(m.from_user.id):
            await m.answer(f"❌ Загружать БД может только Владелец этого бота (<code>{owner_id}</code>).")
        return

    await state.clear()
    ctx = get_ctx()
    wait_msg = await m.answer("⏳ Скачиваю и проверяю базу данных...")
    os.makedirs(os.path.dirname(os.path.abspath(ctx.db_path)), exist_ok=True)
    tmp_in = f"{ctx.db_path}.incoming_{int(time.time())}_{uuid.uuid4().hex[:6]}"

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
        cur_st = await _inspect_sqlite_stats(ctx.db_path)
        tok = uuid.uuid4().hex[:8]
        ctx.pending_db_uploads[tok] = {"path": tmp_in, "ts": time.time()}

        rows = [
            [InlineKeyboardButton(text="✅ Полная замена БД", callback_data=f"dbup:full:{tok}")],
            [InlineKeyboardButton(text="🧩 Влить ТОЛЬКО контент (карты/крейты)", callback_data=f"dbup:content:{tok}")],
        ]
        if in_st["users"] > 0 or in_st["child_bots"] > 0:
            rows.append([InlineKeyboardButton(text="👥 Вернуть ТОЛЬКО игроков и кланы", callback_data=f"dbup:players:{tok}")])
        rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data=f"dbup:cancel:{tok}")])

        txt = (
            f"📥 <b>ЗАГРУЖЕНА БД:</b> <code>{esc(m.document.file_name or 'db')}</code>\n━━━━━━━━━━━━━━━━━━\n"
            f"📦 Новый файл: 👥 <b>{in_st['users']}</b> | 🎒 <b>{in_st['inventory']}</b> | 🃏 <b>{in_st['cards']}</b>\n"
            f"💾 В боте сейчас: 👥 <b>{cur_st['users']}</b> | 🎒 <b>{cur_st['inventory']}</b> | 🃏 <b>{cur_st['cards']}</b>\n\n"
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
    if cb.from_user.id != get_owner_id():
        return
    ctx = get_ctx()
    _, action, tok = cb.data.split(":")
    info = ctx.pending_db_uploads.pop(tok, None)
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
            started_cb = await child_manager.start_all_active() if not ctx.is_child else 0
            st = await db.get_stats()
            await render_view(
                cb,
                f"✅ <b>БД ЗАМЕНЕНА И ОБНОВЛЕНА ДО v4.0!</b>\n"
                f"👥 Игроков: <b>{st['users']}</b> | 🏰 Кланов: <b>{st['clans']}</b> | 🃏 Карт: <b>{st['cards']}</b>\n"
                f"📦 Крейтов: <b>{st['crates']}</b>"
                + (f" | 🤖 Ботов: <b>{started_cb}/{st['child_bots']}</b>" if not ctx.is_child else ""),
            )
        elif action == "content":
            await _backup_prev_if_valuable()
            res = await _merge_content_into_current_db(src_path)
            await render_view(cb, f"🧩✅ Контент влит! Карт +{res['cards_add']} / обн. {res['cards_upd']} | Крейтов: {res['crates']}")
        elif action == "players":
            res = await _merge_players_from_db(src_path)
            await render_view(cb, f"👥✅ Игроки восстановлены: <b>{res['users']}</b> | Инвентарь: <b>{res['inventory']}</b>")
    except Exception as exc:
        logger.exception("DB apply error: %s", exc)
        await render_view(cb, f"❌ Ошибка: <code>{esc(str(exc)[:220])}</code>")
    finally:
        if src_path and os.path.exists(src_path):
            try:
                os.remove(src_path)
            except Exception:
                pass



# ==============================================================================
# 14.5 v4.5 ЭТАП 1: 🌟 ПРЕСТИЖ, ♻️ КУЗНИЦА ПЫЛИ, 📘 КНИГИ XP И СБРОС ТОП-15
# ==============================================================================

async def finish_trophy_season_week(bot: Bot, force: bool = False) -> Tuple[bool, str]:
    """Еженедельный мягкий сброс кубков у Топ-15 + выдача 🌟 Звёзд Престижа, 💎 Gems, 🧬 Токенов и значка."""
    wk = current_weekly_key()
    prev_wk = cfg_str("last_trophy_reset_week")
    if not force:
        if not prev_wk:
            await db.set_setting("last_trophy_reset_week", wk)
            return False, "Инициализирована текущая неделя кубков."
        if prev_wk == wk:
            return False, "Неделя кубков ещё не завершилась."

    top15 = await db.get_top_trophy_users(15)
    await db.clear_all_prestige_badges()
    rewarded = 0

    for rank, row in enumerate(top15, 1):
        uid = int(row["user_id"])
        old_tr = int(row["trophies"])
        new_tr = calc_soft_reset_trophies(old_tr)
        spec = next((r for r in PRESTIGE_RANK_REWARDS if rank <= r[0]), None)
        if not spec:
            continue
        _, st_rew, g_rew, tok_rew = spec
        bp_rew = 200 if rank == 1 else (160 if rank == 2 else (130 if rank == 3 else (90 if rank <= 10 else 60)))
        badge = "👑 #1" if rank == 1 else ("🥈 #2" if rank == 2 else ("🥉 #3" if rank == 3 else "🏆 Top-15"))
        await db.update_user(uid, trophies=new_tr, prestige_badge=badge)
        await db.add_prestige_stars(uid, st_rew)
        await db.add_gems(uid, g_rew)
        await db.add_trait_tokens(uid, tok_rew)
        await db.add_bp_xp(uid, bp_rew)
        rewarded += 1
        try:
            await bot.send_message(
                uid,
                f"🏆🌟 <b>ИТОГИ НЕДЕЛИ КУБКОВ ({esc(prev_wk or wk)})!</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"Вы заняли <b>#{rank} место</b> в Топ-15 (было <b>{old_tr:,} 🏆</b>)!\n"
                f"♻️ Мягкий сброс нового сезона: <b>{old_tr:,} 🏆 ➔ {new_tr:,} 🏆</b>\n\n"
                f"🎁 <b>Ваши награды:</b>\n"
                f"• 🌟 Звёзды Престижа: <b>+{st_rew} 🌟</b>\n"
                f"• 💎 Gems: <b>+{g_rew} 💎</b> | 🧬 Токены: <b>+{tok_rew} 🧬</b> | 🎟 BP XP: <b>+{bp_rew}</b>\n"
                f"• 🏅 Значок недели в профиле: <b>{badge}</b>\n\n"
                f"<i>Потратить 🌟 Звёзды можно в «👤 Профиль → 🌟 Магазин Престижа»!</i>",
            )
        except Exception:
            pass

    await db.set_setting("last_trophy_reset_week", wk)
    return True, f"✅ Сброс Топ-15 выполнен! Награждено игроков: {rewarded}."


# -------------------- 🌟 МАГАЗИН ПРЕСТИЖА --------------------

async def render_prestige_shop(target: Message | CallbackQuery, uid: int, tab: str = "titles"):
    u = await db.get_user(uid)
    stars = int(u.get("prestige_stars", 0))
    owned_t = set(parse_json_str_list(u.get("prestige_titles_json")))
    owned_th = set(parse_json_str_list(u.get("ui_themes_json")))
    cur_title = u.get("prestige_title") or "Нет"
    cur_theme = str(u.get("ui_theme") or "default")
    cur_theme_lbl = PRESTIGE_THEMES.get(cur_theme, PRESTIGE_THEMES["default"])["name"]

    lines = [
        "🌟 <b>МАГАЗИН ПРЕСТИЖА</b>",
        f"Ваш баланс: <b>{stars:,} 🌟 Звёзд Престижа</b>",
        f"🏷 Титул: <b>{esc(cur_title)}</b> | 🎨 Тема PNG: <b>{esc(cur_theme_lbl)}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• 🏷 Титулы •" if tab == "titles" else "🏷 Титулы", callback_data="prs:tab:titles"),
        InlineKeyboardButton(text="• 🎨 Темы •" if tab == "themes" else "🎨 Темы PNG", callback_data="prs:tab:themes"),
        InlineKeyboardButton(text="• 🎁 Паки •" if tab == "packs" else "🎁 Паки/Карта", callback_data="prs:tab:packs"),
    ]]

    if tab == "titles":
        lines.append("<i>Одновременно можно носить только <b>1 титул</b> (нажмите на надетый, чтобы снять, или на другой — чтобы заменить).</i>\n")
        for k, (lbl, cost) in PRESTIGE_TITLES.items():
            is_own = k in owned_t
            is_eq = cur_title == lbl
            st = "✅ Надет (1/1)" if is_eq else ("🎒 Куплен (надеть)" if is_own else f"🌟 {cost}")
            lines.append(f"• <b>{lbl}</b> — {st}")
            btn = f"{'✅ Снять: ' if is_eq else ('🎒 Надеть: ' if is_own else f'🌟{cost} | ')}{lbl}"
            rows.append([InlineKeyboardButton(text=btn, callback_data=f"prs:buy:title:{k}:titles")])
        for bk, blbl in BP_SEASON_TITLES.items():
            if bk in owned_t:
                is_eq = cur_title == blbl
                lines.append(f"• <b>{blbl}</b> — {'✅ Надет (1/1)' if is_eq else '🎟 Сезонный (надеть)'}")
                rows.append([InlineKeyboardButton(text=f"{'✅ Снять: ' if is_eq else '🎟 Надеть: '}{blbl}", callback_data=f"prs:buy:title:{bk}:titles")])
        if cur_title != "Нет":
            rows.append([InlineKeyboardButton(text="➖ Снять текущий титул", callback_data="prs:buy:title:none:titles")])
    elif tab == "themes":
        lines.append("<i>Темы меняют стиль PNG-картинки Дерева навыков и Battle Pass!</i>\n")
        for k, th in PRESTIGE_THEMES.items():
            is_own = (k == "default") or (k in owned_th)
            is_eq = cur_theme == k
            cost = int(th["cost"])
            st = "✅ Активна" if is_eq else ("🎒 Куплена" if is_own else f"🌟 {cost}")
            lines.append(f"• <b>{th['name']}</b> — {st}")
            btn = f"{'✅ ' if is_eq else ('🎨 Включить: ' if is_own else f'🌟{cost} | ')}{th['name']}"
            rows.append([InlineKeyboardButton(text=btn, callback_data=f"prs:buy:theme:{k}:themes")])
    else:
        lines.append("<i>Обмен 🌟 Звёзд на редкие ресурсы и сезонную карту Престижа:</i>\n")
        lines.append("• 🧬 <b>5x Токенов трейтов</b> — <b>8 🌟</b>")
        lines.append("• 📘 <b>5x Книг XP (+2 500 XP)</b> — <b>5 🌟</b>")
        rows.append([
            InlineKeyboardButton(text="🧬 5x Токенов (8🌟)", callback_data="prs:buy:pack:tok5:packs"),
            InlineKeyboardButton(text="📘 5x Книг XP (5🌟)", callback_data="prs:buy:pack:book5:packs"),
        ])
        pcid = cfg_int("prestige_card_id")
        pcost = max(1, cfg_int("prestige_card_cost"))
        pcard = await db.get_card(pcid) if pcid > 0 else None
        if pcard:
            r_ico = get_rarity(pcard["rarity"])["emoji"]
            lines.append(
                f"\n👑 <b>СЕЗОННАЯ КАРТА ПРЕСТИЖА:</b>\n"
                f"• {r_ico} <b>{esc(pcard['name'])}</b> (❤️{pcard['hp']} ⚔️{pcard['atk']}) — <b>{pcost} 🌟</b>"
            )
            rows.append([InlineKeyboardButton(text=f"👑 Купить {pcard['name'][:18]} ({pcost}🌟)", callback_data="prs:buy:card:season:packs")])
        else:
            lines.append("\n👑 <i>Сезонная карта Престижа появится скоро!</i>")

    rows.append([
        InlineKeyboardButton(text="🏆 Лидерборд Топ-15", callback_data="top:trophies"),
        InlineKeyboardButton(text="🔙 В Профиль", callback_data="prof:ref"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "prs:shop")
async def cb_prs_shop(cb: CallbackQuery):
    await render_prestige_shop(cb, cb.from_user.id, "titles")
    await cb.answer()


@router.callback_query(F.data.startswith("prs:tab:"))
async def cb_prs_tab(cb: CallbackQuery):
    await render_prestige_shop(cb, cb.from_user.id, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("prs:buy:"))
async def cb_prs_buy(cb: CallbackQuery):
    _, _, kind, key, tab = cb.data.split(":")
    _, msg = await db.buy_or_equip_prestige(cb.from_user.id, kind, key)
    await cb.answer(msg, show_alert=True)
    await render_prestige_shop(cb, cb.from_user.id, tab)


# -------------------- ♻️ КУЗНИЦА ПЫЛИ И 📘 КНИГИ XP --------------------

async def render_dust_forge(target: Message | CallbackQuery, uid: int, tab: str = "craft"):
    u = await db.get_user(uid)
    dust = int(u.get("dust", 0))
    books = int(u.get("xp_books", 0))

    lines = [
        "♻️ <b>КУЗНИЦА ПЫЛИ</b>",
        f"✨ Пыль: <b>{dust:,}</b> | 📘 Книги XP: <b>{books}</b> | 🧬 Токены: <b>{u.get('trait_tokens', 0)}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• ⚒ Крафт •" if tab == "craft" else "⚒ Крафт за Пыль", callback_data="dust:tab:craft"),
        InlineKeyboardButton(text="• 🔥 Переплавка •" if tab == "smelt" else "🔥 Переплавить карты", callback_data="dust:tab:smelt"),
    ]]

    if tab == "craft":
        lines.extend([
            "<b>Рецепты Кузницы:</b>",
            "• 📘 <b>1x Книга XP (+500 XP карте)</b> — <b>40 ✨</b>",
            "• 📘 <b>5x Книг XP (+2 500 XP)</b> — <b>180 ✨</b>",
            "• 🧬 <b>1x Токен трейтов</b> — <b>120 ✨</b>",
            "• 🧬 <b>5x Токенов трейтов</b> — <b>550 ✨</b>",
        ])
        rows.append([
            InlineKeyboardButton(text="📘 1x Книга (40✨)", callback_data="dust:cr:book1"),
            InlineKeyboardButton(text="📘 5x Книг (180✨)", callback_data="dust:cr:book5"),
        ])
        rows.append([
            InlineKeyboardButton(text="🧬 1x Токен (120✨)", callback_data="dust:cr:tok1"),
            InlineKeyboardButton(text="🧬 5x Токенов (550✨)", callback_data="dust:cr:tok5"),
        ])
        if is_capture_enabled():
            lines.append("• 💎 <b>1x Элитный паразит</b> — <b>90 ✨</b>")
            rows.append([InlineKeyboardButton(text="💎 1x Элит. паразит (90✨)", callback_data="dust:cr:pelite1")])
        if books > 0:
            rows.append([InlineKeyboardButton(text=f"📘 Применить Книги XP к карте ({books} шт.)", callback_data="dust:books:0")])
    else:
        inv = await db.get_inventory(uid)
        smeltable: Dict[str, int] = {}
        for c in inv:
            if (
                c["equip_slot"] == 0
                and not c.get("market_id")
                and not c["is_shiny"]
                and not c["is_infected"]
                and c["sign_type"] == "none"
                and not c.get("trait")
            ):
                rk = str(c["rarity"]).lower()
                smeltable[rk] = smeltable.get(rk, 0) + 1
        lines.append("<i>Выход ✨ Пыли за 1 шт.: Common 2 | Uncommon 5 | Epic 20 | Legendary 75 | Mythic 200</i>")
        lines.append("🛡 <i>Колода, стенды, ✨ Shiny, 🦠 Infected, 🧬 Трейты и ✍️ Сигны защищены!</i>\n")
        for rk in ("common", "uncommon", "epic", "legendary", "mythic"):
            cnt = smeltable.get(rk, 0)
            r = get_rarity(rk)
            dv = DUST_VALUES.get(rk, 2)
            if cnt > 0:
                rows.append([InlineKeyboardButton(
                    text=f"🔥 Переплавить {r['emoji']} {r['name']} ({cnt} шт. = +{cnt * dv:,} ✨)",
                    callback_data=f"dust:bulk:{rk}",
                )])
            else:
                rows.append([InlineKeyboardButton(text=f"{r['emoji']} {r['name']} — 0 шт. ({dv}✨/шт)", callback_data="noop")])

    rows.append([
        InlineKeyboardButton(text="🎒 Инвентарь", callback_data="inv:all:0"),
        InlineKeyboardButton(text="🔙 В Профиль", callback_data="prof:ref"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_xp_book_picker(target: Message | CallbackQuery, uid: int, page: int = 0):
    u = await db.get_user(uid)
    books = int(u.get("xp_books", 0))
    inv = [c for c in await db.get_inventory(uid) if not c.get("market_id") and int(c["level"]) < MAX_CARD_LEVEL]
    inv.sort(key=lambda x: (1 if x["equip_slot"] > 0 else 0, get_rarity(x["rarity"])["weight"], x["level"]), reverse=True)
    per = 7
    tp = max(1, (len(inv) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    lines = [
        f"📘 <b>ПРОКАЧКА КНИГАМИ XP (В наличии: {books} шт.)</b>",
        f"<i>1 книга = +{int(XP_BOOK_VALUE)} XP карте. Выберите юнита:</i>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for c in inv[page * per : (page + 1) * per]:
        r_ico = get_rarity(c["rarity"])["emoji"]
        slot_s = f"✅#{c['equip_slot']} " if c["equip_slot"] > 0 else ""
        brow = [InlineKeyboardButton(text=f"{slot_s}{r_ico} {c['name'][:14]} L.{c['level']} (+1📘)", callback_data=f"dust:ub:{c['inv_id']}:1:{page}")]
        if books >= 5:
            brow.append(InlineKeyboardButton(text="+5📘", callback_data=f"dust:ub:{c['inv_id']}:5:{page}"))
        rows.append(brow)
    if not inv:
        lines.append("<i>Все ваши карты уже максимального уровня!</i>")
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"dust:books:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"dust:books:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Кузницу Пыли", callback_data="dust:home")]])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "dust:home")
async def cb_dust_home(cb: CallbackQuery):
    await render_dust_forge(cb, cb.from_user.id, "craft")
    await cb.answer()


@router.callback_query(F.data.startswith("dust:tab:"))
async def cb_dust_tab(cb: CallbackQuery):
    await render_dust_forge(cb, cb.from_user.id, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("dust:cr:"))
async def cb_dust_craft(cb: CallbackQuery):
    _, msg = await db.craft_with_dust(cb.from_user.id, cb.data.split(":")[2])
    await cb.answer(msg, show_alert=True)
    await render_dust_forge(cb, cb.from_user.id, "craft")


@router.callback_query(F.data.startswith("dust:bulk:"))
async def cb_dust_bulk(cb: CallbackQuery):
    rk = cb.data.split(":")[2]
    cnt, gained = await db.bulk_smelt_by_rarity(cb.from_user.id, rk)
    if cnt <= 0:
        await cb.answer("Нет доступных карт этой редкости для переплавки.", show_alert=True)
        return
    await cb.answer(f"♻️ Переплавлено {cnt} шт. ➔ +{gained:,} ✨ Пыли!", show_alert=True)
    await render_dust_forge(cb, cb.from_user.id, "smelt")


@router.callback_query(F.data.startswith("dust:books:"))
async def cb_dust_books(cb: CallbackQuery):
    await render_xp_book_picker(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("dust:ub:"))
async def cb_dust_use_book(cb: CallbackQuery):
    _, _, iid_s, qty_s, p_s = cb.data.split(":")
    _, msg = await db.use_xp_books_on_card(cb.from_user.id, int(iid_s), int(qty_s))
    await cb.answer(msg, show_alert=True)
    await render_xp_book_picker(cb, cb.from_user.id, int(p_s))


@router.callback_query(F.data.startswith("c:xpb:"))
async def cb_c_xpbook(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    _, msg = await db.use_xp_books_on_card(cb.from_user.id, int(iid_s), 1)
    await cb.answer(msg, show_alert=True)
    await render_card_view(cb, cb.from_user.id, int(iid_s), flt, int(p_s))


@router.callback_query(F.data.startswith("c:sm:"))
async def cb_c_smelt_ask(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    iid = int(iid_s)
    it = await db.get_inv_item(iid)
    if not it or it["user_id"] != cb.from_user.id:
        await cb.answer("Карта не найдена.", show_alert=True)
        return
    if it.get("is_locked"):
        await cb.answer("🔒 Карта защищена замком! Сначала снимите замок.", show_alert=True)
        return
    dv = calc_card_dust(it)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Да, в Пыль (+{dv} ✨)", callback_data=f"c:smok:{iid}:{flt}:{p_s}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"c:v:{iid}:{flt}:{p_s}"),
    ]])
    await render_view(cb, f"♻️ Переплавить <b>{esc(it['name'])}</b>{card_badges(it)} (Lvl.{it['level']}) в <b>+{dv} ✨ Пыли</b>?", kb)
    await cb.answer()


@router.callback_query(F.data.startswith("c:smok:"))
async def cb_c_smelt_ok(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    _, msg, _ = await db.smelt_inv_item(cb.from_user.id, int(iid_s))
    await cb.answer(msg, show_alert=True)
    await render_inventory(cb, cb.from_user.id, flt if flt != "deck" else "all", int(p_s))


# -------------------- ⚙️ АДМИН: 🌟 ПРЕСТИЖ И СБРОС ТОП-15 --------------------

async def render_adm_prestige(target: Message | CallbackQuery):
    top15 = await db.get_top_trophy_users(15)
    last_wk = cfg_str("last_trophy_reset_week") or "—"
    pcid = cfg_int("prestige_card_id")
    pcost = max(1, cfg_int("prestige_card_cost"))
    pcard = await db.get_card(pcid) if pcid > 0 else None
    pcard_s = f"#{pcard['id']} {esc(pcard['name'])}" if pcard else "Не выбрана"

    lines = [
        "🌟 <b>АДМИН: ЛИГА ПРЕСТИЖА И СБРОС ТОП-15</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• Текущая ISO-неделя: <code>{current_weekly_key()}</code> | Последний сброс: <code>{esc(last_wk)}</code>",
        f"• 👑 Сезонная карта Престижа: <b>{pcard_s}</b> (цена: <b>{pcost} 🌟</b>)\n",
        "<b>Предпросмотр мягкого сброса (Топ-5 из 15):</b>",
    ]
    if not top15:
        lines.append("<i>Нет игроков с кубками.</i>")
    else:
        for i, r in enumerate(top15[:5], 1):
            old_t = int(r["trophies"])
            new_t = calc_soft_reset_trophies(old_t)
            lines.append(f"{i}. <b>{esc(r['full_name'])}</b>: {old_t:,} 🏆 ➔ <b>{new_t:,} 🏆</b>")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Завершить неделю Топ-15 (сброс + награды)", callback_data="aprs:reset_ask")],
        [
            InlineKeyboardButton(text="👑 Выбрать карту Престижа", callback_data="aprs:cpick:0"),
            InlineKeyboardButton(text=f"🌟 Цена карты ({pcost}🌟)", callback_data="aprs:ccost"),
        ],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, "\n".join(lines), kb)


@router.callback_query(F.data == "adm:prestige")
async def cb_adm_prestige(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_prestige(cb)
    await cb.answer()


@router.callback_query(F.data == "aprs:reset_ask")
async def cb_aprs_reset_ask(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Да, сбросить Топ-15 сейчас!", callback_data="aprs:reset_go"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="adm:prestige"),
    ]])
    await render_view(
        cb,
        "⚠️ <b>ПОДТВЕРЖДЕНИЕ СБРОСА ТОП-15</b>\n"
        "Кубки Топ-15 игроков будут мягко откачены, а им начислятся 🌟 Звёзды Престижа, 💎 Gems, 🧬 Токены и значки недели.",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data == "aprs:reset_go")
async def cb_aprs_reset_go(cb: CallbackQuery, bot: Bot):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    _, msg = await finish_trophy_season_week(bot, force=True)
    await db.log_admin(cb.from_user.id, f"Сброс Топ-15 кубков: {msg}")
    await cb.answer(msg, show_alert=True)
    await render_adm_prestige(cb)


@router.callback_query(F.data.startswith("aprs:cpick:"))
async def cb_aprs_cpick(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    page = int(cb.data.split(":")[2])
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    cur_id = cfg_int("prestige_card_id")
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="❌ Убрать карту из Магазина", callback_data="aprs:cset:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_id else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"aprs:cset:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"aprs:cpick:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"aprs:cpick:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 Назад", callback_data="adm:prestige")]])
    await render_view(cb, "👑 <b>ВЫБОР СЕЗОННОЙ КАРТЫ ПРЕСТИЖА:</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("aprs:cset:"))
async def cb_aprs_cset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await db.set_setting("prestige_card_id", cb.data.split(":")[2])
    await cb.answer("✅ Сезонная карта Престижа обновлена!", show_alert=True)
    await render_adm_prestige(cb)


@router.callback_query(F.data == "aprs:ccost")
async def cb_aprs_ccost(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(PrestigeAdminFSM.edit_cost)
    await cb.message.answer(
        f"🌟 Введите новую цену сезонной карты в Звёздах Престижа (сейчас: <code>{cfg_str('prestige_card_cost')}</code>):",
        reply_markup=fsm_cancel_kb("adm:prestige"),
    )
    await cb.answer()


@router.message(PrestigeAdminFSM.edit_cost)
async def fsm_aprs_ccost(m: Message, state: FSMContext):
    await state.clear()
    try:
        val = int((m.text or "").strip())
        if val <= 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ Введите целое число > 0.")
        return
    await db.set_setting("prestige_card_cost", str(val))
    await render_adm_prestige(m)



# ==============================================================================
# 14.6 v4.5 ЭТАП 2: 🎟 BATTLE PASS + 👑 PREMIUM PASS (ЖИВОЙ PNG И АДМИНКА)
# ==============================================================================

async def _build_bp_caption_and_kb(u: Dict[str, Any], bp_st: Dict[str, Any], page: int) -> Tuple[str, InlineKeyboardMarkup]:
    s_name = cfg_str("bp_season_name") or "Season 1: Bugged Out"
    lvl = bp_st["level"]
    is_prem = bp_st["premium"]
    uncl = bp_st["unclaimed"]
    p_avail = int(bp_st.get("piggy_avail", 0))
    p_rem = int(bp_st.get("piggy_rem", 0))
    prem_price = cfg_int("bp_premium_price")
    max_pages = BP_MAX_LEVEL // BP_PER_PAGE
    page = max(0, min(page, max_pages - 1))
    s_lv, e_lv = page * BP_PER_PAGE + 1, min(BP_MAX_LEVEL, (page + 1) * BP_PER_PAGE)

    c_free = set(bp_st["claimed_free"])
    c_prem = set(bp_st["claimed_prem"])
    if lvl >= BP_MAX_LEVEL:
        xp_line = f"🐷 <b>Копилка 31+:</b> <b>{p_rem:,} / {BP_PIGGY_STEP_XP:,} XP</b> | Готово: <b>{p_avail} нагр.</b>"
    else:
        xp_line = f"✨ Опыт: <b>{bp_st['xp_in_lvl']:,} / {bp_st['xp_next']:,} BP XP</b>"
    nb_tag = " | 🚀 <b>Новичок +25% BP!</b>" if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else ""

    lines = [
        f"🎟 <b>BATTLE PASS — {esc(s_name)}</b>",
        f"⭐ Уровень: <b>{lvl} / {BP_MAX_LEVEL}</b> | Статус: <b>{'👑 PREMIUM' if is_prem else '🆓 FREE'}</b>",
        f"{xp_line}{nb_tag}",
        f"💎 Gems: <b>{u['gems']:,}</b> | 🎁 К сбору: <b>{uncl} нагр.</b>" + (f" | 🐷 Копилка: <b>{p_avail}</b>" if lvl >= BP_MAX_LEVEL else ""),
        "━━━━━━━━━━━━━━━━━━",
        f"<b>Уровни {s_lv}–{e_lv}:</b>",
    ]
    for lv in range(s_lv, e_lv + 1):
        sp = BP_REWARDS[lv]
        f_ico = "✅" if lv in c_free else ("🎁" if lvl >= lv else "🔒")
        p_ico = "✅" if lv in c_prem else ("🎁" if (is_prem and lvl >= lv) else ("👑" if not is_prem else "🔒"))
        lines.append(f"• <b>L.{lv}:</b> {f_ico} {sp['free'][3]} | {p_ico} {sp['prem'][3]}")

    rows: List[List[InlineKeyboardButton]] = []
    if uncl > 0:
        rows.append([InlineKeyboardButton(text=f"🎁 Забрать все доступные ({uncl})", callback_data=f"bp:claim:{page}")])
    if p_avail > 0:
        rows.append([InlineKeyboardButton(text=f"🐷 Забрать из Копилки ({p_avail} нагр.)", callback_data=f"bp:piggy:{page}")])
    if not is_prem:
        rows.append([InlineKeyboardButton(text=f"👑 Купить Premium Pass ({prem_price:,} 💎)", callback_data=f"bp:buyprem:{page}")])

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bp:p:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"Стр. {page + 1}/{max_pages} ({s_lv}-{e_lv})", callback_data="noop"))
    if page < max_pages - 1:
        nav.append(InlineKeyboardButton(text="Вперёд ➡️", callback_data=f"bp:p:{page + 1}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton(text="📋 Все 30 ур. + Копилка", callback_data=f"bp:list:{page}"),
        InlineKeyboardButton(text="🔄 Обновить PNG", callback_data=f"bp:p:{page}"),
    ])
    return "\n".join(lines)[:1024], InlineKeyboardMarkup(inline_keyboard=rows)



async def render_battle_pass(target: Message | CallbackQuery, uid: int, page: Optional[int] = None):
    u = await db.get_user(uid)
    bp_st = await db.get_bp_state(uid)
    max_pages = BP_MAX_LEVEL // BP_PER_PAGE
    if page is None:
        # Автоматически открываем страницу с текущим уровнем игрока
        cur_p = max(0, min(max_pages - 1, max(0, bp_st["level"] - 1) // BP_PER_PAGE))
    else:
        cur_p = max(0, min(max_pages - 1, int(page)))

    png_bytes = await asyncio.to_thread(render_battle_pass_image, u, bp_st, cur_p)
    cap, kb = await _build_bp_caption_and_kb(u, bp_st, cur_p)
    photo_file = BufferedInputFile(png_bytes, filename=f"bp_s{bp_st['season']}_p{cur_p}.png")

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


@router.message(MenuBtnFilter("bp", {"🎟 Батлпасс", "🎟 Battle Pass"}))
@router.message(Command("bp", "pass"))
async def menu_bp(m: Message, state: FSMContext):
    await state.clear()
    await render_battle_pass(m, m.from_user.id, None)


@router.callback_query(F.data == "bp:home")
async def cb_bp_home(cb: CallbackQuery):
    await render_battle_pass(cb, cb.from_user.id, None)
    await cb.answer()


@router.callback_query(F.data.startswith("bp:p:"))
async def cb_bp_page(cb: CallbackQuery):
    await render_battle_pass(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("bp:claim:"))
async def cb_bp_claim(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    cnt, items = await db.claim_bp_rewards(cb.from_user.id)
    if cnt <= 0:
        await cb.answer("Сейчас нет доступных наград для сбора!", show_alert=True)
        return
    plain_items = [re.sub(r"<[^>]+>", "", x) for x in items]
    short_alert = f"🎁 Забрано ({cnt}): " + ", ".join(plain_items)
    has_big = any(("Юнит:" in x or "Титул:" in x) for x in items)
    if (not has_big) and len(short_alert) <= 190:
        await cb.answer(short_alert, show_alert=True)
    else:
        await cb.answer(f"🎁 Забрано наград: {cnt}!", show_alert=False)
        await cb.message.answer(
            f"🎟🎁 <b>НАГРАДЫ BATTLE PASS ПОЛУЧЕНЫ ({cnt} шт.):</b>\n"
            + "\n".join(f"• {x}" for x in items)
        )
    await render_battle_pass(cb, cb.from_user.id, page)


@router.callback_query(F.data.startswith("bp:buyprem:"))
async def cb_bp_buyprem(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    price = cfg_int("bp_premium_price")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=f"✅ Купить за {price:,} 💎", callback_data=f"bp:buyok:{page}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"bp:p:{page}"),
        ],
        [InlineKeyboardButton(text="🏛 Купить ваучер на Плазе", callback_data="plaza:gp")],
    ])
    await render_view(
        cb,
        f"👑 <b>ПОКУПКА PREMIUM BATTLE PASS</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Цена: <b>{price:,} 💎 Gems</b> (на весь текущий сезон)\n"
        f"Вы откроете все 30 уровней нижней ветки:\n"
        f"• 💎 <b>2 200 Gems</b> (полностью окупает пасс!) + 💰 <b>18 000 Монет</b>\n"
        f"• 🧬 <b>60 Токенов трейтов</b> + ✨ <b>1 600 Пыли</b> + 📘 <b>29 Книг XP</b>\n"
        f"• 💎 <b>13x Элит.</b> и ☣️ <b>6x Улучш.</b> паразитов\n"
        f"• 🏷 Сезонный титул «🪲 Glitch Hunter» (Lvl.15)\n"
        f"• 👑 Эксклюзивный финальный юнит (Lvl.30)!\n\n"
        f"<i>💡 Также можно купить/продать торгуемый ваучер 👑 Premium BP в Трейд Плазе!</i>",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data.startswith("bp:buyok:"))
async def cb_bp_buyok(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    ok, msg = await db.buy_bp_premium_direct(cb.from_user.id)
    await cb.answer(msg, show_alert=True)
    await render_battle_pass(cb, cb.from_user.id, page)


@router.callback_query(F.data.startswith("bp:list:"))
async def cb_bp_list(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    bp_st = await db.get_bp_state(cb.from_user.id)
    lvl = bp_st["level"]
    s_name = cfg_str("bp_season_name") or "Season 1: Bugged Out"
    f_cid, p_cid = cfg_int("bp_free_card_id"), cfg_int("bp_prem_card_id")
    f_c = await db.get_card(f_cid) if f_cid > 0 else None
    p_c = await db.get_card(p_cid) if p_cid > 0 else None
    lines = [
        f"📋 <b>ВСЕ 30 УРОВНЕЙ — {esc(s_name)}</b> (Ваш Lvl.{lvl})",
        "━━━━━━━━━━━━━━━━━━",
    ]
    for lv in range(1, BP_MAX_LEVEL + 1):
        sp = BP_REWARDS[lv]
        fl = f"🔴 {esc(f_c['name'])}" if (lv == 30 and f_c) else sp["free"][3]
        pl = f"👑 {esc(p_c['name'])}" if (lv == 30 and p_c) else sp["prem"][3]
        lines.append(f"<b>{lv:02d}.</b> 🆓 {fl}  |  👑 {pl}")
    lines.append(
        f"\n🐷 <b>Бесконечная Копилка 31+:</b> после 30 ур. каждые <b>{BP_PIGGY_STEP_XP:,} BP XP</b> дают 1 ролл (👑 Premium — сразу 2 ролла): "
        f"700💰 / 30💎 / 90✨ / 2🧬 / 3📘 или 🌟 Джекпот 120💎+5🧬!\n"
        f"<i>⚡ Всего на Lvl.30 нужно <b>{BP_TOTAL_XP:,} BP XP</b> (шкала 250 ➔ 1 700 XP/ур.).\n"
        f"BP XP даётся за Арену/HQ (+6..10), Ивент (+8..20), Босса (+4), квесты (+30/100), Баг-репорт (+45..65) и ежедневку (+25). За крейты BP XP НЕ начисляется!</i>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 К живой PNG-ленте", callback_data=f"bp:p:{page}")]])
    await render_view(cb, "\n".join(lines), kb)
    await cb.answer()


# -------------------- ⚙️ АДМИН: 🎟 УПРАВЛЕНИЕ BATTLE PASS --------------------

async def render_adm_bp(target: Message | CallbackQuery):
    s_num = cfg_int("bp_season_num")
    s_name = cfg_str("bp_season_name") or "Season 1: Bugged Out"
    p_price = cfg_int("bp_premium_price")
    fcid, pcid = cfg_int("bp_free_card_id"), cfg_int("bp_prem_card_id")
    fc = await db.get_card(fcid) if fcid > 0 else None
    pc = await db.get_card(pcid) if pcid > 0 else None
    fc_lbl = f"#{fc['id']} {esc(fc['name'])}" if fc else "автоподбор (Mythic)"
    pc_lbl = f"#{pc['id']} {esc(pc['name'])}" if pc else "автоподбор (Exclusive/Ethereal)"

    txt = (
        f"🎟 <b>АДМИН: BATTLE PASS (СЕЗОН #{s_num})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• 🏷 Название: <b>{esc(s_name)}</b>\n"
        f"• 👑 Цена Premium: <b>{p_price:,} 💎</b>\n"
        f"• 🆓 Карта Free Lvl.30: <b>{fc_lbl}</b>\n"
        f"• 👑 Карта Premium Lvl.30: <b>{pc_lbl}</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✏️ Название сезона", callback_data="abp:name"),
            InlineKeyboardButton(text=f"💎 Цена ({p_price:,}💎)", callback_data="abp:price"),
        ],
        [
            InlineKeyboardButton(text="🆓 Карта Lvl.30 (Free)", callback_data="abp:cpick:free:0"),
            InlineKeyboardButton(text="👑 Карта Lvl.30 (Prem)", callback_data="abp:cpick:prem:0"),
        ],
        [InlineKeyboardButton(text=f"🚀 Запустить новый Сезон #{s_num + 1} (сброс BP)", callback_data="abp:newseason_ask")],
        [InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")],
    ])
    await render_view(target, txt, kb)


@router.callback_query(F.data == "adm:bp")
async def cb_adm_bp(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_bp(cb)
    await cb.answer()


@router.callback_query(F.data == "abp:name")
async def cb_abp_name(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(BpAdminFSM.edit_name)
    await cb.message.answer(
        f"✏️ Введите новое название сезона Battle Pass (сейчас: <code>{esc(cfg_str('bp_season_name'))}</code>):",
        reply_markup=fsm_cancel_kb("adm:bp"),
    )
    await cb.answer()


@router.message(BpAdminFSM.edit_name)
async def fsm_abp_name(m: Message, state: FSMContext):
    await state.clear()
    raw = (m.text or "").strip()
    if raw:
        await db.set_setting("bp_season_name", raw[:40])
    await render_adm_bp(m)


@router.callback_query(F.data == "abp:price")
async def cb_abp_price(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(BpAdminFSM.edit_price)
    await cb.message.answer(
        f"💎 Введите цену 👑 Premium Pass в Gems (сейчас: <code>{cfg_str('bp_premium_price')}</code>):",
        reply_markup=fsm_cancel_kb("adm:bp"),
    )
    await cb.answer()


@router.message(BpAdminFSM.edit_price)
async def fsm_abp_price(m: Message, state: FSMContext):
    await state.clear()
    try:
        v = int((m.text or "").strip())
        if v <= 0:
            raise ValueError
    except ValueError:
        await m.answer("❌ Введите число > 0.")
        return
    await db.set_setting("bp_premium_price", str(v))
    await render_adm_bp(m)


@router.callback_query(F.data.startswith("abp:cpick:"))
async def cb_abp_cpick(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    _, _, track, p_s = cb.data.split(":")
    page = int(p_s)
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    skey = "bp_prem_card_id" if track == "prem" else "bp_free_card_id"
    cur_id = cfg_int(skey)
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="🔄 Автоподбор по редкости", callback_data=f"abp:cset:{track}:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_id else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"abp:cset:{track}:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"abp:cpick:{track}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"abp:cpick:{track}:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Battle Pass", callback_data="adm:bp")]])
    lbl = "👑 Premium Lvl.30" if track == "prem" else "🆓 Free Lvl.30"
    await render_view(cb, f"🎟 <b>ВЫБОР ФИНАЛЬНОЙ КАРТЫ ({lbl}):</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("abp:cset:"))
async def cb_abp_cset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    _, _, track, cid_s = cb.data.split(":")
    skey = "bp_prem_card_id" if track == "prem" else "bp_free_card_id"
    await db.set_setting(skey, cid_s)
    await cb.answer("✅ Финальная карта обновлена!", show_alert=True)
    await render_adm_bp(cb)


@router.callback_query(F.data == "abp:newseason_ask")
async def cb_abp_newseason_ask(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    nxt = cfg_int("bp_season_num") + 1
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Да, запустить Сезон #{nxt}!", callback_data="abp:newseason_go"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bp"),
    ]])
    await render_view(
        cb,
        f"⚠️ <b>ЗАПУСК НОВОГО СЕЗОНА BATTLE PASS (#{nxt})</b>\n"
        f"У всех игроков прогресс Battle Pass и статус Premium автоматически начнутся с Lvl.0 для нового сезона.",
        kb,
    )
    await cb.answer()


@router.callback_query(F.data == "abp:newseason_go")
async def cb_abp_newseason_go(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    nxt = cfg_int("bp_season_num") + 1
    await db.set_setting("bp_season_num", str(nxt))
    await db.log_admin(cb.from_user.id, f"Запустил новый сезон Battle Pass #{nxt}")
    await cb.answer(f"🚀 Сезон Battle Pass #{nxt} запущен!", show_alert=True)
    await render_adm_bp(cb)



# ==============================================================================
# 14.7 v4.5 ЭТАП 3: 🏪 ИВЕНТ-МАГАЗИН (BUG EVENT), 📜 БАГ-РЕПОРТ И 📺 VERSE TALK
# ==============================================================================

async def render_event_shop(target: Message | CallbackQuery, uid: int):
    tg_name = cfg_str("tg_name") or "🪲 Bug Event"
    ev_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(ev_cur_id) if ev_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🪲 Bug Bytes"
    bal = await db.get_user_currency_bal(uid, ev_cur_id)
    wk = current_weekly_key()
    bought_w = await db.get_event_shop_bought(uid, wk)
    s_key = f"season_{cfg_int('bp_season_num')}"
    bought_s = await db.get_event_shop_bought(uid, s_key)

    guar_card = await db.resolve_bug_shop_guaranteed_card()
    guar_price = max(50, cfg_int("bug_shop_card_price"))
    guar_taken = bought_s.get("unit_guar", 0) >= 1

    lines = [
        f"🏪 <b>ИВЕНТ-МАГАЗИН — {esc(tg_name)}</b>",
        f"Баланс: <b>{bal:,} {esc(cur_name)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<b>Лимитированные паки недели:</b>",
    ]
    rows: List[List[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="📦 Открыть Ивент-Крейт (без лимита)", callback_data="evcr:home")]
    ]
    for ik, (title, _, _, price, wlim) in BUG_SHOP_ITEMS.items():
        used = bought_w.get(ik, 0)
        rem = max(0, wlim - used)
        lines.append(f"• <b>{title}</b> — <b>{price:,} {esc(cur_name)}</b> ({used}/{wlim} на нед.)")
        if rem > 0:
            rows.append([InlineKeyboardButton(text=f"🛒 {title} ({price:,}) [{rem} ост.]", callback_data=f"evsh:buy:{ik}")])
        else:
            rows.append([InlineKeyboardButton(text=f"✅ {title} (раскуплено)", callback_data="noop")])

    if guar_card:
        r_ico = get_rarity(guar_card["rarity"])["emoji"]
        st_g = "✅ Уже получен в этом сезоне!" if guar_taken else f"<b>{guar_price:,} {esc(cur_name)}</b> (1 раз за сезон)"
        lines.append(
            f"\n👑 <b>ГАРАНТИРОВАННЫЙ ИВЕНТ-ЮНИТ:</b>\n"
            f"• {r_ico} <b>{esc(guar_card['name'])}</b> (❤️{guar_card['hp']} ⚔️{guar_card['atk']}) — {st_g}\n"
            f"<i>Страховка от невезения в крейтах — 100% получение юнита!</i>"
        )
        if not guar_taken:
            rows.append([InlineKeyboardButton(text=f"👑 Забрать {guar_card['name'][:26]} ({guar_price:,})", callback_data="evsh:buy:unit_guar")])

    rows.append([
        InlineKeyboardButton(text="⚔️ К ивент-боям", callback_data="tg:hub"),
        InlineKeyboardButton(text="🔄 Обновить", callback_data="evsh:home"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "evcr:home")
async def cb_evcr_home(cb: CallbackQuery):
    if cfg_str("tg_enabled") != "1":
        await cb.answer("Ивент сейчас отключён!", show_alert=True)
        return
    await render_event_crate_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "evsh:home")
async def cb_evsh_home(cb: CallbackQuery):
    if cfg_str("tg_enabled") != "1":
        await cb.answer("Ивент сейчас отключён!", show_alert=True)
        return
    await render_event_shop(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("evsh:buy:"))
async def cb_evsh_buy(cb: CallbackQuery):
    if cfg_str("tg_enabled") != "1":
        await cb.answer("Ивент сейчас отключён!", show_alert=True)
        return
    _, msg = await db.buy_event_shop_item(cb.from_user.id, cb.data.split(":")[2])
    await cb.answer(msg, show_alert=True)
    await render_event_shop(cb, cb.from_user.id)


@router.callback_query(F.data == "evsh:bclaim")
async def cb_evsh_bclaim(cb: CallbackQuery):
    _, msg = await db.claim_bug_daily_contract(cb.from_user.id)
    await cb.answer(msg, show_alert=True)
    await render_tg_battle_hub(cb, cb.from_user.id)


async def render_bug_daily_view(target: Message | CallbackQuery, uid: int):
    """Отдельный экран ежедневного контракта «📜 Баг-репорт» и сводки Багов боя."""
    tg_name = cfg_str("tg_name") or "🪲 Bug Event"
    ev_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(ev_cur_id) if ev_cur_id else None
    cur_name = cur_obj["name"] if cur_obj else "🪲 Bug Bytes"
    bq = await db.get_bug_daily_state(uid)
    bq_bar = make_bar(bq["progress"], bq["target"], 10)
    bq_st = "✅ Сдан!" if bq["claimed"] else ("🎁 ГОТОВ К СБОРУ!" if bq["progress"] >= bq["target"] else f"{bq['progress']}/{bq['target']}")
    bug_ch = cfg_float("bug_chance_pct")

    lines = [
        f"📜 <b>БАГ-РЕПОРТ ДНЯ — {esc(tg_name)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🎯 Контракт: <b>{bq['title']}</b>",
        f"📊 Прогресс: {bq_bar} <b>{bq_st}</b>",
        f"🎁 Награда: <b>+{bq['rew_ev']} {esc(cur_name)}</b> и <b>+{bq['rew_bp']} 🎟 BP XP</b>",
        "",
        f"🎲 <b>Случайные «Баги боя» (шанс {fmt_pct(bug_ch)}%):</b>",
    ]
    for _, (b_ttl, b_desc) in BUG_BATTLE_ANOMALIES.items():
        lines.append(f"• <b>{b_ttl}:</b> <i>{b_desc}</i>")

    rows: List[List[InlineKeyboardButton]] = []
    if not bq["claimed"] and bq["progress"] >= bq["target"]:
        rows.append([InlineKeyboardButton(text=f"🎁 Сдать Баг-репорт (+{bq['rew_ev']} | +{bq['rew_bp']} BP)", callback_data="evsh:bclaim_v")])
    rows.append([
        InlineKeyboardButton(text="⚔️ В бой (ивент)", callback_data="tg:hub"),
        InlineKeyboardButton(text="🔄 Обновить", callback_data="evsh:bview"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(MenuBtnFilter("ev_shop", {"🏪 Ивент-Магазин", "🏪 Магазин"}))
async def menu_event_shop(m: Message, state: FSMContext):
    await state.clear()
    if cfg_str("tg_enabled") != "1":
        await m.answer("❌ Ивент сейчас отключён!")
        return
    await render_event_shop(m, m.from_user.id)


@router.message(MenuBtnFilter("ev_report", {"📜 Баг-репорт", "📜 Контракт"}))
async def menu_event_report(m: Message, state: FSMContext):
    await state.clear()
    if cfg_str("tg_enabled") != "1":
        await m.answer("❌ Ивент сейчас отключён!")
        return
    await render_bug_daily_view(m, m.from_user.id)


@router.callback_query(F.data == "evsh:bview")
async def cb_evsh_bview(cb: CallbackQuery):
    if cfg_str("tg_enabled") != "1":
        await cb.answer("Ивент сейчас отключён!", show_alert=True)
        return
    await render_bug_daily_view(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "evsh:bclaim_v")
async def cb_evsh_bclaim_v(cb: CallbackQuery):
    _, msg = await db.claim_bug_daily_contract(cb.from_user.id)
    await cb.answer(msg, show_alert=True)
    await render_bug_daily_view(cb, cb.from_user.id)


# -------------------- ⚙️ АДМИН: BUG EVENT НАСТРОЙКИ И ПРЕСЕТ --------------------

@router.callback_query(F.data == "atg:bugpreset")
async def cb_atg_bugpreset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await db.set_setting("tg_enabled", "1")
    await db.set_setting("tg_name", "🪲 Bug Event")
    await db.set_setting("bug_chance_pct", "30")

    # Ищем или создаём валюту 🪲 Bug Bytes
    curs = await db.list_currencies()
    bug_cur = next((c for c in curs if "bug" in c["name"].lower() or "glitch" in c["name"].lower()), None)
    if bug_cur:
        cur_id = bug_cur["id"]
    else:
        cur_id = await db.create_currency("🪲 Bug Bytes")
    await db.set_setting("tg_currency_id", str(cur_id))

    # Обновляем кнопку меню на 🪲 Ивент
    btns = get_brand_buttons()
    btns["event"] = "🪲 Ивент"
    await db.set_setting("brand_buttons_json", json.dumps(btns, ensure_ascii=False))

    await db.log_admin(cb.from_user.id, "Активировал пресет 🪲 Bug Event")
    await cb.answer("🪲 Пресет Bug Event активирован! Валюта: 🪲 Bug Bytes, кнопка: 🪲 Ивент.", show_alert=True)
    await render_adm_tg_home(cb)


@router.callback_query(F.data.in_({"atg:bugch", "atg:shopp"}))
async def cb_atg_bug_num(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    key = "bug_chance_pct" if cb.data == "atg:bugch" else "bug_shop_card_price"
    await state.set_state(BugEventAdminFSM.edit_val)
    await state.update_data(key=key)
    prompt = (
        f"🎲 Введите шанс «Бага боя» в % (0..100, сейчас: <code>{cfg_str(key)}%</code>):"
        if key == "bug_chance_pct"
        else f"👑 Введите цену гарантированного юнита в Ивент-Магазине (сейчас: <code>{cfg_str(key)}</code>):"
    )
    await cb.message.answer(prompt, reply_markup=fsm_cancel_kb("adm:tg"))
    await cb.answer()


@router.message(BugEventAdminFSM.edit_val)
async def fsm_atg_bug_num(m: Message, state: FSMContext):
    key = (await state.get_data()).get("key", "bug_chance_pct")
    await state.clear()
    try:
        if key == "bug_chance_pct":
            v = parse_float(m.text)
            if not (0.0 <= v <= 100.0):
                raise ValueError
            await db.set_setting(key, str(v))
        else:
            v = int((m.text or "").strip())
            if v < 10:
                raise ValueError
            await db.set_setting(key, str(v))
    except ValueError:
        await m.answer("❌ Неверное число.")
        return
    await render_adm_tg_home(m)


@router.callback_query(F.data.startswith("atg:shopc:"))
async def cb_atg_shopc(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    page = int(cb.data.split(":")[2])
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    cur_id = cfg_int("bug_shop_card_id")
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="🔄 Автоподбор (редчайший из крейта)", callback_data="atg:shopcs:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_id else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"atg:shopcs:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"atg:shopc:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"atg:shopc:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Ивенту", callback_data="adm:tg")]])
    await render_view(cb, "👑 <b>ГАРАНТИРОВАННЫЙ ЮНИТ ИВЕНТ-МАГАЗИНА:</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("atg:shopcs:"))
async def cb_atg_shopcs(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await db.set_setting("bug_shop_card_id", cb.data.split(":")[2])
    await cb.answer("✅ Гарантированный юнит обновлён!", show_alert=True)
    await render_adm_tg_home(cb)


# -------------------- 📺 VERSE TALK (КАРТОЧКА ВЫПУСКА И АДМИН-АНОНС) --------------------

def _build_vt_card() -> Tuple[str, InlineKeyboardMarkup]:
    title = cfg_str("vt_title").strip() or "Verse Talk"
    url = cfg_str("vt_url").strip()
    desc = cfg_str("vt_desc").strip() or "Свежие новости, тизеры и секретные промокоды обновления!"
    url_line = f"\n🔗 Ссылка: {esc(url)}" if (url and not is_valid_http_url(url)) else ""
    txt = (
        f"📺 <b>{esc(title)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{esc(desc)}{url_line}\n\n"
        f"🎟 <i>Нашли секретный промокод в выпуске? Активируйте его кнопкой ниже!</i>"
    )
    rows: List[List[InlineKeyboardButton]] = []
    if is_valid_http_url(url):
        rows.append([InlineKeyboardButton(text="▶️ Смотреть выпуск Verse Talk!", url=url)])
    rows.append([
        InlineKeyboardButton(text="🎟 Ввести промокод", callback_data="promo:ask"),
        InlineKeyboardButton(text="📰 Апдейт-логи", callback_data="ulog:0"),
    ])
    return txt, InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "vt:view")
async def cb_vt_view(cb: CallbackQuery):
    if not cfg_str("vt_title").strip():
        await cb.answer("Выпусков Verse Talk пока нет!", show_alert=True)
        return
    txt, kb = _build_vt_card()
    await render_view(cb, txt, kb)
    await cb.answer()


async def render_adm_vt(target: Message | CallbackQuery):
    title = cfg_str("vt_title").strip()
    url = cfg_str("vt_url").strip()
    desc = cfg_str("vt_desc").strip()
    st_s = "🟢 Показывается в /start и /updatelog" if title else "⚪️ Скрыт (задайте название выпуска)"
    txt = (
        f"📺 <b>АДМИН: АНОНС VERSE TALK</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• Статус: <b>{st_s}</b>\n"
        f"• 🏷 Название: <b>{esc(title or '—')}</b>\n"
        f"• 🔗 Ссылка: <code>{esc(url or '—')}</code>\n"
        f"• 📝 Описание: <i>{esc(desc[:140] or '—')}</i>"
    )
    rows = [
        [
            InlineKeyboardButton(text="🏷 Название выпуска", callback_data="avt:f:vt_title"),
            InlineKeyboardButton(text="🔗 Ссылка (URL)", callback_data="avt:f:vt_url"),
        ],
        [
            InlineKeyboardButton(text="📝 Описание", callback_data="avt:f:vt_desc"),
            InlineKeyboardButton(text="👁 Предпросмотр", callback_data="vt:view"),
        ],
    ]
    if title:
        rows.append([InlineKeyboardButton(text="📢 Разослать анонс Verse Talk всем!", callback_data="avt:send_ask")])
        rows.append([InlineKeyboardButton(text="🗑 Скрыть текущий выпуск", callback_data="avt:clear")])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:vt")
async def cb_adm_vt(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_vt(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("avt:f:"))
async def cb_avt_f(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    fld = cb.data.split(":")[2]
    await state.set_state(VerseTalkAdminFSM.edit_field)
    await state.update_data(fld=fld)
    hints = {
        "vt_title": "🏷 Введите название выпуска (напр. <code>Verse Talk #1 — v4.5!</code>):",
        "vt_url":   "🔗 Введите полную ссылку на видео/пост (напр. <code>https://t.me/ggtdcardsnews/123</code>):",
        "vt_desc":  "📝 Введите короткое описание/тизер выпуска (до 400 симв.):",
    }
    await cb.message.answer(hints.get(fld, "Введите значение:"), reply_markup=fsm_cancel_kb("adm:vt"))
    await cb.answer()


@router.message(VerseTalkAdminFSM.edit_field)
async def fsm_avt_f(m: Message, state: FSMContext):
    fld = (await state.get_data()).get("fld", "vt_title")
    await state.clear()
    raw = (m.text or "").strip()
    if raw:
        lim = 60 if fld == "vt_title" else (240 if fld == "vt_url" else 400)
        await db.set_setting(fld, raw[:lim])
    await render_adm_vt(m)


@router.callback_query(F.data == "avt:clear")
async def cb_avt_clear(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    await db.set_setting("vt_title", "")
    await db.set_setting("vt_url", "")
    await db.set_setting("vt_desc", "")
    await cb.answer("🗑 Выпуск Verse Talk скрыт.", show_alert=True)
    await render_adm_vt(cb)


@router.callback_query(F.data == "avt:send_ask")
async def cb_avt_send_ask(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "broadcast"):
        await cb.answer("Нужны права на рассылку (broadcast)!", show_alert=True)
        return
    uids = await db.get_active_uids()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"📢 Да, отправить ({len(uids)} игр.)", callback_data="avt:send_go"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="adm:vt"),
    ]])
    await render_view(cb, f"📺 Разослать анонс <b>{esc(cfg_str('vt_title'))}</b> всем активным игрокам ({len(uids)} чел.)?", kb)
    await cb.answer()


@router.callback_query(F.data == "avt:send_go")
async def cb_avt_send_go(cb: CallbackQuery, bot: Bot):
    if not await db.has_perm(cb.from_user.id, "broadcast"):
        return
    txt, kb = _build_vt_card()
    ann = "🚨📺 <b>ВЫШЕЛ НОВЫЙ ВЫПУСК VERSE TALK!</b>\n\n" + txt
    uids = await db.get_active_uids()
    await cb.answer(f"📢 Рассылка запущена ({len(uids)} игр.)...", show_alert=True)
    await db.log_admin(cb.from_user.id, f"Разослал анонс Verse Talk: {cfg_str('vt_title')}")
    ok = 0
    for uid in uids:
        try:
            await bot.send_message(uid, ann, reply_markup=kb)
            ok += 1
            await asyncio.sleep(0.03)
        except Exception:
            pass
    try:
        await cb.message.answer(f"✅ Анонс Verse Talk доставлен: <b>{ok}/{len(uids)}</b> игрокам!")
    except Exception:
        pass



# ==============================================================================
# 14.9 v4.6: 🗂 ПРЕСЕТЫ КОЛОД, 🔒 ЗАМОК, 📜 ИСТОРИЯ ПЛАЗЫ, 🐷 КОПИЛКА БП, 📊 /stats
# ==============================================================================

async def render_deck_presets(target: Message | CallbackQuery, uid: int):
    presets = await db.list_deck_presets(uid)
    inv_map = {int(c["inv_id"]): c for c in await db.get_inventory(uid)}
    lines = [
        f"🗂 <b>ПРЕСЕТЫ КОЛОД ({len(presets)}/{MAX_DECK_PRESETS})</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>Сохраняйте сборки под Арену, Мирового Босса и 💀 Insane Event и переключайте в 1 клик!</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for slot in range(1, MAX_DECK_PRESETS + 1):
        pr = presets.get(slot)
        if pr and pr["inv_ids"]:
            names = [esc(inv_map[i]["name"][:14]) if i in inv_map else "<i>(недоступна)</i>" for i in pr["inv_ids"][:4]]
            lines.append(f"<b>{slot}. {esc(pr['name'])}</b> ({len(pr['inv_ids'])} карт)\n   └ {', '.join(names)}")
            rows.append([
                InlineKeyboardButton(text=f"▶️ {slot}. {pr['name'][:13]}", callback_data=f"dpr:load:{slot}"),
                InlineKeyboardButton(text="💾", callback_data=f"dpr:save:{slot}"),
                InlineKeyboardButton(text="✏️", callback_data=f"dpr:ren:{slot}"),
                InlineKeyboardButton(text="🗑", callback_data=f"dpr:del:{slot}"),
            ])
        else:
            lines.append(f"<b>{slot}.</b> ⬜ <i>[Пустой слот]</i>")
            rows.append([
                InlineKeyboardButton(text=f"💾 Сохранить текущую в Слот #{slot}", callback_data=f"dpr:save:{slot}"),
            ])
    rows.append([InlineKeyboardButton(text="🔙 К колоде", callback_data="eq:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "dpr:home")
async def cb_dpr_home(cb: CallbackQuery):
    await render_deck_presets(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("dpr:save:"))
async def cb_dpr_save(cb: CallbackQuery):
    slot = int(cb.data.split(":")[2])
    ok, msg = await db.save_deck_preset(cb.from_user.id, slot)
    await cb.answer(msg, show_alert=not ok)
    await render_deck_presets(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("dpr:load:"))
async def cb_dpr_load(cb: CallbackQuery):
    slot = int(cb.data.split(":")[2])
    ok, msg = await db.load_deck_preset(cb.from_user.id, slot)
    await cb.answer(msg, show_alert=True)
    if ok:
        await render_deck(cb, cb.from_user.id)
    else:
        await render_deck_presets(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("dpr:del:"))
async def cb_dpr_del(cb: CallbackQuery):
    slot = int(cb.data.split(":")[2])
    await db.delete_deck_preset(cb.from_user.id, slot)
    await cb.answer(f"🗑 Слот #{slot} очищен!")
    await render_deck_presets(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("dpr:ren:"))
async def cb_dpr_ren(cb: CallbackQuery, state: FSMContext):
    slot = int(cb.data.split(":")[2])
    await state.set_state(PlayerFSM.preset_name)
    await state.update_data(slot=slot)
    await cb.message.answer(f"✏️ Введите название для пресета #{slot} (до 24 симв., напр. <code>👹 На Босса</code>):", reply_markup=fsm_cancel_kb("dpr:home"))
    await cb.answer()


@router.message(PlayerFSM.preset_name)
async def fsm_dpr_ren(m: Message, state: FSMContext):
    slot = int((await state.get_data()).get("slot", 1))
    await state.clear()
    nm = (m.text or "").strip()
    if nm:
        await db.rename_deck_preset(m.from_user.id, slot, nm)
    await render_deck_presets(m, m.from_user.id)


@router.callback_query(F.data.startswith("c:lck:"))
async def cb_c_lock(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    ok, state_val = await db.toggle_inv_lock(cb.from_user.id, int(iid_s))
    if not ok:
        await cb.answer("Карта не найдена.", show_alert=True)
        return
    await cb.answer("🔒 Замок ВКЛЮЧЁН — карта защищена от продажи, пыли, Плазы и трейда!" if state_val else "🔓 Замок снят.", show_alert=False)
    await render_card_view(cb, cb.from_user.id, int(iid_s), flt, int(p_s))


@router.callback_query(F.data == "plaza:hist")
async def cb_plaza_hist(cb: CallbackQuery):
    rows_h = await db.list_plaza_history(20)
    lines = ["📜 <b>ИСТОРИЯ ТРЕЙД ПЛАЗЫ (Последние 20 сделок)</b>", "━━━━━━━━━━━━━━━━━━"]
    if not rows_h:
        lines.append("<i>Сделок пока не было.</i>")
    else:
        for h in rows_h:
            dt = datetime.fromtimestamp(h["created_at"]).strftime("%d.%m %H:%M") if h.get("created_at") else "—"
            ico = "🤝" if h["deal_type"] == "trade" else "🏪"
            lines.append(f"• [{dt}] {ico} {h['summary']}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="plaza:hist"), InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")]
    ])
    await render_view(cb, "\n".join(lines), kb)
    await cb.answer()


@router.callback_query(F.data.startswith("bp:piggy:"))
async def cb_bp_piggy(cb: CallbackQuery):
    page = int(cb.data.split(":")[2])
    cnt, items = await db.claim_bp_piggy(cb.from_user.id)
    if cnt <= 0:
        await cb.answer("🐷 Копилка пока пуста! Набирайте по 1 500 BP XP после 30-го уровня.", show_alert=True)
        return
    plain = [re.sub(r"<[^>]+>", "", x) for x in items]
    short_s = f"🐷 Забрано ({cnt}x): " + ", ".join(plain)
    if len(short_s) <= 190:
        await cb.answer(short_s, show_alert=True)
    else:
        await cb.answer(f"🐷 Забрано наград из Копилки: {cnt}!", show_alert=False)
        await cb.message.answer(f"🐷🎁 <b>КОПИЛКА BATTLE PASS ({cnt} наград):</b>\n" + "\n".join(f"• {x}" for x in items))
    await render_battle_pass(cb, cb.from_user.id, page)


@router.callback_query(F.data.startswith("ac:hidx:"))
async def cb_ac_hidx(cb: CallbackQuery):
    _, _, cid_s, p_s = cb.data.split(":")
    cid = int(cid_s)
    card = await db.get_card(cid)
    if card:
        nxt = 0 if int(card.get("hide_from_index") or 0) else 1
        await db.update_card(cid, hide_from_index=nxt)
    await render_adm_card_editor(cb, cid, int(p_s))
    await cb.answer("✅ Видимость в Индексе обновлена!")


@router.message(Command("stats"))
async def cmd_bot_stats(m: Message, state: FSMContext):
    await state.clear()
    st = await db.get_stats()
    playing = get_playing_count()
    visits = cfg_int("bot_visits")
    brand = cfg_str("brand_name") or "Skibidi Verse"
    await m.answer(
        f"📊 <b>СТАТИСТИКА — {esc(brand)} (v4.6)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🟢 <b>Playing (10 мин):</b> <b>{playing:,}</b>\n"
        f"👁 <b>Visits (/start):</b> <b>{visits:,}</b>\n"
        f"👥 <b>Всего игроков:</b> <b>{st['users']:,}</b>\n"
        f"🏰 <b>Кланов:</b> <b>{st['clans']:,}</b> | 🃏 <b>Карт:</b> <b>{st['cards']:,}</b>\n"
        f"🏛 <b>Активных стендов Плазы:</b> <b>{st['booths']:,}</b>"
    )


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer()

# ==============================================================================
# 14.8 v4.5 ЭТАП 4: 💬 МУЛЬТИПЛЕЕР В ГРУППОВЫХ ЧАТАХ (/duel, ДРОПЫ, /chatboss)
# ==============================================================================

async def _get_cached_chat_member_count(bot: Bot, chat_id: int) -> int:
    cache = get_ctx().chat_member_count_cache
    now_m = time.monotonic()
    hit = cache.get(chat_id)
    if hit and (now_m - hit[1]) < 600.0:
        return hit[0]
    try:
        cnt = int(await bot.get_chat_member_count(chat_id))
    except Exception:
        cnt = 0
    cache[chat_id] = (cnt, now_m)
    return cnt


def _build_fair_unit(item: Dict[str, Any]) -> Dict[str, Any]:
    """Собирает карту для ⚖️ Fair Mode (уровень 1, без Shiny/Infected/Сигны/Трейта/Клана/Дерева)."""
    clean = dict(item)
    clean.update({
        "level": 1, "xp": 0, "is_shiny": 0, "is_infected": 0,
        "sign_type": "none", "signed_by": "", "trait": "",
    })
    return build_player_unit(clean, hp_mult=1.0, clan_stat_mult=1.0)


def _render_duel_invite_text_kb(did: str, d: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    stake_amt = int(d["stake_amt"])
    stake_cur = d["stake_cur"]
    stake_s = f"<b>{stake_amt:,} {'💎' if stake_cur == 'gems' else '💰'}</b>" if stake_amt > 0 else "<i>Без ставки</i>"
    txt = (
        f"⚔️ <b>ВЫЗОВ НА ЧАТ-ДУЭЛЬ #{did}!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔵 Вызывающий: <b>{esc(d['n1'])}</b>\n"
        f"🔴 Соперник: <b>{esc(d['n2'])}</b>\n"
        f"💰 Ставка: {stake_s}\n\n"
        f"• <b>⚔️ Обычная</b> — ваши колоды со всеми прокачками, трейтами и бонусами.\n"
        f"• <b>⚖️ Fair Mode</b> — все карты временно <b>Lvl.1</b> без Дерева, Клана и Трейтов!\n\n"
        f"👇 <b>{esc(d['n2'])}</b>, примите вызов!"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚔️ Обычная дуэль", callback_data=f"cdl:go:{did}:normal"),
            InlineKeyboardButton(text="⚖️ Fair Mode (Lvl.1)", callback_data=f"cdl:go:{did}:fair"),
        ],
        [
            InlineKeyboardButton(text="0💰", callback_data=f"cdl:st:{did}:coins:0"),
            InlineKeyboardButton(text="250💰", callback_data=f"cdl:st:{did}:coins:250"),
            InlineKeyboardButton(text="500💰", callback_data=f"cdl:st:{did}:coins:500"),
            InlineKeyboardButton(text="10💎", callback_data=f"cdl:st:{did}:gems:10"),
            InlineKeyboardButton(text="15💎", callback_data=f"cdl:st:{did}:gems:15"),
        ],
        [InlineKeyboardButton(text="❌ Отклонить / Отменить", callback_data=f"cdl:can:{did}")],
    ])
    return txt, kb


@router.message(Command("duel"))
async def cmd_chat_duel(m: Message, state: FSMContext):
    await state.clear()
    if cfg_str("chat_mp_enabled") != "1":
        await m.reply("🔒 Чат-мультиплеер временно отключён.")
        return
    if m.chat.type not in ("group", "supergroup"):
        await m.answer(
            "⚔️ <b>ЧАТ-ДУЭЛИ (/duel)</b>\n"
            "Добавьте бота в групповой чат с друзьями и отправьте <code>/duel</code> <b>ответом на сообщение соперника</b>!\n"
            "<i>Можно сразу указать ставку: <code>/duel 250</code> (монеты) или <code>/duel 10g</code> (гемы).</i>"
        )
        return

    uid = m.from_user.id
    await db.register_chat_player(m.chat.id, uid)
    rep = m.reply_to_message
    if not rep or not rep.from_user or rep.from_user.is_bot:
        await m.reply("⚔️ Отправьте <code>/duel</code> <b>ответом на сообщение игрока</b>, которого хотите вызвать на дуэль!")
        return

    opp = rep.from_user
    if opp.id == uid:
        await m.reply("❌ Нельзя вызвать на дуэль самого себя!")
        return

    await db.ensure_user(opp.id, opp.username, opp.full_name)
    await db.register_chat_player(m.chat.id, opp.id)

    deck1 = await db.get_inventory(uid, only_equipped=True)
    if not deck1:
        await m.reply("❌ Сначала соберите боевую колоду в личных сообщениях бота!")
        return
    deck2 = await db.get_inventory(opp.id, only_equipped=True)
    if not deck2:
        await m.reply(f"❌ У игрока <b>{esc(opp.full_name)}</b> ещё не собрана колода в ЛС бота!")
        return

    # Парсинг опциональной ставки: /duel 250 или /duel 10g
    stake_cur, stake_amt = "coins", 0
    parts = (m.text or "").split()
    if len(parts) > 1:
        raw_s = parts[1].strip().lower()
        try:
            if raw_s.endswith(("g", "г", "💎")):
                stake_cur = "gems"
                stake_amt = max(0, min(CHAT_DUEL_MAX_GEMS_STAKE, int(re.sub(r"[^0-9]", "", raw_s) or "0")))
            else:
                stake_cur = "coins"
                stake_amt = max(0, min(CHAT_DUEL_MAX_COINS_STAKE, int(re.sub(r"[^0-9]", "", raw_s) or "0")))
        except ValueError:
            stake_amt = 0

    ctx = get_ctx()
    # Чистим просроченные дуэли старше 3 минут
    now = time.time()
    for k, dv in list(ctx.chat_duels.items()):
        if (now - dv["ts"]) > 180.0:
            ctx.chat_duels.pop(k, None)

    did = uuid.uuid4().hex[:7]
    d_obj = {
        "chat_id": m.chat.id, "u1": uid, "u2": opp.id,
        "n1": m.from_user.full_name or "Игрок 1", "n2": opp.full_name or "Игрок 2",
        "stake_cur": stake_cur, "stake_amt": stake_amt,
        "ts": now, "running": False,
    }
    ctx.chat_duels[did] = d_obj
    txt, kb = _render_duel_invite_text_kb(did, d_obj)
    await m.reply(txt, reply_markup=kb)


@router.callback_query(F.data.startswith("cdl:st:"))
async def cb_chat_duel_stake(cb: CallbackQuery):
    _, _, did, cur, amt_s = cb.data.split(":")
    d = get_ctx().chat_duels.get(did)
    if not d or d["running"]:
        await cb.answer("Вызов устарел или бой уже идёт.", show_alert=False)
        return
    if cb.from_user.id != d["u1"]:
        await cb.answer("Менять ставку может только автор вызова!", show_alert=True)
        return
    amt = int(amt_s)
    if cur == "gems":
        amt = max(0, min(CHAT_DUEL_MAX_GEMS_STAKE, amt))
    else:
        cur = "coins"
        amt = max(0, min(CHAT_DUEL_MAX_COINS_STAKE, amt))
    d["stake_cur"] = cur
    d["stake_amt"] = amt
    txt, kb = _render_duel_invite_text_kb(did, d)
    await render_view(cb, txt, kb)
    await cb.answer(f"Ставка: {amt} {'💎' if cur == 'gems' else '💰'}" if amt > 0 else "Без ставки")


@router.callback_query(F.data.startswith("cdl:can:"))
async def cb_chat_duel_cancel(cb: CallbackQuery):
    did = cb.data.split(":")[2]
    duels = get_ctx().chat_duels
    d = duels.get(did)
    if not d:
        await cb.answer("Вызов уже закрыт.")
        return
    if cb.from_user.id not in (d["u1"], d["u2"]):
        await cb.answer("Эта дуэль не для вас!", show_alert=True)
        return
    duels.pop(did, None)
    who = d["n1"] if cb.from_user.id == d["u1"] else d["n2"]
    await render_view(cb, f"❌ Дуэль <b>#{did}</b> ({esc(d['n1'])} vs {esc(d['n2'])}) отменена игроком <b>{esc(who)}</b>.")
    await cb.answer("Отменено.")


@router.callback_query(F.data.startswith("cdl:go:"))
async def cb_chat_duel_go(cb: CallbackQuery):
    _, _, did, mode = cb.data.split(":")
    duels = get_ctx().chat_duels
    d = duels.get(did)
    if not d or d["running"]:
        await cb.answer("Вызов уже недействителен.", show_alert=True)
        return
    if cb.from_user.id != d["u2"]:
        await cb.answer(f"Принять вызов может только {d['n2']}!", show_alert=True)
        return

    u1_id, u2_id = d["u1"], d["u2"]
    stake_cur, stake_amt = d["stake_cur"], int(d["stake_amt"])
    u1 = await db.get_user(u1_id)
    u2 = await db.get_user(u2_id)
    deck1 = await db.get_inventory(u1_id, only_equipped=True)
    deck2 = await db.get_inventory(u2_id, only_equipped=True)
    if not u1 or not u2 or not deck1 or not deck2:
        duels.pop(did, None)
        await cb.answer("У одного из игроков пустая колода!", show_alert=True)
        return

    # Анти-абуз проверки для дуэли со ставкой
    if stake_amt > 0:
        col = "gems" if stake_cur == "gems" else "coins"
        ico = "💎" if col == "gems" else "💰"
        if int(u1[col]) < stake_amt or int(u2[col]) < stake_amt:
            await cb.answer(f"У одного из игроков не хватает {stake_amt:,} {ico} для ставки!", show_alert=True)
            return
        if await db.get_chat_daily_count(u1_id, "duel_stake") >= CHAT_DUEL_MAX_STAKED_PER_DAY:
            await cb.answer(f"У {d['n1']} исчерпан лимит ставок на сегодня ({CHAT_DUEL_MAX_STAKED_PER_DAY}/день)!", show_alert=True)
            return
        if await db.get_chat_daily_count(u2_id, "duel_stake") >= CHAT_DUEL_MAX_STAKED_PER_DAY:
            await cb.answer(f"Вы уже сыграли максимум дуэлей со ставкой сегодня ({CHAT_DUEL_MAX_STAKED_PER_DAY}/день)!", show_alert=True)
            return
        if await db.has_staked_duel_pair_today(u1_id, u2_id):
            await cb.answer("Вы уже играли на ставку с этим соперником сегодня (защита от перелива)! Сыграйте без ставки.", show_alert=True)
            return

    d["running"] = True
    duels.pop(did, None)
    await cb.answer("⚔️ Дуэль началась!")

    is_fair = mode == "fair"
    mode_lbl = "⚖️ Fair Mode (Lvl.1)" if is_fair else "⚔️ Обычная дуэль"
    if is_fair:
        t1 = [_build_fair_unit(c) for c in deck1]
        t2 = [_build_fair_unit(c) for c in deck2]
        s1_act, s2_act = 1, 1
    else:
        tb1, tb2 = get_user_tree_bonuses(u1), get_user_tree_bonuses(u2)
        cb1 = calc_clan_bonuses(await db.get_user_clan(u1_id))
        cb2 = calc_clan_bonuses(await db.get_user_clan(u2_id))
        t1 = [build_player_unit(c, 1.0, clan_stat_mult=cb1["combat_stat_mult"] * tb1["squad_power"]) for c in deck1]
        t2 = [build_player_unit(c, 1.0, clan_stat_mult=cb2["combat_stat_mult"] * tb2["squad_power"]) for c in deck2]
        s1_act, s2_act = tb1["slot1_actions"], tb2["slot1_actions"]

    logs: List[str] = []
    apply_boosters_team(t1, d["n1"], logs)
    apply_boosters_team(t2, d["n2"], logs)

    # Компактное промежуточное сообщение (1 апдейт, чтобы не засорять чат)
    try:
        await cb.message.edit_text(
            f"⚔️ <b>ДУЭЛЬ #{did} ({mode_lbl}) — ИДЁТ БОЙ...</b>\n"
            f"🔵 <b>{esc(d['n1'])}</b> ({len(t1)} юн.)  VS  🔴 <b>{esc(d['n2'])}</b> ({len(t2)} юн.)"
        )
    except Exception:
        pass

    await asyncio.sleep(1.1)

    dummy_dmg: Dict[int, float] = {}
    dummy_drops: List[Dict[str, Any]] = []
    first_is_p1 = random.random() < 0.5
    winner, rounds_played = 0, 0

    for rnd in range(1, 36):
        rounds_played = rnd
        if first_is_p1:
            perform_combat_turn(t1, t2, True, logs, dummy_dmg, dummy_drops, 0.0, 1.0, 0.0, False, s1_act, 0.0)
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t2, t1, True, logs, dummy_dmg, dummy_drops, 0.0, 1.0, 0.0, False, s2_act, 0.0)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
        else:
            perform_combat_turn(t2, t1, True, logs, dummy_dmg, dummy_drops, 0.0, 1.0, 0.0, False, s2_act, 0.0)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
            perform_combat_turn(t1, t2, True, logs, dummy_dmg, dummy_drops, 0.0, 1.0, 0.0, False, s1_act, 0.0)
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break

    if winner == 0:
        r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
        r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
        winner = 1 if r1 >= r2 else 2

    win_id, lose_id = (u1_id, u2_id) if winner == 1 else (u2_id, u1_id)
    win_name, lose_name = (d["n1"], d["n2"]) if winner == 1 else (d["n2"], d["n1"])
    alive1 = sum(1 for x in t1 if x["hp"] > 0)
    alive2 = sum(1 for x in t2 if x["hp"] > 0)

    stake_line = ""
    if stake_amt > 0:
        ok_st, st_msg = await db.transfer_duel_stake(win_id, lose_id, stake_cur, stake_amt)
        if ok_st:
            await db.inc_chat_daily_count(u1_id, "duel_stake", 1)
            await db.inc_chat_daily_count(u2_id, "duel_stake", 1)
            await db.mark_staked_duel_pair_today(u1_id, u2_id)
        stake_line = f"\n{st_msg}"

    bp_note = ""
    if await db.get_chat_daily_count(win_id, "duel_bp") < CHAT_DUEL_MAX_BP_REWARDS_PER_DAY:
        bp_g, _, _ = await db.add_bp_xp(win_id, 5)
        await db.inc_chat_daily_count(win_id, "duel_bp", 1)
        bp_note = f"\n🎟 Победитель получил <b>+{bp_g} BP XP</b>!"

    last_evs = "\n".join(f"• {l}" for l in logs[-4:]) if logs else "• <i>Молниеносная схватка!</i>"
    fin_txt = (
        f"🏆 <b>ПОБЕДА В ДУЭЛИ #{did}: {esc(win_name)}!</b>\n"
        f"Режим: <b>{mode_lbl}</b> | Раундов: <b>{rounds_played}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔵 {esc(d['n1'])}: выжило <b>{alive1}/{len(t1)}</b>\n"
        f"🔴 {esc(d['n2'])}: выжило <b>{alive2}/{len(t2)}</b>"
        f"{stake_line}{bp_note}\n\n"
        f"⚡ <b>Финальные удары:</b>\n{last_evs}"
    )
    try:
        await cb.message.edit_text(fin_txt[:4096])
    except Exception:
        await cb.message.answer(fin_txt[:4096])


# -------------------- 🐞 ВНЕЗАПНЫЙ «GLITCH-ДРОП» В ЧАТЕ --------------------

async def _try_spawn_chat_drop(m: Message, bot: Bot) -> None:
    if cfg_str("chat_mp_enabled") != "1":
        return
    chat_id = m.chat.id
    ctx = get_ctx()
    now = int(time.time())

    # Уже есть активный дроп в этом чате?
    cur_drop = ctx.chat_drops.get(chat_id)
    if cur_drop:
        if now < cur_drop["expires_at"]:
            return
        ctx.chat_drops.pop(chat_id, None)

    st = ctx.chat_msg_counters.get(chat_id)
    if st is None:
        st = {"cnt": 0, "target": random.randint(40, 60)}
        ctx.chat_msg_counters[chat_id] = st
    st["cnt"] += 1
    if st["cnt"] < st["target"]:
        return

    # Анти-абуз проверки: >=5 участников в чате, >=3 зарегистрированных игрока и КД >=20 мин
    cd_sec = max(5, cfg_int("chat_drop_cd_min")) * 60
    meta = await db.get_chat_meta(chat_id)
    if (now - meta["last_drop_at"]) < cd_sec:
        return
    if await _get_cached_chat_member_count(bot, chat_id) < CHAT_MIN_MEMBERS:
        return
    if await db.count_chat_known_players(chat_id) < CHAT_MIN_REG_PLAYERS:
        return

    st["cnt"] = 0
    st["target"] = random.randint(40, 60)

    chosen = random.sample(CHAT_DROP_EMOJIS, 4)
    tgt = random.choice(chosen)
    random.shuffle(chosen)
    tok = uuid.uuid4().hex[:7]

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=e[1], callback_data=f"chd:pick:{chat_id}:{tok}:{e[0]}")
        for e in chosen
    ]])
    try:
        sent = await m.answer(
            f"🪲⚡ <b>В ЧАТЕ ЗАСПАВНИЛСЯ GLITCH-КОНТЕЙНЕР!</b>\n"
            f"Первый, кто нажмёт на кнопку <b>{tgt[2]}</b>, заберёт лут!\n"
            f"<i>⏳ Исчезнет через 2 минуты.</i>",
            reply_markup=kb,
        )
        ctx.chat_drops[chat_id] = {
            "tok": tok, "target_key": tgt[0], "target_lbl": tgt[2],
            "expires_at": now + CHAT_DROP_TTL_SEC, "msg_id": sent.message_id,
        }
        await db.set_chat_meta(chat_id, last_drop_at=now)
    except Exception:
        pass


@router.callback_query(F.data.startswith("chd:pick:"))
async def cb_chat_drop_pick(cb: CallbackQuery):
    _, _, cid_s, tok, picked = cb.data.split(":")
    chat_id = int(cid_s)
    uid = cb.from_user.id
    ctx = get_ctx()
    await db.register_chat_player(chat_id, uid)

    async with ctx.chat_drop_lock:
        drop = ctx.chat_drops.get(chat_id)
        if not drop or drop["tok"] != tok or time.time() > drop["expires_at"]:
            ctx.chat_drops.pop(chat_id, None)
            await cb.answer("⏳ Контейнер уже забрали или он исчез!", show_alert=False)
            return

        if picked != drop["target_key"]:
            await cb.answer(f"❌ Мимо! Нужно нажать на {drop['target_lbl']}!", show_alert=False)
            return

        if await db.get_chat_daily_count(uid, "chat_drop") >= CHAT_DROP_MAX_PER_DAY:
            await cb.answer(f"🛡 Вы уже забрали максимум чат-дропов сегодня ({CHAT_DROP_MAX_PER_DAY}/день)!", show_alert=True)
            return

        ctx.chat_drops.pop(chat_id, None)
        await db.inc_chat_daily_count(uid, "chat_drop", 1)

    # Выдача скромной, но приятной награды
    roll = random.random()
    ev_cur_id = cfg_int("tg_currency_id")
    if roll < 0.35:
        amt = random.randint(80, 200)
        await db.add_coins(uid, amt)
        rew_s = f"<b>+{amt:,} 💰 Монет</b>"
    elif roll < 0.60:
        amt = random.randint(2, 5)
        await db.add_gems(uid, amt)
        rew_s = f"<b>+{amt} 💎 Gems</b>"
    elif roll < 0.80 and cfg_str("tg_enabled") == "1" and ev_cur_id > 0:
        amt = random.randint(5, 15)
        cur_obj = await db.get_currency(ev_cur_id)
        cname = cur_obj["name"] if cur_obj else "🪲 Bug Bytes"
        await db.add_user_currency(uid, ev_cur_id, amt)
        rew_s = f"<b>+{amt} {esc(cname)}</b>"
    else:
        bp_g, _, _ = await db.add_bp_xp(uid, 15)
        rew_s = f"<b>+{bp_g} 🎟 BP XP</b>"

    u = await db.get_user(uid)
    await cb.answer(f"🎁 Вы забрали Glitch-Контейнер!", show_alert=False)
    try:
        await cb.message.edit_text(
            f"🪲🎁 <b>GLITCH-КОНТЕЙНЕР ОТКРЫТ!</b>\n"
            f"Самым быстрым оказался {fmt_user(u)} и забрал {rew_s}!"
        )
    except Exception:
        pass


# -------------------- 👹 МИНИ-РЕЙД ЧАТА (/chatboss — РАЗ В 3 ЧАСА) --------------------

def _render_chat_boss_text_kb(chat_id: int, cboss: Dict[str, Any]) -> Tuple[str, InlineKeyboardMarkup]:
    now = int(time.time())
    left = max(0, int(cboss["expires_at"]) - now)
    hp_pct = (cboss["hp"] / max(1, cboss["max_hp"])) * 100.0
    hits = sorted(cboss["hits"].values(), key=lambda x: x["dmg"], reverse=True)
    top_lines = [
        f"{'🥇🥈🥉'[i] if i < 3 else f'{i + 1}.'} <b>{esc(h['name'][:16])}</b> — <b>{int(h['dmg']):,}</b>"
        for i, h in enumerate(hits[:5])
    ] or ["<i>Ударьте первым!</i>"]

    txt = (
        f"👹 <b>МИНИ-БОСС ЧАТА: {esc(cboss['name'])}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{make_bar(cboss['hp'], cboss['max_hp'], 10, '🟥', '⬛')} <b>{hp_pct:.1f}%</b>\n"
        f"❤️ HP: <b>{cboss['hp']:,} / {cboss['max_hp']:,}</b> | ⏳ Осталось: <b>{fmt_time_left(left)}</b>\n"
        f"👥 Участников: <b>{len(hits)}</b> | КД удара: <b>{CHAT_BOSS_HIT_CD_SEC}с</b>\n\n"
        f"🏆 <b>Урон участников:</b>\n" + "\n".join(top_lines)
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚔️ Ударить колодой!", callback_data=f"chb:hit:{chat_id}"),
    ]])
    return txt, kb


async def _finish_chat_boss(bot: Bot, chat_id: int, cboss: Dict[str, Any], defeated: bool) -> None:
    hits = sorted(cboss["hits"].values(), key=lambda x: x["dmg"], reverse=True)
    if not defeated:
        txt = (
            f"⏳💨 <b>МИНИ-БОСС ЧАТА {esc(cboss['name'])} СБЕЖАЛ!</b>\n"
            f"Время вышло (осталось <b>{cboss['hp']:,} HP</b>). Соберите больше друзей в следующий раз!"
        )
        try:
            await bot.edit_message_text(txt, chat_id=chat_id, message_id=cboss["msg_id"])
        except Exception:
            pass
        return

    ev_on = cfg_str("tg_enabled") == "1" and cfg_int("tg_currency_id") > 0
    ev_cur_id = cfg_int("tg_currency_id")
    cur_obj = await db.get_currency(ev_cur_id) if ev_on else None
    cur_name = cur_obj["name"] if cur_obj else "🪲"

    rewarded_lines: List[str] = []
    for idx, h in enumerate(hits, 1):
        puid = int(h["uid"])
        if await db.get_chat_daily_count(puid, "chat_boss") >= CHAT_BOSS_MAX_PER_DAY:
            rewarded_lines.append(f"{idx}. <b>{esc(h['name'][:15])}</b> ({int(h['dmg']):,}) — <i>лимит 3/день</i>")
            continue
        await db.inc_chat_daily_count(puid, "chat_boss", 1)
        c_rew = random.randint(150, 300) + (100 if idx == 1 else 0)
        await db.add_coins(puid, c_rew)
        bp_g, _, _ = await db.add_bp_xp(puid, 25)
        if ev_on:
            ev_amt = random.randint(15, 30) + (10 if idx == 1 else 0)
            await db.add_user_currency(puid, ev_cur_id, ev_amt)
            ex_s = f"+{ev_amt} {esc(cur_name)}"
        else:
            g_amt = 6 if idx == 1 else 4
            await db.add_gems(puid, g_amt)
            ex_s = f"+{g_amt}💎"
        rewarded_lines.append(f"{'🥇🥈🥉'[idx - 1] if idx <= 3 else f'{idx}.'} <b>{esc(h['name'][:15])}</b> ({int(h['dmg']):,}) ➔ +{c_rew}💰 {ex_s} +{bp_g}🎟")

    txt = (
        f"👹🏆 <b>МИНИ-БОСС ЧАТА {esc(cboss['name'])} ПОВЕРЖЕН!</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🎁 <b>Награды участников:</b>\n" + "\n".join(rewarded_lines[:10])
    )
    try:
        await bot.edit_message_text(txt[:4096], chat_id=chat_id, message_id=cboss["msg_id"])
    except Exception:
        try:
            await bot.send_message(chat_id, txt[:4096])
        except Exception:
            pass


async def check_chat_bosses_expiration(bot: Bot) -> None:
    ctx = get_ctx()
    now = int(time.time())
    for cid, cboss in list(ctx.chat_bosses.items()):
        if now >= cboss["expires_at"] and cboss["hp"] > 0:
            ctx.chat_bosses.pop(cid, None)
            await _finish_chat_boss(bot, cid, cboss, defeated=False)
    for cid, drop in list(ctx.chat_drops.items()):
        if now >= drop["expires_at"]:
            ctx.chat_drops.pop(cid, None)
            try:
                await bot.edit_message_text("⌛ <i>Glitch-Контейнер исчез в пустоте кода...</i>", chat_id=cid, message_id=drop["msg_id"])
            except Exception:
                pass


@router.message(Command("chatboss"))
async def cmd_chat_boss(m: Message, bot: Bot, state: FSMContext):
    await state.clear()
    if cfg_str("chat_mp_enabled") != "1":
        await m.reply("🔒 Чат-мультиплеер временно отключён.")
        return
    if m.chat.type not in ("group", "supergroup"):
        await m.answer("👹 Команда <code>/chatboss</code> запускает совместный мини-рейд в <b>групповых чатах</b> (от 5 участников)!")
        return

    chat_id = m.chat.id
    uid = m.from_user.id
    reg_cnt = await db.register_chat_player(chat_id, uid)
    ctx = get_ctx()
    now = int(time.time())

    if chat_id in ctx.chat_bosses:
        cur = ctx.chat_bosses[chat_id]
        if now < cur["expires_at"] and cur["hp"] > 0:
            await m.reply("👹 В этом чате уже идёт рейд на мини-босса — бейте его кнопкой выше!")
            return
        ctx.chat_bosses.pop(chat_id, None)

    # Анти-абуз: минимум 5 участников в чате и 3 игрока, зарегистрированных в боте
    mem_cnt = await _get_cached_chat_member_count(bot, chat_id)
    if mem_cnt < CHAT_MIN_MEMBERS:
        await m.reply(f"🛡 Для запуска /chatboss в группе должно быть минимум <b>{CHAT_MIN_MEMBERS} участников</b> (сейчас: {mem_cnt}).")
        return
    if reg_cnt < CHAT_MIN_REG_PLAYERS:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"🙋 Отметиться для рейда ({reg_cnt}/{CHAT_MIN_REG_PLAYERS})", callback_data=f"chb:reg:{chat_id}")
        ]])
        await m.reply(
            f"🛡 Для запуска <code>/chatboss</code> в чате нужно минимум <b>{CHAT_MIN_REG_PLAYERS} игрока</b>, зарегистрированных в боте (сейчас: <b>{reg_cnt}/{CHAT_MIN_REG_PLAYERS}</b>).\n"
            f"Пусть ещё {CHAT_MIN_REG_PLAYERS - reg_cnt} участника нажмут кнопку ниже!",
            reply_markup=kb,
        )
        return

    cd_sec = max(10, cfg_int("chat_boss_cd_min")) * 60
    meta = await db.get_chat_meta(chat_id)
    if (now - meta["last_boss_at"]) < cd_sec:
        left = cd_sec - (now - meta["last_boss_at"])
        await m.reply(f"⏳ Мини-босс этого чата отдыхает! Следующий рейд через: <b>{fmt_time_left(left)}</b>.")
        return

    cards = await db.list_cards()
    if not cards:
        await m.reply("❌ В базе нет карт для создания босса.")
        return
    top_cards = sorted(cards, key=lambda c: get_rarity(c["rarity"])["weight"], reverse=True)[:10]
    chosen = random.choice(top_cards)
    max_hp = 12000

    cboss = {
        "name": chosen["name"], "max_hp": max_hp, "hp": max_hp,
        "expires_at": now + CHAT_BOSS_DURATION_SEC, "hits": {},
        "last_edit": 0.0, "msg_id": 0,
    }
    txt, kb = _render_chat_boss_text_kb(chat_id, cboss)
    sent = await m.reply(txt, reply_markup=kb)
    cboss["msg_id"] = sent.message_id
    ctx.chat_bosses[chat_id] = cboss
    await db.set_chat_meta(chat_id, last_boss_at=now)


@router.callback_query(F.data.startswith("chb:reg:"))
async def cb_chat_boss_reg(cb: CallbackQuery):
    chat_id = int(cb.data.split(":")[2])
    cnt = await db.register_chat_player(chat_id, cb.from_user.id)
    if cnt >= CHAT_MIN_REG_PLAYERS:
        await cb.answer("✅ Отлично! Теперь в чате достаточно игроков — вводите /chatboss!", show_alert=True)
        try:
            await cb.message.edit_text(f"✅ В чате отметились <b>{cnt}/{CHAT_MIN_REG_PLAYERS}</b> игроков — можно запускать <code>/chatboss</code>!")
        except Exception:
            pass
    else:
        await cb.answer(f"✅ Вы отмечены ({cnt}/{CHAT_MIN_REG_PLAYERS})!", show_alert=False)
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"🙋 Отметиться для рейда ({cnt}/{CHAT_MIN_REG_PLAYERS})", callback_data=f"chb:reg:{chat_id}")
        ]])
        try:
            await cb.message.edit_reply_markup(reply_markup=kb)
        except Exception:
            pass


@router.callback_query(F.data.startswith("chb:hit:"))
async def cb_chat_boss_hit(cb: CallbackQuery, bot: Bot):
    chat_id = int(cb.data.split(":")[2])
    uid = cb.from_user.id
    ctx = get_ctx()
    await db.register_chat_player(chat_id, uid)

    async with ctx.chat_boss_lock:
        cboss = ctx.chat_bosses.get(chat_id)
        now = int(time.time())
        if not cboss or cboss["hp"] <= 0:
            await cb.answer("Босс уже повержен!", show_alert=False)
            return
        if now >= cboss["expires_at"]:
            ctx.chat_bosses.pop(chat_id, None)
            await _finish_chat_boss(bot, chat_id, cboss, defeated=False)
            await cb.answer("⏳ Время вышло — босс сбежал!", show_alert=False)
            return

        rec = cboss["hits"].get(uid)
        if rec and (now - rec["last_hit"]) < CHAT_BOSS_HIT_CD_SEC:
            await cb.answer(f"⏳ КД удара: ещё {CHAT_BOSS_HIT_CD_SEC - (now - rec['last_hit'])}с!", show_alert=False)
            return

        deck = await db.get_inventory(uid, only_equipped=True)
        if not deck:
            await cb.answer("Сначала соберите колоду в личных сообщениях бота!", show_alert=True)
            return

        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        b_mult, b_cnt = 1.0, 0
        for c in deck:
            if has_class(c, "Booster") and b_cnt < MAX_BOOSTERS_IN_DECK:
                b_cnt += 1
                b_mult *= calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"])["b_dmg"]
        tot_atk = sum(calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"])["atk"] for c in deck)
        dmg = max(120, int(round(tot_atk * b_mult * random.uniform(1.1, 1.45))))

        cboss["hp"] = max(0, cboss["hp"] - dmg)
        if rec is None:
            cboss["hits"][uid] = {"uid": uid, "name": u["full_name"] or "Игрок", "dmg": float(dmg), "last_hit": now}
        else:
            rec["dmg"] += float(dmg)
            rec["last_hit"] = now

        if cboss["hp"] <= 0:
            ctx.chat_bosses.pop(chat_id, None)
            await cb.answer(f"💀💥 ФИНАЛЬНЫЙ УДАР -{dmg:,}! Босс повержен!", show_alert=True)
            await _finish_chat_boss(bot, chat_id, cboss, defeated=True)
            return

        await cb.answer(f"⚔️ Вы нанесли -{dmg:,} урона! (КД {CHAT_BOSS_HIT_CD_SEC}с)", show_alert=False)
        now_m = time.monotonic()
        if (now_m - cboss["last_edit"]) >= 3.0:
            cboss["last_edit"] = now_m
            txt, kb = _render_chat_boss_text_kb(chat_id, cboss)
            try:
                await cb.message.edit_text(txt, reply_markup=kb)
            except Exception:
                pass


# Лёгкий слушатель обычных сообщений в групповых чатах для спавна Glitch-дропов (должен быть в конце router!)
@router.message(F.chat.type.in_({"group", "supergroup"}), F.text)
async def on_group_chatter_for_drops(m: Message, bot: Bot):
    if not m.from_user or m.from_user.is_bot:
        return
    txt = (m.text or "").strip()
    if not txt or txt.startswith("/"):
        return
    await db.register_chat_player(m.chat.id, m.from_user.id)
    await _try_spawn_chat_drop(m, bot)



# ==============================================================================
# 15. ФОНОВЫЕ ПЛАНИРОВЩИКИ (ТОРГОВЕЦ 1 РАЗ/ДЕНЬ, КЛАН-ВОЙНЫ, БОСС, АВТОБЭКАП) И ЗАПУСК
# ==============================================================================

async def auto_backup_task(bot: Bot) -> None:
    while True:
        await asyncio.sleep(12 * 3600)
        tok = CURRENT_CTX.set(MAIN_CTX)
        tmp_bak = f"{MAIN_CTX.db_path}.auto_{int(time.time())}.db"
        try:
            await db.backup_to_file(tmp_bak)
            await bot.send_document(OWNER_ID, FSInputFile(tmp_bak, filename="skibidi_cards_v40_auto_backup.db"), caption="🕒 Автобэкап БД v4.0 (12ч).")
        except Exception as exc:
            logger.warning("Backup error: %s", exc)
        finally:
            CURRENT_CTX.reset(tok)
            if os.path.exists(tmp_bak):
                try:
                    os.remove(tmp_bak)
                except Exception:
                    pass


async def _tick_bot_events(bot: Bot, ctx: BotRuntimeContext) -> None:
    """Ежеминутный тик для одного бота: побег Босса, итоги Клановой Войны и ежедневный Торговец (10 мин)."""
    tok = CURRENT_CTX.set(ctx)
    try:
        # 1. Таймер побега Мирового Босса и Чат-Боссов / Дропов
        await check_wb_expiration(bot)
        await check_chat_bosses_expiration(bot)

        # 2. Автозавершение недели Клановой Войны (при смене ISO-недели)
        await finish_clan_war_week(bot, force=False)

        # 2.5 Автозавершение недели кубков (мягкий сброс Топ-15 + Престиж)
        await finish_trophy_season_week(bot, force=False)

        # 3. Странствующий Торговец: раз в день в случайное время (09:00–18:00 UTC = 12:00–21:00 МСК) на 10 минут
        if cfg_str("merchant_enabled") == "1":
            now = int(time.time())
            today = current_daily_key()
            active_m = await db.get_active_merchant()
            if not active_m:
                last_day = cfg_str("merchant_last_day")
                nxt_ts = cfg_int("merchant_next_ts")
                if last_day != today:
                    if nxt_ts <= 0:
                        # Планируем случайное время на сегодня (09:00..18:00 UTC) или в ближайшие 10–90 мин
                        utc_now = datetime.now(timezone.utc)
                        start_win = int(utc_now.replace(hour=9, minute=0, second=0, microsecond=0).timestamp())
                        end_win = int(utc_now.replace(hour=18, minute=0, second=0, microsecond=0).timestamp())
                        if now < start_win:
                            planned = random.randint(start_win, end_win)
                        elif now < end_win - 600:
                            planned = random.randint(now + 120, end_win)
                        else:
                            planned = now + random.randint(60, 300)
                        await db.set_setting("merchant_next_ts", str(planned))
                    elif now >= nxt_ts:
                        visit = await db.spawn_merchant_visit(MERCHANT_DURATION_SEC)
                        await db.set_setting("merchant_last_day", today)
                        await db.set_setting("merchant_next_ts", "0")
                        asyncio.create_task(announce_merchant_arrival(bot, visit["expires_at"]))
    except Exception as exc:
        logger.warning("Scheduler tick error (child=%s): %s", ctx.is_child, exc)
    finally:
        CURRENT_CTX.reset(tok)


async def global_scheduler_task() -> None:
    """Раз в минуту обслуживает события главного бота и всех запущенных дочерних ботов."""
    await asyncio.sleep(10)
    while True:
        try:
            if MAIN_BOT:
                await _tick_bot_events(MAIN_BOT, MAIN_CTX)
            for cb_id, c_bot in list(child_manager.bots.items()):
                c_ctx = BOT_CONTEXTS.get(c_bot.id)
                if c_ctx:
                    await _tick_bot_events(c_bot, c_ctx)
        except Exception as exc:
            logger.warning("Global scheduler error: %s", exc)
        await asyncio.sleep(60)


async def main() -> None:
    global MAIN_BOT, MAIN_DP
    if MAIN_CTX.db is None:
        MAIN_CTX.db = Database(MAIN_CTX)
    tok = CURRENT_CTX.set(MAIN_CTX)
    try:
        await MAIN_CTX.db.init()
    finally:
        CURRENT_CTX.reset(tok)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    MAIN_BOT = bot
    MAIN_DP = dp

    mw = AccessMiddleware()
    dp.message.outer_middleware(mw)
    dp.callback_query.outer_middleware(mw)
    dp.include_router(db_upload_router)
    dp.include_router(router)

    me = await bot.get_me()
    BOT_CONTEXTS[me.id] = MAIN_CTX
    await bot.set_my_commands(BOT_COMMANDS_LIST)

    asyncio.create_task(auto_backup_task(bot))
    asyncio.create_task(global_scheduler_task())

    started_children = await child_manager.start_all_active()
    logger.info(
        "🚀 Главный бот @%s (v4.6) запущен! Владелец: %s | Дочерних ботов (/linkbot): %s",
        me.username, OWNER_ID, started_children,
    )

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
