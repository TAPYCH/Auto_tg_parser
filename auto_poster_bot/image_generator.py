import aiohttp, os, time, urllib.parse, random, socket
from openai import AsyncOpenAI
import config

POLLINATIONS_KEY = "sk_TJMIW3LcIkDXGvMs5AaOvX0pGHZBWAft"
client = None
if config.AI_API_KEY and config.AI_BASE_URL:
    try: client = AsyncOpenAI(api_key=config.AI_API_KEY, base_url=config.AI_BASE_URL)
    except: pass

async def create_image_prompt(user_request: str) -> str:
    """Превращает идею в профессиональный промпт для Flux"""
    if not user_request or not client: return "High-end technology digital art"
    try:
        # Короткая инструкция для ИИ
        instr = (
            "Role: Pro Visual Artist. Task: Convert user idea into English prompt for Flux AI. "
            "Style: Professional 3D Editorial Art, Octane Render, 8k, sharp focus. No text, no letters. "
            "Output: One English sentence only."
        )
        response = await client.chat.completions.create(
            model=config.AI_MODEL_NAME,
            messages=[{"role": "system", "content": instr}, {"role": "user", "content": f"Idea: {user_request}"}],
            temperature=0.5
        )
        return response.choices[0].message.content.strip()
    except: return user_request

async def generate_image(user_request: str) -> str:
    """Генерирует картинку через официальный шлюз Pollinations"""
    detailed_prompt = await create_image_prompt(user_request)
    # Финальная чистка промпта
    final_p = detailed_prompt.replace('"', '').replace("'", "").replace("\n", " ")
    print(f"🎨 Генерирую арт: {final_p[:100]}...")

    if not os.path.exists("downloads"): os.makedirs("downloads")
    file_path = f"downloads/img_{int(time.time())}.jpg"
    
    encoded = urllib.parse.quote(final_p)
    seed = random.randint(1, 1000000)
    # Официальный шлюз по твоей документации
    url = f"https://gen.pollinations.ai/image/{encoded}?model=flux&seed={seed}&width=1024&height=1024&nologo=true&enhance=true"
    
    headers = {"Authorization": f"Bearer {POLLINATIONS_KEY}", "User-Agent": "Pollinations-Client/3.0"}
    conn = aiohttp.TCPConnector(family=socket.AF_INET) # Фикс DNS
    
    async with aiohttp.ClientSession(connector=conn, headers=headers) as session:
        try:
            async with session.get(url, timeout=120) as resp:
                if resp.status == 200:
                    content = await resp.read()
                    if not content.startswith(b'<!DOCTYPE') and len(content) > 30000:
                        with open(file_path, "wb") as f: f.write(content)
                        return file_path
        except Exception as e:
            print(f"Ошибка генератора: {e}")
    return None