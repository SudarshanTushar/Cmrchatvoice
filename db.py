import certifi  # <--- IMPORT THIS
from motor.motor_asyncio import AsyncIOMotorClient
from config import MONGO_URI

# Connect to MongoDB with the correct SSL Certificate
# tlsCAFile=certifi.where() fixes the SSL Handshake error
client = AsyncIOMotorClient(MONGO_URI, tlsCAFile=certifi.where())

db = client["career_gps_bot"]
collection = db["user_history"]

async def get_history(user_id):
    """Fetch chat history for a user from MongoDB"""
    doc = await collection.find_one({"user_id": user_id})
    if doc and "history" in doc:
        return doc["history"]
    return []

async def add_history(user_id, user_text, model_text):
    """Append the latest exchange to the database"""
    new_entries = [
        {"role": "user", "parts": [user_text]},
        {"role": "model", "parts": [model_text]}
    ]
    
    await collection.update_one(
        {"user_id": user_id},
        {"$push": {"history": {"$each": new_entries}}},
        upsert=True
    )

async def clear_history(user_id):
    """Delete history (Used for /start command)"""
    await collection.delete_one({"user_id": user_id})
