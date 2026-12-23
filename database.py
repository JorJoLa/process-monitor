"""მონაცემთა ბაზა (SQLite): მომხმარებლები, სესიები, დოკუმენტები, მიმოწერა, ქვიზები."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from quizzes import TOPICS, build

SESSION_SECONDS = 7 * 24 * 3600
MAX_FILE = 5 * 1024 * 1024
KINDS = ("cv", "letter", "other")
# გაფართოება -> (MIME ტიპი, იხსნება თუ არა ბრაუზერში)
FILE_TYPES = {
    ".pdf": ("application/pdf", True),
    ".txt": ("text/plain; charset=utf-8", True),
    ".png": ("image/png", True),
    ".jpg": ("image/jpeg", True),
    ".jpeg": ("image/jpeg", True),
    ".doc": ("application/msword", False),
    ".docx": ("application/vnd.openxmlformats-officedocument"
              ".wordprocessingml.document", False),
    ".odt": ("application/vnd.oasis.opendocument.text", False),
    ".rtf": ("application/rtf", False),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    password TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    size INTEGER NOT NULL,
    content BLOB NOT NULL,
    created REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    report TEXT,
    processed REAL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    from_admin INTEGER NOT NULL,
    sender TEXT NOT NULL,
    body TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    quiz_id INTEGER,
    document_id INTEGER
);
CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    questions TEXT NOT NULL,
    total INTEGER NOT NULL,
    answers TEXT,
    score INTEGER,
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS quizzes_user ON quizzes(user_id);
CREATE INDEX IF NOT EXISTS documents_user ON documents(user_id);
CREATE INDEX IF NOT EXISTS messages_user ON messages(user_id, id);
"""

# სვეტები, რომლებიც წინა ვერსიების ბაზას არ ჰქონდა
NEW_COLUMNS = (("messages", "quiz_id", "INTEGER"),
               ("messages", "document_id", "INTEGER"),
               ("documents", "status", "TEXT NOT NULL DEFAULT 'new'"),
               ("documents", "report", "TEXT"),
               ("documents", "processed", "REAL"))


class AppError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def hash_password(password):
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"{salt.hex()}${key.hex()}"


def check_password(password, stored):
    salt, key = stored.split("$")
    found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                           n=2 ** 14, r=8, p=1)
    return hmac.compare_digest(found.hex(), key)


def text(value, label, low, high):
    value = value.strip() if isinstance(value, str) else ""
    if not low <= len(value) <= high:
        raise AppError(400, f"{label}: საჭიროა {low}-{high} სიმბოლო")
    return value


def valid_password(value):
    if not isinstance(value, str) or not 8 <= len(value) <= 128:
        raise AppError(400, "პაროლი: საჭიროა 8-128 სიმბოლო")
    return value


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Database:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._dummy = hash_password(secrets.token_hex(8))
        with self._open() as db:
            db.executescript(SCHEMA)
            for table, column, kind in NEW_COLUMNS:
                rows = db.execute(f"PRAGMA table_info({table})")
                if column not in [row["name"] for row in rows]:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

    @contextmanager
    def _open(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _all(self, sql, *args):
        with self._open() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def _one(self, sql, *args):
        rows = self._all(sql, *args)
        return rows[0] if rows else None

    # ---------- მომხმარებლები ----------
    def add_user(self, data, role="user"):
        username = text(data.get("username"), "მომხმარებლის სახელი", 3, 30)
        if not re.fullmatch(r"[A-Za-z0-9._-]+", username):
            raise AppError(400, "მომხმარებლის სახელი: მხოლოდ ლათინური ასოები, "
                                "ციფრები და . _ -")
        name = text(data.get("name"), "სახელი და გვარი", 2, 80)
        password = hash_password(valid_password(data.get("password")))
        with self._open() as db:
            try:
                return db.execute(
                    "INSERT INTO users (username, name, role, password, created) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (username, name, role, password, time.time())).lastrowid
            except sqlite3.IntegrityError:
                raise AppError(409, "ეს მომხმარებლის სახელი დაკავებულია") from None

    def users(self):
        return self._all(
            "SELECT id, username, name, role, created, (SELECT COUNT(*) FROM "
            "documents WHERE user_id = users.id) AS documents FROM users ORDER BY id")

    def user(self, user_id):
        found = self._one("SELECT id, username, name, role FROM users WHERE id = ?",
                          user_id)
        if not found:
            raise AppError(404, "მომხმარებელი ვერ მოიძებნა")
        return found

    def delete_user(self, user_id):
        self.user(user_id)
        with self._open() as db:
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def login(self, username, password):
        row = self._one("SELECT id, password FROM users WHERE username = ?",
                        str(username or "").strip())
        # უცნობ სახელზეც მოწმდება ჰეში, რომ პასუხის დრომ სახელი არ გაამჟღავნოს
        correct = check_password(str(password or "")[:128],
                                 row["password"] if row else self._dummy)
        return row["id"] if row and correct else None

    def set_password(self, user_id, password):
        self.user(user_id)
        value = hash_password(valid_password(password))
        with self._open() as db:
            db.execute("UPDATE users SET password = ? WHERE id = ?", (value, user_id))
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    # ---------- სესიები ----------
    def open_session(self, user_id):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._open() as db:
            db.execute("DELETE FROM sessions WHERE expires < ?", (now,))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                       (token_hash(token), user_id, now + SESSION_SECONDS))
        return token

    def session_user(self, token):
        return self._one(
            "SELECT users.id, username, name, role FROM sessions JOIN users "
            "ON users.id = user_id WHERE token = ? AND expires > ?",
            token_hash(token), time.time())

    def close_session(self, token):
        with self._open() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (token_hash(token),))

    # ---------- დოკუმენტები ----------
    def documents(self, user_id=None):
        return self._all(
            "SELECT documents.id, user_id, users.name AS owner, kind, title, filename,"
            " size, documents.created, status, processed FROM documents JOIN users ON users.id = user_id"
            " WHERE ? IS NULL OR user_id = ? ORDER BY documents.id DESC",
            user_id, user_id)

    def add_document(self, user_id, kind, title, filename, content):
        self.user(user_id)
        if kind not in KINDS:
            raise AppError(400, "აირჩიეთ დოკუმენტის ტიპი")
        title = text(title, "სათაური", 1, 120)
        filename = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', "_", str(filename or ""))[-150:]
        if os.path.splitext(filename)[1].lower() not in FILE_TYPES:
            raise AppError(400, "დაშვებულია: " + ", ".join(FILE_TYPES))
        if not content:
            raise AppError(400, "დოკუმენტი ცარიელია")
        if len(content) > MAX_FILE:
            raise AppError(413, "ფაილი 5 მბ-ზე დიდია")
        with self._open() as db:
            return db.execute(
                "INSERT INTO documents (user_id, kind, title, filename, size, content,"
                " created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, kind, title, filename, len(content), content,
                 time.time())).lastrowid

    def notify_upload(self, document_id, user):
        """ატვირთვის შეტყობინება ადმინისტრატორისთვის, მიმოწერის ფანჯარაში."""
        title = self.document_info(document_id, user)["title"]
        with self._open() as db:
            db.execute("INSERT INTO messages (user_id, from_admin, sender, body, created,"
                       " document_id) VALUES (?, 0, ?, ?, ?, ?)",
                       (user["id"], user["name"], f"ახალი დოკუმენტი: {title}",
                        time.time(), document_id))

    def document_info(self, document_id, viewer):
        """დოკუმენტის მონაცემები ფაილის შიგთავსის გარეშე."""
        found = self._one(
            "SELECT documents.id, user_id, users.name AS owner, kind, title, filename,"
            " size, documents.created, status, report, processed FROM documents"
            " JOIN users ON users.id = user_id WHERE documents.id = ?", document_id)
        if not found or (viewer["role"] != "admin" and found["user_id"] != viewer["id"]):
            raise AppError(404, "დოკუმენტი ვერ მოიძებნა")
        found["report"] = json.loads(found["report"] or "null")
        return found

    def read_content(self, document_id, start, length):
        found = self._one("SELECT substr(content, ?, ?) AS part FROM documents "
                          "WHERE id = ?", start + 1, length, document_id)
        if not found:
            raise ValueError("დოკუმენტი წაშლილია")
        return found["part"]

    def set_status(self, document_id, status):
        with self._open() as db:
            db.execute("UPDATE documents SET status = ? WHERE id = ?",
                       (status, document_id))

    def save_report(self, document_id, report):
        with self._open() as db:
            db.execute("UPDATE documents SET status = 'done', report = ?, processed = ? "
                       "WHERE id = ?", (json.dumps(report, ensure_ascii=False),
                                        time.time(), document_id))

    def document(self, document_id, viewer):
        found = self._one("SELECT * FROM documents WHERE id = ?", document_id)
        # სხვისი დოკუმენტი ჩვეულებრივი მომხმარებლისთვის „არ არსებობს“
        if not found or (viewer["role"] != "admin" and found["user_id"] != viewer["id"]):
            raise AppError(404, "დოკუმენტი ვერ მოიძებნა")
        return found

    def delete_document(self, document_id, viewer):
        self.document(document_id, viewer)
        with self._open() as db:
            db.execute("DELETE FROM documents WHERE id = ?", (document_id,))

    # ---------- მიმოწერა ----------
    def add_message(self, thread, sender, body):
        if self.user(thread)["role"] == "admin":
            raise AppError(400, "მიმოწერა იხსნება ჩვეულებრივ მომხმარებელთან")
        body = text(body, "შეტყობინება", 1, 2000)
        with self._open() as db:
            return db.execute(
                "INSERT INTO messages (user_id, from_admin, sender, body, created) "
                "VALUES (?, ?, ?, ?, ?)",
                (thread, sender["role"] == "admin", sender["name"], body,
                 time.time())).lastrowid

    def messages(self, thread, after=0):
        return self._all("SELECT id, from_admin, sender, body, created, quiz_id, document_id "
                         "FROM messages WHERE user_id = ? AND id > ? ORDER BY id",
                         thread, after)

    def mark_seen(self, thread, by_admin):
        unseen = ("FROM messages WHERE user_id = ? AND from_admin = ? AND seen = 0")
        if self._one("SELECT 1 " + unseen, thread, not by_admin):
            with self._open() as db:
                db.execute("UPDATE messages SET seen = 1 WHERE user_id = ? "
                           "AND from_admin = ?", (thread, not by_admin))

    def last_seen_id(self, thread, by_admin):
        return self._one("SELECT COALESCE(MAX(id), 0) AS id FROM messages WHERE "
                         "user_id = ? AND from_admin = ? AND seen = 1",
                         thread, by_admin)["id"]

    def unread(self, thread):
        return self._one("SELECT COUNT(*) AS n FROM messages WHERE user_id = ? "
                         "AND from_admin = 1 AND seen = 0", thread)["n"]

    def threads(self):
        return self._all(
            "SELECT users.id, name, username, COALESCE(m.body, '') AS last, "
            "COALESCE(m.created, 0) AS last_at, (SELECT COUNT(*) FROM messages WHERE "
            "user_id = users.id AND from_admin = 0 AND seen = 0) AS unread "
            "FROM users LEFT JOIN messages m ON m.id = (SELECT MAX(id) FROM messages "
            "WHERE user_id = users.id) WHERE role = 'user' "
            "ORDER BY last_at DESC, users.id")

    # ---------- ქვიზები ----------
    def send_quiz(self, thread, sender, topic):
        if self.user(thread)["role"] == "admin":
            raise AppError(400, "ქვიზი ეგზავნება ჩვეულებრივ მომხმარებელს")
        if topic not in TOPICS:
            raise AppError(400, "აირჩიეთ ქვიზის თემა")
        title, questions, now = TOPICS[topic][0], build(topic), time.time()
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM quizzes WHERE user_id = ? AND topic = ? "
                          "AND score IS NULL", (thread, topic)).fetchone():
                raise AppError(409, "ეს ქვიზი უკვე გაგზავნილია და პასუხს ელოდება")
            quiz = db.execute(
                "INSERT INTO quizzes (user_id, topic, title, questions, total, created) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (thread, topic, title, json.dumps(questions, ensure_ascii=False),
                 len(questions), now)).lastrowid
            db.execute("INSERT INTO messages (user_id, from_admin, sender, body, created,"
                       " quiz_id) VALUES (?, 1, ?, ?, ?, ?)",
                       (thread, sender["name"], f"ქვიზი: {title}", now, quiz))
        return quiz

    def quizzes(self, thread):
        return self._all("SELECT id, title, total, score FROM quizzes "
                         "WHERE user_id = ? ORDER BY id", thread)

    def quiz(self, quiz_id, viewer):
        found = self._one("SELECT * FROM quizzes WHERE id = ?", quiz_id)
        admin = viewer["role"] == "admin"
        if not found or (not admin and found["user_id"] != viewer["id"]):
            raise AppError(404, "ქვიზი ვერ მოიძებნა")
        questions = json.loads(found["questions"])
        # სწორ პასუხებს მხოლოდ ადმინისტრატორი ხედავს, ისიც დასრულების შემდეგ
        if not admin or found["score"] is None:
            for question in questions:
                del question["correct"]
        return {"id": quiz_id, "title": found["title"], "total": found["total"],
                "score": found["score"], "questions": questions,
                "answers": json.loads(found["answers"] or "null")}

    def answer_quiz(self, quiz_id, user, answers):
        found = self._one("SELECT * FROM quizzes WHERE id = ? AND user_id = ?",
                          quiz_id, user["id"])
        if not found:
            raise AppError(404, "ქვიზი ვერ მოიძებნა")
        questions = json.loads(found["questions"])
        if (not isinstance(answers, list) or len(answers) != len(questions)
                or any(type(answer) is not int or not 0 <= answer < len(item["options"])
                       for answer, item in zip(answers, questions))):
            raise AppError(400, "ყველა კითხვაზე პასუხი სავალდებულოა")
        score = sum(answer == item["correct"]
                    for answer, item in zip(answers, questions))
        with self._open() as db:
            saved = db.execute("UPDATE quizzes SET answers = ?, score = ? WHERE id = ? "
                               "AND score IS NULL", (json.dumps(answers), score, quiz_id))
            if not saved.rowcount:
                raise AppError(409, "ეს ქვიზი უკვე შევსებულია")
            db.execute("INSERT INTO messages (user_id, from_admin, sender, body, created) "
                       "VALUES (?, 0, ?, ?, ?)",
                       (user["id"], user["name"],
                        f"ქვიზი შევსებულია: {found['title']}, {score}/{len(questions)}",
                        time.time()))
        return {"score": score, "total": len(questions)}
