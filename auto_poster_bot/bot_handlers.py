import os
import re
import html
from datetime import datetime, timedelta, timezone
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram_calendar import SimpleCalendar, SimpleCalendarCallback
from sqlalchemy import select, func, delete
from pyrogram.errors import BadRequest
import asyncio

# Импорты из твоих модулей
from database import AsyncSessionLocal, ParsedPost, Source, TargetChannel, Settings, Admin
from bot_keyboards import get_mod_kb, get_menu, get_schedule_kb
from parser_app import userbot, save_post, process_album, album_cache
from ai_engine import rewrite_text
from image_generator import generate_image  # Импорт генерации изображений
import config

router = Router()

class States(StatesGroup):
    edit_text = State()
    wait_time = State()         
    schedule_custom = State()
    wait_photo_desc = State()  # НОВОЕ СОСТОЯНИЕ для описания фото

# --- УЛУЧШЕННАЯ ПРОВЕРКА ПРАВ ---
async def get_user_role(user_id: int, session) -> str:
    """Возвращает роль пользователя: 'admin', 'all', 'editor', 'moderator', 'parser' или None"""
    if user_id in config.ADMIN_IDS:
        return 'admin'
    
    admin = (await session.execute(select(Admin).where(Admin.telegram_id == user_id))).scalar_one_or_none()
    if admin:
        return admin.role
    return None

async def check_access(message: Message, needed_type: str) -> bool:
    """
    needed_type: 'parse' или 'mod'
    """
    async with AsyncSessionLocal() as session:
        role = await get_user_role(message.from_user.id, session)
        
    if not role:
        await message.answer("⛔️ У вас нет доступа.")
        return False
        
    if role in ['admin', 'all', 'editor']: 
        return True
    
    if needed_type == 'parse' and role == 'parser': 
        return True
    if needed_type == 'mod' and role == 'moderator': 
        return True
    
    await message.answer("⛔️ Недостаточно прав для этого раздела.")
    return False

# ==========================================
# 1. СТАРТ И МЕНЮ
# ==========================================

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    async with AsyncSessionLocal() as session:
        role = await get_user_role(message.from_user.id, session)
    
    if not role:
        return await message.answer("⛔️ Вы не являетесь администратором бота.")

    await message.answer(
        f"👋 <b>Привет, {message.from_user.first_name}!</b>\n"
        f"Ваша роль: <code>{role.upper()}</code>\n\n"
        "Система управления контентом готова.\n"
        "👇 Используйте меню для работы.",
        reply_markup=await get_menu(message.from_user.id, role),
        parse_mode="HTML"
    )

@router.message(F.text == "📖 Подробная инструкция")
async def btn_instruction(message: Message, state: FSMContext):
    await state.clear()
    text = (
        "📖 <b>Как работать с системой:</b>\n\n"
        "<b>1. Роли и Доступ:</b>\n"
        "• <i>Parser</i> — настраивает каналы и ИИ.\n"
        "• <i>Moderator</i> — управляет постами и эфиром.\n"
        "• <i>Editor</i> — полный доступ к контенту.\n\n"
        "<b>2. Публикация:</b>\n"
        "Когда приходит пост, нажмите <b>«✅ Одобрить»</b>. Бот предложит:\n"
        "• 🚀 <i>Прямо сейчас</i> — мгновенная публикация.\n"
        "• 📅 <i>Выбрать дату</i> — через календарь.\n"
        "• 🔄 <i>Каждый день</i> — пост будет выходить ежедневно в это же время.\n\n"
        "<b>3. Генерация изображений:</b>\n"
        "• 🎨 <i>Сгенерировать фото</i> — нейросеть создаст иллюстрацию к посту.\n"
        "• После генерации пост превращается в фото с подписью.\n"
        "• Вы можете описать свою идею для изображения или написать 'авто' для автоматической генерации.\n\n"
        "<b>4. Очередь и Архив:</b>\n"
        "• Нажмите «📅 План публикаций», чтобы увидеть список запланированных постов.\n"
        "• Нажмите «🗄 Архив отложенных», чтобы вернуть отложенные посты."
    )
    await message.answer(text, parse_mode="HTML")

# ==========================================
# 2. УПРАВЛЕНИЕ ДОСТУПОМ (Только Супер-Админ)
# ==========================================

@router.message(F.text == "👥 Управление доступом")
async def btn_access(message: Message):
    if message.from_user.id not in config.ADMIN_IDS:
        return await message.answer("⛔️ Доступно только владельцу.")
        
    async with AsyncSessionLocal() as session:
        admins = (await session.execute(select(Admin))).scalars().all()
        
    txt = "👑 <b>СПИСОК АДМИНИСТРАТОРОВ:</b>\n\n"
    if not admins:
        txt += "<i>Пока назначенных админов нет (только вы).</i>\n\n"
    else:
        for a in admins:
            txt += f"👤 <b>{a.name}</b> (ID: <code>{a.telegram_id}</code>) — {a.role}\n"
            
    txt += (
        "\n👇 <b>Как добавить сотрудника:</b>\n"
        "<code>/add_admin ID Имя Роль</code>\n\n"
        "<b>Роли:</b>\n"
        "• <b>editor</b> — ПАРСИНГ + МОДЕРАЦИЯ (без удаления админов)\n"
        "• <b>parser</b> — только источники и ИИ\n"
        "• <b>moderator</b> — только посты\n"
        "• <b>all</b> — полный доступ\n\n"
        "<i>Пример: /add_admin 123456789 Иван editor</i>\n"
        "<i>Удалить: /del_admin ID</i>"
    )
    await message.answer(txt, parse_mode="HTML")

@router.message(Command("add_admin"))
async def cmd_add_admin(message: Message):
    if message.from_user.id not in config.ADMIN_IDS: 
        return
    try:
        parts = message.text.split(maxsplit=3)
        if len(parts) < 4: 
            raise ValueError
        uid, name, role = int(parts[1]), parts[2], parts[3].lower()
        
        if role not in ['parser', 'moderator', 'all', 'editor']:
            return await message.answer("❌ Роль должна быть: editor, parser, moderator или all")
        
        async with AsyncSessionLocal() as session:
            existing = (await session.execute(select(Admin).where(Admin.telegram_id == uid))).scalar_one_or_none()
            if existing:
                existing.role = role
                existing.name = name
            else:
                session.add(Admin(telegram_id=uid, name=name, role=role))
            await session.commit()
        await message.answer(f"✅ Сотрудник <b>{name}</b> сохранен как <b>{role}</b>.", parse_mode="HTML")
    except:
        await message.answer("❌ Ошибка. Пример: <code>/add_admin 123456789 Иван editor</code>", parse_mode="HTML")

@router.message(Command("del_admin"))
async def cmd_del_admin(message: Message):
    if message.from_user.id not in config.ADMIN_IDS: 
        return
    try:
        uid = int(message.text.split()[1])
        async with AsyncSessionLocal() as session:
            await session.execute(delete(Admin).where(Admin.telegram_id == uid))
            await session.commit()
        await message.answer(f"🗑 Права доступа для ID {uid} отозваны.")
    except:
        await message.answer("❌ Формат: /del_admin ID")

# ==========================================
# 3. МОДЕРАЦИЯ И АРХИВ
# ==========================================

@router.message(F.text == "🗄 Архив отложенных")
async def btn_archive(message: Message):
    if not await check_access(message, 'mod'): 
        return
    
    async with AsyncSessionLocal() as session:
        posts = (await session.execute(
            select(ParsedPost).where(ParsedPost.status == "postponed")
        )).scalars().all()
        
    if not posts: 
        return await message.answer("🗄 Архив пуст.")
    
    await message.answer(f"📂 Найдено отложенных постов: {len(posts)}. Вывожу последние 5...")
    
    for p in posts[-5:]:
        kb = get_mod_kb(p.id)
        header = f"🗄 <b>Из архива</b>\n🔗 <a href='{p.original_url}'>Оригинал</a>\n\n{p.rewritten_text or p.text}"
        await message.answer(
            header, 
            reply_markup=kb, 
            parse_mode="HTML", 
            disable_web_page_preview=True
        )

# ==========================================
# 4. ГЕНЕРАЦИЯ ФОТО (ОБНОВЛЕННЫЙ ФУНКЦИОНАЛ)
# ==========================================

# 1. При нажатии на кнопку - просто спрашиваем, что нарисовать
@router.callback_query(F.data.startswith("genimg_"))
async def cb_gen_image_start(call: CallbackQuery, state: FSMContext):
    post_id = int(call.data.split("_")[1])
    
    # Сохраняем данные поста, чтобы знать куда потом прикрепить фото
    await state.update_data(
        post_id=post_id, 
        msg_id=call.message.message_id, 
        chat_id=call.message.chat.id
    )
    
    await state.set_state(States.wait_photo_desc)
    await call.message.reply(
        "🎨 <b>Что именно нарисовать для этого поста?</b>\n\n"
        "Опишите вашу идею своими словами на русском.\n"
        "<i>Например: 'Робот в библиотеке' или 'Футуристичная Москва в синих тонах'.</i>\n\n"
        "👉 Напишите <b>'авто'</b>, чтобы бот сам придумал сюжет на основе текста поста.",
        parse_mode="HTML"
    )
    await call.answer()

# 2. Обрабатываем ответ пользователя и запускаем генерацию
@router.message(States.wait_photo_desc)
async def process_photo_desc(message: Message, state: FSMContext):
    user_idea = message.text
    data = await state.get_data()
    post_id = data['post_id']
    
    # Сбрасываем стейт сразу, чтобы пользователь мог пользоваться меню
    await state.clear()
    
    # Лоадер
    status_msg = await message.answer("⏳ <b>Принято! Нейросеть начинает рисовать...</b>\nЭто займет около 15 секунд.", parse_mode="HTML")

    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, post_id)
        if not post: 
            return await status_msg.edit_text("❌ Ошибка: пост не найден в базе.")
        
        # Если пользователь написал 'авто', берем текст поста, иначе - его идею
        if user_idea.lower() == 'авто':
            final_request = post.rewritten_text or post.text
        else:
            final_request = user_idea

        # Запуск генерации
        photo_path = await generate_image(final_request)
        
        if not photo_path:
            return await status_msg.edit_text("❌ Не удалось сгенерировать фото. Попробуйте еще раз позже.")

        # Подготовка к отправке
        src = await session.get(Source, post.source_chat_id)
        group_name = src.group_name if src else "?"
        header = f"🔔 <b>Новый пост!</b> (Группа: {group_name})\n🔗 <a href='{post.original_url}'>Оригинал</a>\n\n{post.rewritten_text or post.text}"
        kb = get_mod_kb(post_id)

        try:
            # Удаляем лоадер и старое сообщение с текстом
            await status_msg.delete()
            try:
                await message.bot.delete_message(chat_id=data['chat_id'], message_id=data['msg_id'])
            except:
                pass  # Если сообщение уже удалено или не найдено

            # Отправляем фото
            if len(header) <= 1024:
                sent_msg = await message.answer_photo(
                    photo=FSInputFile(photo_path), 
                    caption=header, 
                    reply_markup=kb, 
                    parse_mode="HTML"
                )
                # Обновляем базу с file_id
                post.media_type = "photo"
                if sent_msg.photo: 
                    post.file_id = sent_msg.photo[-1].file_id
            else:
                # Если подпись слишком длинная, отправляем фото и текст отдельно
                await message.answer_photo(photo=FSInputFile(photo_path))
                sent_msg = await message.answer(
                    text=header, 
                    reply_markup=kb, 
                    parse_mode="HTML", 
                    disable_web_page_preview=True
                )
                post.media_type = "text"  # Оставляем как текст, т.к. фото отдельно
            
            await session.commit()
            
            # Удаляем временный файл
            if os.path.exists(photo_path): 
                os.remove(photo_path)

        except Exception as e:
            print(f"Ошибка при выводе фото: {e}")
            await message.answer("❌ Фото создано, но возникла ошибка при его показе.")

# ==========================================
# 5. НОВОЕ ПЛАНИРОВАНИЕ (КАЛЕНДАРЬ + ЦИКЛЫ)
# ==========================================

@router.callback_query(F.data.startswith("plan_"))
async def cb_plan_start(call: CallbackQuery):
    """Нажатие 'Одобрить' -> Выбор типа публикации"""
    post_id = int(call.data.split("_")[1])
    await call.message.edit_reply_markup(reply_markup=get_schedule_kb(post_id))

@router.callback_query(F.data.startswith("sch_"))
async def cb_schedule_type(call: CallbackQuery, state: FSMContext):
    """Обработка выбора типа публикации"""
    parts = call.data.split("_") 
    post_id = int(parts[1])
    action = parts[2]
    
    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, post_id)
        if not post: 
            return await call.answer("❌ Пост не найден", show_alert=True)

        if action == "now":
            post.publish_at = datetime.now(timezone.utc)
            post.status = "planned"
            await session.commit()
            await call.message.edit_reply_markup(reply_markup=None)
            await call.message.answer(f"🚀 Пост #{post_id} отправлен в очередь на мгновенную публикацию!")

        elif action == "daily":
            tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
            post.publish_at = tomorrow
            post.recurrence = "daily"
            post.status = "planned"
            await session.commit()
            await call.message.edit_reply_markup(reply_markup=None)
            await call.message.answer(
                f"🔄 Пост #{post_id} будет публиковаться <b>каждый день</b> в {tomorrow.strftime('%H:%M')}, начиная с завтра.", 
                parse_mode="HTML"
            )

        elif action == "custom":
            await state.update_data(post_id=post_id)
            now = datetime.now()
            await call.message.edit_reply_markup(
                reply_markup=await SimpleCalendar(locale='ru').start_calendar(year=now.year, month=now.month)
            )

@router.callback_query(SimpleCalendarCallback.filter())
async def process_calendar(call: CallbackQuery, callback_data: SimpleCalendarCallback, state: FSMContext):
    selected, date = await SimpleCalendar(locale='ru').process_selection(call, callback_data)
    if selected:
        await state.update_data(selected_date=date)
        await state.set_state(States.schedule_custom)
        await call.message.answer(
            f"📅 Выбрана дата: <b>{date.strftime('%d.%m.%Y')}</b>\n\n"
            f"⌨️ Теперь напишите время (МСК) в формате <b>ЧЧ:ММ</b>\n"
            f"<i>Например: 14:30 или 09:15</i>",
            parse_mode="HTML"
        )

@router.message(States.schedule_custom)
async def process_custom_time(message: Message, state: FSMContext):
    try:
        data = await state.get_data()
        h, m = map(int, message.text.split(':'))
        final_dt = data['selected_date'].replace(hour=h, minute=m, tzinfo=timezone.utc)
        
        async with AsyncSessionLocal() as session:
            post = await session.get(ParsedPost, data['post_id'])
            if post:
                post.publish_at = final_dt
                post.status = "planned"
                await session.commit()
            
        await message.answer(
            f"✅ Пост запланирован на: <b>{final_dt.strftime('%d.%m.%Y %H:%M')}</b>", 
            parse_mode="HTML"
        )
        await state.clear()
    except:
        await message.answer("❌ Ошибка формата. Введите время как <b>14:30</b>", parse_mode="HTML")

# ==========================================
# 6. ПРОСМОТР ОЧЕРЕДИ
# ==========================================

@router.message(F.text == "📅 План публикаций")
async def btn_queue(message: Message):
    if not await check_access(message, 'mod'): 
        return
        
    async with AsyncSessionLocal() as session:
        posts = (await session.execute(
            select(ParsedPost)
            .where(ParsedPost.status == "planned")
            .order_by(ParsedPost.publish_at)
        )).scalars().all()
        
    if not posts:
        return await message.answer("📭 Очередь публикаций пуста.")
        
    txt = "📅 <b>ГРАФИК ПУБЛИКАЦИЙ:</b>\n\n"
    for p in posts:
        rec_icon = "🔄" if p.recurrence == "daily" else "▪️"
        time_str = p.publish_at.strftime('%d.%m %H:%M') if p.publish_at else "??:??"
        
        raw_text = p.rewritten_text or p.text or "Без текста"
        clean_text = re.sub(r'<[^>]+>', '', raw_text)
        safe_text = html.escape(clean_text)
        preview = safe_text[:35] + "..."
        
        txt += f"{rec_icon} <b>{time_str}</b> | ID:{p.id}\n└ {preview}\n👉 Снять: /unplan_{p.id}\n\n"
        
    await message.answer(txt, parse_mode="HTML")

@router.message(F.text.startswith("/unplan_"))
async def cmd_unplan(message: Message):
    try:
        pid = int(message.text.split("_")[1])
        async with AsyncSessionLocal() as session:
            post = await session.get(ParsedPost, pid)
            if post:
                post.status = "moderation" 
                post.publish_at = None
                post.recurrence = "none"
                await session.commit()
                await message.answer(f"✅ Пост #{pid} снят с публикации и возвращен в проверку.")
            else:
                await message.answer("❌ Пост не найден.")
    except:
        pass

# ==========================================
# 7. ДЕЙСТВИЯ С ПОСТАМИ
# ==========================================

@router.callback_query(F.data.startswith("later_"))
async def cb_later(call: CallbackQuery):
    post_id = int(call.data.split("_")[1])
    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, post_id)
        if post:
            post.status = "postponed"
            await session.commit()
    await call.message.delete()
    await call.answer("📦 Пост убран в архив. Нажмите «🗄 Архив отложенных», чтобы вернуть.", show_alert=True)

@router.callback_query(F.data.startswith("edit_"))
async def cb_edit(call: CallbackQuery, state: FSMContext):
    post_id = int(call.data.split("_")[1])
    await state.update_data(
        post_id=post_id, 
        msg_id=call.message.message_id, 
        chat_id=call.message.chat.id
    )
    await state.set_state(States.edit_text)
    await call.message.reply("✏️ <b>Отправьте новый текст</b> для этого поста ответным сообщением.", parse_mode="HTML")

@router.message(States.edit_text)
async def process_edit_text(message: Message, state: FSMContext):
    data = await state.get_data()
    new_text = message.text or message.caption or ""
    
    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, data['post_id'])
        if post:
            post.rewritten_text = new_text
            src = await session.get(Source, post.source_chat_id)
            group_name = src.group_name if src else "?"
            await session.commit()
            
            try:
                header = f"🔔 <b>Новый пост!</b> (Группа: {group_name})\n🔗 <a href='{post.original_url}'>Оригинал</a>\n\n{new_text}"
                kb = get_mod_kb(post.id)
                await message.bot.edit_message_text(
                    text=header,
                    chat_id=data['chat_id'],
                    message_id=data['msg_id'],
                    reply_markup=kb,
                    parse_mode="HTML",
                    disable_web_page_preview=True
                )
            except Exception:
                try:
                    await message.bot.edit_message_caption(
                        caption=header[:1024],
                        chat_id=data['chat_id'],
                        message_id=data['msg_id'],
                        reply_markup=kb,
                        parse_mode="HTML"
                    )
                except: 
                    pass

    await message.answer("✅ Текст обновлен! Можете одобрять.", parse_mode="HTML")
    await state.clear()

@router.callback_query(F.data.startswith("regen_"))
async def cb_regen(call: CallbackQuery):
    post_id = int(call.data.split("_")[1])
    await call.answer("🔄 Запустил перегенерацию!", show_alert=False)
    
    try:
        loading_text = "⏳ <i>Нейросеть переписывает текст...</i>"
        if call.message.caption is not None:
            await call.message.edit_caption(caption=loading_text, parse_mode="HTML")
        else:
            await call.message.edit_text(text=loading_text, parse_mode="HTML")
    except: 
        pass

    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, post_id)
        if not post: 
            return await call.message.delete()
        
        stgs = (await session.execute(select(Settings))).scalar_one_or_none()
        prompt = stgs.ai_prompt if stgs else "Сделай профессиональный рерайт."
        src = await session.get(Source, post.source_chat_id)
        group_name = src.group_name if src else "?"
        
        new_text = await rewrite_text(post.text, prompt=prompt)
        post.rewritten_text = new_text
        await session.commit()
        
        header = f"🔔 <b>Новый пост!</b> (Группа: {group_name})\n🔗 <a href='{post.original_url}'>Оригинал</a>\n\n{new_text}"
        kb = get_mod_kb(post.id)
        
    try:
        if call.message.caption is not None:
            await call.message.edit_caption(caption=header[:1024], reply_markup=kb, parse_mode="HTML")
        else:
            await call.message.edit_text(text=header, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
    except Exception as e:
        if "message is not modified" not in str(e).lower():
            print(f"Ошибка обновления: {e}")

@router.callback_query(F.data.startswith("del_"))
async def cb_del(call: CallbackQuery):
    post_id = int(call.data.split("_")[1])
    async with AsyncSessionLocal() as session:
        post = await session.get(ParsedPost, post_id)
        if post:
            post.status = "rejected"
            await session.commit()
    await call.message.delete()
    await call.answer("🗑 Пост удален!")

# ==========================================
# 8. НАСТРОЙКИ ИСТОЧНИКОВ И ПАРСЕРА
# ==========================================

@router.message(F.text == "📥 Откуда берем посты")
async def btn_sources(message: Message):
    if not await check_access(message, 'parse'): 
        return
        
    async with AsyncSessionLocal() as session:
        sources = (await session.execute(select(Source))).scalars().all()
    
    txt = "📋 <b>КАНАЛЫ-ДОНОРЫ:</b>\n\n"
    if not sources: 
        txt += "<i>Список пуст.</i>\n\n"
    else:
        for s in sources:
            status = "🟢" if s.is_active else "🔴"
            txt += f"{status} <b>{s.title or s.username}</b> (Группа: {s.group_name})\n"
    
    txt += "\n👇 <b>Добавить:</b> <code>/add_source @link ДД.ММ.ГГГГ</code>"
    await message.answer(txt, parse_mode="HTML")

@router.message(F.text == "🎯 Куда публикуем посты")
async def btn_targets(message: Message):
    if not await check_access(message, 'mod'): 
        return
        
    async with AsyncSessionLocal() as session:
        targets = (await session.execute(select(TargetChannel))).scalars().all()
    
    txt = "🎯 <b>КАНАЛЫ ПУБЛИКАЦИИ:</b>\n\n"
    if not targets: 
        txt += "<i>Список пуст.</i>\n\n"
    else:
        for t in targets:
            txt += f"📌 <b>{t.title or t.chat_id}</b> (Группа: {t.group_name})\n"
    
    txt += "\n👇 <b>Добавить:</b> <code>/add_target -100123...</code>"
    await message.answer(txt, parse_mode="HTML")

@router.message(F.text == "📊 Статистика")
async def btn_stats(message: Message):
    async with AsyncSessionLocal() as session:
        total = (await session.execute(select(func.count(ParsedPost.id)))).scalar()
        mods = (await session.execute(select(func.count(ParsedPost.id)).where(ParsedPost.status == "moderation"))).scalar()
        plans = (await session.execute(select(func.count(ParsedPost.id)).where(ParsedPost.status == "planned"))).scalar()
        pubs = (await session.execute(select(func.count(ParsedPost.id)).where(ParsedPost.status == "published"))).scalar()

    txt = (
        "📊 <b>СТАТИСТИКА:</b>\n"
        f"📥 Всего: <b>{total}</b>\n"
        f"⚖️ Модерация: <b>{mods}</b>\n"
        f"📅 В очереди: <b>{plans}</b>\n"
        f"✅ Опубликовано: <b>{pubs}</b>"
    )
    await message.answer(txt, parse_mode="HTML")

@router.message(F.text == "⚙️ Настройки ИИ и Парсера")
async def btn_settings(message: Message):
    if not await check_access(message, 'parse'): 
        return
        
    async with AsyncSessionLocal() as session:
        stgs = (await session.execute(select(Settings))).scalar_one_or_none()
        prompt = stgs.ai_prompt if stgs else "Не задан"
        
    await message.answer(
        f"⚙️ <b>Промпт ИИ:</b>\n<i>«{prompt}»</i>\n\n"
        f"👇 Изменить: <code>/set_prompt Текст</code>",
        parse_mode="HTML"
    )

@router.message(Command("set_prompt"))
async def cmd_set_prompt(message: Message):
    if not await check_access(message, 'parse'): 
        return
        
    new_prompt = message.text.replace("/set_prompt", "", 1).strip()
    if not new_prompt: 
        return await message.answer("❌ Введите текст промпта.")
    
    async with AsyncSessionLocal() as session:
        stgs = (await session.execute(select(Settings))).scalar_one_or_none()
        if not stgs:
            session.add(Settings(ai_prompt=new_prompt))
        else:
            stgs.ai_prompt = new_prompt
        await session.commit()
    await message.answer("✅ Промпт обновлен.")

@router.message(Command("add_source"))
async def cmd_add_source(message: Message):
    if not await check_access(message, 'parse'): 
        return
        
    args = message.text.split()
    if len(args) < 2: 
        return await message.answer("❌ Пример: /add_source @chan 01.01.2026")
    username = args[1].replace("https://t.me/", "").replace("@", "")
    
    start_date = None
    if len(args) >= 3:
        try:
            start_date = datetime.strptime(args[2], "%d.%m.%Y").replace(tzinfo=timezone.utc)
        except: 
            return await message.answer("❌ Ошибка даты.")

    msg = await message.answer("⏳ Подключаюсь...")
    try:
        chat = await userbot.get_chat(username)
        try: 
            await userbot.join_chat(username)
        except: 
            pass
        
        async with AsyncSessionLocal() as session:
            existing = (await session.execute(select(Source).where(Source.chat_id == chat.id))).scalar_one_or_none()
            if not existing:
                session.add(Source(
                    chat_id=chat.id, 
                    title=chat.title, 
                    username=username, 
                    target_start_date=start_date
                ))
                await session.commit()
        await msg.edit_text(f"✅ Канал {chat.title} добавлен.")
    except Exception as e:
        await msg.edit_text(f"❌ Ошибка: {e}")

@router.message(Command("add_target"))
async def cmd_add_target(message: Message):
    if not await check_access(message, 'mod'): 
        return
        
    try:
        tid = int(message.text.split()[1])
        async with AsyncSessionLocal() as session:
            session.add(TargetChannel(chat_id=tid, title=str(tid), post_mode="copy"))
            await session.commit()
        await message.answer(f"✅ Канал {tid} добавлен для публикации.")
    except:
        await message.answer("❌ Ошибка. Пример: /add_target -1001234567890")

@router.message(Command("setup_defaults"))
async def cmd_setup_defaults(message: Message):
    if not await check_access(message, 'parse'): 
        return

    msg = await message.answer("⏳ Добавляю каналы...")
    channels = [
        {"username": "naukauniver", "date": datetime(2026, 1, 13, tzinfo=timezone.utc)},
        {"username": "ru_education", "date": datetime(2026, 1, 13, tzinfo=timezone.utc)},
        {"username": "rujournals", "date": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"username": "trueresearch", "date": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"username": "innovation_and_education", "date": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"username": "edtexno", "date": datetime(2026, 1, 1, tzinfo=timezone.utc)},
        {"username": "minobrnaukiofficial", "date": datetime(2026, 1, 1, tzinfo=timezone.utc)}
    ]
    
    async with AsyncSessionLocal() as session:
        for ch in channels:
            try:
                try: 
                    await userbot.join_chat(ch["username"])
                except: 
                    pass
                chat = await userbot.get_chat(ch["username"])
                ex = (await session.execute(select(Source).where(Source.chat_id == chat.id))).scalar_one_or_none()
                if not ex:
                    session.add(Source(
                        chat_id=chat.id, 
                        title=chat.title, 
                        username=ch["username"], 
                        target_start_date=ch["date"]
                    ))
            except: 
                pass
        await session.commit()
    await msg.edit_text("✅ Базовые каналы добавлены.")

@router.message(Command("parse_history"))
async def cmd_parse_history(message: Message):
    if not await check_access(message, 'parse'): 
        return
        
    msg = await message.answer("⏳ Парсинг истории...")
    async with AsyncSessionLocal() as session:
        sources = (await session.execute(
            select(Source).where(Source.history_parsed == False)
        )).scalars().all()
        
        for src in sources:
            if not src.target_start_date: 
                continue
            try:
                async for m in userbot.get_chat_history(src.chat_id):
                    if m.date < src.target_start_date: 
                        break
                    if m.media_group_id:
                        if m.media_group_id not in album_cache:
                            album_cache[m.media_group_id] = []
                            asyncio.create_task(process_album(m.media_group_id, src.chat_id))
                        album_cache[m.media_group_id].append(m)
                    else:
                        await save_post(m, src.chat_id, session)
                src.history_parsed = True
                await session.commit()
            except: 
                pass
    await msg.edit_text("🎉 История загружена.")