# database.py
import sqlite3
import datetime
import os
import time
from dotenv import load_dotenv
import utils

DB_NAME = "lan_ai_system.db"

def init_db():
    conn = sqlite3.connect(DB_NAME, check_same_thread=False)
    c = conn.cursor()
    
    # 1. 用户表
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        is_admin BOOLEAN DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )''')

    # 2. 智能体表
    c.execute('''CREATE TABLE IF NOT EXISTS agents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        gender TEXT,
        personality TEXT,
        user_nickname TEXT,
        user_gender TEXT,
        custom_rules TEXT,
        is_generating BOOLEAN DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')

    # 3. 消息表
    c.execute('''CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(agent_id) REFERENCES agents(id)
    )''')
    
    # 活跃邀请码表 (白名单)
    # expires_at 存的是时间戳 (integer)
    c.execute('''CREATE TABLE IF NOT EXISTS active_invites (
        code TEXT PRIMARY KEY,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        expires_at INTEGER NOT NULL
    )''')
    
    # 1. 从 .env 读取初始管理员账号密码
    admin_user = os.getenv("INITIAL_ADMIN_USER", "Admin")
    admin_pwd = os.getenv("INITIAL_ADMIN_PASSWORD", "Admin321")
    
    # 2. 检查管理员是否存在
    c.execute("SELECT * FROM users WHERE username=?", (admin_user,))
    if not c.fetchone():
        # 3. 调用 utils 进行真正的哈希加密
        pwd_hash = utils.hash_password(admin_pwd)
        c.execute("INSERT INTO users (username, password, is_admin) VALUES (?, ?, 1)", (admin_user, pwd_hash))
        print(f"✅ 初始管理员已创建: {admin_user}")
    
    conn.commit()
    conn.close()

# --- 邀请码管理函数 ---
def store_invite_code(code, valid_seconds=300):
    """ 管理员生成邀请码后，存入数据库"""
    conn = get_connection()
    c = conn.cursor()
    # 计算过期时间戳
    expires_at = int(time.time()) + valid_seconds
    try:
        c.execute("INSERT INTO active_invites (code, expires_at) VALUES (?, ?)", (code, expires_at))
        conn.commit()
    except sqlite3.IntegrityError:
        pass # 极低概率重复，忽略
    finally:
        conn.close()

def is_invite_valid_in_db(code):
    """ 检查邀请码是否存在于白名单中"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT 1 FROM active_invites WHERE code=?", (code,))
    result = c.fetchone()
    conn.close()
    return result is not None

def consume_invite_code(code):
    """ 核销邀请码：直接从数据库物理删除"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("DELETE FROM active_invites WHERE code=?", (code,))
    conn.commit()
    conn.close()

def cleanup_expired_invites():
    """ 清理任务：删除所有已过期的、或者残留的邀请码"""
    conn = get_connection()
    c = conn.cursor()
    current_ts = int(time.time())
    # 删除过期时间小于当前时间的记录
    c.execute("DELETE FROM active_invites WHERE expires_at < ?", (current_ts,))
    conn.commit()
    conn.close()

# 状态锁控制函数
def set_agent_generating(agent_id, status: bool):
    """设置智能体的思考状态 (True=正在思考, False=空闲)"""
    conn = get_connection()
    c = conn.cursor()
    # 存 1 或 0
    val = 1 if status else 0
    c.execute("UPDATE agents SET is_generating=? WHERE id=?", (val, agent_id))
    conn.commit()
    conn.close()

def get_agent_status(agent_id):
    """检查智能体是否正在思考"""
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT is_generating FROM agents WHERE id=?", (agent_id,))
    res = c.fetchone()
    conn.close()
    return bool(res[0]) if res else False

def get_connection():
    return sqlite3.connect(DB_NAME, check_same_thread=False)

# 级联删除用户
def delete_user(user_id):
    """删除用户及其所有关联数据 (智能体、消息)"""
    conn = get_connection()
    c = conn.cursor()
    
    # A. 先查出该用户所有的 agent_id
    c.execute("SELECT id FROM agents WHERE user_id=?", (user_id,))
    agent_ids = [row[0] for row in c.fetchall()]
    
    if agent_ids:
        # B. 删除这些智能体的所有聊天记录 (messages)
        # sqlite 不支持直接传入 list，需要动态构建占位符
        placeholders = ','.join(['?'] * len(agent_ids))
        c.execute(f"DELETE FROM messages WHERE agent_id IN ({placeholders})", agent_ids)
        
        # C. 删除智能体 (agents)
        c.execute(f"DELETE FROM agents WHERE id IN ({placeholders})", agent_ids)
    
    # D. 最后删除用户 (users)
    c.execute("DELETE FROM users WHERE id=?", (user_id,))
    
    conn.commit()
    conn.close()

# --- 用户相关 ---
def register_user(username, password_hash):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password_hash))
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()

def login_user(username, password_hash):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, is_admin FROM users WHERE username=? AND password=?", (username, password_hash))
    return c.fetchone() # 返回 (id, is_admin) 或 None

def get_all_users():
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, username, is_admin FROM users")
    return c.fetchall()

# --- 智能体相关 ---
def create_agent(user_id, name, gender, personality, u_nick, u_gender, rules):
    conn = get_connection()
    c = conn.cursor()
    c.execute('''INSERT INTO agents 
                 (user_id, name, gender, personality, user_nickname, user_gender, custom_rules) 
                 VALUES (?, ?, ?, ?, ?, ?, ?)''', 
                 (user_id, name, gender, personality, u_nick, u_gender, rules))
    agent_id = c.lastrowid
    
    # 自动插入第一条消息
    first_msg = f"你好，{u_nick}。我是{name}。({personality} 地看着你)"
    c.execute("INSERT INTO messages (agent_id, role, content) VALUES (?, ?, ?)", (agent_id, 'model', first_msg))
    
    conn.commit()
    conn.close()
    return agent_id

def get_user_agents(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM agents WHERE user_id=?", (user_id,))
    return c.fetchall()

def get_agent_count(user_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM agents WHERE user_id=?", (user_id,))
    return c.fetchone()[0]

def delete_agent(agent_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("DELETE FROM messages WHERE agent_id=?", (agent_id,)) # 先删消息
    c.execute("DELETE FROM agents WHERE id=?", (agent_id,))       # 再删人
    conn.commit()
    conn.close()

# --- 消息相关 ---
def get_messages(agent_id):
    conn = get_connection()
    c = conn.cursor()
    c.execute("SELECT id, role, content FROM messages WHERE agent_id=? ORDER BY id ASC", (agent_id,))
    return c.fetchall()

def save_message(agent_id, role, content):
    conn = get_connection()
    c = conn.cursor()
    # Gemini role 'model' -> DB role 'model'
    c.execute("INSERT INTO messages (agent_id, role, content) VALUES (?, ?, ?)", (agent_id, role, content))
    conn.commit()
    conn.close()

def rollback_message(agent_id, message_id):
    """撤回消息：删除该ID及之后的所有消息"""
    conn = get_connection()
    c = conn.cursor()
    # 找到这条消息的时间戳或ID，删除所有ID >= 该ID的消息
    c.execute("DELETE FROM messages WHERE agent_id=? AND id >= ?", (agent_id, message_id))
    conn.commit()
    conn.close()