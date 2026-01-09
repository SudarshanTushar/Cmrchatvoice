from pyrogram.client import Client
from pyrogram import filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.handlers import MessageHandler
from config import OWNER_ID, SUDO_USERS

# Define the start handler function
async def start_handler(client: Client, message: Message) -> None:
    """Handle /start command"""
    
    # Check if it's a private message (DM)
    if message.chat.type.name == "PRIVATE":
        welcome_text = (
            "Hello! 👋 **Welcome to Pathsetu.**\n\n"
            "I am here to bridge the gap between your talent and the right opportunity. "
            "I am trained on government data to give you accurate, hallucination-free guidance.\n\n"
            "**You can ask me about:**\n"
            "✅ Career Paths after 10th & 12th\n"
            "✅ Entrance Exam Dates & Syllabus\n"
            "✅ Local College Admissions\n\n"
            "**Language is no barrier.** Feel free to talk to me in your mother tongue (Hindi/Marathi/Telugu).\n\n"
            "**Tell me about yourself to start:**\n"
            "Example: *'I am a 10th class student interested in coding. What should I do next?'*"
        )
        
        keyboard_buttons = [
            [
                InlineKeyboardButton("📋 Help & Commands", callback_data="help_commands"),
                InlineKeyboardButton("👑 Owner Info", callback_data="owner_info")
            ],
            [
                InlineKeyboardButton("📚 Available Quiz Sets", callback_data="show_sets"),
                InlineKeyboardButton("ℹ️ How to Use", callback_data="how_to_use")
            ],
            [InlineKeyboardButton("🔗 Add to Group", callback_data="add_to_group")]
        ]
        
        keyboard = InlineKeyboardMarkup(keyboard_buttons)
        await message.reply(welcome_text, reply_markup=keyboard)
        
    else:
        # Group message logic
        welcome_text = (
            "🎯 **Welcome to Collective Quiz Bot!**\n\n"
            "**Available Commands:**\n"
            "🔹 `/quiz set_name` - Start collective group quiz (Admin only)\n"
            "🔹 `/endquiz` - End active group quiz (Admin only)\n"
            "🔹 `/sets` - List available quiz sets\n"
            "🔹 `/cancel` - Cancel active quiz or creation\n\n"
        )
        
        # Check permissions using config variables
        if message.from_user.id in SUDO_USERS or message.from_user.id == OWNER_ID:
            welcome_text += (
                "**Admin Commands:**\n"
                "🔸 `/new set_name` - Create new question set\n"
                "🔸 `/save` - Save uploaded questions\n"
                "🔸 `/list` - List all question sets\n"
            )

        welcome_text += "\nHave fun quizzing! 🚀"
        await message.reply(welcome_text)

# --- REGISTRATION FUNCTION ---
def register_handlers(app: Client) -> None:
    """Register all handlers with the application"""
    
    # Register the start command handler
    app.add_handler(
        MessageHandler(  # <--- Use MessageHandler directly, NOT pyrogram.handlers.MessageHandler
            start_handler,
            filters.command("start")
        )
    )
    
    # You can add more handlers here later, e.g.:
    # app.add_handler(MessageHandler(help_handler, filters.command("help")))
