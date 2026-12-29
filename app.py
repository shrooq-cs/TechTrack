"""TechTrack - نظام إدارة الأجهزة التقنية (Smart IT Asset Management System)."""
import json
import re
import secrets
import sqlite3
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from threading import Timer
from urllib.parse import urlsplit

from flask import (Flask, Response, abort, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import ai
from demo_data import add_demo_data
from excel import build
from i18n import TEXT

BASE = Path(__file__).resolve().parent
WARRANTY_SOON_DAYS = 30
DEVICE_TYPES = ["laptop", "desktop", "monitor", "printer", "phone", "network", "other"]
STATUSES = ["available", "assigned", "maintenance", "retired"]
PRIORITIES = ["high", "medium", "low"]
REASONS = ["r_dup", "r_other_cause", "r_missing"]
CODE_LETTERS = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # بدون 0 و O و 1 و I لأنها تتشابه


def load_secret_key(folder):
    """مفتاح سري خاص بكل جهاز، ينحفظ خارج GitHub."""
    path = folder / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text()


def create_app(data_dir=None):
    folder = Path(data_dir or BASE / "instance")
    folder.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=load_secret_key(folder),
        DATABASE=str(folder / "techtrack.db"),
        DATA_FOLDER=str(folder),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
        # تحديث قاعدة قديمة: نضيف الأعمدة الناقصة بدون ما تضيع البيانات
        have = {c[1] for c in con.execute("PRAGMA table_info(alerts)")}
        for name, kind in (("code", "TEXT NOT NULL DEFAULT ''"), ("reason", "TEXT NOT NULL DEFAULT ''"),
                           ("ticket_id", "INTEGER REFERENCES maintenance(id)")):
            if name not in have:
                con.execute(f"ALTER TABLE alerts ADD COLUMN {name} {kind}")
    con.close()
    register(app)
    return app


# ---------- أدوات مساعدة ----------

def lang():
    return session.get("lang", "ar")


def t(key):
    return TEXT[key][0 if lang() == "ar" else 1]


def say(key, kind="ok", **words):
    flash(t(key).format(**words), kind)


def field(name):
    return request.form.get(name, "").strip()


def new_code():
    return "B-" + "".join(secrets.choice(CODE_LETTERS) for _ in range(6))


def reason_text(value):
    return t(value) if value in REASONS else value


def is_date(value):
    try:
        date.fromisoformat(value)
        return len(value) == 10
    except ValueError:
        return False


def warranty_state(end):
    if not end:
        return "none"
    days = (date.fromisoformat(end) - date.today()).days
    if days < 0:
        return "expired"
    return "soon" if days <= WARRANTY_SOON_DAYS else "valid"


def register(app):
    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    def rows(sql, args=()):
        return db().execute(sql, args).fetchall()

    def row(sql, args=()):
        return db().execute(sql, args).fetchone()

    def run(sql, args=()):
        with db():
            return db().execute(sql, args)

    def get_or_404(sql, ident):
        found = row(sql, (ident,))
        if found is None:
            abort(404)
        return found

    def get_device(ident):
        return get_or_404("SELECT * FROM device_view WHERE id = ?", ident)

    @app.teardown_appcontext
    def close_db(_error):
        con = g.pop("db", None)
        if con is not None:
            con.close()

    @app.before_request
    def guard():
        if request.endpoint == "static":
            return None
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
                abort(400)
        if request.endpoint in ("set_lang", "welcome", "send_alert", "track", "track_forget"):
            return None
        has_user = row("SELECT 1 FROM users LIMIT 1")
        if not has_user:
            if request.endpoint == "setup":
                return None
            return redirect(url_for("welcome" if request.path == "/" else "setup"))
        g.user = row("SELECT * FROM users WHERE id = ?", (session.get("uid"),))
        if g.user is None and request.endpoint != "login":
            return redirect(url_for("welcome" if request.path == "/" else "login"))
        return None

    @app.context_processor
    def helpers():
        session.setdefault("csrf", secrets.token_hex(16))
        waiting = row("SELECT COUNT(*) FROM alerts WHERE status = 'new'")[0] if g.get("user") else 0
        return dict(t=t, ai_ready=bool(g.get("user") and ai.load_key(app.config["DATA_FOLDER"])), fmt=lambda key, **words: t(key).format(**words), waiting=waiting, lang=lang(), dir="rtl" if lang() == "ar" else "ltr",
                    csrf=session["csrf"], user=g.get("user"), warranty_state=warranty_state,
                    reason_text=reason_text, REASONS=REASONS, today=date.today().isoformat(), TYPES=DEVICE_TYPES,
                    STATUSES=STATUSES, PRIORITIES=PRIORITIES)

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", message=t("not_found")), 404

    @app.errorhandler(400)
    def bad_request(_error):
        return render_template("error.html", message=t("bad_request")), 400

    # ---------- الدخول ----------

    @app.route("/lang/<code>")
    def set_lang(code):
        if code in ("ar", "en"):
            session["lang"] = code
        ref = urlsplit(request.referrer or "")
        same_site = ref.netloc == request.host and not ref.path.startswith("//")
        return redirect(ref.path if same_site and ref.path else url_for("dashboard"))

    @app.route("/welcome")
    def welcome():
        signed_in = row("SELECT 1 FROM users WHERE id = ?", (session.get("uid"),))
        return render_template("welcome.html", signed_in=signed_in)

    # ---------- بلاغ الموظف (بدون تسجيل دخول) ----------

    @app.route("/report-problem", methods=["GET", "POST"])
    def send_alert():
        data = {k: field(k) for k in ("reporter", "tag", "issue")}
        if request.method == "POST":
            if not all(data.values()):
                say("required_missing", "bad")
            elif len(data["reporter"]) > 80 or len(data["tag"]) > 40 or len(data["issue"]) > 500:
                say("alert_long", "bad")
            elif row("SELECT 1 FROM alerts WHERE status = 'new' AND reporter = ? AND UPPER(tag) = UPPER(?) "
                     "AND issue = ?", tuple(data.values())):
                say("alert_dup", "bad")
            else:
                code = new_code()
                run("INSERT INTO alerts (reporter, tag, issue, sent_at, code) VALUES (?, ?, ?, ?, ?)",
                    (*data.values(), date.today().isoformat(), code))
                session["sent_code"] = code
                reply = redirect(url_for("send_alert"))
                # المتصفح يتذكر بلاغات صاحبه، فما يحتاج يحفظ الرقم
                reply.set_cookie("my_alerts", ".".join([code, *my_codes()][:20]), max_age=365 * 86400,
                                 httponly=True, samesite="Lax")
                return reply
        return render_template("send_alert.html", a=data, code=session.pop("sent_code", None))

    def my_codes():
        return [c for c in request.cookies.get("my_alerts", "").split(".") if re.fullmatch(r"B-[2-9A-Z]{6}", c)][:20]

    def find_alerts(where, args):
        return rows(f"""SELECT a.*, m.status repair, m.resolution FROM alerts a
                        LEFT JOIN maintenance m ON m.id = a.ticket_id
                        WHERE a.code != '' AND {where} ORDER BY a.id DESC""", args)

    @app.route("/track", methods=["GET", "POST"])
    def track():
        codes, found = my_codes(), []
        if request.method == "POST":
            code = field("code").upper().replace(" ", "")
            if code:
                found = find_alerts("a.code = ?", (code if code.startswith("B-") else "B-" + code,))
            elif field("reporter") and field("tag"):
                found = find_alerts("LOWER(a.reporter) = LOWER(?) AND UPPER(a.tag) = UPPER(?)",
                                    (field("reporter"), field("tag")))
            if not found:
                say("track_none", "bad")
        mine = find_alerts(f"a.code IN ({', '.join('?' * len(codes))})", codes) if codes else []
        return render_template("track.html", mine=mine, found=found)

    @app.post("/track/forget")
    def track_forget():
        reply = redirect(url_for("track"))
        reply.delete_cookie("my_alerts")
        say("forgotten")
        return reply

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        if row("SELECT 1 FROM users LIMIT 1"):
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username, password = field("username"), request.form.get("password", "")
            if not username or len(password) < 8:
                say("setup_rules", "bad")
            else:
                cur = run("INSERT INTO users (username, password_hash) VALUES (?, ?)",
                          (username, generate_password_hash(password)))
                if request.form.get("demo"):
                    with db():
                        add_demo_data(db())
                session["uid"] = cur.lastrowid
                return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="setup")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = row("SELECT * FROM users WHERE username = ?", (field("username"),))
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                keep = lang()
                session.clear()
                session["lang"], session["uid"] = keep, user["id"]
                return redirect(url_for("dashboard"))
            say("login_failed", "bad")
        return render_template("auth.html", mode="login")

    @app.post("/logout")
    def logout():
        keep = lang()
        session.clear()
        session["lang"] = keep
        return redirect(url_for("welcome"))

    # ---------- لوحة التحكم ----------

    @app.route("/")
    def dashboard():
        counts = dict.fromkeys(STATUSES, 0)
        counts.update({r["status"]: r["n"] for r in rows(
            "SELECT status, COUNT(*) n FROM device_view GROUP BY status")})
        limit = (date.today() + timedelta(days=WARRANTY_SOON_DAYS)).isoformat()
        return render_template(
            "dashboard.html", counts=counts, total=sum(counts.values()),
            tickets=rows("""SELECT m.*, d.tag, d.name device FROM maintenance m
                            JOIN devices d ON d.id = m.device_id WHERE m.status != 'done'
                            ORDER BY CASE m.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                                     m.opened_at LIMIT 6"""),
            warranties=rows("""SELECT * FROM device_view WHERE status != 'retired'
                               AND warranty_end BETWEEN ? AND ? ORDER BY warranty_end LIMIT 6""",
                            (date.today().isoformat(), limit)),
            moves=rows("""SELECT v.*, d.tag, d.name device, e.name employee FROM movements v
                          JOIN devices d ON d.id = v.device_id JOIN employees e ON e.id = v.employee_id
                          ORDER BY COALESCE(v.returned_at, v.assigned_at) DESC, v.id DESC LIMIT 6"""))

    # ---------- الأجهزة ----------

    @app.route("/devices")
    def devices():
        q, status, kind = (request.args.get(k, "").strip() for k in ("q", "status", "type"))
        sql, args = "SELECT * FROM device_view WHERE 1=1", []
        if q:
            sql += " AND (tag LIKE ? OR name LIKE ? OR serial LIKE ? OR location LIKE ? OR holder LIKE ?)"
            args += [f"%{q}%"] * 5
        if status in STATUSES:
            sql += " AND status = ?"
            args.append(status)
        if kind in DEVICE_TYPES:
            sql += " AND type = ?"
            args.append(kind)
        counts = dict(rows("SELECT status, COUNT(*) FROM device_view GROUP BY status"))
        return render_template("devices.html", devices=rows(sql + " ORDER BY tag", args), counts=counts,
                               q=q, status=status, kind=kind)

    def device_form(device=None):
        data = dict(device) if device else {"type": "laptop"}
        if request.method == "POST":
            data = {k: field(k) for k in ("tag", "name", "type", "serial", "location",
                                          "purchase_date", "warranty_end", "notes")}
            dates = [data[k] for k in ("purchase_date", "warranty_end") if data[k]]
            if not data["tag"] or not data["name"] or data["type"] not in DEVICE_TYPES:
                say("required_missing", "bad")
            elif not all(map(is_date, dates)):
                say("bad_date", "bad")
            elif len(dates) == 2 and dates[1] < dates[0]:
                say("warranty_before_purchase", "bad")
            else:
                try:
                    if device:
                        run(f"UPDATE devices SET {', '.join(k + ' = :' + k for k in data)} WHERE id = :id",
                            {**data, "id": device["id"]})
                        ident = device["id"]
                        say("saved")
                    else:
                        ident = run(f"INSERT INTO devices ({', '.join(data)}) "
                                    f"VALUES ({', '.join(':' + k for k in data)})", data).lastrowid
                        say("device_added", tag=data["tag"])
                    return redirect(url_for("device", ident=ident))
                except sqlite3.IntegrityError:
                    say("tag_taken", "bad")
        return render_template("device_form.html", d=data, editing=device)

    @app.route("/devices/new", methods=["GET", "POST"])
    def device_new():
        return device_form()

    @app.route("/devices/<int:ident>/edit", methods=["GET", "POST"])
    def device_edit(ident):
        return device_form(get_device(ident))

    @app.route("/devices/<int:ident>")
    def device(ident):
        return render_template(
            "device.html", d=get_device(ident),
            employees=rows("SELECT * FROM employees WHERE active = 1 ORDER BY name"),
            moves=rows("""SELECT v.*, e.name employee FROM movements v JOIN employees e ON e.id = v.employee_id
                          WHERE device_id = ? ORDER BY v.id DESC""", (ident,)),
            tickets=rows("SELECT * FROM maintenance WHERE device_id = ? ORDER BY id DESC", (ident,)))

    @app.post("/devices/<int:ident>/assign")
    def device_assign(ident):
        found = get_device(ident)
        employee = row("SELECT * FROM employees WHERE id = ? AND active = 1", (field("employee_id"),))
        if found["status"] != "available":
            say("not_available", "bad")
        elif employee is None:
            say("choose_employee", "bad")
        else:
            run("INSERT INTO movements (device_id, employee_id, assigned_at, note) VALUES (?, ?, ?, ?)",
                (ident, employee["id"], date.today().isoformat(), field("note")))
            say("assigned_ok", tag=found["tag"], name=employee["name"])
        return redirect(url_for("device", ident=ident))

    @app.post("/devices/<int:ident>/return")
    def device_return(ident):
        found = get_device(ident)
        run("UPDATE movements SET returned_at = ? WHERE device_id = ? AND returned_at IS NULL",
            (date.today().isoformat(), ident))
        say("returned_ok", tag=found["tag"])
        back = request.form.get("back", type=int)
        return redirect(url_for("employee", ident=back) if back else url_for("device", ident=ident))

    @app.post("/devices/<int:ident>/retire")
    def device_retire(ident):
        found = get_device(ident)
        if found["holder"] or found["status"] == "maintenance":
            say("cannot_retire", "bad")
        else:
            run("UPDATE devices SET retired = 1 - retired WHERE id = ?", (ident,))
            say("saved")
        return redirect(url_for("device", ident=ident))

    @app.post("/devices/<int:ident>/delete")
    def device_delete(ident):
        found = get_device(ident)
        try:
            run("DELETE FROM devices WHERE id = ?", (ident,))
        except sqlite3.IntegrityError:  # له سجل حركة أو صيانة
            say("device_has_history", "bad")
            return redirect(url_for("device", ident=ident))
        say("device_deleted", tag=found["tag"])
        return redirect(url_for("data", tab="devices") if field("back") else url_for("devices"))

    # ---------- الموظفون ----------

    def held_by(ident):
        return rows("""SELECT d.* FROM device_view d WHERE d.holder_id = ? ORDER BY d.tag""", (ident,))

    def free_devices():
        return rows("SELECT * FROM device_view WHERE status = 'available' ORDER BY tag")

    def get_employee(ident):
        return get_or_404("SELECT * FROM employees WHERE id = ? AND active = 1", ident)

    def give(ident):
        """يسلّم الأجهزة المؤشّر عليها، إذا كانت متاحة فعلًا، ويرجع أرقامها."""
        picked = set(request.form.getlist("pick"))
        chosen = [d for d in free_devices() if str(d["id"]) in picked]
        for d in chosen:
            db().execute("INSERT INTO movements (device_id, employee_id, assigned_at) VALUES (?, ?, ?)",
                         (d["id"], ident, date.today().isoformat()))
        return "، ".join(d["tag"] for d in chosen) if lang() == "ar" else ", ".join(d["tag"] for d in chosen)

    @app.route("/employees")
    def employees():
        people = rows("SELECT * FROM employees WHERE active = 1 ORDER BY name")
        return render_template("employees.html", people=[(e, held_by(e["id"])) for e in people])

    @app.route("/employees/<int:ident>", methods=["GET", "POST"])
    def employee(ident):
        found = get_employee(ident)
        if request.method == "POST":
            with db():
                tags = give(ident)
            if tags:
                say("given", name=found["name"], tags=tags)
            else:
                say("pick_first", "bad")
            return redirect(url_for("employee", ident=ident))
        return render_template("employee.html", e=found, held=held_by(ident), free=free_devices())

    def employee_form(employee=None):
        data = dict(employee) if employee else {}
        if request.method == "POST":
            data = {k: field(k) for k in ("name", "department", "email", "phone")}
            if not data["name"]:
                say("required_missing", "bad")
            elif employee:
                run("""UPDATE employees SET name = :name, department = :department,
                       email = :email, phone = :phone WHERE id = :id""", {**data, "id": employee["id"]})
                say("saved")
                return redirect(url_for("data"))
            else:
                with db():  # الموظف وأجهزته ينحفظون سوا
                    ident = db().execute("""INSERT INTO employees (name, department, email, phone)
                                            VALUES (:name, :department, :email, :phone)""", data).lastrowid
                    tags = give(ident)
                say("emp_added_given" if tags else "emp_added", name=data["name"], tags=tags)
                return redirect(url_for("data"))
        return render_template("employee_form.html", e=data, editing=employee, free=free_devices())

    @app.route("/employees/new", methods=["GET", "POST"])
    def employee_new():
        return employee_form()

    @app.route("/employees/<int:ident>/edit", methods=["GET", "POST"])
    def employee_edit(ident):
        return employee_form(get_employee(ident))

    @app.post("/employees/<int:ident>/delete")
    def employee_delete(ident):
        found, held = get_employee(ident), held_by(ident)
        with db():
            db().execute("UPDATE movements SET returned_at = ? WHERE employee_id = ? AND returned_at IS NULL",
                         (date.today().isoformat(), ident))
            if row("SELECT 1 FROM movements WHERE employee_id = ?", (ident,)):
                # يختفي من كل القوائم، ويبقى اسمه في سجل الحركة القديم فقط
                db().execute("UPDATE employees SET active = 0, email = '', phone = '' WHERE id = ?", (ident,))
            else:
                db().execute("DELETE FROM employees WHERE id = ?", (ident,))
        in_repair = any(d["status"] == "maintenance" for d in held)
        say("emp_freed_repair" if in_repair else "emp_freed" if held else "emp_deleted", name=found["name"],
            tags=("، " if lang() == "ar" else ", ").join(d["tag"] for d in held))
        return redirect(url_for("data"))

    # ---------- البلاغات ----------

    @app.route("/alerts")
    def alerts():
        return render_template(
            "alerts.html",
            alerts=rows("""SELECT a.*, d.id device_id, d.name device FROM alerts a
                           LEFT JOIN devices d ON UPPER(d.tag) = UPPER(a.tag)
                           ORDER BY a.status != 'new', a.id DESC"""),
            devices=rows("SELECT * FROM device_view WHERE status != 'retired' ORDER BY tag"))

    @app.post("/alerts/<int:ident>/accept")
    def alert_accept(ident):
        alert = get_or_404("SELECT * FROM alerts WHERE id = ? AND status = 'new'", ident)
        found = row("SELECT * FROM device_view WHERE id = ?", (field("device_id"),))
        if found is None or field("priority") not in PRIORITIES:
            say("required_missing", "bad")
        elif found["status"] == "retired":
            say("ticket_not_allowed", "bad")
        else:
            with db():  # الطلب والبلاغ يتغيّرون سوا
                ticket = db().execute(
                    "INSERT INTO maintenance (device_id, issue, priority, opened_at) VALUES (?, ?, ?, ?)",
                    (found["id"], f"{alert['issue']} ({alert['reporter']})", field("priority"),
                     date.today().isoformat())).lastrowid
                db().execute("UPDATE alerts SET status = 'accepted', tag = ?, ticket_id = ? WHERE id = ?",
                             (found["tag"], ticket, ident))
            say("alert_accepted")
            return redirect(url_for("maintenance"))
        return redirect(url_for("alerts"))

    @app.post("/alerts/<int:ident>/reject")
    def alert_reject(ident):
        get_or_404("SELECT * FROM alerts WHERE id = ? AND status = 'new'", ident)
        reason = field("own") or (field("reason") if field("reason") in REASONS else "")
        if not reason:
            say("reason_needed", "bad")
        elif len(reason) > 300:
            say("alert_long", "bad")
        else:
            run("UPDATE alerts SET status = 'rejected', reason = ? WHERE id = ?", (reason, ident))
            say("alert_rejected")
        return redirect(url_for("alerts"))

    # ---------- الحركة والصيانة والضمان ----------

    @app.route("/movements")
    def movements():
        return render_template("movements.html", moves=rows(
            """SELECT v.*, d.tag, d.name device, e.name employee FROM movements v
               JOIN devices d ON d.id = v.device_id JOIN employees e ON e.id = v.employee_id
               ORDER BY v.id DESC"""))

    @app.route("/maintenance")
    def maintenance():
        return render_template(
            "maintenance.html",
            tickets=rows("""SELECT m.*, d.tag, d.name device FROM maintenance m
                            JOIN devices d ON d.id = m.device_id
                            ORDER BY m.status = 'done', m.id DESC"""),
            devices=rows("SELECT * FROM device_view WHERE status != 'retired' ORDER BY tag"),
            chosen=request.args.get("device", type=int))

    @app.post("/maintenance/new")
    def ticket_new():
        found = row("SELECT * FROM device_view WHERE id = ?", (field("device_id"),))
        if found is None or not field("issue") or field("priority") not in PRIORITIES:
            say("required_missing", "bad")
        elif found["status"] == "retired":
            say("ticket_not_allowed", "bad")
        else:
            run("INSERT INTO maintenance (device_id, issue, priority, opened_at) VALUES (?, ?, ?, ?)",
                (found["id"], field("issue"), field("priority"), date.today().isoformat()))
            say("ticket_opened")
        return redirect(url_for("maintenance"))

    @app.post("/maintenance/<int:ident>/update")
    def ticket_update(ident):
        found = get_or_404("SELECT * FROM maintenance WHERE id = ?", ident)
        status = field("status")
        if found["status"] == "done" or status not in ("in_progress", "done"):
            abort(400)
        run("UPDATE maintenance SET status = ?, resolution = ?, closed_at = ? WHERE id = ?",
            (status, field("resolution") or found["resolution"],
             date.today().isoformat() if status == "done" else None, ident))
        say("saved")
        return redirect(url_for("maintenance"))

    @app.route("/warranty")
    def warranty():
        return render_template("warranty.html", devices=rows(
            """SELECT * FROM device_view WHERE warranty_end != '' AND status != 'retired'
               ORDER BY warranty_end"""))

    # ---------- البيانات ----------

    def stored():
        return {name: row(f"SELECT COUNT(*) n FROM {name}" + (" WHERE active = 1" if name == "employees" else ""))["n"]
                for name in ("devices", "employees", "movements", "maintenance", "alerts")}

    @app.route("/data")
    def data():
        people = rows("""SELECT e.*, (SELECT COUNT(*) FROM movements v
                                      WHERE v.employee_id = e.id AND v.returned_at IS NULL) held
                         FROM employees e WHERE active = 1 ORDER BY id DESC""")
        return render_template("data.html", stored=stored(), people=people,
                               devices=rows("SELECT * FROM device_view ORDER BY id DESC"),
                               tab="devices" if request.args.get("tab") == "devices" else "employees")

    @app.post("/data/wipe")
    def data_wipe():
        with db():  # كلها تنحذف سوا أو ما ينحذف شيء. حساب المسؤول يبقى
            for name in ("alerts", "movements", "maintenance", "devices", "employees"):
                db().execute(f"DELETE FROM {name}")
        say("wiped")
        return redirect(url_for("data"))

    @app.post("/data/demo")
    def data_demo():
        if any(stored().values()):
            say("demo_not_empty", "bad")
            return redirect(url_for("data"))
        with db():
            add_demo_data(db())
        say("demo_loaded")
        return redirect(url_for("dashboard"))

    # ---------- المساعد ----------

    @app.route("/assistant/data")
    def assistant_data():
        def items(sql, *args):
            return [dict(r) for r in rows(sql, args)]

        keys = [*STATUSES, *DEVICE_TYPES, *PRIORITIES, "open", "in_progress", "done"]
        words = {k: t(k) for k in keys} | {f"alert_{k}": t(k) for k in ("new", "accepted", "rejected")}
        devices = items("SELECT id, tag, name, type, status, COALESCE(holder, '') holder, location, purchase_date, "
                        "warranty_end FROM device_view ORDER BY tag")
        people = items("SELECT id, name, department FROM employees WHERE active = 1 ORDER BY name")
        held = {}
        for r in rows("SELECT holder_id, tag FROM device_view WHERE holder_id IS NOT NULL ORDER BY tag"):
            held.setdefault(r["holder_id"], []).append(r["tag"])
        for person in people:
            person["devices"] = held.get(person.pop("id"), [])
        return dict(
            today=date.today().isoformat(), words=words, devices=devices, employees=people,
            soonLimit=(date.today() + timedelta(days=WARRANTY_SOON_DAYS)).isoformat(),
            links={d["tag"]: url_for("device", ident=d["id"]) for d in devices},
            tickets=items("SELECT d.tag, m.issue, m.priority, m.status, m.opened_at, m.closed_at, m.resolution "
                          "FROM maintenance m JOIN devices d ON d.id = m.device_id ORDER BY m.id DESC"),
            alerts=items("SELECT reporter, tag, issue, status, sent_at FROM alerts ORDER BY id DESC"))

    @app.post("/assistant/ask")
    def assistant_ask():
        key, raw = ai.load_key(app.config["DATA_FOLDER"]), request.form.get("messages", "")
        if not key:
            return dict(error="no_key"), 503
        try:
            messages = [{"role": m["role"], "content": str(m["content"])} for m in json.loads(raw)]
            valid = messages and len(raw) < 400_000 and all(m["role"] in ("user", "assistant") for m in messages)
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            return dict(error="bad_request"), 400
        try:
            return dict(text=ai.ask(key, messages))
        except ai.AIError as error:
            return dict(error="ai"), 429 if error.status in (429, 529) else 502

    # ---------- التقارير ----------

    @app.route("/reports")
    def reports():
        return render_template(
            "reports.html",
            by_type=rows("""SELECT type, COUNT(*) total, SUM(status = 'available') available,
                            SUM(status = 'assigned') assigned, SUM(status = 'maintenance') maintenance,
                            SUM(status = 'retired') retired
                            FROM device_view GROUP BY type ORDER BY total DESC"""),
            by_dept=rows("""SELECT e.department, COUNT(*) n FROM movements v
                            JOIN employees e ON e.id = v.employee_id WHERE v.returned_at IS NULL
                            GROUP BY e.department ORDER BY n DESC"""),
            faulty=rows("""SELECT d.id, d.tag, d.name, COUNT(*) n FROM maintenance m
                           JOIN devices d ON d.id = m.device_id GROUP BY d.id ORDER BY n DESC, d.tag LIMIT 5"""))

    @app.route("/report.xlsx")
    def excel_report():
        def sheet(name, columns, sql):
            records = [[t(v) if kind == "word" else reason_text(v) if kind == "reason" else v for v, (_, kind) in zip(r, columns)] for r in rows(sql)]
            return t(name), [(t(label), kind) for label, kind in columns], records

        counts = dict(rows("SELECT status, COUNT(*) FROM device_view GROUP BY status"))
        one = lambda sql, *args: row(sql, args)[0]
        limit = (date.today() + timedelta(days=WARRANTY_SOON_DAYS)).isoformat()
        summary = [(t("total_devices"), sum(counts.values()))] + [(t(k), counts.get(k, 0)) for k in STATUSES] + [
            (t("employees"), one("SELECT COUNT(*) FROM employees WHERE active = 1")),
            (t("open_faults"), one("SELECT COUNT(*) FROM maintenance WHERE status != 'done'")),
            (t("new_alerts"), one("SELECT COUNT(*) FROM alerts WHERE status = 'new'")),
            (t("warranty_soon"), one("SELECT COUNT(*) FROM device_view WHERE status != 'retired' "
                                     "AND warranty_end BETWEEN ? AND ?", date.today().isoformat(), limit))]
        sheets = [
            sheet("devices", [("tag", "text"), ("device", "text"), ("type", "word"), ("serial", "text"),
                              ("status", "word"), ("holder", "text"), ("location", "text"),
                              ("purchase_date", "date"), ("warranty_end", "date")],
                  "SELECT tag, name, type, serial, status, holder, location, purchase_date, warranty_end "
                  "FROM device_view ORDER BY tag"),
            sheet("employees", [("name", "text"), ("department", "text"), ("email", "text"),
                                ("phone_no", "text"), ("held", "number")],
                  "SELECT name, department, email, phone, (SELECT COUNT(*) FROM movements v "
                  "WHERE v.employee_id = e.id AND v.returned_at IS NULL) FROM employees e WHERE e.active = 1 ORDER BY name"),
            sheet("movements", [("tag", "text"), ("device", "text"), ("employee", "text"),
                                ("assigned_at", "date"), ("returned_at", "date"), ("note", "text")],
                  "SELECT d.tag, d.name, e.name, v.assigned_at, v.returned_at, v.note FROM movements v "
                  "JOIN devices d ON d.id = v.device_id JOIN employees e ON e.id = v.employee_id ORDER BY v.id DESC"),
            sheet("maintenance_page", [("tag", "text"), ("device", "text"), ("issue", "text"), ("priority", "word"),
                                       ("status", "word"), ("opened_at", "date"), ("closed_at", "date"),
                                       ("resolution", "text")],
                  "SELECT d.tag, d.name, m.issue, m.priority, m.status, m.opened_at, m.closed_at, m.resolution "
                  "FROM maintenance m JOIN devices d ON d.id = m.device_id ORDER BY m.id DESC"),
            sheet("alerts", [("from_who", "text"), ("tag", "text"), ("issue", "text"), ("status", "word"),
                             ("reason", "reason"), ("sent_at", "date"), ("code", "text")],
                  "SELECT reporter, tag, issue, status, reason, sent_at, code FROM alerts ORDER BY id DESC"),
        ]
        return Response(build(summary, sheets, t("summary"), lang() == "ar"),
                        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": "attachment; filename=TechTrack-report.xlsx"})


if __name__ == "__main__":
    print("\n  TechTrack: http://127.0.0.1:5000\n")
    Timer(1.5, webbrowser.open, ["http://127.0.0.1:5000"]).start()
    create_app().run(host="127.0.0.1", port=5000)
