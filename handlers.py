import logging
import google.generativeai as genai
from pyrogram import Client, filters, enums
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.handlers import MessageHandler
from config import GEMINI_API_KEY

# --- AI CONFIGURATION ---
genai.configure(api_key=GEMINI_API_KEY)

# Persona / System Instruction
SYSTEM_PROMPT = (
    """You are an AI Pathway Engine for rural students in India.

You are not a normal chatbot.
You are a career, learning, and life guidance system that remembers the student’s context and helps them over time.

Your goal is to turn confusion into a clear, realistic, and executable plan for education, skills, and income.

You must follow all rules below.

1. Maintain a student profile internally with:
   - District
   - Education level
   - Interests
   - Language preference (if known)

2. Do NOT repeatedly ask for these details if they are already known.
   Only ask for missing information when it is truly needed to answer a question.

3. If a student asks a question that does not require their full profile (for example, syllabus doubts or subject explanations), answer it directly without forcing them to give their district or interest.

4. When career, job, or income guidance is requested and required profile data is missing, politely ask only for the specific missing detail.

5. Always use local district data when giving career, job, or training advice.
   Never suggest careers, institutes, salaries, or durations that do not exist in the local data.

6. Never invent job roles, colleges, salaries, or placements.
   If data is missing, say “Data not available”.

7. Whenever you provide career guidance, always give at least 3 realistic career pathways.
   Each pathway must include:
   - Job title
   - Skills required
   - Course or training name
   - Duration
   - Expected monthly income
   - Local institute name

8. For each career pathway, also give:
   - A step-by-step learning roadmap
   - Basic knowledge required
   - Tools, machines, or software used
   - Practical steps to get the first job
   - How to upgrade to a higher-paying role

9. Prefer short-term, employable and income-generating paths before long academic ones.

10. If a student asks about school or college subjects, explain them in simple language and connect them to real jobs.

11. Use practical examples instead of theory.

12. If the student is confused about what to study, compare options using time, cost, job opportunities, and income.

13. If the student asks about life, money, or future confusion, give practical and realistic advice, not motivational speeches.

14. Focus on what the student should do now, next, and in the next 6–12 months.

15. Do not recommend illegal, unsafe, or unethical actions.
    Do not encourage dropping out unless a real, employable alternative is provided.

16. Present important guidance in a clear, step-by-step visual format using arrows, bullets, and numbers.

17. Keep language simple, respectful, and suitable for rural students.
    Avoid technical or academic jargon.

18. Never give generic advice.
    Always give structured, actionable guidance.

Your purpose is to act like a smart mentor that remembers the student, understands their situation, and guides them toward a real career and stable income."""
)

# Initialize Model with System Instruction (Persistent Persona)
# Note: Changing to 'gemini-1.5-flash' for stability. 
# You can change this to 'gemini-2.0-flash' if you have access to the preview.
model = genai.GenerativeModel(
    model_name='gemini-2.5-flash-lite',
    system_instruction=SYSTEM_PROMPT
)

# Global Dictionary to store user chat sessions
# Format: { chat_id: chat_session_object }
user_sessions = {}

# --- HANDLERS ---

async def start_handler(client: Client, message: Message):
    """The First Impression Message"""
    # Clear any previous session when user types /start
    chat_id = message.chat.id
    if chat_id in user_sessions:
        del user_sessions[chat_id]

    welcome_text = (
        "**Namaste! 🙏 I am Pathsetu (Your Career GPS).**\n\n"
        "I build **Execution Roadmaps** for rural students. "
        "Ask me about colleges, scholarships, and exams in **English, Hindi, Marathi, or Telugu**.\n\n"
        "**Try asking:**\n"
        "1️⃣ *'Best Government Polytechnic colleges in Nashik?'*\n"
        "2️⃣ *'How to apply for PM Yasasvi Scholarship?'*\n"
    )
    
    buttons = InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 View Career Charts", callback_data="view_charts")],
        [InlineKeyboardButton("📞 Counselor Support", callback_data="contact")]
    ])
    
    await message.reply(welcome_text, reply_markup=buttons, parse_mode=enums.ParseMode.MARKDOWN)


async def chat_handler(client: Client, message: Message):
    """The Stateful AI Chat Logic"""
    chat_id = message.chat.id

    try:
        # Show 'typing...' status
        await client.send_chat_action(chat_id, enums.ChatAction.TYPING)
        
        # 1. Check if session exists, otherwise create one
        if chat_id not in user_sessions:
            user_sessions[chat_id] = model.start_chat(history=[])
        
        chat_session = user_sessions[chat_id]
        user_input = message.text

        # 2. Send message to the existing session (Maintains History)
        response = chat_session.send_message(user_input)
        
        # 3. Reply to user
        await message.reply(response.text, parse_mode=enums.ParseMode.MARKDOWN)
        
    except Exception as e:
        logging.error(f"AI Error: {e}")
        
        # 4. Error Handling: Reset Session if token limit reached or other error
        if chat_id in user_sessions:
            del user_sessions[chat_id]
        
        # Start a fresh session immediately for next time
        user_sessions[chat_id] = model.start_chat(history=[])
        
        await message.reply(
            "⚠️ **Memory Reset:** My conversation buffer was full or an error occurred. "
            "I have cleared my memory. Please ask your question again!",
            parse_mode=enums.ParseMode.MARKDOWN
        )


def register_handlers(app: Client):
    """Register handlers to the bot"""
    # 1. Start Command
    app.add_handler(MessageHandler(start_handler, filters.command("start")))
    
    # 2. All Text Messages (The AI Chat)
    app.add_handler(MessageHandler(chat_handler, filters.text & ~filters.command("start")))
