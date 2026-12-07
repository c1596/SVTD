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
    res_booths = await db.list_plaza_res_booths()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🏪 Карты ({len(booths)})", callback_data="plaza:booths:all:0"), InlineKeyboardButton(text=f"🔩 Ресурсы ({len(res_booths)})", callback_data="plzr:list:all:0")],
        [InlineKeyboardButton(text="➕ Выставить товар", callback_data="plz2:sell"), InlineKeyboardButton(text="📊 Средние цены", callback_data="plz2:avg")],
        [InlineKeyboardButton(text="🤝 Прямые трейды", callback_data="tr:menu"), InlineKeyboardButton(text=f"📢 Доска LF/FT ({len(board)})", callback_data="plaza:board:0")],
        [InlineKeyboardButton(text=f"🎫 Геймпассы ({len(vouchers)})", callback_data="plaza:gp"), InlineKeyboardButton(text="📜 История (20)", callback_data="plaza:hist")],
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
        _p_cur = "gems" if ("💎" in str(lot.get("cur_ico", "")) or lot.get("currency") == "gems") else "coins"
        if lot.get("card_id"):
            await db.log_plaza_price(f"card:{lot['card_id']}", _p_cur, float(lot["price"]))
        _raw_t = re.sub(r"\s*\[#\d+\]", "", str(lot.get("item_title", ""))).strip().lower()
        if _raw_t:
            await db.log_plaza_price(f"title:{_raw_t}", _p_cur, float(lot["price"]))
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
    base_cd = max(5, int(round((cfg_int("wb_cooldown_sec") / max(1.0, tb["speed"])) * c_bon["boss_cd_mult"] * _chr_m * (1.0 - tb["cd_red_pct"] / 100.0))))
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
        base_cd = max(5, int(round(((0 if get_shadow_cached(uid).get("wb") else cfg_int("wb_cooldown_sec")) / max(1.0, tb["speed"])) * c_bon["boss_cd_mult"] * _chr_m * (1.0 - tb["cd_red_pct"] / 100.0))))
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
            st = calc_card_stats(c, clan_stat_mult=c_bon["combat_stat_mult"] * tb["squad_power"], tree_atk_mult=tb["dmg_mult"], tree_hp_mult=tb["hp_mult"])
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
        if get_shadow_cached(uid).get("wb") or get_shadow_cached(uid).get("god"):
            total_mult *= 3.0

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
        wb_hit_mats = roll_battle_materials("wb_hit", "hit", tb["loot_mult"], get_deck_farm_bonuses(deck)["loot_bonus"])
        if wb_hit_mats:
            await db.add_user_materials_bulk(uid, wb_hit_mats)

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
                wb_kill_mats = roll_battle_materials("wb_kill", "boss", ptb["loot_mult"], 0.0)
                await db.add_user_materials_bulk(p_uid, wb_kill_mats)
                wb_mat_line = f"\n🔩 Материалы: <b>{esc(format_materials_inline(wb_kill_mats))}</b>" if wb_kill_mats else ""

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
                        f"💰 <b>+{tot_c:,}</b> | 💎 <b>+{tot_g}</b>{wb_mat_line}{lh_tag}{drop_line}",
                    )
                except Exception:
                    pass
            await cb.answer(f"💀💥 ФИНАЛЬНЫЙ УДАР -{int(score_dmg):,}! Босс повержен!", show_alert=True)
        else:
            ms_alert = f" | 🎁 Веха {'/'.join(f'{m}%' for m in newly_hit_ms)}!" if newly_hit_ms else ""
            _hm_s = f" | +{format_materials_inline(wb_hit_mats)}" if wb_hit_mats else ""
            await cb.answer(f"⚔️ -{int(score_dmg):,} урона (+{hit_coins}💰{_hm_s} | Комбо x{combo_mult:.2f}){shield_note}{stun_note}{ms_alert}", show_alert=bool(shield_note or stun_note or newly_hit_ms))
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
        f"⚙️ <b>АДМИН-ПАНЕЛЬ — {esc(brand)} (v5.0)</b>\n━━━━━━━━━━━━━━━━━━\n"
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
            InlineKeyboardButton(text="🤝 Рефералы", callback_data="adm:ref"),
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
