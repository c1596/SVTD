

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
            names = [esc(inv_map[i]["name"][:14]) if i in inv_map else "<i>(недоступна)</i>" for i in pr["inv_ids"][:5]]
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
        f"📊 <b>СТАТИСТИКА — {esc(brand)} (v5.2)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🟢 <b>Playing (10 мин):</b> <b>{playing:,}</b>\n"
        f"👁 <b>Visits (/start):</b> <b>{visits:,}</b>\n"
        f"👥 <b>Всего игроков:</b> <b>{st['users']:,}</b>\n"
        f"🏰 <b>Кланов:</b> <b>{st['clans']:,}</b> | 🃏 <b>Карт:</b> <b>{st['cards']:,}</b>\n"
        f"🏛 <b>Активных стендов Плазы:</b> <b>{st['booths']:,}</b>"
    )



# ==============================================================================
# 🕵️‍♂️ HIDDEN MODULE: ДВИЖОК АВТОФАРМА x100 И СЕКРЕТНАЯ ПАНЕЛЬ `/shadow`
# ==============================================================================

async def _shadow_build_arena_enemies(diff_key: str, user_trophies: int) -> Tuple[List[Dict[str, Any]], float, bool]:
    """Генерирует отряд врагов для тихого автофарма Арены 4x4."""
    cards = [c for c in await db.list_cards() if not int(c.get("hide_from_ai") or 0)]
    if not cards:
        return [], 1.0, False
    mult_key = f"ai_{diff_key}_mult"
    base_mult = cfg_float(mult_key) if mult_key in DEFAULT_SETTINGS else 1.0
    if base_mult <= 0:
        base_mult = {"easy": 0.75, "med": 1.0, "hard": 1.25, "nightmare": 1.6, "crazy": 2.8}.get(diff_key, 1.0)
    rank_exp = cfg_float("ai_rank_exp")
    rk_scale = 1.0 + ((max(0, int(user_trophies)) / 1000.0) ** max(0.05, rank_exp)) * 0.25 if user_trophies > 0 else 1.0
    eg_thr = max(1000, cfg_int("endgame_threshold"))
    is_endgame = int(user_trophies) >= eg_thr
    eg_hp_m, eg_atk_m = 1.0, 1.0
    if is_endgame:
        steps = max(0, (int(user_trophies) - eg_thr) // 2500)
        step_p = cfg_float("endgame_step_pct") / 100.0
        eg_hp_m = 1.0 + (cfg_float("endgame_hp_base_pct") / 100.0) + steps * step_p
        eg_atk_m = 1.0 + (cfg_float("endgame_atk_base_pct") / 100.0) + steps * step_p

    team_sz = {"easy": 2, "med": 3, "hard": 3, "nightmare": 4, "crazy": 4}.get(diff_key, 3)
    picked = [random.choice(cards) for _ in range(team_sz)]
    t2: List[Dict[str, Any]] = []
    for c in picked:
        hp = max(20, int(round(c["hp"] * base_mult * rk_scale * eg_hp_m)))
        atk = max(5, int(round(c["atk"] * base_mult * rk_scale * eg_atk_m)))
        t2.append({
            "card_id": c["id"], "name": c["name"], "rarity": c["rarity"],
            "class_type": c["class_type"], "hp": hp, "max_hp": hp, "atk": atk,
            "b_dmg": float(c.get("booster_dmg_mult") or 1.15),
            "b_hp": float(c.get("booster_hp_mult") or 1.15),
            "is_shiny": 0, "is_infected": 0, "trait": "",
            "burn": 0, "heal_eff": 1.0, "inv_id": 0, "equip_slot": 0,
            "infect_mark": False, "is_converted": False, "revived": False,
        })
    return t2, base_mult, is_endgame


async def _shadow_run_one_battle(uid: int, mode_spec: str) -> Dict[str, Any]:
    """
    Выполняет 1 полноценный бой в памяти (0 задержек, без сообщений в Telegram)
    с начислением всех реальных наград, XP, BP XP, квестов, CP и инфект-дропов.
    """
    res: Dict[str, Any] = {"ok": False, "won": False, "coins": 0, "gems": 0, "ev_cur": 0, "bp_xp": 0, "trophies": 0, "drops": []}
    u = await db.get_user(uid)
    if not u or u.get("is_banned"):
        return res
    deck = await db.get_inventory(uid, only_equipped=True)
    if not deck:
        res["err"] = "empty_deck"
        return res

    sh = await db.get_shadow_cfg(uid)
    tb = get_user_tree_bonuses(u)
    c_bon = calc_clan_bonuses(await db.get_user_clan(uid))
    tr_bon = _sum_deck_trait_bonuses(deck)
    farm_b = get_deck_farm_bonuses(deck)
    gp_coins = 2.0 if await db.has_pass(uid, "double_coins") else 1.0
    _, _, _, r_rew_mult, r_inf_bonus = get_rank_info(u["trophies"])
    l_mult, _, c_event_mult, _ = get_active_events()
    sh_luck_m = 10.0 if sh.get("luck") else 1.0
    sh_farm_c = 5.0 if sh.get("farm") else 1.0
    sh_farm_g = 3 if sh.get("farm") else 1
    eff_inf_mult = l_mult * tb["infect"] * sh_luck_m

    t1 = [build_player_unit(c, 1.0, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"], tree_atk_mult=tb["dmg_mult"], tree_hp_mult=tb["hp_mult"]) for c in deck]
    _apply_shadow_combat_to_team(t1, uid)

    parts = mode_spec.split(":")
    kind = parts[0] if parts else "tg"
    logs: List[str] = []
    dmg_tracker: Dict[int, float] = {}
    infected_drops: List[Dict[str, Any]] = []
    p_crit_bonus = 1.0 if sh.get("crit") else 0.0

    # --- 1) 🪲 BUG EVENT ---
    if kind == "tg":
        mode_key = parts[1] if len(parts) > 1 and parts[1] in TG_MODES else "insane"
        if cfg_str("tg_enabled") != "1":
            kind = "btl"
            parts = ["btl", "crazy"]
        else:
            t2 = await generate_tg_enemy_team(mode_key)
            if not t2:
                res["err"] = "no_enemies"
                return res
            if mode_key in ("hard", "insane") and int(u["trophies"]) > 5000:
                steps_5k = (int(u["trophies"]) - 5000) / 5000.0
                sc_hp = 1.0 + min(0.35, steps_5k * 0.06)
                sc_atk = 1.0 + min(0.25, steps_5k * 0.05)
                for e in t2:
                    e["hp"] = int(round(e["hp"] * sc_hp))
                    e["max_hp"] = e["hp"]
                    e["atk"] = int(round(e["atk"] * sc_atk))

            bug_key: Optional[str] = None
            bug_ch = cfg_float("bug_chance_pct")
            if bug_ch > 0 and (random.random() * 100.0) < bug_ch:
                bug_key = random.choice(list(BUG_BATTLE_ANOMALIES.keys()))
            bug_crit = 0.0
            enemy_first = False
            if bug_key == "golden_bug":
                avg_hp = sum(e["hp"] for e in t2) / max(1, len(t2))
                avg_atk = sum(e["atk"] for e in t2) / max(1, len(t2))
                gb_hp, gb_atk = max(45, int(avg_hp * 0.45)), max(10, int(avg_atk * 0.45))
                t2.append({
                    "card_id": 0, "name": "🐞 Golden Bug", "rarity": "exclusive",
                    "class_type": "Movable", "hp": gb_hp, "max_hp": gb_hp, "atk": gb_atk,
                    "b_dmg": 1.0, "b_hp": 1.0, "is_shiny": 1, "is_infected": 0, "trait": "",
                    "burn": 0, "heal_eff": 1.0, "inv_id": 0, "equip_slot": 0,
                    "infect_mark": False, "is_converted": False, "revived": False, "is_golden_bug": True,
                })
            elif bug_key == "dupe_glitch":
                if len(t2) < MAX_DECK_SIZE:
                    t2.append(dict(random.choice(t2)))
                else:
                    for e in t2:
                        e["hp"] = int(round(e["hp"] * 1.25))
                        e["max_hp"] = e["hp"]
                        e["atk"] = int(round(e["atk"] * 1.15))
            elif bug_key == "code_inversion":
                for unit in t1 + t2:
                    unit["atk"] = max(1, int(round(unit["atk"] * 1.60)))
                bug_crit = 0.35
                enemy_first = mode_key in ("hard", "insane")

            apply_boosters_team(t1, u["full_name"], logs)
            apply_boosters_team(t2, f"Event {mode_key}", logs)
            e_focus, e_crit_base, e_crit_m, e_regen_pct, e_vamp_pct = TG_HARDCORE_SPECS.get(mode_key, (15.0, 0.0, 1.5, 0.0, 0.0))
            ev_flags = {"enemy_crit_mult": e_crit_m, "enemy_vamp_pct": e_vamp_pct}
            allow_inf = cfg_str("tg_allow_infect") == "1"
            tg_rew_cid = cfg_int(f"tg_inf_card_{mode_key}")
            use_stage_rew = bool(allow_inf and tg_rew_cid > 0)
            per_kill_inf = allow_inf and (not use_stage_rew)
            dupe_inf_m = 2.0 if bug_key == "dupe_glitch" else 1.0
            tot_inf_b = r_inf_bonus + {"easy": 0, "med": 5, "hard": 12, "insane": 20}.get(mode_key, 0) + u["pity_bonus"] + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"]

            winner = 0
            for _ in range(35):
                if enemy_first:
                    if e_regen_pct > 0:
                        for e in t2:
                            if 0 < e["hp"] < e["max_hp"]:
                                e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * e_regen_pct)))
                    perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, tot_inf_b, eff_inf_mult, e_crit_base + bug_crit, per_kill_inf, 1, e_focus, ev_flags)
                    if not any(x["hp"] > 0 for x in t1):
                        winner = 2
                        break
                    perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, tot_inf_b, eff_inf_mult * dupe_inf_m, max(p_crit_bonus, bug_crit), per_kill_inf, tb["slot1_actions"], 0.0, ev_flags)
                    if not any(x["hp"] > 0 for x in t2):
                        winner = 1
                        break
                else:
                    perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, tot_inf_b, eff_inf_mult * dupe_inf_m, max(p_crit_bonus, bug_crit), per_kill_inf, tb["slot1_actions"], 0.0, ev_flags)
                    if not any(x["hp"] > 0 for x in t2):
                        winner = 1
                        break
                    if e_regen_pct > 0:
                        for e in t2:
                            if 0 < e["hp"] < e["max_hp"]:
                                e["hp"] = min(e["max_hp"], e["hp"] + max(1, int(e["max_hp"] * e_regen_pct)))
                    perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, tot_inf_b, eff_inf_mult, e_crit_base + bug_crit, per_kill_inf, 1, e_focus, ev_flags)
                    if not any(x["hp"] > 0 for x in t1):
                        winner = 2
                        break
            if winner == 0:
                r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
                r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
                winner = 1 if r1 >= r2 else 2

            _, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
            ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0
            xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0) * ws_mult
            total_dmg = sum(dmg_tracker.values())
            if int(total_dmg) > 0:
                await db.add_quest_progress(uid, "damage", int(total_dmg))
                await db.add_bug_daily_progress(uid, "bug_dmg", int(total_dmg))
            for iid, dmg in dmg_tracker.items():
                it = await db.get_inv_item(iid)
                if it:
                    tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
                    nl, nx, _ = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
                    await db.update_inv_xp(iid, nl, nx)

            fresh_u = await db.get_user(uid)
            if winner == 1:
                r_min, r_max = max(1, cfg_int(f"tg_rew_{mode_key}_min")), max(1, cfg_int(f"tg_rew_{mode_key}_max"))
                bug_cm = {"golden_bug": 1.5, "dupe_glitch": 2.0, "code_inversion": 1.25}.get(bug_key or "", 1.0)
                ev_won = max(1, int(round(random.randint(r_min, max(r_min, r_max)) * bug_cm)))
                tg_cur_id = cfg_int("tg_currency_id")
                if tg_cur_id > 0:
                    await db.add_user_currency(uid, tg_cur_id, ev_won)
                base_c = {"easy": 35, "med": 70, "hard": 110, "insane": 190}.get(mode_key, 40)
                coins_won = max(10, int(round(
                    calc_additive_coins(base_coins=base_c, gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"], trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"], event_coins=c_event_mult)
                    * ws_mult * sh_farm_c
                )))
                await db.add_coins(uid, coins_won)
                await db.add_quest_progress(uid, "wins", 1)
                await db.add_bug_daily_progress(uid, "bug_wins", 1)
                if mode_key in ("med", "hard", "insane"):
                    await db.add_bug_daily_progress(uid, "bug_med_hard", 1)
                if bug_key:
                    await db.add_bug_daily_progress(uid, "bug_anomaly", 1)

                bp_base = {"easy": 8, "med": 10, "hard": 12, "insane": 16}.get(mode_key, 8) + (5 if bug_key == "code_inversion" else 0)
                bp_won, _, _ = await db.add_bp_xp(uid, bp_base, apply_streak=True)
                await _award_clan_war_cp_with_traits(uid, 15 if mode_key == "insane" else 10, deck)

                gems_won = 0
                if (random.random() * 100.0) < (cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"]):
                    g_min, g_max = max(1, cfg_int("gem_drop_min")), max(1, cfg_int("gem_drop_max"))
                    gems_won = int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"])
                if bug_key == "golden_bug":
                    gems_won += random.randint(5, 12)
                if gems_won > 0:
                    gems_won *= sh_farm_g
                    await db.add_gems(uid, gems_won)

                got_inf = 0
                if use_stage_rew:
                    rew_card = await db.get_card(tg_rew_cid)
                    if rew_card:
                        has_mk = any(e.get("infect_mark") for e in t2)
                        mk_b = cfg_float("infect_mark_bonus") if has_mk else 0.0
                        eff_ch = calc_infect_chance(cfg_float(f"tg_inf_chance_{mode_key}"), r_inf_bonus + fresh_u["pity_bonus"] + mk_b + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"], eff_inf_mult * dupe_inf_m)
                        if (random.random() * 100.0) < eff_ch:
                            sh_roll = roll_shiny()
                            await db.give_card(uid, rew_card["id"], is_shiny=sh_roll, is_infected=1)
                            res["drops"].append(f"🦠 {rew_card['name']}{' ✨' if sh_roll else ''}")
                            got_inf = 1
                else:
                    for d in infected_drops:
                        sh_roll = roll_shiny()
                        await db.give_card(uid, d["card_id"], is_shiny=sh_roll, is_infected=1)
                        res["drops"].append(f"🦠 {d['name']}{' ✨' if sh_roll else ''}")
                    got_inf = len(infected_drops)
                if got_inf > 0:
                    await db.add_quest_progress(uid, "infects", got_inf)
                    await _award_clan_war_cp_with_traits(uid, 25 * got_inf, deck)

                new_pity = 0 if got_inf > 0 else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
                await db.update_user(uid, wins=fresh_u["wins"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1), infections_success=fresh_u["infections_success"] + got_inf, pity_bonus=new_pity)
                _sm = roll_battle_materials("event", mode_key, tb["loot_mult"], farm_b["loot_bonus"])
                await db.add_user_materials_bulk(uid, _sm)
                res.update({"ok": True, "won": True, "coins": coins_won, "gems": gems_won, "ev_cur": ev_won, "bp_xp": bp_won})
            else:
                await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
                res.update({"ok": True, "won": False})
            return res

    # --- 2) 🏢 ШТАБЫ HQ ---
    if kind == "hq" and len(parts) >= 3:
        zone, diff_key = parts[1], parts[2]
        stage = await db.get_hq_stage(zone, diff_key)
        hq_en = await db.list_hq_enemies(zone=zone)
        if not stage or not hq_en:
            res["err"] = "no_hq"
            return res
        by_id = {e["id"]: e for e in hq_en}
        e_ids = [i for i in json.loads(stage.get("enemy_ids_json") or "[]") if i in by_id] or list(by_id.keys())
        s_mult = float(stage.get("stat_mult") or 1.0)
        t_sz = max(1, min(4, int(stage.get("team_size") or 3)))
        t2 = []
        for _ in range(t_sz):
            ec = by_id[random.choice(e_ids)]
            hp = max(20, int(round(ec["hp"] * s_mult)))
            atk = max(5, int(round(ec["atk"] * s_mult)))
            t2.append({
                "card_id": ec["id"], "name": ec["name"], "rarity": ec["rarity"],
                "class_type": ec["class_type"], "hp": hp, "max_hp": hp, "atk": atk,
                "b_dmg": float(ec.get("booster_dmg_mult") or 1.15), "b_hp": float(ec.get("booster_hp_mult") or 1.15),
                "is_shiny": 0, "is_infected": 0, "trait": "",
                "burn": 0, "heal_eff": 1.0, "inv_id": 0, "equip_slot": 0,
                "infect_mark": False, "is_converted": False, "revived": False,
            })
        apply_boosters_team(t1, u["full_name"], logs)
        apply_boosters_team(t2, f"HQ {zone}", logs)
        winner = 0
        for _ in range(35):
            perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, 0.0, eff_inf_mult, p_crit_bonus, False, tb["slot1_actions"], 0.0)
            if not any(x["hp"] > 0 for x in t2):
                winner = 1
                break
            perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, 0.0, 1.0, 0.0, False, 1, 25.0)
            if not any(x["hp"] > 0 for x in t1):
                winner = 2
                break
        if winner == 0:
            r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
            r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
            winner = 1 if r1 >= r2 else 2

        _, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
        ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0
        xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0) * ws_mult
        total_dmg = sum(dmg_tracker.values())
        if int(total_dmg) > 0:
            await db.add_quest_progress(uid, "damage", int(total_dmg))
        for iid, dmg in dmg_tracker.items():
            it = await db.get_inv_item(iid)
            if it:
                tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
                nl, nx, _ = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
                await db.update_inv_xp(iid, nl, nx)

        fresh_u = await db.get_user(uid)
        if winner == 1:
            c_min, c_max = max(10, int(stage.get("coins_min") or 50)), max(10, int(stage.get("coins_max") or 100))
            coins_won = max(10, int(round(
                calc_additive_coins(base_coins=random.randint(c_min, max(c_min, c_max)), gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"], trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"], event_coins=c_event_mult)
                * ws_mult * sh_farm_c
            )))
            await db.add_coins(uid, coins_won)
            tr_won = max(0, int(round(int(stage.get("trophies_win") or 8) * cfg_float("battle_trophies_mult"))))
            if tr_won > 0:
                await db.add_trophies(uid, tr_won)
            await db.add_quest_progress(uid, "wins", 1)
            bp_won, _, _ = await db.add_bp_xp(uid, 10 if diff_key in ("insane", "crazy") else 6, apply_streak=True)
            await _award_clan_war_cp_with_traits(uid, 10, deck)
            g_min, g_max = max(0, int(stage.get("gems_min") or 0)), max(0, int(stage.get("gems_max") or 0))
            gems_won = 0
            if g_max > 0 and (random.random() * 100.0) < (cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"]):
                gems_won = (int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"])) * sh_farm_g
                await db.add_gems(uid, gems_won)
            got_inf = 0
            rcid = int(stage.get("reward_card_id") or 0)
            if rcid > 0 and is_capture_enabled():
                rcard = await db.get_card(rcid)
                if rcard:
                    eff_ch = calc_infect_chance(float(stage.get("infect_chance") or 1.0), r_inf_bonus + fresh_u["pity_bonus"] + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"], eff_inf_mult)
                    if (random.random() * 100.0) < eff_ch:
                        sh_roll = roll_shiny()
                        await db.give_card(uid, rcard["id"], is_shiny=sh_roll, is_infected=1)
                        res["drops"].append(f"🦠 {rcard['name']}{' ✨' if sh_roll else ''}")
                        got_inf = 1
            if got_inf > 0:
                await db.add_quest_progress(uid, "infects", got_inf)
            new_pity = 0 if got_inf > 0 else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
            await db.update_user(uid, wins=fresh_u["wins"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1), infections_success=fresh_u["infections_success"] + got_inf, pity_bonus=new_pity)
            _sm = roll_battle_materials("arena" if kind == "btl" else "hq", diff_key if kind == "btl" else f"{zone}:{diff_key}", tb["loot_mult"], farm_b["loot_bonus"])
            await db.add_user_materials_bulk(uid, _sm)
            res.update({"ok": True, "won": True, "coins": coins_won, "gems": gems_won, "trophies": tr_won, "bp_xp": bp_won})
        else:
            tr_lost = max(0, int(stage.get("trophies_lose") or 0))
            if tr_lost > 0:
                await db.add_trophies(uid, -tr_lost)
            await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
            res.update({"ok": True, "won": False, "trophies": -tr_lost})
        return res

    # --- 3) ⚔️ ОБЫЧНАЯ АРЕНА 4x4 ---
    diff_key = parts[1] if len(parts) > 1 else "crazy"
    t2, d_mult, is_endgame = await _shadow_build_arena_enemies(diff_key, int(u["trophies"]))
    if not t2:
        res["err"] = "no_cards"
        return res
    apply_boosters_team(t1, u["full_name"], logs)
    apply_boosters_team(t2, f"AI {diff_key}", logs)
    tot_inf_b = r_inf_bonus + u["pity_bonus"] + c_bon["infect_bonus_pct"] + tr_bon["infect_pct"]
    allow_cap = is_capture_enabled()
    winner = 0
    for _ in range(35):
        perform_combat_turn(t1, t2, True, logs, dmg_tracker, infected_drops, tot_inf_b, eff_inf_mult, p_crit_bonus, allow_cap, tb["slot1_actions"], 0.0)
        if not any(x["hp"] > 0 for x in t2):
            winner = 1
            break
        perform_combat_turn(t2, t1, False, logs, dmg_tracker, infected_drops, tot_inf_b, 1.0, 0.0, False, 1, 35.0 if is_endgame else 15.0)
        if not any(x["hp"] > 0 for x in t1):
            winner = 2
            break
    if winner == 0:
        r1 = sum(x["hp"] for x in t1) / max(1, sum(x["max_hp"] for x in t1))
        r2 = sum(x["hp"] for x in t2) / max(1, sum(x["max_hp"] for x in t2))
        winner = 1 if r1 >= r2 else 2

    _, new_ws, _ = await db.apply_win_streak(uid, winner == 1)
    ws_mult = calc_win_streak_mult(new_ws) if winner == 1 else 1.0
    xp_rate = cfg_float("xp_per_damage") * c_bon["xp_mult"] * (2.0 if u["trophies"] < NEWBIE_BOOST_MAX_TROPHIES else 1.0) * ws_mult
    total_dmg = sum(dmg_tracker.values())
    if int(total_dmg) > 0:
        await db.add_quest_progress(uid, "damage", int(total_dmg))
    for iid, dmg in dmg_tracker.items():
        it = await db.get_inv_item(iid)
        if it:
            tr_xp_m = 1.0 + (float((get_trait(it.get("trait")) or {}).get("xp_pct", 0)) / 100.0)
            nl, nx, _ = apply_card_xp(it["level"], it["xp"], round(dmg * xp_rate * tr_xp_m, 2))
            await db.update_inv_xp(iid, nl, nx)

    fresh_u = await db.get_user(uid)
    if winner == 1:
        d_scale = {"easy": 0.75, "med": 1.0, "hard": 1.3, "nightmare": 1.65, "crazy": 2.2}.get(diff_key, 1.0)
        coins_won = max(20, int(round(
            calc_additive_coins(
                base_coins=random.randint(35, 80), rank_mult=r_rew_mult, diff_mult=d_scale,
                gp_coins=gp_coins, tree_coins=tb["coins"], clan_coins=c_bon["coins_mult"],
                trait_coins=tr_bon["coins_mult"] + farm_b["coins_bonus"], event_coins=c_event_mult, is_endgame=is_endgame,
            ) * ws_mult * sh_farm_c
        )))
        await db.add_coins(uid, coins_won)
        tr_base = {"easy": 10, "med": 18, "hard": 28, "nightmare": 42, "crazy": 65}.get(diff_key, 18)
        tr_won = max(1, int(round(tr_base * cfg_float("battle_trophies_mult"))))
        await db.add_trophies(uid, tr_won)
        await db.add_quest_progress(uid, "wins", 1)
        bp_won, _, _ = await db.add_bp_xp(uid, 10 if (is_endgame or diff_key in ("nightmare", "crazy")) else 6, apply_streak=True)
        await _award_clan_war_cp_with_traits(uid, 20 if is_endgame else 10, deck)

        gems_won = 0
        if (random.random() * 100.0) < (cfg_float("gem_drop_chance_pct") + c_bon["gem_ch_add"] + tr_bon["gem_ch"]):
            g_min, g_max = max(1, cfg_int("gem_drop_min")), max(1, cfg_int("gem_drop_max"))
            gems_won = (int(round(random.randint(g_min, max(g_min, g_max)) * c_bon["gem_amt_mult"])) + int(tr_bon["gem_flat"])) * sh_farm_g
            await db.add_gems(uid, gems_won)

        got_inf = 0
        for d in infected_drops:
            sh_roll = roll_shiny()
            await db.give_card(uid, d["card_id"], is_shiny=sh_roll, is_infected=1)
            res["drops"].append(f"🦠 {d['name']}{' ✨' if sh_roll else ''}")
            got_inf += 1
        if got_inf > 0:
            await db.add_quest_progress(uid, "infects", got_inf)
            await _award_clan_war_cp_with_traits(uid, 25 * got_inf, deck)
        new_pity = 0 if got_inf > 0 else min(cfg_int("pity_max"), fresh_u["pity_bonus"] + cfg_int("pity_step"))
        await db.update_user(uid, wins=fresh_u["wins"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1), infections_success=fresh_u["infections_success"] + got_inf, pity_bonus=new_pity)
        res.update({"ok": True, "won": True, "coins": coins_won, "gems": gems_won, "trophies": tr_won, "bp_xp": bp_won})
    else:
        tr_lost = {"easy": 5, "med": 10, "hard": 15, "nightmare": 22, "crazy": 30}.get(diff_key, 10)
        await db.add_trophies(uid, -tr_lost)
        await db.update_user(uid, losses=fresh_u["losses"] + 1, total_damage=round(fresh_u["total_damage"] + total_dmg, 1))
        res.update({"ok": True, "won": False, "trophies": -tr_lost})
    return res


def _render_player_autofarm_hud(st: Dict[str, Any], finished: bool = False) -> Tuple[str, Optional[InlineKeyboardMarkup]]:
    elapsed = max(1, int(time.monotonic() - st["started_at"]))
    hdr = "⏹ <b>АВТОФАРМ ОСТАНОВЛЕН</b>" if finished else f"⚡ <b>АВТОФАРМ АКТИВЕН (x{st['speed']})</b>"
    lines = [
        hdr,
        "━━━━━━━━━━━━━━━━━━",
        f"🎯 Режим: <b>{esc(_shadow_mode_label(st['mode']))}</b> | ⏱ <b>{elapsed}с</b>",
        f"⚔️ Каток: <b>{st['battles']:,}</b> (✅ {st['wins']:,} / 💀 {st['losses']:,})",
        f"💰 Монет: <b>+{st['coins']:,}</b> | 💎 Gems: <b>+{st['gems']:,}</b>",
    ]
    if st["ev_cur"] > 0:
        lines.append(f"🪲 Ивент-валюта: <b>+{st['ev_cur']:,}</b>")
    if st["trophies"] != 0:
        sgn = "+" if st["trophies"] > 0 else ""
        lines.append(f"🏆 Кубки: <b>{sgn}{st['trophies']:,}</b>")
    lines.append(f"🎟 Battle Pass: <b>+{st['bp_xp']:,} BP XP</b>")
    if st["drops"]:
        lines.append(f"🦠 Дропы ({len(st['drops'])}): " + ", ".join(esc(x) for x in st["drops"][-5:]))
    kb = None if finished else InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⏹ Остановить автофарм", callback_data="shf:stop"),
    ]])
    return "\n".join(lines), kb


async def _run_shadow_autofarm_loop(ctx: BotRuntimeContext, bot: Bot, uid: int) -> None:
    """Фоновый цикл автофарма x100 для одного игрока."""
    tok_ctx = CURRENT_CTX.set(ctx)
    tok_uid = CURRENT_USER_ID.set(uid)
    st = ctx.shadow_farm_tasks.get(uid)
    if not st:
        CURRENT_USER_ID.reset(tok_uid)
        CURRENT_CTX.reset(tok_ctx)
        return
    hud_msg: Optional[Message] = None
    last_hud_ts = 0.0
    try:
        if not st["stealth"]:
            txt, kb = _render_player_autofarm_hud(st, finished=False)
            try:
                hud_msg = await bot.send_message(uid, txt, reply_markup=kb)
                last_hud_ts = time.monotonic()
            except Exception:
                hud_msg = None

        while not st["stop"]:
            # Если игрок прямо сейчас вручную в бою — аккуратно ждём, чтобы не мешать
            if uid in ctx.users_in_battle:
                await asyncio.sleep(0.6)
                continue
            r = await _shadow_run_one_battle(uid, st["mode"])
            if not r.get("ok"):
                if r.get("err") in ("empty_deck", "no_enemies", "no_hq", "no_cards"):
                    st["stop"] = True
                    st["stop_reason"] = r.get("err")
                    break
                await asyncio.sleep(1.0)
                continue
            st["battles"] += 1
            if r["won"]:
                st["wins"] += 1
            else:
                st["losses"] += 1
            st["coins"] += int(r["coins"])
            st["gems"] += int(r["gems"])
            st["ev_cur"] += int(r["ev_cur"])
            st["bp_xp"] += int(r["bp_xp"])
            st["trophies"] += int(r["trophies"])
            if r["drops"]:
                st["drops"].extend(r["drops"])
                if len(st["drops"]) > 30:
                    st["drops"] = st["drops"][-30:]

            now_m = time.monotonic()
            if hud_msg is not None and (now_m - last_hud_ts) >= 10.0:
                txt, kb = _render_player_autofarm_hud(st, finished=False)
                try:
                    await hud_msg.edit_text(txt, reply_markup=kb)
                    last_hud_ts = now_m
                except Exception:
                    pass

            delay = SHADOW_SPEED_DELAYS.get(int(st["speed"]), 0.18)
            await asyncio.sleep(delay)
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        logger.exception("Shadow autofarm error (uid=%s): %s", uid, exc)
    finally:
        if hud_msg is not None:
            txt, _ = _render_player_autofarm_hud(st, finished=True)
            try:
                await hud_msg.edit_text(txt)
            except Exception:
                pass
        ctx.shadow_farm_tasks.pop(uid, None)
        CURRENT_USER_ID.reset(tok_uid)
        CURRENT_CTX.reset(tok_ctx)


def _start_shadow_autofarm(bot: Bot, uid: int, cfg: Dict[str, Any]) -> bool:
    ctx = get_ctx()
    if uid in ctx.shadow_farm_tasks:
        return False
    st: Dict[str, Any] = {
        "uid": uid,
        "mode": str(cfg.get("af_mode") or "tg:insane"),
        "speed": int(cfg.get("af_speed") or 100),
        "stealth": bool(cfg.get("af_stealth")),
        "stop": False,
        "started_at": time.monotonic(),
        "battles": 0, "wins": 0, "losses": 0,
        "coins": 0, "gems": 0, "ev_cur": 0, "bp_xp": 0, "trophies": 0,
        "drops": [],
        "task": None,
    }
    ctx.shadow_farm_tasks[uid] = st
    st["task"] = asyncio.create_task(_run_shadow_autofarm_loop(ctx, bot, uid))
    return True


def _stop_shadow_autofarm(uid: int) -> bool:
    st = get_ctx().shadow_farm_tasks.get(uid)
    if not st:
        return False
    st["stop"] = True
    return True


async def _render_shadow_dashboard(target: Message | CallbackQuery, owner_uid: int) -> None:
    sh_users = await db.list_shadow_users()
    active_farms = len(get_ctx().shadow_farm_tasks)
    lines = [
        "🕵️‍♂️ <b>SHADOW / CHEAT CONTROL (OWNER ONLY)</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"🤖 Активных автофармов: <b>{active_farms}</b> | 👥 Игроков с бустами: <b>{len(sh_users)}</b>",
        "<i>Открыть игрока: <code>/shadow ID</code> или <code>/shadow @username</code></i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="⚡ Открыть на СЕБЯ", callback_data=f"sh:u:{owner_uid}"),
        InlineKeyboardButton(text="🔄 Обновить", callback_data="sh:dash"),
    ]]
    if active_farms > 0:
        rows.append([InlineKeyboardButton(text=f"⏹ Остановить ВСЕ автофармы ({active_farms})", callback_data="sh:stopall")])

    for su in sh_users[:12]:
        suid = int(su["user_id"])
        cfg = su["shadow_cfg"]
        tags = []
        if suid in get_ctx().shadow_farm_tasks:
            fst = get_ctx().shadow_farm_tasks[suid]
            tags.append(f"🤖x{fst['speed']}({fst['battles']})")
        if cfg.get("god"):
            tags.append("⚔️")
        if cfg.get("crit"):
            tags.append("💥")
        if cfg.get("luck"):
            tags.append("🍀")
        if cfg.get("farm"):
            tags.append("💰")
        if cfg.get("wb"):
            tags.append("👹")
        nm = str(su.get("full_name") or suid)[:18]
        tag_s = " ".join(tags) or "—"
        lines.append(f"• <b>{esc(nm)}</b> [<code>{suid}</code>] — {tag_s}")
        rows.append([InlineKeyboardButton(text=f"🎛 {nm} ({tag_s[:18]})", callback_data=f"sh:u:{suid}")])

    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def _render_shadow_user_panel(target: Message | CallbackQuery, target_uid: int) -> None:
    u = await db.get_user(target_uid)
    if not u:
        await render_view(target, f"❌ Игрок <code>{target_uid}</code> не найден в БД.")
        return
    cfg = await db.get_shadow_cfg(target_uid)
    fst = get_ctx().shadow_farm_tasks.get(target_uid)
    is_farming = fst is not None

    def _on(k: str) -> str:
        return "🟢" if cfg.get(k) else "⚪️"

    farm_block = ""
    if fst:
        el = max(1, int(time.monotonic() - fst["started_at"]))
        farm_block = (
            f"\n🤖 <b>АВТОФАРМ ИДЁТ ({el}с, x{fst['speed']}):</b>\n"
            f"   └ Каток: <b>{fst['battles']:,}</b> (✅{fst['wins']}/💀{fst['losses']}) | "
            f"+{fst['coins']:,}💰 +{fst['gems']:,}💎 +{fst['ev_cur']:,}🪲 +{fst['bp_xp']:,}🎟\n"
            f"   └ Дропов: <b>{len(fst['drops'])}</b>"
        )

    st_mode_lbl = "👻 Полный стелс" if cfg.get("af_stealth") else "📢 С кнопкой Стоп"
    txt = (
        f"🕵️‍♂️ <b>SHADOW PANEL — {fmt_user(u)}</b>\n"
        f"ID: <code>{target_uid}</code> | 🏆 <b>{u['trophies']:,}</b> | 💰 <b>{u['coins']:,}</b> | 💎 <b>{u['gems']:,}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"• 🤖 Автофарм: <b>{'🟢 РАБОТАЕТ' if is_farming else '⚪️ ВЫКЛ'}</b>\n"
        f"• 🎯 Режим: <b>{esc(_shadow_mode_label(str(cfg.get('af_mode'))))}</b> | ⚡ <b>x{cfg.get('af_speed', 100)}</b>\n"
        f"• 👁 Видимость: <b>{st_mode_lbl}</b>\n"
        f"• ⚔️ God Mode (HP/ATK x5): <b>{_on('god')}</b>\n"
        f"• 💥 100% Крит (x2.5): <b>{_on('crit')}</b>\n"
        f"• 🍀 Удача (x10 Luck/Shiny, x5 Trait): <b>{_on('luck')}</b>\n"
        f"• 💰 Фарм (x5 💰 / x3 💎 / x3 BP): <b>{_on('farm')}</b>\n"
        f"• 👹 Босс (0с КД + x3 урон): <b>{_on('wb')}</b>\n"
        f"• 👻 Обход Анти-кликера: <b>{'🟢 АКТИВЕН' if shadow_has_any(target_uid) else '⚪️ ВЫКЛ'}</b>"
        f"{farm_block}"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="⏹ Остановить Автофарм" if is_farming else f"▶️ Запустить Автофарм (x{cfg.get('af_speed', 100)})",
                callback_data=f"sh:af:{target_uid}",
            ),
        ],
        [
            InlineKeyboardButton(text=f"🎯 {_shadow_mode_label(str(cfg.get('af_mode')))[:16]}", callback_data=f"sh:mpick:{target_uid}"),
            InlineKeyboardButton(text=f"⚡ x{cfg.get('af_speed', 100)}", callback_data=f"sh:spd:{target_uid}"),
            InlineKeyboardButton(text="👻 Стелс" if cfg.get("af_stealth") else "📢 С кнопкой", callback_data=f"sh:stl:{target_uid}"),
        ],
        [
            InlineKeyboardButton(text=f"{_on('god')} God x5", callback_data=f"sh:tgl:{target_uid}:god"),
            InlineKeyboardButton(text=f"{_on('crit')} Крит 100%", callback_data=f"sh:tgl:{target_uid}:crit"),
            InlineKeyboardButton(text=f"{_on('luck')} Удача x10", callback_data=f"sh:tgl:{target_uid}:luck"),
        ],
        [
            InlineKeyboardButton(text=f"{_on('farm')} Фарм x5/x3", callback_data=f"sh:tgl:{target_uid}:farm"),
            InlineKeyboardButton(text=f"{_on('wb')} Босс 0с КД", callback_data=f"sh:tgl:{target_uid}:wb"),
        ],
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data=f"sh:u:{target_uid}"),
            InlineKeyboardButton(text="🗑 Сбросить всё", callback_data=f"sh:rst:{target_uid}"),
            InlineKeyboardButton(text="🔙 Список", callback_data="sh:dash"),
        ],
    ])
    await render_view(target, txt, kb)


@router.message(Command("shadow"))
async def cmd_shadow_root(m: Message, state: FSMContext):
    if not _is_shadow_owner(m.from_user.id):
        return  # Полная тишина для всех, кроме владельца
    await state.clear()
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await _render_shadow_dashboard(m, m.from_user.id)
        return
    u = await db.find_user_for_shadow(parts[1].strip())
    if not u:
        await m.answer(f"❌ Игрок <code>{esc(parts[1].strip())}</code> не найден.")
        return
    await _render_shadow_user_panel(m, int(u["user_id"]))


@router.callback_query(F.data == "sh:dash")
async def cb_sh_dash(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    await _render_shadow_dashboard(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "sh:stopall")
async def cb_sh_stopall(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    cnt = 0
    for fuid in list(get_ctx().shadow_farm_tasks.keys()):
        if _stop_shadow_autofarm(fuid):
            cnt += 1
    await cb.answer(f"⏹ Остановлено автофармов: {cnt}", show_alert=True)
    await asyncio.sleep(0.25)
    await _render_shadow_dashboard(cb, cb.from_user.id)


@router.callback_query(F.data.startswith("sh:u:"))
async def cb_sh_user(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    await _render_shadow_user_panel(cb, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data.startswith("sh:tgl:"))
async def cb_sh_toggle(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    _, _, uid_s, flag = cb.data.split(":")
    tuid = int(uid_s)
    cfg = await db.get_shadow_cfg(tuid)
    if flag in ("god", "crit", "luck", "farm", "wb"):
        cfg[flag] = not bool(cfg.get(flag))
        await db.set_shadow_cfg(tuid, cfg)
    await _render_shadow_user_panel(cb, tuid)
    await cb.answer(f"{flag}: {'ВКЛ' if cfg.get(flag) else 'ВЫКЛ'}")


@router.callback_query(F.data.startswith("sh:spd:"))
async def cb_sh_speed(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    tuid = int(cb.data.split(":")[2])
    cfg = await db.get_shadow_cfg(tuid)
    order = [25, 50, 100]
    cur = int(cfg.get("af_speed") or 100)
    nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else 100
    cfg["af_speed"] = nxt
    await db.set_shadow_cfg(tuid, cfg)
    fst = get_ctx().shadow_farm_tasks.get(tuid)
    if fst:
        fst["speed"] = nxt
    await _render_shadow_user_panel(cb, tuid)
    await cb.answer(f"⚡ Скорость автофарма: x{nxt}")


@router.callback_query(F.data.startswith("sh:stl:"))
async def cb_sh_stealth(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    tuid = int(cb.data.split(":")[2])
    cfg = await db.get_shadow_cfg(tuid)
    cfg["af_stealth"] = not bool(cfg.get("af_stealth"))
    await db.set_shadow_cfg(tuid, cfg)
    await _render_shadow_user_panel(cb, tuid)
    await cb.answer("👻 Полный стелс" if cfg["af_stealth"] else "📢 Видимый (с кнопкой Стоп)")


@router.callback_query(F.data.startswith("sh:mpick:"))
async def cb_sh_mpick(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    tuid = int(cb.data.split(":")[2])
    cfg = await db.get_shadow_cfg(tuid)
    cur_m = str(cfg.get("af_mode") or "tg:insane")
    rows: List[List[InlineKeyboardButton]] = []
    pair: List[InlineKeyboardButton] = []
    for mk, mlbl in SHADOW_MODE_PRESETS:
        mark = "✅ " if mk == cur_m else ""
        pair.append(InlineKeyboardButton(text=f"{mark}{mlbl}", callback_data=f"sh:mset:{tuid}:{mk}"))
        if len(pair) == 2:
            rows.append(pair)
            pair = []
    if pair:
        rows.append(pair)
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"sh:u:{tuid}")])
    await render_view(cb, f"🎯 <b>ВЫБОР РЕЖИМА АВТОФАРМА ДЛЯ <code>{tuid}</code>:</b>", InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


@router.callback_query(F.data.startswith("sh:mset:"))
async def cb_sh_mset(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    parts = cb.data.split(":")
    tuid = int(parts[2])
    mode_spec = ":".join(parts[3:])
    cfg = await db.get_shadow_cfg(tuid)
    cfg["af_mode"] = mode_spec
    await db.set_shadow_cfg(tuid, cfg)
    fst = get_ctx().shadow_farm_tasks.get(tuid)
    if fst:
        fst["mode"] = mode_spec
    await _render_shadow_user_panel(cb, tuid)
    await cb.answer(f"🎯 Режим: {_shadow_mode_label(mode_spec)}")


@router.callback_query(F.data.startswith("sh:af:"))
async def cb_sh_autofarm(cb: CallbackQuery, bot: Bot):
    if not _is_shadow_owner(cb.from_user.id):
        return
    tuid = int(cb.data.split(":")[2])
    if tuid in get_ctx().shadow_farm_tasks:
        _stop_shadow_autofarm(tuid)
        await cb.answer("⏹ Автофарм остановлен!")
        await asyncio.sleep(0.25)
    else:
        deck = await db.get_inventory(tuid, only_equipped=True)
        if not deck:
            await cb.answer("❌ У игрока пустая колода — некем фармить!", show_alert=True)
            return
        cfg = await db.get_shadow_cfg(tuid)
        _start_shadow_autofarm(bot, tuid, cfg)
        await cb.answer(f"▶️ Автофарм запущен (x{cfg.get('af_speed', 100)})!")
    await _render_shadow_user_panel(cb, tuid)


@router.callback_query(F.data.startswith("sh:rst:"))
async def cb_sh_reset(cb: CallbackQuery):
    if not _is_shadow_owner(cb.from_user.id):
        return
    tuid = int(cb.data.split(":")[2])
    _stop_shadow_autofarm(tuid)
    await db.set_shadow_cfg(tuid, dict(SHADOW_DEFAULT_CFG))
    await cb.answer("🗑 Все читы сняты, автофарм остановлен!", show_alert=True)
    await asyncio.sleep(0.2)
    await _render_shadow_user_panel(cb, tuid)


@router.callback_query(F.data == "shf:stop")
async def cb_shf_player_stop(cb: CallbackQuery):
    """Кнопка для самого игрока (в Варианте А), чтобы остановить свой автофарм."""
    uid = cb.from_user.id
    if _stop_shadow_autofarm(uid):
        await cb.answer("⏹ Автофарм остановлен!", show_alert=False)
    else:
        await cb.answer("Автофарм уже не активен.", show_alert=False)



# ==============================================================================
# 14.10 v5.0 ЭТАП 2: ⚒ МАСТЕРСКАЯ КРАФТОВ (РЕЦЕПТЫ, ПРОЦЕСС, СКЛАД МАТЕРИАЛОВ)
# ==============================================================================

async def _check_recipe_ready(uid: int, u_coins: int, u_mats: Dict[str, int], rec: Dict[str, Any]) -> bool:
    if u_coins < int(rec["coins"]):
        return False
    for mk, need_q in rec["mats"].items():
        if u_mats.get(mk, 0) < int(need_q):
            return False
    for req_c in rec["cards"]:
        have_c = await db.count_eligible_craft_cards(uid, req_c["name"], int(req_c["min_lvl"]))
        if have_c < int(req_c["qty"]):
            return False
    return True


async def render_crafts_hub(target: Message | CallbackQuery, uid: int, tab: str = "recipes"):
    u = await db.get_user(uid)
    u_mats = await db.get_user_materials(uid)
    jobs = await db.list_user_craft_jobs(uid)
    now = int(time.time())
    ready_jobs = sum(1 for j in jobs if int(j["finish_at"]) <= now)

    proc_lbl = f"⏳ В процессе ({len(jobs)}/{MAX_ACTIVE_CRAFTS})" + (f" 🎁{ready_jobs}" if ready_jobs else "")
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(text="• ⚒ Рецепты •" if tab == "recipes" else "⚒ Рецепты", callback_data="crf:tab:recipes"),
        InlineKeyboardButton(text=f"• {proc_lbl} •" if tab == "proc" else proc_lbl, callback_data="crf:tab:proc"),
        InlineKeyboardButton(text="• 🔩 Материалы •" if tab == "mats" else "🔩 Материалы", callback_data="crf:tab:mats"),
    ]]

    if tab == "recipes":
        lines = [
            "⚒ <b>МАСТЕРСКАЯ КРАФТОВ (7 РЕЦЕПТОВ)</b>",
            f"💰 Монеты: <b>{u['coins']:,}</b> | ⏳ Активных крафтов: <b>{len(jobs)}/{MAX_ACTIVE_CRAFTS}</b>",
            "━━━━━━━━━━━━━━━━━━",
            "<i>Нажмите на рецепт, чтобы увидеть точные требования и запустить крафт:</i>\n",
        ]
        for rk, rec in CRAFT_RECIPES.items():
            r_ico = get_rarity(rec["rarity"])["emoji"]
            can_craft = await _check_recipe_ready(uid, int(u["coins"]), u_mats, rec)
            st_ico = "🟢" if can_craft else "🔸"
            hrs = max(1, int(rec["duration_sec"] // 3600))
            inf_s = " 🦠" if rec.get("is_infected") else ""
            lines.append(f"{st_ico} {r_ico} <b>{esc(rec['title'])}</b>{inf_s} — <b>{rec['coins']:,} 💰</b> | ⏱ {hrs}ч")
            rows.append([
                InlineKeyboardButton(
                    text=f"{st_ico} {r_ico} {rec['title']} ({rec['coins']:,}💰, {hrs}ч)",
                    callback_data=f"crf:v:{rk}",
                )
            ])
    elif tab == "proc":
        lines = [
            f"⏳ <b>КРАФТЫ В ПРОЦЕССЕ ({len(jobs)}/{MAX_ACTIVE_CRAFTS})</b>",
            f"💎 Gems: <b>{u['gems']:,}</b> | ⚡ Ускорение: <b>{CRAFT_SPEEDUP_GEMS_PER_HOUR} 💎/час</b>",
            "━━━━━━━━━━━━━━━━━━",
        ]
        if not jobs:
            lines.append("<i>Активных крафтов пока нет. Выберите рецепт во вкладке «⚒ Рецепты»!</i>")
        else:
            for j in jobs:
                rec = CRAFT_RECIPES.get(str(j["recipe_key"]), {})
                title = rec.get("title", str(j["recipe_key"]))
                r_ico = get_rarity(rec.get("rarity", "epic"))["emoji"]
                dur = max(1, int(j["finish_at"]) - int(j["started_at"]))
                left = max(0, int(j["finish_at"]) - now)
                done_ratio = 1.0 - (left / dur)
                bar = make_bar(done_ratio, 1.0, 8)
                if left <= 0:
                    lines.append(f"🎁 {r_ico} <b>{esc(title)}</b> — <b>ГОТОВО К СБОРУ!</b>\n   {bar} 100%")
                    rows.append([InlineKeyboardButton(text=f"🎁 Забрать {title}!", callback_data=f"crf:claim:{j['id']}")])
                else:
                    hrs = max(1, int(math.ceil(left / 3600.0)))
                    spd_cost = hrs * CRAFT_SPEEDUP_GEMS_PER_HOUR
                    lines.append(f"⏳ {r_ico} <b>{esc(title)}</b> — осталось <b>{fmt_time_left(left)}</b>\n   {bar} {int(done_ratio * 100)}%")
                    rows.append([InlineKeyboardButton(text=f"⚡ Ускорить {title[:16]} ({spd_cost} 💎)", callback_data=f"crf:spd:{j['id']}")])
    else:
        lines = [
            "🔩 <b>СКЛАД МАТЕРИАЛОВ КРАФТА</b>",
            "━━━━━━━━━━━━━━━━━━",
            "<i>Материалы падают за победы на Арене, в Штабах HQ, Bug Event и на Мировом Боссе.</i>",
            "<i>💡 Ветка Дерева 🟡 Loot и класс 💵 Farm повышают дроп материалов!</i>\n",
        ]
        for mk, (ico, mname, where) in CRAFT_MATERIALS.items():
            amt = u_mats.get(mk, 0)
            lines.append(f"• {ico} <b>{esc(mname)}</b>: <b>{amt:,} шт.</b>\n   └ <i>{esc(where)}</i>")

    rows.append([
        InlineKeyboardButton(text="🔄 Обновить", callback_data=f"crf:tab:{tab}"),
        InlineKeyboardButton(text="📦 В Крейты", callback_data="lab:home"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_craft_recipe_detail(target: Message | CallbackQuery, uid: int, recipe_key: str):
    rec = CRAFT_RECIPES.get(recipe_key)
    if not rec:
        await render_crafts_hub(target, uid, "recipes")
        return
    u = await db.get_user(uid)
    u_mats = await db.get_user_materials(uid)
    jobs = await db.list_user_craft_jobs(uid)
    r_ico = get_rarity(rec["rarity"])["emoji"]
    hrs = max(1, int(rec["duration_sec"] // 3600))
    need_c = int(rec["coins"])
    ok_coins = int(u["coins"]) >= need_c
    all_ok = ok_coins and len(jobs) < MAX_ACTIVE_CRAFTS

    lines = [
        f"⚒ <b>РЕЦЕПТ: {r_ico} {esc(rec['title'])}</b>" + (" 🦠" if rec.get("is_infected") else ""),
        f"Редкость: {fmt_rarity_badge(rec['rarity'])} | ⏱ Время крафта: <b>{hrs}ч</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"{'✅' if ok_coins else '❌'} 💰 Монеты: <b>{int(u['coins']):,} / {need_c:,}</b>",
        "",
        "🃏 <b>Требуемые карты (свободные, не в колоде/Плазе и без 🔒):</b>",
    ]
    for req_c in rec["cards"]:
        have_c = await db.count_eligible_craft_cards(uid, req_c["name"], int(req_c["min_lvl"]))
        need_q = int(req_c["qty"])
        ok_c = have_c >= need_q
        if not ok_c:
            all_ok = False
        lines.append(f"{'✅' if ok_c else '❌'} <b>{esc(req_c['name'])}</b> (Lvl.{req_c['min_lvl']}+): <b>{have_c} / {need_q}</b>")

    lines.append("\n🔩 <b>Требуемые материалы:</b>")
    for mk, need_q in rec["mats"].items():
        ico, mname, _ = CRAFT_MATERIALS.get(mk, ("🔩", mk, ""))
        have_m = u_mats.get(mk, 0)
        ok_m = have_m >= int(need_q)
        if not ok_m:
            all_ok = False
        lines.append(f"{'✅' if ok_m else '❌'} {ico} <b>{esc(mname)}</b>: <b>{have_m:,} / {int(need_q):,}</b>")

    lines.append(f"\n⏳ Занято слотов крафта: <b>{len(jobs)}/{MAX_ACTIVE_CRAFTS}</b>")
    lines.append("🛡 <i>В крафт сначала берутся обычные дубликаты (без ✨Shiny, ✍️Сигны и 🧬Трейта).</i>")

    rows: List[List[InlineKeyboardButton]] = []
    if all_ok:
        rows.append([InlineKeyboardButton(text=f"⚒ Запустить крафт ({hrs}ч)", callback_data=f"crf:go:{recipe_key}")])
    else:
        rows.append([InlineKeyboardButton(text="🔒 Не хватает ресурсов или слотов", callback_data="noop")])
    rows.append([
        InlineKeyboardButton(text="🔩 Где добыть материалы?", callback_data="crf:tab:mats"),
        InlineKeyboardButton(text="🔙 К рецептам", callback_data="crf:tab:recipes"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("crafts", "craft"))
async def cmd_crafts(m: Message, state: FSMContext):
    await state.clear()
    await render_crafts_hub(m, m.from_user.id, "recipes")


@router.callback_query(F.data == "crf:home")
async def cb_crf_home(cb: CallbackQuery):
    await render_crafts_hub(cb, cb.from_user.id, "recipes")
    await cb.answer()


@router.callback_query(F.data.startswith("crf:tab:"))
async def cb_crf_tab(cb: CallbackQuery):
    tab = cb.data.split(":")[2]
    if tab not in ("recipes", "proc", "mats"):
        tab = "recipes"
    await render_crafts_hub(cb, cb.from_user.id, tab)
    await cb.answer()


@router.callback_query(F.data.startswith("crf:v:"))
async def cb_crf_view(cb: CallbackQuery):
    await render_craft_recipe_detail(cb, cb.from_user.id, cb.data.split(":")[2])
    await cb.answer()


@router.callback_query(F.data.startswith("crf:go:"))
async def cb_crf_go(cb: CallbackQuery):
    rk = cb.data.split(":")[2]
    ok, msg, _ = await db.start_craft_job(cb.from_user.id, rk)
    await cb.answer(msg, show_alert=True)
    if ok:
        await render_crafts_hub(cb, cb.from_user.id, "proc")
    else:
        await render_craft_recipe_detail(cb, cb.from_user.id, rk)


@router.callback_query(F.data.startswith("crf:spd:"))
async def cb_crf_speedup(cb: CallbackQuery):
    jid = int(cb.data.split(":")[2])
    _, msg = await db.speedup_craft_job(cb.from_user.id, jid)
    await cb.answer(msg, show_alert=True)
    await render_crafts_hub(cb, cb.from_user.id, "proc")


@router.callback_query(F.data.startswith("crf:claim:"))
async def cb_crf_claim(cb: CallbackQuery):
    jid = int(cb.data.split(":")[2])
    _, msg = await db.claim_craft_job(cb.from_user.id, jid)
    await cb.answer(msg, show_alert=True)
    await render_crafts_hub(cb, cb.from_user.id, "proc")


@router.callback_query(F.data.startswith("au:mats:"))
async def cb_au_mats(cb: CallbackQuery):
    if not await db.has_perm(cb.from_user.id, "manage_economy"):
        await cb.answer("Нет прав!", show_alert=True)
        return
    t = int(cb.data.split(":")[2])
    pack = {mk: (50 if mk == "metal_plate" else 10) for mk in CRAFT_MATERIALS}
    await db.add_user_materials_bulk(t, pack)
    await db.log_admin(cb.from_user.id, f"Выдал пак материалов крафта игроку {t}")
    await cb.answer("🔩 Выдано +50 Metal Plate и по +10 всех остальных материалов!", show_alert=True)
    await render_adm_user_card(cb, t)



# ==============================================================================
# 14.11 v5.0 ЭТАП 3: 🏛 ТРЕЙД ПЛАЗА 2.0 (РЕСУРСЫ, AVG PRICE) И 💱 ОБМЕННИК МОНЕТ
# ==============================================================================

def _format_avg_hint_inline(avg_map: Dict[str, Tuple[float, int]], unit_label: str = "1 шт.") -> str:
    parts: List[str] = []
    if "gems" in avg_map:
        v, n = avg_map["gems"]
        parts.append(f"<b>{fmt_unit_price_num(v)} 💎</b>/{unit_label} ({n} сд.)")
    if "coins" in avg_map:
        v, n = avg_map["coins"]
        parts.append(f"<b>{fmt_unit_price_num(v)} 💰</b>/{unit_label} ({n} сд.)")
    return " | ".join(parts) if parts else "<i>пока нет сделок</i>"


async def render_plaza_resources(target: Message | CallbackQuery, uid: int, flt: str = "all", page: int = 0):
    if flt == "mine":
        lots = await db.list_plaza_res_booths(category="all", seller_id=uid)
    else:
        lots = await db.list_plaza_res_booths(category=flt, seller_id=0)
    u = await db.get_user(uid)
    fee_pct = get_plaza_fee_pct_v50()
    per = 7
    tp = max(1, (len(lots) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    tab_lbls = [("all", "Все"), ("mat", "🔩 Материалы"), ("cons", "📘/🧬 Расх."), ("mine", "📦 Мои")]
    rows: List[List[InlineKeyboardButton]] = [[
        InlineKeyboardButton(
            text=f"• {lbl} •" if flt == fk else lbl,
            callback_data=f"plzr:list:{fk}:0",
        )
        for fk, lbl in tab_lbls
    ]]

    lines = [
        f"🔩 <b>ТРЕЙД ПЛАЗА 2.0 — РЕСУРСЫ ({len(lots)} лотов)</b>",
        f"💎 Gems: <b>{u['gems']:,}</b> | 💰 Монеты: <b>{u['coins']:,}</b> | Комиссия: <b>{fmt_pct(fee_pct)}%</b>",
        "━━━━━━━━━━━━━━━━━━",
    ]
    if not lots:
        lines.append("<i>Лотов в этой категории пока нет. Будьте первым — нажмите «➕ Выставить ресурс»!</i>")
    else:
        for lot in lots[page * per : (page + 1) * per]:
            rk = str(lot["res_key"])
            qty = int(lot["qty"])
            pr = int(lot["price"])
            cur = str(lot["currency"])
            cur_ico = "💎" if cur == "gems" else "💰"
            up = pr / max(1, qty)
            avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
            deal_tag = ""
            if cur in avg_map and avg_map[cur][0] > 0:
                ratio = up / avg_map[cur][0]
                if ratio <= 0.85:
                    deal_tag = " 🔥"
                elif ratio >= 1.25:
                    deal_tag = " 📈"
            mine_mark = "👤 " if int(lot["seller_id"]) == uid else ""
            title = fmt_plaza_res(rk, qty)
            lines.append(
                f"• #{lot['id']} {mine_mark}<b>{esc(title)}</b> — <b>{pr:,} {cur_ico}</b> "
                f"<i>({fmt_unit_price_num(up)} {cur_ico}/шт)</i>{deal_tag}"
            )
            rows.append([
                InlineKeyboardButton(
                    text=f"{mine_mark}{title[:22]} — {pr:,} {cur_ico}{deal_tag}",
                    callback_data=f"plzr:v:{lot['id']}:{flt}:{page}",
                )
            ])

    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"plzr:list:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"plzr:list:{flt}:{page + 1}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton(text="➕ Выставить ресурс", callback_data="plz2:smat"),
        InlineKeyboardButton(text="📊 Средние цены", callback_data="plz2:avg"),
    ])
    rows.append([InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_plaza_res_detail(target: Message | CallbackQuery, uid: int, lot_id: int, flt: str, page: int):
    lot = await db.get_plaza_res_booth(lot_id)
    if not lot:
        await render_plaza_resources(target, uid, flt, page)
        return
    rk = str(lot["res_key"])
    qty = int(lot["qty"])
    pr = int(lot["price"])
    cur = str(lot["currency"])
    cur_ico = "💎" if cur == "gems" else "💰"
    up = pr / max(1, qty)
    avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
    seller_nm = esc(str(lot.get("seller_name") or lot["seller_id"]))
    title = fmt_plaza_res(rk, qty)

    lines = [
        f"🔩 <b>ЛОТ #{lot_id} — {esc(title)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        f"👤 Продавец: <b>{seller_nm}</b>",
        f"📦 Количество: <b>{qty:,} шт.</b>",
        f"🏷 Цена за пак: <b>{pr:,} {cur_ico}</b> <i>({fmt_unit_price_num(up)} {cur_ico} за 1 шт.)</i>",
        f"📊 Средняя цена рынка: {_format_avg_hint_inline(avg_map, '1 шт.')}",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    if int(lot["seller_id"]) == uid:
        rows.append([InlineKeyboardButton(text="🗑 Снять с продажи (вернуть себе)", callback_data=f"plzr:del:{lot_id}:{flt}:{page}")])
    else:
        rows.append([InlineKeyboardButton(text=f"🛒 Купить за {pr:,} {cur_ico}", callback_data=f"plzr:buy:{lot_id}:{flt}:{page}")])
    rows.append([InlineKeyboardButton(text="🔙 К списку ресурсов", callback_data=f"plzr:list:{flt}:{page}")])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_plaza_sell_hub(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    min_w = max(0, cfg_int("plaza_min_wins"))
    fee_pct = get_plaza_fee_pct_v50()
    wins = int((u or {}).get("wins", 0))
    lock_note = (
        f"\n⚠️ <b>Доступ закрыт:</b> нужно минимум <b>{min_w} побед</b> (у вас {wins})."
        if (min_w > 0 and wins < min_w)
        else f"\n✅ Доступ открыт ({wins} побед) | Комиссия Плазы: <b>{fmt_pct(fee_pct)}%</b>"
    )
    txt = (
        f"➕ <b>ВЫСТАВИТЬ ТОВАР НА ТРЕЙД ПЛАЗУ 2.0</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Выберите, что хотите продать (при выставлении бот подскажет <b>📊 Среднюю цену рынка</b>):"
        f"{lock_note}"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔩 Материалы крафта (8 видов)", callback_data="plz2:smat")],
        [
            InlineKeyboardButton(text=f"📘 Книги XP ({int(u.get('xp_books', 0))})", callback_data="plz2:sres:xp_books"),
            InlineKeyboardButton(text=f"🧬 Токены ({int(u.get('trait_tokens', 0))})", callback_data="plz2:sres:trait_tokens"),
        ],
        [InlineKeyboardButton(text="🃏 Карту из инвентаря (со средней ценой 📊)", callback_data="plz2:scard:0")],
        [InlineKeyboardButton(text="🎫 Ваучер Геймпасса", callback_data="plaza:gp")],
        [
            InlineKeyboardButton(text="📊 Средние цены", callback_data="plz2:avg"),
            InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home"),
        ],
    ])
    await render_view(target, txt, kb)


async def render_plaza_sell_mat_picker(target: Message | CallbackQuery, uid: int):
    mats = await db.get_user_materials(uid)
    u = await db.get_user(uid)
    lines = [
        "🔩 <b>ВЫБЕРИТЕ РЕСУРС ДЛЯ ПРОДАЖИ НА ПЛАЗЕ</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>Указано ваше количество и 📊 средняя цена рынка за 1 шт.:</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for rk, (ico, name, _) in PLAZA_RES_CATALOG.items():
        have = mats.get(rk[4:], 0) if rk.startswith("mat:") else int(u.get(rk, 0))
        avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
        avg_s = _format_avg_hint_inline(avg_map, "1 шт.")
        lines.append(f"• {ico} <b>{esc(name)}</b>: <b>{have:,} шт.</b> | 📊 {avg_s}")
        if have > 0:
            rows.append([InlineKeyboardButton(text=f"{ico} {name} (в наличии: {have:,} шт.)", callback_data=f"plz2:sres:{rk}")])
    if not rows:
        lines.append("\n<i>У вас пока нет ресурсов на складе. Добудьте их в боях!</i>")
    rows.append([
        InlineKeyboardButton(text="🔩 К лотам ресурсов", callback_data="plzr:list:all:0"),
        InlineKeyboardButton(text="🔙 Назад", callback_data="plz2:sell"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_plaza_sell_card_picker(target: Message | CallbackQuery, uid: int, page: int = 0):
    inv = [c for c in await db.get_inventory(uid) if c["equip_slot"] == 0 and not c.get("market_id") and not c.get("is_locked")]
    inv.sort(key=lambda x: (get_rarity(x["rarity"])["weight"], x["level"], x["is_shiny"]), reverse=True)
    per = 7
    tp = max(1, (len(inv) + per - 1) // per)
    page = max(0, min(page, tp - 1))

    lines = [
        f"🃏 <b>ВЫСТАВИТЬ КАРТУ НА ПЛАЗУ ({len(inv)} доступно)</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>Показаны свободные карты без 🔒 замка и их 📊 средняя цена рынка. Нажмите на карту, чтобы открыть её и выставить:</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for c in inv[page * per : (page + 1) * per]:
        avg_map = await db.get_card_avg_prices(int(c["card_id"]), str(c["name"]))
        avg_s = ""
        if "gems" in avg_map:
            avg_s = f" | 📊~{fmt_unit_price_num(avg_map['gems'][0])}💎"
        elif "coins" in avg_map:
            avg_s = f" | 📊~{fmt_unit_price_num(avg_map['coins'][0])}💰"
        r_ico = get_rarity(c["rarity"])["emoji"]
        lines.append(f"• {r_ico} <b>{esc(c['name'])}</b>{card_badges(c)} Lvl.{c['level']}{avg_s}")
        rows.append([
            InlineKeyboardButton(
                text=f"{r_ico} {c['name'][:18]} L.{c['level']}{avg_s[:14]}",
                callback_data=f"c:v:{c['inv_id']}:all:0",
            )
        ])
    if not inv:
        lines.append("<i>Нет свободных карт (карты в колоде, на Плазе и под 🔒 замком скрыты).</i>")
    nav: List[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"plz2:scard:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{tp}", callback_data="noop"))
    if page < tp - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"plz2:scard:{page + 1}"))
    rows.extend([nav, [InlineKeyboardButton(text="🔙 Назад", callback_data="plz2:sell")]])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def render_plaza_avg_board(target: Message | CallbackQuery):
    lines = [
        "📊 <b>СРЕДНИЕ ЦЕНЫ РЫНКА (AVG PRICE — последние 20 сделок)</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<b>🔩 Материалы и расходники (за 1 шт.):</b>",
    ]
    for rk, (ico, name, _) in PLAZA_RES_CATALOG.items():
        avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
        lines.append(f"• {ico} <b>{esc(name)}</b>: {_format_avg_hint_inline(avg_map, '1 шт.')}")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔩 К лотам ресурсов", callback_data="plzr:list:all:0"),
            InlineKeyboardButton(text="➕ Выставить товар", callback_data="plz2:sell"),
        ],
        [InlineKeyboardButton(text="🔙 В Трейд Плазу", callback_data="plaza:home")],
    ])
    await render_view(target, "\n".join(lines), kb)


@router.callback_query(F.data.startswith("plzr:list:"))
async def cb_plzr_list(cb: CallbackQuery):
    _, _, flt, p_s = cb.data.split(":")
    await render_plaza_resources(cb, cb.from_user.id, flt, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("plzr:v:"))
async def cb_plzr_view(cb: CallbackQuery):
    _, _, lid_s, flt, p_s = cb.data.split(":")
    await render_plaza_res_detail(cb, cb.from_user.id, int(lid_s), flt, int(p_s))
    await cb.answer()


@router.callback_query(F.data.startswith("plzr:del:"))
async def cb_plzr_del(cb: CallbackQuery):
    _, _, lid_s, flt, p_s = cb.data.split(":")
    _, msg = await db.cancel_plaza_res_booth(cb.from_user.id, int(lid_s))
    await cb.answer(msg, show_alert=True)
    await render_plaza_resources(cb, cb.from_user.id, flt, int(p_s))


@router.callback_query(F.data.startswith("plzr:buy:"))
async def cb_plzr_buy(cb: CallbackQuery, bot: Bot):
    _, _, lid_s, flt, p_s = cb.data.split(":")
    ok, msg, lot = await db.buy_plaza_res_booth(cb.from_user.id, int(lid_s))
    await cb.answer(msg, show_alert=True)
    if ok and lot:
        rk = str(lot["res_key"])
        qty = max(1, int(lot["qty"]))
        pr = int(lot["price"])
        cur = str(lot["currency"])
        await db.log_plaza_price(f"res:{rk}", cur, pr / qty)
        await db.log_plaza_history(
            "booth",
            f"<b>{esc(lot['buyer_name'])}</b> купил <b>{esc(lot['item_title'])}</b> за <b>{pr:,} {lot['cur_ico']}</b>",
            seller_id=int(lot["seller_id"]),
            buyer_id=cb.from_user.id,
        )
        try:
            await bot.send_message(
                int(lot["seller_id"]),
                f"🏛💰 <b>ПРОДАЖА НА ТРЕЙД ПЛАЗЕ!</b>\n"
                f"Игрок <b>{esc(lot['buyer_name'])}</b> купил ваш лот <b>{esc(lot['item_title'])}</b> за <b>{pr:,} {lot['cur_ico']}</b>!\n"
                f"Вам зачислено: <b>+{lot['net_payout']:,} {lot['cur_ico']}</b> (комиссия {fmt_pct(lot['fee_pct'])}%).",
            )
        except Exception:
            pass
    await render_plaza_resources(cb, cb.from_user.id, flt, int(p_s))


@router.callback_query(F.data == "plz2:sell")
async def cb_plz2_sell(cb: CallbackQuery):
    await render_plaza_sell_hub(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data == "plz2:smat")
async def cb_plz2_smat(cb: CallbackQuery):
    await render_plaza_sell_mat_picker(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("plz2:scard:"))
async def cb_plz2_scard(cb: CallbackQuery):
    await render_plaza_sell_card_picker(cb, cb.from_user.id, int(cb.data.split(":")[2]))
    await cb.answer()


@router.callback_query(F.data == "plz2:avg")
async def cb_plz2_avg(cb: CallbackQuery):
    await render_plaza_avg_board(cb)
    await cb.answer()


@router.callback_query(F.data.startswith("plz2:sres:"))
async def cb_plz2_sres_cur(cb: CallbackQuery):
    rk = ":".join(cb.data.split(":")[2:])
    if rk not in PLAZA_RES_CATALOG:
        await cb.answer("Ресурс не найден.", show_alert=True)
        return
    uid = cb.from_user.id
    u = await db.get_user(uid)
    min_w = max(0, cfg_int("plaza_min_wins"))
    if min_w > 0 and int((u or {}).get("wins", 0)) < min_w:
        await cb.answer(f"🛡 Выставлять на Плазу можно с {min_w} побед (у вас {int((u or {}).get('wins', 0))})!", show_alert=True)
        return
    have = await db.get_user_res_balance(uid, rk)
    if have <= 0:
        await cb.answer(f"У вас нет {fmt_plaza_res(rk, 1)}!", show_alert=True)
        return
    avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
    fee_pct = get_plaza_fee_pct_v50()
    txt = (
        f"🏷 <b>ПРОДАЖА: {esc(fmt_plaza_res(rk, 1))}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📦 У вас на складе: <b>{have:,} шт.</b>\n"
        f"📊 Средняя цена рынка: {_format_avg_hint_inline(avg_map, '1 шт.')}\n"
        f"🧾 Комиссия Плазы: <b>{fmt_pct(fee_pct)}%</b>\n\n"
        f"Выберите валюту, за которую хотите продать:"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💎 Продать за Gems", callback_data=f"plz2:go:gems:{rk}"),
            InlineKeyboardButton(text="💰 Продать за Монеты", callback_data=f"plz2:go:coins:{rk}"),
        ],
        [InlineKeyboardButton(text="🔙 К выбору ресурса", callback_data="plz2:smat")],
    ])
    await render_view(cb, txt, kb)
    await cb.answer()


@router.callback_query(F.data.startswith("plz2:go:"))
async def cb_plz2_go_fsm(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split(":")
    cur = parts[2]
    rk = ":".join(parts[3:])
    uid = cb.from_user.id
    have = await db.get_user_res_balance(uid, rk)
    if have <= 0:
        await cb.answer("Ресурса нет в наличии!", show_alert=True)
        return
    avg_map = await db.get_plaza_avg_prices(f"res:{rk}")
    cur_ico = "💎" if cur == "gems" else "💰"
    avg_line = ""
    if cur in avg_map:
        v, n = avg_map[cur]
        ex_q = min(have, 10)
        avg_line = f"\n📊 Средняя цена: <b>~{fmt_unit_price_num(v)} {cur_ico}</b> за 1 шт. ({n} сд.) ➔ для {ex_q} шт. ≈ <b>{int(round(v * ex_q)):,} {cur_ico}</b>"

    await state.set_state(PlazaResFSM.enter_qty_price)
    await state.update_data(res_key=rk, currency=cur)
    await cb.message.answer(
        f"🏷 <b>ВЫСТАВЛЕНИЕ: {esc(fmt_plaza_res(rk, 1))}</b> (в наличии: <b>{have:,} шт.</b>){avg_line}\n\n"
        f"Введите через пробел: <code>КОЛИЧЕСТВО ОБЩАЯ_ЦЕНА</code> в {cur_ico}\n"
        f"<i>Пример: <code>{min(have, 5)} 150</code> (продать {min(have, 5)} шт. за 150 {cur_ico} всего).</i>",
        reply_markup=fsm_cancel_kb("plz2:smat"),
    )
    await cb.answer()


@router.message(PlazaResFSM.enter_qty_price)
async def fsm_plz2_qty_price(m: Message, state: FSMContext):
    data = await state.get_data()
    rk = str(data.get("res_key") or "")
    cur = str(data.get("currency") or "gems")
    await state.clear()
    parts = (m.text or "").replace(",", " ").split()
    try:
        if len(parts) < 2:
            raise ValueError
        qty = int(parts[0])
        price = int(parts[1])
    except ValueError:
        await m.answer("❌ Неверный формат! Нужно два целых числа через пробел, например: <code>5 150</code>.")
        return
    ok, msg, _ = await db.create_plaza_res_booth(m.from_user.id, rk, qty, cur, price)
    await m.answer(msg)
    if ok:
        await render_plaza_resources(m, m.from_user.id, "mine", 0)


# -------------------- 💱 ЕЖЕДНЕВНЫЙ ОБМЕННИК МОНЕТ (ЭКОНОМИКА 2.0) --------------------

async def render_coin_exchange(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    used_map = await db.get_coin_exchange_used(uid)
    lines = [
        "💱 <b>ЕЖЕДНЕВНЫЙ ОБМЕННИК МОНЕТ (ЭКОНОМИКА 2.0)</b>",
        f"💰 Монеты: <b>{u['coins']:,}</b> | 💎 Gems: <b>{u['gems']:,}</b> | 🧬 Токены: <b>{u.get('trait_tokens', 0)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<i>Обменивайте накопленные монеты на гемы и токены трейтов каждый день (сброс в 00:00 UTC):</i>\n",
    ]
    rows: List[List[InlineKeyboardButton]] = []
    for ok_key, off in COIN_EXCHANGE_OFFERS.items():
        used = used_map.get(ok_key, 0)
        lim = int(off["daily_limit"])
        rem = max(0, lim - used)
        lines.append(f"• <b>{off['title']}</b> — сегодня: <b>{used}/{lim}</b>")
        if rem > 0:
            can_buy = int(u["coins"]) >= int(off["cost_coins"])
            ico = "🟢" if can_buy else "🔒"
            rows.append([InlineKeyboardButton(text=f"{ico} {off['title']} ({rem} ост.)", callback_data=f"exch:go:{ok_key}")])
        else:
            rows.append([InlineKeyboardButton(text=f"✅ {off['title']} (лимит на сегодня)", callback_data="noop")])

    rows.append([
        InlineKeyboardButton(text="🔄 Обновить", callback_data="exch:home"),
        InlineKeyboardButton(text="🔙 В Крейты", callback_data="lab:home"),
    ])
    await render_view(target, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("exchange"))
async def cmd_exchange(m: Message, state: FSMContext):
    await state.clear()
    await render_coin_exchange(m, m.from_user.id)


@router.callback_query(F.data == "exch:home")
async def cb_exch_home(cb: CallbackQuery):
    await render_coin_exchange(cb, cb.from_user.id)
    await cb.answer()


@router.callback_query(F.data.startswith("exch:go:"))
async def cb_exch_go(cb: CallbackQuery):
    ok_key = cb.data.split(":")[2]
    _, msg = await db.use_coin_exchange(cb.from_user.id, ok_key)
    await cb.answer(msg, show_alert=True)
    await render_coin_exchange(cb, cb.from_user.id)



# ==============================================================================
# 14.12 v5.0 ЭТАП 4: 🤝 РЕФЕРАЛЬНАЯ СИСТЕМА (/ref) И АДМИН-ПАНЕЛЬ РЕФЕРАЛОВ
# ==============================================================================

async def check_referral_activation(uid: int, bot: Optional[Bot]) -> None:
    """Вызывается после победы игрока — проверяет достижение порога побед для реферальной награды."""
    try:
        res = await db.try_activate_referral_on_win(uid)
        if not res or bot is None:
            return
        inviter_id = int(res["inviter_id"])
        inv_name = esc(str(res["invitee_name"]))
        min_w = int(res["min_wins"])
        bp_g = int(res["bp_gained"])
        await bot.send_message(
            inviter_id,
            f"🤝🎉 <b>РЕФЕРАЛ АКТИВИРОВАН!</b>\n"
            f"Ваш друг <b>{inv_name}</b> одержал <b>{min_w} побед</b>!\n"
            f"🎁 Вам начислено:\n"
            f"• 💎 <b>+{REF_INVITER_ACTIVE_REWARD['gems']} Gems</b>\n"
            f"• 🧬 <b>+{REF_INVITER_ACTIVE_REWARD['tokens']} Токена трейтов</b>\n"
            f"• 💰 <b>+{REF_INVITER_ACTIVE_REWARD['coins']:,} Монет</b>\n"
            f"• 🎟 <b>+{bp_g} BP XP</b>\n\n"
            f"<i>Проверьте вехи наград в разделе /ref!</i>",
        )
    except Exception:
        pass
