import logging
import google.generativeai as genai
from pyrogram import Client, filters, enums
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.handlers import MessageHandler
from config import GEMINI_API_KEY
from db import get_history, add_history, clear_history  # <--- IMPORT DB FUNCTIONS

# --- AI CONFIGURATION ---
genai.configure(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """You are an AI Pathway Engine built to help students turn their education into real skills.
RULES:
1. Talk to students in their preferred language (Hindi/Marathi/Telugu/English).
2. Give realistic, data-backed career roadmaps.
3. Be a mentor, not a robot.
4. Keep answers structured and actionable."""

model = genai.GenerativeModel(
    model_name='gemini-2.5-flash-lite',
    system_instruction=SYSTEM_PROMPT
)

# --- HANDLERS ---

async def start_handler(client: Client, message: Message):
    """The Start Message - Clears old DB history"""
    chat_id = message.chat.id
    
    # Clear Database History for a fresh start
    await clear_history(chat_id)

    welcome_text = (
        "**Namaste! 🙏 I am your AI Pathway Engine.**\n\n"
        "I remember our conversations! I am here to help you plan your career.\n"
        "**🚀 How can I help you today?**\n"
        "1️⃣ *'I am confused after 12th. What should I do?'*\n"
        "2️⃣ *'Explain Data Science roadmaps in simple Hindi.'*\n"
    )
    
    buttons = InlineKeyboardMarkup([
        [InlineKeyboardButton("🗺️ Career Roadmaps", callback_data="roadmaps")],
        [InlineKeyboardButton("🎓 Scholarship Info", callback_data="scholarships")]
    ])
    
    await message.reply(welcome_text, reply_markup=buttons, parse_mode=enums.ParseMode.MARKDOWN)


async def chat_handler(client: Client, message: Message):
    """Permanent Memory Chat Logic"""
    chat_id = message.chat.id

    try:
        await client.send_chat_action(chat_id, enums.ChatAction.TYPING)
        
        # 1. LOAD HISTORY FROM MONGODB
        # We fetch the past conversation so Gemini knows context
        past_history = await get_history(chat_id)
        
        # 2. START CHAT WITH HISTORY
        chat_session = model.start_chat(history=past_history)
        
        # 3. GENERATE ANSWER
        user_input = message.text
        response = await chat_session.send_message_async(user_input)
        
        # 4. SAVE TO MONGODB
        # We save both the user's question and the AI's answer
        await add_history(chat_id, user_input, response.text)
        
        # 5. REPLY TO USER
        await message.reply(response.text, parse_mode=enums.ParseMode.MARKDOWN)
        
    except Exception as e:
        logging.error(f"Error: {e}")
        await message.reply(
            "⚠️ **Network Issue:** I couldn't access my memory database. Please try again in a moment.",
            parse_mode=enums.ParseMode.MARKDOWN
        )

def register_handlers(app: Client):
    app.add_handler(MessageHandler(start_handler, filters.command("start")))
    app.add_handler(MessageHandler(chat_handler, filters.text & ~filters.command("start")))
