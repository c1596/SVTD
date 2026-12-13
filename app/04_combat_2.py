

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


# -------------------- 🤖 ТРЁХУРОВНЕВАЯ ЗАЩИТА ОТ АВТОКЛИКЕРОВ (v5.2) --------------------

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
    if cfg_int("anti_autoclicker") != 1 or shadow_has_any(CURRENT_USER_ID.get()):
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
    if cfg_int("anti_autoclicker") != 1 or shadow_has_any(CURRENT_USER_ID.get()):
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
        farm_b = get_deck_farm_bonuses(deck)
        idx_b = await db.get_user_index_bonuses(uid)
        ab_b = get_active_abuse_boosts()
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        rank_idx, r_name, _, r_rew_mult, r_inf_bonus = get_rank_info(u["trophies"])
        d_name, _, d_rew_scale, _, d_inf_bonus = DIFFICULTIES[diff_key]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"] * ab_b["luck"] * (10.0 if get_shadow_cached(uid).get("luck") else 1.0)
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

        t1 = [build_player_unit(c, 1.3 if mods.get("mod_player_hp") else 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"], tree_atk_mult=tb["dmg_mult"] * idx_b["stat_mult"], tree_hp_mult=tb["hp_mult"] * idx_b["stat_mult"]) for c in deck]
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
        _apply_shadow_combat_to_team(t1, uid)
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"{get_battle_sides()[1]} {d_name}", logs)

        dmg_tracker: Dict[int, float] = {}
        infected_drops: List[Dict[str, Any]] = []
        crit_ch = (0.20 if mods.get("mod_player_crit") else 0.0) + (tb["cd_red_pct"] / 100.0)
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
                    trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"],
                    event_coins=c_event_mult,
                    is_endgame=is_endgame,
                ) * ws_mult)),
            )
            base_tr = random.randint(1, 2) if rank_idx >= 29 else max(5, 18 - int((rank_idx / 28) * 11))
            tr_won = max(1, int(base_tr * d_rew_scale * max(0.5, 1.0 + mod_tr_d) * cfg_float("battle_trophies_mult")))
            if get_shadow_cached(uid).get("farm"):
                coins_won *= 5
            coins_won = max(10, int(round(coins_won * idx_b["coins_mult"] * ab_b["farm"])))
            await db.add_coins(uid, coins_won)
            await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, 10 if (is_endgame or diff_key in ("nightmare", "crazy")) else 6, apply_streak=True)

            cp_gained = await _award_clan_war_cp_with_traits(uid, 20 if is_endgame else 10, deck)

            gems_won = 0
            gem_ch = cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"] + farm_b["gem_ch_bonus"] + mod_gem_d + (5.0 if is_endgame else 0.0)
            if (random.random() * 100.0) < gem_ch:
                g_min = max(1, cfg_int("gem_drop_min"))
                g_max = max(g_min, cfg_int("gem_drop_max"))
                gems_won = max(1, int(round(random.randint(g_min, g_max) * d_rew_scale * c_bon["gem_amt_mult"] * tb["loot_mult"] * (1.0 + farm_b["loot_bonus"]))) + int(tr_bon["gem_flat"]))
                if gems_won > 0 and get_shadow_cached(uid).get("farm"):
                    gems_won *= 3
                if gems_won > 0:
                    gems_won = max(1, int(round(gems_won * idx_b["loot_mult"] * ab_b["farm"])))
                await db.add_gems(uid, gems_won)

            mat_drops = roll_battle_materials("arena", diff_key, tb["loot_mult"] * idx_b["loot_mult"], farm_b["loot_bonus"])
            if mat_drops:
                await db.add_user_materials_bulk(uid, mat_drops)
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
            if mat_drops:
                res_lines.append(f"🔩 Материалы: <b>{esc(format_materials_inline(mat_drops))}</b>")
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

        if winner == 1:
            await check_referral_activation(uid, origin.bot)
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
        farm_b = get_deck_farm_bonuses(deck)
        idx_b = await db.get_user_index_bonuses(uid)
        ab_b = get_active_abuse_boosts()
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, r_name, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        stage = await db.get_hq_stage(zone, diff_key)
        if not stage:
            return
        zobj = get_hq_zone(zone)
        zone_title, side_label = (zobj["title"], zobj["enemy_side_label"]) if zobj else (zone, zone)
        d_label = HQ_DIFFS[diff_key][0]
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"] * ab_b["luck"] * (10.0 if get_shadow_cached(uid).get("luck") else 1.0)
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

        t1 = [build_player_unit(c, 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"], tree_atk_mult=tb["dmg_mult"] * idx_b["stat_mult"], tree_hp_mult=tb["hp_mult"] * idx_b["stat_mult"]) for c in deck]
        t2 = await generate_hq_enemy_team(stage, player_trophies=u["trophies"])
        if not t2:
            await origin.answer("❌ В этом штабе не настроены враги!")
            return

        logs: List[str] = []
        _apply_shadow_combat_to_team(t1, uid)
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
            perform_combat_turn(t1, t2, True, logs, dmg_tracker, dummy_drops, 0.0, 1.0, tb["cd_red_pct"] / 100.0, False, tb["slot1_actions"], 0.0)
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
                trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"],
                event_coins=c_event_mult,
            ) * ws_mult)))
            g_min, g_max = max(0, int(stage["gems_min"])), max(0, int(stage["gems_max"]))
            gems_won = int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"] * tb["loot_mult"] * (1.0 + farm_b["loot_bonus"]))) + int(tr_bon["gem_flat"]) if g_max > 0 else 0
            tr_won = max(0, int(round(int(stage["trophies_win"]) * cfg_float("battle_trophies_mult"))))

            if get_shadow_cached(uid).get("farm"):
                coins_won *= 5
            coins_won = max(10, int(round(coins_won * idx_b["coins_mult"] * ab_b["farm"])))
            await db.add_coins(uid, coins_won)
            if gems_won > 0:
                if gems_won > 0 and get_shadow_cached(uid).get("farm"):
                    gems_won *= 3
                if gems_won > 0:
                    gems_won = max(1, int(round(gems_won * idx_b["loot_mult"] * ab_b["farm"])))
                await db.add_gems(uid, gems_won)
            if tr_won > 0:
                await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, 10 if diff_key in ("insane", "crazy") else 6, apply_streak=True)
            cp_gained = await _award_clan_war_cp_with_traits(uid, 20 if is_endgame else 10, deck)

            mat_drops = roll_battle_materials("hq", f"{zone}:{diff_key}", tb["loot_mult"] * idx_b["loot_mult"], farm_b["loot_bonus"])
            if mat_drops:
                await db.add_user_materials_bulk(uid, mat_drops)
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
            if mat_drops:
                res_lines.append(f"🔩 Материалы: <b>{esc(format_materials_inline(mat_drops))}</b>")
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

        if winner == 1:
            await check_referral_activation(uid, origin.bot)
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
    if cfg_str("bug_event_ended") == "1":
        try:
            await origin.answer("🪲 Bug Event завершился! Переходите в 🎄 /xmas.")
        except Exception:
            pass
        return
    tok = CURRENT_CTX.set(ctx)
    bid = uuid.uuid4().hex[:10]
    ctx.active_battles[bid] = {"uid": uid, "surrendered": False, "started_at": time.monotonic()}
    try:
        u = await db.get_user(uid)
        tb = get_user_tree_bonuses(u)
        c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
        tr_bon = _sum_deck_trait_bonuses(deck)
        farm_b = get_deck_farm_bonuses(deck)
        idx_b = await db.get_user_index_bonuses(uid)
        ab_b = get_active_abuse_boosts()
        gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
        _, _, _, _, r_inf_bonus = get_rank_info(u["trophies"])
        m_name = TG_MODES[mode_key]
        tg_name = cfg_str("tg_name") or "🪲 Bug Event"
        allow_inf = cfg_str("tg_allow_infect") == "1"
        l_mult, _, c_event_mult, _ = get_active_events()
        eff_inf_mult = l_mult * tb["infect"] * ab_b["luck"] * (10.0 if get_shadow_cached(uid).get("luck") else 1.0)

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

        t1 = [build_player_unit(c, 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"], tree_atk_mult=tb["dmg_mult"] * idx_b["stat_mult"], tree_hp_mult=tb["hp_mult"] * idx_b["stat_mult"]) for c in deck]
        t2 = await generate_tg_enemy_team(mode_key)
        if not t2:
            await origin.answer("❌ Для этой сложности Ивента не выбраны враги!")
            return

        # 💀 Скейлинг под топов на Hard & Insane (> 5 000 🏆: +6% HP / +5% ATK за каждые 5k, кап +35%/+25%)
        if mode_key in ("hard", "insane") and int(u["trophies"]) > 5000:
            steps_5k = (int(u["trophies"]) - 5000) / 5000.0
            sc_hp = 1.0 + min(0.35, steps_5k * 0.06)
            sc_atk = 1.0 + min(0.25, steps_5k * 0.05)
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
                    e["hp"] = int(round(e["hp"] * 1.25))
                    e["max_hp"] = e["hp"]
                    e["atk"] = int(round(e["atk"] * 1.15))
            logs.append("💾 <b>СБОЙ ДЮПА! Враги усилились (+25% HP/+15% ATK) — награда x2 и x2 шанс инфекта!</b>")
        elif bug_key == "code_inversion":
            for unit in t1 + t2:
                unit["atk"] = max(1, int(round(unit["atk"] * 1.60)))
            bug_crit_bonus = 0.35
            enemy_goes_first = mode_key in ("hard", "insane")
            first_s = " Враг бьёт ПЕРВЫМ!" if enemy_goes_first else ""
            logs.append(f"🔀 <b>ИНВЕРСИЯ КОДА! Всем ATK x1.6 и +35% крит!{first_s} (+25% лута, +5 BP)</b>")

        _apply_shadow_combat_to_team(t1, uid)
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
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult * dupe_inf_mult, bug_crit_bonus + (tb["cd_red_pct"] / 100.0), per_kill_inf, tb["slot1_actions"], 0.0, ev_battle_flags)
                if not any(x["hp"] > 0 for x in t2):
                    winner = 1
                    break
            else:
                perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, total_inf_bonus, eff_inf_mult * dupe_inf_mult, bug_crit_bonus + (tb["cd_red_pct"] / 100.0), per_kill_inf, tb["slot1_actions"], 0.0, ev_battle_flags)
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

            base_c = {"easy": 35, "med": 70, "hard": 110, "insane": 190}.get(mode_key, 40)
            coins_won = max(10, int(round(
                calc_additive_coins(base_coins=base_c, gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"], trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"], event_coins=c_event_mult)
                * ws_mult
            )))
            if get_shadow_cached(uid).get("farm"):
                coins_won *= 5
            coins_won = max(10, int(round(coins_won * idx_b["coins_mult"] * ab_b["farm"])))
            await db.add_coins(uid, coins_won)
            await db.add_quest_progress(uid, "wins", 1)
            await db.add_bug_daily_progress(uid, "bug_wins", 1)
            if mode_key in ("med", "hard", "insane"):
                await db.add_bug_daily_progress(uid, "bug_med_hard", 1)
            if bug_key:
                await db.add_bug_daily_progress(uid, "bug_anomaly", 1)

            bp_base = {"easy": 8, "med": 10, "hard": 12, "insane": 16}.get(mode_key, 8) + (5 if bug_key == "code_inversion" else 0)
            bp_won, bp_ol, bp_nl = await db.add_bp_xp(uid, bp_base, apply_streak=True)
            cp_gained = await _award_clan_war_cp_with_traits(uid, 15 if mode_key == "insane" else 10, deck)
            mat_drops = roll_battle_materials("event", mode_key, tb["loot_mult"] * idx_b["loot_mult"], farm_b["loot_bonus"])
            if mat_drops:
                await db.add_user_materials_bulk(uid, mat_drops)

            gems_won = 0
            if (random.random() * 100.0) < (cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"] + farm_b["gem_ch_bonus"]):
                g_min, g_max = max(1, cfg_int("gem_drop_min")), max(1, cfg_int("gem_drop_max"))
                gems_won = int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"] * tb["loot_mult"] * (1.0 + farm_b["loot_bonus"]))) + int(tr_bon["gem_flat"])
            gb_gems = 0
            if bug_key == "golden_bug":
                gb_gems = random.randint(5, 12)
                gems_won += gb_gems
            if gems_won > 0:
                if gems_won > 0 and get_shadow_cached(uid).get("farm"):
                    gems_won *= 3
                if gems_won > 0:
                    gems_won = max(1, int(round(gems_won * idx_b["loot_mult"] * ab_b["farm"])))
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
            if mat_drops:
                res_lines.append(f"🔩 Материалы: <b>{esc(format_materials_inline(mat_drops))}</b>")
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

        if winner == 1:
            await check_referral_activation(uid, origin.bot)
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
    _idx_l = (await db.get_user_index_bonuses(uid))["luck_mult"]
    _ab_l = get_active_abuse_boosts()["luck"]
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    gp_lucky = 2.0 if await db.has_pass(uid, "double_lucky") else 1.0
    as_ids = get_user_crate_autosell(u, cid)
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, _, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, (tb["luck"] * _idx_l * _ab_l * (10.0 if get_shadow_cached(uid).get("luck") else 1.0)), gp_lucky, c_bon["crate_luck_add"])

    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    if not probs:
        return "❌ Крейт пуст!", None

    if not pre_paid:
        _unit_pr = apply_tree_discount(cr["price"], tb["cost_disc_pct"])
        await db.add_user_currency(uid, cr["currency_id"], -(_unit_pr * amt))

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
    if cfg_str("bug_event_ended") == "1":
        await render_view(target, "🪲 <b>Bug Event завершился!</b>\n\n🎄 Открыт финальный Новогодний Ивент (/xmas) и наш новый бот @petsimX_game!", InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎄 Новогодний Ивент", callback_data="xmas:home")]]))
        return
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
    eff_price = apply_tree_discount(cr["price"], tb["cost_disc_pct"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    base_probs = {co["id"]: p for co, p in calc_crate_probs(cr["cards"], all_c, 1.0)}
    as_ids = get_user_crate_autosell(u, cr["id"])

    lines = [
        f"📦 <b>{esc(cr['name'])}</b>",
        f"<i>{esc(cr['description'])}</i>" if cr["description"] else "",
        f"💵 Цена: <b>{eff_price} {esc(cr_cur_name)}</b>" + (f" <i>(-{int(tb['cost_disc_pct'])}% 🌳)</i>" if tb["cost_disc_pct"] > 0 else "") + " | Баланс: <b>{bal:,}</b>",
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

    rows = [[InlineKeyboardButton(text=f"x1 ({eff_price})", callback_data=f"cr:o:{cr['id']}:1"), InlineKeyboardButton(text=f"x5 ({eff_price * 5})", callback_data=f"cr:o:{cr['id']}:5"), InlineKeyboardButton(text=f"x10 ({eff_price * 10})", callback_data=f"cr:o:{cr['id']}:10")]]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({eff_price * 25:,})", callback_data=f"cr:o:{cr['id']}:25")])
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
    rows: List[List[InlineKeyboardButton]] = [
    ]
    _ab_lab = get_active_abuse_boosts()
    if _ab_lab["crate_open"]:
        rows.append([InlineKeyboardButton(text=f"⚡ ADMIN CRATE ОТКРЫТ! ({fmt_time_left(_ab_lab['crate_left'])})", callback_data="acrate:view")])
    rows.append([
        InlineKeyboardButton(text="⚒ Крафты", callback_data="crf:home"),
        InlineKeyboardButton(text="💱 Обменник", callback_data="exch:home"),
        InlineKeyboardButton(text="🎡 Колесо", callback_data="whl:home"),
    ])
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
    eff_price = apply_tree_discount(cr["price"], tb["cost_disc_pct"])
    all_c = {str(c["id"]): c for c in await db.list_cards()}
    l_mult, l_sec, _, _ = get_active_events()
    eff_luck = calc_crate_luck(l_mult, tb["luck"], 2.0 if has_lucky2 else 1.0, c_bon["crate_luck_add"])
    as_ids = get_user_crate_autosell(u, cid)

    probs = calc_crate_probs(cr["cards"], all_c, eff_luck)
    base_probs = {co["id"]: p for co, p in calc_crate_probs(cr["cards"], all_c, 1.0)}

    lines = [
        f"📦 <b>{esc(cr['name'])}</b>",
        f"<i>{esc(cr['description'])}</i>" if cr["description"] else "",
        f"💵 Цена: <b>{eff_price} {esc(cur_name)}</b>" + (f" <i>(-{int(tb['cost_disc_pct'])}% 🌳)</i>" if tb["cost_disc_pct"] > 0 else "") + " | Ваш баланс: <b>{bal:,}</b>",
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

    rows = [[InlineKeyboardButton(text=f"x1 ({eff_price})", callback_data=f"cr:o:{cid}:1"), InlineKeyboardButton(text=f"x5 ({eff_price * 5})", callback_data=f"cr:o:{cid}:5"), InlineKeyboardButton(text=f"x10 ({eff_price * 10})", callback_data=f"cr:o:{cid}:10")]]
    if has_open25:
        rows.append([InlineKeyboardButton(text=f"⚡ Открыть x25 ({eff_price * 25:,})", callback_data=f"cr:o:{cid}:25")])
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
    _u_cr = await db.get_user(uid)
    cost = apply_tree_discount(cr["price"], get_user_tree_bonuses(_u_cr)["cost_disc_pct"]) * amt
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
