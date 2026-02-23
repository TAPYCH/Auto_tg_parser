import asyncio
import sys
from pyrogram import Client, filters
from pyrogram.types import Message
from database import AsyncSessionLocal, ParsedPost, Source
from sqlalchemy import select
import config

# ==== ВАЖНО: создаем цикл событий для Windows при импорте ====
if sys.platform == 'win32':
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

# Создаем клиента (НЕ ЗАПУСКАЕМ!)
userbot = Client(
    "parser_session", 
    api_id=config.API_ID, 
    api_hash=config.API_HASH,
    # Добавим параметры для стабильности
    sleep_threshold=30,
    max_concurrent_transmissions=1
)
album_cache = {}

async def save_post(msg: Message, chat_id: int, session, is_album=False, file_ids=None):
    """Сохраняет пост в базу данных"""
    if not msg.text and not msg.caption and not msg.photo and not msg.video and not msg.document and not is_album:
        return False

    text = msg.text or msg.caption or ""
    m_type, f_id = None, None

    if is_album:
        m_type = "album"
        f_id = ",".join(file_ids) if file_ids else ""
    elif msg.photo:
        m_type, f_id = "photo", msg.photo.file_id
    elif msg.video:
        m_type, f_id = "video", msg.video.file_id
    elif msg.document:
        m_type, f_id = "document", msg.document.file_id

    # Формируем URL оригинала
    chat_id_str = str(chat_id).replace("-100", "")
    url = f"https://t.me/c/{chat_id_str}/{msg.id}"
    if msg.chat and msg.chat.username:
        url = f"https://t.me/{msg.chat.username}/{msg.id}"

    # Создаем пост
    post = ParsedPost(
        source_chat_id=chat_id,
        message_id=msg.id,
        media_group_id=msg.media_group_id,
        text=text,
        media_type=m_type,
        file_id=f_id,
        date=msg.date,
        original_url=url
    )
    session.add(post)
    return True

async def process_album(mg_id: str, chat_id: int):
    """Надежная склейка альбома"""
    await asyncio.sleep(4) # Даем чуть больше времени на дозагрузку всех частей
    if mg_id not in album_cache: return
    
    msgs = album_cache.pop(mg_id)
    
    # 1. Собираем текст: ищем самую длинную подпись среди всех сообщений альбома
    # (обычно текст в первой части, но бывает по-разному)
    captions = [m.caption for m in msgs if m.caption]
    main_text = max(captions, key=len) if captions else ""
    
    # 2. Собираем все ID файлов в одну строку через запятую
    f_ids = []
    for m in msgs:
        file_obj = m.photo or m.video or m.document
        if file_obj:
            f_ids.append(file_obj.file_id)
    
    if not f_ids: return

    async with AsyncSessionLocal() as session:
        # Используем первое сообщение как эталон для ID поста и даты
        main_msg = msgs[0]
        
        # Проверка на дубликат (чтобы не сохранять один альбом дважды)
        stmt = select(ParsedPost).where(ParsedPost.source_chat_id == chat_id, ParsedPost.message_id == main_msg.id)
        if (await session.execute(stmt)).scalar_one_or_none():
            return

        # Формируем URL
        chat_id_str = str(chat_id).replace("-100", "")
        url = f"https://t.me/c/{chat_id_str}/{main_msg.id}"
        if main_msg.chat.username:
            url = f"https://t.me/{main_msg.chat.username}/{main_msg.id}"

        session.add(ParsedPost(
            source_chat_id=chat_id,
            message_id=main_msg.id,
            media_group_id=mg_id,
            text=main_text,
            media_type="album",
            file_id=",".join(f_ids), # Склеиваем ID через запятую
            date=main_msg.date,
            original_url=url,
            status="pending"
        ))
        await session.commit()
        print(f"✅ Альбом из {len(f_ids)} файлов успешно спарсен.")

@userbot.on_message(filters.channel | filters.group)
async def real_time_handler(client: Client, message: Message):
    """Обрабатывает новые сообщения в реальном времени"""
    if message.service:
        return
    
    async with AsyncSessionLocal() as session:
        # Проверяем, отслеживается ли этот чат
        result = await session.execute(
            select(Source).where(
                Source.chat_id == message.chat.id, 
                Source.is_active == True
            )
        )
        src = result.scalar_one_or_none()
        
        if not src:
            return

        # Обработка альбома (медиагруппы)
        if message.media_group_id:
            mg_id = message.media_group_id
            if mg_id not in album_cache:
                album_cache[mg_id] = []
                # Запускаем обработку альбома
                asyncio.create_task(process_album(mg_id, message.chat.id))
            album_cache[mg_id].append(message)
            print(f"📸 Добавлено в альбом {mg_id}: {len(album_cache[mg_id])} файлов")
        else:
            # Обработка одиночного сообщения
            if await save_post(message, message.chat.id, session):
                await session.commit()
                # Определяем тип сообщения для лога
                if message.photo:
                    msg_type = "📷 фото"
                elif message.video:
                    msg_type = "🎥 видео"
                elif message.document:
                    msg_type = "📎 документ"
                elif message.text:
                    msg_type = "📝 текст"
                else:
                    msg_type = "📦 другое"
                print(f"✅ Сохранено {msg_type} из чата {message.chat.id}")