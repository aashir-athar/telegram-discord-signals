"""Run this ONCE on your own computer.  It logs in to Telegram and prints:
   1) TG_SESSION  (put it in GitHub Secrets; anyone who has it controls your account)
   2) your groups and channels with their ids (for TG_CHATS)

pip install telethon
python login.py
"""
from telethon.sessions import StringSession
from telethon.sync import TelegramClient

api_id = int(input("API ID: ").strip())
api_hash = input("API hash: ").strip()

# asks for your phone number, the code Telegram sends you, and your 2-step password if you have one
with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\n===== TG_SESSION (keep it secret) =====\n")
    print(client.session.save())
    print("\n===== Your groups and channels =====\n")
    for dialog in client.iter_dialogs():
        if dialog.is_group or dialog.is_channel:
            print(f"{dialog.id}    {dialog.name}")
