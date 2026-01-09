"""
Questions module for InlineKeyboard functionality
Handles sending quiz questions with InlineKeyboard buttons [A], [B], [C], [D]
"""

import asyncio
import logging
import uuid
from typing import Dict, Any, Optional
from pyrogram.client import Client
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

# Setup logger
logger = logging.getLogger(__name__)

# In-memory storage for active quiz questions tracking
active_questions: Dict[str, Dict[str, Any]] = {}

# Session tracking for each chat+set combination
active_sessions: Dict[str, str] = {}  # key: "chat_id_set_name", value: session_id


def get_or_create_session_id(chat_id: int, set_name: str) -> str:
    """Get existing session ID or create new one for this chat+set combination"""
    session_key = f"{chat_id}_{set_name}"
    if session_key not in active_sessions:
        active_sessions[session_key] = str(uuid.uuid4())
    return active_sessions[session_key]


def get_current_session_id(chat_id: int, set_name: str) -> Optional[str]:
    """Get current session ID without creating new one"""
    session_key = f"{chat_id}_{set_name}"
    return active_sessions.get(session_key)


async def send_inline_question(client: Client, chat_id: int, set_name: str, question_index: int, 
                             question_text: str, options: list, correct_answer_index: int) -> Optional[Message]:
    """
    Send a quiz question with InlineKeyboard buttons [A], [B], [C], [D]
    
    Args:
        client: Pyrogram client instance
        chat_id: Target group chat ID
        set_name: Name of the quiz set
        question_index: Current question index (0-based)
        question_text: The question text to display
        options: List of answer options
        correct_answer_index: Index of correct answer (0-based)
        
    Returns:
        Message object if successful, None if failed
    """
    try:
        # Get or create session ID for this quiz
        session_id = get_or_create_session_id(chat_id, set_name)
        
        # Format question with options
        formatted_question = f"**Q{question_index + 1}. {question_text}**\n\n"
        
        option_letters = ['A', 'B', 'C', 'D']
        for i, option in enumerate(options[:4]):  # Limit to 4 options
            formatted_question += f"**{option_letters[i]})** {option}\n"
        
        # Create inline keyboard with [A], [B], [C], [D] buttons
        keyboard = []
        buttons_row = []
        
        for i, letter in enumerate(option_letters[:len(options)]):
            callback_data = f"answer_{set_name}_{question_index + 1}_{letter}_{chat_id}"
            buttons_row.append(InlineKeyboardButton(letter, callback_data=callback_data))
        
        keyboard.append(buttons_row)
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        # Send question message with inline keyboard
        question_message = await client.send_message(
            chat_id=chat_id,
            text=formatted_question,
            reply_markup=reply_markup
        )
        
        # Store question info for answer tracking
        if question_message:
            question_key = f"{chat_id}_{set_name}_{question_index + 1}"
            active_questions[question_key] = {
                'chat_id': chat_id,
                'set_name': set_name,
                'question_no': question_index + 1,
                'question_text': question_text,
                'correct_answer_index': correct_answer_index,
                'correct_answer_letter': option_letters[correct_answer_index],
                'options': options,
                'message_id': question_message.id,
                'start_time': asyncio.get_event_loop().time(),
                'session_id': session_id
            }
            
            logger.info(f"✅ Sent Q{question_index + 1} in {set_name}")
        
        return question_message
        
    except Exception as e:
        logger.error(f"❌ Error sending inline question: {e}")
        return None


def get_active_question_info(question_key: str) -> Optional[Dict[str, Any]]:
    """Get information about an active question"""
    return active_questions.get(question_key)


def get_question_key(chat_id: int, set_name: str, question_no: int) -> str:
    """Generate question key for tracking"""
    return f"{chat_id}_{set_name}_{question_no}"


def clear_question_data(chat_id: int, set_name: Optional[str] = None) -> None:
    """Clear question data for a specific chat or chat+set and start new session"""
    questions_to_remove = []
    sessions_to_remove = []
    
    for question_key, question_info in active_questions.items():
        if set_name:
            # Clear specific set in chat
            if (question_info.get('chat_id') == chat_id and 
                question_info.get('set_name') == set_name):
                questions_to_remove.append(question_key)
        else:
            # Clear all questions in chat
            if question_info.get('chat_id') == chat_id:
                questions_to_remove.append(question_key)
    
    # Clear corresponding sessions
    for session_key in list(active_sessions.keys()):
        if set_name:
            # Clear specific session
            if session_key == f"{chat_id}_{set_name}":
                sessions_to_remove.append(session_key)
        else:
            # Clear all sessions for this chat
            if session_key.startswith(f"{chat_id}_"):
                sessions_to_remove.append(session_key)
    
    # Remove questions and sessions
    for question_key in questions_to_remove:
        if question_key in active_questions:
            del active_questions[question_key]
            
    for session_key in sessions_to_remove:
        if session_key in active_sessions:
            del active_sessions[session_key]
    
    logger.info(f"🧹 Cleared question data for chat {chat_id}" + 
                (f" set {set_name}" if set_name else ""))
