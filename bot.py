import logging
from pyrogram import Client
from config import API_ID, API_HASH, BOT_TOKEN
from handlers import register_handlers

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def main():
    logger.info("🚀 Starting Pathsetu Bot...")
    
    app = Client(
        "pathsetu_bot",
        api_id=API_ID,
        api_hash=API_HASH,
        bot_token=BOT_TOKEN,
        in_memory=True
    )
    
    # Register the logic
    register_handlers(app)
    
    # Run it
    logger.info("✅ Bot is Online!")
    app.run()

if __name__ == "__main__":
    main()
