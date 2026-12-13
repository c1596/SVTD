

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

    if any((mkey not in s["claimed"] and (not s["ref_banned"]) and s["active"] >= need_act) for need_act, mkey, _, _ in REF_MILESTONES):
        rows.append([InlineKeyboardButton(text="🎁 Забрать все доступные вехи", callback_data="ref:claimall")])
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



# ==============================================================================
# 14.13 v5.1: ☑️ МУЛЬТИУДАЛЕНИЕ, ⚡ АВТОРОЛЛ ТРЕЙТА, 🎡 КОЛЕСО, ⚡ ADMIN ABUSE & CRATE
# ==============================================================================

async def notify_finished_crafts(bot: Bot) -> None:
    """Отправляет ЛС-уведомления игрокам, у которых завершился крафт в Мастерской."""
    ready = await db.pop_ready_unnotified_crafts()
    for j in ready:
        rec = CRAFT_RECIPES.get(str(j["recipe_key"]), {})
        title = rec.get("title", str(j["recipe_key"]))
        r_ico = get_rarity(rec.get("rarity", "epic"))["emoji"]
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"🎁 Забрать {title}!", callback_data=f"crf:claim:{j['id']}")
        ]])
        try:
            await bot.send_message(
                int(j["user_id"]),
                f"🔔⚒ <b>КРАФТ ЗАВЕРШЁН!</b>\n"
                f"Ваш юнит {r_ico} <b>{esc(title)}</b> готов в Мастерской Крафтов!\n"
                f"👇 Нажмите кнопку ниже или откройте /crafts.",
                reply_markup=kb,
            )
        except Exception:
            pass


# -------------------- 📘 +5 КНИГ XP НА КАРТЕ --------------------

@router.callback_query(F.data.startswith("c:xpb5:"))
async def cb_c_xpbook5(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    _, msg = await db.use_xp_books_on_card(cb.from_user.id, int(iid_s), 5)
    await cb.answer(msg, show_alert=True)
    await render_card_view(cb, cb.from_user.id, int(iid_s), flt, int(p_s))


# -------------------- ☑️ МУЛЬТИУДАЛЕНИЕ КАРТ В ИНВЕНТАРЕ --------------------

async def render_inv_multiselect(target: Message | CallbackQuery, uid: int, flt: str = "all", page: int = 0):
    raw_inv = await db.get_inventory(uid)
    avail = [
        c for c in raw_inv
        if c["equip_slot"] == 0 and not c.get("market_id") and not c.get("is_locked")
    ]
    if flt != "all":
        avail = [c for c in avail if str(c["rarity"]).lower() == flt.lower()]
    avail.sort(key=lambda c: (get_rarity(c["rarity"])["weight"], c["is_shiny"], c["level"]), reverse=True)

    sel = get_ctx().inv_multi_sel.setdefault(uid, set())
    avail_ids = {int(c["inv_id"]) for c in avail}
    sel.intersection_update({int(c["inv_id"]) for c in raw_inv if c["equip_slot"] == 0 and not c.get("market_id") and not c.get("is_locked")})

    sel_items = [c for c in raw_inv if int(c["inv_id"]) in sel]
    tot_coins = sum(get_unit_sell_price(str(c["rarity"])) for c in sel_items)
    tot_dust = sum(calc_card_dust(c) for c in sel_items)

    per = 8
    tp = max(1, (len(avail) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    page_items = avail[page * per : (page + 1) * per]

    lines = [
        f"☑️ <b>МУЛЬТИУДАЛЕНИЕ ИНВЕНТАРЯ</b> (выбрано: <b>{len(sel_items)} шт.</b>)",
        f"💰 Продажа даст: <b>+{tot_coins:,} 💰</b> | ♻️ Переплавка даст: <b>+{tot_dust:,} ✨ Пыли</b>",
        "🛡 <i>Карты в колоде, на Плазе и под 🔒 замком автоматически скрыты и защищены!</i>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    # Фильтры редкости
    rows.append([
        InlineKeyboardButton(text=f"{'• ' if flt == rk else ''}{rl}{' •' if flt == rk else ''}", callback_data=f"im:v:{rk}:0")
        for rk, rl in (("all", "Все"), ("common", "⚪️"), ("uncommon", "🟢"), ("epic", "🟣"), ("legendary", "🟡"), ("mythic", "🔴"))
    ])

    for c in page_items:
        iid = int(c["inv_id"])
        is_on = iid in sel
        r_ico = get_rarity(c["rarity"])["emoji"]
        sp = get_unit_sell_price(str(c["rarity"]))
        dv = calc_card_dust(c)
        rows.append([
            InlineKeyboardButton(
                text=f"{'☑️' if is_on else '⬜'} {r_ico} {c['name'][:16]}{card_badges(c)} L.{c['level']} ({sp}💰/{dv}✨)",
                callback_data=f"im:t:{iid}:{flt}:{page}",
            )
        ])
    if not page_items:
        lines.append("<i>Нет доступных свободных карт в этой категории.</i>")

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"im:v:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"im:v:{flt}:{page + 1}"))
    rows.append(nav)

    rows.append([
        InlineKeyboardButton(text="⚡ Выбрать стр. (без ✨/🧬)", callback_data=f"im:allp:{flt}:{page}"),
        InlineKeyboardButton(text="🧹 Сбросить выбор", callback_data=f"im:clr:{flt}:{page}"),
    ])
    if sel_items:
        rows.append([
            InlineKeyboardButton(text=f"💰 Продать ({len(sel_items)} ➔ +{tot_coins:,}💰)", callback_data=f"im:go:sell:{flt}:{page}"),
            InlineKeyboardButton(text=f"♻️ В Пыль (+{tot_dust:,}✨)", callback_data=f"im:go:dust:{flt}:{page}"),
        ])
    rows.append([InlineKeyboardButton(text="🔙 Выйти в Инвентарь", callback_data="im:exit")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("im:v:"))
async def cb_im_view(cb: CallbackQuery):
    _, _, flt, p_s = cb.data.split(":")
    await render_inv_multiselect(cb, cb.from_user.id, flt, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("im:t:"))
async def cb_im_toggle(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    iid = int(iid_s)
    sel = get_ctx().inv_multi_sel.setdefault(cb.from_user.id, set())
    if iid in sel:
        sel.discard(iid)
    else:
        sel.add(iid)
    await render_inv_multiselect(cb, cb.from_user.id, flt, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("im:allp:"))
async def cb_im_all_page(cb: CallbackQuery):
    _, _, flt, p_s = cb.data.split(":")
    uid, page = cb.from_user.id, int(p_s)
    raw_inv = await db.get_inventory(uid)
    avail = [c for c in raw_inv if c["equip_slot"] == 0 and not c.get("market_id") and not c.get("is_locked")]
    if flt != "all":
        avail = [c for c in avail if str(c["rarity"]).lower() == flt.lower()]
    avail.sort(key=lambda c: (get_rarity(c["rarity"])["weight"], c["is_shiny"], c["level"]), reverse=True)
    sel = get_ctx().inv_multi_sel.setdefault(uid, set())
    added = 0
    for c in avail[page * 8 : (page + 1) * 8]:
        if not c["is_shiny"] and not c["is_infected"] and not c.get("trait") and c["sign_type"] == "none":
            sel.add(int(c["inv_id"]))
            added += 1
    await cb.answer(f"☑️ Выбрано на странице: +{added} шт.")
    await render_inv_multiselect(cb, uid, flt, page)


@router.callback_query(F.data.startswith("im:clr:"))
async def cb_im_clr(cb: CallbackQuery):
    _, _, flt, p_s = cb.data.split(":")
    get_ctx().inv_multi_sel.pop(cb.from_user.id, None)
    await cb.answer("Выбор сброшен.")
    await render_inv_multiselect(cb, cb.from_user.id, flt, int(p_s))


@router.callback_query(F.data.startswith("im:go:"))
async def cb_im_go(cb: CallbackQuery):
    _, _, mode, flt, p_s = cb.data.split(":")
    uid = cb.from_user.id
    sel = list(get_ctx().inv_multi_sel.get(uid, set()))
    if not sel:
        await cb.answer("Ничего не выбрано!", show_alert=True)
        return
    cnt, total = await db.multi_dispose_inv_items(uid, sel, mode)
    get_ctx().inv_multi_sel.pop(uid, None)
    if cnt <= 0:
        await cb.answer("Выбранные карты больше недоступны.", show_alert=True)
    elif mode == "dust":
        await cb.answer(f"♻️ Переплавлено {cnt} карт ➔ +{total:,} ✨ Пыли!", show_alert=True)
    else:
        await cb.answer(f"💰 Продано {cnt} карт ➔ +{total:,} 💰 Монет!", show_alert=True)
        await db.add_quest_progress(uid, "sell", cnt)
    await render_inv_multiselect(cb, uid, flt, int(p_s))


@router.callback_query(F.data == "im:exit")
async def cb_im_exit(cb: CallbackQuery):
    get_ctx().inv_multi_sel.pop(cb.from_user.id, None)
    await render_inventory(cb, cb.from_user.id, "all", 0)
    await cb.answer()


# -------------------- ⚡ АВТОРОЛЛ ТРЕЙТА ДО ЦЕЛИ (БЕЗ ПОДТВЕРЖДЕНИЙ!) --------------------

@router.callback_query(F.data.startswith("trr:atgt:"))
async def cb_trr_atgt(cb: CallbackQuery):
    _, _, iid_s, flt, p_s = cb.data.split(":")
    u = await db.get_user(cb.from_user.id)
    cur_t = str((u or {}).get("trait_auto_target") or "tier:5")
    lines = [
        "🎯 <b>ЦЕЛЬ АВТОРОЛЛА ТРЕЙТА</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"Текущая цель: <b>{esc(fmt_auto_trait_target(cur_t))}</b>\n",
        "<i>Авторолл крутит мгновенно БЕЗ подтверждений перекрута, пока не поймает цель или пока не кончатся средства (пити 35/100 работает!).</i>",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for tk, tlbl, _ in AUTO_TRAIT_TIER_TARGETS:
        mark = "✅ " if tk == cur_t else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{tlbl}", callback_data=f"trr:aset:{iid_s}:{tk}:{flt}:{p_s}")])

    # Топ-трейты (Mythic+) для точечной охоты
    spec_btns: List[InlineKeyboardButton] = []
    for k, tr in TRAITS.items():
        if TRAIT_TIER_RANK.get(tr["tier"], 0) >= 6:
            tk = f"key:{k}"
            mark = "✅" if tk == cur_t else ""
            spec_btns.append(InlineKeyboardButton(text=f"{mark}{tr['emoji']} {tr['name']}", callback_data=f"trr:aset:{iid_s}:{tk}:{flt}:{p_s}"))
            if len(spec_btns) == 2:
                rows.append(spec_btns)
                spec_btns = []
    if spec_btns:
        rows.append(spec_btns)
    rows.append([InlineKeyboardButton(text="🔙 Назад к крутке", callback_data=f"c:tr:{iid_s}:{flt}:{p_s}")])
    await render_view(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("trr:aset:"))
async def cb_trr_aset(cb: CallbackQuery):
    parts = cb.data.split(":")
    iid, flt, page = int(parts[2]), parts[-2], int(parts[-1])
    tgt = ":".join(parts[3:-2])
    await db.update_user(cb.from_user.id, trait_auto_target=tgt)
    await cb.answer(f"🎯 Цель авторолла: {fmt_auto_trait_target(tgt)}")
    await render_trait_reroll_menu(cb, cb.from_user.id, iid, flt, page, confirm_rare=False)


@router.callback_query(F.data.startswith("trr:auto:"))
async def cb_trr_autoroll(cb: CallbackQuery):
    uid = cb.from_user.id
    locks = get_ctx().user_trait_locks
    tlock = locks.get(uid)
    if tlock is None:
        tlock = asyncio.Lock()
        locks[uid] = tlock
    if tlock.locked():
        await cb.answer("⏳ Крутка уже выполняется!", show_alert=False)
        return

    async with tlock:
        _, _, iid_s, pay_mode, flt, p_s = cb.data.split(":")
        iid, page = int(iid_s), int(p_s)
        item = await db.get_inv_item(iid)
        if not item or item["user_id"] != uid or item.get("market_id"):
            await cb.answer("Карта недоступна.", show_alert=True)
            return

        u = await db.get_user(uid)
        tgt = str(u.get("trait_auto_target") or "tier:5")
        tb = get_user_tree_bonuses(u)
        ab = get_active_abuse_boosts()
        t_luck = float(tb["trait_luck"]) * (5.0 if get_shadow_cached(uid).get("luck") else 1.0) * ab["trait_mult"]
        base_g = apply_tree_discount(max(1, cfg_int("trait_roll_gems")), tb["cost_disc_pct"])
        roll_gems = max(1, int(round(base_g * (1.0 - ab["trait_disc"] / 100.0))))

        if pay_mode == "tok":
            avail = int(u.get("trait_tokens", 0))
            if avail <= 0:
                await cb.answer("Нет 🧬 Токенов трейтов!", show_alert=True)
                return
        else:
            avail = int(u.get("gems", 0)) // roll_gems
            if avail <= 0:
                await cb.answer(f"Недостаточно гемов! Нужно минимум {roll_gems} 💎.", show_alert=True)
                return

        cap = min(avail, 500)
        p_ep = int(u.get("trait_pity_epic", 0))
        p_lg = int(u.get("trait_pity_leg", 0))
        spent = 0
        hit_key: Optional[str] = None
        last_key = ""
        hit_ptag = ""

        for _ in range(cap):
            spent += 1
            rk, p_ep, p_lg, ptag = roll_trait_with_pity(t_luck, p_ep, p_lg)
            last_key = rk
            if match_auto_trait_target(rk, tgt):
                hit_key = rk
                hit_ptag = ptag
                break

        if pay_mode == "tok":
            await db.add_trait_tokens(uid, -spent)
            spent_s = f"{spent} 🧬"
        else:
            await db.add_gems(uid, -(spent * roll_gems))
            spent_s = f"{spent * roll_gems:,} 💎"

        final_k = hit_key or last_key
        await db.update_user(uid, trait_pity_epic=p_ep, trait_pity_leg=p_lg)
        await db.set_inv_trait(iid, final_k)
        ft = TRAITS[final_k]

        if hit_key:
            pt_s = f" [{hit_ptag}]" if hit_ptag else ""
            log_lines = [
                f"⚡🎯 <b>ЦЕЛЬ ПОЙМАНА за {spent} крут. ({spent_s})!</b>",
                f"Выпал: {ft['emoji']} <b>{esc(ft['name'])}</b> ({ft['chance']}%){pt_s}",
                f"<i>{esc(ft['desc'])}</i>",
            ]
            await cb.answer(f"🎯 Пойман {ft['emoji']} {ft['name']} за {spent} крут. ({spent_s})!", show_alert=True)
        else:
            log_lines = [
                f"🛑 <b>Средства / лимит серии (500) исчерпаны!</b> Потрачено: <b>{spent} крут. ({spent_s})</b>",
                f"Последний выпавший трейт: {ft['emoji']} <b>{esc(ft['name'])}</b>",
            ]
            await cb.answer(f"🛑 Не выпало за {spent} крут. ({spent_s}). Оставлен: {ft['name']}", show_alert=True)

        await render_trait_reroll_menu(cb, uid, iid, flt, page, confirm_rare=False, batch_log=log_lines)


# -------------------- 🎡 ЕЖЕДНЕВНОЕ КОЛЕСО УДАЧИ (/wheel) --------------------

async def render_wheel_v51(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    f_used, p_used = await db.get_wheel_daily_state(uid)
    rem_paid = max(0, len(WHEEL_PAID_COSTS_V51) - p_used)
    lines = [
        "🎡 <b>ЕЖЕДНЕВНОЕ КОЛЕСО УДАЧИ</b>",
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u['gems']:,}</b> | 🧬 Токены: <b>{u.get('trait_tokens', 0)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<b>Возможные призы (сброс в 00:00 UTC):</b>",
    ]
    for _, w, _, _, title in WHEEL_SECTORS_V51:
        lines.append(f"• {title} — <b>{fmt_pct(w)}%</b>")
    lines.append(f"\n🆓 Бесплатная крутка: <b>{'✅ Использована' if f_used else '🎁 ДОСТУПНА!'}</b> | 💰 Платных осталось: <b>{rem_paid}/{len(WHEEL_PAID_COSTS_V51)}</b>")

    rows: List[List[InlineKeyboardButton]] = []
    if not f_used:
        rows.append([InlineKeyboardButton(text="🎡 Крутить БЕСПЛАТНО (1/1)", callback_data="whl:spin:free")])
    elif rem_paid > 0:
        nxt_c = WHEEL_PAID_COSTS_V51[p_used]
        rows.append([InlineKeyboardButton(text=f"🎡 Доп. крутка ({nxt_c:,} 💰) [{rem_paid} ост.]", callback_data="whl:spin:paid")])
    else:
        rows.append([InlineKeyboardButton(text="✅ Все крутки на сегодня сделаны", callback_data="noop")])
    rows.append([
        InlineKeyboardButton(text="📦 В Крейты", callback_data="lab:home"),
        InlineKeyboardButton(text="👤 В Профиль", callback_data="prof:ref"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("wheel"))
async def cmd_wheel(m: Message, state: FSMContext):
    await state.clear()
    await render_wheel_v51(m, m.from_user.id)


@router.callback_query(F.data == "whl:home")
async def cb_whl_home(cb: CallbackQuery):
    await render_wheel_v51(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("whl:spin:"))
async def cb_whl_spin(cb: CallbackQuery):
    kind = cb.data.split(":")[2]
    _, msg = await db.spin_wheel_v51(cb.from_user.id, kind)
    await cb.answer(msg, show_alert=True)
    await render_wheel_v51(cb, cb.from_user.id)


# -------------------- 🎁 ЗАБРАТЬ ВСЁ (КВЕСТЫ И РЕФЕРАЛЬНЫЕ ВЕХИ) --------------------

@router.callback_query(F.data.startswith("q:claimall:"))
async def cb_q_claim_all(cb: CallbackQuery):
    period = cb.data.split(":")[2]
    uid = cb.from_user.id
    q_list = DAILY_QUESTS if period == "daily" else WEEKLY_QUESTS
    cnt, tot_g, tot_c, tot_bp = 0, 0, 0, 0
    for q in q_list:
        qk = q[0]
        ok, rg, rc = await db.claim_quest(uid, period, qk)
        if ok:
            cnt += 1
            tot_g += int(rg)
            tot_c += int(rc)
            bp_g, _, _ = await db.add_bp_xp(uid, 30 if period == "daily" else 100)
            tot_bp += bp_g
    if cnt <= 0:
        await cb.answer("Нет выполненных квестов для сбора!", show_alert=True)
    else:
        await cb.answer(f"🎁 Сдано квестов ({cnt}): +{tot_g}💎, +{tot_c:,}💰, +{tot_bp}🎟BP!", show_alert=True)
    await render_quests(cb, uid, period)


@router.callback_query(F.data == "ref:claimall")
async def cb_ref_claim_all(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    s = await db.get_user_ref_summary(uid)
    got_msgs: List[str] = []
    for need_act, mkey, _, _ in REF_MILESTONES:
        if mkey not in s["claimed"] and s["active"] >= need_act:
            ok, msg = await db.claim_ref_milestone(uid, mkey)
            if ok:
                got_msgs.append(msg)
    if not got_msgs:
        await cb.answer("Нет доступных вех для сбора!", show_alert=True)
    else:
        await cb.answer(f"🎁 Забрано вех: {len(got_msgs)}!", show_alert=True)
        await cb.message.answer("🤝🎁 <b>ВЕХИ РЕФЕРАЛОВ ПОЛУЧЕНЫ:</b>\n" + "\n".join(f"• {m}" for m in got_msgs))
    await render_ref_hub(cb, uid, bot)


# -------------------- ⚡ ПОНЯТНЫЙ ЛИМИТНЫЙ ADMIN CRATE ДЛЯ ИГРОКОВ --------------------

async def render_admin_crate_player(target: Message | CallbackQuery, uid: int):
    ab = get_active_abuse_boosts()
    await db.ensure_admin_overlord_card()
    price = max(0, cfg_int("ab_crate_price"))
    cur = "coins" if cfg_str("ab_crate_cur") == "coins" else "gems"
    cur_ico = "💰" if cur == "coins" else "💎"
    price_lbl = "🎁 БЕСПЛАТНО" if price <= 0 else f"{price:,} {cur_ico}"
    lim = max(1, cfg_int("ab_crate_limit"))
    used = await db.get_admin_crate_used(uid)
    left_opens = max(0, lim - used)
    shiny_pct = min(50.0, 5.0 * ab["shiny"])

    all_c = {c["name"].lower(): c for c in await db.list_cards()}
    lines = [
        f"⚡📦 <b>ADMIN CRATE — {price_lbl}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"⏳ Статус: <b>{'🟢 ОТКРЫТ (' + fmt_time_left(ab['crate_left']) + ')' if ab['crate_open'] else '🔴 Закрыт'}</b>",
        f"🎯 Ваш лимит: <b>{used}/{lim}</b> (осталось: <b>{left_opens}</b>) | ✨ Шанс Shiny: <b>{fmt_pct(shiny_pct)}%</b>\n",
        "<b>📋 Содержимое кейса (6 редких юнитов):</b>",
    ]
    for cname, ch in reversed(ADMIN_CRATE_SPEC_V51):
        c = all_c.get(cname.lower())
        r_ico = get_rarity(c["rarity"])["emoji"] if c else "🩷"
        st_s = f" (❤️{c['hp']} ⚔️{c['atk']})" if c else ""
        ex_s = " <b>[ЭКСКЛЮЗИВ]</b>" if cname == ADMIN_GLITCH_OVERLORD_SPEC["name"] else ""
        lines.append(f"• {r_ico} <b>{esc(cname)}</b>{ex_s}{st_s} — <b>{ch}%</b>")

    rows: List[List[InlineKeyboardButton]] = []
    if ab["crate_open"] and left_opens > 0:
        row_open = [InlineKeyboardButton(text=f"⚡ Открыть x1 ({price_lbl})", callback_data="acrate:open:1")]
        if left_opens > 1:
            n_m = min(5, left_opens)
            row_open.append(InlineKeyboardButton(text=f"⚡ Открыть x{n_m}", callback_data=f"acrate:open:{n_m}"))
        rows.append(row_open)
    rows.append([InlineKeyboardButton(text="🔙 В Крейты", callback_data="lab:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "acrate:view")
async def cb_acrate_view(cb: CallbackQuery):
    await render_admin_crate_player(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("acrate:open:"))
async def cb_acrate_open(cb: CallbackQuery):
    qty = int(cb.data.split(":")[2])
    ok, msg, lines, sh_cnt = await db.open_admin_crate_v51(cb.from_user.id, qty)
    if not ok:
        await cb.answer(msg, show_alert=True)
        await render_admin_crate_player(cb, cb.from_user.id)
        return
    await cb.answer(msg, show_alert=False)
    sh_s = f"\n✨ <b>Выпало SHINY: {sh_cnt}!</b>" if sh_cnt else ""
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚡ Открыть ещё x1", callback_data="acrate:open:1"),
        InlineKeyboardButton(text="📦 К Admin Crate", callback_data="acrate:view"),
    ]])
    await render_view(cb, f"⚡🎁 <b>{esc(msg)}</b>\n━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines) + sh_s, kb)


# -------------------- ⚙️ АДМИН-ПАНЕЛЬ: ⚡ ADMIN ABUSE --------------------

async def render_adm_abuse(target: Message | CallbackQuery):
    ab = get_active_abuse_boosts()
    dur = max(5, cfg_int("ab_dur_min"))
    online_n = len(await db.get_online_uids_v51(min_wins=0))
    cr_p = max(0, cfg_int("ab_crate_price"))
    cr_c = "💰" if cfg_str("ab_crate_cur") == "coins" else "💎"
    cr_lim = max(1, cfg_int("ab_crate_limit"))

    active_list: List[str] = []
    if ab["luck"] > 1.0:
        active_list.append(f"🍀 Luck x{fmt_pct(ab['luck'])} ({fmt_time_left(ab['luck_left'])})")
    if ab["shiny"] > 1.0:
        active_list.append(f"✨ Shiny x{fmt_pct(ab['shiny'])} ({fmt_time_left(ab['shiny_left'])})")
    if ab["trait_disc"] > 0 or ab["trait_mult"] > 1.0:
        active_list.append(f"🧬 Трейты -{int(ab['trait_disc'])}%/x{fmt_pct(ab['trait_mult'])} ({fmt_time_left(ab['trait_left'])})")
    if ab["farm"] > 1.0:
        active_list.append(f"💰💎 Фарм x{fmt_pct(ab['farm'])} ({fmt_time_left(ab['farm_left'])})")
    if ab["crate_open"]:
        active_list.append(f"📦 Admin Crate ({fmt_time_left(ab['crate_left'])})")
    if ab["wb_fast"]:
        active_list.append(f"👹 Босс КД 5с ({fmt_time_left(ab['wb_left'])})")

    txt = (
        f"⚡ <b>АДМИН: ПАНЕЛЬ ADMIN ABUSE</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• 🟢 Онлайн (10м): <b>{online_n} игр.</b> | ⏱ Длительность: <b>{dur} мин</b>\n"
        f"• 🔥 Активно сейчас: {(', '.join(active_list)) if active_list else '<i>нет активных ивентов</i>'}\n"
        f"• 📦 Admin Crate: <b>{'🎁 Бесплатно' if cr_p == 0 else f'{cr_p:,} {cr_c}'}</b> | Лимит: <b>{cr_lim} шт.</b>"
    )

    rows = [
        [
            InlineKeyboardButton(text=f"{'✅' if dur == m else ''}{m}м", callback_data=f"ab:dur:{m}")
            for m in (5, 10, 15, 30)
        ],
        [
            InlineKeyboardButton(text="🍀 Luck x3", callback_data="ab:b:luck:3"),
            InlineKeyboardButton(text="🍀 Luck x5", callback_data="ab:b:luck:5"),
            InlineKeyboardButton(text="🍀 Luck x10", callback_data="ab:b:luck:10"),
        ],
        [
            InlineKeyboardButton(text="✨ Shiny x3", callback_data="ab:b:shiny:3"),
            InlineKeyboardButton(text="✨ Shiny x5", callback_data="ab:b:shiny:5"),
            InlineKeyboardButton(text="✨ Shiny x10", callback_data="ab:b:shiny:10"),
        ],
        [
            InlineKeyboardButton(text="🧬 Trait -50%/x3", callback_data="ab:b:trait:3"),
            InlineKeyboardButton(text="💰💎 Фарм x2", callback_data="ab:b:farm:2"),
            InlineKeyboardButton(text="💰💎 Фарм x3", callback_data="ab:b:farm:3"),
        ],
        [
            InlineKeyboardButton(text=f"⚡ КОМБО ВСЁ ({dur}м)", callback_data="ab:b:all:1"),
            InlineKeyboardButton(text="⏹ Сброс бустов", callback_data="ab:b:clear:0"),
        ],
        [
            InlineKeyboardButton(text="📦 Цена: Free", callback_data="ab:crp:0:gems"),
            InlineKeyboardButton(text="150💎", callback_data="ab:crp:150:gems"),
            InlineKeyboardButton(text="250💎", callback_data="ab:crp:250:gems"),
            InlineKeyboardButton(text="15K💰", callback_data="ab:crp:15000:coins"),
        ],
        [
            InlineKeyboardButton(text=f"Лимит: {l}", callback_data=f"ab:crl:{l}")
            for l in (1, 3, 5, 10)
        ],
        [
            InlineKeyboardButton(text=f"▶️ Открыть Admin Crate ({dur}м)", callback_data="ab:cropen"),
            InlineKeyboardButton(text="⏹ Закрыть Crate", callback_data="ab:crclose"),
        ],
        [
            InlineKeyboardButton(text="🌧 +250💎 онлайн", callback_data="ab:drop:gems:250"),
            InlineKeyboardButton(text="🌧 +5🧬 онлайн", callback_data="ab:drop:tokens:5"),
            InlineKeyboardButton(text="🌧 🔩Ящик онлайн", callback_data="ab:drop:matbox:1"),
        ],
        [
            InlineKeyboardButton(text="🃏 Карта онлайну", callback_data="ab:dropc:0"),
            InlineKeyboardButton(text="🕵️‍♂️ Торг. -75%", callback_data="ab:merch75"),
            InlineKeyboardButton(text="👹 Босс 5с КД", callback_data="ab:boss5s"),
        ],
        [
            InlineKeyboardButton(text="📢 Анонс онлайну", callback_data="ab:ann"),
            InlineKeyboardButton(text="🔙 В Админку", callback_data="adm:home"),
        ],
    ]
    await render_view(target, txt, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "adm:abuse")
async def cb_adm_abuse(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    await render_adm_abuse(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("ab:dur:"))
async def cb_ab_dur(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    await db.set_setting("ab_dur_min", cb.data.split(":")[2])
    await render_adm_abuse(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("ab:b:"))
async def cb_ab_boost(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    _, _, kind, val_s = cb.data.split(":")
    dur = max(5, cfg_int("ab_dur_min"))
    until = str(int(time.time()) + dur * 60)
    if kind == "clear":
        for k in ("ab_luck_until", "ab_shiny_until", "ab_trait_until", "ab_farm_until", "ab_wb_cd_until"):
            await db.set_setting(k, "0")
        await db.log_admin(cb.from_user.id, "Admin Abuse: сбросил бусты")
        await cb.answer("⏹ Все бусты сброшены!")
    elif kind == "all":
        await db.set_setting("ab_luck_mult", "5"); await db.set_setting("ab_luck_until", until)
        await db.set_setting("ab_shiny_mult", "5"); await db.set_setting("ab_shiny_until", until)
        await db.set_setting("ab_trait_disc", "50"); await db.set_setting("ab_trait_mult", "3"); await db.set_setting("ab_trait_until", until)
        await db.set_setting("ab_farm_mult", "2"); await db.set_setting("ab_farm_until", until)
        await db.log_admin(cb.from_user.id, f"Admin Abuse: КОМБО ВСЕХ БУСТОВ на {dur}м")
        await cb.answer(f"⚡ КОМБО всех бустов запущено на {dur} мин!", show_alert=True)
    elif kind == "trait":
        await db.set_setting("ab_trait_disc", "50")
        await db.set_setting("ab_trait_mult", val_s)
        await db.set_setting("ab_trait_until", until)
        await db.log_admin(cb.from_user.id, f"Admin Abuse: Trait Madness (-50%/x{val_s}) на {dur}м")
        await cb.answer(f"🧬 Trait Madness (-50%/x{val_s}) на {dur}м!")
    else:
        await db.set_setting(f"ab_{kind}_mult", val_s)
        await db.set_setting(f"ab_{kind}_until", until)
        await db.log_admin(cb.from_user.id, f"Admin Abuse: {kind} x{val_s} на {dur}м")
        await cb.answer(f"🔥 {kind} x{val_s} на {dur}м!")
    await render_adm_abuse(cb)


@router.callback_query(F.data.startswith("ab:crp:"))
async def cb_ab_crp(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    _, _, pr, cur = cb.data.split(":")
    await db.set_setting("ab_crate_price", pr)
    await db.set_setting("ab_crate_cur", cur)
    await render_adm_abuse(cb)
    await cb.answer(f"Цена Admin Crate: {pr} {cur}")


@router.callback_query(F.data.startswith("ab:crl:"))
async def cb_ab_crl(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    await db.set_setting("ab_crate_limit", cb.data.split(":")[2])
    await render_adm_abuse(cb)
    await cb.answer(f"Лимит: {cb.data.split(':')[2]} шт.")


@router.callback_query(F.data == "ab:cropen")
async def cb_ab_cropen(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    dur = max(5, cfg_int("ab_dur_min"))
    await db.ensure_admin_overlord_card()
    await db.set_setting("ab_crate_until", str(int(time.time()) + dur * 60))
    await db.set_setting("ab_crate_session", f"s{int(time.time())}")
    await db.log_admin(cb.from_user.id, f"Admin Abuse: открыл Admin Crate на {dur}м")
    await cb.answer(f"📦 Admin Crate открыт в «Крейтах» на {dur} мин!", show_alert=True)
    await render_adm_abuse(cb)


@router.callback_query(F.data == "ab:crclose")
async def cb_ab_crclose(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    await db.set_setting("ab_crate_until", "0")
    await cb.answer("⏹ Admin Crate закрыт.")
    await render_adm_abuse(cb)


@router.callback_query(F.data.startswith("ab:drop:"))
async def cb_ab_drop(cb: CallbackQuery, bot: Bot):
    if not await db.has_perm(cb.from_user.id, "manage_economy"):
        await cb.answer("Нужны права manage_economy!", show_alert=True)
        return
    _, _, kind, val_s = cb.data.split(":")
    val = int(val_s)
    uids = await db.get_online_uids_v51(min_wins=5)
    if cb.from_user.id not in uids:
        uids.append(cb.from_user.id)
    for uid in uids:
        if kind == "gems":
            await db.add_gems(uid, val)
            txt_p = f"+{val} 💎 Gems"
        elif kind == "tokens":
            await db.add_trait_tokens(uid, val)
            txt_p = f"+{val} 🧬 Токенов трейтов"
        else:
            rares = [random.choice(("laser", "jetpack", "speaker", "glasses", "claw")) for _ in range(2)]
            bm = {"metal_plate": 15}
            for rk in rares:
                bm[rk] = bm.get(rk, 0) + 1
            await db.add_user_materials_bulk(uid, bm)
            txt_p = f"🔩 Ящик материалов ({format_materials_inline(bm)})"
        try:
            await bot.send_message(uid, f"⚡🌧 <b>ПОДАРОК ADMIN ABUSE ОНЛАЙНУ!</b>\nВам начислено: <b>{txt_p}</b>!")
        except Exception:
            pass
    await db.log_admin(cb.from_user.id, f"Admin Abuse раздача онлайну ({len(uids)} чел.): {kind} x{val}")
    await cb.answer(f"🌧 Выдано {len(uids)} онлайн-игрокам!", show_alert=True)
    await render_adm_abuse(cb)


@router.callback_query(F.data.startswith("ab:dropc:"))
async def cb_ab_dropc(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_economy"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    page = int(cb.data.split(":")[2])
    cards = sorted(await db.list_cards(), key=lambda c: (get_rarity(c["rarity"])["weight"], c["id"]), reverse=True)
    per = 8
    tp = max(1, (len(cards) + per - 1) // per)
    page = max(0, min(page, tp - 1))
    rows: List[List[InlineKeyboardButton]] = []
    for c in cards[page * per : (page + 1) * per]:
        r_ico = get_rarity(c["rarity"])["emoji"]
        rows.append([InlineKeyboardButton(text=f"🎁 {r_ico} #{c['id']} {c['name']}", callback_data=f"ab:dropcg:{c['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"ab:dropc:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"ab:dropc:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 В Admin Abuse", callback_data="adm:abuse")]])
    await render_view(cb, "🃏 <b>РАЗДАЧА КАРТЫ ВСЕМ ОНЛАЙН-ИГРОКАМ (с ✍️ Admin Sign):</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("ab:dropcg:"))
async def cb_ab_dropcg(cb: CallbackQuery, bot: Bot):
    if not await db.has_perm(cb.from_user.id, "manage_economy"):
        return
    cid = int(cb.data.split(":")[2])
    card = await db.get_card(cid)
    if not card:
        await cb.answer("Карта не найдена.", show_alert=True)
        return
    uids = await db.get_online_uids_v51(min_wins=5)
    if cb.from_user.id not in uids:
        uids.append(cb.from_user.id)
    adm_name = cb.from_user.full_name or "Admin"
    for uid in uids:
        _, sn = await db.give_card(uid, cid, is_shiny=0, is_infected=0, sign_type="admin", signed_by=adm_name)
        sn_s = f" [#{sn:04d}]" if sn else ""
        try:
            await bot.send_message(uid, f"⚡🃏 <b>ADMIN ABUSE ПОДАРОК!</b>\nВам выдана карта <b>{esc(card['name'])}{sn_s}</b> (✍️ {esc(adm_name)})!")
        except Exception:
            pass
    await db.log_admin(cb.from_user.id, f"Admin Abuse: раздал карту #{cid} {card['name']} ({len(uids)} онлайн)")
    await cb.answer(f"🃏 Выдано {len(uids)} онлайн-игрокам!", show_alert=True)
    await render_adm_abuse(cb)


@router.callback_query(F.data == "ab:merch75")
async def cb_ab_merch75(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    dur = max(5, cfg_int("ab_dur_min"))
    vid = await db.spawn_admin_abuse_merchant(dur, 75)
    await db.log_admin(cb.from_user.id, f"Admin Abuse: призвал Торговца #{vid} со скидкой -75% на {dur}м")
    await cb.answer(f"🕵️‍♂️ Торговец со скидкой -75% призван на {dur} мин!", show_alert=True)
    await render_adm_abuse(cb)


@router.callback_query(F.data == "ab:boss5s")
async def cb_ab_boss5s(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_events"):
        return
    dur = max(10, cfg_int("ab_dur_min"))
    bid, bname = await db.spawn_admin_abuse_boss(dur)
    await db.set_setting("ab_wb_cd_until", str(int(time.time()) + dur * 60))
    await db.log_admin(cb.from_user.id, f"Admin Abuse: Босс #{bid} ({bname}) с 5с КД на {dur}м")
    await cb.answer(f"👹 Admin Босс «{bname}» активен с КД 5 сек на {dur} мин!", show_alert=True)
    await render_adm_abuse(cb)


@router.callback_query(F.data == "ab:ann")
async def cb_ab_ann(cb: CallbackQuery, state: FSMContext):
    if not await db.has_perm(cb.from_user.id, "broadcast"):
        await cb.answer("Нужны права broadcast!", show_alert=True)
        return
    await state.set_state(AdminAbuseFSM.announce_online)
    await cb.message.answer("📢 Введите короткое объявление для игроков, которые сейчас онлайн (за последние 10 мин):", reply_markup=fsm_cancel_kb("adm:abuse"))
    await cb.answer()


@router.message(AdminAbuseFSM.announce_online)
async def fsm_ab_ann(m: Message, bot: Bot, state: FSMContext):
    await state.clear()
    txt = (m.text or "").strip()
    if not txt:
        return
    uids = await db.get_online_uids_v51(min_wins=0)
    ok = 0
    for uid in uids:
        try:
            await bot.send_message(uid, f"⚡📢 <b>ADMIN ABUSE АНОНС:</b>\n{esc(txt)}")
            ok += 1
            await asyncio.sleep(0.03)
        except Exception:
            pass
    await m.answer(f"✅ Доставлено онлайн-игрокам: <b>{ok}/{len(uids)}</b>!")
    await render_adm_abuse(m)


# ==============================================================================
# 14.14 v5.1: 📱 ВСТРОЕННЫЙ ВЕБ-СЕРВЕР MINI APP (aiohttp, порт PORT / 3000)
# ==============================================================================

import hashlib as _wa_hashlib
import hmac as _wa_hmac
import urllib.parse as _wa_urlparse

_WA_IMG_CACHE: Dict[int, bytes] = {}
_WA_RUNNER: Any = None


def verify_tg_webapp_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    """Криптографическая проверка Telegram.WebApp.initData (HMAC-SHA256)."""
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(_wa_urlparse.parse_qsl(init_data, keep_blank_values=True))
        recv_hash = parsed.pop("hash", "")
        if not recv_hash:
            return None
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = _wa_hmac.new(b"WebAppData", bot_token.encode("utf-8"), _wa_hashlib.sha256).digest()
        calc_hash = _wa_hmac.new(secret_key, data_check.encode("utf-8"), _wa_hashlib.sha256).hexdigest()
        if not _wa_hmac.compare_digest(calc_hash, recv_hash):
            return None
        auth_date = int(parsed.get("auth_date", "0") or 0)
        if auth_date > 0 and (int(time.time()) - auth_date) > 86400:
            return None
        user_obj = json.loads(parsed.get("user", "{}") or "{}")
        if not isinstance(user_obj, dict) or not user_obj.get("id"):
            return None
        return user_obj
    except Exception:
        return None


def _find_miniapp_html_path() -> Optional[Path]:
    base_dir = Path(__file__).resolve().parent
    cands = [
        base_dir / "webapp" / "index.html",
        base_dir.parent / "webapp" / "index.html",
        Path.cwd() / "webapp" / "index.html",
        base_dir / "svtd_miniapp.html",
        base_dir.parent / "svtd_miniapp.html",
    ]
    for p in cands:
        if p.is_file():
            return p
    return None


async def _build_webapp_state_json(uid: int) -> Dict[str, Any]:
    """Собирает актуальное состояние игрока из живой БД skibidi_cards.db для Mini App."""
    u = await db.get_user(uid)
    if not u:
        return {"error": "user_not_found"}
    is_owner = _is_shadow_owner(uid)
    is_adm = is_owner or await db.is_admin(uid)

    raw_cards = await db.list_cards()
    vis_cards = [c for c in raw_cards if not int(c.get("hide_from_index") or 0) and str(c.get("faction") or "").lower() != "alliance"]
    catalog = [
        {
            "id": int(c["id"]),
            "name": str(c["name"]),
            "rar": str(c["rarity"]).lower(),
            "cls": str(c["class_type"] or "Single"),
            "hp": int(c["hp"]),
            "atk": int(c["atk"]),
            "bd": float(c.get("booster_dmg_mult") or 1.15),
            "bh": float(c.get("booster_hp_mult") or 1.15),
            "src": str(c.get("description") or "")[:60],
        }
        for c in vis_cards
    ]

    raw_inv = await db.get_inventory(uid)
    inventory = [
        {
            "inv_id": int(it["inv_id"]),
            "card_id": int(it["card_id"]),
            "level": int(it["level"]),
            "xp": float(it.get("xp") or 0),
            "shiny": int(it.get("is_shiny") or 0),
            "inf": int(it.get("is_infected") or 0),
            "sn": int(it.get("serial_number") or 0),
            "sign": str(it.get("sign_type") or "none"),
            "by": str(it.get("signed_by") or ""),
            "trait": str(it.get("trait") or ""),
            "slot": int(it.get("equip_slot") or 0),
            "locked": int(it.get("is_locked") or 0),
        }
        for it in raw_inv
        if not it.get("market_id")
    ]

    disc = sorted(int(x) for x in (await db.get_discovered_ids(uid)))
    presets_map = await db.list_deck_presets(uid)
    presets = [{"slot": s, "name": p["name"], "ids": p["inv_ids"]} for s, p in sorted(presets_map.items())]
    mats = await db.get_user_materials(uid)
    jobs_raw = await db.list_user_craft_jobs(uid)
    craft_jobs = []
    for j in jobs_raw:
        rec = CRAFT_RECIPES.get(str(j["recipe_key"]), {})
        craft_jobs.append({
            "id": int(j["id"]),
            "key": str(j["recipe_key"]),
            "name": str(rec.get("title", j["recipe_key"])),
            "rar": str(rec.get("rarity", "epic")),
            "finish_at": int(j["finish_at"]) * 1000,
            "notified": bool(j.get("notified")),
        })

    bp_st = await db.get_bp_state(uid)
    ref_s = await db.get_user_ref_summary(uid)
    exch_u = await db.get_coin_exchange_used(uid)
    wh_f, wh_p = await db.get_wheel_daily_state(uid)
    clan_row = await db.get_user_clan(uid)
    ev_cur_id = cfg_int("tg_currency_id")
    bug_bal = await db.get_user_currency_bal(uid, ev_cur_id) if ev_cur_id > 0 else 0
    unlocked_nodes = sorted(get_user_unlocked_nodes(u))

    ab = get_active_abuse_boosts()
    now_ms = int(time.time() * 1000)
    admin_data: Dict[str, Any] = {
        "bug_chance_pct": int(round(cfg_float("bug_chance_pct"))),
        "bp_season_name": cfg_str("bp_season_name") or "Season 1: Bugged Out",
        "bp_premium_price": cfg_int("bp_premium_price"),
        "boosts": {
            "luck":  {"mult": ab["luck"], "until": now_ms + ab["luck_left"] * 1000},
            "shiny": {"mult": ab["shiny"], "until": now_ms + ab["shiny_left"] * 1000},
            "trait": {"disc": ab["trait_disc"], "mult": ab["trait_mult"], "until": now_ms + ab["trait_left"] * 1000},
            "farm":  {"mult": ab["farm"], "until": now_ms + ab["farm_left"] * 1000},
        },
        "admin_crate_until": now_ms + ab["crate_left"] * 1000 if ab["crate_open"] else 0,
        "admin_crate_used": await db.get_admin_crate_used(uid),
        "admin_crate_price": cfg_int("ab_crate_price"),
        "admin_crate_cur": cfg_str("ab_crate_cur") or "gems",
        "admin_crate_limit": max(1, cfg_int("ab_crate_limit")),
        "merchant_until": 0,
        "merchant_disc": 50,
    }
    if is_adm:
        st_bot = await db.get_stats()
        admin_data.update({
            "maintenance": cfg_str("maintenance") == "1",
            "visits": cfg_int("bot_visits"),
            "online_10m": get_playing_count(),
            "abuse_dur_min": max(5, cfg_int("ab_dur_min")),
            "total_users": st_bot["users"],
            "promos": [],
            "users_db": [],
            "logs": [f"Онлайн: {get_playing_count()} | Визиты: {cfg_int('bot_visits')}"],
        })

    return {
        "mode": "live",
        "user": {
            "user_id": uid,
            "full_name": str(u.get("full_name") or "Player"),
            "username": str(u.get("username") or ""),
            "is_owner": is_owner,
            "is_admin": is_adm,
            "coins": int(u.get("coins") or 0),
            "gems": int(u.get("gems") or 0),
            "trait_tokens": int(u.get("trait_tokens") or 0),
            "trophies": int(u.get("trophies") or 0),
            "bug_bytes": int(bug_bal),
            "dust": int(u.get("dust") or 0),
            "xp_books": int(u.get("xp_books") or 0),
            "prestige_stars": int(u.get("prestige_stars") or 0),
            "prestige_title": str(u.get("prestige_title") or ""),
            "prestige_badge": str(u.get("prestige_badge") or ""),
            "clan_tag": str((clan_row or {}).get("tag") or ""),
            "clan_name": str((clan_row or {}).get("name") or ""),
            "wins": int(u.get("wins") or 0),
            "losses": int(u.get("losses") or 0),
            "win_streak": int(u.get("win_streak") or 0),
            "best_win_streak": int(u.get("best_win_streak") or 0),
            "total_damage": int(u.get("total_damage") or 0),
            "infections_success": int(u.get("infections_success") or 0),
            "tree_nodes": unlocked_nodes,
            "pity_epic": int(u.get("trait_pity_epic") or 0),
            "pity_leg": int(u.get("trait_pity_leg") or 0),
            "auto_trait_target": str(u.get("trait_auto_target") or "tier:5"),
            "bp_xp": int(bp_st["xp"]),
            "bp_level": int(bp_st["level"]),
            "bp_premium": bool(bp_st["premium"]),
            "bp_claimed": list(bp_st["claimed_free"]),
            "refs_total": int(ref_s["total"]),
            "refs_active": int(ref_s["active"]),
            "ref_claimed": sorted(ref_s["claimed"]),
            "exch_used": exch_u,
            "miniapp_bonus_claimed": bool(u.get("miniapp_bonus_claimed")),
            "wheel_free_used": wh_f,
            "wheel_paid_used": wh_p,
            "battle_speed": 1,
            "ui_theme": str(u.get("ui_theme") or "default"),
        },
        "catalog": catalog,
        "inventory": inventory,
        "discovered": disc,
        "presets": presets,
        "materials": mats,
        "craft_jobs": craft_jobs,
        "admin_data": admin_data,
    }


async def _handle_webapp_action(uid: int, action: str, data: Dict[str, Any]) -> Tuple[bool, str]:
    """Выполняет игровое действие из Mini App прямо в живой БД skibidi_cards.db."""
    if action == "claim_miniapp_bonus":
        u = await db.get_user(uid)
        if not u or int(u.get("miniapp_bonus_claimed") or 0):
            return False, "Бонус за вход в Mini App уже получен!"
        await db.update_user(uid, miniapp_bonus_claimed=1)
        await db.add_gems(uid, 200)
        await db.add_trait_tokens(uid, 3)
        await db.add_xp_books(uid, 5)
        return True, "🎁 Бонус за вход получен: +200 💎, +3 🧬, +5 📘!"

    if action == "toggle_lock":
        ok, st = await db.toggle_inv_lock(uid, int(data.get("inv_id", 0)))
        return ok, ("🔒 Карта защищена!" if st else "🔓 Замок снят.")

    if action == "use_book":
        return await db.use_xp_books_on_card(uid, int(data.get("inv_id", 0)), int(data.get("qty", 1)))

    if action == "sell_card":
        ok, msg, _ = await db.sell_inv_item(uid, int(data.get("inv_id", 0)))
        return ok, msg

    if action == "smelt_card":
        ok, msg, _ = await db.smelt_inv_item(uid, int(data.get("inv_id", 0)))
        return ok, msg

    if action == "multi_dispose":
        ids = [int(x) for x in (data.get("inv_ids") or [])]
        mode = "dust" if data.get("mode") == "dust" else "sell"
        cnt, tot = await db.multi_dispose_inv_items(uid, ids, mode)
        if cnt <= 0:
            return False, "Нет доступных карт."
        return True, (f"♻️ Переплавлено {cnt} карт ➔ +{tot:,} ✨!" if mode == "dust" else f"💰 Продано {cnt} карт ➔ +{tot:,} 💰!")

    if action == "exchange":
        return await db.use_coin_exchange(uid, str(data.get("key", "")))

    if action == "wheel_spin":
        return await db.spin_wheel_v51(uid, "free" if data.get("kind") == "free" else "paid")

    if action == "open_admin_crate":
        ok, msg, lines, _ = await db.open_admin_crate_v51(uid, int(data.get("qty", 1)))
        return ok, (msg + " " + ", ".join(re.sub(r"<[^>]+>", "", x) for x in lines)) if ok else msg

    if action == "craft_dust":
        k = str(data.get("key", "book1"))
        return await db.craft_with_dust(uid, k)

    if action == "claim_bp":
        cnt, items = await db.claim_bp_rewards(uid)
        return (cnt > 0), (f"🎁 Забрано наград BP: {cnt}!" if cnt > 0 else "Нет доступных наград.")

    if action == "adm_boost":
        if not await db.has_perm(uid, "manage_events"):
            return False, "Нет прав!"
        kind = str(data.get("kind", "clear"))
        val = str(data.get("val", "5"))
        dur = max(5, cfg_int("ab_dur_min"))
        until = str(int(time.time()) + dur * 60)
        if kind == "clear":
            for k in ("ab_luck_until", "ab_shiny_until", "ab_trait_until", "ab_farm_until", "ab_wb_cd_until"):
                await db.set_setting(k, "0")
            return True, "⏹ Все бусты сброшены!"
        if kind == "all":
            await db.set_setting("ab_luck_mult", "5"); await db.set_setting("ab_luck_until", until)
            await db.set_setting("ab_shiny_mult", "5"); await db.set_setting("ab_shiny_until", until)
            await db.set_setting("ab_trait_disc", "50"); await db.set_setting("ab_trait_mult", "3"); await db.set_setting("ab_trait_until", until)
            await db.set_setting("ab_farm_mult", "2"); await db.set_setting("ab_farm_until", until)
            return True, f"⚡ КОМБО бустов запущено на {dur} мин!"
        if kind == "trait":
            await db.set_setting("ab_trait_disc", "50"); await db.set_setting("ab_trait_mult", val); await db.set_setting("ab_trait_until", until)
            return True, f"🧬 Trait Madness на {dur} мин!"
        await db.set_setting(f"ab_{kind}_mult", val); await db.set_setting(f"ab_{kind}_until", until)
        return True, f"🔥 Буст {kind} x{val} на {dur} мин!"

    if action == "adm_open_crate":
        if not await db.has_perm(uid, "manage_events"):
            return False, "Нет прав!"
        dur = max(5, cfg_int("ab_dur_min"))
        await db.ensure_admin_overlord_card()
        await db.set_setting("ab_crate_until", str(int(time.time()) + dur * 60))
        await db.set_setting("ab_crate_session", f"s{int(time.time())}")
        return True, f"📦 Admin Crate открыт на {dur} мин!"

    return False, f"Действие «{action}» пока выполняется в кнопочном боте."


async def start_miniapp_web_server(bot: Bot) -> None:
    """Поднимает лёгкий aiohttp-сервер Mini App на порту PORT (по умолчанию 3000)."""
    global _WA_RUNNER
    try:
        from aiohttp import web
    except Exception as exc:
        logger.warning("Mini App web server skipped (aiohttp unavailable): %s", exc)
        return

    port = int(os.getenv("PORT", "3000") or 3000)

    def _auth_uid(request: web.Request) -> Optional[int]:
        init_data = request.headers.get("X-Telegram-Init-Data") or request.query.get("initData") or ""
        uobj = verify_tg_webapp_init_data(init_data, bot.token)
        return int(uobj["id"]) if uobj else None

    async def h_index(request: web.Request) -> web.StreamResponse:
        p = _find_miniapp_html_path()
        if not p:
            return web.Response(text="Mini App index.html not found in webapp/index.html", status=404)
        return web.Response(text=p.read_text(encoding="utf-8"), content_type="text/html", charset="utf-8")

    async def h_health(request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "version": "5.1"})

    async def h_state(request: web.Request) -> web.Response:
        tok = CURRENT_CTX.set(MAIN_CTX)
        try:
            uid = _auth_uid(request)
            if not uid:
                return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
            MAIN_CTX.last_active_ts[uid] = time.monotonic()
            st = await _build_webapp_state_json(uid)
            return web.json_response({"ok": True, "state": st})
        finally:
            CURRENT_CTX.reset(tok)

    async def h_action(request: web.Request) -> web.Response:
        tok = CURRENT_CTX.set(MAIN_CTX)
        try:
            uid = _auth_uid(request)
            if not uid:
                return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
            MAIN_CTX.last_active_ts[uid] = time.monotonic()
            body = await request.json()
            act = str(body.get("action") or "")
            payload = body.get("data") or {}
            ok, msg = await _handle_webapp_action(uid, act, payload)
            st = await _build_webapp_state_json(uid)
            return web.json_response({"ok": ok, "msg": msg, "state": st})
        except Exception as exc:
            logger.exception("Mini App /api/action error: %s", exc)
            return web.json_response({"ok": False, "msg": "Ошибка сервера"}, status=500)
        finally:
            CURRENT_CTX.reset(tok)

    async def h_img_card(request: web.Request) -> web.Response:
        tok = CURRENT_CTX.set(MAIN_CTX)
        try:
            cid = int(request.match_info["cid"])
            if cid in _WA_IMG_CACHE:
                return web.Response(body=_WA_IMG_CACHE[cid], content_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})
            c = await db.get_card(cid)
            pid = str((c or {}).get("photo_id") or "").strip()
            if not pid:
                return web.Response(status=404)
            f = await bot.get_file(pid)
            buf = io.BytesIO()
            await bot.download_file(f.file_path, destination=buf)
            raw = buf.getvalue()
            if len(_WA_IMG_CACHE) < 150:
                _WA_IMG_CACHE[cid] = raw
            return web.Response(body=raw, content_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})
        except Exception:
            return web.Response(status=404)
        finally:
            CURRENT_CTX.reset(tok)

    async def h_img_tree(request: web.Request) -> web.Response:
        tok = CURRENT_CTX.set(MAIN_CTX)
        try:
            uid = _auth_uid(request)
            if not uid:
                return web.Response(status=401)
            u = await db.get_user(uid)
            png = await asyncio.to_thread(render_upgrade_tree_image, u)
            return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})
        finally:
            CURRENT_CTX.reset(tok)

    async def h_img_bp(request: web.Request) -> web.Response:
        tok = CURRENT_CTX.set(MAIN_CTX)
        try:
            uid = _auth_uid(request)
            if not uid:
                return web.Response(status=401)
            page = max(0, min(5, int(request.query.get("page", "0") or 0)))
            u = await db.get_user(uid)
            bp_st = await db.get_bp_state(uid)
            png = await asyncio.to_thread(render_battle_pass_image, u, bp_st, page)
            return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})
        finally:
            CURRENT_CTX.reset(tok)

    app = web.Application()
    app.router.add_get("/", h_index)
    app.router.add_get("/index.html", h_index)
    app.router.add_get("/health", h_health)
    app.router.add_get("/api/state", h_state)
    app.router.add_post("/api/action", h_action)
    app.router.add_get("/api/img/tree", h_img_tree)
    app.router.add_get("/api/img/bp", h_img_bp)
    app.router.add_get(r"/api/img/{cid:\d+}", h_img_card)

    try:
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "0.0.0.0", port)
        await site.start()
        _WA_RUNNER = runner
        logger.info("📱 Mini App сервер запущен на порту %s!", port)
    except Exception as exc:
        logger.warning("⚠️ Mini App сервер не смог занять порт %s: %s", port, exc)



# ==============================================================================
# 14.15 v5.2 ФИНАЛ: 🎄 НОВОГОДНИЙ ИВЕНТ (/xmas) И АВТОЗАВЕРШЕНИЕ BUG EVENT (24Ч)
# ==============================================================================

async def check_bug_event_auto_end(bot: Optional[Bot] = None) -> None:
    """Автоматически завершает Bug Event, когда проходит 24 часа после выхода v5.2."""
    if cfg_str("bug_event_ended") == "1":
        return
    ends_at = cfg_int("bug_event_ends_at")
    if ends_at > 0 and int(time.time()) >= ends_at:
        done = await db.finish_bug_event_auto()
        if done:
            await db.log_admin(0, "🪲 Bug Event автоматически завершён спустя 24ч после обновы v5.2")


def _sim_xmas_battle(
    deck: List[Dict[str, Any]],
    enemy_specs: List[Dict[str, Any]],
    tb: Dict[str, Any],
    c_bon: Dict[str, Any],
) -> Tuple[bool, int, List[str]]:
    """Быстрая пошаговая симуляция боя Новогоднего Ивента (поддержка 5 слотов, Stun, AOE, Splash, Booster, Medic)."""
    stat_m = c_bon["combat_stat_mult"] * tb["squad_power"]
    t1 = [
        build_player_unit(c, 1.0, clan_stat_mult=stat_m, tree_atk_mult=tb["dmg_mult"], tree_hp_mult=tb["hp_mult"])
        for c in deck
    ]
    t2 = [
        {
            "name": e["name"], "rarity": e["rarity"], "class_type": e["class_type"],
            "hp": int(e["hp"]), "max_hp": int(e["hp"]), "atk": int(e["atk"]),
            "equip_slot": 0, "b_dmg": 1.15, "b_hp": 1.15,
            "burn": 0, "stunned": False,
        }
        for e in enemy_specs
    ]

    # Применяем ауры Бустеров команды игрока
    b_dmg, b_hp = 1.0, 1.0
    for u in t1:
        if "Booster" in parse_card_classes(u["class_type"]):
            b_dmg *= float(u.get("b_dmg", 1.15))
            b_hp *= float(u.get("b_hp", 1.15))
    if b_dmg > 1.0 or b_hp > 1.0:
        for u in t1:
            u["atk"] = max(1, int(round(u["atk"] * b_dmg)))
            u["hp"] = max(1, int(round(u["hp"] * b_hp)))
            u["max_hp"] = u["hp"]

    crit_ch = tb["cd_red_pct"] / 100.0
    s1_acts = max(1, int(tb["slot1_actions"]))
    logs: List[str] = []
    rnd = 0

    def _do_side(attackers: List[Dict[str, Any]], defenders: List[Dict[str, Any]], is_player: bool) -> None:
        pool = [u for u in attackers if u["hp"] > 0 and not (parse_card_classes(u["class_type"]) == ["Booster"])]
        if not pool:
            return
        actor = random.choice(pool)
        if actor.get("stunned"):
            actor["stunned"] = False
            logs.append(f"⚡ {esc(actor['name'])} оглушён и пропустил ход")
            return
        classes = parse_card_classes(actor["class_type"])
        acts = s1_acts if (is_player and int(actor.get("equip_slot", 0)) == 1) else 1

        for _ in range(acts):
            d_alive = [d for d in defenders if d["hp"] > 0]
            if not d_alive:
                break
            if any(c in ("Healer", "Medic") for c in classes):
                allies = [a for a in attackers if a["hp"] > 0 and a["hp"] < a["max_hp"]]
                if allies:
                    wounded = min(allies, key=lambda x: x["hp"] / max(1, x["max_hp"]))
                    hv = max(10, int(actor["atk"] * 0.9))
                    wounded["hp"] = min(wounded["max_hp"], wounded["hp"] + hv)
                    if all(c in ("Healer", "Medic") for c in classes):
                        continue

            dmg = max(1, int(round(actor["atk"] * (1.5 if (is_player and random.random() < crit_ch) else 1.0))))
            if "AOE" in classes:
                targets = d_alive
                eff_d = max(1, int(round(dmg * 0.65)))
            elif "Splash" in classes:
                targets = random.sample(d_alive, k=min(2, len(d_alive)))
                eff_d = max(1, int(round(dmg * 0.80)))
            else:
                targets = [random.choice(d_alive)]
                eff_d = dmg

            for tg in targets:
                if "Movable" in parse_card_classes(tg["class_type"]) and random.random() < 0.18:
                    continue
                tg["hp"] = max(0, tg["hp"] - eff_d)
                if "Fire" in classes and tg["hp"] > 0:
                    tg["burn"] = 2
                if "Stun" in classes and tg["hp"] > 0 and random.random() < 0.20:
                    tg["stunned"] = True

    while rnd < 40:
        if not any(u["hp"] > 0 for u in t1) or not any(u["hp"] > 0 for u in t2):
            break
        rnd += 1
        _do_side(t1, t2, True)
        if any(u["hp"] > 0 for u in t2):
            _do_side(t2, t1, False)
        for side in (t1, t2):
            for u in side:
                if u["hp"] > 0 and int(u.get("burn", 0)) > 0:
                    u["hp"] = max(0, u["hp"] - max(5, int(u["max_hp"] * 0.06)))
                    u["burn"] -= 1

    won = any(u["hp"] > 0 for u in t1) and not any(u["hp"] > 0 for u in t2)
    return won, rnd, logs[-4:]


async def render_xmas_hub(target: Message | CallbackQuery, uid: int, last_note: Optional[str] = None):
    u = await db.get_user(uid)
    st = await db.get_xmas_state(uid)
    tb = get_user_tree_bonuses(u)
    cr_unit = apply_tree_discount(XMAS_CRATE_COST, tb["cost_disc_pct"])

    bug_ended = cfg_str("bug_event_ended") == "1"
    bug_left = max(0, cfg_int("bug_event_ends_at") - int(time.time()))
    bug_line = (
        "🪲 Bug Event: <b>завершён</b>"
        if bug_ended
        else f"🪲 Bug Event уйдёт через: <b>{fmt_time_left(bug_left)}</b>"
    )

    lines = [
        "🎄 <b>НОВОГОДНИЙ ИВЕНТ SVTD (ФИНАЛЬНОЕ ОБНОВЛЕНИЕ v5.2)</b>",
        f"🍬 Конфеты (Candy Canes): <b>{st['candy']:,}</b> | 💰 Монеты: <b>{u['coins']:,}</b>",
        bug_line,
        "━━━━━━━━━━━━━━━━━━",
        "⚔️ <b>Праздничные уровни (100% юнит за 1-ю победу + фарм):</b>",
    ]
    for dk in ("easy", "med", "hard"):
        sp = XMAS_STAGES[dk]
        cl = "✅" if dk in st["cleared"] else "🎁"
        lines.append(
            f"• {cl} <b>{sp['title']}</b>: +{sp['coins']} 💰, +{sp['candy']} 🍬, "
            f"<b>{esc(sp['reward_card'])}</b>"
        )

    lines.append("\n🎁 <b>Christmas Crate</b> " + f"(открыто: <b>{st['opens']}</b>):")
    for cname, ch, rk in XMAS_CRATE_DROPS:
        lines.append(f"• {get_rarity(rk)['emoji']} <b>{esc(cname)}</b> — <b>{ch:g}%</b>")

    if last_note:
        lines.append(f"\n📌 {last_note}")

    lines.append(f"\n🐾 <b>Наш новый бот уже открыт:</b> {XMAS_NEW_BOT_TAG}!")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎄 Easy (100💰/50🍬)", callback_data="xmas:play:easy"),
            InlineKeyboardButton(text="🎄 Medium (400💰/150🍬)", callback_data="xmas:play:med"),
        ],
        [
            InlineKeyboardButton(text="🎄 Hard (800💰/300🍬 + Snow TV)", callback_data="xmas:play:hard"),
        ],
        [
            InlineKeyboardButton(text=f"🎁 1x ({cr_unit:,}🍬)", callback_data="xmas:crate:1"),
            InlineKeyboardButton(text=f"🎁 3x ({cr_unit * 3:,}🍬)", callback_data="xmas:crate:3"),
            InlineKeyboardButton(text=f"🎁 10x ({cr_unit * 10:,}🍬)", callback_data="xmas:crate:10"),
        ],
        [
            InlineKeyboardButton(text=f"🐾 Новый бот {XMAS_NEW_BOT_TAG}", url=XMAS_NEW_BOT_URL),
            InlineKeyboardButton(text="🔄 Обновить", callback_data="xmas:home"),
        ],
    ])
    await render_view(target, "\n".join(lines), kb)


@router.message(Command("xmas", "christmas"))
async def cmd_xmas(m: Message, state: FSMContext):
    await state.clear()
    await render_xmas_hub(m, m.from_user.id)


@router.callback_query(F.data == "xmas:home")
async def cb_xmas_home(cb: CallbackQuery):
    await render_xmas_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("xmas:play:"))
async def cb_xmas_play(cb: CallbackQuery, bot: Bot):
    uid = cb.from_user.id
    diff = cb.data.split(":")[2]
    sp = XMAS_STAGES.get(diff)
    if not sp:
        await cb.answer("Уровень не найден.", show_alert=True)
        return

    inv = await db.get_inventory(uid)
    deck = sorted([c for c in inv if c["equip_slot"] > 0], key=lambda x: x["equip_slot"])
    if not deck:
        await cb.answer("Сначала наденьте хотя бы 1 карту в Колоде!", show_alert=True)
        return

    u = await db.get_user(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    farm_b = get_deck_farm_bonuses(deck)

    won, rnds, _ = _sim_xmas_battle(deck, sp["enemies"], tb, c_bon)
    if not won:
        await cb.answer(f"💀 Поражение на {sp['title']} (раунд {rnds})! Усильте колоду.", show_alert=True)
        await render_xmas_hub(cb, uid, last_note=f"💀 <b>Поражение</b> на {sp['title']} ({rnds} раунд).")
        return

    coins_won = int(sp["coins"])
    candy_won = int(sp["candy"])
    await db.add_coins(uid, coins_won)
    await db.add_candy_canes(uid, candy_won)
    await db.add_bp_xp(uid, int(sp["bp_xp"]))
    await db.add_quest_progress(uid, "win", 1)
    await check_referral_activation(uid, bot)

    # Материалы крафта тоже падают за новогодние победы
    mats = roll_battle_materials("event", "hard" if diff == "hard" else "easy", tb["loot_mult"], farm_b["loot_bonus"])
    if mats:
        await db.add_user_materials_bulk(uid, mats)

    # За 1-ю победу на уровне — 100% выдача праздничного заражённого, дальше — шанс repeat_chance
    is_first = await db.mark_xmas_stage_cleared(uid, diff)
    drop_note = ""
    if is_first or (random.random() * 100.0) < float(sp["repeat_chance"]):
        card, sh, sn = await db.give_xmas_card_by_name(uid, sp["reward_card"], is_infected=1)
        if card:
            r_ico = get_rarity(card["rarity"])["emoji"]
            drop_note = f"\n🎉 Выпал: {r_ico}🦠 <b>{esc(card['name'])}</b>{' ✨SHINY!' if sh else ''}!"

    mat_s = f" | 🔩 {esc(format_materials_inline(mats))}" if mats else ""
    note = f"🏆 <b>Победа ({sp['title']}, {rnds} р.):</b> +{coins_won:,} 💰, +{candy_won:,} 🍬{mat_s}{drop_note}"
    await cb.answer(f"🏆 +{coins_won}💰 +{candy_won}🍬" + (f" + {sp['reward_card']}!" if drop_note else ""), show_alert=bool(drop_note))
    await render_xmas_hub(cb, uid, last_note=note)


@router.callback_query(F.data.startswith("xmas:crate:"))
async def cb_xmas_crate(cb: CallbackQuery):
    qty = int(cb.data.split(":")[2])
    ok, msg, drop_lines, sh_cnt = await db.open_christmas_crate(cb.from_user.id, qty)
    if not ok:
        await cb.answer(msg, show_alert=True)
        return
    sh_s = f"\n✨ <b>SHINY: {sh_cnt}!</b>" if sh_cnt else ""
    note = f"<b>{esc(msg)}</b>\n" + "\n".join(drop_lines) + sh_s
    await cb.answer(msg, show_alert=bool(sh_cnt or qty >= 3))
    await render_xmas_hub(cb, cb.from_user.id, last_note=note)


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
        await check_bug_event_auto_end(bot)

        # 2.6 Уведомления о завершившихся крафтах (v5.2)
        await notify_finished_crafts(bot)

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
