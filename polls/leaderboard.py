"""
Leaderboard module for Poll functionality
Handles MongoDB aggregation and returns formatted leaderboard text
"""

from typing import List, Dict, Any, Optional


async def get_quiz_leaderboard_from_db(chat_id: int, set_name: str, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Get quiz leaderboard from MongoDB for current quiz session (InlineKeyboard system)
    
    Args:
        chat_id: Chat ID of the group
        set_name: Name of the quiz set
        session_id: Current session ID to filter results (optional)
        
    Returns:
        List of user statistics sorted by performance
    """
    # Import here to avoid circular imports
    from db import async_quiz_results
    import logging
    
    logger = logging.getLogger(__name__)
    
    try:
        # Build match criteria for current quiz session
        match_criteria = {"chat_id": chat_id, "set_name": set_name}
        if session_id:
            match_criteria["session_id"] = session_id
        
        # Aggregate results for current quiz session
        pipeline = [
            {"$match": match_criteria},
            {"$group": {
                "_id": {
                    "user_id": "$user_id",
                    "username": "$username"
                },
                "correct": {"$sum": {"$cond": ["$is_correct", 1, 0]}},
                "wrong": {"$sum": {"$cond": ["$is_correct", 0, 1]}},
                "total": {"$sum": 1},
                "last_activity": {"$max": "$timestamp"}
            }},
            {"$sort": {"correct": -1, "total": 1, "last_activity": 1}}
        ]
        
        results = []
        async for doc in async_quiz_results.aggregate(pipeline):
            results.append({
                "user_id": doc["_id"]["user_id"],
                "username": doc["_id"]["username"],
                "correct": doc["correct"],
                "wrong": doc["wrong"],
                "total": doc["total"],
                "accuracy": (doc["correct"] / doc["total"] * 100) if doc["total"] > 0 else 0
            })
        
        logger.info(f"📊 Leaderboard generated for {set_name}")
        return results
        
    except Exception as e:
        logger.error(f"❌ Error getting leaderboard from DB: {e}")
        return []


async def format_quiz_leaderboard_from_db(chat_id: int, set_name: str, total_questions: int = 0, session_id: Optional[str] = None) -> str:
    """
    Get formatted quiz leaderboard text from MongoDB
    
    Args:
        chat_id: Chat ID of the group
        set_name: Name of the quiz set
        total_questions: Total number of questions (for progress tracking)
        session_id: Current session ID to filter results (optional)
        
    Returns:
        Formatted leaderboard text ready to send
    """
    try:
        leaderboard = await get_quiz_leaderboard_from_db(chat_id, set_name, session_id)
        
        if not leaderboard:
            return (
                f"📊 **No quiz data found yet!**\n\n"
                f"Quiz: **{set_name.upper()}**\n"
                f"Start answering questions to see the leaderboard."
            )
        
        # Calculate statistics
        total_participants = len(leaderboard)
        top_scorer = leaderboard[0] if leaderboard else None
        
        # Create beautiful final report
        final_message = f"🏁 **QUIZ COMPLETED: {set_name.upper()}** 🏁\n"
        final_message += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        final_message += f"🏆 **FINAL LEADERBOARD** 🏆\n\n"
        
        # Show top participants with detailed stats
        for rank, user in enumerate(leaderboard[:10], 1):  # Show top 10
            # Medal emojis for top 3
            if rank == 1:
                medal = "🥇"
            elif rank == 2:
                medal = "🥈"
            elif rank == 3:
                medal = "🥉"
            else:
                medal = f"{rank}."
            
            accuracy = user['accuracy']
            
            final_message += f"{medal} **{user['username']}**\n"
            final_message += f"   ✨ Score: {user['correct']}/{user['total']}"
            
            if total_questions > 0 and user['total'] < total_questions:
                final_message += f" (Incomplete)"
            
            final_message += f"\n   ✅ Correct: {user['correct']} | ❌ Wrong: {user['wrong']}\n"
            
            # Performance indicators
            if accuracy == 100 and user['total'] > 0:
                final_message += f"   🎯 Perfect Score! 💯\n"
            elif accuracy >= 90:
                final_message += f"   🌟 Excellent: {accuracy:.1f}%\n"
            elif accuracy >= 70:
                final_message += f"   👍 Good: {accuracy:.1f}%\n"
            elif accuracy >= 50:
                final_message += f"   📈 Average: {accuracy:.1f}%\n"
            else:
                final_message += f"   💪 Keep practicing: {accuracy:.1f}%\n"
            
            final_message += f"\n"
        
        # Show summary statistics
        final_message += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        final_message += f"📈 **QUIZ STATISTICS**\n\n"
        
        if top_scorer:
            final_message += f"👑 **Top Performer:** {top_scorer['username']}\n"
            final_message += f"🎯 **Best Score:** {top_scorer['correct']}/{top_scorer['total']} ({top_scorer['accuracy']:.1f}%)\n"
        
        final_message += f"👥 **Total Participants:** {total_participants}\n"
        
        if total_questions > 0:
            final_message += f"❓ **Total Questions:** {total_questions}\n"
        
        # Calculate average performance
        if leaderboard:
            avg_correct = sum(user['correct'] for user in leaderboard) / len(leaderboard)
            avg_accuracy = sum(user['accuracy'] for user in leaderboard) / len(leaderboard)
            final_message += f"📊 **Average Score:** {avg_correct:.1f} ({avg_accuracy:.1f}%)\n"
        
        final_message += f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        final_message += f"🎉 **Thanks for playing!** 🎉\n"
        final_message += f"🔄 Use `/quiz <set_name>` to start another quiz"
        
        return final_message
        
    except Exception as e:
        print(f"❌ Error formatting leaderboard: {e}")
        return f"❌ **Error displaying leaderboard**\n\nPlease try again or contact an admin."


async def get_user_quiz_stats(chat_id: int, user_id: int, set_name: str) -> Dict[str, Any]:
    """
    Get individual user statistics for a specific quiz
    
    Args:
        chat_id: Chat ID of the group
        user_id: ID of the user
        set_name: Name of the quiz set
        
    Returns:
        Dictionary with user's quiz statistics
    """
    try:
        from db import async_quiz_results
        
        pipeline = [
            {"$match": {"chat_id": chat_id, "user_id": user_id, "set_name": set_name}},
            {"$group": {
                "_id": {
                    "user_id": "$user_id",
                    "username": "$username"
                },
                "correct": {"$sum": {"$cond": ["$is_correct", 1, 0]}},
                "wrong": {"$sum": {"$cond": ["$is_correct", 0, 1]}},
                "total": {"$sum": 1},
                "answers": {"$push": {
                    "question": "$question_text",
                    "user_answer": "$user_answer",
                    "is_correct": "$is_correct",
                    "correct_answer": "$correct_answer",
                    "timestamp": "$timestamp"
                }}
            }}
        ]
        
        result = await async_quiz_results.aggregate(pipeline).to_list(length=1)
        
        if result:
            stats = result[0]
            return {
                "user_id": stats["_id"]["user_id"],
                "username": stats["_id"]["username"],
                "correct": stats["correct"],
                "wrong": stats["wrong"],
                "total": stats["total"],
                "accuracy": (stats["correct"] / stats["total"] * 100) if stats["total"] > 0 else 0,
                "answers": stats["answers"]
            }
        else:
            return {}
            
    except Exception as e:
        print(f"❌ Error getting user stats: {e}")
        return {}


async def clear_quiz_data_from_db(chat_id: int, set_name: str) -> bool:
    """
    Clear quiz data from database for a specific chat and set
    
    Args:
        chat_id: Chat ID of the group
        set_name: Name of the quiz set
        
    Returns:
        True if cleared successfully, False otherwise
    """
    try:
        from db import async_quiz_results
        
        result = await async_quiz_results.delete_many({
            "chat_id": chat_id,
            "set_name": set_name
        })
        
        print(f"🧹 Cleared {result.deleted_count} quiz records for {set_name} in chat {chat_id}")
        return True
        
    except Exception as e:
        print(f"❌ Error clearing quiz data: {e}")
        return False
