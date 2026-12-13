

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
        "🚀 Главный бот @%s (v5.2) запущен! Владелец: %s | Дочерних ботов (/linkbot): %s",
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
