"""
My Answers module for InlineKeyboard functionality
Handles /myanswer command to show personal quiz report
"""

import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

# Setup logger
logger = logging.getLogger(__name__)


async def get_user_latest_quiz_set(user_id: int) -> Optional[str]:
    """
    Get the latest quiz set that user participated in
    
    Args:
        user_id: User ID to check
        
    Returns:
        Latest quiz set name or None if no participation found
    """
    try:
        # Import here to avoid circular imports
        from db import async_quiz_results
        
        # Find latest quiz participation
        latest_answer = await async_quiz_results.find_one(
            {"user_id": user_id},
            sort=[("timestamp", -1)]
        )
        
        if latest_answer:
            return latest_answer["set_name"]
        
        return None
        
    except Exception as e:
        logger.error(f"❌ Error getting user latest quiz set: {e}")
        return None


async def generate_myanswer_report(user_id: int, set_name: Optional[str] = None) -> str:
    """
    Generate formatted quiz report for /myanswer command
    
    Args:
        user_id: User ID to generate report for
        set_name: Optional specific quiz set, if None uses latest
        
    Returns:
        Formatted report text
    """
    try:
        # Import here to avoid circular imports
        from db import get_user_quiz_answers
        
        # If no set_name provided, get the latest one
        if not set_name:
            set_name = await get_user_latest_quiz_set(user_id)
            if not set_name:
                return "❌ **No quiz attempts found!**\n\nYou haven't participated in any quizzes yet."
        
        # Get user's answers for the quiz set
        answers = await get_user_quiz_answers(user_id, set_name)
        
        if not answers:
            return f"❌ **No answers found for quiz set: {set_name}**\n\nYou haven't participated in this quiz."
        
        # Calculate statistics
        total_questions = len(answers)
        correct_count = sum(1 for answer in answers if answer["is_correct"])
        wrong_count = total_questions - correct_count
        accuracy = (correct_count / total_questions * 100) if total_questions > 0 else 0
        
        # Build report
        report = f"📋 **Your Latest Quiz Report**\n"
        report += f"🎯 **Quiz Set:** {set_name}\n"
        report += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        
        # Add each question result
        for answer in sorted(answers, key=lambda x: x["question_no"]):
            question_no = answer["question_no"]
            user_answer = answer["user_answer"]
            correct_answer = answer["correct_answer"].split(")")[0]  # Extract letter only
            is_correct = answer["is_correct"]
            
            status_icon = "✅" if is_correct else "❌"
            
            report += f"**Q{question_no}** → Your Answer: **{user_answer}** | Correct: **{correct_answer}** {status_icon}\n"
        
        # Add summary
        report += f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        report += f"✅ **Correct:** {correct_count} | ❌ **Wrong:** {wrong_count} | 🎯 **Accuracy:** {accuracy:.0f}%\n"
        
        return report
        
    except Exception as e:
        logger.error(f"❌ Error generating myanswer report: {e}")
        return "❌ **Error generating report!**\n\nPlease try again later."


async def handle_myanswer_command(user_id: int, set_name: Optional[str] = None) -> str:
    """
    Handle /myanswer command
    
    Args:
        user_id: User ID requesting the report
        set_name: Optional specific quiz set
        
    Returns:
        Formatted response message
    """
    try:
        report = await generate_myanswer_report(user_id, set_name)
        return report
        
    except Exception as e:
        logger.error(f"❌ Error handling myanswer command: {e}")
        return "❌ **Error processing request!**\n\nPlease try again later."
