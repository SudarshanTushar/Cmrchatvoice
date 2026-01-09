"""
Answers module for InlineKeyboard functionality
Handles receiving callback queries from InlineKeyboard buttons, checking correctness, saving to MongoDB
"""

import logging
from typing import Dict, Any, Optional
from datetime import datetime
from pyrogram.client import Client
from pyrogram.types import CallbackQuery
from .questions import get_active_question_info, get_question_key

# Setup logger
logger = logging.getLogger(__name__)


async def handle_callback_query(client: Client, callback_query: CallbackQuery) -> None:
    """
    Handle callback queries from InlineKeyboard buttons
    
    Args:
        client: Pyrogram client instance
        callback_query: CallbackQuery from InlineKeyboard button press
    """
    try:
        # Parse callback data: "answer_{set_name}_{question_no}_{letter}_{chat_id}"
        callback_data = str(callback_query.data) if callback_query.data else ""
        
        if not callback_data.startswith("answer_"):
            return
        
        # Split callback data
        parts = callback_data.split("_")
        if len(parts) < 5:
            await callback_query.answer("❌ Invalid answer format!", show_alert=True)
            return
        
        # Parse from the end since set_name can contain underscores
        # Format: answer_{set_name}_{question_no}_{letter}_{chat_id}
        chat_id = int(parts[-1])
        user_answer_letter = str(parts[-2])
        question_no = int(parts[-3])
        # Everything between "answer_" and the last 3 parts is the set_name
        set_name = "_".join(parts[1:-3])
        
        # Get user info
        user_id = callback_query.from_user.id
        username = (f"@{callback_query.from_user.username}" 
                   if callback_query.from_user.username 
                   else callback_query.from_user.first_name or f"User {user_id}")
        
        # Get question info
        question_key = get_question_key(chat_id, set_name, question_no)
        question_info = get_active_question_info(question_key)
        
        if not question_info:
            await callback_query.answer("❌ Question not found or expired!", show_alert=True)
            return
        
        # Get correct answer info
        correct_answer_index = question_info['correct_answer_index']
        correct_answer_letter = question_info['correct_answer_letter']
        options = question_info['options']
        session_id = question_info.get('session_id')
        
        # Determine if answer is correct
        is_correct = user_answer_letter == correct_answer_letter
        
        # Get correct answer text
        correct_answer_text = f"{correct_answer_letter}) {options[correct_answer_index]}"
        
        # Save to MongoDB (with duplicate check)
        # Import here to avoid circular imports
        from db import save_quiz_answer
        
        success = await save_quiz_answer(
            chat_id=chat_id,
            user_id=user_id,
            username=username,
            set_name=set_name,
            question_no=question_no,
            user_answer=user_answer_letter,
            correct_answer=correct_answer_text,
            is_correct=is_correct,
            session_id=session_id
        )
        
        if success:
            # Answer saved successfully
            if is_correct:
                response_text = f"✅ Correct! Answer: {user_answer_letter}"
            else:
                response_text = f"❌ Wrong! Correct answer: {correct_answer_letter}"
            
            await callback_query.answer(response_text, show_alert=False)
            
            logger.info(f"💾 {username} answered {user_answer_letter} (Q{question_no})")
        else:
            # User already answered this question
            await callback_query.answer("❌ You already answered this question.", show_alert=True)
        
    except Exception as e:
        logger.error(f"❌ Error handling callback query: {e}")
        await callback_query.answer("❌ Error processing answer!", show_alert=True)


