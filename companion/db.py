import sqlite3
from datetime import datetime



class Database:
    def __init__(self, db_path="fantasy.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row

        self.create_tables()

    def create_tables(self):
        cursor = self.conn.cursor()

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            category TEXT NOT NULL,
            importance INTEGER NOT NULL,
            content TEXT NOT NULL
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS journals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            journal_date TEXT NOT NULL,
            content TEXT NOT NULL
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_time TEXT NOT NULL,
            end_time TEXT
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS relationship (
            id INTEGER PRIMARY KEY CHECK(id=1),
            trust INTEGER DEFAULT 50,
            friendship INTEGER DEFAULT 50,
            affection INTEGER DEFAULT 10
        )
        """)

        cursor.execute("""
        INSERT OR IGNORE INTO relationship
        (id, trust, friendship, affection)
        VALUES (1, 50, 50, 10)
        """)

        self.conn.commit()

    def start_session(self,session_id):
        self.conn.execute("insert into sessions (id,start_time) values (?,?)", (session_id,datetime.now().isoformat()))
        self.conn.commit()

    def end_session(self,session_id):
        self.conn.execute(""" update sessions set end_time=? where id=? """, (datetime.now().isoformat(),session_id))
        self.conn.commit()

    def get_last_seen(self):
        self.conn.execute("""
            select end_time
            from sessions
            where end_time is NOT NULL
            order by id desc
            limit 1 
        """)

    def get_elapsed_time(self):
        row = self.conn.execute("""

        SELECT unixepoch('now') - unixepoch(MAX(end_time)) AS seconds_since_max
        FROM sessions
        """).fetchone()
        if row:
            from datetime import datetime
            seconds = row["seconds_since_max"]
            if seconds is None:
                return "Never"
            if seconds < 60:
                return f"{seconds} seconds ago"
            elif seconds < 3600:
                return f"{seconds // 60} minutes ago"
            elif seconds < 86400:
                return f"{seconds // 3600} hours ago"
            else:
                return f"{seconds // 86400} days ago"
        return "Never"
    

    def save_message(self, session_id, role, content):
        self.conn.execute(
            """
            INSERT INTO conversations
            (
                timestamp,
                session_id,
                role,
                content
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                datetime.now().isoformat(),
                session_id,
                role,
                content
            )
        )
        self.conn.commit()

    def forget(self):
        with self.conn:
            self.conn.execute("DELETE FROM conversations")
            self.conn.execute("DELETE FROM memories")
            self.conn.execute("DELETE FROM journals")

    def get_messages(self, session_id):
        rows = self.conn.execute(
            """
            SELECT role, content
            FROM conversations
            WHERE session_id=?
            ORDER BY id ASC
            """,
            (session_id,)
        ).fetchall()

        messages = []
        for row in rows:
            messages.append({ "role": row["role"], "content": row["content"]})

        return messages
    
    def get_recent_messages(self,limit=20):
        rows = self.conn.execute(
            """
            SELECT role, content
            FROM conversations
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

        messages = []

        for row in reversed(rows):
            messages.append({ "role": row["role"], "content": row["content"]})

        return messages

    def save_memory(self,category,importance,content):
        self.conn.execute(
            """
            INSERT INTO memories
            (
                timestamp,
                category,
                importance,
                content
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                datetime.now().isoformat(),
                category,
                importance,
                content
            )
        )

        self.conn.commit()

    

    def get_memories(self,limit=20):
        rows = self.conn.execute(
            """
            SELECT *
            FROM memories
            ORDER BY importance DESC,
                 id DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()

        return rows

    def get_relationship(self):

        row = self.conn.execute(
            """
            SELECT *
            FROM relationship
            WHERE id=1
            """
        ).fetchone()

        return dict(row)

    def save_relationship(self,trust,friendship,affection):

        self.conn.execute(
            """
            UPDATE relationship
            SET trust=?,
                friendship=?,
                affection=?
            WHERE id=1
            """,
            (trust,friendship,affection)
        )

        self.conn.commit()

    def save_journal(self,content):
        self.conn.execute(
            """
            INSERT INTO journals
            (
                journal_date,
                content
            )
            VALUES (?, ?)
            """,
            (
                datetime.now().date().isoformat(),
                content
            )
        )

        self.conn.commit()


    def get_recent_journals(self,limit=10):
        return self.conn.execute(
            """
            SELECT *
            FROM journals
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,)
        ).fetchall()