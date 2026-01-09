from pyrogram.client import Client
from pyrogram import filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from config import OWNER_ID, SUDO_USERS

@app.on_message(filters.command("start"))
async def start_handler(client: Client, message: Message) -> None:
    """Handle /start command"""
    
    # Check if it's a private message (DM)
    if message.chat.type.name == "PRIVATE":
        # Attractive DM start message with buttons for "Pathsetu"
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
        
        # Create inline keyboard with buttons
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
        # Original group message for "Quiz Bot"
        welcome_text = (
            "🎯 **Welcome to Collective Quiz Bot!**\n\n"
            "**Available Commands:**\n"
            "🔹 `/quiz set_name` - Start collective group quiz (Admin only)\n"
            "🔹 `/endquiz` - End active group quiz (Admin only)\n"
            "🔹 `/time seconds` - Set question delay (Admin only)\n"
            "🔹 `/sets` - List available quiz sets\n"
            "🔹 `/cancel` - Cancel active quiz or creation\n\n"
            "⚡ **Note:** Quiz commands require group admin permissions\n\n"
        )
        
        # Check if user is an Admin (Sudo or Owner)
        # Replaced 'is_sudo()' with direct check using your imported config variables
        if message.from_user.id in SUDO_USERS or message.from_user.id == OWNER_ID:
            welcome_text += (
                "**Admin Commands:**\n"
                "🔸 `/new set_name` - Create new question set (main group only)\n"
                "🔸 `/save` - Save uploaded questions\n"
                "🔸 `/list` - List all question sets (admin)\n"
                "🔸 `/download <set_name>` - Download question set as file\n"
                "🔸 `/delete <set_name>` - Delete question set\n"
                "🔸 `/qdelete` or `/qdlt` - Delete specific question from set\n"
                "🔸 `/update` - Update specific question in set\n\n"
            )
            
            welcome_text += (
                "**Question Formats for Admins:**\n"
                "**Format 1:** `Q) Your question? A. Option1 B. Option2 C. Option3 D. Option4 Answer: A. Option1 text`\n"
                "**Format 2:** `Q: Your question? || A) Option1 || B) Option2 || C) Option3 || D) Option4 || Answer: A`\n\n"
            )

        welcome_text += (
            "**Answer Methods for Users:**\n"
            "• 📊 **Quiz Polls** - Answer using Telegram's official quiz polls\n"
            "• ✅ **Auto-Feedback** - Instant correct/wrong indicators\n"
            "• 📈 **Live Results** - See poll statistics in real-time\n\n"
            "Have fun quizzing! 🚀"
        )
        
        await message.reply(welcome_text)
