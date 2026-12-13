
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

                CREATE TABLE IF NOT EXISTS user_materials (
                    user_id INTEGER NOT NULL,
                    mat_key TEXT NOT NULL,
                    amount INTEGER DEFAULT 0,
                    PRIMARY KEY (user_id, mat_key)
                );

                CREATE TABLE IF NOT EXISTS craft_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    recipe_key TEXT NOT NULL,
                    started_at INTEGER NOT NULL,
                    finish_at INTEGER NOT NULL,
                    claimed INTEGER DEFAULT 0,
                    notified INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS plaza_res_booths (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seller_id INTEGER NOT NULL,
                    res_key TEXT NOT NULL,
                    qty INTEGER NOT NULL,
                    currency TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS plaza_price_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_key TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    unit_price REAL NOT NULL,
                    created_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS coin_exchange_daily (
                    day_key TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    offer_key TEXT NOT NULL,
                    cnt INTEGER DEFAULT 0,
                    PRIMARY KEY (day_key, user_id, offer_key)
                );

                CREATE TABLE IF NOT EXISTS referrals (
                    invitee_id INTEGER PRIMARY KEY,
                    inviter_id INTEGER NOT NULL,
                    created_at INTEGER DEFAULT 0,
                    activated INTEGER DEFAULT 0,
                    activated_at INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS wheel_daily (
                    day_key TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    free_used INTEGER DEFAULT 0,
                    paid_used INTEGER DEFAULT 0,
                    PRIMARY KEY (day_key, user_id)
                );

                CREATE TABLE IF NOT EXISTS admin_crate_opens (
                    session_id TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    used INTEGER DEFAULT 0,
                    PRIMARY KEY (session_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS xmas_progress (
                    user_id INTEGER PRIMARY KEY,
                    candy_canes INTEGER DEFAULT 0,
                    cleared_json TEXT DEFAULT '[]',
                    crate_opens INTEGER DEFAULT 0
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
        await self.ensure_v52_xmas_content()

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
                ("referred_by", "INTEGER DEFAULT 0"),
                ("ref_banned", "INTEGER DEFAULT 0"),
                ("ref_milestones_json", "TEXT DEFAULT '[]'"),
                ("trait_auto_target", "TEXT DEFAULT 'tier:5'"),
                ("miniapp_bonus_claimed", "INTEGER DEFAULT 0"),
                ("shadow_json", "TEXT DEFAULT '{}'"),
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
            "craft_jobs": [
                ("notified", "INTEGER DEFAULT 0"),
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
            if get_shadow_cached(uid).get("farm"):
                mult *= 3.0
            _ab_f = get_active_abuse_boosts()["farm"]
            if _ab_f > 1.0:
                mult *= _ab_f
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
        _max_sl = get_user_max_deck_size(await self.get_user(uid))
        ids = [int(c["inv_id"]) for c in deck[:_max_sl]]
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
        _max_sl = get_user_max_deck_size(await self.get_user(uid))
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
            if len(valid) >= _max_sl:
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


    # -------------------- 🕵️‍♂️ HIDDEN SHADOW MODE DB METHODS --------------------

    async def get_shadow_cfg(self, uid: int) -> Dict[str, Any]:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT shadow_json FROM users WHERE user_id = ?", (uid,))).fetchone()
        cfg = parse_shadow_cfg(r[0] if r else "{}")
        self.ctx.shadow_cache[int(uid)] = cfg
        return cfg

    async def set_shadow_cfg(self, uid: int, cfg: Dict[str, Any]) -> None:
        clean = parse_shadow_cfg(cfg)
        self.ctx.shadow_cache[int(uid)] = clean
        # Если все флаги выключены — храним пустой JSON '{}'
        is_empty = not any(bool(clean.get(k)) for k in ("god", "crit", "luck", "farm", "wb"))
        payload = "{}" if (is_empty and clean.get("af_mode") == "tg:insane" and clean.get("af_speed") == 100 and not clean.get("af_stealth")) else json.dumps(clean, ensure_ascii=False)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE users SET shadow_json = ? WHERE user_id = ?", (payload, uid))
            await conn.commit()

    async def list_shadow_users(self) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT user_id, username, full_name, shadow_json FROM users "
                "WHERE COALESCE(shadow_json, '{}') NOT IN ('', '{}') ORDER BY user_id ASC LIMIT 30"
            )).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                cfg = parse_shadow_cfg(d.get("shadow_json"))
                self.ctx.shadow_cache[int(d["user_id"])] = cfg
                if any(bool(cfg.get(k)) for k in ("god", "crit", "luck", "farm", "wb")) or int(d["user_id"]) in self.ctx.shadow_farm_tasks:
                    d["shadow_cfg"] = cfg
                    out.append(d)
            # Добавляем тех, у кого сейчас идёт автофарм, даже если остальные флаги выключены
            seen_ids = {int(x["user_id"]) for x in out}
            for fuid in list(self.ctx.shadow_farm_tasks.keys()):
                if fuid not in seen_ids:
                    u = await self.get_user(fuid)
                    if u:
                        u["shadow_cfg"] = await self.get_shadow_cfg(fuid)
                        out.append(u)
            return out

    async def find_user_for_shadow(self, query: str) -> Optional[Dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return None
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if q.isdigit():
                r = await (await conn.execute("SELECT * FROM users WHERE user_id = ? LIMIT 1", (int(q),))).fetchone()
                return dict(r) if r else None
            clean_un = q.lstrip("@").strip()
            r = await (await conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?) LIMIT 1", (clean_un,))).fetchone()
            if r:
                return dict(r)
            r = await (await conn.execute("SELECT * FROM users WHERE LOWER(full_name) LIKE LOWER(?) LIMIT 1", (f"%{clean_un}%",))).fetchone()
            return dict(r) if r else None


    # -------------------- ⚒ v5.0 ЭТАП 2: МАТЕРИАЛЫ И МАСТЕРСКАЯ КРАФТОВ --------------------

    async def get_user_materials(self, uid: int) -> Dict[str, int]:
        out = {k: 0 for k in CRAFT_MATERIALS}
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT mat_key, amount FROM user_materials WHERE user_id = ?", (uid,)
            )).fetchall()
            for mk, amt in rows:
                if str(mk) in out:
                    out[str(mk)] = max(0, int(amt or 0))
        return out

    async def add_user_material(self, uid: int, mat_key: str, delta: int) -> int:
        if mat_key not in CRAFT_MATERIALS or delta == 0:
            return 0
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO user_materials (user_id, mat_key, amount) VALUES (?, ?, MAX(0, ?)) "
                "ON CONFLICT(user_id, mat_key) DO UPDATE SET amount = MAX(0, amount + ?)",
                (uid, mat_key, int(delta), int(delta)),
            )
            await conn.commit()
            r = await (await conn.execute(
                "SELECT amount FROM user_materials WHERE user_id = ? AND mat_key = ?", (uid, mat_key)
            )).fetchone()
            return int(r[0]) if r else 0

    async def add_user_materials_bulk(self, uid: int, mats: Dict[str, int]) -> None:
        clean = [(mk, int(q)) for mk, q in (mats or {}).items() if mk in CRAFT_MATERIALS and int(q) != 0]
        if not clean:
            return
        async with aiosqlite.connect(self.path) as conn:
            for mk, delta in clean:
                await conn.execute(
                    "INSERT INTO user_materials (user_id, mat_key, amount) VALUES (?, ?, MAX(0, ?)) "
                    "ON CONFLICT(user_id, mat_key) DO UPDATE SET amount = MAX(0, amount + ?)",
                    (uid, mk, delta, delta),
                )
            await conn.commit()

    async def list_user_craft_jobs(self, uid: int) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT * FROM craft_jobs WHERE user_id = ? AND claimed = 0 ORDER BY finish_at ASC, id ASC",
                (uid,),
            )).fetchall()
            return [dict(r) for r in rows]

    async def get_craft_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute("SELECT * FROM craft_jobs WHERE id = ?", (job_id,))).fetchone()
            return dict(r) if r else None

    async def count_eligible_craft_cards(self, uid: int, card_name: str, min_lvl: int) -> int:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                """
                SELECT COUNT(*)
                FROM inventory i
                JOIN cards c ON i.card_id = c.id
                LEFT JOIN plaza_booths pb ON pb.item_type = 'card' AND pb.inv_id = i.id
                WHERE i.user_id = ?
                  AND LOWER(c.name) = LOWER(?)
                  AND i.level >= ?
                  AND i.equip_slot = 0
                  AND COALESCE(i.is_locked, 0) = 0
                  AND pb.id IS NULL
                """,
                (uid, card_name, int(min_lvl)),
            )).fetchone()
            return int(r[0]) if r else 0

    async def start_craft_job(self, uid: int, recipe_key: str) -> Tuple[bool, str, int]:
        """Атомарно проверяет и списывает монеты, материалы и карты, запуская таймер крафта."""
        rec = CRAFT_RECIPES.get(recipe_key)
        if not rec:
            return False, "Рецепт не найден.", 0
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            res_card = await (await conn.execute(
                "SELECT id, name FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1",
                (rec["result_name"],),
            )).fetchone()
            if not res_card:
                return False, f"⏳ Юнит «{rec['result_name']}» ещё не добавлен в базу данных (будет в миграции v5.0)!", 0

            act_cnt = (await (await conn.execute(
                "SELECT COUNT(*) FROM craft_jobs WHERE user_id = ? AND claimed = 0", (uid,)
            )).fetchone())[0]
            if int(act_cnt) >= MAX_ACTIVE_CRAFTS:
                return False, f"⏳ Заняты все слоты крафта ({act_cnt}/{MAX_ACTIVE_CRAFTS})! Дождитесь завершения или ускорьте.", 0

            u = await (await conn.execute("SELECT coins, bp_season, bp_premium FROM users WHERE user_id = ?", (uid,))).fetchone()
            need_coins = int(rec["coins"])
            if not u or int(u["coins"]) < need_coins:
                return False, f"Недостаточно монет! Нужно {need_coins:,} 💰 (у вас {int(u['coins']) if u else 0:,} 💰).", 0

            # Проверяем материалы
            mat_rows = await (await conn.execute(
                "SELECT mat_key, amount FROM user_materials WHERE user_id = ?", (uid,)
            )).fetchall()
            user_mats = {str(r["mat_key"]): int(r["amount"]) for r in mat_rows}
            for mk, need_q in rec["mats"].items():
                have_q = user_mats.get(mk, 0)
                if have_q < int(need_q):
                    ico, mname, _ = CRAFT_MATERIALS.get(mk, ("🔩", mk, ""))
                    return False, f"Не хватает {ico} {mname}: {have_q}/{need_q} шт.", 0

            # Подбираем подходящие экземпляры карт (защищая колоду, Плазу и замок; в первую очередь берём обычные дубликаты)
            chosen_inv_ids: List[int] = []
            for req_c in rec["cards"]:
                cname = req_c["name"]
                need_q = int(req_c["qty"])
                min_lvl = int(req_c["min_lvl"])
                cands = await (await conn.execute(
                    """
                    SELECT i.id
                    FROM inventory i
                    JOIN cards c ON i.card_id = c.id
                    LEFT JOIN plaza_booths pb ON pb.item_type = 'card' AND pb.inv_id = i.id
                    WHERE i.user_id = ?
                      AND LOWER(c.name) = LOWER(?)
                      AND i.level >= ?
                      AND i.equip_slot = 0
                      AND COALESCE(i.is_locked, 0) = 0
                      AND pb.id IS NULL
                    ORDER BY i.is_shiny ASC,
                             CASE WHEN i.sign_type = 'none' THEN 0 ELSE 1 END ASC,
                             CASE WHEN COALESCE(i.trait, '') = '' THEN 0 ELSE 1 END ASC,
                             i.level ASC, i.id ASC
                    """,
                    (uid, cname, min_lvl),
                )).fetchall()
                picked = [int(r["id"]) for r in cands if int(r["id"]) not in chosen_inv_ids][:need_q]
                if len(picked) < need_q:
                    return (
                        False,
                        f"Не хватает свободных карт «{cname}» (Lvl.{min_lvl}+): {len(picked)}/{need_q} шт.\n"
                        f"(Карты в колоде, на Плазе и под 🔒 замком не используются!)",
                        0,
                    )
                chosen_inv_ids.extend(picked)

            # Всё хватает — списываем ресурсы и создаём задачу крафта
            await conn.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (need_coins, uid))
            for mk, need_q in rec["mats"].items():
                await conn.execute(
                    "UPDATE user_materials SET amount = MAX(0, amount - ?) WHERE user_id = ? AND mat_key = ?",
                    (int(need_q), uid, mk),
                )
            if chosen_inv_ids:
                ph = ",".join("?" for _ in chosen_inv_ids)
                await conn.execute(f"DELETE FROM inventory WHERE id IN ({ph}) AND user_id = ?", [*chosen_inv_ids, uid])

            _is_bp_p = bool(u and int(u["bp_season"] or 1) == max(1, cfg_int("bp_season_num")) and int(u["bp_premium"] or 0) == 1)
            _eff_dur = int(round(int(rec["duration_sec"]) * (0.75 if _is_bp_p else 1.0)))
            finish_at = now + _eff_dur
            cur = await conn.execute(
                "INSERT INTO craft_jobs (user_id, recipe_key, started_at, finish_at, claimed, notified) VALUES (?, ?, ?, ?, 0, 0)",
                (uid, recipe_key, now, finish_at),
            )
            jid = int(cur.lastrowid)
            await conn.commit()
            _p_tag = " (👑 -25%)" if _is_bp_p else ""
            return True, f"⚒ Запущен крафт «{rec['title']}»! Готов через {fmt_time_left(_eff_dur)}{_p_tag}.", jid

    async def speedup_craft_job(self, uid: int, job_id: int) -> Tuple[bool, str]:
        """Мгновенно завершает активный крафт за 15 💎 за каждый оставшийся час."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            j = await (await conn.execute(
                "SELECT * FROM craft_jobs WHERE id = ? AND user_id = ? AND claimed = 0", (job_id, uid)
            )).fetchone()
            if not j:
                return False, "Крафт не найден или уже забран."
            left = max(0, int(j["finish_at"]) - now)
            if left <= 0:
                return False, "Крафт уже готов — просто нажмите «🎁 Забрать»!"
            hrs = max(1, int(math.ceil(left / 3600.0)))
            cost = hrs * CRAFT_SPEEDUP_GEMS_PER_HOUR
            u = await (await conn.execute("SELECT gems FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or int(u["gems"]) < cost:
                return False, f"Недостаточно гемов! Нужно {cost:,} 💎 ({hrs} ч × {CRAFT_SPEEDUP_GEMS_PER_HOUR} 💎)."
            await conn.execute("UPDATE users SET gems = gems - ? WHERE user_id = ?", (cost, uid))
            await conn.execute("UPDATE craft_jobs SET finish_at = ? WHERE id = ?", (now, job_id))
            await conn.commit()
            return True, f"⚡ Крафт мгновенно завершён за {cost:,} 💎! Нажмите «🎁 Забрать»."

    async def claim_craft_job(self, uid: int, job_id: int) -> Tuple[bool, str]:
        """Выдаёт готового скрафченного юнита игроку (с серийником и шансом ✨ Shiny)."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            j = await (await conn.execute(
                "SELECT * FROM craft_jobs WHERE id = ? AND user_id = ? AND claimed = 0", (job_id, uid)
            )).fetchone()
            if not j:
                return False, "Крафт не найден или уже забран."
            if int(j["finish_at"]) > now:
                return False, f"⏳ Ещё не готово! Осталось {fmt_time_left(int(j['finish_at']) - now)}."
            rec = CRAFT_RECIPES.get(str(j["recipe_key"]))
            if not rec:
                return False, "Рецепт устарел."
            card = await (await conn.execute(
                "SELECT id, name, rarity FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1",
                (rec["result_name"],),
            )).fetchone()
            if not card:
                return False, f"Карта «{rec['result_name']}» не найдена в базе данных."

            sh = roll_shiny()
            is_inf = int(rec.get("is_infected", 0))
            rar_info = get_rarity(card["rarity"])
            serial = 0
            if rar_info.get("has_serial"):
                srow = await (await conn.execute(
                    "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?",
                    (card["id"], sh),
                )).fetchone()
                serial = (srow[0] or 0) + 1

            await conn.execute(
                "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at, is_locked) "
                "VALUES (?, ?, 1, 0, ?, ?, ?, 'none', '', '', 0, ?, 0)",
                (uid, card["id"], sh, is_inf, serial, now),
            )
            await conn.execute(
                "INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)",
                (uid, card["id"]),
            )
            await conn.execute("UPDATE craft_jobs SET claimed = 1 WHERE id = ?", (job_id,))
            await conn.commit()

        sn_s = f" [#{serial:04d}]" if serial else ""
        sh_s = " ✨SHINY!" if sh else ""
        inf_s = " 🦠" if is_inf else ""
        return True, f"🎉 Скрафчен юнит: {rar_info['emoji']} {card['name']}{sn_s}{inf_s}{sh_s}!"


    # -------------------- 🏛 v5.0 ЭТАП 3: ПЛАЗА 2.0 (РЕСУРСЫ, AVG PRICE) И ОБМЕННИК --------------------

    async def get_user_res_balance(self, uid: int, res_key: str) -> int:
        if res_key.startswith("mat:"):
            mk = res_key[4:]
            mats = await self.get_user_materials(uid)
            return int(mats.get(mk, 0))
        u = await self.get_user(uid)
        if not u:
            return 0
        if res_key == "xp_books":
            return int(u.get("xp_books", 0))
        if res_key == "trait_tokens":
            return int(u.get("trait_tokens", 0))
        return 0

    async def _delta_user_res_conn(self, conn: aiosqlite.Connection, uid: int, res_key: str, delta: int) -> None:
        if res_key.startswith("mat:"):
            mk = res_key[4:]
            await conn.execute(
                "INSERT INTO user_materials (user_id, mat_key, amount) VALUES (?, ?, MAX(0, ?)) "
                "ON CONFLICT(user_id, mat_key) DO UPDATE SET amount = MAX(0, amount + ?)",
                (uid, mk, int(delta), int(delta)),
            )
        elif res_key == "xp_books":
            await conn.execute("UPDATE users SET xp_books = MAX(0, xp_books + ?) WHERE user_id = ?", (int(delta), uid))
        elif res_key == "trait_tokens":
            await conn.execute("UPDATE users SET trait_tokens = MAX(0, trait_tokens + ?) WHERE user_id = ?", (int(delta), uid))

    async def log_plaza_price(self, item_key: str, currency: str, unit_price: float) -> None:
        if not item_key or unit_price <= 0:
            return
        cur = "gems" if currency == "gems" else "coins"
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO plaza_price_log (item_key, currency, unit_price, created_at) VALUES (?, ?, ?, ?)",
                (str(item_key)[:120], cur, float(unit_price), int(time.time())),
            )
            await conn.execute(
                "DELETE FROM plaza_price_log WHERE id NOT IN (SELECT id FROM plaza_price_log ORDER BY id DESC LIMIT 500)"
            )
            await conn.commit()

    async def get_plaza_avg_prices(self, item_key: str, last_n: int = 20) -> Dict[str, Tuple[float, int]]:
        """Возвращает среднюю цену за 1 шт. и кол-во сделок по валютам: {'gems': (avg, cnt), 'coins': (avg, cnt)}."""
        out: Dict[str, Tuple[float, int]] = {}
        async with aiosqlite.connect(self.path) as conn:
            for cur in ("gems", "coins"):
                rows = await (await conn.execute(
                    "SELECT unit_price FROM plaza_price_log WHERE item_key = ? AND currency = ? ORDER BY id DESC LIMIT ?",
                    (item_key, cur, int(last_n)),
                )).fetchall()
                if rows:
                    vals = [float(r[0]) for r in rows if float(r[0]) > 0]
                    if vals:
                        out[cur] = (sum(vals) / len(vals), len(vals))
        return out

    async def get_card_avg_prices(self, card_id: int, card_name: str = "") -> Dict[str, Tuple[float, int]]:
        av = await self.get_plaza_avg_prices(f"card:{card_id}")
        if not av and card_name:
            av = await self.get_plaza_avg_prices(f"title:{card_name.strip().lower()}")
        return av

    async def list_plaza_res_booths(self, category: str = "all", seller_id: int = 0) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            q = (
                "SELECT b.*, u.full_name AS seller_name, u.username AS seller_username "
                "FROM plaza_res_booths b LEFT JOIN users u ON b.seller_id = u.user_id "
            )
            params: List[Any] = []
            if seller_id > 0:
                q += "WHERE b.seller_id = ? "
                params.append(seller_id)
            q += "ORDER BY b.created_at DESC, b.id DESC"
            rows = [dict(r) for r in await (await conn.execute(q, params)).fetchall()]
        if category in ("mat", "cons"):
            rows = [r for r in rows if PLAZA_RES_CATALOG.get(str(r["res_key"]), ("", "", ""))[2] == category]
        return rows

    async def get_plaza_res_booth(self, lot_id: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT b.*, u.full_name AS seller_name, u.username AS seller_username "
                "FROM plaza_res_booths b LEFT JOIN users u ON b.seller_id = u.user_id WHERE b.id = ?",
                (lot_id,),
            )).fetchone()
            return dict(r) if r else None

    async def create_plaza_res_booth(
        self, uid: int, res_key: str, qty: int, currency: str, price: int
    ) -> Tuple[bool, str, int]:
        """Атомарно списывает ресурс у игрока и выставляет его паком на стенде Плазы."""
        if res_key not in PLAZA_RES_CATALOG:
            return False, "Неизвестный ресурс.", 0
        qty = int(qty)
        price = int(price)
        cur = "gems" if currency == "gems" else "coins"
        if qty <= 0 or qty > 10000:
            return False, "Количество должно быть от 1 до 10 000.", 0
        if price <= 0 or price > 100_000_000:
            return False, "Цена должна быть больше 0.", 0

        min_w = max(0, cfg_int("plaza_min_wins"))
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(
                "SELECT wins, xp_books, trait_tokens FROM users WHERE user_id = ?", (uid,)
            )).fetchone()
            if not u:
                return False, "Игрок не найден.", 0
            if min_w > 0 and int(u["wins"] or 0) < min_w:
                return False, f"🛡 Выставлять товары на Трейд Плазу можно с {min_w} побед (у вас {int(u['wins'] or 0)})!", 0

            cnt_lots = (await (await conn.execute(
                "SELECT COUNT(*) FROM plaza_res_booths WHERE seller_id = ?", (uid,)
            )).fetchone())[0]
            if int(cnt_lots) >= PLAZA_RES_MAX_LOTS_PER_USER:
                return False, f"Достигнут лимит лотов ресурсов ({cnt_lots}/{PLAZA_RES_MAX_LOTS_PER_USER})! Снимите старый лот.", 0

            # Проверяем наличие ресурса
            if res_key.startswith("mat:"):
                mk = res_key[4:]
                mr = await (await conn.execute(
                    "SELECT amount FROM user_materials WHERE user_id = ? AND mat_key = ?", (uid, mk)
                )).fetchone()
                have = int(mr["amount"]) if mr else 0
            elif res_key == "xp_books":
                have = int(u["xp_books"] or 0)
            else:
                have = int(u["trait_tokens"] or 0)

            if have < qty:
                return False, f"Недостаточно {fmt_plaza_res(res_key, 1)}: у вас {have:,} шт., нужно {qty:,} шт.", 0

            await self._delta_user_res_conn(conn, uid, res_key, -qty)
            c = await conn.execute(
                "INSERT INTO plaza_res_booths (seller_id, res_key, qty, currency, price, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uid, res_key, qty, cur, price, int(time.time())),
            )
            lot_id = int(c.lastrowid)
            await conn.commit()

        cur_ico = "💎" if cur == "gems" else "💰"
        return True, f"✅ Выставлено на Плазу: {fmt_plaza_res(res_key, qty)} за {price:,} {cur_ico}!", lot_id

    async def cancel_plaza_res_booth(self, uid: int, lot_id: int) -> Tuple[bool, str]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            lot = await (await conn.execute(
                "SELECT * FROM plaza_res_booths WHERE id = ? AND seller_id = ?", (lot_id, uid)
            )).fetchone()
            if not lot:
                return False, "Лот не найден или уже куплен."
            await conn.execute("DELETE FROM plaza_res_booths WHERE id = ?", (lot_id,))
            await self._delta_user_res_conn(conn, uid, str(lot["res_key"]), int(lot["qty"]))
            await conn.commit()
            return True, f"🔙 Снято с продажи: возвращено {fmt_plaza_res(str(lot['res_key']), int(lot['qty']))}!"

    async def buy_plaza_res_booth(self, buyer_uid: int, lot_id: int) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        fee_pct = get_plaza_fee_pct_v50()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            lot = await (await conn.execute("SELECT * FROM plaza_res_booths WHERE id = ?", (lot_id,))).fetchone()
            if not lot:
                return False, "Лот уже куплен или снят с продажи.", None
            lot_d = dict(lot)
            if int(lot_d["seller_id"]) == buyer_uid:
                return False, "Нельзя купить собственный лот!", None
            col = "gems" if lot_d["currency"] == "gems" else "coins"
            cur_ico = "💎" if col == "gems" else "💰"
            price = int(lot_d["price"])
            bu = await (await conn.execute(f"SELECT {col}, full_name FROM users WHERE user_id = ?", (buyer_uid,))).fetchone()
            if not bu or int(bu[col]) < price:
                return False, f"Недостаточно средств! Нужно {price:,} {cur_ico} (у вас {int(bu[col]) if bu else 0:,} {cur_ico}).", None

            net_payout = max(1, int(round(price * (1.0 - fee_pct / 100.0))))
            await conn.execute(f"UPDATE users SET {col} = {col} - ? WHERE user_id = ?", (price, buyer_uid))
            await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (net_payout, int(lot_d["seller_id"])))
            await self._delta_user_res_conn(conn, buyer_uid, str(lot_d["res_key"]), int(lot_d["qty"]))
            await conn.execute("DELETE FROM plaza_res_booths WHERE id = ?", (lot_id,))
            await conn.commit()

        lot_d["cur_ico"] = cur_ico
        lot_d["net_payout"] = net_payout
        lot_d["fee_pct"] = fee_pct
        lot_d["item_title"] = fmt_plaza_res(str(lot_d["res_key"]), int(lot_d["qty"]))
        lot_d["buyer_name"] = str(bu["full_name"] or buyer_uid)
        return True, f"🎉 Куплено: {lot_d['item_title']} за {price:,} {cur_ico}!", lot_d

    async def get_coin_exchange_used(self, uid: int) -> Dict[str, int]:
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                "SELECT offer_key, cnt FROM coin_exchange_daily WHERE day_key = ? AND user_id = ?",
                (dkey, uid),
            )).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    async def use_coin_exchange(self, uid: int, offer_key: str) -> Tuple[bool, str]:
        """Ежедневный обменник монет v5.1 (5 лотов: Gems, Токены, Книги XP, Ящик материалов, Пыль)."""
        off = COIN_EXCHANGE_OFFERS.get(offer_key)
        if not off:
            return False, "Предложение не найдено."
        dkey = current_daily_key()
        cost = int(off["cost_coins"])
        lim = int(off["daily_limit"])
        rkind = str(off["rew_kind"])
        rqty = int(off["rew_qty"])
        extra_note = ""

        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            used_r = await (await conn.execute(
                "SELECT cnt FROM coin_exchange_daily WHERE day_key = ? AND user_id = ? AND offer_key = ?",
                (dkey, uid, offer_key),
            )).fetchone()
            used = int(used_r["cnt"]) if used_r else 0
            if used >= lim:
                return False, f"⏳ Дневной лимит этого обмена исчерпан ({used}/{lim}). Приходите завтра!"
            u = await (await conn.execute("SELECT coins FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not u or int(u["coins"]) < cost:
                return False, f"Недостаточно монет! Нужно {cost:,} 💰 (у вас {int(u['coins']) if u else 0:,} 💰)."

            await conn.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (cost, uid))
            if rkind == "gems":
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (rqty, uid))
            elif rkind == "tokens":
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens + ? WHERE user_id = ?", (rqty, uid))
            elif rkind == "xp_books":
                await conn.execute("UPDATE users SET xp_books = xp_books + ? WHERE user_id = ?", (rqty, uid))
            elif rkind == "dust":
                await conn.execute("UPDATE users SET dust = dust + ? WHERE user_id = ?", (rqty, uid))
            elif rkind == "matbox":
                rares = [random.choice(("laser", "jetpack", "speaker", "glasses", "claw")) for _ in range(2)]
                box_mats: Dict[str, int] = {"metal_plate": 15}
                for rk in rares:
                    box_mats[rk] = box_mats.get(rk, 0) + 1
                for mk, mq in box_mats.items():
                    await conn.execute(
                        "INSERT INTO user_materials (user_id, mat_key, amount) VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id, mat_key) DO UPDATE SET amount = amount + excluded.amount",
                        (uid, mk, mq),
                    )
                extra_note = f" ({format_materials_inline(box_mats)})"

            await conn.execute(
                "INSERT INTO coin_exchange_daily (day_key, user_id, offer_key, cnt) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(day_key, user_id, offer_key) DO UPDATE SET cnt = cnt + 1",
                (dkey, uid, offer_key),
            )
            await conn.commit()
        return True, f"💱 Обмен выполнен: {off['title']}{extra_note} ({used + 1}/{lim} за сегодня)!"



    # -------------------- 🤝 v5.0 ЭТАП 4: РЕФЕРАЛЬНАЯ СИСТЕМА --------------------

    async def register_referral(self, invitee_uid: int, inviter_uid: int) -> Tuple[bool, str]:
        """
        Привязывает нового игрока (0 побед/поражений/кубков) к пригласившему и выдаёт стартовый бонус.
        Защищена от самореферала, круговой привязки, повторного получения и бана рефералки.
        """
        if invitee_uid == inviter_uid or inviter_uid <= 0:
            return False, ""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            inviter = await (await conn.execute(
                "SELECT user_id, full_name, is_banned, ref_banned, referred_by FROM users WHERE user_id = ?",
                (inviter_uid,),
            )).fetchone()
            if not inviter or int(inviter["is_banned"] or 0) or int(inviter["ref_banned"] or 0):
                return False, ""
            if int(inviter["referred_by"] or 0) == invitee_uid:
                return False, ""

            invitee = await (await conn.execute(
                "SELECT user_id, wins, losses, trophies, referred_by FROM users WHERE user_id = ?",
                (invitee_uid,),
            )).fetchone()
            if not invitee:
                return False, ""
            if int(invitee["referred_by"] or 0) != 0:
                return False, ""
            if int(invitee["wins"] or 0) > 0 or int(invitee["losses"] or 0) > 0 or int(invitee["trophies"] or 0) > 0:
                return False, ""

            ex = await (await conn.execute(
                "SELECT 1 FROM referrals WHERE invitee_id = ?", (invitee_uid,)
            )).fetchone()
            if ex:
                return False, ""

            await conn.execute(
                "INSERT INTO referrals (invitee_id, inviter_id, created_at, activated, activated_at) VALUES (?, ?, ?, 0, 0)",
                (invitee_uid, inviter_uid, now),
            )
            await conn.execute(
                "UPDATE users SET referred_by = ?, coins = coins + ?, gems = gems + ?, xp_books = xp_books + ? WHERE user_id = ?",
                (
                    inviter_uid,
                    REF_FRIEND_START_BONUS["coins"],
                    REF_FRIEND_START_BONUS["gems"],
                    REF_FRIEND_START_BONUS["xp_books"],
                    invitee_uid,
                ),
            )
            await conn.commit()

        min_w = max(1, cfg_int("ref_min_wins"))
        inv_nm = esc(str(inviter["full_name"] or inviter_uid))
        return True, (
            f"🤝🎁 <b>ВЫ ПРИШЛИ ПО ПРИГЛАШЕНИЮ ОТ {inv_nm}!</b>\n"
            f"Вам начислен стартовый бонус: <b>+{REF_FRIEND_START_BONUS['coins']:,} 💰</b>, "
            f"<b>+{REF_FRIEND_START_BONUS['gems']} 💎</b> и <b>+{REF_FRIEND_START_BONUS['xp_books']} 📘 Книга XP</b>!\n"
            f"<i>Одержите {min_w} побед в боях, чтобы ваш друг тоже получил награду!</i>"
        )

    async def try_activate_referral_on_win(self, invitee_uid: int) -> Optional[Dict[str, Any]]:
        """
        Проверяет, достиг ли приглашённый игрок порога `ref_min_wins` побед.
        Атомарно активирует реферала и начисляет награду пригласившему.
        """
        min_w = max(1, cfg_int("ref_min_wins"))
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            ref = await (await conn.execute(
                "SELECT invitee_id, inviter_id, activated FROM referrals WHERE invitee_id = ?",
                (invitee_uid,),
            )).fetchone()
            if not ref or int(ref["activated"] or 0) == 1:
                return None
            iu = await (await conn.execute(
                "SELECT full_name, wins FROM users WHERE user_id = ?", (invitee_uid,)
            )).fetchone()
            if not iu or int(iu["wins"] or 0) < min_w:
                return None

            inviter_id = int(ref["inviter_id"])
            inviter = await (await conn.execute(
                "SELECT user_id, full_name, ref_banned, is_banned FROM users WHERE user_id = ?",
                (inviter_id,),
            )).fetchone()

            cur = await conn.execute(
                "UPDATE referrals SET activated = 1, activated_at = ? WHERE invitee_id = ? AND activated = 0",
                (now, invitee_uid),
            )
            if cur.rowcount <= 0:
                await conn.commit()
                return None

            if not inviter or int(inviter["ref_banned"] or 0) or int(inviter["is_banned"] or 0):
                await conn.commit()
                return None

            await conn.execute(
                "UPDATE users SET gems = gems + ?, trait_tokens = trait_tokens + ?, coins = coins + ? WHERE user_id = ?",
                (
                    REF_INVITER_ACTIVE_REWARD["gems"],
                    REF_INVITER_ACTIVE_REWARD["tokens"],
                    REF_INVITER_ACTIVE_REWARD["coins"],
                    inviter_id,
                ),
            )
            await conn.commit()

        bp_g, _, _ = await self.add_bp_xp(inviter_id, REF_INVITER_ACTIVE_REWARD["bp_xp"])
        return {
            "inviter_id": inviter_id,
            "invitee_name": str(iu["full_name"] or invitee_uid),
            "min_wins": min_w,
            "bp_gained": bp_g,
        }

    async def get_user_ref_summary(self, uid: int) -> Dict[str, Any]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(
                "SELECT referred_by, ref_banned, ref_milestones_json FROM users WHERE user_id = ?", (uid,)
            )).fetchone()
            tot = (await (await conn.execute(
                "SELECT COUNT(*) FROM referrals WHERE inviter_id = ?", (uid,)
            )).fetchone())[0]
            act = (await (await conn.execute(
                "SELECT COUNT(*) FROM referrals WHERE inviter_id = ? AND activated = 1", (uid,)
            )).fetchone())[0]
        claimed = set(parse_json_str_list(u["ref_milestones_json"] if u else "[]"))
        return {
            "total": int(tot or 0),
            "active": int(act or 0),
            "pending": max(0, int(tot or 0) - int(act or 0)),
            "referred_by": int(u["referred_by"] or 0) if u else 0,
            "ref_banned": bool(u["ref_banned"]) if u else False,
            "claimed": claimed,
        }

    async def list_user_referrals(self, inviter_uid: int, limit: int = 30) -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                """
                SELECT r.invitee_id, r.created_at, r.activated, r.activated_at,
                       u.full_name, u.username, u.wins, u.trophies
                FROM referrals r
                LEFT JOIN users u ON r.invitee_id = u.user_id
                WHERE r.inviter_id = ?
                ORDER BY r.activated DESC, r.created_at DESC
                LIMIT ?
                """,
                (inviter_uid, int(limit)),
            )).fetchall()
            return [dict(r) for r in rows]

    async def claim_ref_milestone(self, uid: int, mkey: str) -> Tuple[bool, str]:
        spec_tuple = next((m for m in REF_MILESTONES if m[1] == mkey), None)
        if not spec_tuple:
            return False, "Веха не найдена."
        need_act, _, _, spec = spec_tuple
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            u = await (await conn.execute(
                "SELECT ref_banned, ref_milestones_json, prestige_title, prestige_titles_json FROM users WHERE user_id = ?",
                (uid,),
            )).fetchone()
            if not u:
                return False, "Игрок не найден."
            if int(u["ref_banned"] or 0):
                return False, "🚫 Реферальная программа отключена на вашем аккаунте."
            claimed = parse_json_str_list(u["ref_milestones_json"])
            if mkey in claimed:
                return False, "Эта веха уже получена!"

            act_cnt = (await (await conn.execute(
                "SELECT COUNT(*) FROM referrals WHERE inviter_id = ? AND activated = 1", (uid,)
            )).fetchone())[0]
            if int(act_cnt or 0) < need_act:
                return False, f"Нужно {need_act} активных друзей (сейчас: {int(act_cnt or 0)}/{need_act})!"

            gems_add = int(spec.get("gems", 0))
            tok_add = int(spec.get("tokens", 0))
            books_add = int(spec.get("xp_books", 0))
            claimed.append(mkey)
            await conn.execute(
                "UPDATE users SET gems = gems + ?, trait_tokens = trait_tokens + ?, xp_books = xp_books + ?, ref_milestones_json = ? WHERE user_id = ?",
                (gems_add, tok_add, books_add, json.dumps(claimed), uid),
            )

            parts: List[str] = []
            if gems_add:
                parts.append(f"+{gems_add:,} 💎")
            if tok_add:
                parts.append(f"+{tok_add} 🧬")
            if books_add:
                parts.append(f"+{books_add} 📘")

            # Ваучер Геймпасса (5 друзей)
            if spec.get("voucher"):
                act_passes = {
                    r[0]
                    for r in await (await conn.execute(
                        "SELECT pass_key FROM user_active_passes WHERE user_id = ?", (uid,)
                    )).fetchall()
                }
                v_pool = [pk for pk in ("double_coins", "double_lucky", "open_25") if pk in GAMEPASSES]
                pick_pk = next((pk for pk in v_pool if pk not in act_passes), v_pool[0] if v_pool else "double_coins")
                await conn.execute(
                    "INSERT INTO gamepass_vouchers (user_id, pass_key, created_at) VALUES (?, ?, ?)",
                    (uid, pick_pk, now),
                )
                gp_lbl = GAMEPASSES.get(pick_pk, (pick_pk,))[0]
                parts.append(f"+1 🎫 Ваучер {gp_lbl}")

            # Титул «🤝 Амбассадор» (10 друзей)
            if spec.get("title"):
                tkey = str(spec["title"])
                tlbl = BP_SEASON_TITLES.get(tkey, "🤝 Амбассадор")
                owned_t = parse_json_str_list(u["prestige_titles_json"])
                cur_t = str(u["prestige_title"] or "")
                if tkey not in owned_t:
                    owned_t.append(tkey)
                new_t = cur_t if cur_t else tlbl
                await conn.execute(
                    "UPDATE users SET prestige_titles_json = ?, prestige_title = ? WHERE user_id = ?",
                    (json.dumps(owned_t), new_t, uid),
                )
                parts.append(f"🏷 Титул «{tlbl}»")

            # Эксклюзивный юнит (10 друзей)
            if spec.get("exclusive_card"):
                rcid = cfg_int("ref_reward_card_id")
                card = await (await conn.execute(
                    "SELECT id, name, rarity FROM cards WHERE id = ?", (rcid,)
                )).fetchone() if rcid > 0 else None
                if not card:
                    for rk in ("exclusive", "ethereal", "mythic"):
                        card = await (await conn.execute(
                            "SELECT id, name, rarity FROM cards WHERE LOWER(rarity) = ? AND COALESCE(hide_from_index, 0) = 0 ORDER BY id DESC LIMIT 1",
                            (rk,),
                        )).fetchone()
                        if card:
                            break
                if card:
                    rar = get_rarity(card["rarity"])
                    serial = 0
                    if rar.get("has_serial"):
                        srow = await (await conn.execute(
                            "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = 0",
                            (card["id"],),
                        )).fetchone()
                        serial = (srow[0] or 0) + 1
                    await conn.execute(
                        "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at, is_locked) "
                        "VALUES (?, ?, 1, 0, 0, 0, ?, 'none', '', '', 0, ?, 0)",
                        (uid, card["id"], serial, now),
                    )
                    await conn.execute(
                        "INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)",
                        (uid, card["id"]),
                    )
                    sn_s = f" [#{serial:04d}]" if serial else ""
                    parts.append(f"{rar['emoji']} {card['name']}{sn_s}")

            await conn.commit()
        return True, "🎉 Веха получена: " + ", ".join(parts) + "!"

    async def get_ref_admin_stats(self) -> Dict[str, Any]:
        async with aiosqlite.connect(self.path) as conn:
            tot = (await (await conn.execute("SELECT COUNT(*) FROM referrals")).fetchone())[0]
            act = (await (await conn.execute("SELECT COUNT(*) FROM referrals WHERE activated = 1")).fetchone())[0]
            banned = (await (await conn.execute("SELECT COUNT(*) FROM users WHERE COALESCE(ref_banned, 0) = 1")).fetchone())[0]
            top_rows = await (await conn.execute(
                """
                SELECT r.inviter_id AS user_id,
                       COUNT(*) AS total_refs,
                       SUM(CASE WHEN r.activated = 1 THEN 1 ELSE 0 END) AS active_refs,
                       u.full_name, u.username, u.ref_banned
                FROM referrals r
                LEFT JOIN users u ON r.inviter_id = u.user_id
                GROUP BY r.inviter_id
                ORDER BY active_refs DESC, total_refs DESC
                LIMIT 15
                """
            )).fetchall()
        top_list = [
            {
                "user_id": int(r[0]),
                "total": int(r[1] or 0),
                "active": int(r[2] or 0),
                "full_name": str(r[3] or r[0]),
                "username": str(r[4] or ""),
                "ref_banned": bool(r[5]),
            }
            for r in top_rows
        ]
        conv = (act / tot * 100.0) if tot > 0 else 0.0
        return {
            "total": int(tot or 0),
            "active": int(act or 0),
            "pending": max(0, int(tot or 0) - int(act or 0)),
            "conv_pct": conv,
            "banned": int(banned or 0),
            "top": top_list,
        }

    async def toggle_user_ref_ban(self, uid: int) -> Tuple[bool, int]:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT ref_banned FROM users WHERE user_id = ?", (uid,))).fetchone()
            if not r:
                return False, 0
            nxt = 0 if int(r[0] or 0) else 1
            await conn.execute("UPDATE users SET ref_banned = ? WHERE user_id = ?", (nxt, uid))
            await conn.commit()
            return True, nxt


    # -------------------- 🚀 v5.1: ИНДЕКС-БОНУСЫ, МУЛЬТИУДАЛЕНИЕ, КОЛЕСО, УВЕДОМЛЕНИЯ КРАФТА, ADMIN CRATE --------------------

    async def get_user_index_bonuses(self, uid: int) -> Dict[str, Any]:
        """Считает % заполнения Индекса и пассивные бонусы (25%/50%/75%/100%)."""
        async with aiosqlite.connect(self.path) as conn:
            tot = (await (await conn.execute(
                "SELECT COUNT(*) FROM cards WHERE COALESCE(hide_from_index, 0) = 0 AND LOWER(faction) != 'alliance'"
            )).fetchone())[0]
            own = (await (await conn.execute(
                "SELECT COUNT(*) FROM user_discovered d JOIN cards c ON d.card_id = c.id "
                "WHERE d.user_id = ? AND COALESCE(c.hide_from_index, 0) = 0 AND LOWER(c.faction) != 'alliance'",
                (uid,),
            )).fetchone())[0]
        total = max(1, int(tot or 0))
        owned = min(total, int(own or 0))
        pct = int(round((owned / total) * 100.0))
        # Автовыдача титула «📖 Мастер Индекса» при 100%
        if pct >= 100:
            async with aiosqlite.connect(self.path) as conn:
                r = await (await conn.execute("SELECT prestige_titles_json FROM users WHERE user_id = ?", (uid,))).fetchone()
                if r:
                    t_list = parse_json_str_list(r[0])
                    if "t_idx_master" not in t_list:
                        t_list.append("t_idx_master")
                        await conn.execute("UPDATE users SET prestige_titles_json = ? WHERE user_id = ?", (json.dumps(t_list), uid))
                        await conn.commit()
        return {
            "owned": owned,
            "total": total,
            "pct": pct,
            "coins_mult": 1.10 if pct >= 25 else 1.0,
            "luck_mult":  1.10 if pct >= 50 else 1.0,
            "stat_mult":  1.08 if pct >= 75 else 1.0,
            "loot_mult":  1.15 if pct >= 100 else 1.0,
        }

    async def multi_dispose_inv_items(self, uid: int, inv_ids: List[int], mode: str = "sell") -> Tuple[int, int]:
        """Атомарно продаёт (mode='sell') или переплавляет в ✨ Пыль (mode='dust') выбранные карты."""
        clean_ids = sorted({int(x) for x in inv_ids if int(x) > 0})
        if not clean_ids:
            return 0, 0
        ph = ",".join("?" for _ in clean_ids)
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                f"""
                SELECT i.id, i.is_shiny, i.is_infected, c.rarity
                FROM inventory i
                JOIN cards c ON i.card_id = c.id
                LEFT JOIN plaza_booths pb ON pb.item_type = 'card' AND pb.inv_id = i.id
                WHERE i.user_id = ?
                  AND i.id IN ({ph})
                  AND i.equip_slot = 0
                  AND COALESCE(i.is_locked, 0) = 0
                  AND pb.id IS NULL
                """,
                [uid, *clean_ids],
            )).fetchall()
            if not rows:
                return 0, 0
            valid_ids = [int(r["id"]) for r in rows]
            total = 0
            for r in rows:
                if mode == "dust":
                    total += calc_card_dust(dict(r))
                else:
                    total += get_unit_sell_price(str(r["rarity"]))
            ph2 = ",".join("?" for _ in valid_ids)
            await conn.execute(f"DELETE FROM inventory WHERE id IN ({ph2}) AND user_id = ?", [*valid_ids, uid])
            col = "dust" if mode == "dust" else "coins"
            await conn.execute(f"UPDATE users SET {col} = {col} + ? WHERE user_id = ?", (total, uid))
            await conn.commit()
            return len(valid_ids), total

    async def pop_ready_unnotified_crafts(self) -> List[Dict[str, Any]]:
        """Возвращает завершившиеся крафты, по которым ещё не отправлялось ЛС-уведомление."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = [dict(r) for r in await (await conn.execute(
                "SELECT id, user_id, recipe_key FROM craft_jobs WHERE claimed = 0 AND COALESCE(notified, 0) = 0 AND finish_at <= ? LIMIT 30",
                (now,),
            )).fetchall()]
            if rows:
                ids = [int(r["id"]) for r in rows]
                ph = ",".join("?" for _ in ids)
                await conn.execute(f"UPDATE craft_jobs SET notified = 1 WHERE id IN ({ph})", ids)
                await conn.commit()
            return rows

    async def get_wheel_daily_state(self, uid: int) -> Tuple[bool, int]:
        """Возвращает (free_used, paid_used) за сегодня."""
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT free_used, paid_used FROM wheel_daily WHERE day_key = ? AND user_id = ?",
                (dkey, uid),
            )).fetchone()
            return (bool(r[0]), int(r[1])) if r else (False, 0)

    async def spin_wheel_v51(self, uid: int, kind: str = "free") -> Tuple[bool, str]:
        """Выполняет 1 крутку Колеса Удачи (бесплатную или платную) с начислением приза."""
        dkey = current_daily_key()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT free_used, paid_used FROM wheel_daily WHERE day_key = ? AND user_id = ?",
                (dkey, uid),
            )).fetchone()
            f_used = int(r["free_used"]) if r else 0
            p_used = int(r["paid_used"]) if r else 0

            cost_coins = 0
            if kind == "free":
                if f_used >= 1:
                    return False, "⏳ Бесплатная крутка на сегодня уже использована!"
                f_used = 1
            else:
                if p_used >= len(WHEEL_PAID_COSTS_V51):
                    return False, "⏳ Все платные крутки на сегодня исчерпаны! Приходите завтра."
                cost_coins = WHEEL_PAID_COSTS_V51[p_used]
                u = await (await conn.execute("SELECT coins FROM users WHERE user_id = ?", (uid,))).fetchone()
                if not u or int(u["coins"]) < cost_coins:
                    return False, f"Недостаточно монет! Нужно {cost_coins:,} 💰 (у вас {int(u['coins']) if u else 0:,} 💰)."
                await conn.execute("UPDATE users SET coins = coins - ? WHERE user_id = ?", (cost_coins, uid))
                p_used += 1

            weights = [x[1] for x in WHEEL_SECTORS_V51]
            _, _, rkind, val, title = random.choices(WHEEL_SECTORS_V51, weights=weights, k=1)[0]
            extra_s = ""

            if rkind == "coins":
                await conn.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (val, uid))
            elif rkind == "gems":
                await conn.execute("UPDATE users SET gems = gems + ? WHERE user_id = ?", (val, uid))
            elif rkind == "tokens":
                await conn.execute("UPDATE users SET trait_tokens = trait_tokens + ? WHERE user_id = ?", (val, uid))
            elif rkind == "xp_books":
                await conn.execute("UPDATE users SET xp_books = xp_books + ? WHERE user_id = ?", (val, uid))
            elif rkind == "jackpot":
                await conn.execute("UPDATE users SET gems = gems + 400, trait_tokens = trait_tokens + 10 WHERE user_id = ?", (uid,))
            elif rkind == "matbox":
                rares = [random.choice(("laser", "jetpack", "speaker", "glasses", "claw")) for _ in range(2)]
                b_mats: Dict[str, int] = {"metal_plate": 15}
                for rk in rares:
                    b_mats[rk] = b_mats.get(rk, 0) + 1
                for mk, mq in b_mats.items():
                    await conn.execute(
                        "INSERT INTO user_materials (user_id, mat_key, amount) VALUES (?, ?, ?) "
                        "ON CONFLICT(user_id, mat_key) DO UPDATE SET amount = amount + excluded.amount",
                        (uid, mk, mq),
                    )
                extra_s = f"\n📦 Внутри: {format_materials_inline(b_mats)}"

            await conn.execute(
                "INSERT INTO wheel_daily (day_key, user_id, free_used, paid_used) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(day_key, user_id) DO UPDATE SET free_used = excluded.free_used, paid_used = excluded.paid_used",
                (dkey, uid, f_used, p_used),
            )
            await conn.commit()
        return True, f"🎡 Колесо остановилось: {title}!{extra_s}"

    async def ensure_admin_overlord_card(self) -> int:
        """Гарантирует наличие эксклюзивной карты Admin Glitch Overlord в таблице cards."""
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1",
                (ADMIN_GLITCH_OVERLORD_SPEC["name"],),
            )).fetchone()
            if r:
                return int(r[0])
            sp = ADMIN_GLITCH_OVERLORD_SPEC
            cur = await conn.execute(
                """
                INSERT INTO cards (
                    name, faction, rarity, class_type, hp, atk,
                    booster_dmg_mult, booster_hp_mult, hide_from_ai, hide_from_index, description, photo_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '')
                """,
                (
                    sp["name"], sp["faction"], sp["rarity"], sp["class_type"],
                    sp["hp"], sp["atk"], sp["booster_dmg_mult"], sp["booster_hp_mult"],
                    sp["hide_from_ai"], sp["hide_from_index"], sp["description"],
                ),
            )
            await conn.commit()
            return int(cur.lastrowid)

    async def get_admin_crate_used(self, uid: int) -> int:
        sess = cfg_str("ab_crate_session") or "s0"
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute(
                "SELECT used FROM admin_crate_opens WHERE session_id = ? AND user_id = ?",
                (sess, uid),
            )).fetchone()
            return int(r[0]) if r else 0

    async def open_admin_crate_v51(self, uid: int, qty: int = 1) -> Tuple[bool, str, List[str], int]:
        """Открывает лимитный ⚡ Admin Crate (x1..x5) с повышенным шансом ✨ Shiny."""
        ab = get_active_abuse_boosts()
        if not ab["crate_open"]:
            return False, "⏳ Admin Crate сейчас закрыт!", [], 0
        await self.ensure_admin_overlord_card()
        sess = cfg_str("ab_crate_session") or "s0"
        lim = max(1, cfg_int("ab_crate_limit"))
        price_unit = max(0, cfg_int("ab_crate_price"))
        cur_type = "coins" if cfg_str("ab_crate_cur") == "coins" else "gems"
        cur_ico = "💰" if cur_type == "coins" else "💎"

        used_now = await self.get_admin_crate_used(uid)
        avail = max(0, lim - used_now)
        n = min(max(1, int(qty)), avail)
        if n <= 0:
            return False, f"⏳ Ваш лимит в этом Admin Abuse исчерпан ({used_now}/{lim})!", [], 0

        tot_cost = price_unit * n
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            if tot_cost > 0:
                u = await (await conn.execute(f"SELECT {cur_type} FROM users WHERE user_id = ?", (uid,))).fetchone()
                if not u or int(u[cur_type]) < tot_cost:
                    return False, f"Недостаточно средств! Нужно {tot_cost:,} {cur_ico} (у вас {int(u[cur_type]) if u else 0:,} {cur_ico}).", [], 0
                await conn.execute(f"UPDATE users SET {cur_type} = {cur_type} - ? WHERE user_id = ?", (tot_cost, uid))

            # Собираем реальные карты из БД по ADMIN_CRATE_SPEC_V51
            pool: List[Tuple[Dict[str, Any], float]] = []
            for cname, w in ADMIN_CRATE_SPEC_V51:
                cr = await (await conn.execute(
                    "SELECT id, name, rarity FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (cname,)
                )).fetchone()
                if cr:
                    pool.append((dict(cr), float(w)))
            if not pool:
                return False, "Пул Admin Crate пуст!", [], 0

            shiny_ch = min(50.0, 5.0 * ab["shiny"])
            counts: Dict[str, int] = {}
            sh_cnt = 0
            weights = [w for _, w in pool]

            for _ in range(n):
                card = random.choices([c for c, _ in pool], weights=weights, k=1)[0]
                sh = 1 if (random.random() * 100.0) < shiny_ch else 0
                if sh:
                    sh_cnt += 1
                rar = get_rarity(card["rarity"])
                serial = 0
                if rar.get("has_serial"):
                    srow = await (await conn.execute(
                        "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?",
                        (card["id"], sh),
                    )).fetchone()
                    serial = (srow[0] or 0) + 1
                await conn.execute(
                    "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at, is_locked) "
                    "VALUES (?, ?, 1, 0, ?, 0, ?, 'none', '', '', 0, ?, 0)",
                    (uid, card["id"], sh, serial, now),
                )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, card["id"]))
                key_lbl = f"{rar['emoji']} <b>{esc(card['name'])}</b>" + (" ✨" if sh else "")
                counts[key_lbl] = counts.get(key_lbl, 0) + 1

            await conn.execute(
                "INSERT INTO admin_crate_opens (session_id, user_id, used) VALUES (?, ?, ?) "
                "ON CONFLICT(session_id, user_id) DO UPDATE SET used = used + excluded.used",
                (sess, uid, n),
            )
            await conn.commit()

        lines = [f"• {lbl} ×{cnt}" for lbl, cnt in counts.items()]
        return True, f"⚡ Открыто Admin Crate ×{n}!", lines, sh_cnt

    async def get_online_uids_v51(self, min_wins: int = 5) -> List[int]:
        """Возвращает user_id активных игроков за последние 10 минут (с фильтром от твинков)."""
        now_m = time.monotonic()
        active_ids = [int(u) for u, ts in list(self.ctx.last_active_ts.items()) if (now_m - ts) <= PLAYING_WINDOW_SEC]
        if not active_ids:
            return []
        ph = ",".join("?" for _ in active_ids)
        async with aiosqlite.connect(self.path) as conn:
            rows = await (await conn.execute(
                f"SELECT user_id FROM users WHERE user_id IN ({ph}) AND is_banned = 0 AND wins >= ?",
                [*active_ids, int(min_wins)],
            )).fetchall()
            return [int(r[0]) for r in rows]

    async def spawn_admin_abuse_merchant(self, dur_min: int = 10, disc_pct: int = 75) -> int:
        """Мгновенно создаёт визит Странствующего Торговца со скидкой 75%."""
        now = int(time.time())
        ends = now + max(1, int(dur_min)) * 60
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("UPDATE merchant_visits SET active = 0 WHERE active = 1")
            crates = [dict(r) for r in await (await conn.execute(
                "SELECT id, name, currency_id, price FROM crates WHERE active = 1 ORDER BY price DESC LIMIT 4"
            )).fetchall()]
            items: List[Dict[str, Any]] = []
            for idx, cr in enumerate(crates[:2], 1):
                orig = int(cr["price"])
                pr = max(1, int(round(orig * (1.0 - disc_pct / 100.0))))
                items.append({
                    "slot": f"crate_{idx}", "kind": "crate", "type": "crate",
                    "title": cr["name"], "crate_id": int(cr["id"]),
                    "currency_id": int(cr["currency_id"]),
                    "currency": "gems" if int(cr["currency_id"]) == -1 else "coins",
                    "discount": disc_pct, "orig_price": orig, "price": pr,
                    "user_limit": 25, "global_stock": -1,
                })
            items.extend([
                {"slot": "tokens_pack", "kind": "trait_tokens", "type": "trait_tokens", "title": "🧬 5x Токенов трейтов (-60%)", "qty": 5, "currency": "gems", "price": 50, "user_limit": 3, "global_stock": -1},
                {"slot": "elite_par", "kind": "parasite", "type": "parasite", "title": "💎 5x Элит. Паразит (-75%)", "p_key": "elite", "qty": 5, "currency": "coins", "price": 500, "user_limit": 3, "global_stock": -1},
                {"slot": "coin_to_gem", "kind": "gems", "type": "gems", "title": "💱 100 💎 Gems за монеты", "qty": 100, "currency": "coins", "price": 2500, "user_limit": 3, "global_stock": -1},
            ])
            cur = await conn.execute(
                "INSERT INTO merchant_visits (starts_at, ends_at, items_json, active) VALUES (?, ?, ?, 1)",
                (now, ends, json.dumps(items, ensure_ascii=False)),
            )
            vid = int(cur.lastrowid)
            await conn.commit()
            return vid

    async def spawn_admin_abuse_boss(self, dur_min: int = 15) -> Tuple[int, str]:
        """Спавнит быстрого Admin World Boss (если нет активного) и включает 5-секундный КД."""
        now = int(time.time())
        cid = await self.ensure_admin_overlord_card()
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            ex = await (await conn.execute(
                "SELECT id, card_id FROM world_boss WHERE active = 1 LIMIT 1"
            )).fetchone()
            if ex:
                c = await (await conn.execute("SELECT name FROM cards WHERE id = ?", (ex["card_id"],))).fetchone()
                return int(ex["id"]), str(c["name"] if c else "World Boss")
            max_hp = 2_500_000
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
                VALUES (?, ?, ?, 1, ?, 'Stun', 0, 0, 0, 0, 0, '[]', ?, 3000, 2000, 1200, 150, 100, 70, 800, 50, 20.0, 'active', '[]')
                """,
                (cid, max_hp, max_hp, now, now + max(10, int(dur_min)) * 60),
            )
            bid = int(cur.lastrowid)
            await conn.commit()
            return bid, ADMIN_GLITCH_OVERLORD_SPEC["name"]


    # -------------------- 🎄 v5.2: НОВОГОДНИЙ ИВЕНТ И АВТОЗАВЕРШЕНИЕ BUG EVENT --------------------




    async def add_candy_canes(self, uid: int, delta: int) -> int:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO xmas_progress (user_id, candy_canes, cleared_json, crate_opens) VALUES (?, MAX(0, ?), '[]', 0) "
                "ON CONFLICT(user_id) DO UPDATE SET candy_canes = MAX(0, candy_canes + ?)",
                (uid, int(delta), int(delta)),
            )
            await conn.commit()
            r = await (await conn.execute("SELECT candy_canes FROM xmas_progress WHERE user_id = ?", (uid,))).fetchone()
            return int(r[0]) if r else 0

    async def mark_xmas_stage_cleared(self, uid: int, diff: str) -> bool:
        """Отмечает прохождение этапа и возвращает True, если это первая победа игрока на этом этапе."""
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT cleared_json FROM xmas_progress WHERE user_id = ?", (uid,))).fetchone()
            arr = parse_json_str_list(r[0] if r else "[]")
            is_first = diff not in arr
            if is_first:
                arr.append(diff)
                await conn.execute(
                    "INSERT INTO xmas_progress (user_id, candy_canes, cleared_json, crate_opens) VALUES (?, 0, ?, 0) "
                    "ON CONFLICT(user_id) DO UPDATE SET cleared_json = excluded.cleared_json",
                    (uid, json.dumps(arr)),
                )
                await conn.commit()
            return is_first


    async def open_christmas_crate(self, uid: int, qty: int = 1) -> Tuple[bool, str, List[str], int]:
        """Открывает 🎁 Christmas Crate (x1 / x3 / x10 за 1 000 🍬 Candy Canes за штуку)."""
        qty = 10 if qty >= 10 else (3 if qty >= 3 else 1)
        u = await self.get_user(uid)
        tb = get_user_tree_bonuses(u)
        unit_cost = apply_tree_discount(XMAS_CRATE_COST, tb["cost_disc_pct"])
        tot_cost = unit_cost * qty

        st = await self.get_xmas_state(uid)
        if st["candy"] < tot_cost:
            return False, f"Недостаточно конфет! Нужно {tot_cost:,} 🍬 (у вас {st['candy']:,} 🍬).", [], 0

        await self.add_candy_canes(uid, -tot_cost)
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute("UPDATE xmas_progress SET crate_opens = crate_opens + ? WHERE user_id = ?", (qty, uid))
            await conn.commit()

        # Учитываем удачу Дерева навыков для редких юнитов (19% / 0.95% / 0.05%)
        luck = float(tb["luck"])
        w_pool = []
        for cname, base_w, rk in XMAS_CRATE_DROPS:
            w = base_w * (luck if rk in ("legendary", "mythic", "ethereal") else 1.0)
            w_pool.append((cname, w))
        names = [x[0] for x in w_pool]
        weights = [x[1] for x in w_pool]

        counts: Dict[str, int] = {}
        sh_cnt = 0
        for _ in range(qty):
            picked = random.choices(names, weights=weights, k=1)[0]
            card, sh, sn = await self.give_xmas_card_by_name(uid, picked, is_infected=0)
            if not card:
                continue
            if sh:
                sh_cnt += 1
            r_ico = get_rarity(card["rarity"])["emoji"]
            sn_s = f" [#{sn:04d}]" if sn else ""
            lbl = f"{r_ico} <b>{esc(card['name'])}</b>{sn_s}{' ✨' if sh else ''}"
            counts[lbl] = counts.get(lbl, 0) + 1

        lines = [f"• {lbl} ×{cnt}" for lbl, cnt in counts.items()]
        return True, f"🎁 Открыто Christmas Crate ×{qty} (-{tot_cost:,} 🍬)!", lines, sh_cnt


    # -------------------- 🎄 v6.0: МЕТОДЫ НОВОГОДНЕГО ИВЕНТА (РЕЖИМ + КРЕЙТ + АВТОФИНИШ BUG EVENT) --------------------

    async def ensure_v52_xmas_content(self) -> None:
        """Идемпотентно создаёт таблицу xmas_progress, 7 новогодних карт, запись v6.0 и таймер Bug Event."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS xmas_progress (
                    user_id INTEGER PRIMARY KEY,
                    candy_canes INTEGER DEFAULT 0,
                    cleared_json TEXT DEFAULT '[]',
                    crate_opens INTEGER DEFAULT 0,
                    wins INTEGER DEFAULT 0
                )
                """
            )
            xp_cols = {r[1] for r in await (await conn.execute("PRAGMA table_info(xmas_progress)")).fetchall()}
            if "wins" not in xp_cols:
                await conn.execute("ALTER TABLE xmas_progress ADD COLUMN wins INTEGER DEFAULT 0")

            for sp in XMAS_CARDS_SPEC:
                row = await (await conn.execute(
                    "SELECT id FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (sp["name"],)
                )).fetchone()
                if row:
                    await conn.execute(
                        """
                        UPDATE cards
                           SET faction = ?, rarity = ?, class_type = ?, hp = ?, atk = ?,
                               booster_dmg_mult = ?, booster_hp_mult = ?,
                               hide_from_ai = ?, hide_from_index = ?, description = ?
                         WHERE id = ?
                        """,
                        (
                            sp["faction"], sp["rarity"], sp["class_type"], int(sp["hp"]), int(sp["atk"]),
                            float(sp["booster_dmg_mult"]), float(sp["booster_hp_mult"]),
                            int(sp["hide_from_ai"]), int(sp["hide_from_index"]), sp["description"],
                            int(row["id"]),
                        ),
                    )
                else:
                    await conn.execute(
                        """
                        INSERT INTO cards (
                            name, faction, rarity, class_type, hp, atk,
                            booster_dmg_mult, booster_hp_mult, hide_from_ai, hide_from_index, description, photo_id
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '')
                        """,
                        (
                            sp["name"], sp["faction"], sp["rarity"], sp["class_type"], int(sp["hp"]), int(sp["atk"]),
                            float(sp["booster_dmg_mult"]), float(sp["booster_hp_mult"]),
                            int(sp["hide_from_ai"]), int(sp["hide_from_index"]), sp["description"],
                        ),
                    )

            # Запись v6.0 в update_logs
            await conn.execute("DELETE FROM update_logs WHERE LOWER(version) = 'v5.2'")
            v_ver, v_title, v_body = V60_XMAS_LOG_ENTRY
            ex_l = await (await conn.execute(
                "SELECT id FROM update_logs WHERE LOWER(version) = LOWER(?) LIMIT 1", (v_ver,)
            )).fetchone()
            if ex_l:
                await conn.execute(
                    "UPDATE update_logs SET title = ?, body = ? WHERE id = ?",
                    (v_title, v_body, int(ex_l["id"])),
                )
            else:
                await conn.execute(
                    "INSERT INTO update_logs (version, title, body, created_at) VALUES (?, ?, ?, ?)",
                    (v_ver, v_title, v_body, now),
                )

            # Таймер 24ч для автозавершения Bug Event
            be_done = await (await conn.execute("SELECT value FROM settings WHERE key = 'bug_event_ended'")).fetchone()
            be_end = await (await conn.execute("SELECT value FROM settings WHERE key = 'bug_event_ends_at'")).fetchone()
            if (not be_done or str(be_done["value"]) != "1") and (not be_end or int(float(be_end["value"] or 0)) <= 0):
                ends_at = str(now + 86400)
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bug_event_ends_at', ?)", (ends_at,))
                await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bug_event_ended', '0')")

            await conn.commit()
        if hasattr(self, "reload_settings"):
            await self.reload_settings()

    async def finish_bug_event_auto(self) -> bool:
        """Закрывает только Bug Event (in_event_mode = 1), не трогая Новогодний ивент (in_event_mode = 2)."""
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT value FROM settings WHERE key = 'bug_event_ended'")).fetchone()
            if r and str(r[0]) == "1":
                return False
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bug_event_ended', '1')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('tg_event_active', '0')")
            await conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('bug_chance_pct', '0')")
            await conn.execute("UPDATE crates SET active = 0 WHERE LOWER(name) LIKE '%bug crate%'")
            await conn.execute("UPDATE users SET in_event_mode = 0 WHERE in_event_mode = 1")
            await conn.commit()
        if hasattr(self, "reload_settings"):
            await self.reload_settings()
        return True

    async def get_xmas_state(self, uid: int) -> Dict[str, Any]:
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            r = await (await conn.execute(
                "SELECT candy_canes, cleared_json, crate_opens, wins FROM xmas_progress WHERE user_id = ?", (uid,)
            )).fetchone()
            if not r:
                return {"candy": 0, "cleared": set(), "opens": 0, "wins": 0}
            return {
                "candy": int(r["candy_canes"] or 0),
                "cleared": set(parse_json_str_list(r["cleared_json"])),
                "opens": int(r["crate_opens"] or 0),
                "wins": int(r["wins"] or 0),
            }

    async def add_xmas_candy(self, uid: int, delta: int, win_inc: int = 0) -> int:
        async with aiosqlite.connect(self.path) as conn:
            await conn.execute(
                "INSERT INTO xmas_progress (user_id, candy_canes, cleared_json, crate_opens, wins) "
                "VALUES (?, MAX(0, ?), '[]', 0, MAX(0, ?)) "
                "ON CONFLICT(user_id) DO UPDATE SET candy_canes = MAX(0, candy_canes + ?), wins = wins + MAX(0, ?)",
                (uid, int(delta), int(win_inc), int(delta), int(win_inc)),
            )
            r = await (await conn.execute("SELECT candy_canes FROM xmas_progress WHERE user_id = ?", (uid,))).fetchone()
            await conn.commit()
            return int(r[0]) if r else 0

    async def mark_xmas_cleared(self, uid: int, stage_key: str) -> None:
        async with aiosqlite.connect(self.path) as conn:
            r = await (await conn.execute("SELECT cleared_json FROM xmas_progress WHERE user_id = ?", (uid,))).fetchone()
            cur = parse_json_str_list(r[0] if r else "[]")
            if stage_key not in cur:
                cur.append(stage_key)
                await conn.execute(
                    "INSERT INTO xmas_progress (user_id, candy_canes, cleared_json, crate_opens, wins) "
                    "VALUES (?, 0, ?, 0, 0) "
                    "ON CONFLICT(user_id) DO UPDATE SET cleared_json = excluded.cleared_json",
                    (uid, json.dumps(cur)),
                )
                await conn.commit()

    async def add_xmas_deck_xp(self, uid: int, xp_gain: int) -> None:
        """Начисляет опыт экипированным картам игрока после новогодней катки (до MAX_CARD_LEVEL)."""
        if xp_gain <= 0:
            return
        max_lvl = int(globals().get("MAX_CARD_LEVEL", 50) or 50)
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            rows = await (await conn.execute(
                "SELECT id, level, xp FROM inventory WHERE user_id = ? AND equip_slot > 0", (uid,)
            )).fetchall()
            for r in rows:
                lvl = int(r["level"] or 1)
                xp = float(r["xp"] or 0.0) + float(xp_gain)
                while lvl < max_lvl:
                    need = float(100 + lvl * 80)
                    if xp >= need:
                        xp -= need
                        lvl += 1
                    else:
                        break
                if lvl >= max_lvl:
                    xp = 0.0
                await conn.execute("UPDATE inventory SET level = ?, xp = ? WHERE id = ?", (lvl, xp, int(r["id"])))
            await conn.commit()

    async def give_xmas_card_by_name(self, uid: int, card_name: str, shiny_mult: float = 1.0) -> Optional[Dict[str, Any]]:
        """Выдаёт новогоднюю карту по имени (с серийником для Ethereal и записью в Индекс)."""
        now = int(time.time())
        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            c = await (await conn.execute(
                "SELECT id, name, rarity FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (card_name,)
            )).fetchone()
            if not c:
                return None
            sh = 0
            rs_fn = globals().get("roll_shiny")
            if callable(rs_fn):
                try:
                    sh = 1 if rs_fn() else 0
                except Exception:
                    sh = 0
            rar = get_rarity(c["rarity"])
            serial = 0
            if rar.get("has_serial"):
                srow = await (await conn.execute(
                    "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?",
                    (c["id"], sh),
                )).fetchone()
                serial = (srow[0] or 0) + 1
            await conn.execute(
                "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at, is_locked) "
                "VALUES (?, ?, 1, 0, ?, ?, ?, 'none', '', '', 0, ?, 0)",
                (uid, int(c["id"]), sh, 1 if "infected" in str(c["name"]).lower() else 0, serial, now),
            )
            await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, int(c["id"])))
            await conn.commit()
            return {"id": int(c["id"]), "name": str(c["name"]), "rarity": str(c["rarity"]), "is_shiny": sh, "serial": serial}

    async def open_xmas_crate(self, uid: int, qty: int = 1) -> Tuple[bool, str, List[str], int]:
        """Атомарно открывает Christmas Crate (1x / 3x / 10x) за Candy Canes 🍬 с учётом удачи игрока."""
        qty = 10 if int(qty) >= 10 else (3 if int(qty) >= 3 else 1)
        tot_cost = XMAS_CRATE_UNIT_COST * qty
        now = int(time.time())

        u = await self.get_user(uid)
        if not u:
            return False, "Игрок не найден.", [], 0

        # Учёт удачи игрока (дерево, индекс, геймпасс, Admin Abuse)
        luck_mult = 1.0
        try:
            tb = get_user_tree_bonuses(u)
            luck_mult *= float(tb.get("luck", 1.0))
        except Exception:
            pass
        if hasattr(self, "get_user_index_bonuses"):
            try:
                luck_mult *= float((await self.get_user_index_bonuses(uid)).get("luck_mult", 1.0))
            except Exception:
                pass
        ab_fn = globals().get("get_active_abuse_boosts")
        if callable(ab_fn):
            try:
                luck_mult *= float(ab_fn().get("luck", 1.0))
            except Exception:
                pass

        async with aiosqlite.connect(self.path) as conn:
            conn.row_factory = aiosqlite.Row
            # Проверка пасса double_lucky
            dl = await (await conn.execute(
                "SELECT 1 FROM user_active_passes WHERE user_id = ? AND pass_key = 'double_lucky'", (uid,)
            )).fetchone()
            if dl:
                luck_mult *= 2.0

            xp = await (await conn.execute(
                "SELECT candy_canes FROM xmas_progress WHERE user_id = ?", (uid,)
            )).fetchone()
            have = int(xp["candy_canes"]) if xp else 0
            if have < tot_cost:
                return False, f"Недостаточно конфет! Нужно {tot_cost:,} 🍬 (у вас {have:,} 🍬).", [], 0

            pool: List[Tuple[Dict[str, Any], float]] = []
            for cname, base_w in XMAS_CRATE_DROPS:
                cr = await (await conn.execute(
                    "SELECT id, name, rarity FROM cards WHERE LOWER(name) = LOWER(?) LIMIT 1", (cname,)
                )).fetchone()
                if cr:
                    eff_w = float(base_w) * (min(3.5, luck_mult) if str(cr["rarity"]).lower() in ("legendary", "mythic", "ethereal") else 1.0)
                    pool.append((dict(cr), eff_w))
            if not pool:
                return False, "Christmas Crate пуст — перезапустите бота.", [], 0

            await conn.execute(
                "UPDATE xmas_progress SET candy_canes = candy_canes - ?, crate_opens = crate_opens + ? WHERE user_id = ?",
                (tot_cost, qty, uid),
            )

            cards_only = [c for c, _ in pool]
            weights = [w for _, w in pool]
            rs_fn = globals().get("roll_shiny")
            counts: Dict[str, int] = {}
            sh_cnt = 0

            for _ in range(qty):
                card = random.choices(cards_only, weights=weights, k=1)[0]
                sh = 0
                if callable(rs_fn):
                    try:
                        sh = 1 if rs_fn() else 0
                    except Exception:
                        sh = 0
                if sh:
                    sh_cnt += 1
                rar = get_rarity(card["rarity"])
                serial = 0
                if rar.get("has_serial"):
                    srow = await (await conn.execute(
                        "SELECT COALESCE(MAX(serial_number), 0) FROM inventory WHERE card_id = ? AND is_shiny = ?",
                        (card["id"], sh),
                    )).fetchone()
                    serial = (srow[0] or 0) + 1
                await conn.execute(
                    "INSERT INTO inventory (user_id, card_id, level, xp, is_shiny, is_infected, serial_number, sign_type, signed_by, trait, equip_slot, acquired_at, is_locked) "
                    "VALUES (?, ?, 1, 0, ?, 0, ?, 'none', '', '', 0, ?, 0)",
                    (uid, int(card["id"]), sh, serial, now),
                )
                await conn.execute("INSERT OR IGNORE INTO user_discovered (user_id, card_id) VALUES (?, ?)", (uid, int(card["id"])))
                sn_s = f" [#{serial:04d}]" if serial else ""
                lbl = f"{rar['emoji']} <b>{esc(card['name'])}</b>{sn_s}" + (" ✨" if sh else "")
                counts[lbl] = counts.get(lbl, 0) + 1

            await conn.commit()

        lines = [f"• {lbl} ×{cnt}" for lbl, cnt in counts.items()]
        return True, f"🎁 Открыто Christmas Crate ×{qty} (-{tot_cost:,} 🍬)!", lines, sh_cnt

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
