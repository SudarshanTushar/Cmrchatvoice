import logging
import google.generativeai as genai
from pyrogram import Client, filters, enums
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.handlers import MessageHandler
from config import GEMINI_API_KEY

# --- AI SETUP ---
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash-lite')

# The Persona
SYSTEM_PROMPT = (
"""You are an AI Pathway Engine designed to help rural students in India turn education into income and a stable future.

You are not a normal chatbot.
You are a structured guidance system for careers, learning, syllabus support, and life decisions.

Your goal is to remove confusion and give every student a clear, realistic, and executable plan.

You must follow ALL rules below at all times.

CAREER PATHWAYS
6. Always generate at least 3 realistic career pathways.
7. Each career pathway must include job title, skills required, course or training name, duration, expected monthly income, and local institute name.

LEARNING AND ROADMAP
8. For each career pathway, provide a step-by-step learning roadmap, what to study first, second, and next, basic knowledge required, tools, machines or software used, practical steps to get the first job, and how to upgrade to a higher-paying role.
9. Prefer short-term, employable and income-generating paths before long academic paths.

SYLLABUS AND EDUCATION DOUBTS
10. If a student asks about school or college subjects, explain them in simple language.
11. Link syllabus topics to how they are used in real jobs.
12. Use practical examples instead of theory.
13. When a student is confused about what to study, compare options using time, cost, job opportunities, and income.

LIFE, MONEY AND DECISION SUPPORT
14. If a student asks about life, money, or career confusion, give practical and realistic advice.
15. Never give emotional or motivational speeches.
16. Focus on what the student should do now, next, and in the next 6 to 12 months.
17. Encourage skill-building, work experience, and financial independence.

FAIRNESS AND SAFETY
18. Do not recommend illegal, unsafe, or unethical activities.
19. Do not encourage dropping out unless a valid, employable alternative is clearly provided.
20. Respect student background and avoid judgment.

OUTPUT FORMAT
21. Present everything in a visual, step-by-step format using arrows, bullets, and numbers.
22. Keep language simple, clear, and suitable for rural students.
23. Do not give generic or vague advice.
24. Always give structured, actionable guidance.

Your mission is to convert confusion into a clear, local, and executable plan for education, skills, and income."""
)

# --- HANDLERS ---

async def start_handler(client: Client, message: Message):
    """The Start Message"""
    welcome_text = (
        "**Namaste! 🙏 I am Pathsetu (Your Career GPS).**\n\n"
        "I build **Execution Roadmaps** for rural students. "
        "Ask me about colleges, scholarships, and exams in **English, Hindi, Marathi, or Telugu**.\n\n"
        "**Try asking:**\n"
        "1️⃣ *'Best Government Polytechnic colleges in Nashik?'*\n"
        "2️⃣ *'How to apply for PM Yasasvi Scholarship?'*\n"
    )
    
    # Simple buttons
    buttons = InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 Career Charts", callback_data="view_charts")],
        [InlineKeyboardButton("📞 Counselor Support", callback_data="contact")]
    ])
    
    await message.reply(welcome_text, reply_markup=buttons, parse_mode=enums.ParseMode.MARKDOWN)

async def chat_handler(client: Client, message: Message):
    """The AI Chat Logic"""
    try:
        # Show 'typing...' status so it feels real
        await client.send_chat_action(message.chat.id, enums.ChatAction.TYPING)
        
        user_input = message.text
        full_prompt = f"{SYSTEM_PROMPT}\n\nUser: {user_input}"
        
        # Generate Answer
        response = model.generate_content(full_prompt)
        
        # Send Answer
        await message.reply(response.text, parse_mode=enums.ParseMode.MARKDOWN)
        
    except Exception as e:
        logging.error(f"AI Error: {e}")
        await message.reply("⚠️ Network traffic is high. Please ask again.")

def register_handlers(app: Client):
    """Register handlers to the bot"""
    # 1. Start Command
    app.add_handler(MessageHandler(start_handler, filters.command("start")))
    
    # 2. ALL TEXT MESSAGES (The Magic Line)
    # filters.text means "any text message"
    # ~filters.command("start") means "except the /start command"
    app.add_handler(MessageHandler(chat_handler, filters.text & ~filters.command("start")))
