import re
import logging
from openai import AsyncOpenAI
import config

logger = logging.getLogger("AI_Engine")
client = None
if config.AI_API_KEY and config.AI_BASE_URL:
    try:
        client = AsyncOpenAI(api_key=config.AI_API_KEY, base_url=config.AI_BASE_URL)
    except Exception as e:
        logger.error(f"Ошибка инициализации ИИ: {e}")

async def rewrite_text(text: str, prompt: str = "", hashtags: str = "") -> str:
    if not text or not client: return text
    try:
        # Короткая системная инструкция экономит деньги на каждом запросе
        sys_instr = (
            f"{prompt}\n\n"
            "RULES: Use ONLY <b></b> and <i></i> tags. NO Markdown. "
            "Output ONLY the rewritten text. Max 900 chars."
        )
        if hashtags: sys_instr += f"\nAdd hashtags at the end: {hashtags}"

        response = await client.chat.completions.create(
            model=config.AI_MODEL_NAME, 
            messages=[{"role": "system", "content": sys_instr}, {"role": "user", "content": text}],
            temperature=0.5
        )
        res = response.choices[0].message.content.strip()
        
        # 1. Защита от Markdown (звездочки в теги)
        res = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', res)
        # 2. Защита от поломки HTML (экранируем скобки, если это не наши теги)
        res = re.sub(r'<(?!/?(b|i|u|s)>)', '&lt;', res)
        
        return res
    except Exception as e:
        logger.error(f"AI Error: {e}")
        return text