import base64
import binascii
import getpass
import json
import os
import re
import sys
import threading
import time
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

from database import FILE_TYPES, MAX_FILE, SESSION_SECONDS, AppError, Database
from processing import TITLES, Job
from quizzes import TOPICS
from session import ProcessSession

ROOT = Path(__file__).resolve().parent
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2"}
FILES = {"/" + path.relative_to(ROOT / "web").as_posix(): path
         for path in (ROOT / "web").rglob("*") if path.suffix in MIME}
FILES["/"] = FILES["/index.html"]
COOKIE = "monitor_session"
MAX_BODY = MAX_FILE * 4 // 3 + 64 * 1024
ONLINE_SECONDS = 8
MAX_AT_ONCE = 10  # რამდენი დოკუმენტი ეშვება ერთი დაჭერით


class App:
    """პლატფორმის ოპერაციები. user არის ის, ვინც მოთხოვნა გამოგზავნა."""

    def __init__(self, database):
        self.db = database
        self.revision = 0
        self._processes = {}  # დოკუმენტის ნომერი -> ProcessSession
        self._online = {}
        self._failures = {}
        self._lock = threading.Lock()

    def is_online(self, user_id):
        return time.time() - self._online.get(user_id, 0) < ONLINE_SECONDS

    def _changed(self):
        with self._lock:
            self.revision += 1

    # ---------- ყველასთვის ----------
    def info(self, user, data):
        return {"user": user}

    def register(self, user, data):
        # როლს რეგისტრაციისას თავად მომხმარებელი ირჩევს
        user_id = self.db.add_user(data, self._role(data))
        self._changed()
        return self._enter(user_id)

    @staticmethod
    def _role(data):
        return "admin" if data.get("role") == "admin" else "user"

    def login(self, user, data):
        key = str(data.get("username") or "").strip().lower()
        with self._lock:
            count, since = self._failures.get(key, (0, 0))
            if time.time() - since > 60:
                count = 0
        if count >= 5:
            raise AppError(429, "ბევრი მცდელობაა. სცადეთ ერთ წუთში")
        user_id = self.db.login(key, data.get("password"))
        with self._lock:
            if user_id is None:
                self._failures[key] = (count + 1, time.time())
            else:
                self._failures.pop(key, None)
        if user_id is None:
            raise AppError(401, "მომხმარებლის სახელი ან პაროლი არასწორია")
        return self._enter(user_id)

    def _enter(self, user_id):
        return {"user": self.db.user(user_id), "token": self.db.open_session(user_id)}

    # ---------- ავტორიზებული მომხმარებელი ----------
    def change_password(self, user, data):
        if self.db.login(user["username"], data.get("old")) is None:
            raise AppError(400, "მიმდინარე პაროლი არასწორია")
        self.db.set_password(user["id"], data.get("password"))
        return self._enter(user["id"])

    def documents(self, user, data):
        return self.db.documents(None if user["role"] == "admin" else user["id"])

    def add_document(self, user, data):
        owner = user["id"]
        if user["role"] == "admin" and data.get("user_id"):
            owner = int(data["user_id"])
        title = data.get("title")
        if "text" in data:
            content = str(data["text"]).strip().encode("utf-8")
            filename = f"{title}.txt"
        else:
            content = base64.b64decode(data.get("content") or "", validate=True)
            filename = data.get("filename")
        document = self.db.add_document(owner, data.get("kind"), title, filename, content)
        if user["role"] != "admin":
            self.db.notify_upload(document, user)
        self._changed()
        return {"id": document}

    def delete_document(self, user, data, document_id):
        self.db.delete_document(document_id, user)
        self._forget([document_id])
        self._changed()
        return {}

    def send(self, user, data):
        thread = int(data.get("thread") or 0) if user["role"] == "admin" else user["id"]
        return {"id": self.db.add_message(thread, user, data.get("body"))}

    def sync(self, user, data):
        """ბრაუზერი პერიოდულად იძახებს: ახალი შეტყობინებები და ვინ არის ონლაინ."""
        self._online[user["id"]] = time.time()
        admin = user["role"] == "admin"
        thread = int(data.get("thread") or 0) if admin else user["id"]
        reply = {"revision": self.revision, "messages": [], "seen": 0}
        if data.get("open") and thread:
            if data.get("visible"):
                self.db.mark_seen(thread, admin)
            reply["messages"] = self.db.messages(thread, int(data.get("after") or 0))
            reply["seen"] = self.db.last_seen_id(thread, admin)
            reply["quizzes"] = self.db.quizzes(thread)
            reply["documents"] = self._with_status(self.db.documents(thread))
        if admin:
            reply["threads"] = self.db.threads()
            for item in reply["threads"]:
                item["online"] = self.is_online(item["id"])
            reply["unread"] = sum(item["unread"] for item in reply["threads"])
            reply["waiting"] = len(self._waiting())
        else:
            reply["unread"] = self.db.unread(thread)
            reply["pending"] = [item for item in self.db.quizzes(thread)
                                if item["score"] is None]
            reply["online"] = any(self.is_online(item["id"]) for item in self.db.users()
                                  if item["role"] == "admin")
        return reply

    def quiz(self, user, data, quiz_id):
        return self.db.quiz(quiz_id, user)

    def answer_quiz(self, user, data, quiz_id):
        return self.db.answer_quiz(quiz_id, user, data.get("answers"))

    # ---------- დოკუმენტების დამუშავება ----------
    def _state(self, document_id):
        """მიმდინარე ან ბოლო გაშვების მდგომარეობა; None, თუ არ გაშვებულა."""
        with self._lock:
            process = self._processes.get(document_id)
        return process.snapshot() if process else None

    def _with_status(self, documents):
        for item in documents:
            state = self._state(item["id"])
            if state and state["running"]:
                item["status"] = "running"
        return documents

    def _waiting(self):
        return [item for item in self._with_status(self.db.documents())
                if item["status"] == "new"]

    def _forget(self, document_ids):
        for document_id in document_ids:
            with self._lock:
                process = self._processes.pop(document_id, None)
            if process:
                process.cancel()

    def processes(self, user, data):
        return self._with_status(self.documents(user, data))

    def process(self, user, data, document_id):
        document = self.db.document_info(document_id, user)
        state = self._state(document_id)
        if state is None:  # სერვერის გადატვირთვის შემდეგ მეხსიერებაში აღარ არის
            done = document["status"] == "done"
            state = {"running": False, "cancelling": False, "log": [],
                     "total": 100 if done else 0,
                     "steps": [{"title": title, "state": "done" if done else "pending",
                                "progress": 100 if done else 0} for title in TITLES]}
        self._with_status([document])
        return {"document": document, "state": state}

    # ---------- მხოლოდ ადმინისტრატორი ----------
    def users(self, user, data):
        return [dict(item, online=self.is_online(item["id"])) for item in self.db.users()]

    def add_user(self, user, data):
        user_id = self.db.add_user(data, self._role(data))
        self._changed()
        return {"id": user_id}

    def delete_user(self, user, data, user_id):
        if user_id == user["id"]:
            raise AppError(400, "საკუთარი ანგარიშის წაშლა შეუძლებელია")
        documents = [item["id"] for item in self.db.documents(user_id)]
        self.db.delete_user(user_id)
        self._forget(documents)
        self._changed()
        return {}

    def topics(self, user, data):
        return [{"id": key, "title": title, "total": len(questions)}
                for key, (title, questions) in TOPICS.items()]

    def send_quiz(self, user, data):
        return {"id": self.db.send_quiz(int(data.get("thread") or 0), user,
                                        data.get("topic"))}

    def start(self, user, data, document_id):
        document = self.db.document_info(document_id, user)
        job = Job(self.db, document, user["name"], self._changed)
        with self._lock:
            old = self._processes.get(document_id)
            if old is None or not old.snapshot()["running"]:
                self._processes[document_id] = process = ProcessSession(job.steps())
                process.start()
        self._changed()
        return self.process(user, data, document_id)

    def start_waiting(self, user, data):
        waiting = self._waiting()[-MAX_AT_ONCE:]
        for item in waiting:
            self.start(user, data, item["id"])
        return {"started": [item["id"] for item in waiting]}

    def cancel(self, user, data, document_id):
        with self._lock:
            process = self._processes.get(document_id)
        if process:
            process.cancel()
        return self.process(user, data, document_id)

    def reset_password(self, user, data, user_id):
        if user_id == user["id"]:
            raise AppError(400, "საკუთარი პაროლი შეცვალეთ „პაროლის“ ღილაკით")
        self.db.set_password(user_id, data.get("password"))
        return {}


# (მეთოდი, მისამართი): (ოპერაცია, ვის აქვს უფლება)
ROUTES = {
    ("GET", "/api/info"): (App.info, "all"),
    ("POST", "/api/register"): (App.register, "all"),
    ("POST", "/api/login"): (App.login, "all"),
    ("POST", "/api/password"): (App.change_password, "user"),
    ("GET", "/api/documents"): (App.documents, "user"),
    ("POST", "/api/documents"): (App.add_document, "user"),
    ("DELETE", "/api/documents/ID"): (App.delete_document, "user"),
    ("POST", "/api/messages"): (App.send, "user"),
    ("POST", "/api/sync"): (App.sync, "user"),
    ("GET", "/api/quizzes/ID"): (App.quiz, "user"),
    ("POST", "/api/quizzes/ID"): (App.answer_quiz, "user"),
    ("GET", "/api/process"): (App.processes, "user"),
    ("GET", "/api/process/ID"): (App.process, "user"),
    ("POST", "/api/process"): (App.start_waiting, "admin"),
    ("POST", "/api/process/ID"): (App.start, "admin"),
    ("POST", "/api/process/ID/cancel"): (App.cancel, "admin"),
    ("GET", "/api/topics"): (App.topics, "admin"),
    ("POST", "/api/quizzes"): (App.send_quiz, "admin"),
    ("GET", "/api/users"): (App.users, "admin"),
    ("POST", "/api/users"): (App.add_user, "admin"),
    ("DELETE", "/api/users/ID"): (App.delete_user, "admin"),
    ("POST", "/api/users/ID/password"): (App.reset_password, "admin"),
}


class Handler(BaseHTTPRequestHandler):
    app = None
    timeout = 30

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def do_DELETE(self):
        self._handle()

    def _handle(self):
        try:
            body = self._read()
            self._check_source()
            self._dispatch(urlsplit(self.path), body)
        except AppError as error:
            self._json({"error": str(error)}, error.status)
        except (ValueError, TypeError, AttributeError, OverflowError, binascii.Error):
            self._json({"error": "მოთხოვნა არასწორია"}, 400)
        except ConnectionError:
            pass
        except Exception as error:
            print(f"Server error: {error!r}", file=sys.stderr)
            self._json({"error": "სერვერის შეცდომა"}, 500)

    def _read(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > MAX_BODY:
            self.close_connection = True
            raise AppError(413, "ფაილი 5 მბ-ზე დიდია")
        return self.rfile.read(size) if size > 0 else b""

    def _check_source(self):
        """სხვა საიტიდან გამოგზავნილი მოთხოვნები უარყოფილია."""
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin = self.headers.get("Origin")
        if (self.headers.get("Host") not in hosts
                or origin and urlsplit(origin).netloc not in hosts):
            raise AppError(403, "მოთხოვნა უარყოფილია")

    def _dispatch(self, url, body):
        if self.command == "GET" and url.path in FILES:
            path = FILES[url.path]
            self._reply(200, MIME[path.suffix], path.read_bytes())
            return
        user = self._user()
        if self.command == "POST" and url.path == "/api/logout":
            if self._token():
                self.app.db.close_session(self._token())
            self._json({}, cookie="")
            return
        found = re.fullmatch(r"/api/documents/(\d{1,15})/file", url.path)
        if self.command == "GET" and found:
            self._require(user, "user")
            self._file(self.app.db.document(int(found[1]), user), url.query)
            return
        found = re.search(r"/(\d{1,15})(?=/|$)", url.path)
        pattern = url.path.replace(found[0], "/ID", 1) if found else url.path
        if (self.command, pattern) not in ROUTES:
            raise AppError(404, "მისამართი ვერ მოიძებნა")
        action, access = ROUTES[self.command, pattern]
        self._require(user, access)
        data = json.loads(body) if body else {}
        args = [int(found[1])] if found else []
        result = action(self.app, user, data, *args)
        token = result.pop("token", None) if isinstance(result, dict) else None
        self._json(result, cookie=token)

    def _require(self, user, access):
        if access != "all" and user is None:
            raise AppError(401, "გაიარეთ ავტორიზაცია")
        if access == "admin" and user["role"] != "admin":
            raise AppError(403, "ეს ოპერაცია მხოლოდ ადმინისტრატორს შეუძლია")

    def _token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return None
        return cookie.value if cookie else None

    def _user(self):
        token = self._token()
        return self.app.db.session_user(token) if token else None

    def _file(self, document, query):
        extension = os.path.splitext(document["filename"])[1].lower()
        mime, inline = FILE_TYPES[extension]
        mode = "inline" if inline and query != "download" else "attachment"
        self._reply(200, mime, document["content"], {
            "Content-Disposition": f"{mode}; filename*=UTF-8''"
                                   + quote(document["filename"], safe="")})

    def _json(self, data, status=200, cookie=None):
        headers = {}
        if cookie is not None:
            age = SESSION_SECONDS if cookie else 0
            headers["Set-Cookie"] = (f"{COOKIE}={cookie}; Path=/; HttpOnly; "
                                     f"SameSite=Strict; Max-Age={age}")
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._reply(status, "application/json; charset=utf-8", body, headers)

    def _reply(self, code, mime, body, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if mime.startswith("text/html"):
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' data:")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows-ზე ეს პარამეტრი დაკავებული პორტის განმეორებით გამოყენებას დაუშვებდა
    allow_reuse_address = os.name != "nt"


def create_server(database, port=8000, attempts=20):
    handler = type("BoundHandler", (Handler,), {"app": App(database)})
    for candidate in range(port, port + attempts):
        try:
            return Server(("127.0.0.1", candidate), handler)
        except OSError:
            continue
    raise SystemExit(f"No free port in {port}-{port + attempts - 1}")


def reset_admin(database):
    """პაროლის აღდგენა ტერმინალიდან: python web.py --reset-admin"""
    admins = {item["username"].lower(): item["id"] for item in database.users()
              if item["role"] == "admin"}
    if not admins:
        raise SystemExit("No administrator yet. Run web.py and register one in the browser.")
    print("Administrators:", ", ".join(admins))
    username = input("Username: ").strip().lower()
    if username not in admins:
        raise SystemExit("Not found")
    try:
        database.set_password(admins[username], getpass.getpass("New password (8+): "))
    except AppError:
        raise SystemExit("Password must be 8-128 characters") from None
    print("Password changed")


def main():
    database = Database(ROOT / "data" / "app.db")
    if "--reset-admin" in sys.argv:
        reset_admin(database)
        return
    server = create_server(database)
    url = f"http://localhost:{server.server_port}"
    print(f"Platform: {url}  (stop: Ctrl+C)", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
