import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from .config import DB_PATH

TTL = 30 * 86400

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS chats (
          id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
          vehicle_id TEXT NOT NULL, session_id TEXT NOT NULL,
          created REAL NOT NULL, expires REAL NOT NULL, state TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS chats_owner ON chats(owner,expires);
        CREATE TABLE IF NOT EXISTS messages (
          id INTEGER PRIMARY KEY, chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
          role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS drafts (
          id TEXT PRIMARY KEY, chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
          payload TEXT NOT NULL, status TEXT NOT NULL, ticket_id TEXT, created REAL NOT NULL);
        ''')
    cleanup()

def cleanup():
    with db() as c:
        c.execute('DELETE FROM chats WHERE expires <= ?', (time.time(),))

def owner_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

def create(owner, vehicle_id, session_id):
    chat_id = secrets.token_urlsafe(18)
    now = time.time()
    with db() as c:
        c.execute('INSERT INTO chats VALUES (?,?,?,?,?,?,?,?)',
                  (chat_id,owner,vehicle_id,vehicle_id,session_id,now,now+TTL,'{}'))
    return chat_id

def get(owner, chat_id):
    with db() as c:
        row=c.execute('SELECT * FROM chats WHERE id=? AND owner=? AND expires>?',
                      (chat_id,owner,time.time())).fetchone()
        if not row: return None
        data=dict(row)
        data['state']=json.loads(data['state'])
        data['messages']=[{**dict(m),'content':json.loads(m['content'])} for m in c.execute(
            'SELECT role,content,created FROM messages WHERE chat_id=? ORDER BY id',(chat_id,))]
        data['drafts']=[{**dict(d),'payload':json.loads(d['payload'])} for d in c.execute(
            'SELECT * FROM drafts WHERE chat_id=? ORDER BY created',(chat_id,))]
        return data

def list_chats(owner):
    with db() as c:
        return [dict(r) for r in c.execute('SELECT id,title,vehicle_id,session_id,created,expires FROM chats WHERE owner=? AND expires>? ORDER BY created DESC',(owner,time.time()))]

def message(chat_id,role,content):
    with db() as c:
        c.execute('INSERT INTO messages(chat_id,role,content,created) VALUES (?,?,?,?)',
                  (chat_id,role,json.dumps(content,ensure_ascii=False),time.time()))

def state(chat_id,value):
    with db() as c:
        c.execute('UPDATE chats SET state=? WHERE id=?',(json.dumps(value,ensure_ascii=False),chat_id))
