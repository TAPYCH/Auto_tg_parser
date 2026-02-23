from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import ReplyKeyboardBuilder

async def get_menu(user_id: int, role: str):
    """
    Строит меню в зависимости от роли.
    role: 'admin' (супер), 'all', 'editor', 'parser', 'moderator'
    """
    builder = ReplyKeyboardBuilder()
    
    # Права на ПАРСИНГ (Parser, Editor, All, Admin)
    can_parse = role in ['admin', 'all', 'editor', 'parser']
    # Права на МОДЕРАЦИЮ (Moderator, Editor, All, Admin)
    can_mod = role in ['admin', 'all', 'editor', 'moderator']
    
    # 1. Блок Парсера
    if can_parse:
        builder.row(KeyboardButton(text="📥 Откуда берем посты"), KeyboardButton(text="⚙️ Настройки ИИ и Парсера"))

    # 2. Блок Модератора
    if can_mod:
        builder.row(KeyboardButton(text="📅 План публикаций"), KeyboardButton(text="🎯 Куда публикуем посты"))
        builder.row(KeyboardButton(text="🗄 Архив отложенных"))

    # 3. Общее (Статистика доступна всем сотрудникам)
    builder.row(KeyboardButton(text="📊 Статистика"), KeyboardButton(text="📖 Подробная инструкция"))
    
    # 4. Супер-админское
    if role == 'admin':
        builder.row(KeyboardButton(text="👥 Управление доступом"))
        
    return builder.as_markup(resize_keyboard=True)

def get_mod_kb(post_id: int):
    """Клавиатура управления постом (добавил кнопку Фото)"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Одобрить и запланировать", callback_data=f"plan_{post_id}"),
         InlineKeyboardButton(text="🎨 Фото", callback_data=f"genimg_{post_id}")], # <--- ВОТ ОНА
        [InlineKeyboardButton(text="🔄 Перегенерировать текст", callback_data=f"regen_{post_id}")],
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"edit_{post_id}"), 
         InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_{post_id}")],
        [InlineKeyboardButton(text="⏱ Отложить", callback_data=f"later_{post_id}")]
    ])

def get_schedule_kb(post_id: int):
    """Клавиатура выбора времени"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Прямо сейчас", callback_data=f"sch_{post_id}_now")],
        [InlineKeyboardButton(text="📅 Выбрать дату", callback_data=f"sch_{post_id}_custom")],
        [InlineKeyboardButton(text="🔄 Каждый день", callback_data=f"sch_{post_id}_daily")]
    ])