import asyncio
import aiosqlite
from typing import Optional, Dict, Any
import json
from datetime import datetime

class Database:
    def __init__(self, db_path: str = "hr_bot.db"):
        self.db_path = db_path

    async def init_db(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_sessions (
                    user_id INTEGER PRIMARY KEY,
                    first_name TEXT,
                    last_name TEXT,
                    current_question INTEGER DEFAULT 0,
                    answers TEXT DEFAULT '{}',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            await db.commit()

    async def save_survey(self, user_id: int, first_name: str, last_name: str, answers: Dict[str, Any]):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT OR REPLACE INTO user_sessions 
                (user_id, first_name, last_name, answers, updated_at)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, first_name, last_name, json.dumps(answers), datetime.now()))
            await db.commit()

    async def get_user_session(self, user_id: int) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT current_question, answers, first_name, last_name FROM user_sessions WHERE user_id = ?
            """, (user_id,))
            row = await cursor.fetchone()
            if row:
                return {
                    'current_question': row[0],
                    'answers': json.loads(row[1]),
                    'first_name': row[2],
                    'last_name': row[3]
                }
            return None

    async def update_user_session(self, user_id: int, current_question: int, answers: Dict[str, Any], first_name: str = None, last_name: str = None):
        async with aiosqlite.connect(self.db_path) as db:
            if first_name and last_name:
                await db.execute("""
                    INSERT OR REPLACE INTO user_sessions (user_id, current_question, answers, first_name, last_name, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (user_id, current_question, json.dumps(answers), first_name, last_name, datetime.now()))
            else:
                cursor = await db.execute("SELECT first_name, last_name FROM user_sessions WHERE user_id = ?", (user_id,))
                row = await cursor.fetchone()
                if row:
                    existing_first_name, existing_last_name = row[0], row[1]
                    await db.execute("""
                        INSERT OR REPLACE INTO user_sessions (user_id, current_question, answers, first_name, last_name, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (user_id, current_question, json.dumps(answers), existing_first_name, existing_last_name, datetime.now()))
                else:
                    await db.execute("""
                        INSERT OR REPLACE INTO user_sessions (user_id, current_question, answers, updated_at)
                        VALUES (?, ?, ?, ?)
                    """, (user_id, current_question, json.dumps(answers), datetime.now()))
            await db.commit()

    async def clear_user_session(self, user_id: int):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
            await db.commit()

    async def get_all_surveys(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT user_id, first_name, last_name, answers, created_at 
                FROM user_sessions WHERE answers != '{}' ORDER BY created_at DESC
            """)
            rows = await cursor.fetchall()
            return [{
                'user_id': row[0],
                'first_name': row[1],
                'last_name': row[2],
                'answers': json.loads(row[3]),
                'created_at': row[4]
            } for row in rows]
