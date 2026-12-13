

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
        await m.answer("❌ Пример: <code>1.05 1.45 1.65 2.15</code>")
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
        [InlineKeyboardButton(text="🔩 +Материалы крафта", callback_data=f"au:mats:{t_uid}")],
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
        for t_plain in ("admins", "signers", "user_quests", "user_materials", "craft_jobs", "referrals", "gamepass_vouchers", "user_active_passes", "promo_uses", "trade_board", "clans", "clan_members", "clan_requests", "clan_war_scores", "clan_war_claims"):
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
        f"BP XP даётся за Арену/HQ (+6..10), Ивент (+8..16), Босса (+4), квесты (+30/100), Баг-репорт (+45..65) и ежедневку (+25). За крейты BP XP НЕ начисляется!</i>"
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
