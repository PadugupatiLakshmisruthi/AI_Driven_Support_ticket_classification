"""Support Ticket Classification & Prioritization - Flask web app."""
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import nlp

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("TICKET_DB", os.path.join(BASE_DIR, "tickets.db"))
STAFF_CODE = os.environ.get("STAFF_CODE", "STAFF2026")      # change before demo
REVIEW_MARGIN = float(os.environ.get("REVIEW_MARGIN", "0.30"))
STATUSES = ["Open", "In Progress", "Resolved"]
PRIORITIES = ["High", "Medium", "Low"]
PAGE_SIZE = 15

# ---- change these two lines to rename the app everywhere ----
APP_NAME = "Support Ticket AI"
APP_TITLE = "AI-Driven Support Ticket Classification & Prioritization"

app = Flask(__name__)
app.jinja_env.globals.update(
    APP_NAME=APP_NAME, APP_TITLE=APP_TITLE,
    CAT_ICONS={"Hardware": "bi-pc-display", "HR Support": "bi-people", "Access": "bi-key",
               "Miscellaneous": "bi-three-dots", "Storage": "bi-hdd", "Purchase": "bi-cart3",
               "Internal Project": "bi-kanban", "Administrative rights": "bi-shield-lock"},
    PRI_ICONS={"High": "bi-exclamation-triangle-fill", "Medium": "bi-exclamation-circle-fill",
               "Low": "bi-arrow-down-circle-fill"},
    STATUS_ICONS={"Open": "bi-circle", "In Progress": "bi-arrow-repeat",
                  "Resolved": "bi-check-circle-fill"},
)


def _secret_key():
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    return open(path).read().strip()


app.config.update(SECRET_KEY=_secret_key(), SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=64 * 1024)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'customer',
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id),
  subject TEXT NOT NULL, description TEXT NOT NULL,
  customer_name TEXT, customer_email TEXT, customer_phone TEXT,
  category_hint TEXT, category TEXT NOT NULL, priority TEXT NOT NULL,
  priority_reason TEXT, confidence_margin REAL, needs_review INTEGER DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'Open', corrected INTEGER DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  body TEXT NOT NULL, created_at TEXT NOT NULL);
"""


# ------------------------------------------------------------ database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.executescript(SCHEMA)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- auth
def current_user():
    uid = session.get("user_id")
    if uid is None:
        return None
    if "user" not in g:
        g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return g.user


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if current_user() is None:
            return redirect(url_for("login", next=request.path))
        return view(*a, **kw)
    return wrapped


def staff_required(view):
    @wraps(view)
    @login_required
    def wrapped(*a, **kw):
        if current_user()["role"] != "staff":
            abort(403)
        return view(*a, **kw)
    return wrapped


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


@app.before_request
def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not sent or sent != session.get("_csrf"):
            abort(400, "Form expired. Go back, refresh the page and try again.")


@app.context_processor
def inject_globals():
    return dict(csrf_token=csrf_token, me=current_user(), STATUSES=STATUSES,
                PRIORITIES=PRIORITIES, CATEGORIES=nlp.CATEGORIES)


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        code = request.form.get("staff_code", "").strip()
        error = None
        if not (2 <= len(name) <= 80):
            error = "Enter your name (2 to 80 characters)."
        elif "@" not in email or len(email) > 120:
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif code and code != STAFF_CODE:
            error = "Staff code is incorrect. Leave it empty to register as a customer."
        if error is None:
            try:
                get_db().execute(
                    "INSERT INTO users (name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                    (name, email, generate_password_hash(password),
                     "staff" if code else "customer", now()))
                get_db().commit()
                flash("Account created. Log in to continue.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                error = "An account with this email already exists."
        flash(error, "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//")
                            else url_for("tickets"))
        flash("Email or password is incorrect.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
def home():
    return redirect(url_for("tickets" if current_user() else "login"))


# ------------------------------------------------------------- tickets
def analyse(subject, description):
    text = f"{subject} {description}"
    category, margin, top3 = nlp.predict_category(text)
    priority, reason = nlp.rule_priority(text, category)
    return dict(category=category, margin=margin, top3=top3, priority=priority,
                reason=reason, needs_review=margin < REVIEW_MARGIN)


@app.route("/api/predict", methods=["POST"])
@login_required
def api_predict():
    data = request.get_json(silent=True) or {}
    text = str(data.get("description", ""))[:5000]
    if len(text.split()) < 3:
        return jsonify(ready=False)
    r = analyse(str(data.get("subject", ""))[:200], text)
    return jsonify(ready=True, category=r["category"], priority=r["priority"],
                   reason=r["reason"], needs_review=r["needs_review"],
                   top3=r["top3"])


@app.route("/submit", methods=["GET", "POST"])
@login_required
def submit():
    user = current_user()
    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        description = request.form.get("description", "").strip()
        name = request.form.get("customer_name", "").strip() or user["name"]
        email = request.form.get("customer_email", "").strip() or user["email"]
        phone = request.form.get("customer_phone", "").strip()[:30]
        hint = request.form.get("category_hint", "").strip()
        if hint not in nlp.CATEGORIES:
            hint = ""
        if not (5 <= len(subject) <= 200):
            flash("Subject must be 5 to 200 characters.", "danger")
        elif not (20 <= len(description) <= 5000):
            flash("Describe the issue in 20 to 5000 characters so it can be classified.", "danger")
        else:
            r = analyse(subject, description)
            ts = now()
            cur = get_db().execute(
                """INSERT INTO tickets (user_id,subject,description,customer_name,customer_email,
                   customer_phone,category_hint,category,priority,priority_reason,
                   confidence_margin,needs_review,status,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (user["id"], subject, description, name[:80], email[:120], phone, hint,
                 r["category"], r["priority"], r["reason"], r["margin"],
                 int(r["needs_review"]), "Open", ts, ts))
            get_db().commit()
            flash(f"Ticket #{cur.lastrowid} created: {r['category']}, {r['priority']} priority.",
                  "success")
            return redirect(url_for("ticket_detail", ticket_id=cur.lastrowid))
    return render_template("submit.html", form=request.form)


@app.route("/tickets")
@login_required
def tickets():
    user = current_user()
    where, args = [], []
    if user["role"] != "staff":
        where.append("t.user_id=?")
        args.append(user["id"])
    q = request.args.get("q", "").strip()
    if q:
        where.append("(t.subject LIKE ? OR t.description LIKE ? OR t.customer_name LIKE ?)")
        args += [f"%{q}%"] * 3
    filters = {k: request.args.get(k, "") for k in ("category", "priority", "status")}
    for col, val in filters.items():
        if val:
            where.append(f"t.{col}=?")
            args.append(val)
    if request.args.get("review") == "1":
        where.append("t.needs_review=1")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM tickets t {clause}", args).fetchone()[0]
    page = max(1, request.args.get("page", 1, type=int))
    rows = db.execute(
        f"""SELECT t.* FROM tickets t {clause}
            ORDER BY CASE t.status WHEN 'Resolved' THEN 1 ELSE 0 END,
                     CASE t.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
                     t.created_at DESC LIMIT ? OFFSET ?""",
        args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    pages = max(1, -(-total // PAGE_SIZE))
    own = "" if user["role"] == "staff" else "WHERE user_id=?"
    own_args = [] if user["role"] == "staff" else [user["id"]]
    r = db.execute(f"""SELECT COUNT(*), SUM(status='Open'), SUM(status='In Progress'),
                       SUM(status='Resolved'), SUM(priority='High' AND status!='Resolved')
                       FROM tickets {own}""", own_args).fetchone()
    stats = dict(total=r[0] or 0, open=r[1] or 0, progress=r[2] or 0,
                 resolved=r[3] or 0, high=r[4] or 0)
    return render_template("tickets.html", rows=rows, total=total, page=page, stats=stats,
                           pages=pages, q=q, filters=filters,
                           review=request.args.get("review") == "1")


@app.route("/tickets/<int:ticket_id>", methods=["GET", "POST"])
@login_required
def ticket_detail(ticket_id):
    user, db = current_user(), get_db()
    t = db.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if t is None or (user["role"] != "staff" and t["user_id"] != user["id"]):
        abort(404)
    if request.method == "POST":
        if user["role"] != "staff":
            abort(403)
        status = request.form.get("status", t["status"])
        category = request.form.get("category", t["category"])
        priority = request.form.get("priority", t["priority"])
        note = request.form.get("note", "").strip()[:2000]
        if status not in STATUSES or category not in nlp.CATEGORIES or priority not in PRIORITIES:
            abort(400)
        changed = (category != t["category"]) or (priority != t["priority"])
        db.execute("""UPDATE tickets SET status=?,category=?,priority=?,
                      corrected=?,needs_review=?,updated_at=? WHERE id=?""",
                   (status, category, priority, 1 if (changed or t["corrected"]) else 0,
                    0 if changed else t["needs_review"], now(), ticket_id))
        if note:
            db.execute("INSERT INTO notes (ticket_id,user_id,body,created_at) VALUES (?,?,?,?)",
                       (ticket_id, user["id"], note, now()))
        db.commit()
        flash("Ticket updated.", "success")
        return redirect(url_for("ticket_detail", ticket_id=ticket_id))
    notes = db.execute("""SELECT n.*, u.name FROM notes n JOIN users u ON u.id=n.user_id
                          WHERE ticket_id=? ORDER BY n.id""", (ticket_id,)).fetchall()
    return render_template("ticket_detail.html", t=t, notes=notes)


@app.route("/analytics")
@staff_required
def analytics():
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]

    def counts(col, order):
        got = {r[0]: r[1] for r in db.execute(f"SELECT {col}, COUNT(*) FROM tickets GROUP BY {col}")}
        return [(k, got.get(k, 0)) for k in order]

    by_category = sorted(counts("category", nlp.CATEGORIES), key=lambda x: -x[1])
    by_priority = counts("priority", PRIORITIES)
    by_status = counts("status", STATUSES)
    open_high = db.execute("SELECT COUNT(*) FROM tickets WHERE priority='High' AND status!='Resolved'").fetchone()[0]
    review = db.execute("SELECT COUNT(*) FROM tickets WHERE needs_review=1 AND status!='Resolved'").fetchone()[0]
    corrected = db.execute("SELECT COUNT(*) FROM tickets WHERE corrected=1").fetchone()[0]
    days = []
    for i in range(13, -1, -1):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        n = db.execute("SELECT COUNT(*) FROM tickets WHERE created_at LIKE ?", (d + "%",)).fetchone()[0]
        days.append((d[5:], n))
    return render_template("analytics.html", total=total, by_category=by_category,
                           by_priority=by_priority, by_status=by_status,
                           open_high=open_high, review=review, corrected=corrected,
                           days=days)


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def error(e):
    return render_template("error.html", e=e), e.code


init_db()

if __name__ == "__main__":
    app.run(debug=False, port=5000)
