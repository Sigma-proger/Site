import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash

DB_FILE = 'db.db'


def get_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row          # рядки доступні як row['name']
    conn.execute('PRAGMA foreign_keys = ON')  # щоб працювало каскадне видалення
    return conn


def query(sql, args=(), one=False):
    conn = get_conn()
    try:
        rows = conn.execute(sql, args).fetchall()
        if one:
            return rows[0] if rows else None
        return rows
    finally:
        conn.close()


def execute(sql, args=()):
    conn = get_conn()
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def create_table():
    conn = get_conn()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS Users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS Topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS SUBtopics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topicID INTEGER NOT NULL REFERENCES Topics(id) ON DELETE CASCADE,
                authorID INTEGER NOT NULL REFERENCES Users(id),
                name TEXT NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS Posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subtopicID INTEGER NOT NULL REFERENCES SUBtopics(id) ON DELETE CASCADE,
                authorID INTEGER NOT NULL REFERENCES Users(id),
                content TEXT NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        # стартові розділи, якщо база порожня
        if conn.execute('SELECT COUNT(*) FROM Topics').fetchone()[0] == 0:
            conn.executemany('INSERT INTO Topics (name) VALUES (?)',
                             [('Споруди',), ('Логістика',), ('Енергетика',), ('Креслення',)])
        conn.commit()
    finally:
        conn.close()


# ---------- користувачі ----------
def add_user(username, password):
    """Повертає id нового користувача або None, якщо ім'я зайняте.
    Перший зареєстрований користувач стає адміном."""
    is_admin = 1 if query('SELECT COUNT(*) AS c FROM Users', one=True)['c'] == 0 else 0
    try:
        return execute('INSERT INTO Users (username, password, is_admin) VALUES (?, ?, ?)',
                       (username, generate_password_hash(password), is_admin))
    except sqlite3.IntegrityError:
        return None


def check_user(username, password):
    """Повертає користувача, якщо логін і пароль вірні, інакше None."""
    user = query('SELECT * FROM Users WHERE username = ?', (username,), one=True)
    if user and check_password_hash(user['password'], password):
        return user
    return None


def get_user(user_id):
    return query('SELECT id, username, is_admin FROM Users WHERE id = ?', (user_id,), one=True)


# ---------- розділи (Topics) ----------
def get_topics():
    return query("""
        SELECT t.id, t.name,
               COUNT(s.id) AS threads,
               (SELECT COUNT(*) FROM Posts p
                  JOIN SUBtopics s2 ON s2.id = p.subtopicID
                 WHERE s2.topicID = t.id) AS posts,
               (SELECT s3.name FROM SUBtopics s3
                 WHERE s3.topicID = t.id ORDER BY s3.id DESC LIMIT 1) AS last_name
        FROM Topics t LEFT JOIN SUBtopics s ON s.topicID = t.id
        GROUP BY t.id ORDER BY t.id
    """)


def get_stats():
    return query("""
        SELECT (SELECT COUNT(*) FROM SUBtopics) AS threads,
               (SELECT COUNT(*) FROM Posts)     AS posts,
               (SELECT COUNT(*) FROM Users)     AS members
    """, one=True)


def get_recent_threads(limit=5):
    return query("""
        SELECT s.id, s.name, t.name AS topic_name, u.username AS author,
               COALESCE(MAX(p.created), s.created) AS last
        FROM SUBtopics s
        JOIN Topics t ON t.id = s.topicID
        JOIN Users u ON u.id = s.authorID
        LEFT JOIN Posts p ON p.subtopicID = s.id
        GROUP BY s.id ORDER BY last DESC, s.id DESC LIMIT ?
    """, (limit,))


def get_topic(topic_id):
    return query('SELECT * FROM Topics WHERE id = ?', (topic_id,), one=True)


def add_topic(name):
    return execute('INSERT INTO Topics (name) VALUES (?)', (name,))


# ---------- теми (SUBtopics) ----------
def get_subtopics(topic_id):
    return query("""
        SELECT s.id, s.name, s.created, u.username AS author, COUNT(p.id) AS posts
        FROM SUBtopics s
        JOIN Users u ON u.id = s.authorID
        LEFT JOIN Posts p ON p.subtopicID = s.id
        WHERE s.topicID = ?
        GROUP BY s.id
        ORDER BY COALESCE(MAX(p.created), s.created) DESC, s.id DESC
    """, (topic_id,))


def get_subtopic(subtopic_id):
    return query("""
        SELECT s.*, t.name AS topic_name
        FROM SUBtopics s JOIN Topics t ON t.id = s.topicID
        WHERE s.id = ?
    """, (subtopic_id,), one=True)


def add_subtopic(topic_id, author_id, name, content):
    """Створює тему разом з першим повідомленням."""
    conn = get_conn()
    try:
        cur = conn.execute('INSERT INTO SUBtopics (topicID, authorID, name) VALUES (?, ?, ?)',
                           (topic_id, author_id, name))
        sub_id = cur.lastrowid
        conn.execute('INSERT INTO Posts (subtopicID, authorID, content) VALUES (?, ?, ?)',
                     (sub_id, author_id, content))
        conn.commit()
        return sub_id
    finally:
        conn.close()


def delete_subtopic(subtopic_id):
    execute('DELETE FROM SUBtopics WHERE id = ?', (subtopic_id,))


# ---------- повідомлення (Posts) ----------
def get_posts(subtopic_id):
    return query("""
        SELECT p.id, p.authorID, p.content, p.created,
               u.username AS author, u.is_admin
        FROM Posts p JOIN Users u ON u.id = p.authorID
        WHERE p.subtopicID = ? ORDER BY p.id
    """, (subtopic_id,))


def get_post(post_id):
    return query('SELECT * FROM Posts WHERE id = ?', (post_id,), one=True)


def add_post(subtopic_id, author_id, content):
    return execute('INSERT INTO Posts (subtopicID, authorID, content) VALUES (?, ?, ?)',
                   (subtopic_id, author_id, content))


def delete_post(post_id):
    execute('DELETE FROM Posts WHERE id = ?', (post_id,))


def count_posts(subtopic_id):
    return query('SELECT COUNT(*) AS c FROM Posts WHERE subtopicID = ?',
                 (subtopic_id,), one=True)['c']


create_table()
