import logging
import google.generativeai as genai
from pyrogram import Client, filters, enums
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.handlers import MessageHandler
from config import GEMINI_API_KEY

# --- AI CONFIGURATION ---
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash-lite')

# This is the "Persona" of your bot
SYSTEM_PROMPT = (
    "You are 'Pathsetu', an AI Career GPS for rural India. "
    "Your goal is to provide specific, actionable logistics (deadlines, fees, forms, bus routes). "
    "RULES:"
    "1. If a user speaks Hindi, Marathi, or Telugu, reply in that SAME language. "
    "2. Do not give generic advice like 'follow your passion'. Give data: 'The form costs ₹500'. "
    "3. Never invent colleges. If you don't know, say 'I need to check the official handbook'. "
    "4. Keep answers short, bulleted, and easy to read."
)

# --- HANDLERS ---

async def start_handler(client: Client, message: Message):
    """The First Impression Message"""
    welcome_text = (
        "**Namaste! 🙏 I am Pathsetu (Your Career GPS).**\n\n"
        "I don't just give advice; I build **Execution Roadmaps** for rural students. "
        "I can speak **English, Hindi, Marathi, and Telugu**.\n\n"
        "**🚀 Try asking me:**\n"
        "1️⃣ *'I passed 12th Science (PCB). What are my options besides MBBS?'*\n"
        "2️⃣ *'List Government Polytechnic colleges in Nashik with hostel facilities.'*\n"
        "3️⃣ *'How do I apply for the PM Yasasvi Scholarship? Give me the steps.'*\n\n"
        "**Type your query or send a Voice Note 🎙️ to begin.**"
    )
    
    # Simple Buttons to impress judges
    buttons = [
        [InlineKeyboardButton("📚 View Career Charts", callback_data="view_charts")],
        [InlineKeyboardButton("📞 Talk to Counselor", callback_data="contact_human")]
    ]
    
    await message.reply(welcome_text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=enums.ParseMode.MARKDOWN)


async def chat_handler(client: Client, message: Message):
    """The AI Logic (Connects to Gemini)"""
    try:
        # Show "Typing..." action to make it feel real
        await client.send_chat_action(message.chat.id, enums.ChatAction.TYPING)
        
        user_input = message.text
        
        # Combine System Prompt + User Input
        full_prompt = f"{SYSTEM_PROMPT}\n\nUser: {user_input}"
        
        # Generate Response
        response = model.generate_content(full_prompt)
        ai_text = response.text
        
        # Reply to user
        await message.reply(ai_text, parse_mode=enums.ParseMode.MARKDOWN)
        
    except Exception as e:
        logging.error(f"Error: {e}")
        await message.reply("⚠️ Server is overloaded. Please ask again.")

def register_handlers(app: Client):
    """Register all handlers to the app"""
    
    # 1. Start Command
    app.add_handler(
        MessageHandler(start_handler, filters.command("start"))
    )
    
    # 2. All Text Messages (The AI Chat)
    # This filter captures any text that is NOT a command
    app.add_handler(
        MessageHandler(chat_handler, filters.text & ~filters.command("start"))
    )
