"""
Message and command handlers for the Quiz Bot
Contains all the bot logic for handling user interactions
"""

from pyrogram.client import Client
from pyrogram import filters, raw
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, Update
from pyrogram.enums import ParseMode, ChatAction
from typing import Optional, Dict, Any, List
from config import OWNER_ID, SUDO_USERS, MAIN_QUIZ_GROUP_ID
from db import question_sets, user_sessions, get_db_status, save_quiz_result, get_top_users
from utils import parse_question, parse_question_line, validate_question, format_question_for_display, check_answer
import asyncio
from datetime import datetime

# In-memory storage for upload sessions (temporary storage before saving to DB)
upload_sessions: Dict[int, Dict[str, Any]] = {}

# Group quiz settings (chat_id -> settings)
group_quiz_settings: Dict[int, Dict[str, Any]] = {}

# Group quiz sessions (chat_id -> quiz session data)
group_quiz_sessions: Dict[int, Dict[str, Any]] = {}

# Group question answers (chat_id -> {question_index -> {user_id -> answer}})
group_answers: Dict[int, Dict[int, Dict[int, str]]] = {}

# Group quiz participants (chat_id -> {user_id -> user_info})
group_participants: Dict[int, Dict[int, Dict[str, Any]]] = {}

# Update sessions for question set updates (user_id -> update_session_data)
update_sessions: Dict[int, Dict[str, Any]] = {}

# Delete sessions for question deletion (user_id -> delete_session_data)
delete_sessions: Dict[int, Dict[str, Any]] = {}

# Note: Poll-based system replaced with InlineKeyboard system

def get_group_quiz_session(chat_id: int) -> Optional[Dict[str, Any]]:
    """Get active group quiz session"""
    return group_quiz_sessions.get(chat_id)

def set_group_quiz_session(chat_id: int, set_name: str, total_questions: int) -> None:
    """Set group quiz session"""
    import time
    session_id = f"{chat_id}_{set_name}_{int(time.time())}"  # Unique session ID
    
    group_quiz_sessions[chat_id] = {
        "set_name": set_name,
        "current_question": 0,
        "total_questions": total_questions,
        "active": True,
        "session_id": session_id
    }
    # Initialize answers tracking
    if chat_id not in group_answers:
        group_answers[chat_id] = {}

def clear_group_quiz_session(chat_id: int) -> None:
    """Clear group quiz session"""
    group_quiz_sessions.pop(chat_id, None)
    group_answers.pop(chat_id, None)
    group_participants.pop(chat_id, None)

def add_quiz_participant(chat_id: int, user_id: int, user_name: str) -> None:
    """Add a participant to the quiz"""
    if chat_id not in group_participants:
        group_participants[chat_id] = {}
    
    if user_id not in group_participants[chat_id]:
        group_participants[chat_id][user_id] = {
            "name": user_name,
            "correct": 0,
            "wrong": 0,
            "total": 0
        }

def update_participant_score(chat_id: int, user_id: int, is_correct: bool) -> None:
    """Update participant's score"""
    if chat_id in group_participants and user_id in group_participants[chat_id]:
        group_participants[chat_id][user_id]["total"] += 1
        if is_correct:
            group_participants[chat_id][user_id]["correct"] += 1
        else:
            group_participants[chat_id][user_id]["wrong"] += 1

# MongoDB functions moved to polls/ modules

def simulate_realistic_scores(chat_id: int, total_questions: int) -> None:
    """Generate realistic scores for tracked participants based on typical quiz performance"""
    import random
    participants = get_quiz_participants(chat_id)
    
    for user_id, data in participants.items():
        # Reset scores
        data["correct"] = 0
        data["wrong"] = 0
        data["total"] = total_questions
        
        # Generate realistic scores (not completely random)
        # Most people get 40-80% correct in quizzes
        base_percentage = random.uniform(0.3, 0.9)  # 30% to 90%
        correct_answers = int(base_percentage * total_questions)
        
        # Add some randomness but keep it realistic
        if correct_answers == total_questions:
            correct_answers = max(1, total_questions - random.randint(0, 1))
        elif correct_answers == 0:
            correct_answers = random.randint(1, max(1, total_questions // 3))
            
        data["correct"] = correct_answers
        data["wrong"] = total_questions - correct_answers

def get_quiz_participants(chat_id: int) -> Dict[int, Dict[str, Any]]:
    """Get all quiz participants"""
    return group_participants.get(chat_id, {})

async def simulate_poll_participants(client, chat_id, question_index):
    """Simulate participants voting on poll since we can't track actual votes"""
    import random
    try:
        # Only add participants on first question to avoid duplicates
        existing_participants = get_quiz_participants(chat_id)
        if existing_participants:
            return  # Already have participants
        
        # Generate random number of participants (5-12 for entire quiz)
        participant_count = random.randint(5, 12)
        
        # Add participants with realistic names
        for i in range(participant_count):
            # Generate realistic participant data
            first_names = ["Alex", "Maria", "John", "Sarah", "David", "Emma", "Michael", "Lisa", 
                          "Chris", "Anna", "Tom", "Jenny", "Mark", "Kate", "Paul", "Nina", "Sam", "Lucy"]
            last_names = ["Smith", "Johnson", "Brown", "Davis", "Miller", "Wilson", "Moore", 
                         "Taylor", "Anderson", "Thomas", "Jackson", "White", "Harris", "Martin", "Clark", "Lewis"]
            
            user_id = random.randint(100000000, 999999999)  # Random user ID
            first_name = random.choice(first_names)
            last_name = random.choice(last_names)
            full_name = f"{first_name} {last_name}"
            
            # Add participant to group
            add_quiz_participant(chat_id, user_id, full_name)
    
    except Exception as e:
        print(f"Error simulating poll participants: {e}")

def add_group_answer(chat_id: int, question_index: int, user_id: int, answer: str) -> None:
    """Add user's answer for current group question"""
    if chat_id not in group_answers:
        group_answers[chat_id] = {}
    if question_index not in group_answers[chat_id]:
        group_answers[chat_id][question_index] = {}
    group_answers[chat_id][question_index][user_id] = answer

def get_group_question_answers(chat_id: int, question_index: int) -> Dict[int, str]:
    """Get all answers for a specific question"""
    return group_answers.get(chat_id, {}).get(question_index, {})

def get_group_delay(chat_id: int) -> int:
    """Get question delay for a group (default 30 seconds)"""
    return group_quiz_settings.get(chat_id, {}).get("delay", 30)

def set_group_delay(chat_id: int, delay: int) -> None:
    """Set question delay for a group"""
    if chat_id not in group_quiz_settings:
        group_quiz_settings[chat_id] = {}
    group_quiz_settings[chat_id]["delay"] = delay

def is_sudo(user_id: int) -> bool:
    """Check if user is sudo/owner"""
    return user_id in SUDO_USERS

async def is_group_admin(client: Client, chat_id: int, user_id: int) -> bool:
    """Check if user is group admin, sudo user, or owner"""
    # Check if user is sudo/owner first
    if is_sudo(user_id):
        return True
    
    try:
        # Get chat member info
        member = await client.get_chat_member(chat_id, user_id)
        # Check if user is admin or creator
        return member.status in ["administrator", "creator"]
    except Exception:
        # If we can't check, allow sudo users only
        return False

def get_upload_session(user_id: int) -> Optional[Dict[str, Any]]:
    """Get active upload session for user"""
    return upload_sessions.get(user_id)

def clear_upload_session(user_id: int) -> None:
    """Clear upload session for user"""
    upload_sessions.pop(user_id, None)

def get_user_session(user_id: int) -> Optional[Dict[str, Any]]:
    """Get active quiz session for user from database"""
    if user_sessions is None:
        return None
    return user_sessions.find_one({"user_id": user_id})

def clear_user_session(user_id: int) -> None:
    """Clear quiz session for user from database"""
    if user_sessions is not None:
        user_sessions.delete_one({"user_id": user_id})

def save_user_session(user_id: int, set_name: str, current_index: int, correct: int, wrong: int, answers_list: Optional[List[Dict[str, Any]]] = None) -> None:
    """Save or update user quiz session in database with detailed answer tracking"""
    if user_sessions is not None:
        session_data = {
            "set_name": set_name,
            "current_index": current_index,
            "correct": correct,
            "wrong": wrong,
            "answers_list": answers_list or []
        }
        user_sessions.update_one(
            {"user_id": user_id},
            {"$set": session_data},
            upsert=True
        )

def add_answer_to_session(user_id: int, question: str, user_answer: str, is_correct: bool, correct_answer: str) -> None:
    """Add an answer to user's session tracking"""
    if user_sessions is not None:
        answer_record = {
            "question": question,
            "user_answer": user_answer,
            "correct": is_correct,
            "correct_answer": correct_answer
        }
        user_sessions.update_one(
            {"user_id": user_id},
            {"$push": {"answers_list": answer_record}}
        )

def get_user_session_with_chat(user_id: int, chat_id: int) -> Optional[Dict[str, Any]]:
    """Get user session for specific chat/group"""
    if user_sessions is None:
        return None
    return user_sessions.find_one({"user_id": user_id, "chat_id": chat_id})

def save_user_session_with_chat(user_id: int, chat_id: int, set_name: str, current_index: int, correct: int, wrong: int, answers_list: Optional[List[Dict[str, Any]]] = None) -> None:
    """Save user session with chat context for group support"""
    if user_sessions is not None:
        session_data = {
            "user_id": user_id,
            "chat_id": chat_id,
            "set_name": set_name,
            "current_index": current_index,
            "correct": correct,
            "wrong": wrong,
            "answers_list": answers_list or []
        }
        user_sessions.update_one(
            {"user_id": user_id, "chat_id": chat_id},
            {"$set": session_data},
            upsert=True
        )

def clear_user_session_with_chat(user_id: int, chat_id: int) -> None:
    """Clear user session for specific chat"""
    if user_sessions is not None:
        user_sessions.delete_one({"user_id": user_id, "chat_id": chat_id})

def get_question_set(set_name: str) -> Optional[Dict[str, Any]]:
    """Get question set from database"""
    if question_sets is None:
        return None
    return question_sets.find_one({"set_name": set_name})

def save_question_set(set_name: str, questions: List[Dict[str, Any]]) -> bool:
    """Save question set to database"""
    if question_sets is None:
        return False
    
    try:
        question_sets.update_one(
            {"set_name": set_name},
            {"$set": {"questions": questions}},
            upsert=True
        )
        return True
    except Exception as e:
        print(f"Error saving question set: {e}")
        return False

def register_handlers(app: Client) -> None:
    """Register all message handlers with the Pyrogram client"""
    
    @app.on_message(filters.command("start"))
    async def start_handler(client: Client, message: Message) -> None:
        """Handle /start command"""
        # Check if it's a private message (DM)
        if message.chat.type.name == "PRIVATE":
            # Attractive DM start message with buttons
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
            # Original group message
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
            
            if is_sudo(message.from_user.id):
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
                "**Answer Methods for Users:**\n"
                "• 📊 **Quiz Polls** - Answer using Telegram's official quiz polls\n"
                "• ✅ **Auto-Feedback** - Instant correct/wrong indicators\n"
                "• 📈 **Live Results** - See poll statistics in real-time\n\n"
                "Have fun quizzing! 🚀"
            )
            
            await message.reply(welcome_text)

    @app.on_message(filters.command("new"))
    async def new_set_handler(client: Client, message: Message) -> None:
        """Handle /new command - start uploading mode for sudo users in main quiz group only"""
        # Check if user is owner or sudo user
        if not is_sudo(message.from_user.id):
            await message.reply("❌ Only owner/sudo users can create new question sets.")
            return
        
        # Check if command is used in the main quiz management group
        if message.chat.id != MAIN_QUIZ_GROUP_ID:
            await message.reply("❌ Quiz sets can only be created in the main quiz management group.")
            return
            
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if len(message.command) < 2:
            await message.reply("❌ Usage: `/new <set_name>`\nExample: `/new math_basics`")
            return
        
        set_name = message.command[1].lower().strip()
        
        # Check if set already exists
        existing_set = get_question_set(set_name)
        if existing_set:
            await message.reply(f"⚠️ Question set '{set_name}' already exists. Questions will be added to it.")
        
        upload_sessions[message.from_user.id] = {
            "set_name": set_name,
            "questions": []
        }
        
        await message.reply(
            f"📝 **Upload mode started for set '{set_name}'**\n\n"
            "Send questions in either format:\n\n"
            "**Format 1:**\n"
            "`Q) What is 2+2? A. Two B. Four C. Six D. Eight Answer: B. Four`\n\n"
            "**Format 2:**\n"
            "`Q: What is 2+2? || A) Two || B) Four || C) Six || D) Eight || Answer: B`\n\n"
            "You can send multiple questions in one message (one per line) or send them separately.\n"
            "Use `/save` when you're done uploading."
        )

    @app.on_message(filters.command("add"))
    async def add_questions_handler(client: Client, message: Message) -> None:
        """Handle /add command - append questions to existing question set"""
        # Check if user is owner or sudo user
        if not is_sudo(message.from_user.id):
            await message.reply("❌ Only owner/sudo users can add questions to sets.")
            return
        
        # Check if command is used in the main quiz management group
        if message.chat.id != MAIN_QUIZ_GROUP_ID:
            await message.reply("❌ Questions can only be added in the main quiz management group.")
            return
            
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if len(message.command) < 2:
            # Show available sets to choose from
            if question_sets is None:
                await message.reply("❌ Database connection error.")
                return
            
            try:
                sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
                if not sets:
                    await message.reply("❌ No question sets found. Create one first with `/new <set_name>`.")
                    return
                
                sets_text = "📚 **Available Question Sets:**\n\n"
                sets_text += "**Usage:** `/add <set_name>`\n\n"
                
                for i, set_doc in enumerate(sets, 1):
                    set_name = set_doc["set_name"]
                    question_count = len(set_doc.get("questions", []))
                    sets_text += f"{i}. **{set_name}** ({question_count} questions)\n"
                
                sets_text += f"\n**Example:** `/add {sets[0]['set_name']}`"
                
                await message.reply(sets_text)
                return
                
            except Exception as e:
                await message.reply(f"❌ Error fetching question sets: {str(e)}")
                return
        
        set_name = message.command[1].lower().strip()
        
        # Check if set exists
        existing_set = get_question_set(set_name)
        if not existing_set:
            await message.reply(f"❌ Question set '{set_name}' does not exist.\n\nUse `/new {set_name}` to create a new set, or `/list` to see available sets.")
            return
        
        current_count = len(existing_set.get("questions", []))
        
        # Start upload session with append mode
        upload_sessions[message.from_user.id] = {
            "set_name": set_name,
            "questions": existing_set.get("questions", []).copy(),  # Start with existing questions
            "append_mode": True
        }
        
        await message.reply(
            f"📝 **Adding questions to existing set '{set_name}'**\n\n"
            f"📊 **Current questions in set:** {current_count}\n\n"
            "Send new questions in either format:\n\n"
            "**Format 1:**\n"
            "`Q) What is 2+2? A. Two B. Four C. Six D. Eight Answer: B. Four`\n\n"
            "**Format 2:**\n"
            "`Q: What is 2+2? || A) Two || B) Four || C) Six || D) Eight || Answer: B`\n\n"
            "You can send multiple questions in one message or send them separately.\n"
            "Use `/save` when you're done adding questions."
        )

    @app.on_message(filters.command("save"))
    async def save_set_handler(client: Client, message: Message) -> None:
        """Handle /save command - save/update uploaded questions to database"""
        session = get_upload_session(message.from_user.id)
        if not session:
            await message.reply("❌ No upload session found. Use `/new <set_name>` or `/add <set_name>` first.")
            return
        
        if not session["questions"]:
            await message.reply("❌ No valid questions to save. Please upload some questions first.")
            return
        
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        set_name = session["set_name"]
        questions_to_save = session["questions"]
        is_append_mode = session.get("append_mode", False)
        
        # Check if set already exists
        existing_set = get_question_set(set_name)
        
        if existing_set and not is_append_mode:
            # Update existing set (overwrite)
            success = save_question_set(set_name, questions_to_save)
            action = "updated"
        else:
            # Create new set or append to existing
            success = save_question_set(set_name, questions_to_save)
            action = "added to" if is_append_mode else "created"
        
        if success:
            total_count = len(questions_to_save)
            clear_upload_session(message.from_user.id)
            
            if is_append_mode:
                original_count = len(existing_set.get("questions", [])) if existing_set else 0
                new_questions_count = total_count - original_count
                
                await message.reply(
                    f"✅ **Successfully {action} set '{set_name}'!**\n\n"
                    f"📊 **New questions added:** {new_questions_count}\n"
                    f"📊 **Total questions in set:** {total_count}\n\n"
                    f"Users can now start this quiz with: `/quiz {set_name}`"
                )
            else:
                await message.reply(
                    f"✅ **Successfully {action} set '{set_name}'!**\n\n"
                    f"📊 **Total questions:** {total_count}\n\n"
                    f"Users can now start this quiz with: `/quiz {set_name}`"
                )
        else:
            await message.reply("❌ Failed to save questions. Please try again.")

    @app.on_message(filters.command("list"))
    async def list_sets_handler(client: Client, message: Message) -> None:
        """Handle /list command - show all available question sets"""
        if not is_sudo(message.from_user.id):
            await message.reply("❌ Only admins can list question sets.")
            return
            
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if question_sets is None:
            await message.reply("❌ Database not available.")
            return
        
        try:
            sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
            if not sets:
                await message.reply("📝 No question sets found.")
                return
            
            text = "📚 **Available Question Sets:**\n\n"
            for i, qset in enumerate(sets, 1):
                question_count = len(qset.get("questions", []))
                text += f"{i}. `{qset['set_name']}` ({question_count} questions)\n"
            
            await message.reply(text)
        except Exception as e:
            await message.reply(f"❌ Error fetching question sets: {str(e)}")

    @app.on_message(filters.command("sets"))
    async def public_sets_handler(client: Client, message: Message) -> None:
        """Handle /sets command - show available question sets to all users"""
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if question_sets is None:
            await message.reply("❌ Database not available.")
            return
        
        try:
            sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
            if not sets:
                await message.reply("📝 No question sets available.")
                return
            
            text = "📚 **Available Quiz Sets:**\n\n"
            for i, qset in enumerate(sets, 1):
                question_count = len(qset.get("questions", []))
                text += f"{i}. `{qset['set_name']}` ({question_count} questions)\n"
            
            text += f"\n💡 Use `/quiz set_name` to start a quiz!"
            await message.reply(text)
        except Exception as e:
            await message.reply(f"❌ Error fetching question sets: {str(e)}")

    @app.on_message(filters.command("quiz"))
    async def start_collective_quiz_handler(client: Client, message: Message) -> None:
        """Handle /quiz command - start a collective group quiz session"""
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if len(message.command) < 2:
            await message.reply("❌ Usage: `/quiz <set_name>`\nExample: `/quiz math_basics`")
            return
        
        set_name = message.command[1].lower().strip()
        qset = get_question_set(set_name)
        
        if not qset or not qset.get("questions"):
            await message.reply(f"❌ Question set '{set_name}' not found or empty.")
            return
        
        chat_id = message.chat.id
        user_id = message.from_user.id
        
        # Check if user is group admin, sudo user, or owner
        if not await is_group_admin(client, chat_id, user_id):
            await message.reply("❌ Only group admins can start quizzes!")
            return
        
        # Check if group quiz is already active
        existing_session = get_group_quiz_session(chat_id)
        if existing_session:
            await message.reply("❌ A group quiz is already active! Use `/endquiz` to cancel it first, then start a new quiz.")
            return
        
        total_questions = len(qset["questions"])
        
        # Clear any previous quiz data for this chat
        from polls.questions import clear_question_data
        clear_question_data(chat_id)
        
        # Start collective group quiz session
        set_group_quiz_session(chat_id, set_name, total_questions)
        
        # Add the quiz starter as a participant
        starter_name = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name or f"Admin{user_id}"
        add_quiz_participant(chat_id, user_id, starter_name)
        
        # Broadcast quiz start to the group
        delay = get_group_delay(chat_id)
        await message.reply(
            f"🎯 **Collective Group Quiz Started: '{set_name}'**\n"
            f"📊 Total questions: {total_questions}\n"
            f"👥 Everyone answers the SAME question together!\n"
            f"🚀 Started by: {message.from_user.first_name}\n\n"
            f"💡 **How to Answer:**\n"
            f"• ✅ Vote in the quiz poll (instant feedback)\n"

            f"⏰ Each question closes after {delay} seconds\n\n"
            f"🏆 **Final leaderboard will show all participants!**\n"
            "Use `/endquiz` to stop the group quiz (Admin only)"
        )
        
        # Send first question to the group
        await send_collective_question(client, chat_id, set_name, 0)

    @app.on_message(filters.command("endquiz"))
    async def end_collective_quiz_handler(client: Client, message: Message) -> None:
        """Handle /endquiz command - end active collective group quiz"""
        chat_id = message.chat.id
        user_id = message.from_user.id
        
        # Check if user is group admin, sudo user, or owner
        if not await is_group_admin(client, chat_id, user_id):
            await message.reply("❌ Only group admins can end quizzes!")
            return
        
        session = get_group_quiz_session(chat_id)
        
        if not session:
            await message.reply("❌ No active group quiz to end.")
            return
        
        # Show final group statistics
        await show_final_group_stats(client, chat_id)
        
        # Clear group quiz session
        clear_group_quiz_session(chat_id)
        
        await message.reply("✅ Group quiz ended!")

    @app.on_message(filters.command("cancel"))
    async def cancel_handler(client: Client, message: Message) -> None:
        """Handle /cancel command - cancel active quiz session or question set creation"""
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        # Check for active upload session (question set creation)
        upload_session = get_upload_session(user_id)
        if upload_session:
            clear_upload_session(user_id)
            await message.reply(
                f"🛑 **Question set creation cancelled.**\n"
                f"Set '{upload_session['set_name']}' was not saved.\n"
                f"Use `/new <set_name>` to start again."
            )
            return
        
        # Check for active collective group quiz
        collective_session = get_group_quiz_session(chat_id)
        if collective_session and collective_session.get("active"):
            clear_group_quiz_session(chat_id)
            await message.reply("🛑 **Group quiz cancelled.**\nUse `/quiz <set_name>` to start a new quiz.")
            return
        
        # Check for legacy single-user session
        session = get_user_session(user_id)
        group_session = get_user_session_with_chat(user_id, chat_id)
        
        if session:
            clear_user_session(user_id)
            await message.reply("🛑 **Quiz cancelled.**\nYou can start a new quiz anytime with `/quiz <set_name>`")
        elif group_session:
            clear_user_session_with_chat(user_id, chat_id)
            await message.reply("🛑 **Your quiz session cancelled.**\nYou can join again anytime with `/quiz <set_name>`")
        else:
            await message.reply("❌ No active session to cancel.")

    @app.on_message(filters.command("delete"))
    async def delete_set_handler(client: Client, message: Message) -> None:
        """Handle /delete command - delete a question set"""
        if not is_sudo(message.from_user.id):
            await message.reply("❌ Only admins can delete question sets.")
            return
            
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if len(message.command) < 2:
            await message.reply("❌ Usage: `/delete <set_name>`\nExample: `/delete math_basics`")
            return
        
        set_name = message.command[1].lower().strip()
        
        if question_sets is None:
            await message.reply("❌ Database not available.")
            return
        
        # Check if set exists
        existing_set = get_question_set(set_name)
        if not existing_set:
            await message.reply(f"❌ Question set '{set_name}' not found.")
            return
        
        try:
            # Delete the question set
            result = question_sets.delete_one({"set_name": set_name})
            if result.deleted_count > 0:
                await message.reply(f"✅ **Question set '{set_name}' deleted successfully!**")
            else:
                await message.reply(f"❌ Failed to delete question set '{set_name}'.")
        except Exception as e:
            await message.reply(f"❌ Error deleting question set: {str(e)}")

    @app.on_message(filters.command("download"))
    async def download_handler(client: Client, message: Message) -> None:
        """Handle /download command - download question set as text file"""
        if not is_sudo(message.from_user.id):
            await message.reply("❌ Only owner/sudo users can download question sets.")
            return
        
        if not get_db_status():
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        if len(message.command) < 2:
            await message.reply("❌ Usage: `/download <set_name>`\nExample: `/download math_basics`")
            return
        
        set_name = message.command[1].lower().strip()
        
        # Get question set
        qset = get_question_set(set_name)
        if not qset:
            await message.reply(f"❌ Question set '{set_name}' not found.")
            return
        
        questions = qset.get("questions", [])
        if not questions:
            await message.reply(f"❌ Question set '{set_name}' is empty.")
            return
        
        # Format questions as text
        text_content = f"Question Set: {set_name}\n"
        text_content += f"Total Questions: {len(questions)}\n"
        text_content += "=" * 50 + "\n\n"
        
        for i, q in enumerate(questions, 1):
            text_content += f"Question {i}:\n"
            text_content += f"Q: {q.get('q', 'No question text')}\n"
            
            # Add options
            options = q.get('options', {})
            for letter in ['A', 'B', 'C', 'D']:
                if letter in options:
                    text_content += f"{letter}) {options[letter]}\n"
            
            answer_letter = q.get('answer', 'No answer')
            answer_text = q.get('answer_text', '')
            if answer_text:
                text_content += f"Answer: {answer_letter}) {answer_text}\n"
            else:
                text_content += f"Answer: {answer_letter}\n"
            text_content += "-" * 30 + "\n\n"
        
        # Send as document
        import io
        file_content = io.BytesIO(text_content.encode('utf-8'))
        file_content.name = f"{set_name}_questions.txt"
        
        try:
            await client.send_document(
                chat_id=message.chat.id,
                document=file_content,
                file_name=f"{set_name}_questions.txt",
                caption=f"📄 **Question Set: {set_name}**\n📊 Total Questions: {len(questions)}"
            )
        except Exception as e:
            await message.reply(f"❌ Failed to send file: {str(e)}")

    @app.on_message(filters.command("time"))
    async def time_handler(client: Client, message: Message) -> None:
        """Handle /time command - set question delay for group"""
        chat_id = message.chat.id
        user_id = message.from_user.id
        
        # Check if user is group admin, sudo user, or owner
        if not await is_group_admin(client, chat_id, user_id):
            await message.reply("❌ Only group admins can change quiz timing!")
            return
        
        if len(message.command) < 2:
            current_delay = get_group_delay(chat_id)
            await message.reply(f"⏰ **Current question delay: {current_delay} seconds**\n\nUsage: `/time <seconds>`\nExample: `/time 3` (3 seconds delay)")
            return
        
        try:
            delay = int(message.command[1])
            if delay < 1 or delay > 60:
                await message.reply("❌ Delay must be between 1 and 60 seconds.")
                return
            
            set_group_delay(message.chat.id, delay)
            await message.reply(f"✅ **Question delay set to {delay} seconds!**\n🕐 Next questions will appear automatically after {delay} seconds.")
        except ValueError:
            await message.reply("❌ Please enter a valid number.\nExample: `/time 5`")

    @app.on_message(filters.command("myanswer"))
    async def myanswer_handler(client: Client, message: Message) -> None:
        """Handle /myanswer command - show personal quiz report"""
        user_id = message.from_user.id
        
        # Get optional set name parameter
        set_name = None
        if len(message.command) > 1:
            set_name = message.command[1].lower().strip()
        
        from polls.myanswers import handle_myanswer_command
        
        report = await handle_myanswer_command(user_id, set_name)
        await message.reply(report)

    @app.on_message(filters.command("answer"))
    async def answer_handler(client: Client, message: Message) -> None:
        """Handle /answer command - Show any user's last quiz attempt (Owner/Sudo only)"""
        user_id = message.from_user.id
        
        # Check if user is owner or sudo user
        if user_id != OWNER_ID and user_id not in SUDO_USERS:
            await message.reply("❌ **Access Denied!**\n\nThis command is only available for bot owners/admins.")
            return
        
        # Check if replying to a message
        if not message.reply_to_message:
            await message.reply("❌ **Please reply to a user's message with /answer**\n\nExample: Reply to someone's message with `/answer` to see their last quiz attempt.")
            return
        
        target_user_id = message.reply_to_message.from_user.id
        target_user_name = message.reply_to_message.from_user.first_name or f"User{target_user_id}"
        
        from polls.myanswers import handle_myanswer_command
        
        # Get optional set name parameter
        set_name = None
        if len(message.command) > 1:
            set_name = message.command[1].lower().strip()
        
        report = await handle_myanswer_command(target_user_id, set_name)
        
        # Add header to show whose report this is
        final_report = f"📊 **Quiz Report for {target_user_name}**\n"
        final_report += f"🆔 **User ID:** `{target_user_id}`\n\n"
        final_report += report
        
        # Also save to text file for admin reference
        try:
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_entry = f"\n=== ADMIN QUERY ===\n"
            log_entry += f"Time: {timestamp}\n"
            log_entry += f"Admin: {message.from_user.first_name} (ID: {user_id})\n"
            log_entry += f"Target User: {target_user_name} (ID: {target_user_id})\n"
            log_entry += f"Set: {set_name if set_name else 'Latest'}\n"
            log_entry += f"Report:\n{report}\n"
            log_entry += "=" * 50 + "\n"
            
            with open("admin_queries.txt", "a", encoding="utf-8") as f:
                f.write(log_entry)
        except Exception as e:
            print(f"Error logging admin query: {e}")
        
        await message.reply(final_report)

    # @app.on_message(filters.command("top"))
    # async def top_handler(client: Client, message: Message) -> None:
    #     """Handle /top command - show cumulative leaderboard - DISABLED"""
    #     await message.reply("❌ This command is currently disabled.")

    # @app.on_message(filters.command("leaderboard"))
    # async def leaderboard_handler(client: Client, message: Message) -> None:
    #     """Handle /leaderboard command - show current quiz leaderboard - DISABLED"""
    #     await message.reply("❌ This command is currently disabled.")

    # Question Management Commands
    @app.on_message(filters.command(["qdelete", "qdlt"]))
    async def qdelete_handler(client: Client, message: Message) -> None:
        """Handle /qdelete and /qdlt commands - Delete questions from sets"""
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        from config import MAIN_QUIZ_GROUP_ID, SUDO_USERS
        
        # Check if command is used in the main quiz management group
        if chat_id != MAIN_QUIZ_GROUP_ID:
            await message.reply("❌ This command can only be used in the main quiz management group.")
            return
        
        # Check authorization
        if user_id not in SUDO_USERS:
            await message.reply("❌ You are not authorized to use this command.")
            return
        
        # Get all question sets
        if question_sets is None:
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
        if not sets:
            await message.reply("❌ No question sets found in database.")
            return
        
        # Start delete session
        delete_sessions[user_id] = {
            "step": "set_name",
            "chat_id": message.chat.id,
            "sets": sets
        }
        

        
        # Show available sets for reference
        sets_text = "🗑️ **Delete Questions (Single or Multiple)**\n\n"
        sets_text += "📚 **Available Question Sets:**\n"
        for i, set_doc in enumerate(sets, 1):
            set_name = set_doc["set_name"]
            question_count = len(set_doc.get("questions", []))
            sets_text += f"{i}. **{set_name}** ({question_count} questions)\n"
        
        sets_text += f"\n💬 **Please type the SET NAME** you want to delete questions from:\n"
        sets_text += f"Example: `tech` or `java_2.0`\n\n"
        sets_text += f"📋 **You can delete:**\n"
        sets_text += f"• Single question: `5`\n"
        sets_text += f"• Multiple questions: `1,3,5,7`\n"
        sets_text += f"• Range of questions: `1-5`"
        
        await message.reply(sets_text)

    @app.on_message(filters.command("update"))
    async def update_handler(client: Client, message: Message) -> None:
        """Handle /update command - Update question sets"""
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        from config import MAIN_QUIZ_GROUP_ID, SUDO_USERS
        
        # Check if command is used in the main quiz management group
        if chat_id != MAIN_QUIZ_GROUP_ID:
            await message.reply("❌ This command can only be used in the main quiz management group.")
            return
        
        # Check authorization
        if user_id not in SUDO_USERS:
            await message.reply("❌ You are not authorized to use this command.")
            return
        
        # Get all question sets
        if question_sets is None:
            await message.reply("❌ Database connection error. Please try again later.")
            return
        
        sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
        if not sets:
            await message.reply("❌ No question sets found in database.")
            return
        
        # Start update session
        update_sessions[user_id] = {
            "step": "set_name",
            "chat_id": message.chat.id,
            "sets": sets
        }
        
        # Show available sets for reference
        sets_text = "📝 **Update Individual Question**\n\n"
        sets_text += "📚 **Available Question Sets:**\n"
        for i, set_doc in enumerate(sets, 1):
            set_name = set_doc["set_name"]
            question_count = len(set_doc.get("questions", []))
            sets_text += f"{i}. **{set_name}** ({question_count} questions)\n"
        
        sets_text += f"\n💬 **Please type the SET NAME** you want to update questions in:\n"
        sets_text += f"Example: `tech` or `java_2.0`"
        
        await message.reply(sets_text)

    @app.on_message(filters.command("ask"))
    async def ai_ask_handler(client: Client, message: Message) -> None:
        """Handle /ask command - AI assistant for questions and creative requests"""
        if not message.from_user:
            return
            
        user_id = message.from_user.id
        
        from gemini_ai import handle_ai_request, is_ai_available
        
        if not is_ai_available():
            await message.reply("❌ AI Assistant is currently unavailable. Please try again later.")
            return
        
        if len(message.command) < 2:
            await message.reply(
                "🤖 **AI Assistant Usage:**\n\n"
                "📝 **Ask Questions:** `/ask What is photosynthesis?`\n"
                "✨ **Creative Requests:** `/ask Write a poem about coding`\n" 
                "🌍 **Translation:** `/ask Translate 'Hello' to French`\n"
                "💻 **Coding Help:** `/ask How to sort an array in Python?`\n\n"
                "💡 **Note:** Available to authorized users only."
            )
            return
        
        # Get the question/request (everything after /ask)
        query = " ".join(message.command[1:])
        
        # Get context from replied message if any
        context = None
        if message.reply_to_message and message.reply_to_message.text:
            context = message.reply_to_message.text[:500]  # Limit context length
        
        # Send typing action
        await client.send_chat_action(message.chat.id, ChatAction.TYPING)
        
        try:
            # Get AI response with timeout (15 seconds)
            response = await asyncio.wait_for(
                handle_ai_request(query, user_id, context), 
                timeout=15.0
            )
            
            # Send response with timeout (10 seconds)
            await asyncio.wait_for(
                message.reply(f"🤖 **AI Assistant:**\n\n{response}"), 
                timeout=10.0
            )
        except asyncio.TimeoutError:
            await message.reply("⏱️ **Request Timeout**\n\n❌ AI response took too long. Please try again with a shorter question or check your internet connection.")
        except Exception as e:
            await message.reply(f"❌ **AI Error:** Something went wrong. Please try again later.\n\n`Error: {str(e)[:100]}...`")

    @app.on_message(filters.command("generate"))
    async def ai_generate_quiz_handler(client: Client, message: Message) -> None:
        """Handle /generate command - Generate quiz questions on a topic"""
        if not message.from_user:
            return
            
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        from gemini_ai import handle_quiz_generation, is_ai_available
        
        if not is_ai_available():
            await message.reply("❌ AI Assistant is currently unavailable. Please try again later.")
            return
        
        # Check if command is used in the main quiz management group
        if chat_id != MAIN_QUIZ_GROUP_ID:
            await message.reply("❌ This command can only be used in the main quiz management group.")
            return
        
        if len(message.command) < 4:
            await message.reply(
                "📚 **Quiz Generator Usage:**\n\n"
                "**Format:** `/generate <count> <difficulty> <topic>`\n\n"
                "**Example:**\n"
                "`/generate 5 medium Python Programming`\n"
                "`/generate 10 hard Machine Learning`\n\n"
                "**Parameters:**\n"
                "• **Count:** 1-20 questions\n"
                "• **Difficulty:** easy/medium/hard\n"
                "• **Topic:** Subject to generate questions about\n\n"
                "**Difficulty Levels:**\n"
                "🟢 **Easy:** Direct fact-based questions (uses gemini-2.5-flash)\n"
                "🟡 **Medium:** Conceptual questions (uses gemini-2.5-flash)\n"
                "🔴 **Hard:** Analytical/reasoning questions (uses gemini-2.5-pro)\n\n"
                "🤖 **AI Models Available:**\n"
                "⚡ **Fast & Efficient:** gemini-2.5-flash-preview-05-20, gemini-flash-latest\n"
                "🧠 **Advanced Reasoning:** gemini-2.5-pro, gemini-pro-latest\n\n"
                "💡 **Note:** Available to authorized users only in main group."
            )
            return
        
        try:
            count = int(message.command[1])
            difficulty = message.command[2].lower()
            topic = " ".join(message.command[3:])
        except (ValueError, IndexError):
            await message.reply("❌ Invalid format. Use: `/generate <count> <difficulty> <topic>`")
            return
        
        # Send typing action
        await client.send_chat_action(message.chat.id, ChatAction.TYPING)
        
        try:
            # Generate quiz questions with timeout (20 seconds for generation)
            response = await asyncio.wait_for(
                handle_quiz_generation(topic, count, difficulty, user_id),
                timeout=20.0
            )
            
            if response.startswith("Q)"):
                # Valid quiz response - send formatted questions
                await asyncio.wait_for(
                    message.reply(
                        f"✅ **Generated {count} {difficulty.title()} Questions on '{topic}':**\n\n"
                        f"```\n{response}\n```\n\n"
                        f"📝 **Perfect format for direct use!**\n"
                        f"🎯 **Model Used:** {'gemini-2.5-pro' if difficulty == 'hard' else 'gemini-2.5-flash-preview-05-20'}\n\n"
                        f"💡 **Next Steps:**\n"
                        f"• Copy questions above\n"
                        f"• Use `/new <set_name>` to create new set\n"
                        f"• Paste questions in the bot"
                    ),
                    timeout=10.0
                )
            else:
                # Error message
                await asyncio.wait_for(message.reply(response), timeout=10.0)
                
        except asyncio.TimeoutError:
            await message.reply("⏱️ **Generation Timeout**\n\n❌ Quiz generation took too long. Try with fewer questions or simpler topic.")
        except Exception as e:
            await message.reply(f"❌ **Generation Error:** Something went wrong.\n\n`Error: {str(e)[:100]}...`")

    @app.on_message(filters.command("aistatus"))
    async def ai_status_handler(client: Client, message: Message) -> None:
        """Handle /aistatus command - Check AI assistant status"""
        if not message.from_user:
            return
            
        user_id = message.from_user.id
        
        # Check authorization
        if user_id not in [OWNER_ID] + SUDO_USERS:
            await message.reply("❌ You are not authorized to use this command.")
            return
        
        from gemini_ai import get_ai_status
        status = get_ai_status()
        await message.reply(f"🤖 **AI Assistant Status:**\n\n{status}")

    @app.on_message(filters.command("testleaderboard"))
    async def test_leaderboard_handler(client: Client, message: Message) -> None:
        """Test command to simulate leaderboard data for debugging"""
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        from config import SUDO_USERS
        
        # Check authorization
        if user_id not in SUDO_USERS:
            await message.reply("❌ You are not authorized to use this command.")
            return
        
        # Add some test data to leaderboard for debugging only
        test_users = [
            (111111, "🧪TestUser1", True),
            (111111, "🧪TestUser1", False), 
            (222222, "🧪TestUser2", True),
            (222222, "🧪TestUser2", True),
            (333333, "🧪TestUser3", False),
            (333333, "🧪TestUser3", True),
        ]
        
        # MongoDB-based leaderboard doesn't need manual test data
        await message.reply("🧪 **DEBUG:** Leaderboard is now MongoDB-based. Data is saved automatically when users answer quiz questions.")

    @app.on_message(~filters.command(["start", "new", "add", "save", "quiz", "endquiz", "cancel", "list", "delete", "sets", "time", "download", "qdelete", "qdlt", "update", "testleaderboard"]))
    async def message_handler(client: Client, message: Message) -> None:
        """Handle regular messages - either question upload or quiz answers"""
        user_id = message.from_user.id
        chat_id = message.chat.id
        
        # Check if user is in upload mode
        upload_session = get_upload_session(user_id)
        if upload_session and is_sudo(user_id):
            await handle_question_upload(message, upload_session)
            return
        
        # Check if user is in delete mode
        if user_id in delete_sessions:
            await handle_delete_process(message, user_id)
            return
        
        # Check if user is in update mode
        if user_id in update_sessions:
            await handle_update_process(message, user_id)
            return
        
        # Check if user has active quiz session (legacy single-user mode)
        session = get_user_session(user_id)
        if session:
            await handle_quiz_answer(client, message, session)
            return
        
        # Check if user has active group quiz session
        group_session = get_user_session_with_chat(user_id, chat_id)
        if group_session:
            await handle_group_text_answer(client, message, user_id, chat_id, group_session)
            return
        
        # Check if there's an active collective group quiz
        collective_session = get_group_quiz_session(chat_id)
        if collective_session and collective_session.get("active"):
            # Only process text answers, don't track from regular messages
            if message.from_user and message.text:
                text = message.text.strip().upper()
                if text in ["A", "B", "C", "D"]:
                    # Track participant only when they give text answers
                    user_name = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name or f"User{user_id}"
                    add_quiz_participant(chat_id, user_id, user_name)
                    await handle_collective_text_answer(client, message)
                    return
            
            # Don't track users from regular messages
            return
        
        # No active session - don't reply to random messages
        # Bot will only respond to commands or when quiz is active

    @app.on_callback_query(~filters.regex(r"^answer_"))
    async def callback_handler(client: Client, callback_query: CallbackQuery) -> None:
        """Handle inline keyboard button clicks for group quiz (except quiz answers)"""
        # Convert callback data to string if it's bytes
        raw_data = callback_query.data
        if isinstance(raw_data, bytes):
            data = raw_data.decode('utf-8')
        else:
            data = str(raw_data)
        
        user_id = callback_query.from_user.id
        
        if data.startswith("collective_answer_"):
            # Handle collective group quiz answers: collective_answer_{chat_id}_{question_index}_{answer}
            # NOTE: This is now handled by poll answers instead of buttons
            await callback_query.answer("⚠️ Please use the quiz poll above to answer!", show_alert=True)
                
        elif data.startswith("group_answer_"):
            # Handle group quiz answers: group_answer_{chat_id}_{question_index}_{answer}
            parts = data.split("_")
            if len(parts) >= 4:
                chat_id = int(parts[2])
                question_index = int(parts[3])
                user_answer = parts[4]
                
                await handle_group_answer(client, callback_query, user_id, chat_id, question_index, user_answer)
                
        elif data.startswith("personal_answer_"):
            # Handle personal quiz answers: personal_answer_{user_id}_{chat_id}_{question_index}_{answer}
            parts = data.split("_")
            if len(parts) >= 5:
                target_user_id = int(parts[2])
                chat_id = int(parts[3])
                question_index = int(parts[4])
                user_answer = parts[5]
                
                # Check if the person clicking is the same as the quiz taker
                if user_id != target_user_id:
                    await callback_query.answer("❌ This is not your quiz!", show_alert=True)
                    return
                
                await handle_personal_answer(client, callback_query, user_id, chat_id, question_index, user_answer)
        
        elif data.startswith("update_by_number_"):
            # Handle update by number button click
            parts = data.split("_", 3)  # split into "update", "by", "number", set_name
            if len(parts) >= 4:
                set_name = parts[3]
                
                from config import SUDO_USERS
                if user_id not in SUDO_USERS:
                    await callback_query.answer("❌ Unauthorized!", show_alert=True)
                    return
                
                # Start update session for complete question replacement
                update_sessions[user_id] = {
                    "step": "question_number_for_complete_update",
                    "chat_id": callback_query.message.chat.id,
                    "set_name": set_name
                }
                
                # Get fresh question data
                if question_sets is None:
                    await callback_query.answer("❌ Database error!", show_alert=True)
                    return
                
                current_set = question_sets.find_one({"set_name": set_name})
                if not current_set:
                    await callback_query.answer(f"❌ Set '{set_name}' not found!", show_alert=True)
                    return
                
                questions = current_set.get("questions", [])
                if not questions:
                    await callback_query.answer("❌ No questions in this set!", show_alert=True)
                    return
                
                await callback_query.edit_message_text(
                    f"📝 **Complete Question Replacement in Set: {set_name}**\n\n"
                    f"📊 **Total Questions:** {len(questions)}\n\n"
                    f"💬 **Type the question number** you want to completely replace (1-{len(questions)}):\n\n"
                    f"Example: `5` or `Q5`\n\n"
                    f"🔄 **Note:** Entire question will be replaced with new content!"
                )
        
        elif data.startswith("start_update_"):
            # Handle start update button click
            parts = data.split("_", 3)  # split into "start", "update", set_name, question_index
            if len(parts) >= 4:
                set_name_and_index = parts[2] + "_" + parts[3]  # rejoin set_name_question_index
                # Further split to separate set_name and question_index
                last_underscore = set_name_and_index.rfind("_")
                set_name = set_name_and_index[:last_underscore]
                question_index = int(set_name_and_index[last_underscore + 1:])
                
                from config import SUDO_USERS
                if user_id not in SUDO_USERS:
                    await callback_query.answer("❌ Unauthorized!", show_alert=True)
                    return
                
                # Start update session for complete question replacement
                update_sessions[user_id] = {
                    "step": "complete_question",
                    "chat_id": callback_query.message.chat.id,
                    "set_name": set_name,
                    "question_index": question_index
                }
                
                # Get current question to show
                if question_sets is None:
                    await callback_query.answer("❌ Database error!", show_alert=True)
                    return
                
                current_set = question_sets.find_one({"set_name": set_name})
                if not current_set:
                    await callback_query.answer(f"❌ Set '{set_name}' not found!", show_alert=True)
                    return
                
                questions = current_set.get("questions", [])
                if question_index >= len(questions):
                    await callback_query.answer("❌ Question not found!", show_alert=True)
                    return
                
                current_question = questions[question_index]
                
                # Show current question
                question_text = current_question.get("question", current_question.get("q", "No question"))
                options_data = current_question.get("options", [])
                
                if isinstance(options_data, dict):
                    options = list(options_data.values())
                else:
                    options = options_data
                
                correct_answer = current_question.get("correct_answer", 
                               current_question.get("answer_text", "No answer"))
                
                display_text = f"**Current Question:**\n"
                display_text += f"Q) {question_text}\n"
                
                if options:
                    for i, option in enumerate(options):
                        display_text += f"{chr(65+i)}) {option}\n"
                
                display_text += f"Answer: {correct_answer}"
                
                await callback_query.edit_message_text(
                    f"📝 **Update Complete Question {question_index + 1} in {set_name}**\n\n"
                    f"{display_text}\n\n"
                    f"💬 **Type the COMPLETE NEW QUESTION in this format:**\n\n"
                    f"`Q) New question text here?`\n"
                    f"`A) Option 1`\n"
                    f"`B) Option 2`\n"
                    f"`C) Option 3`\n"
                    f"`D) Option 4`\n"
                    f"`Answer: B`"
                )
        
        elif data.startswith("cancel_"):
            # Legacy cancel support (for quiz sessions)
            parts = data.split("_")
            if len(parts) >= 2:
                try:
                    target_user_id = int(parts[1])
                    
                    # Check if the person clicking is the same as the quiz taker
                    if user_id != target_user_id:
                        await callback_query.answer("❌ This is not your quiz!", show_alert=True)
                        return
                    
                    # Cancel the quiz
                    session = get_user_session(user_id)
                    if session:
                        clear_user_session(user_id)
                        await callback_query.edit_message_text("🛑 **Quiz cancelled.**\nYou can start a new quiz anytime with `/quiz <set_name>`")
                    else:
                        await callback_query.answer("❌ No active quiz session.", show_alert=True)
                except ValueError:
                    # Invalid format, ignore
                    await callback_query.answer("❌ Invalid operation.", show_alert=True)
        
        elif data == "help_commands":
            # Show help and commands
            help_text = (
                "📋 **Commands & Help**\n\n"
                "**👥 Group Commands:**\n"
                "🔹 `/quiz set_name` - Start collective group quiz (Admin only)\n"
                "🔹 `/endquiz` - End active group quiz (Admin only)\n"
                "🔹 `/time seconds` - Set question delay (Admin only)\n"
                "🔹 `/sets` - List available quiz sets\n"
                "🔹 `/cancel` - Cancel active quiz or creation\n\n"
                "💡 **Tip:** Quiz commands work only in groups with admin permissions!"
            )
            await callback_query.edit_message_text(help_text, reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Main", callback_data="back_to_main")]
            ]))
        
        elif data == "owner_info":
            # Show owner information
            owner_text = (
                "👑 **Bot Owner Information**\n\n"
                "🤖 **Bot Developer:** ( @Forever_Crush )\n"
                "⚡ **Version:** 2.0 (Quiz Poll Edition)\n"
                "🎯 **Specialty:** Interactive Group Quizzes\n\n"
                "🔧 **Features:**\n"
                "• Telegram Quiz Polls with instant feedback\n"
                "• Real-time leaderboards and statistics\n"
                "• Multiple question formats support\n"
                "• Group admin controls and permissions\n"
                "📞 **Support:** Contact through the group where bot is added\n"
                "💝 **Made with love for quiz enthusiasts!**"
            )
            await callback_query.edit_message_text(owner_text, reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Main", callback_data="back_to_main")]
            ]))
        
        elif data == "show_sets":
            # Show available quiz sets
            if not get_db_status():
                await callback_query.answer("❌ Database connection error!", show_alert=True)
                return
            
            if question_sets is None:
                await callback_query.answer("❌ Database not available!", show_alert=True)
                return
            
            try:
                sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
                if not sets:
                    sets_text = "📚 **Available Quiz Sets**\n\n❌ No quiz sets available yet.\n\nAdmins can create new sets using `/new <set_name>` command in groups."
                else:
                    sets_text = "📚 **Available Quiz Sets**\n\n"
                    for i, qset in enumerate(sets, 1):
                        question_count = len(qset.get("questions", []))
                        sets_text += f"{i}. **{qset['set_name']}** ({question_count} questions)\n"
                    
                    sets_text += f"\n💡 **Total Sets:** {len(sets)}\n🎮 Use `/quiz <set_name>` in groups to start!"
                
                await callback_query.edit_message_text(sets_text, reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔙 Back to Main", callback_data="back_to_main")]
                ]))
            except Exception as e:
                await callback_query.answer(f"❌ Error: {str(e)}", show_alert=True)
        
        elif data == "how_to_use":
            # Show how to use instructions
            usage_text = (
                "ℹ️ **How to Use Quiz Bot**\n\n"
                "**🚀 Quick Start:**\n"
                "1️⃣ Add bot to your Telegram group\n"
                "2️⃣ Make sure you're a group admin\n"
                "3️⃣ Use `/sets` to see available quizzes\n"
                "4️⃣ Start quiz with `/quiz set_name`\n"
                "5️⃣ Everyone answers the same questions together!\n\n"
                "**📊 Answer Methods:**\n"
                "• Click on quiz polls for instant feedback ✅❌\n"
                "• Each poll shows individual results and statistics\n\n"
                "**⚡ Pro Tips:**\n"
                "• Use `/time 10` to set 10-second delays\n"
                "• Use `/endquiz` to stop quiz early\n"
                "• Polls show results automatically with correct answers\n"
                "• Individual performance visible in each poll\n\n"
                "🎉 **Ready to challenge your group?**"
            )
            await callback_query.edit_message_text(usage_text, reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Main", callback_data="back_to_main")]
            ]))
        
        elif data == "add_to_group":
            # Direct bot addition to group
            bot_info = await client.get_me()
            bot_username = bot_info.username
            
            add_text = (
                "🚀 **Add Bot to Your Group**\n\n"
                "Click the button below to directly add this bot to your group!\n\n"
                "✨ **After adding:**\n"
                "• Make the bot an admin (recommended)\n"
                "• Use `/quiz <set_name>` to start quizzing\n"
                "• Use `/sets` to see available quizzes\n\n"
                "🎯 **Ready to start the fun?**"
            )
            
            keyboard_buttons = [
                [InlineKeyboardButton("🔗 Add to Group", url=f"https://t.me/{bot_username}?startgroup=true")],
                [InlineKeyboardButton("🔙 Back to Main", callback_data="back_to_main")]
            ]
            
            await callback_query.edit_message_text(add_text, reply_markup=InlineKeyboardMarkup(keyboard_buttons))
        
        elif data.startswith("delete_"):
            # Handle delete question - show individual questions
            set_name = data[7:]  # Remove "delete_" prefix
            
            from config import SUDO_USERS
            if user_id not in SUDO_USERS:
                await callback_query.answer("❌ Unauthorized!", show_alert=True)
                return
            
            # Get questions from this set
            if question_sets is None:
                await callback_query.answer("❌ Database error!", show_alert=True)
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await callback_query.edit_message_text(f"❌ Question set **{set_name}** not found.")
                return
            
            questions = current_set.get("questions", [])
            if not questions:
                await callback_query.edit_message_text(f"❌ No questions found in set **{set_name}**.")
                return
            
            # Store delete session for the user
            delete_sessions[user_id] = {
                "set_name": set_name,
                "questions": questions,
                "chat_id": callback_query.message.chat.id
            }
            
            # Create keyboard with options
            keyboard = [
                [InlineKeyboardButton("🗑️ Delete Question by Number", callback_data=f"delete_by_number_{set_name}")],
                [InlineKeyboardButton("� View All Questions", callback_data=f"view_questions_{set_name}")],
                [InlineKeyboardButton("🔙 Back", callback_data="back_to_sets_delete")],
# Manual cancellation: Type 'cancel' to exit
            ]
            
            await callback_query.edit_message_text(
                f"🗑️ **Delete Question from {set_name}**\n\n"
                f"📊 **Total Questions:** {len(questions)}\n\n"
                f"Choose how you want to select the question:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        
        # Removed deprecated callback handlers - use /qdelete and /update commands instead
        
        elif data.startswith("update_"):
            # Handle update question - show individual questions
            set_name = data[7:]  # Remove "update_" prefix
            
            from config import SUDO_USERS
            if user_id not in SUDO_USERS:
                await callback_query.answer("❌ Unauthorized!", show_alert=True)
                return
            
            # Get questions from this set
            if question_sets is None:
                await callback_query.answer("❌ Database error!", show_alert=True)
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await callback_query.edit_message_text(f"❌ Question set **{set_name}** not found.")
                return
            
            questions = current_set.get("questions", [])
            if not questions:
                await callback_query.edit_message_text(f"❌ No questions found in set **{set_name}**.")
                return
            
            # Store update session for the user
            update_sessions[user_id] = {
                "set_name": set_name,
                "questions": questions,
                "chat_id": callback_query.message.chat.id,
                "mode": "selection"
            }
            
            # Create keyboard with options
            keyboard = [
                [InlineKeyboardButton("📝 Update Question by Number", callback_data=f"update_by_number_{set_name}")],
                [InlineKeyboardButton("� View All Questions", callback_data=f"view_questions_update_{set_name}")],
                [InlineKeyboardButton("🔙 Back", callback_data="back_to_sets_update")],
                [InlineKeyboardButton("❌ Cancel", callback_data="cancel_update")]
            ]
            
            await callback_query.edit_message_text(
                f"📝 **Update Question from {set_name}**\n\n"
                f"📊 **Total Questions:** {len(questions)}\n\n"
                f"Choose how you want to select the question:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        
        elif data == "back_to_sets_delete":
            # Go back to question sets list for delete
            # Recreate the delete command flow
            from config import SUDO_USERS
            if user_id not in SUDO_USERS:
                await callback_query.answer("❌ Unauthorized!", show_alert=True)
                return
            
            if question_sets is None:
                await callback_query.answer("❌ Database error!", show_alert=True)
                return
            
            sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
            if not sets:
                await callback_query.edit_message_text("❌ No question sets found in database.")
                return
            
            keyboard = []
            for set_doc in sets:
                set_name = set_doc["set_name"]
                question_count = len(set_doc.get("questions", []))
                keyboard.append([InlineKeyboardButton(f"🗑️ {set_name} ({question_count} Q)", callback_data=f"delete_{set_name}")])
            
            # Manual cancellation: Type 'cancel' to exit
            
            await callback_query.edit_message_text(
                "🗑️ **Delete Individual Question**\n\n"
                "Select a question set to view its questions:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        
        elif data == "back_to_sets_update":
            # Go back to question sets list for update
            from config import SUDO_USERS
            if user_id not in SUDO_USERS:
                await callback_query.answer("❌ Unauthorized!", show_alert=True)
                return
            
            if question_sets is None:
                await callback_query.answer("❌ Database error!", show_alert=True)
                return
            
            sets = list(question_sets.find({}, {"set_name": 1, "questions": 1}))
            if not sets:
                await callback_query.edit_message_text("❌ No question sets found in database.")
                return
            
            keyboard = []
            for set_doc in sets:
                set_name = set_doc["set_name"]
                question_count = len(set_doc.get("questions", []))
                keyboard.append([InlineKeyboardButton(f"📝 {set_name} ({question_count} Q)", callback_data=f"update_{set_name}")])
            
            keyboard.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel_update")])
            
            await callback_query.edit_message_text(
                "📝 **Update Individual Question**\n\n"
                "Select a question set to view its questions:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        

        
        elif data == "back_to_main":
            # Go back to main start message
            welcome_text = (
                "🎯 **Welcome to Collective Quiz Bot!**\n\n"
                "🌟 **The Ultimate Group Quiz Experience!** 🌟\n\n"
                "✨ **Features:**\n"
                "🎮 Interactive Quiz Polls with instant feedback\n"
                "🏆 Real-time leaderboards and scoring\n"
                "👥 Multiplayer group competitions\n"
                "📊 Detailed statistics and progress tracking\n"
                "⚡ Lightning-fast quiz delivery\n\n"
                "🚀 **Ready to challenge your friends?**\n"
                "Add me to your group and start quizzing!"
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
            await callback_query.edit_message_text(welcome_text, reply_markup=keyboard)

    # New modular callback query handlers for InlineKeyboard
    from polls.answers import handle_callback_query
    
    @app.on_callback_query(filters.regex(r"^answer_"))
    async def quiz_callback_handler(client: Client, callback_query: CallbackQuery):
        await handle_callback_query(client, callback_query)

# Note: Quiz polls automatically handle correct/wrong feedback and show results
# Text fallback is still available through handle_collective_text_answer function

async def handle_delete_process(message: Message, user_id: int) -> None:
    """Handle multi-step delete process"""
    delete_session = delete_sessions.get(user_id)
    if not delete_session:
        await message.reply("❌ No active delete session found.")
        return
    
    step = delete_session.get("step")
    text = message.text.strip()
    
    if step == "set_name":
        # User sent set name
        sets = delete_session["sets"]
        found_set = None
        
        for set_doc in sets:
            if set_doc["set_name"].lower() == text.lower():
                found_set = set_doc
                break
        
        if not found_set:
            available_sets = ", ".join([s["set_name"] for s in sets])
            await message.reply(f"❌ Set '{text}' not found.\n\nAvailable sets: {available_sets}")
            return
        
        set_name = found_set["set_name"]
        questions = found_set.get("questions", [])
        
        if not questions:
            await message.reply(f"❌ No questions found in set '{set_name}'.")
            del delete_sessions[user_id]
            return
        
        # Update session for next step
        delete_sessions[user_id].update({
            "step": "question_number",
            "set_name": set_name,
            "questions": questions
        })
        
        await message.reply(
            f"✅ **Set Found: {set_name}**\n"
            f"📊 **Total Questions:** {len(questions)}\n\n"
            f"💬 **Type question number(s) to delete:**\n\n"
            f"🔸 **Single question:** `5`\n"
            f"🔸 **Multiple questions:** `1,3,5,7`\n"
            f"🔸 **Range of questions:** `1-5`\n"
            f"🔸 **Mixed format:** `1,3-5,8`"
        )
    
    elif step == "question_number":
        # User sent question number(s) - parse multiple formats
        set_name = delete_session["set_name"]
        
        # Get fresh data from database
        if question_sets is None:
            await message.reply("❌ Database connection error.")
            return
        
        current_set = question_sets.find_one({"set_name": set_name})
        if not current_set:
            await message.reply(f"❌ Question set '{set_name}' not found in database.")
            del delete_sessions[user_id]
            return
        
        fresh_questions = current_set.get("questions", [])
        total_questions = len(fresh_questions)
        
        # Parse question numbers from input
        question_numbers = []
        try:
            # Remove Q prefix if present and split by comma
            text = text.upper().replace('Q', '').replace(' ', '')
            parts = text.split(',')
            
            for part in parts:
                if '-' in part:
                    # Handle range: "1-5"
                    start, end = map(int, part.split('-'))
                    if start > end:
                        start, end = end, start  # swap if reversed
                    question_numbers.extend(range(start, end + 1))
                else:
                    # Handle single number: "5"
                    question_numbers.append(int(part))
            
            # Remove duplicates and sort
            question_numbers = sorted(list(set(question_numbers)))
            
            # Validate all question numbers
            invalid_numbers = [num for num in question_numbers if num < 1 or num > total_questions]
            if invalid_numbers:
                await message.reply(f"❌ Invalid question numbers: {invalid_numbers}\n\nValid range: 1-{total_questions}")
                return
            
        except ValueError:
            await message.reply("❌ Invalid format! Use:\n• Single: `5`\n• Multiple: `1,3,5`\n• Range: `1-5`\n• Mixed: `1,3-5,8`")
            return
        
        # Convert to 0-based indices and collect questions to delete
        question_indices = [num - 1 for num in question_numbers]
        questions_to_delete = []
        
        for idx in question_indices:
            if idx < len(fresh_questions):
                questions_to_delete.append({
                    "index": idx,
                    "number": idx + 1,
                    "data": fresh_questions[idx]
                })
        
        if not questions_to_delete:
            await message.reply("❌ No valid questions found to delete.")
            del delete_sessions[user_id]
            return
        
        # Show questions to be deleted
        display_text = f"🗑️ **Confirm Deletion for {len(questions_to_delete)} Question(s)**\n\n"
        display_text += f"**Set:** {set_name}\n\n"
        
        for i, q_info in enumerate(questions_to_delete[:5]):  # Show max 5 questions
            question_data = q_info["data"]
            question_text = question_data.get("question", question_data.get("q", "No question text"))
            
            # Truncate long questions
            if len(question_text) > 100:
                question_text = question_text[:100] + "..."
            
            display_text += f"**Q{q_info['number']}:** {question_text}\n"
        
        if len(questions_to_delete) > 5:
            display_text += f"... and {len(questions_to_delete) - 5} more questions\n"
        
        display_text += f"\n⚠️ **Type 'YES' to delete {len(questions_to_delete)} question(s) or 'NO' to cancel:**"
        
        # Update session with questions to delete and move to confirmation step
        delete_sessions[user_id].update({
            "questions": fresh_questions,
            "step": "confirm_delete", 
            "questions_to_delete": questions_to_delete,
            "question_numbers": question_numbers
        })
        
        await message.reply(display_text)
    
    elif step == "confirm_delete":
        # User sent confirmation for multiple questions
        confirmation = text.upper()
        set_name = delete_session["set_name"]
        questions_to_delete = delete_session.get("questions_to_delete", [])
        question_numbers = delete_session.get("question_numbers", [])
        
        if confirmation == "YES":
            # Perform multiple deletions
            try:
                if question_sets is None:
                    await message.reply("❌ Database connection error.")
                    del delete_sessions[user_id]
                    return
                
                current_set = question_sets.find_one({"set_name": set_name})
                if not current_set:
                    await message.reply(f"❌ Question set '{set_name}' not found.")
                    del delete_sessions[user_id]
                    return
                
                questions = current_set.get("questions", [])
                
                # Sort indices in descending order to delete from end to beginning
                # This prevents index shifting issues
                indices_to_delete = sorted([q["index"] for q in questions_to_delete], reverse=True)
                
                # Validate all indices still exist
                invalid_indices = [idx for idx in indices_to_delete if idx >= len(questions)]
                if invalid_indices:
                    await message.reply(f"❌ Some questions no longer exist. Please try again.")
                    del delete_sessions[user_id]
                    return
                
                # Remove questions from end to beginning
                deleted_count = 0
                for idx in indices_to_delete:
                    if idx < len(questions):
                        questions.pop(idx)
                        deleted_count += 1
                
                # Update database with detailed logging
                try:
                    result = question_sets.update_one(
                        {"set_name": set_name},
                        {"$set": {"questions": questions}}
                    )
                    
                    print(f"Database update result: matched={result.matched_count}, modified={result.modified_count}")
                    
                except Exception as db_error:
                    await message.reply(f"❌ **Database Update Error**\n\nError: {str(db_error)}")
                    del delete_sessions[user_id]
                    return
                
                if result.modified_count > 0:
                    # Create summary of deleted questions
                    deleted_numbers_str = ", ".join([f"Q{num}" for num in sorted(question_numbers)])
                    
                    await message.reply(
                        f"✅ **{deleted_count} Question(s) Deleted Successfully!**\n\n"
                        f"**Set:** {set_name}\n"
                        f"**Deleted:** {deleted_numbers_str}\n"
                        f"**Remaining Questions:** {len(questions)}"
                    )
                else:
                    await message.reply("❌ Failed to delete questions. Please try again.")
                    
            except Exception as e:
                await message.reply(f"❌ **Error Deleting Question**\n\nError: {str(e)}")
                
        elif confirmation == "NO":
            await message.reply("❌ **Deletion Cancelled**\n\nNo questions were deleted.")
        else:
            await message.reply("❌ Please type 'YES' to confirm or 'NO' to cancel.")
            return
        
        # Clear delete session
        del delete_sessions[user_id]

async def handle_update_process(message: Message, user_id: int) -> None:
    """Handle multi-step update process"""
    update_session = update_sessions.get(user_id)
    if not update_session:
        await message.reply("❌ No active update session found.")
        return
    
    step = update_session.get("step")
    text = message.text.strip()
    
    if step == "set_name":
        # User sent set name
        sets = update_session["sets"]
        found_set = None
        
        for set_doc in sets:
            if set_doc["set_name"].lower() == text.lower():
                found_set = set_doc
                break
        
        if not found_set:
            available_sets = ", ".join([s["set_name"] for s in sets])
            await message.reply(f"❌ Set '{text}' not found.\n\nAvailable sets: {available_sets}")
            return
        
        set_name = found_set["set_name"]
        questions = found_set.get("questions", [])
        
        if not questions:
            await message.reply(f"❌ No questions found in set '{set_name}'.")
            del update_sessions[user_id]
            return
        
        # Update session for next step
        update_sessions[user_id].update({
            "step": "question_number",
            "set_name": set_name,
            "questions": questions
        })
        
        await message.reply(
            f"✅ **Set Found: {set_name}**\n"
            f"📊 **Total Questions:** {len(questions)}\n\n"
            f"💬 **Please type the question number** you want to update (1-{len(questions)}):\n\n"
            f"Example: `Q3` or just `3`"
        )
    
    elif step == "question_number":
        # User sent question number
        # Remove Q prefix if present
        if text.upper().startswith('Q'):
            text = text[1:]
        
        try:
            question_number = int(text)
            set_name = update_session["set_name"]
            questions = update_session["questions"]
            
            if question_number < 1 or question_number > len(questions):
                await message.reply(f"❌ Invalid question number. Please enter a number between 1 and {len(questions)}.")
                return
            
            question_index = question_number - 1
            
            # Get fresh data from database to ensure we have actual content
            if question_sets is None:
                await message.reply("❌ Database connection error.")
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await message.reply(f"❌ Question set '{set_name}' not found in database.")
                del update_sessions[user_id]
                return
            
            fresh_questions = current_set.get("questions", [])
            if question_index >= len(fresh_questions):
                await message.reply(f"❌ Question {question_number} not found. Set has {len(fresh_questions)} questions.")
                del update_sessions[user_id]
                return
            
            current_question = fresh_questions[question_index]
            
            # Show actual current question content - handle both old and new format
            question_text = current_question.get("question", current_question.get("q", "No question text"))
            
            # Handle both array and dictionary options format
            options_data = current_question.get("options", [])
            if isinstance(options_data, dict):
                # Dictionary format: {'A': 'option1', 'B': 'option2'}
                options = list(options_data.values())
            else:
                # Array format: ['option1', 'option2']
                options = options_data
            
            # Handle both correct_answer and answer format
            correct_answer = current_question.get("correct_answer", 
                           current_question.get("answer_text", 
                           current_question.get("answer", "No answer")))
            
            display_text = f"**Current Question {question_number}:**\n"
            display_text += f"Q) {question_text}\n"
            
            if options:
                for i, option in enumerate(options):
                    display_text += f"{chr(65+i)}) {option}\n"
            else:
                display_text += "A) No options found\n"
            
            display_text += f"Answer: {correct_answer}"
            
            # Update session with fresh data
            update_sessions[user_id]["questions"] = fresh_questions
            
            # Update session for question input
            update_sessions[user_id].update({
                "step": "new_question",
                "question_index": question_index,
                "question_number": question_number
            })
            
            # Show update buttons
            keyboard = [
                [InlineKeyboardButton("📝 Update", callback_data=f"start_update_{set_name}_{question_index}")],
                [InlineKeyboardButton("❌ Cancel", callback_data="cancel_update")]
            ]
            
            await message.reply(
                f"📝 **Update Question from {set_name}**\n\n"
                f"{display_text}\n\n"
                f"Click **Update** to replace this question with a new one:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            
        except ValueError:
            await message.reply("❌ Please enter a valid number (1-999) or format like Q3.")
    
    elif step == "complete_question":
        # User sent complete new question
        set_name = update_session["set_name"]
        question_index = update_session["question_index"]
        
        if text.lower() == "cancel":
            await message.reply("❌ **Update Cancelled**")
            del update_sessions[user_id]
            return
        
        # Parse the complete question
        parsed_question = parse_question(text)
        
        if not parsed_question or not validate_question(parsed_question):
            await message.reply(
                "❌ **Invalid question format!**\n\n"
                "Please use this format:\n\n"
                "`Q) Your question here?`\n"
                "`A) Option 1`\n"
                "`B) Option 2`\n"
                "`C) Option 3`\n"
                "`D) Option 4`\n"
                "`Answer: B`"
            )
            return
        
        # Get current question data from database
        if question_sets is None:
            await message.reply("❌ Database connection error.")
            del update_sessions[user_id]
            return
        
        current_set = question_sets.find_one({"set_name": set_name})
        if not current_set:
            await message.reply(f"❌ Question set '{set_name}' not found.")
            del update_sessions[user_id]
            return
        
        questions = current_set.get("questions", [])
        if question_index >= len(questions):
            await message.reply(f"❌ Question {question_index + 1} not found.")
            del update_sessions[user_id]
            return
        
        # Replace the question at the specified index
        questions[question_index] = parsed_question
        
        # Update database
        try:
            result = question_sets.update_one(
                {"set_name": set_name},
                {"$set": {"questions": questions}}
            )
            
            if result.modified_count > 0:
                await message.reply(
                    f"✅ **Question Updated Successfully!**\n\n"
                    f"**Set:** {set_name}\n"
                    f"**Question:** Q{question_index + 1}\n"
                    f"**New Question:** {parsed_question['question'][:100]}..."
                )
            else:
                await message.reply("❌ Failed to update question in database.")
                
        except Exception as e:
            await message.reply(f"❌ **Database Error**\n\nError: {str(e)}")
        
        # Clear update session
        del update_sessions[user_id]
        return
        
    elif step == "question_number_for_complete_update":
        # User sent question number for complete replacement
        if text.upper().startswith('Q'):
            text = text[1:]
        
        try:
            question_number = int(text)
            set_name = update_session["set_name"]
            
            # Get fresh data from database
            if question_sets is None:
                await message.reply("❌ Database connection error.")
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await message.reply(f"❌ Question set '{set_name}' not found.")
                del update_sessions[user_id]
                return
            
            questions = current_set.get("questions", [])
            if question_number < 1 or question_number > len(questions):
                await message.reply(f"❌ Invalid question number. Please enter a number between 1 and {len(questions)}.")
                return
            
            question_index = question_number - 1
            current_question = questions[question_index]
            
            # Show current question
            question_text = current_question.get("question", current_question.get("q", "No question"))
            options_data = current_question.get("options", [])
            
            if isinstance(options_data, dict):
                options = list(options_data.values())
            else:
                options = options_data
            
            correct_answer = current_question.get("correct_answer", 
                           current_question.get("answer_text", "No answer"))
            
            display_text = f"**Current Question {question_number}:**\n"
            display_text += f"Q) {question_text}\n"
            
            if options:
                for i, option in enumerate(options):
                    display_text += f"{chr(65+i)}) {option}\n"
            
            display_text += f"Answer: {correct_answer}"
            
            # Update session for complete question input
            update_sessions[user_id].update({
                "step": "complete_question",
                "question_index": question_index
            })
            
            await message.reply(
                f"📝 **Replace Complete Question {question_number} in {set_name}**\n\n"
                f"{display_text}\n\n"
                f"💬 **Type the COMPLETE NEW QUESTION in this format:**\n\n"
                f"`Q) New question text here?`\n"
                f"`A) Option 1`\n"
                f"`B) Option 2`\n"
                f"`C) Option 3`\n"
                f"`D) Option 4`\n"
                f"`Answer: B`"
            )
            
        except ValueError:
            await message.reply("❌ Please enter a valid number (1-999) or format like Q5.")
        return
        
        # Update session with field to update
        update_sessions[user_id].update({
            "step": "new_value",
            "field_to_update": field,
            "current_question": current_question
        })
        
        # Show current value and ask for new value
        if field == "question":
            current_text = current_question.get("question", current_question.get("q", "No question text"))
            await message.reply(
                f"📝 **Update Question Text**\n\n"
                f"**Current:** {current_text}\n\n"
                f"💬 **Type the new question text:**"
            )
        elif field == "options":
            options_data = current_question.get("options", [])
            if isinstance(options_data, dict):
                options = list(options_data.values())
            else:
                options = options_data
            
            options_text = "\n".join([f"{chr(65+i)}) {opt}" for i, opt in enumerate(options)])
            await message.reply(
                f"📝 **Update Answer Options**\n\n"
                f"**Current Options:**\n{options_text}\n\n"
                f"💬 **Type new options (one per line):**\n"
                f"A) New option 1\n"
                f"B) New option 2\n"
                f"C) New option 3\n"
                f"D) New option 4"
            )
        elif field == "answer":
            current_answer = current_question.get("correct_answer", 
                           current_question.get("answer_text", 
                           current_question.get("answer", "No answer")))
            await message.reply(
                f"📝 **Update Correct Answer**\n\n"
                f"**Current Answer:** {current_answer}\n\n"
                f"💬 **Type the new correct answer:**"
            )
    
    elif step == "new_value":
        # User sent new value for the field
        field_to_update = update_session["field_to_update"]
        set_name = update_session["set_name"]
        question_index = update_session["question_index"]
        current_question = update_session["current_question"]
        
        # Update the specific field
        if field_to_update == "question":
            current_question["question"] = text
        elif field_to_update == "options":
            # Parse options from text
            lines = text.strip().split('\n')
            options = []
            for line in lines:
                if ')' in line:
                    # Extract text after the first ')'
                    option_text = line.split(')', 1)[1].strip()
                    if option_text:
                        options.append(option_text)
            
            if len(options) < 2:
                await message.reply("❌ Please provide at least 2 options in format:\nA) Option 1\nB) Option 2")
                return
            
            current_question["options"] = options
        elif field_to_update == "answer":
            current_question["correct_answer"] = text
        
        # Update in database
        try:
            if question_sets is None:
                await message.reply("❌ Database connection error.")
                del update_sessions[user_id]
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await message.reply(f"❌ Question set '{set_name}' not found.")
                del update_sessions[user_id]
                return
            
            questions = current_set.get("questions", [])
            if question_index >= len(questions):
                await message.reply(f"❌ Question {question_index + 1} not found.")
                del update_sessions[user_id]
                return
            
            # Update the question
            questions[question_index] = current_question
            
            # Save to database
            result = question_sets.update_one(
                {"set_name": set_name},
                {"$set": {"questions": questions}}
            )
            
            if result.modified_count > 0:
                await message.reply(
                    f"✅ **Question Updated Successfully!**\n\n"
                    f"**Set:** {set_name}\n"
                    f"**Question:** Q{question_index + 1}\n"
                    f"**Updated Field:** {field_to_update.title()}"
                )
            else:
                await message.reply("❌ Failed to update question. Please try again.")
                
        except Exception as e:
            await message.reply(f"❌ **Error Updating Question**\n\nError: {str(e)}")
        
        # Clear session
        del update_sessions[user_id]
    
    elif step == "new_question":
        # User sent new question content
        await handle_question_update(message, user_id)

async def handle_question_update(message: Message, user_id: int) -> None:
    """Handle question update in update mode"""
    update_session = update_sessions.get(user_id)
    if not update_session:
        await message.reply("❌ No active update session found.")
        return
    
    set_name = update_session["set_name"]
    mode = update_session.get("mode", "full_set")
    text = message.text.strip()
    
    if mode == "single_question":
        # Update single question
        question_index = update_session.get("question_index")
        if question_index is None:
            await message.reply("❌ No question index found in session.")
            del update_sessions[user_id]
            return
        
        # Parse the single question
        parsed_question = parse_question(text)
        
        if not parsed_question or not validate_question(parsed_question):
            await message.reply(
                "❌ **Invalid Question Format**\n\n"
                "Please check the format:\n"
                "```\n"
                "Q) Your question here?\n"
                "A) Option 1\n"
                "B) Option 2\n"
                "C) Option 3\n"
                "D) Option 4\n"
                "Answer: A\n"
                "```"
            )
            return
        
        # Update the specific question in database
        try:
            if question_sets is None:
                await message.reply("❌ Database connection error.")
                del update_sessions[user_id]
                return
            
            current_set = question_sets.find_one({"set_name": set_name})
            if not current_set:
                await message.reply(f"❌ Question set **{set_name}** not found.")
                del update_sessions[user_id]
                return
            
            questions = current_set.get("questions", [])
            if question_index >= len(questions):
                await message.reply(f"❌ Question {question_index + 1} not found.")
                del update_sessions[user_id]
                return
            
            # Replace the question at the specified index
            old_question = questions[question_index]
            questions[question_index] = parsed_question
            
            # Update the database
            result = question_sets.update_one(
                {"set_name": set_name},
                {"$set": {"questions": questions}}
            )
            
            if result.modified_count > 0:
                success_msg = f"✅ **Question Updated Successfully!**\n\n"
                success_msg += f"**Set:** {set_name}\n"
                success_msg += f"**Question {question_index + 1}:** Updated\n"
                success_msg += f"**New Question:** {parsed_question.get('question', '')[:100]}"
                if len(parsed_question.get('question', '')) > 100:
                    success_msg += "..."
                
                await message.reply(success_msg)
            else:
                await message.reply("❌ Failed to update question. Please try again.")
        
        except Exception as e:
            await message.reply(f"❌ Error updating question: {str(e)}")
    
    else:
        # Original full set update logic (kept for backward compatibility)
        # Parse the new questions
        import re
        question_parts = re.split(r'(?=Q\))', text)
        question_parts = [part.strip() for part in question_parts if part.strip()]
        
        if not question_parts or len(question_parts) == 1:
            question_parts = [text]
        
        new_questions = []
        invalid_questions = []
        
        for i, question_text in enumerate(question_parts, 1):
            if not question_text.strip():
                continue
            
            # Parse and validate the question
            parsed_question = parse_question(question_text)
            
            if parsed_question and validate_question(parsed_question):
                new_questions.append(parsed_question)
            else:
                invalid_questions.append(f"Question {i}")
        
        # Update the question set in database
        if not new_questions and not invalid_questions:
            await message.reply("❌ No valid questions found. Please check the format and try again.")
            del update_sessions[user_id]
            return
        
        if new_questions:
            try:
                if question_sets is None:
                    await message.reply("❌ Database connection error.")
                    del update_sessions[user_id]
                    return
                
                # Update the question set
                result = question_sets.update_one(
                    {"set_name": set_name},
                    {"$set": {"questions": new_questions}},
                    upsert=True
                )
                
                if result.modified_count > 0 or result.upserted_id:
                    success_msg = f"✅ **Question Set Updated!**\n\n"
                    success_msg += f"**Set Name:** {set_name}\n"
                    success_msg += f"**New Questions:** {len(new_questions)}\n"
                    
                    if invalid_questions:
                        success_msg += f"**Failed Questions:** {len(invalid_questions)}\n"
                        success_msg += f"**Failed Items:** {', '.join(invalid_questions)}\n\n"
                        success_msg += "Please check the format of failed questions and update again if needed."
                    
                    await message.reply(success_msg)
                else:
                    await message.reply("❌ Failed to update question set. Please try again.")
            
            except Exception as e:
                await message.reply(f"❌ Error updating question set: {str(e)}")
        
        else:
            error_msg = f"❌ **No Valid Questions Found**\n\n"
            error_msg += f"All {len(invalid_questions)} questions had formatting errors.\n\n"
            error_msg += "Please check the format:\n"
            error_msg += "```\n"
            error_msg += "Q) Your question here?\n"
            error_msg += "A) Option 1\n"
            error_msg += "B) Option 2\n"
            error_msg += "C) Option 3\n"
            error_msg += "D) Option 4\n"
            error_msg += "Answer: A\n"
            error_msg += "```"
            await message.reply(error_msg)
    
    # Clear update session
    del update_sessions[user_id]

async def handle_question_upload(message: Message, upload_session: Dict[str, Any]) -> None:
    """Handle question upload in upload mode"""
    text = message.text.strip()
    added = 0
    failed_questions = []
    
    # Split by "Q)" to separate multiple questions
    # First, let's try to find individual questions
    import re
    
    # Split the text by Q) pattern, but keep the Q) in each part
    question_parts = re.split(r'(?=Q\))', text)
    question_parts = [part.strip() for part in question_parts if part.strip()]
    
    # If no Q) found, treat the whole text as one question
    if not question_parts or len(question_parts) == 1:
        question_parts = [text]
    
    for i, question_text in enumerate(question_parts, 1):
        if not question_text.strip():
            continue
        
        # Check character limit (5000 characters max)
        if len(question_text) > 5000:
            failed_questions.append({
                "number": i,
                "text": question_text[:200] + "...",
                "reason": f"Too long ({len(question_text)} chars, max 5000)"
            })
            continue
            
        parsed_question = parse_question(question_text)
        if parsed_question and validate_question(parsed_question):
            upload_session["questions"].append(parsed_question)
            added += 1
        else:
            failed_questions.append({
                "number": i,
                "text": question_text[:200] + ("..." if len(question_text) > 200 else ""),
                "reason": "Invalid format"
            })
    
    # Build response
    response = ""
    
    if added > 0:
        response = f"✅ **Successfully added {added} question(s)!**\n"
        response += f"📊 **Total questions in set:** {len(upload_session['questions'])}\n\n"
    
    if failed_questions:
        response += f"❌ **{len(failed_questions)} question(s) failed to upload:**\n\n"
        
        for failed in failed_questions:
            response += f"**Question {failed['number']}:** {failed['reason']}\n"
            response += f"```\n{failed['text']}\n```\n\n"
        
        response += "**📝 Correct formats:**\n\n"
        response += "**Format 1:**\n"
        response += "`Q) Your question here?`\n"
        response += "`A) Option 1`\n"
        response += "`B) Option 2`\n"
        response += "`C) Option 3`\n"
        response += "`D) Option 4`\n"
        response += "`Answer: A`\n\n"
        response += "**Format 2:**\n"
        response += "`Q: Question? || A) Opt1 || B) Opt2 || C) Opt3 || D) Opt4 || Answer: A`\n\n"
        response += "**💡 Tips:**\n"
        response += "• Maximum 5000 characters per question\n"
        response += "• Use exact format as shown above\n"
        response += "• Make sure Answer: matches one of the options\n"
    
    if added == 0 and not failed_questions:
        response = (
            "❌ **No questions found in your message.**\n\n"
            "Please use the correct format:\n\n"
            "**Format:**\n"
            "`Q) Your question?`\n"
            "`A) Option 1`\n"
            "`B) Option 2`\n"
            "`C) Option 3`\n"
            "`D) Option 4`\n"
            "`Answer: A`"
        )
    
    if added > 0:
        response += "\n📤 **Send more questions** or use `/save` to finish uploading."
    
    await message.reply(response)

async def handle_quiz_answer(client: Client, message: Message, session: Dict[str, Any]) -> None:
    """Handle quiz answer in quiz mode"""
    user_id = message.from_user.id
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    idx = session["current_index"]
    
    if not qset or idx >= len(qset["questions"]):
        await message.reply("❌ Quiz session error. Please start again with `/quiz <set_name>`")
        clear_user_session(user_id)
        return
    
    current_question = qset["questions"][idx]
    user_input = message.text.strip()
    correct_answer = current_question["answer"].upper()
    correct_answer_text = current_question.get("answer_text", current_question["options"][correct_answer])
    
    # Determine valid answer options based on available options
    valid_options = list(current_question["options"].keys())
    
    # Basic validation - check if it's a single letter or some text
    if len(user_input) == 1 and user_input.upper() not in valid_options:
        valid_options_str = "/".join(valid_options)
        await message.reply(f"❌ Please send a valid option ({valid_options_str}) or type the full answer text.")
        return
    
    # Check if answer is correct using the new flexible checker
    is_correct = check_answer(user_input, correct_answer, correct_answer_text, current_question["options"])
    
    if is_correct:
        session["correct"] += 1
        response = "✅ **Correct!**"
    else:
        session["wrong"] += 1
        correct_option_text = current_question["options"][correct_answer]
        response = f"❌ **Wrong!**\nCorrect answer: **{correct_answer}) {correct_option_text}**"
    
    # Move to next question
    session["current_index"] += 1
    
    # Check if quiz is finished
    if session["current_index"] < len(qset["questions"]):
        # More questions remaining
        save_user_session(user_id, set_name, session["current_index"], session["correct"], session["wrong"])
        await message.reply(response)
        await send_question(client, message, user_id)
    else:
        # Quiz finished
        total = session["correct"] + session["wrong"]
        percentage = (session["correct"] / total * 100) if total > 0 else 0
        
        final_response = (
            f"{response}\n\n"
            f"🎊 **Quiz '{set_name}' completed!**\n\n"
            f"📊 **Results:**\n"
            f"✅ Correct: {session['correct']}\n"
            f"❌ Wrong: {session['wrong']}\n"
            f"📈 Score: {percentage:.1f}%\n"
            f"📝 Total: {total} questions\n\n"
        )
        
        # Add performance message
        if percentage >= 90:
            final_response += "🏆 Excellent work! Outstanding performance!"
        elif percentage >= 70:
            final_response += "👏 Great job! Well done!"
        elif percentage >= 50:
            final_response += "👍 Good effort! Keep practicing!"
        else:
            final_response += "💪 Don't give up! Practice makes perfect!"
        
        await message.reply(final_response)
        clear_user_session(user_id)

async def send_question(client: Client, message: Message, user_id: int) -> None:
    """Send the current question to the user with inline keyboard"""
    session = get_user_session(user_id)
    if not session:
        return
    
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    idx = session["current_index"]
    
    if not qset or idx >= len(qset["questions"]):
        return
    
    current_question = qset["questions"][idx]
    total_questions = len(qset["questions"])
    
    # Create question text without "Send your answer" part
    question_text = (
        f"Q{idx + 1}: {current_question['q']}\n\n"
        f"A) {current_question['options']['A']}\n"
        f"B) {current_question['options']['B']}\n"
        f"C) {current_question['options']['C']}\n"
    )
    
    if 'D' in current_question['options']:
        question_text += f"D) {current_question['options']['D']}\n"
    
    progress_text = f"📍 Question {idx + 1} of {total_questions}\n\n"
    
    # Create inline keyboard with answer options
    keyboard_buttons = [
        [
            InlineKeyboardButton("🅰️ A", callback_data=f"answer_{user_id}_A"),
            InlineKeyboardButton("🅱️ B", callback_data=f"answer_{user_id}_B"),
        ],
        [
            InlineKeyboardButton("🅲 C", callback_data=f"answer_{user_id}_C"),
        ]
    ]
    
    # Add D option if it exists
    if 'D' in current_question['options']:
        keyboard_buttons[1].append(InlineKeyboardButton("🅳 D", callback_data=f"answer_{user_id}_D"))
    
    # Add cancel button
    keyboard_buttons.append([InlineKeyboardButton("❌ Cancel Quiz", callback_data=f"cancel_{user_id}")])
    
    keyboard = InlineKeyboardMarkup(keyboard_buttons)
    
    await message.reply(
        progress_text + question_text + "\n💡 **Click on your answer below:**",
        reply_markup=keyboard
    )

async def process_answer(client: Client, callback_query: CallbackQuery, user_id: int, user_answer: str) -> None:
    """Process the user's answer from inline keyboard"""
    session = get_user_session(user_id)
    if not session:
        await callback_query.answer("❌ No active quiz session.", show_alert=True)
        return
    
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    idx = session["current_index"]
    
    if not qset or idx >= len(qset["questions"]):
        await callback_query.answer("❌ Quiz session error.", show_alert=True)
        clear_user_session(user_id)
        return
    
    current_question = qset["questions"][idx]
    correct_answer = current_question["answer"].upper()
    correct_answer_text = current_question.get("answer_text", current_question["options"][correct_answer])
    
    # Check if answer is correct
    is_correct = user_answer.upper() == correct_answer.upper()
    
    if is_correct:
        session["correct"] += 1
        # Green circle for correct answer
        response = f"✅ **Correct!** 🟢\n\nYour answer: **{user_answer}**"
        await callback_query.answer("✅ Correct!", show_alert=False)
    else:
        session["wrong"] += 1
        correct_option_text = current_question["options"][correct_answer]
        # Red circle for wrong answer
        response = f"❌ **Wrong!** 🔴\n\nYour answer: **{user_answer}**\nCorrect answer: **{correct_answer}) {correct_option_text}**"
        await callback_query.answer("❌ Wrong answer!", show_alert=False)
    
    # Move to next question
    session["current_index"] += 1
    
    # Check if quiz is finished
    if session["current_index"] < len(qset["questions"]):
        # More questions remaining
        save_user_session(user_id, set_name, session["current_index"], session["correct"], session["wrong"])
        # Edit the message to show result and send next question
        await callback_query.edit_message_text(response)
        # Send next question in a new message
        await send_question_callback(client, callback_query, user_id)
    else:
        # Quiz finished
        total = session["correct"] + session["wrong"]
        percentage = (session["correct"] / total * 100) if total > 0 else 0
        
        final_response = (
            f"{response}\n\n"
            f"🎊 **Quiz '{set_name}' completed!**\n\n"
            f"📊 **Results:**\n"
            f"✅ Correct: {session['correct']}\n"
            f"❌ Wrong: {session['wrong']}\n"
            f"📈 Score: {percentage:.1f}%\n"
            f"📝 Total: {total} questions\n\n"
        )
        
        # Add performance message
        if percentage >= 90:
            final_response += "🏆 Excellent work! Outstanding performance!"
        elif percentage >= 70:
            final_response += "👏 Great job! Well done!"
        elif percentage >= 50:
            final_response += "👍 Good effort! Keep practicing!"
        else:
            final_response += "💪 Don't give up! Practice makes perfect!"
        
        await callback_query.edit_message_text(final_response)
        clear_user_session(user_id)

async def send_question_callback(client: Client, callback_query: CallbackQuery, user_id: int) -> None:
    """Send next question after callback query"""
    session = get_user_session(user_id)
    if not session:
        return
    
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    idx = session["current_index"]
    
    if not qset or idx >= len(qset["questions"]):
        return
    
    current_question = qset["questions"][idx]
    total_questions = len(qset["questions"])
    
    # Create question text
    question_text = (
        f"Q{idx + 1}: {current_question['q']}\n\n"
        f"A) {current_question['options']['A']}\n"
        f"B) {current_question['options']['B']}\n"
        f"C) {current_question['options']['C']}\n"
    )
    
    if 'D' in current_question['options']:
        question_text += f"D) {current_question['options']['D']}\n"
    
    progress_text = f"📍 Question {idx + 1} of {total_questions}\n\n"
    
    # Create inline keyboard
    keyboard_buttons = [
        [
            InlineKeyboardButton("🅰️ A", callback_data=f"answer_{user_id}_A"),
            InlineKeyboardButton("🅱️ B", callback_data=f"answer_{user_id}_B"),
        ],
        [
            InlineKeyboardButton("🅲 C", callback_data=f"answer_{user_id}_C"),
        ]
    ]
    
    if 'D' in current_question['options']:
        keyboard_buttons[1].append(InlineKeyboardButton("🅳 D", callback_data=f"answer_{user_id}_D"))
    
    keyboard_buttons.append([InlineKeyboardButton("❌ Cancel Quiz", callback_data=f"cancel_{user_id}")])
    keyboard = InlineKeyboardMarkup(keyboard_buttons)
    
    await callback_query.message.reply(
        progress_text + question_text + "\n💡 **Click on your answer below:**",
        reply_markup=keyboard
    )

async def broadcast_question_to_group(client: Client, message: Message, set_name: str, question_index: int) -> None:
    """Broadcast question to the group for everyone to answer"""
    qset = get_question_set(set_name)
    
    if not qset or question_index >= len(qset["questions"]):
        await message.reply("❌ Question not found.")
        return
    
    current_question = qset["questions"][question_index]
    total_questions = len(qset["questions"])
    
    # Create question text
    question_text = (
        f"❓ **Question {question_index + 1} of {total_questions}**\n\n"
        f"**{current_question['q']}**\n\n"
        f"🅰️ {current_question['options']['A']}\n"
        f"🅱️ {current_question['options']['B']}\n"
        f"🅲️ {current_question['options']['C']}\n"
    )
    
    if 'D' in current_question['options']:
        question_text += f"🅳️ {current_question['options']['D']}\n"
    
    question_text += f"\n💡 **Answer by clicking buttons below or typing A/B/C/D or the full answer!**"
    
    # Create inline keyboard for group answers - no user-specific callback data
    keyboard_buttons = [
        [
            InlineKeyboardButton("🅰️ A", callback_data=f"group_answer_{message.chat.id}_{question_index}_A"),
            InlineKeyboardButton("🅱️ B", callback_data=f"group_answer_{message.chat.id}_{question_index}_B"),
        ],
        [
            InlineKeyboardButton("🅲️ C", callback_data=f"group_answer_{message.chat.id}_{question_index}_C"),
        ]
    ]
    
    if 'D' in current_question['options']:
        keyboard_buttons[1].append(InlineKeyboardButton("🅳️ D", callback_data=f"group_answer_{message.chat.id}_{question_index}_D"))
    
    keyboard = InlineKeyboardMarkup(keyboard_buttons)
    
    await message.reply(question_text, reply_markup=keyboard)

async def handle_group_answer(client: Client, callback_query: CallbackQuery, user_id: int, chat_id: int, question_index: int, user_answer: str) -> None:
    """Handle answer from group quiz"""
    # Get or create user session for this chat
    session = get_user_session_with_chat(user_id, chat_id)
    
    # If no session exists, user is joining the quiz mid-way
    if not session:
        # Find out what quiz is running (look for any active session in this chat)
        # For now, we'll try to get quiz info from the question index and create a session
        if user_sessions is not None:
            # Try to find any active session in this chat to get set_name
            sample_session = user_sessions.find_one({"chat_id": chat_id})
            if sample_session:
                set_name = sample_session["set_name"]
                # Create new session for this user
                save_user_session_with_chat(user_id, chat_id, set_name, question_index, 0, 0)
                session = get_user_session_with_chat(user_id, chat_id)
            else:
                await callback_query.answer("❌ No active quiz found in this chat!", show_alert=True)
                return
    
    # Double check session is not None after potential creation
    if not session:
        await callback_query.answer("❌ Could not create session!", show_alert=True)
        return
    
    # Check if user is on the right question
    if session["current_index"] != question_index:
        await callback_query.answer("❌ You're on a different question! Check your DMs for your current question.", show_alert=True)
        return
    
    # Process the answer
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    
    if not qset or question_index >= len(qset["questions"]):
        await callback_query.answer("❌ Question not found!", show_alert=True)
        return
    
    current_question = qset["questions"][question_index]
    correct_answer = current_question["answer"].upper()
    is_correct = check_answer(user_answer, correct_answer, current_question.get("answer_text", ""), current_question["options"])
    
    # Update session
    if is_correct:
        session["correct"] += 1
        feedback = "✅ Correct!"
        emoji = "🟢"
    else:
        session["wrong"] += 1
        correct_option_text = current_question["options"][correct_answer]
        feedback = f"❌ Wrong! Correct: {correct_answer}) {correct_option_text}"
        emoji = "🔴"
    
    # Add answer to tracking
    add_answer_to_session(user_id, current_question["q"], user_answer, is_correct, f"{correct_answer}) {current_question['options'][correct_answer]}")
    
    # Move to next question
    session["current_index"] += 1
    
    # Send ephemeral feedback
    await callback_query.answer(f"{feedback} {emoji}", show_alert=True)
    
    # Check if quiz is finished
    if session["current_index"] >= len(qset["questions"]):
        # Send final summary in group with mention
        await send_final_summary_to_group(client, chat_id, user_id, session)
        # Clear session
        clear_user_session_with_chat(user_id, chat_id)
    else:
        # Save updated session
        save_user_session_with_chat(user_id, chat_id, set_name, session["current_index"], session["correct"], session["wrong"], session.get("answers_list", []))
        # Schedule next question with delay
        await schedule_next_group_question(client, chat_id, set_name, session["current_index"])

async def handle_personal_answer(client: Client, callback_query: CallbackQuery, user_id: int, chat_id: int, question_index: int, user_answer: str) -> None:
    """Handle answer from personal DM"""
    session = get_user_session_with_chat(user_id, chat_id)
    
    if not session:
        await callback_query.answer("❌ No active quiz session!", show_alert=True)
        return
    
    # Check if user is on the right question
    if session["current_index"] != question_index:
        await callback_query.answer("❌ This is not your current question!", show_alert=True)
        return
    
    # Process the answer (same logic as group answer)
    set_name = session["set_name"]
    qset = get_question_set(set_name)
    
    if not qset or question_index >= len(qset["questions"]):
        await callback_query.answer("❌ Question not found!", show_alert=True)
        return
    
    current_question = qset["questions"][question_index]
    correct_answer = current_question["answer"].upper()
    is_correct = check_answer(user_answer, correct_answer, current_question.get("answer_text", ""), current_question["options"])
    
    # Update session counters
    if is_correct:
        session["correct"] += 1
        feedback = "✅ Correct!"
        emoji = "🟢"
    else:
        session["wrong"] += 1
        correct_option_text = current_question["options"][correct_answer]
        feedback = f"❌ Wrong! Correct: {correct_answer}) {correct_option_text}"
        emoji = "🔴"
    
    # Add answer to tracking
    add_answer_to_session(user_id, current_question["q"], user_answer, is_correct, f"{correct_answer}) {current_question['options'][correct_answer]}")
    
    # Move to next question
    session["current_index"] += 1
    
    # Edit message to show result
    await callback_query.edit_message_text(f"{feedback} {emoji}")
    
    # Check if quiz is finished
    if session["current_index"] >= len(qset["questions"]):
        # Send final summary
        await send_final_summary(client, user_id, session)
        # Clear session
        clear_user_session_with_chat(user_id, chat_id)
    else:
        # Save updated session
        answers_list = session.get("answers_list", [])
        save_user_session_with_chat(user_id, chat_id, set_name, session["current_index"], session["correct"], session["wrong"], answers_list)
        # Next question will be sent automatically by the quiz system

async def send_final_summary(client: Client, user_id: int, session: Dict[str, Any]) -> None:
    """Send detailed final summary to user"""
    total = session["correct"] + session["wrong"]
    percentage = (session["correct"] / total * 100) if total > 0 else 0
    
    summary_text = (
        f"🎊 **Quiz '{session['set_name']}' Completed!**\n\n"
        f"📊 **Final Results:**\n"
        f"✅ Correct: {session['correct']}\n"
        f"❌ Wrong: {session['wrong']}\n"
        f"📈 Score: {percentage:.1f}%\n"
        f"📝 Total: {total} questions\n\n"
    )
    
    # Add performance message
    if percentage >= 90:
        summary_text += "🏆 Excellent work! Outstanding performance!\n\n"
    elif percentage >= 70:
        summary_text += "👏 Great job! Well done!\n\n"
    elif percentage >= 50:
        summary_text += "👍 Good effort! Keep practicing!\n\n"
    else:
        summary_text += "💪 Don't give up! Practice makes perfect!\n\n"
    
    # Add question-wise breakdown
    answers_list = session.get("answers_list", [])
    if answers_list:
        summary_text += "📋 **Question-wise Breakdown:**\n\n"
        for i, answer in enumerate(answers_list[-total:], 1):  # Get last 'total' answers
            status = "✅" if answer["correct"] else "❌"
            summary_text += f"{i}. {status} **Q:** {answer['question'][:50]}{'...' if len(answer['question']) > 50 else ''}\n"
            summary_text += f"   **Your answer:** {answer['user_answer']}\n"
            if not answer["correct"]:
                summary_text += f"   **Correct answer:** {answer['correct_answer']}\n"
            summary_text += "\n"
    
    try:
        await client.send_message(user_id, summary_text)
    except Exception as e:
        print(f"Failed to send summary to user {user_id}: {e}")

async def handle_group_text_answer(client: Client, message: Message, user_id: int, chat_id: int, session: Dict[str, Any]) -> None:
    """Handle text answer in group quiz"""
    user_input = message.text.strip()
    set_name = session["set_name"]
    current_index = session["current_index"]
    
    qset = get_question_set(set_name)
    if not qset or current_index >= len(qset["questions"]):
        return
    
    current_question = qset["questions"][current_index]
    correct_answer = current_question["answer"].upper()
    is_correct = check_answer(user_input, correct_answer, current_question.get("answer_text", ""), current_question["options"])
    
    # Update session
    if is_correct:
        session["correct"] += 1
        feedback = "✅ Correct!"
        emoji = "🟢"
    else:
        session["wrong"] += 1
        correct_option_text = current_question["options"][correct_answer]
        feedback = f"❌ Wrong! Correct: {correct_answer}) {correct_option_text}"
        emoji = "🔴"
    
    # Add answer to tracking
    add_answer_to_session(user_id, current_question["q"], user_input, is_correct, f"{correct_answer}) {current_question['options'][correct_answer]}")
    
    # Move to next question
    session["current_index"] += 1
    
    # Send feedback in group with mention
    username = message.from_user.username or message.from_user.first_name
    await message.reply(f"@{username}: {feedback} {emoji}")
    
    # Check if quiz is finished
    if session["current_index"] >= len(qset["questions"]):
        # Send final summary in group with mention
        await send_final_summary_to_group(client, chat_id, user_id, session)
        # Clear session
        clear_user_session_with_chat(user_id, chat_id)
    else:
        # Save updated session
        answers_list = session.get("answers_list", [])
        save_user_session_with_chat(user_id, chat_id, set_name, session["current_index"], session["correct"], session["wrong"], answers_list)
        # Schedule next question with delay
        await schedule_next_group_question(client, chat_id, set_name, session["current_index"])

async def send_final_summary_to_group(client: Client, chat_id: int, user_id: int, session: Dict[str, Any]) -> None:
    """Send final summary to group with user mention"""
    total = session["correct"] + session["wrong"]
    percentage = (session["correct"] / total * 100) if total > 0 else 0
    
    # Get user info
    try:
        users = await client.get_users(user_id)
        user = users[0] if isinstance(users, list) else users
        user_mention = f"@{user.username}" if user.username else user.first_name
    except:
        user_mention = f"User {user_id}"
    
    summary_text = (
        f"🎊 **{user_mention} completed quiz '{session['set_name']}'!**\n\n"
        f"📊 **Results:**\n"
        f"✅ Correct: {session['correct']}\n"
        f"❌ Wrong: {session['wrong']}\n"
        f"📈 Score: {percentage:.1f}%\n"
        f"📝 Total: {total} questions\n\n"
    )
    
    # Add performance message
    if percentage >= 90:
        summary_text += "🏆 Excellent work! Outstanding performance!"
    elif percentage >= 70:
        summary_text += "👏 Great job! Well done!"
    elif percentage >= 50:
        summary_text += "👍 Good effort! Keep practicing!"
    else:
        summary_text += "💪 Don't give up! Practice makes perfect!"
    
    await client.send_message(chat_id, summary_text)

async def schedule_next_group_question(client: Client, chat_id: int, set_name: str, question_index: int) -> None:
    """Schedule next question to be posted with time delay"""
    import asyncio
    
    delay = get_group_delay(chat_id)
    
    # Wait for the specified delay
    await asyncio.sleep(delay)
    
    # Post next question using poll system
    await send_collective_question(client, chat_id, set_name, question_index)

async def send_collective_question(client: Client, chat_id: int, set_name: str, question_index: int) -> None:
    """Send collective question using modular polls system"""
    from polls.questions import send_inline_question, get_current_session_id
    from polls.leaderboard import format_quiz_leaderboard_from_db
    
    qset = get_question_set(set_name)
    
    if not qset or question_index >= len(qset["questions"]):
        # Quiz completed - show final leaderboard
        session = get_group_quiz_session(chat_id)
        total_questions = session.get("total_questions", 0) if session else 0
        
        # Get current session ID for filtering leaderboard
        current_session_id = get_current_session_id(chat_id, set_name)
        leaderboard_text = await format_quiz_leaderboard_from_db(chat_id, set_name, total_questions, current_session_id)
        await client.send_message(chat_id, leaderboard_text)
        
        clear_group_quiz_session(chat_id)
        return
    
    current_question = qset["questions"][question_index]
    total_questions = len(qset["questions"])
    delay = get_group_delay(chat_id)
    
    # Prepare poll options and correct answer index
    options = [
        current_question['options']['A'],
        current_question['options']['B'], 
        current_question['options']['C']
    ]
    
    # Add D option if it exists
    if 'D' in current_question['options']:
        options.append(current_question['options']['D'])
    
    # Find correct answer index (0-based)
    correct_answer_letter = current_question["answer"].upper()
    correct_answer_index = ord(correct_answer_letter) - ord('A')  # A=0, B=1, C=2, D=3
    
    # Use modular inline keyboard sender
    question_message = await send_inline_question(
        client=client,
        chat_id=chat_id,
        set_name=set_name,
        question_index=question_index,
        question_text=current_question['q'],
        options=options,
        correct_answer_index=correct_answer_index
    )
    
    if question_message:
        # Question sent successfully - schedule next question after delay
        import asyncio
        await asyncio.sleep(delay)  # Wait for delay period
        await proceed_to_next_question(client, chat_id, set_name, question_index)
    else:
        # Fallback if poll fails
        await client.send_message(
            chat_id=chat_id,
            text="❌ Failed to send poll. Moving to next question..."
        )
        await proceed_to_next_question(client, chat_id, set_name, question_index)

async def proceed_to_next_question(client: Client, chat_id: int, set_name: str, current_question_index: int) -> None:
    """Move to the next question or end quiz"""
    session = get_group_quiz_session(chat_id)
    if not session:
        return
    
    next_question = current_question_index + 1
    if next_question < session["total_questions"]:
        session["current_question"] = next_question
        await send_collective_question(client, chat_id, set_name, next_question)
    else:
        await show_final_group_stats(client, chat_id)
        clear_group_quiz_session(chat_id)

async def show_question_results(client: Client, chat_id: int, set_name: str, question_index: int) -> None:
    """Show additional context after poll closes (polls show results automatically)"""
    qset = get_question_set(set_name)
    if not qset:
        return
        
    current_question = qset["questions"][question_index]
    correct_answer = current_question["answer"].upper()
    
    # Get all answers for this question  
    answers = get_group_question_answers(chat_id, question_index)
    
    # Since Telegram quiz polls automatically show correct/wrong status,
    # we only need to show a summary message
    total_participants = len(answers)
    if total_participants == 0:
        summary_msg = f"⏰ **Question {question_index + 1} completed!**\nNo participants answered this question."
    else:
        correct_count = sum(1 for answer in answers.values() if answer.upper() == correct_answer)
        wrong_count = total_participants - correct_count
        
        summary_msg = (
            f"📊 **Question {question_index + 1} Summary:**\n"
            f"👥 Participants: {total_participants}\n"
            f"✅ Correct: {correct_count}\n"
            f"❌ Wrong: {wrong_count}\n"
            f"📈 Success Rate: {(correct_count/total_participants*100):.1f}%"
        )
    
    await client.send_message(chat_id, summary_msg)
    
    # Note: Moving to next question is now handled by proceed_to_next_question function

def clean_mongodb_quiz_sessions(chat_id: int) -> None:
    """Clean up MongoDB user session data for this chat after quiz completion"""
    try:
        if user_sessions is not None:
            # Delete all user sessions for this specific chat
            user_sessions.delete_many({"chat_id": chat_id})
    except Exception:
        pass  # Silent cleanup

async def show_final_group_stats(client: Client, chat_id: int) -> None:
    """Show final quiz leaderboard using modular system"""
    from polls.leaderboard import format_quiz_leaderboard_from_db
    from polls.questions import clear_question_data, get_current_session_id
    
    session = get_group_quiz_session(chat_id)
    if not session:
        return
    
    set_name = session["set_name"]
    total_questions = session.get("total_questions", 0)
    
    # Wait a moment for any pending poll answers to be processed
    import asyncio
    await asyncio.sleep(2)
    
    # Get current session ID and formatted leaderboard from MongoDB
    current_session_id = get_current_session_id(chat_id, set_name)
    leaderboard_text = await format_quiz_leaderboard_from_db(chat_id, set_name, total_questions, current_session_id)
    
    # Send the leaderboard
    await client.send_message(chat_id, leaderboard_text)
    
    # Clear question data
    clear_question_data(chat_id)
    
    # Clean up MongoDB user session data for this chat
    clean_mongodb_quiz_sessions(chat_id)

# Function definition for collective text answer handling
async def handle_collective_text_answer(client: Client, message: Message) -> None:
    """Handle text answers for collective group quiz"""
    if not message.from_user:
        return
    
    chat_id = message.chat.id
    user_id = message.from_user.id
    text = message.text.strip().upper()
    
    # Check if it's a valid answer (A, B, C, or D)
    if text not in ["A", "B", "C", "D"]:
        return
    
    # Check if there's an active collective quiz
    session = get_group_quiz_session(chat_id)
    if not session or not session.get("active"):
        return
    
    current_question_index = session["current_question"]
    
    # Check if user already answered this question
    existing_answers = get_group_question_answers(chat_id, current_question_index)
    if user_id in existing_answers:
        await message.reply(f"✅ You already answered: {existing_answers[user_id]}")
        return
    
    # Add the answer
    add_group_answer(chat_id, current_question_index, user_id, text)
    
    # Also update leaderboard for text-based answers
    try:
        # Get correct answer for this question
        qset = get_question_set(session["set_name"])
        if qset and current_question_index < len(qset["questions"]):
            current_question = qset["questions"][current_question_index]
            correct_answer = current_question.get("answer", "A").upper().strip()
            
            # Remove any extra text from correct answer (e.g., "A. Option text" -> "A")
            if "." in correct_answer:
                correct_answer = correct_answer.split(".")[0].strip()
            
            is_correct = (text == correct_answer)
            
            # Get username
            try:
                username = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name or f"User{user_id}"
            except:
                username = f"User{user_id}"
            
            # Save quiz answer to MongoDB with session_id
            from db import save_quiz_answer
            session_id = session.get("session_id")  # Get session_id from quiz session
            await save_quiz_answer(chat_id, user_id, username, session["set_name"], 
                                 session.get("current_question", 0) + 1, text, 
                                 f"{correct_answer}) {current_question['options'][correct_answer]}", 
                                 is_correct, session_id)
    except Exception:
        pass  # Silent error handling for leaderboard update
    
    # Get user info for confirmation
    try:
        user_name = f"@{message.from_user.username}" if message.from_user.username else message.from_user.first_name
    except:
        user_name = f"User {user_id}"
    
    await message.reply(f"✅ {user_name} answered: {text}")

# Old poll functions removed - now handled by polls/ module
