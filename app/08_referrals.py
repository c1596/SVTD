

async def render_ref_hub(target: Message | CallbackQuery, uid: int, bot: Bot):
    s = await db.get_user_ref_summary(uid)
    min_w = max(1, cfg_int("ref_min_wins"))
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{uid}" if me.username else f"/start ref_{uid}"

    rcid = cfg_int("ref_reward_card_id")
    rcard = await db.get_card(rcid) if rcid > 0 else None
    rc_lbl = f"{get_rarity(rcard['rarity'])['emoji']} {esc(rcard['name'])}" if rcard else "👑 Эксклюзивный юнит"

    ban_line = "\n🚫 <b>Реферальная программа отключена на вашем аккаунте.</b>" if s["ref_banned"] else ""
    lines = [
        "🤝 <b>РЕФЕРАЛЬНАЯ ПРОГРАММА (ПРИГЛАСИ ДРУЗЕЙ!)</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🔗 <b>Ваша ссылка (нажмите, чтобы скопировать):</b>\n<code>{esc(ref_link)}</code>",
        "",
        f"👥 Всего приглашено: <b>{s['total']}</b> | ✅ Активных ({min_w}+ побед): <b>{s['active']}</b> | ⏳ Ожидают: <b>{s['pending']}</b>{ban_line}",
        "",
        f"🎁 <b>Другу сразу при входе:</b> +{REF_FRIEND_START_BONUS['coins']:,} 💰, +{REF_FRIEND_START_BONUS['gems']} 💎, +{REF_FRIEND_START_BONUS['xp_books']} 📘",
        f"💎 <b>Вам за каждого активного ({min_w}+ побед):</b> +{REF_INVITER_ACTIVE_REWARD['gems']} 💎, +{REF_INVITER_ACTIVE_REWARD['tokens']} 🧬, +{REF_INVITER_ACTIVE_REWARD['coins']:,} 💰, +{REF_INVITER_ACTIVE_REWARD['bp_xp']} BP",
        "",
        "🏆 <b>Вехи за активных друзей:</b>",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for need_act, mkey, title, _ in REF_MILESTONES:
        is_cl = mkey in s["claimed"]
        can_cl = (not is_cl) and (not s["ref_banned"]) and s["active"] >= need_act
        st_ico = "✅" if is_cl else ("🎁" if can_cl else "🔒")
        extra_lbl = f" ({rc_lbl})" if mkey == "m10" else ""
        lines.append(f"• {st_ico} <b>{esc(title)}</b>{extra_lbl} ({min(s['active'], need_act)}/{need_act})")
        if can_cl:
            rows.append([InlineKeyboardButton(text=f"🎁 Забрать веху: {title}", callback_data=f"ref:cl:{mkey}")])

    rows.append([
        InlineKeyboardButton(text=f"👥 Мои друзья ({s['total']})", callback_data="ref:list"),
        InlineKeyboardButton(text="🔄 Обновить", callback_data="ref:home"),
    ])
    rows.append([InlineKeyboardButton(text="🔙 В Профиль", callback_data="prof:ref")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_ref_my_list(target: Message | CallbackQuery, uid: int):
    refs = await db.list_user_referrals(uid, 25)
    min_w = max(1, cfg_int("ref_min_wins"))
    lines = [
        f"👥 <b>ВАШИ ПРИГЛАШЁННЫЕ ДРУЗЬЯ ({len(refs)})</b>",
        f"<i>Статус «✅ Активен» засчитывается при {min_w}+ победах в боях:</i>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    if not refs:
        lines.append("<i>Вы пока никого не пригласили. Поделитесь своей ссылкой из /ref!</i>")
    else:
        for i, r in enumerate(refs, 1):
            nm = esc(str(r.get("full_name") or r["invitee_id"]))
            st = "✅ Активен" if int(r["activated"] or 0) else f"⏳ {int(r.get('wins') or 0)}/{min_w} побед"
            dt = datetime.fromtimestamp(int(r["created_at"])).strftime("%d.%m") if r.get("created_at") else "—"
            lines.append(f"{i}. <b>{nm}</b> ({dt}) — {st} | 🏆 {int(r.get('trophies') or 0):,}")
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄 Обновить", callback_data="ref:list"),
        InlineKeyboardButton(text="🔙 К рефералам", callback_data="ref:home"),
    ]])
    await render_view(target, "\n".join(lines), kb)


@router.message(Command("ref", "invite"))
async def cmd_ref(m: Message, bot: Bot, state: FSMContext):
    await state.clear()
    await render_ref_hub(m, m.from_user.id, bot)


@router.callback_query(F.data == "ref:home")
async def cb_ref_home(cb: CallbackQuery, bot: Bot):
    await render_ref_hub(cb, cb.from_user.id, bot)
    await cb.answer()


@router.callback_query(F.data == "ref:list")
async def cb_ref_list(cb: CallbackQuery):
    await render_ref_my_list(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("ref:cl:"))
async def cb_ref_claim(cb: CallbackQuery, bot: Bot):
    mkey = cb.data.split(":")[2]
    _, msg = await db.claim_ref_milestone(cb.from_user.id, mkey)
    await cb.answer(msg, show_alert=True)
    await render_ref_hub(cb, cb.from_user.id, bot)


# -------------------- ⚙️ АДМИН-ПАНЕЛЬ РЕФЕРАЛОВ --------------------

async def render_adm_ref_home(target: Message | CallbackQuery):
    st = await db.get_ref_admin_stats()
    min_w = max(1, cfg_int("ref_min_wins"))
    rcid = cfg_int("ref_reward_card_id")
    rcard = await db.get_card(rcid) if rcid > 0 else None
    rc_s = f"#{rcard['id']} {esc(rcard['name'])}" if rcard else "автоподбор (Exclusive/Ethereal)"

    lines = [
        "🤝 <b>АДМИН: РЕФЕРАЛЬНАЯ СИСТЕМА</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"• 👥 Всего приглашено: <b>{st['total']:,}</b>",
        f"• ✅ Активных ({min_w}+ побед): <b>{st['active']:,}</b> | ⏳ Ожидают: <b>{st['pending']:,}</b>",
        f"• 📊 Конверсия в активных: <b>{st['conv_pct']:.1f}%</b> | 🚫 В бане реф.: <b>{st['banned']}</b>",
        f"• ⚔️ Порог активации: <b>{min_w} побед</b> | 👑 Юнит (10 др.): <b>{rc_s}</b>\n",
        "🏆 <b>Топ-15 рефоводов (нажмите для проверки списка друзей):</b>",
    ]
    rows: List[List[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="🔍 Проверить игрока", callback_data="aref:find"),
            InlineKeyboardButton(text=f"⚔️ Порог ({min_w} поб.)", callback_data="aref:minw"),
        ],
        [
            InlineKeyboardButton(text="👑 Юнит за 10 друзей", callback_data="aref:cpick:0"),
            InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:ref"),
        ],
    ]
    if not st["top"]:
        lines.append("<i>Рефералов пока нет.</i>")
    else:
        for i, r in enumerate(st["top"], 1):
            ban_ico = "🚫 " if r["ref_banned"] else ""
            nm = r["full_name"][:18]
            lines.append(f"{i}. {ban_ico}<b>{esc(nm)}</b> [<code>{r['user_id']}</code>] — ✅ <b>{r['active']}</b> / {r['total']}")
            rows.append([
                InlineKeyboardButton(
                    text=f"{i}. {ban_ico}{nm} (✅{r['active']}/{r['total']})",
                    callback_data=f"aref:u:{r['user_id']}",
                )
            ])
    rows.append([InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_adm_ref_user(target: Message | CallbackQuery, tuid: int):
    u = await db.get_user(tuid)
    if not u:
        await render_view(target, f"❌ Игрок <code>{tuid}</code> не найден.", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data="adm:ref")]]))
        return
    s = await db.get_user_ref_summary(tuid)
    refs = await db.list_user_referrals(tuid, 20)
    min_w = max(1, cfg_int("ref_min_wins"))
    inv_by = f"<code>{s['referred_by']}</code>" if s["referred_by"] else "нет"
    lines = [
        f"🤝 <b>РЕФЕРАЛЫ ИГРОКА — {fmt_user(u)}</b>",
        f"ID: <code>{tuid}</code> | Пригласил его: {inv_by}",
        f"👥 Всего: <b>{s['total']}</b> | ✅ Активных: <b>{s['active']}</b> | Вехи: <b>{len(s['claimed'])}/{len(REF_MILESTONES)}</b>",
        f"🛡 Статус рефералки: <b>{'🚫 ЗАБАНЕН (абуз)' if s['ref_banned'] else '🟢 Активна'}</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    if not refs:
        lines.append("<i>Этот игрок никого не приглашал.</i>")
    else:
        for i, r in enumerate(refs, 1):
            nm = esc(str(r.get("full_name") or r["invitee_id"]))
            un = f" (@{esc(r['username'])})" if r.get("username") else ""
            st = "✅" if int(r["activated"] or 0) else "⏳"
            dt = datetime.fromtimestamp(int(r["created_at"])).strftime("%d.%m %H:%M") if r.get("created_at") else "—"
            lines.append(
                f"{i}. {st} <b>{nm}</b>{un} [<code>{r['invitee_id']}</code>] | {dt} | "
                f"⚔️{int(r.get('wins') or 0)}/{min_w} | 🏆{int(r.get('trophies') or 0):,}"
            )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🟢 Разбанить рефералку" if s["ref_banned"] else "🚫 Забанить рефералку (абуз)",
                callback_data=f"aref:ban:{tuid}",
            )
        ],
        [
            InlineKeyboardButton(text="👤 Карточка в Админке", callback_data=f"au:v:{tuid}"),
            InlineKeyboardButton(text="🔙 К списку", callback_data="adm:ref"),
        ],
    ])
    await render_view(target, "\n".join(lines), kb)


@router.callback_query(F.data == "adm:ref")
async def cb_adm_ref(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_ref_home(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("aref:u:"))
async def cb_aref_u(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_ref_user(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("aref:ban:"))
async def cb_aref_ban(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    tuid = int(cb.data.split(":")[2])
    ok, val = await db.toggle_user_ref_ban(tuid)
    if ok:
        await db.log_admin(cb.from_user.id, f"{'Забанил' if val else 'Разбанил'} рефералку игрока {tuid}")
        await cb.answer("🚫 Рефералка игрока заблокирована!" if val else "🟢 Рефералка разблокирована!", show_alert=True)
    await render_adm_ref_user(cb, tuid)


@router.callback_query(F.data == "aref:find")
async def cb_aref_find(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(RefAdminFSM.find_user)
    await cb.message.answer("🔍 Введите <code>user_id</code> или <code>@username</code> игрока для проверки рефералов:", reply_markup=fsm_cancel_kb("adm:ref"))
    await cb.answer()


@router.message(RefAdminFSM.find_user)
async def fsm_aref_find(m: Message, state: FSMContext):
    await state.clear()
    q = (m.text or "").strip()
    if not q:
        return
    u = await db.find_user_for_shadow(q) if hasattr(db, "find_user_for_shadow") else (await db.get_user(int(q)) if q.isdigit() else None)
    if not u:
        await m.answer(f"❌ Игрок <code>{esc(q)}</code> не найден.")
        return
    await render_adm_ref_user(m, int(u["user_id"]))


@router.callback_query(F.data == "aref:minw")
async def cb_aref_minw(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await state.set_state(RefAdminFSM.edit_min_wins)
    await cb.message.answer(
        f"⚔️ Введите новый порог побед друга для активации реферала (сейчас: <code>{cfg_str('ref_min_wins')}</code>):",
        reply_markup=fsm_cancel_kb("adm:ref"),
    )
    await cb.answer()


@router.message(RefAdminFSM.edit_min_wins)
async def fsm_aref_minw(m: Message, state: FSMContext):
    await state.clear()
    try:
        v = int((m.text or "").strip())
        if not (1 <= v <= 500):
            raise ValueError
    except ValueError:
        await m.answer("❌ Введите целое число от 1 до 500.")
        return
    await db.set_setting("ref_min_wins", str(v))
    await render_adm_ref_home(m)


@router.callback_query(F.data.startswith("aref:cpick:"))
async def cb_aref_cpick(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    page = int(cb.data.split(":")[2])
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    cur_id = cfg_int("ref_reward_card_id")
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = [[InlineKeyboardButton(text="🔄 Автоподбор (Exclusive/Ethereal)", callback_data="aref:cset:0")]]
    for c in cards[page * per : (page + 1) * per]:
        mark = "✅ " if c["id"] == cur_id else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{get_rarity(c['rarity'])['emoji']} #{c['id']} {c['name']}", callback_data=f"aref:cset:{c['id']}")])
    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"aref:cpick:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"aref:cpick:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 К Рефералам", callback_data="adm:ref")]])
    await render_view(cb, "👑 <b>ВЫБОР ЮНИТА ЗА 10 АКТИВНЫХ ДРУЗЕЙ:</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("aref:cset:"))
async def cb_aref_cset(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await db.set_setting("ref_reward_card_id", cb.data.split(":")[2])
    await cb.answer("✅ Наградной юнит за 10 друзей обновлён!", show_alert=True)
    await render_adm_ref_home(cb)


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
        "🚀 Главный бот @%s (v5.0) запущен! Владелец: %s | Дочерних ботов (/linkbot): %s",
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
