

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
    BotCommand(command="crafts", description="Мастерская Крафтов (7 рецептов и материалы)"),
    BotCommand(command="exchange", description="Ежедневный обменник монет на 💎 и 🧬"),
    BotCommand(command="ref", description="Реферальная программа (друзья и награды)"),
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


_orig_roll_shiny = roll_shiny


def roll_shiny(*args, **kwargs) -> int:
    if _orig_roll_shiny(*args, **kwargs):
        return 1
    _suid = CURRENT_USER_ID.get()
    if _suid and get_shadow_cached(_suid).get('luck'):
        _base_sh = cfg_float('shiny_chance_pct')
        return 1 if (random.random() * 100.0) < min(100.0, _base_sh * 9.0) else 0
    return 0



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


def calc_card_stats(
    item: Dict[str, Any],
    clan_stat_mult: float = 1.0,
    tree_atk_mult: float = 1.0,
    tree_hp_mult: float = 1.0,
) -> Dict[str, Any]:
    """Считает статы карты с учётом уровня, Shiny, Infected, Сигны, Трейта, Клана и веток Дерева 2.0."""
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

    hp = max(1, int(round(item["hp"] * lvl_hp_mult * sh_mult * inf_mult * sgn_mult * tr_hp_mult * clan_stat_mult * tree_hp_mult)))
    atk = max(1, int(round(item["atk"] * lvl_atk_mult * sh_mult * inf_mult * sgn_mult * tr_atk_mult * clan_stat_mult * tree_atk_mult)))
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
        "stunned": False,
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


def build_player_unit(
    item: Dict[str, Any],
    hp_mult: float = 1.0,
    clan_stat_mult: float = 1.0,
    tree_atk_mult: float = 1.0,
    tree_hp_mult: float = 1.0,
) -> Dict[str, Any]:
    st = calc_card_stats(item, clan_stat_mult=clan_stat_mult, tree_atk_mult=tree_atk_mult, tree_hp_mult=tree_hp_mult)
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
        "stunned": False,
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
    st = (" 🔥" if u.get("burn", 0) > 0 else "") + (" 🧬" if u.get("infect_mark") else "") + (" ⚡" if u.get("stunned") else "")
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
    if actor.get("stunned"):
        actor["stunned"] = False
        logs.append(f"⚡ <b>{esc(actor['name'])}</b> оглушён и пропускает ход!")
        return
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
        if is_player and actor.get("_shadow_crit"):
            eff_crit_ch = 1.0
            eff_crit_mult = 2.5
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
            if "Stun" in classes and target["hp"] > 0 and not target.get("stunned") and random.random() < 0.20:
                target["stunned"] = True
                logs.append(f"⚡ <b>{esc(target['name'])}</b> оглушён (пропустит ход)!")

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
        has_stun = "Stun" in classes
        has_attack_cls = any((has_aoe, has_splash, has_fire, has_single, has_infect, has_movable, has_stun))

        if classes == ["Booster"]:
            t = random.choice(def_alive)
            d = max(10, int(t["max_hp"] * 0.10))
            killed, dodged = hit_target(t, d)
            if dodged:
                logs.append(f"🕷 <b>{esc(t['name'])}</b> уклонился от {esc(actor['name'])}!")
            else:
                logs.append(f"✨ <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{d}){' ☠️' if killed else ''}")
            continue

        if classes == ["Farm"]:
            t = random.choice(def_alive)
            d = max(10, int(base_dmg * 0.65))
            killed, dodged = hit_target(t, d)
            if dodged:
                logs.append(f"🕷 <b>{esc(t['name'])}</b> уклонился от {esc(actor['name'])}!")
            else:
                logs.append(f"💵 <b>{esc(actor['name'])}</b>{multi_tag} ➔ {esc(t['name'])} (-{d}){' ☠️' if killed else ''}")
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
                    lead_ico = "🔥" if has_fire else ("⚡" if has_stun else ("🦠" if has_infect else ("🕷" if has_movable else "🎯")))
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
        input_field_placeholder=cfg_str("brand_placeholder") or "Меню Skibidi Verse v5.0...",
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
        _sh_uid_tok = CURRENT_USER_ID.set(0)
        try:
            tg_user = data.get("event_from_user") or getattr(event, "from_user", None)
            if tg_user and not tg_user.is_bot:
                CURRENT_USER_ID.set(tg_user.id)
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
                        ctx.shadow_cache[tg_user.id] = parse_shadow_cfg(existing_u.get("shadow_json"))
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
                ctx.shadow_cache[tg_user.id] = parse_shadow_cfg(user.get("shadow_json"))
                data["db_user"] = user
                data["is_admin"] = is_adm
            return await handler(event, data)
        finally:
            CURRENT_USER_ID.reset(_sh_uid_tok)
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


class PlazaResFSM(StatesGroup):
    enter_qty_price = State()


class RefAdminFSM(StatesGroup):
    find_user = State()
    edit_min_wins = State()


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
    _st_parts = (message.text or "").split(maxsplit=1)
    if len(_st_parts) > 1 and _st_parts[1].strip().startswith("ref_"):
        _raw_inv = _st_parts[1].strip()[4:].strip()
        if _raw_inv.isdigit():
            _ok_ref, _ref_msg = await db.register_referral(message.from_user.id, int(_raw_inv))
            if _ok_ref and _ref_msg:
                await message.answer(_ref_msg)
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
            f"🚽 <b>{esc(brand_name)} (v5.0)</b>\n"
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
    dmg_pct = int(round((bon["dmg_mult"] - 1.0) * 100))
    hp_pct = int(round((bon["hp_mult"] - 1.0) * 100))

    inf_part = f" | 🟠 Захват: <b>x{bon['infect']}</b>" if is_capture_enabled() else ""
    lines = [
        "🌳 <b>ДЕРЕВО НАВЫКОВ 2.0 (UPGRADE TREE)</b>",
        f"💎 Гемы: <b>{gems:,}</b> | Открыто: <b>{len(unlocked)}/{len(vis)}</b> | 🛡 Слотов: <b>{bon['max_deck_size']}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🟣 Слот #1: <b>x{bon['slot1_actions']}</b> | ⚔️ Отряд: <b>+{pwr_pct}%</b> | 🔴 DMG: <b>+{dmg_pct}%</b> | 🟠 HP: <b>+{hp_pct}%</b>",
        f"🔵 КД/Крит: <b>-{int(bon['cd_red_pct'])}% / +{int(bon['cd_red_pct'])}%</b> | 🟢 Скидка: <b>-{int(bon['cost_disc_pct'])}%</b>",
        f"🍀 Крейты: <b>x{bon['luck']}</b> | 🧬 Трейты: <b>x{bon['trait_luck']}</b>{inf_part}",
        f"🟡 Монеты: <b>x{bon['coins']}</b> | 💎 Лут: <b>x{bon['loot_mult']}</b> | ⚡ Скор.: <b>x{bon['speed']}</b>",
    ]
    lines.append("\n👇 <b>Доступно для открытия прямо сейчас:</b>" if avail else "\n🏆 <b>ВСЕ НАВЫКИ ДЕРЕВА ПОЛНОСТЬЮ ОТКРЫТЫ!</b>")

    rows: List[List[InlineKeyboardButton]] = []
    avail_sorted = sorted(avail, key=lambda k: (0 if k == "start" else 1, vis[k]["cost"], k))
    pair: List[InlineKeyboardButton] = []
    for nk in avail_sorted:
        nd = vis[nk]
        cost = int(nd["cost"])
        mark = "🟢" if gems >= cost else "🔒"
        cost_txt = "FREE" if cost == 0 else f"{cost}💎"
        btn = InlineKeyboardButton(text=f"{mark} {nd['title']} ({cost_txt})", callback_data=f"tree:buy:{nk}")
        if len(avail_sorted) <= 6:
            rows.append([InlineKeyboardButton(text=f"{mark} {nd['title']} ({cost_txt}) — {nd['desc'][:22]}", callback_data=f"tree:buy:{nk}")])
        else:
            pair.append(btn)
            if len(pair) == 2:
                rows.append(pair)
                pair = []
    if pair:
        rows.append(pair)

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
    _tb_p = get_user_tree_bonuses(u)
    power = sum(calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * _tb_p["squad_power"], tree_atk_mult=_tb_p["dmg_mult"], tree_hp_mult=_tb_p["hp_mult"])["power"] for c in eq)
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
        f"🛡 Колода: <b>{len(eq)}/{tb['max_deck_size']}</b> (⚡ Power: <b>{power:,}</b>)\n"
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
        [InlineKeyboardButton(text="⚒ Мастерская Крафтов (7 рецептов)", callback_data="crf:home")],
        [InlineKeyboardButton(text="🤝 Рефералы (Пригласи друзей!)", callback_data="ref:home")],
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
    gems_won = max(20 + min(streak, 7) * 5, int(round(gems_won * 2.0)))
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
    max_slots = int(tb["max_deck_size"])
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    inv = await db.get_inventory(uid)
    smap = {c["equip_slot"]: c for c in inv if c["equip_slot"] > 0}
    pwr = sum(
        calc_card_stats(
            c,
            clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"],
            tree_atk_mult=tb["dmg_mult"],
            tree_hp_mult=tb["hp_mult"],
        )["power"]
        for c in smap.values()
    )
    b_cnt = sum(1 for c in smap.values() if has_class(c, "Booster"))
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
    s1_hint = f" | ⚡ Слот #1: <b>x{tb['slot1_actions']} действ./ход</b>" if tb["slot1_actions"] > 1 else ""
    cl_hint = f" | 🏰 +{int(round((c_bon['combat_stat_mult'] - 1) * 100))}% стат." if c_bon["combat_stat_mult"] > 1.0 else ""
    farm_tag = " | 💵 <b>Farm +20%💰/+15% лут</b>" if any(has_class(c, "Farm") for c in smap.values()) else ""
    lines = [
        f"🛡 <b>БОЕВАЯ КОЛОДА ({len(smap)}/{max_slots})</b> | ⚡ Power: <b>{pwr:,}</b>{s1_hint}{cl_hint}",
        f"✨ Бустеров надето: <b>{b_cnt}/{MAX_BOOSTERS_IN_DECK}</b>{farm_tag}",
        "━━━━━━━━━━━━━━━━━━",
    ]
    s_btns = []
    for s in range(1, max_slots + 1):
        c = smap.get(s)
        if c:
            st = calc_card_stats(
                c,
                clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"],
                tree_atk_mult=tb["dmg_mult"],
                tree_hp_mult=tb["hp_mult"],
            )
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
    if max_slots < 5:
        lines.append("5️⃣ 🔒 <i>[5-й слот открывается в «🌳 Дерево → +1 Unit Slot»]</i>")

    slot_rows = [s_btns[:2], s_btns[2:4]]
    if len(s_btns) > 4:
        slot_rows.append(s_btns[4:])
    rows = [
        *slot_rows,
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
    _u_sl = await db.get_user(uid)
    _max_sl = get_user_max_deck_size(_u_sl)
    used = {c["equip_slot"] for c in inv if c["equip_slot"] > 0}
    free = next((s for s in range(1, _max_sl + 1) if s not in used), None)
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
    roll_gems = apply_tree_discount(cfg_int("trait_roll_gems"), get_user_tree_bonuses(u)["cost_disc_pct"])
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
    roll_gems = apply_tree_discount(cfg_int("trait_roll_gems"), tb["cost_disc_pct"])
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
        t_luck = float(tb["trait_luck"]) * (5.0 if get_shadow_cached(uid).get("luck") else 1.0)
        roll_gems = apply_tree_discount(max(1, cfg_int("trait_roll_gems")), tb["cost_disc_pct"])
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
    _max_sl = get_user_max_deck_size(await db.get_user(uid))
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
        if boosters_used >= MAX_BOOSTERS_IN_DECK or len(chosen) >= _max_sl:
            break
        if b["inv_id"] not in {x["inv_id"] for x in chosen}:
            chosen.append(b)
            boosters_used += 1
            break

    for c in by_pwr:
        if len(chosen) >= _max_sl:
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
    _su_c = await db.get_user(cb.from_user.id)
    _min_w = max(0, cfg_int("plaza_min_wins"))
    if _min_w > 0 and int((_su_c or {}).get("wins", 0)) < _min_w:
        await cb.answer(f"🛡 Выставлять товары на Трейд Плазу можно с {_min_w} побед (у вас {int((_su_c or {}).get('wins', 0))})!", show_alert=True)
        return
    _avg_c = await db.get_card_avg_prices(int(it["card_id"]), str(it["name"]))
    _avg_c_line = f"\n📊 Средняя цена рынка: {_format_avg_hint_inline(_avg_c, '1 шт.')}"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💰 Выставить за Монеты", callback_data=f"plaza:sc:card:{iid}:coins"),
            InlineKeyboardButton(text="💎 Выставить за Gems", callback_data=f"plaza:sc:card:{iid}:gems"),
        ],
        [InlineKeyboardButton(text="🔙 Назад", callback_data=f"c:v:{iid}:all:0")],
    ])
    await render_view(cb, f"🏛 <b>ВЫСТАВЛЕНИЕ НА СТЕНД ТРЕЙД ПЛАЗЫ</b>\nКарта: <b>{esc(it['name'])}</b>{card_badges(it)} (Lvl.{it['level']})\n\nВыберите валюту продажи:" + _avg_c_line, kb)
    await cb.answer()
