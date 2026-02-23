from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, BigInteger, Text, UniqueConstraint
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import select

Base = declarative_base()

class Admin(Base):
    __tablename__ = 'admins'
    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    name = Column(String, nullable=True)
    role = Column(String, nullable=False, default="moderator") # roles: all, parser, moderator

class TargetChannel(Base):
    __tablename__ = 'target_channels'
    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(BigInteger, unique=True, nullable=False)
    title = Column(String, nullable=True)
    group_name = Column(String, default="default") 
    post_mode = Column(String, default="copy") 

class Source(Base):
    __tablename__ = 'sources'
    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(BigInteger, unique=True, nullable=False)
    title = Column(String, nullable=True)
    username = Column(String, nullable=True)
    group_name = Column(String, default="default") 
    is_active = Column(Boolean, default=True)
    history_parsed = Column(Boolean, default=False)
    target_start_date = Column(DateTime, nullable=True)

class Settings(Base):
    __tablename__ = 'settings'
    id = Column(Integer, primary_key=True, autoincrement=True)
    ai_prompt = Column(Text, default="Сделай профессиональный рерайт текста.")
    default_hashtags = Column(Text, default="")

class GroupPrompt(Base):
    __tablename__ = 'group_prompts'
    id = Column(Integer, primary_key=True, autoincrement=True)
    group_name = Column(String, unique=True, nullable=False, default="default")
    prompt_text = Column(Text, default="Сделай профессиональный рерайт текста.")

class ParsedPost(Base):
    __tablename__ = 'parsed_posts'
    id = Column(Integer, primary_key=True, autoincrement=True)
    source_chat_id = Column(BigInteger, nullable=False)
    message_id = Column(Integer, nullable=False)
    media_group_id = Column(String, nullable=True)
    text = Column(Text, nullable=True)
    rewritten_text = Column(Text, nullable=True)
    media_type = Column(String, nullable=True) 
    file_id = Column(Text, nullable=True)      
    date = Column(DateTime, nullable=False)
    original_url = Column(String, nullable=True) 
    views = Column(Integer, nullable=True)
    status = Column(String, default="pending") # pending -> moderation -> planned -> published
    publish_at = Column(DateTime, nullable=True)
    recurrence = Column(String, default="none") 
    __table_args__ = (UniqueConstraint('source_chat_id', 'message_id', name='_source_msg_uc'),)

DATABASE_URL = "sqlite+aiosqlite:///bot_database.db"
engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as session:
        if not (await session.execute(select(Settings))).scalar_one_or_none():
            session.add(Settings())
            await session.commit()