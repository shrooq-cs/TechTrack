import io
import json
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

from openpyxl import load_workbook

import ai
from app import create_app


class TechTrackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = create_app(self.tmp.name)
        self.c = self.app.test_client()
        self.post("/setup", username="admin", password="test-pass-1", demo="1")

    def post(self, url, **data):
        self.c.get("/login", follow_redirects=True)
        with self.c.session_transaction() as s:
            data["csrf"] = s.get("csrf", "")
        return self.c.post(url, data=data, follow_redirects=True)

    def text(self, url):
        r = self.c.get(url)
        self.assertEqual(r.status_code, 200, url)
        return r.get_data(as_text=True)

    def excel(self):
        r = self.c.get("/report.xlsx")
        self.assertEqual(r.status_code, 200)
        return load_workbook(io.BytesIO(r.data))

    def test_employee_report(self):
        self.post("/logout")
        send = dict(reporter="Sara", tag="tt-0006", issue="No signal")
        page = self.post("/report-problem", **send).get_data(as_text=True)
        self.assertIn("وصل بلاغك", page)
        code = re.search(r"B-[2-9A-Z]{6}", page)[0]
        track = lambda c: self.post("/track", code=c).get_data(as_text=True)
        self.assertIn("قيد المراجعة", track(code.lower()))
        self.assertIn("ما لقينا", track("B-ZZZZZZ"))
        self.assertIn("ما لقينا", track(""))
        self.assertIn("من قبل", self.post("/report-problem", **send).get_data(as_text=True))
        self.assertIn("طويل", self.post("/report-problem", reporter="a", tag="b", issue="x" * 501).get_data(as_text=True))
        self.post("/report-problem", reporter="Ali", tag="WRONG", issue="Broken")
        self.assertIn("/login", self.c.get("/alerts").location)
        self.assertIn("/login", self.c.post("/alerts/5/accept", data=self.token()).location)
        self.post("/login", username="admin", password="test-pass-1")
        self.assertIn("No signal", self.text("/alerts"))
        self.assertIn("غير موجود", self.text("/alerts"))
        self.post("/alerts/5/accept", device_id="6", priority="high")
        self.assertIn("No signal (Sara)", self.text("/devices/6"))
        self.assertIn("badge maintenance", self.text("/devices/6"))
        # بلاغ ثاني على جهاز في الصيانة ينقبل وينتقل للصيانة
        self.post("/report-problem", reporter="Mona", tag="TT-0006", issue="Broken stand")
        page = self.post("/alerts/7/accept", device_id="6", priority="low").get_data(as_text=True)
        self.assertIn("Broken stand (Mona)", page)
        self.assertIn("هذا طلب الصيانة", page)
        second = max(int(n) for n in re.findall(r"/maintenance/(\d+)/update", page))
        self.assertEqual(self.text("/devices").count(">TT-0006<"), 1)
        self.post(f"/maintenance/{second}/update", status="done")
        self.assertIn("badge maintenance", self.text("/devices/6"))
        self.assertEqual(self.c.post("/alerts/5/accept", data=self.token()).status_code, 404)
        self.assertIn("ما بدأ", track(code[2:]))
        ticket = max(int(n) for n in re.findall(r"/maintenance/(\d+)/update", self.text("/maintenance")))
        self.post(f"/maintenance/{ticket}/update", status="done", resolution="New cable")
        self.assertIn("New cable", track(code))
        self.assertIn("اكتب سبب", self.post("/alerts/6/reject").get_data(as_text=True))
        self.post("/alerts/6/reject", own="<i>No budget</i>")
        self.assertIn("&lt;i&gt;No budget", self.text("/alerts"))
        self.post("/alerts/3/reject", reason="r_dup")
        self.assertIn("البلاغ مكرر", track("B-DEMO44"))
        self.assertIn("البلاغ مكرر", [c.value for c in self.excel()["البلاغات"]["E"]])
        self.assertIn("مرفوض", self.text("/alerts"))

    def test_reports_are_remembered(self):
        self.post("/report-problem", reporter="Sara", tag="TT-0007", issue="Flicker")
        self.assertIn("Flicker", self.text("/track"))
        self.post("/logout")
        self.assertIn("Flicker", self.text("/track"))
        self.post("/track/forget")
        self.assertNotIn("Flicker", self.text("/track"))
        self.assertIn("Flicker", self.post("/track", reporter="sara", tag="tt-0007").get_data(as_text=True))
        self.assertIn("ما لقينا", self.post("/track", reporter="Ali", tag="TT-0007").get_data(as_text=True))

    def test_retired_device_is_refused(self):
        self.post("/report-problem", reporter="Sara", tag="TT-0012", issue="Old")
        self.assertIn("خارج الخدمة", self.post("/alerts/5/accept", device_id="12", priority="low").get_data(as_text=True))

    def test_assistant(self):
        info = self.c.get("/assistant/data").get_json()
        self.assertEqual(len(info["devices"]), 12)
        self.assertEqual([e["devices"] for e in info["employees"] if e["name"] == "سارة الحربي"], [["TT-0001"]])
        self.assertIn('data-smart=""', self.text("/"))
        self.assertEqual(self.c.post("/assistant/ask", data=self.token() | {"messages": "[]"}).status_code, 503)
        with open(f"{self.tmp.name}/api_key.txt", "w") as f:
            f.write("test-key\n")
        good = json.dumps([{"role": "user", "content": "hi"}])
        with mock.patch("ai.ask", return_value="هلا") as ask:
            r = self.c.post("/assistant/ask", data=self.token() | {"messages": good})
            self.assertEqual(r.get_json()["text"], "هلا")
            self.assertEqual(ask.call_args[0][0], "test-key")
        for bad in ("", "{}", "[]", '[{"role": "system", "content": "x"}]'):
            self.assertEqual(self.c.post("/assistant/ask", data=self.token() | {"messages": bad}).status_code, 400, bad)
        with mock.patch("ai.ask", side_effect=ai.AIError(429)):
            self.assertEqual(self.c.post("/assistant/ask", data=self.token() | {"messages": good}).status_code, 429)
        self.assertNotIn("test-key", self.text("/"))
        self.post("/logout")
        self.assertIn("/login", self.c.get("/assistant/data").location)
        self.assertNotIn("assistant.js", self.text("/welcome"))

    def test_ai_request(self):
        reply = io.BytesIO(json.dumps({"content": [{"type": "text", "text": "OK"}]}).encode())
        with mock.patch("urllib.request.urlopen", return_value=reply) as sent:
            self.assertEqual(ai.ask("k", [{"role": "user", "content": "س"}]), "OK")
        request = sent.call_args[0][0]
        self.assertEqual(request.get_header("X-api-key"), "k")
        self.assertEqual(json.loads(request.data)["messages"][0]["content"], "س")

    def test_old_database_is_upgraded(self):
        with tempfile.TemporaryDirectory() as folder:
            con = sqlite3.connect(f"{folder}/techtrack.db")
            con.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, reporter TEXT, tag TEXT, issue TEXT, "
                        "status TEXT DEFAULT 'new', sent_at TEXT)")
            con.execute("INSERT INTO alerts (reporter, tag, issue, sent_at) VALUES ('a', 'b', 'c', '2026-01-01')")
            con.commit()
            con.close()
            create_app(folder)
            create_app(folder)
            con = sqlite3.connect(f"{folder}/techtrack.db")
            self.assertEqual(con.execute("SELECT reporter, code, reason FROM alerts").fetchall(), [("a", "", "")])
            con.close()

    def token(self):
        with self.c.session_transaction() as s:
            return {"csrf": s["csrf"]}

    def test_all_pages_in_both_languages(self):
        for code in ("ar", "en"):
            self.c.get(f"/lang/{code}")
            for url in ("/", "/welcome", "/devices", "/devices/new", "/devices/1", "/devices/12", "/devices/1/edit",
                        "/employees", "/employees/new", "/employees/1", "/employees/1/edit", "/data?tab=devices", "/devices?status=available", "/movements", "/maintenance",
                        "/warranty", "/reports", "/data", "/alerts", "/report-problem", "/track"):
                self.text(url)
            self.assertEqual(len(self.excel().sheetnames), 6)

    def test_login_is_required(self):
        self.post("/logout")
        self.assertIn("/welcome", self.c.get("/").location)
        self.assertIn("تحت عينك", self.text("/welcome"))
        self.assertIn("/login", self.c.get("/devices").location)
        self.assertIn("/login", self.c.get("/report.xlsx").location)
        self.assertIn("غير صحيحة", self.post("/login", username="admin", password="wrong").get_data(as_text=True))
        self.post("/login", username="admin", password="test-pass-1")
        self.text("/devices")

    def test_post_without_token_is_refused(self):
        self.assertEqual(self.c.post("/devices/1/delete").status_code, 400)

    def test_assign_and_return(self):
        self.post("/devices/7/assign", employee_id="1")
        self.assertIn("إرجاع الجهاز", self.text("/devices/7"))
        self.assertIn("غير متاح", self.post("/devices/7/assign", employee_id="2").get_data(as_text=True))
        self.post("/devices/7/return")
        self.assertIn("تسليم الجهاز", self.text("/devices/7"))

    def test_maintenance_flow(self):
        self.post("/maintenance/new", device_id="7", issue="Broken", priority="high")
        self.assertIn('badge maintenance', self.text("/devices/7"))
        ticket = max(int(n) for n in re.findall(r"/maintenance/(\d+)/update", self.text("/maintenance")))
        self.post(f"/maintenance/{ticket}/update", status="done", resolution="Fixed cable")
        page = self.text("/devices/7")
        self.assertIn("badge available", page)
        self.assertIn("Fixed cable", page)

    def test_add_edit_delete_device(self):
        data = dict(tag="X-1", name="<b>PC</b>", type="desktop", warranty_end="2030-01-01")
        self.assertIn("&lt;b&gt;PC", self.post("/devices/new", **data).get_data(as_text=True))
        self.assertIn("مستخدم", self.post("/devices/new", **data).get_data(as_text=True))
        self.assertIn("التاريخ غير صحيح", self.post("/devices/new", tag="X-2", name="a", type="other",
                                                   warranty_end="abc").get_data(as_text=True))
        self.post("/devices/13/edit", tag="X-1", name="=1+1", type="desktop")
        cell = [c for c in self.excel()["الأجهزة"]["B"] if c.value == "=1+1"]
        self.assertEqual(cell[0].data_type, "s")
        self.post("/devices/13/delete")
        self.assertEqual(self.c.get("/devices/13").status_code, 404)

    def test_wipe_and_reload_demo(self):
        self.assertIn("احذف البيانات", self.post("/data/demo").get_data(as_text=True))
        self.post("/data/wipe")
        self.assertNotIn("TT-0001", self.text("/devices"))
        self.text("/")
        self.assertIn("ما فيه موظفون", self.text("/employees"))
        self.post("/data/demo")
        self.assertIn("TT-0001", self.text("/devices"))

    def test_history_is_kept(self):
        self.assertIn("سجل حركة", self.post("/devices/1/delete").get_data(as_text=True))
        self.text("/devices/1")

    def test_employee_leaves(self):
        page = self.post("/employees/5/delete").get_data(as_text=True)
        self.assertIn("تم حذف ريم الزهراني، وصارت الأجهزة متاحة: TT-0006", page)
        self.assertNotIn("ريم", self.text("/employees"))
        self.assertIn("badge available", self.text("/devices/6"))
        self.assertIn("ريم الزهراني", self.text("/movements"))
        self.assertEqual(self.c.get("/employees/5").status_code, 404)
        self.assertIn("في الصيانة يصير متاح", self.post("/employees/2/delete").get_data(as_text=True))

    def test_new_employee_gets_devices(self):
        self.assertIn("TT-0007", self.text("/employees/new"))
        # TT-0001 مع موظف ثاني، فما يتسلم حتى لو انرسل رقمه
        page = self.post("/employees/new", name="Mona {x}", department="IT", pick=["7", "9", "1"]).get_data(as_text=True)
        self.assertIn("تمت إضافة Mona {x}، وتسليمه: TT-0007، TT-0009", page)
        self.assertIn("Mona", self.text("/devices/7"))
        self.assertNotIn("Mona", self.text("/devices/1"))
        self.assertIn("اختر جهاز", self.post("/employees/6").get_data(as_text=True))
        self.assertIn("تم تسليم Mona {x}: TT-0005", self.post("/employees/6", pick="5").get_data(as_text=True))
        self.post("/devices/5/return", back="6")
        self.assertIn("badge available", self.text("/devices/5"))
        self.post("/employees/new", name="Temp")
        self.assertIn("تم حذف Temp", self.post("/employees/7/delete").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
