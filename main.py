import os
import re
import base64
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from groq import Groq
from openai import OpenAI
from google import genai
from duckduckgo_search import DDGS
import asyncio
import json

# Load environment variables
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", 0))
ZAI_API_KEY = os.getenv("ZAI_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")

# 1. Initialize DeepSeek
if DEEPSEEK_API_KEY:
    deepseek_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url="https://api.deepseek.com")
else:
    deepseek_client = None
    print("WARNING: DEEPSEEK_API_KEY is not set.")

# 2. Initialize Gemini
if GEMINI_API_KEY:
    gemini_client = genai.Client(api_key=GEMINI_API_KEY)
else:
    gemini_client = None
    print("WARNING: GEMINI_API_KEY is not set.")

# 3. Initialize Z.AI
if ZAI_API_KEY:
    zai_client = OpenAI(api_key=ZAI_API_KEY, base_url="https://api.z.ai/v1")
    ZAI_MODEL = "gpt-4o"
else:
    zai_client = None
    print("WARNING: ZAI_API_KEY is not set.")

# 4. Initialize Groq
if GROQ_API_KEY:
    groq_client = Groq(api_key=GROQ_API_KEY)
else:
    groq_client = None
    print("WARNING: GROQ_API_KEY is not set.")

AUTH_FILE = "authorized_users.json"
SECRET_CODE = "Mirjalol O`rolov"

def load_auth_users():
    if os.path.exists(AUTH_FILE):
        try:
            with open(AUTH_FILE, "r") as f:
                return set(json.load(f))
        except:
            pass
    return set()

def save_auth_user(uid):
    users = load_auth_users()
    users.add(uid)
    with open(AUTH_FILE, "w") as f:
        json.dump(list(users), f)

async def check_auth(update: Update) -> bool:
    """Checks if the user is authorized. Handles authentication challenge."""
    user = update.effective_user
    if not user:
        return False
        
    uid = user.id
    if ADMIN_USER_ID and uid == ADMIN_USER_ID:
        return True
        
    users = load_auth_users()
    if uid in users:
        return True
        
    text = update.message.text
    if text and text.strip() == SECRET_CODE:
        save_auth_user(uid)
        await update.message.reply_text("✅ Parol to'g'ri tasdiqlandi! Xush kelibsiz. Endi AI yordamchisidan to'liq foydalanishingiz mumkin.")
        return False 
        
    await update.message.reply_text("⛔️ Kechirasiz, botdan foydalanish ruxsatnoma talab qiladi. Iltimos, maxfiy kodni (parolni) kiriting:")
    return False

def call_llm(system_prompt: str, user_content: str) -> str:
    """Robust 4-tier fallback generator: DeepSeek > Gemini > Z.AI > Groq"""
    # 1. DeepSeek
    if deepseek_client:
        try:
            resp = deepseek_client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model="deepseek-chat"
            )
            return resp.choices[0].message.content
        except Exception as e:
            print(f"DeepSeek failed: {e}")
            
    # 2. Gemini
    if gemini_client:
        try:
            full_prompt = f"System Instruction: {system_prompt}\n\nUser Input: {user_content}"
            resp = gemini_client.models.generate_content(
                model='gemini-2.5-flash',
                contents=full_prompt
            )
            return resp.text
        except Exception as e:
            print(f"Gemini failed: {e}")

    # 3. Z.AI
    if zai_client:
        try:
            resp = zai_client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content}
                ],
                model=ZAI_MODEL
            )
            return resp.choices[0].message.content
        except Exception as e:
            print(f"ZAI failed: {e}")

    # 4. Groq
    if groq_client:
        resp = groq_client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content}
            ],
            model="llama-3.1-8b-instant",
            max_tokens=2048
        )
        return resp.choices[0].message.content
        
    return "Xato: Hech qanday AI provayder ishlamayapti."

def verify_response(draft_reply: str, original_prompt: str) -> str:
    """Passes the draft reply to the LLM to double check for accuracy and hallucinations."""
    checker_prompt = (
        "You are an AI supervisor. Your job is to review the following draft response to the user's prompt. "
        "Ensure it is highly accurate, extremely concise, and STRICTLY in the Uzbek language. "
        "If it is fully correct and strictly in Uzbek, output it exactly as is. "
        "If it contains errors, hallucinations, or words in other languages, output the corrected Uzbek version. "
        "Do NOT add any extra text like 'Here is the corrected version' – ONLY output the final response in UZBEK."
    )
    user_content = f"User Prompt: {original_prompt}\n\nDraft Response: {draft_reply}"

    try:
        ver_reply = call_llm(checker_prompt, user_content)
        if ver_reply and not ver_reply.startswith("Xato:"):
            return ver_reply.strip()
        return draft_reply
    except Exception as e:
        print(f"Verification failed: {e}")
        return draft_reply

def scrape_url(url):
    """Scrapes the text content from a given URL."""
    try:
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        text = ' '.join(soup.stripped_strings)
        return text[:5000]
    except Exception as e:
        return f"Saytdan ma'lumot olishda xatolik: {e}"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a message when the command /start is issued."""
    if not await check_auth(update):
        return
        
    user = update.effective_user
    await update.message.reply_text(f"Salom, {user.first_name}! Men sizning murakkab AI yordamchingizman.\n(DeepSeek + Gemini + Z.AI + Groq)!\nMenga xabar, link, rasm yoki ovoz yuboring.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_auth(update):
        return

    user_text = update.message.text
    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
        
        urls = re.findall(r'(https?://[^\s]+)', user_text)
        system_prompt = (
            "You are a helpful and intelligent assistant. "
            "IMPORTANT INSTRUCTIONS: Provide highly accurate, extremely clear, and concise answers. "
            "You MUST strictly answer ONLY in the Uzbek language. Under no circumstances should you reply in English, Russian, or any other language, even if the user asks in another language. "
            "Do not hallucinate or invent facts. Speak in proper, natural Uzbek. Go straight to the point without any filler words."
        )
        
        if urls:
            url = urls[0]
            scraped_text = scrape_url(url)
            system_prompt = (
                f"{system_prompt}\n\nThe user shared the link ({url}). "
                f"Here is its content:\n\n{scraped_text}\n\n"
                "Extract and summarize the relevant info accurately and concisely."
            )
            
        reply = call_llm(system_prompt, user_text)
        
        print("Verifying response...")
        verified_reply = verify_response(reply, user_text)
        await update.message.reply_text(verified_reply)
        
    except Exception as e:
        print(f"Error handling message: {e}")
        await update.message.reply_text("Kechirasiz, xatolik yuz berdi. Iltimos, keyinroq qayta urinib ko'ring.")

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_auth(update):
        return

    if not groq_client:
        await update.message.reply_text("Kechirasiz, Groq ulanmagan (Rasm xizmati).")
        return

    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
        
        photo_file = await update.message.photo[-1].get_file()
        photo_bytes = await photo_file.download_as_bytearray()
        base64_image = base64.b64encode(photo_bytes).decode('utf-8')
        
        prompt_text = update.message.caption or "Ushbu rasmda nimalar borligini tushuntirib bering."
        system_prompt = "You MUST strictly answer ONLY in the Uzbek language."

        chat_completion = groq_client.chat.completions.create(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"{system_prompt} {prompt_text}"},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}},
                    ],
                }
            ],
            model="llama-3.2-11b-vision-preview",
            max_tokens=2048,
        )
        reply = chat_completion.choices[0].message.content
        await update.message.reply_text(reply)
        
    except Exception as e:
        print(f"Error calling Vision API: {e}")
        await update.message.reply_text("Rasm tahlilida xatolik yuz berdi.")

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_auth(update):
        return

    if not groq_client:
        await update.message.reply_text("Kechirasiz, Groq ovoz yozish kaliti sozlanmagan.")
        return

    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
        
        voice_file = await update.message.voice.get_file()
        voice_bytes = await voice_file.download_as_bytearray()
        
        transcription = groq_client.audio.transcriptions.create(
            file=("voice_msg.ogg", bytes(voice_bytes)),
            model="whisper-large-v3-turbo",
            response_format="text",
        )
        
        transcribed_text = str(transcription).strip()
        if not transcribed_text:
            await update.message.reply_text("Ovozni ajratib ololmadim.")
            return
            
        system_prompt = (
            "You are a helpful and intelligent assistant. "
            "IMPORTANT INSTRUCTIONS: Provide highly accurate, extremely clear, and concise answers. "
            "You MUST strictly answer ONLY in the Uzbek language. Under no circumstances should you reply in English, Russian, or any other language. "
            "Do not hallucinate or invent facts. Speak in proper Uzbek. Go straight to the point without any filler words."
        )
        
        reply = call_llm(system_prompt, transcribed_text)
        print("Verifying audio response...")
        verified_reply = verify_response(reply, transcribed_text)
        await update.message.reply_text(verified_reply)
        
    except Exception as e:
        print(f"Error handling voice message: {e}")
        await update.message.reply_text("Ovozni tahlil qilishda xatolik yuz berdi.")

async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_auth(update):
        return

    query = ' '.join(context.args)
    if not query:
        await update.message.reply_text("Iltimos, izlash uchun so'z yozing.\nMasalan: /search Toshkent yangiliklari")
        return

    try:
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action='typing')
        results = DDGS().text(query, max_results=3)
        if not results:
            await update.message.reply_text("Internetdan hech narsa topilmadi.")
            return
            
        context_text = "\n".join([f"- {r.get('title', '')}: {r.get('body', '')}" for r in results])
        system_prompt = (
            "You are a helpful and intelligent assistant. "
            "Use the provided web search results to accurately and directly answer the user's query. "
            "IMPORTANT INSTRUCTIONS: Evaluate context deeply. Provide highly accurate, extremely clear, and concise answers. "
            "You MUST strictly answer ONLY in the Uzbek language. Translate the facts to Uzbek accurately."
        )
        
        reply = call_llm(system_prompt, f"Query: {query}\n\nSearch Results:\n{context_text}")
        print("Verifying search response...")
        verified_reply = verify_response(reply, query)
        await update.message.reply_text(verified_reply)
        
    except Exception as e:
        print(f"Error calling search: {e}")
        await update.message.reply_text("Qidiruv tizimida xatolik yuz berdi.")

async def send_tech_news(context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_USER_ID:
        return
    try:
        print("Fetching tech news for scheduler...")
        results = DDGS().text("latest groundbreaking AI and technology news today", max_results=4)
        if not results:
            return
            
        context_text = "\n".join([f"- {r.get('title', '')}: {r.get('body', '')}" for r in results])
        system_prompt = (
            "You are a tech news reporter. Summarize the following latest global technology news into an engaging, "
            "short, and modern digest. You MUST output STRICTLY and ONLY in the Uzbek language. Use emojis. "
            "Do NOT output any English words. Translate all concepts naturally into Uzbek."
        )
        
        reply = call_llm(system_prompt, f"News context:\n{context_text}")
        final_message = f"📰 **Bugungi Texnologiya va AI Yangiliklari:**\n\n{reply}"
        await context.bot.send_message(chat_id=ADMIN_USER_ID, text=final_message, parse_mode='Markdown')
        
    except Exception as e:
        print(f"Error in send_tech_news job: {e}")

if __name__ == '__main__':
    if not TELEGRAM_TOKEN:
        print("ERROR: TELEGRAM_TOKEN is not set.")
        exit(1)
        
    print("Bot is starting...")
    application = ApplicationBuilder().token(TELEGRAM_TOKEN).connect_timeout(30).read_timeout(30).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("search", handle_search))
    application.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
    application.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    application.add_handler(MessageHandler(filters.VOICE, handle_voice))
    
    job_queue = application.job_queue
    job_queue.run_repeating(send_tech_news, interval=43200, first=10)
    
    print("Bot is polling...")
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    application.run_polling()
