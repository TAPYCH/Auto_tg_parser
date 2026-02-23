import asyncio
from datetime import datetime, timedelta
import os
from sqlalchemy import select
from database import AsyncSessionLocal, ParsedPost, Source, TargetChannel, Settings
from ai_engine import rewrite_text
from bot_keyboards import get_mod_kb
import config
from aiogram.types import FSInputFile, InputMediaPhoto, InputMediaVideo

async def preparation_worker(bot, userbot):
    """Обработка новых постов: рерайт и отправка админу"""
    if not os.path.exists("downloads"): os.makedirs("downloads")
    
    while True:
        try:
            await asyncio.sleep(5)
            async with AsyncSessionLocal() as session:
                post = (await session.execute(
                    select(ParsedPost).where(ParsedPost.status == "pending").order_by(ParsedPost.id.asc()).limit(1)
                )).scalar_one_or_none()
                
                if not post: continue

                post.status = "moderation"
                await session.commit()

                stgs = (await session.execute(select(Settings))).scalar_one()
                if post.text and len(post.text.strip()) > 30 and post.media_type != "poll":
                    post.rewritten_text = await rewrite_text(post.text, prompt=stgs.ai_prompt)
                else:
                    post.rewritten_text = post.text
                
                await session.commit()

                src = await session.get(Source, post.source_chat_id)
                header = f"🔔 <b>Новый пост!</b> (Группа: {src.group_name if src else '?'})\n🔗 <a href='{post.original_url}'>Оригинал</a>\n\n{post.rewritten_text}"
                kb = get_mod_kb(post.id)
                
                for admin_id in config.ADMIN_IDS:
                    try:
                        # Добавили 'album' в проверку
                        if post.media_type in ["photo", "video", "album"]:
                            dl = None
                            try:
                                if post.media_type == "album":
                                    # У альбома много ID через запятую, берем ПЕРВЫЙ для превью
                                    first_file_id = post.file_id.split(",")[0]
                                    dl = await userbot.download_media(first_file_id, file_name=f"downloads/mod_{post.id}")
                                else:
                                    # Обычное фото/видео: пытаемся обновить ссылку через сообщение
                                    msg = await userbot.get_messages(post.source_chat_id, post.message_id)
                                    if msg and not msg.empty:
                                        dl = await msg.download(file_name=f"downloads/mod_{post.id}")
                            except: pass

                            if dl and os.path.exists(dl):
                                if len(header) <= 1024:
                                    await bot.send_photo(admin_id, FSInputFile(dl), caption=header, reply_markup=kb, parse_mode="HTML")
                                else:
                                    await bot.send_photo(admin_id, FSInputFile(dl))
                                    await bot.send_message(admin_id, header, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
                                if os.path.exists(dl): os.remove(dl)
                            else:
                                await bot.send_message(admin_id, f"⚠️ (Медиа недоступно)\n\n{header}", reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
                        else:
                            await bot.send_message(admin_id, header, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
                    except Exception as e:
                        print(f"Ошибка отправки админу {admin_id}: {e}")
        except Exception as e:
            print(f"Воркер подготовки: {e}")

async def publisher_worker(bot, userbot):
    """Публикация запланированных постов"""
    while True:
        try:
            await asyncio.sleep(20)
            now = datetime.now()
            async with AsyncSessionLocal() as session:
                posts = (await session.execute(
                    select(ParsedPost).where(ParsedPost.status == "planned", ParsedPost.publish_at <= now)
                )).scalars().all()

                for post in posts:
                    src = await session.get(Source, post.source_chat_id)
                    group = src.group_name if src else "default"
                    targets = (await session.execute(select(TargetChannel).where(TargetChannel.group_name == group))).scalars().all()
                    
                    for t in targets:
                        try:
                            if t.post_mode == "forward":
                                await userbot.forward_messages(t.chat_id, post.source_chat_id, post.message_id)
                            else:
                                # ЛОГИКА ДЛЯ АЛЬБОМОВ (Склеиваем все фото обратно)
                                if post.media_type == "album":
                                    media_group = []
                                    file_ids = post.file_id.split(",")
                                    paths = []
                                    for i, f_id in enumerate(file_ids):
                                        try:
                                            path = await userbot.download_media(f_id)
                                            paths.append(path)
                                            # Текст только к первому элементу альбома
                                            caption = post.rewritten_text if i == 0 else ""
                                            media_group.append(InputMediaPhoto(media=FSInputFile(path), caption=caption, parse_mode="HTML"))
                                        except: continue
                                    
                                    if media_group:
                                        await bot.send_media_group(t.chat_id, media=media_group)
                                    for p in paths: 
                                        if os.path.exists(p): os.remove(p)

                                elif post.media_type == "photo":
                                    try:
                                        msg = await userbot.get_messages(post.source_chat_id, post.message_id)
                                        p_path = await msg.download()
                                        if len(post.rewritten_text) <= 1024:
                                            await bot.send_photo(t.chat_id, FSInputFile(p_path), caption=post.rewritten_text, parse_mode="HTML")
                                        else:
                                            await bot.send_photo(t.chat_id, FSInputFile(p_path))
                                            await bot.send_message(t.chat_id, post.rewritten_text, parse_mode="HTML")
                                        if os.path.exists(p_path): os.remove(p_path)
                                    except:
                                        await bot.send_message(t.chat_id, post.rewritten_text, parse_mode="HTML")
                                else:
                                    await bot.send_message(t.chat_id, post.rewritten_text, parse_mode="HTML")
                        except Exception as e:
                            print(f"Ошибка постинга: {e}")
                    
                    if post.recurrence == "daily":
                        post.publish_at += timedelta(days=1)
                    else:
                        post.status = "published"
                await session.commit()
        except: pass