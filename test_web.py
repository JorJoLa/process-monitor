import base64
import io
import json
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import processing
from database import Database
from quizzes import TOPICS
from web import create_server

PASSWORD = "test-password"


class Client:
    """ერთი ბრაუზერის ანალოგი: ინახავს საკუთარ cookie-ს."""

    def __init__(self, url):
        self.url = url
        self.cookie = ""

    def raw(self, method, path, data=None, headers=None):
        body = None if data is None else json.dumps(data).encode()
        request = Request(self.url + path, body, method=method,
                          headers={"Cookie": self.cookie, **(headers or {})})
        try:
            reply = urlopen(request, timeout=10)
        except HTTPError as error:
            reply = error
        with reply:
            if reply.headers.get("Set-Cookie"):
                self.cookie = reply.headers["Set-Cookie"].split(";")[0]
            return reply.status, reply.headers, reply.read()

    def call(self, method, path, data=None, **options):
        status, _, body = self.raw(method, path, data, **options)
        return status, json.loads(body)


class PlatformTest(unittest.TestCase):
    def setUp(self):
        processing.PAUSE = 0.01
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        server = create_server(Database(self.path), port=8100)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.admin = self.enter("/api/register", "boss", role="admin")

    def enter(self, path, username, **extra):
        client = Client(self.url)
        status, reply = client.call("POST", path, {
            "username": username, "name": "სახელი " + username,
            "password": PASSWORD, **extra})
        self.assertEqual(status, 200, reply)
        client.id = reply["user"]["id"]
        client.role = reply["user"]["role"]
        return client

    def letter(self, client, title="წერილი", **extra):
        return client.call("POST", "/api/documents", {
            "kind": "letter", "title": title, "text": "გამარჯობა", **extra})

    # ---------- რეგისტრაცია და ავტორიზაცია ----------
    def test_register_login_logout(self):
        nino = self.enter("/api/register", "nino")
        self.assertEqual(nino.call("GET", "/api/info")[1]["user"]["username"], "nino")
        old = nino.cookie
        nino.call("POST", "/api/logout")
        nino.cookie = old
        self.assertEqual(nino.call("GET", "/api/documents")[0], 401)
        self.assertEqual(self.enter("/api/login", "NINO").id, nino.id)

    def test_wrong_password_and_limit(self):
        client = Client(self.url)
        wrong = {"username": "boss", "password": "wrong-password"}
        codes = [client.call("POST", "/api/login", wrong)[0] for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_invalid_registration(self):
        client = Client(self.url)
        good = {"username": "gio", "name": "გიო", "password": PASSWORD}
        for change in ({"username": "ab"}, {"username": "გიორგი"}, {"name": ""},
                       {"password": "short"}, {"password": None}):
            self.assertEqual(client.call("POST", "/api/register", {**good, **change})[0], 400)
        self.assertEqual(client.call("POST", "/api/register",
                                     {**good, "username": "BOSS"})[0], 409)

    def test_role_is_chosen_at_registration(self):
        for number, (role, expected) in enumerate((
                ("admin", "admin"), ("user", "user"), ("other", "user"))):
            client = self.enter("/api/register", f"person{number}", role=role)
            self.assertEqual(client.role, expected)
            self.assertEqual(client.call("GET", "/api/users")[0],
                             200 if expected == "admin" else 403)

    def test_password_is_not_stored(self):
        self.assertNotIn(PASSWORD.encode(), self.path.read_bytes())

    def test_change_password_closes_other_sessions(self):
        first = self.enter("/api/register", "nino")
        second = self.enter("/api/login", "nino")
        self.assertEqual(first.call("POST", "/api/password", {
            "old": "bad", "password": "new-password"})[0], 400)
        self.assertEqual(first.call("POST", "/api/password", {
            "old": PASSWORD, "password": "new-password"})[0], 200)
        self.assertEqual(first.call("GET", "/api/documents")[0], 200)
        self.assertEqual(second.call("GET", "/api/documents")[0], 401)

    # ---------- დოკუმენტები ----------
    def test_user_adds_opens_and_deletes_file(self):
        nino = self.enter("/api/register", "nino")
        content = b"%PDF-1.4 test"
        _, reply = nino.call("POST", "/api/documents", {
            "kind": "cv", "title": "ჩემი CV", "filename": "სივი.pdf",
            "content": base64.b64encode(content).decode()})
        path = f"/api/documents/{reply['id']}"
        status, headers, body = nino.raw("GET", path + "/file")
        self.assertEqual((status, body), (200, content))
        self.assertEqual(headers["Content-Type"], "application/pdf")
        self.assertEqual(nino.call("DELETE", path)[0], 200)
        self.assertEqual(nino.call("GET", "/api/documents")[1], [])

    def test_users_cannot_touch_foreign_documents(self):
        nino, gio = (self.enter("/api/register", name) for name in ("nino", "gio"))
        path = f"/api/documents/{self.letter(nino)[1]['id']}"
        self.assertEqual(gio.call("GET", "/api/documents")[1], [])
        self.assertEqual(gio.raw("GET", path + "/file")[0], 404)
        self.assertEqual(gio.call("DELETE", path)[0], 404)
        self.letter(gio, user_id=nino.id)
        self.assertEqual(len(nino.call("GET", "/api/documents")[1]), 1)

    def test_bad_files_are_rejected(self):
        nino = self.enter("/api/register", "nino")
        big = base64.b64encode(b"x" * (5 * 1024 * 1024 + 1)).decode()
        for filename, content, code in (("a.html", "eA==", 400), ("a.pdf", "", 400),
                                        ("a.pdf", "%%%", 400), ("a.pdf", big, 413)):
            self.assertEqual(nino.call("POST", "/api/documents", {
                "kind": "cv", "title": "x", "filename": filename,
                "content": content})[0], code)

    # ---------- ადმინისტრატორი ----------
    def test_admin_manages_everything(self):
        nino = self.enter("/api/register", "nino")
        document = self.letter(nino)[1]["id"]
        self.assertEqual(self.admin.raw("GET", f"/api/documents/{document}/file")[0], 200)
        self.letter(self.admin, "დამატებულია", user_id=nino.id)
        self.assertEqual(len(nino.call("GET", "/api/documents")[1]), 2)
        self.assertEqual(self.admin.call("DELETE", f"/api/documents/{document}")[0], 200)
        self.assertEqual(self.admin.call("POST", f"/api/users/{nino.id}/password",
                                         {"password": "from-admin"})[0], 200)
        self.assertEqual(self.admin.call("DELETE", f"/api/users/{nino.id}")[0], 200)
        self.assertEqual(self.admin.call("GET", "/api/documents")[1], [])
        self.assertEqual(self.admin.call("DELETE", f"/api/users/{self.admin.id}")[0], 400)

    def test_admin_pages_are_closed_for_others(self):
        nino = self.enter("/api/register", "nino")
        for client, code in ((nino, 403), (Client(self.url), 401)):
            for method, path in (("GET", "/api/users"), ("POST", "/api/users"),
                                 ("DELETE", f"/api/users/{self.admin.id}"),
                                 ("POST", f"/api/users/{self.admin.id}/password")):
                self.assertEqual(client.call(method, path)[0], code)

    # ---------- მიმოწერა ----------
    def test_chat(self):
        nino, gio = (self.enter("/api/register", name) for name in ("nino", "gio"))
        nino.call("POST", "/api/messages", {"body": "გამარჯობა"})
        state = self.admin.call("POST", "/api/sync", {})[1]
        self.assertEqual(state["unread"], 1)
        view = {"thread": nino.id, "open": True, "visible": True}
        self.assertEqual(self.admin.call("POST", "/api/sync", view)[1]
                         ["messages"][0]["body"], "გამარჯობა")
        self.assertEqual(self.admin.call("POST", "/api/sync", {})[1]["unread"], 0)
        self.admin.call("POST", "/api/messages", {"thread": nino.id, "body": "გისმენთ"})
        state = nino.call("POST", "/api/sync", {"open": True})[1]
        self.assertEqual([m["body"] for m in state["messages"]], ["გამარჯობა", "გისმენთ"])
        self.assertTrue(state["online"])
        self.assertGreater(state["seen"], 0)
        spy = gio.call("POST", "/api/sync", {"thread": nino.id, "open": True})[1]
        self.assertEqual(spy["messages"], [])

    # ---------- ქვიზები ----------
    def test_quiz_topics(self):
        self.assertEqual(len(TOPICS), 4)
        for _, questions in TOPICS.values():
            self.assertEqual(len(questions), 10)
            for _, *options in questions:
                self.assertEqual(len(set(options)), 4)

    def test_quiz_is_sent_answered_and_scored(self):
        nino, gio = (self.enter("/api/register", name) for name in ("nino", "gio"))
        order = {"thread": nino.id, "topic": "python"}
        quiz = self.admin.call("POST", "/api/quizzes", order)[1]["id"]
        self.assertEqual(self.admin.call("POST", "/api/quizzes", order)[0], 409)
        state = nino.call("POST", "/api/sync", {"open": True})[1]
        self.assertEqual(state["messages"][0]["quiz_id"], quiz)
        self.assertEqual(len(state["pending"]), 1)

        path = f"/api/quizzes/{quiz}"
        questions = nino.call("GET", path)[1]["questions"]
        self.assertNotIn("correct", questions[0])
        right = {text: options[0] for text, *options in TOPICS["python"][1]}
        answers = [item["options"].index(right[item["text"]]) for item in questions]
        answers[0] = (answers[0] + 1) % 4
        for bad in (None, [], answers[:9], answers[:9] + [None], answers[:9] + [4]):
            self.assertEqual(nino.call("POST", path, {"answers": bad})[0], 400)
        self.assertEqual(gio.call("GET", path)[0], 404)
        self.assertEqual(gio.call("POST", path, {"answers": answers})[0], 404)
        self.assertEqual(nino.call("POST", path, {"answers": answers})[1]["score"], 9)
        self.assertEqual(nino.call("POST", path, {"answers": answers})[0], 409)

        self.assertNotIn("correct", nino.call("GET", path)[1]["questions"][0])
        review = self.admin.call("GET", path)[1]
        self.assertEqual((review["score"], review["answers"]), (9, answers))
        self.assertIn("correct", review["questions"][0])
        self.assertEqual(self.admin.call("POST", "/api/sync", {})[1]["unread"], 1)
        self.assertEqual(nino.call("POST", "/api/sync", {})[1]["pending"], [])

    def test_user_cannot_send_quiz(self):
        nino = self.enter("/api/register", "nino")
        order = {"thread": nino.id, "topic": "python"}
        self.assertEqual(nino.call("POST", "/api/quizzes", order)[0], 403)
        self.assertEqual(nino.call("GET", "/api/topics")[0], 403)
        self.assertEqual(self.admin.call("POST", "/api/quizzes",
                                         {**order, "topic": "other"})[0], 400)

    # ---------- პროცესი და სერვერი ----------
    def upload(self, client, filename, content):
        return client.call("POST", "/api/documents", {
            "kind": "cv", "title": filename, "filename": filename,
            "content": base64.b64encode(content).decode()})[1]["id"]

    def finish(self, client, document):
        for _ in range(500):
            reply = client.call("GET", f"/api/process/{document}")[1]
            if not reply["state"]["running"]:
                return reply
            time.sleep(0.01)
        self.fail("პროცესი არ დასრულდა")

    def test_upload_notifies_admin_who_runs_the_process(self):
        nino, gio = (self.enter("/api/register", name) for name in ("nino", "gio"))
        text = "ვიცი Python და MySQL. JavaScript. nino@example.com, 555 12 34 56"
        document = self.upload(nino, "cv.txt", text.encode())
        state = self.admin.call("POST", "/api/sync", {"thread": nino.id, "open": True})[1]
        self.assertEqual((state["unread"], state["waiting"]), (1, 1))
        self.assertEqual(state["messages"][0]["document_id"], document)

        path = f"/api/process/{document}"
        self.assertEqual(nino.call("POST", path)[0], 403)
        self.assertEqual(gio.call("GET", path)[0], 404)
        self.assertEqual(gio.call("GET", "/api/process")[1], [])
        self.assertTrue(self.admin.call("POST", path)[1]["state"]["running"])
        reply = self.finish(self.admin, document)
        self.assertEqual(reply["document"]["owner"], "სახელი nino")
        self.assertEqual(reply["document"]["status"], "done")
        report = reply["document"]["report"]
        self.assertEqual(report["skills"], ["Python", "JavaScript", "SQL"])
        self.assertEqual(report["emails"], ["nino@example.com"])
        self.assertEqual(report["phones"], ["555 12 34 56"])
        self.assertEqual(self.finish(nino, document)["document"]["report"], report)
        self.assertEqual(self.admin.call("POST", "/api/sync", {})[1]["waiting"], 0)

    def test_word_and_broken_files(self):
        nino = self.enter("/api/register", "nino")
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            archive.writestr("word/document.xml", '<d xmlns:w="w"><w:p><w:t>Linux </w:t>'
                             "<w:t>და Git</w:t></w:p></d>")
        good = self.upload(nino, "cv.docx", packed.getvalue())
        fake = self.upload(nino, "cv.pdf", b"not a pdf")
        cut = self.upload(nino, "cut.docx", packed.getvalue()[:60])
        started = self.admin.call("POST", "/api/process")[1]["started"]
        self.assertEqual(sorted(started), [good, fake, cut])
        self.assertEqual(self.finish(self.admin, good)["document"]["report"]["skills"],
                         ["Git", "Linux"])
        for broken in (fake, cut):
            reply = self.finish(self.admin, broken)
            self.assertEqual(reply["document"]["status"], "error")
            self.assertIn("შეცდომა", " ".join(reply["state"]["log"]))

    def test_cancel_and_delete_while_running(self):
        processing.PAUSE = 0.05
        nino = self.enter("/api/register", "nino")
        document = self.upload(nino, "cv.txt", b"text")
        path = f"/api/process/{document}"
        self.admin.call("POST", path)
        self.admin.call("POST", path + "/cancel")
        reply = self.finish(self.admin, document)
        self.assertEqual(reply["state"]["log"][-1], "პროცესი გაუქმდა")
        self.assertEqual(reply["document"]["status"], "new")
        self.admin.call("POST", path)
        self.assertEqual(nino.call("DELETE", f"/api/documents/{document}")[0], 200)
        self.assertEqual(self.admin.call("GET", path)[0], 404)
        self.assertEqual(self.admin.call("GET", "/api/process")[1], [])

    def test_foreign_site_and_unknown_path(self):
        self.assertEqual(self.admin.call("GET", "/api/users", headers={
            "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.admin.call("GET", "/../web.py")[0], 404)
        self.assertEqual(self.admin.raw("GET", "/")[0], 200)


if __name__ == "__main__":
    unittest.main()
