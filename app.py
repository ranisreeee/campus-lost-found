"""Campus Lost & Found Portal: a Flask + SQLite web application.

Run with:  python app.py
Create an admin with:  flask --app app create-admin
"""
import os
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from functools import wraps

import click
from flask import (Flask, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
SCHEMA_FILE = os.path.join(BASE_DIR, "schema.sql")
SECRET_KEY_FILE = os.path.join(BASE_DIR, ".secret_key")

MAX_IMAGE_BYTES = 5 * 1024 * 1024   # 5 MB
PER_PAGE = 12

CATEGORIES = [
    "Electronics", "ID & Cards", "Wallets & Money", "Keys", "Bags",
    "Books & Notes", "Clothing", "Water Bottles & Lunch Boxes",
    "Accessories & Jewellery", "Sports Gear", "Other",
]

# Optional: restrict sign-ups to your college email domain, e.g. "mycollege.edu.in"
COLLEGE_EMAIL_DOMAIN = os.environ.get("COLLEGE_EMAIL_DOMAIN", "").strip().lower()

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def load_secret_key():
    """Use SECRET_KEY from the environment, or create one and keep it on disk
    so logins survive a server restart."""
    from_env = os.environ.get("SECRET_KEY")
    if from_env:
        return from_env
    if os.path.exists(SECRET_KEY_FILE):
        with open(SECRET_KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(SECRET_KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key)
    return key


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret_key(),
    DATABASE=os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "lostfound.db")),
    MAX_CONTENT_LENGTH=MAX_IMAGE_BYTES + 512 * 1024,   # image + form fields
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",  # set to 1 behind HTTPS
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# --------------------------------------------------------------------------
# Database helpers
# --------------------------------------------------------------------------
def get_db():
    """One SQLite connection per request."""
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")   # enforce relationships
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create the tables if they do not exist yet. Existing data is kept."""
    with open(SCHEMA_FILE, encoding="utf-8") as f:
        script = f.read()
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.executescript(script)
    conn.commit()
    conn.close()


init_db()


# --------------------------------------------------------------------------
# Security helpers: CSRF, auth decorators, safe redirects, headers
# --------------------------------------------------------------------------
def get_csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = get_csrf_token


@app.before_request
def load_user_and_check_csrf():
    g.user = None
    if request.endpoint == "static":
        return
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT id, name, email, is_admin FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if g.user is None:          # account was removed
            session.clear()
    if request.method == "POST":
        expected = session.get("_csrf", "")
        sent = request.form.get("_csrf", "")
        if not expected or not secrets.compare_digest(expected, sent):
            abort(400)


@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; script-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    return response


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Log in to continue.", "info")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Log in to continue.", "info")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        if not g.user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def safe_next(target, fallback):
    """Only follow redirects that stay on this site (prevents open redirects)."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return fallback


@app.context_processor
def inject_globals():
    return {"today": date.today().isoformat(), "categories": CATEGORIES,
            "year": date.today().year}


@app.template_filter("pretty_date")
def pretty_date(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return value


# --------------------------------------------------------------------------
# Item helpers: validation, images
# --------------------------------------------------------------------------
def get_item_or_404(item_id):
    item = get_db().execute(
        """SELECT i.*, u.name AS poster_name
           FROM items i JOIN users u ON u.id = i.user_id
           WHERE i.id = ?""", (item_id,)
    ).fetchone()
    if item is None:
        abort(404)
    return item


def is_owner(item):
    return g.user is not None and g.user["id"] == item["user_id"]


def validate_item_form(form):
    """Return (clean_data, errors). Mirrors the checks done in the browser."""
    data = {
        "name": form.get("name", "").strip(),
        "description": form.get("description", "").strip(),
        "category": form.get("category", "").strip(),
        "date_event": form.get("date_event", "").strip(),
        "location": form.get("location", "").strip(),
        "contact": form.get("contact", "").strip(),
    }
    errors = {}
    if not 3 <= len(data["name"]) <= 100:
        errors["name"] = "Enter an item name between 3 and 100 characters."
    if not 10 <= len(data["description"]) <= 1000:
        errors["description"] = "Describe the item in 10 to 1000 characters (colour, brand, marks)."
    if data["category"] not in CATEGORIES:
        errors["category"] = "Choose a category from the list."
    try:
        picked = datetime.strptime(data["date_event"], "%Y-%m-%d").date()
        if picked > date.today():
            errors["date_event"] = "The date can't be in the future."
    except ValueError:
        errors["date_event"] = "Enter a valid date."
    if not 2 <= len(data["location"]) <= 120:
        errors["location"] = "Enter the place on campus (2 to 120 characters)."
    if not 5 <= len(data["contact"]) <= 150:
        errors["contact"] = "Enter an email or phone number (5 to 150 characters)."
    return data, errors


def check_image(file):
    """Look at the file's first bytes (not its name) and return the extension.
    Raises ValueError if it isn't a real JPG, PNG, GIF or WebP image."""
    header = file.stream.read(16)
    file.stream.seek(0)
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return ".webp"
    raise ValueError("Upload a JPG, PNG, GIF or WebP image.")


def save_image(file, ext):
    filename = uuid.uuid4().hex + ext        # random name: no clashes, no path tricks
    file.save(os.path.join(UPLOAD_FOLDER, filename))
    return filename


def delete_image(filename):
    if not filename:
        return
    try:
        os.remove(os.path.join(UPLOAD_FOLDER, os.path.basename(filename)))
    except FileNotFoundError:
        pass


def like_pattern(text):
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# --------------------------------------------------------------------------
# Public pages
# --------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    recent = db.execute(
        "SELECT * FROM items WHERE status = 'active' ORDER BY created_at DESC, id DESC LIMIT 8"
    ).fetchall()
    stats = db.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN type = 'lost'  AND status = 'active' THEN 1 END), 0) AS lost,
             COALESCE(SUM(CASE WHEN type = 'found' AND status = 'active' THEN 1 END), 0) AS found,
             COALESCE(SUM(CASE WHEN status = 'resolved' THEN 1 END), 0) AS resolved
           FROM items"""
    ).fetchone()
    return render_template("index.html", recent=recent, stats=stats)


@app.route("/items")
def browse():
    db = get_db()
    q = request.args.get("q", "").strip()[:100]
    kind = request.args.get("type", "")
    category = request.args.get("category", "")
    location = request.args.get("location", "").strip()[:100]
    page = max(request.args.get("page", 1, type=int), 1)

    if kind not in ("lost", "found"):
        kind = ""
    if category not in CATEGORIES:
        category = ""

    where, params = ["status = 'active'"], []
    for word in q.split()[:5]:                      # every word must match name or description
        where.append("(name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')")
        params += [like_pattern(word)] * 2
    if kind:
        where.append("type = ?")
        params.append(kind)
    if category:
        where.append("category = ?")
        params.append(category)
    if location:
        where.append("location LIKE ? ESCAPE '\\'")
        params.append(like_pattern(location))
    where_sql = " AND ".join(where)

    total = db.execute(f"SELECT COUNT(*) FROM items WHERE {where_sql}", params).fetchone()[0]
    pages = max((total + PER_PAGE - 1) // PER_PAGE, 1)
    page = min(page, pages)
    items = db.execute(
        f"SELECT * FROM items WHERE {where_sql} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        params + [PER_PAGE, (page - 1) * PER_PAGE],
    ).fetchall()
    locations = [r[0] for r in db.execute(
        "SELECT DISTINCT location FROM items WHERE status = 'active' ORDER BY location LIMIT 50")]

    filters = {"q": q, "type": kind, "category": category, "location": location}
    return render_template(
        "items.html", items=items, total=total, page=page, pages=pages,
        filters=filters, query_args={k: v for k, v in filters.items() if v},
        locations=locations,
    )


@app.route("/item/<int:item_id>")
def item_detail(item_id):
    item = get_item_or_404(item_id)
    already_reported = False
    if g.user:
        already_reported = get_db().execute(
            "SELECT 1 FROM reports WHERE item_id = ? AND reporter_id = ?",
            (item_id, g.user["id"])).fetchone() is not None
    return render_template("item_detail.html", item=item, owner=is_owner(item),
                           already_reported=already_reported)


# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    form, errors = {}, {}
    if request.method == "POST":
        form = {"name": request.form.get("name", "").strip(),
                "email": request.form.get("email", "").strip().lower()}
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not 2 <= len(form["name"]) <= 60:
            errors["name"] = "Enter your name (2 to 60 characters)."
        if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 120:
            errors["email"] = "Enter a valid email address."
        elif COLLEGE_EMAIL_DOMAIN and not form["email"].endswith("@" + COLLEGE_EMAIL_DOMAIN):
            errors["email"] = f"Use your college email (@{COLLEGE_EMAIL_DOMAIN})."
        if not 8 <= len(password) <= 128 or not re.search(r"[A-Za-z]", password) \
                or not re.search(r"\d", password):
            errors["password"] = "Use 8 or more characters with at least one letter and one number."
        if password != confirm:
            errors["confirm"] = "The passwords don't match."

        db = get_db()
        if "email" not in errors and db.execute(
                "SELECT 1 FROM users WHERE email = ?", (form["email"],)).fetchone():
            errors["email"] = "An account with this email already exists. Try logging in."

        if not errors:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (form["name"], form["email"], generate_password_hash(password)))
            db.commit()
            session.clear()
            session["user_id"] = cur.lastrowid
            session.permanent = True
            flash(f"Welcome, {form['name']}. Your account is ready.", "success")
            return redirect(url_for("dashboard"))
    return render_template("register.html", form=form, errors=errors)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    next_url = request.values.get("next", "")
    email, error = "", None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()                      # fresh session on login
            session["user_id"] = user["id"]
            session.permanent = True
            flash("You're logged in.", "success")
            return redirect(safe_next(next_url, url_for("dashboard")))
        error = "Incorrect email or password."
    return render_template("login.html", email=email, error=error, next_url=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You've been logged out.", "info")
    return redirect(url_for("index"))


# --------------------------------------------------------------------------
# Create, edit, resolve, delete, flag items
# --------------------------------------------------------------------------
@app.route("/report/<kind>", methods=["GET", "POST"])
@login_required
def report_item(kind):
    if kind not in ("lost", "found"):
        abort(404)
    form, errors = {}, {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = validate_item_form(request.form)
        file, ext = request.files.get("image"), None
        if file and file.filename:
            try:
                ext = check_image(file)
            except ValueError as exc:
                errors["image"] = str(exc)
        if not errors:
            filename = save_image(file, ext) if ext else None
            db = get_db()
            cur = db.execute(
                """INSERT INTO items (user_id, type, name, description, category,
                                      date_event, location, contact, image_filename)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (g.user["id"], kind, data["name"], data["description"], data["category"],
                 data["date_event"], data["location"], data["contact"], filename))
            db.commit()
            flash("Your post is live.", "success")
            return redirect(url_for("item_detail", item_id=cur.lastrowid))
    return render_template("item_form.html", kind=kind, item=None, form=form, errors=errors)


@app.route("/item/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(item_id):
    item = get_item_or_404(item_id)
    if not is_owner(item):
        abort(403)
    form, errors = dict(item), {}
    if request.method == "POST":
        form = request.form.to_dict()
        data, errors = validate_item_form(request.form)
        file, ext = request.files.get("image"), None
        if file and file.filename:
            try:
                ext = check_image(file)
            except ValueError as exc:
                errors["image"] = str(exc)
        if not errors:
            new_filename = item["image_filename"]
            if ext:
                new_filename = save_image(file, ext)
            elif request.form.get("remove_image"):
                new_filename = None
            db = get_db()
            db.execute(
                """UPDATE items SET name = ?, description = ?, category = ?, date_event = ?,
                          location = ?, contact = ?, image_filename = ?,
                          updated_at = datetime('now')
                   WHERE id = ?""",
                (data["name"], data["description"], data["category"], data["date_event"],
                 data["location"], data["contact"], new_filename, item_id))
            db.commit()
            if new_filename != item["image_filename"]:
                delete_image(item["image_filename"])
            flash("Your changes are saved.", "success")
            return redirect(url_for("item_detail", item_id=item_id))
    return render_template("item_form.html", kind=item["type"], item=item, form=form, errors=errors)


@app.route("/item/<int:item_id>/resolve", methods=["POST"])
@login_required
def toggle_resolved(item_id):
    item = get_item_or_404(item_id)
    if not is_owner(item):
        abort(403)
    new_status = "active" if item["status"] == "resolved" else "resolved"
    db = get_db()
    db.execute("UPDATE items SET status = ?, updated_at = datetime('now') WHERE id = ?",
               (new_status, item_id))
    db.commit()
    flash("Marked as returned. Glad it found its way home." if new_status == "resolved"
          else "The post is active again.", "success")
    return redirect(safe_next(request.form.get("next"), url_for("dashboard")))


@app.route("/item/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(item_id):
    item = get_item_or_404(item_id)
    if not (is_owner(item) or g.user["is_admin"]):
        abort(403)
    db = get_db()
    db.execute("DELETE FROM items WHERE id = ?", (item_id,))   # reports go with it (CASCADE)
    db.commit()
    delete_image(item["image_filename"])
    flash("The post was deleted.", "success")
    return redirect(safe_next(request.form.get("next"), url_for("dashboard")))


@app.route("/item/<int:item_id>/report", methods=["POST"])
@login_required
def report_post(item_id):
    item = get_item_or_404(item_id)
    if is_owner(item):
        flash("You can't flag your own post.", "error")
        return redirect(url_for("item_detail", item_id=item_id))
    reason = request.form.get("reason", "").strip()
    if not 5 <= len(reason) <= 300:
        flash("Tell us what's wrong in 5 to 300 characters.", "error")
        return redirect(url_for("item_detail", item_id=item_id))
    db = get_db()
    try:
        db.execute("INSERT INTO reports (item_id, reporter_id, reason) VALUES (?, ?, ?)",
                   (item_id, g.user["id"], reason))
        db.commit()
        flash("Thanks. An admin will review this post.", "success")
    except sqlite3.IntegrityError:
        flash("You've already flagged this post.", "info")
    return redirect(url_for("item_detail", item_id=item_id))


# --------------------------------------------------------------------------
# Dashboards
# --------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    items = get_db().execute(
        "SELECT * FROM items WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (g.user["id"],)).fetchall()
    active = sum(1 for i in items if i["status"] == "active")
    return render_template("dashboard.html", items=items, active=active,
                           resolved=len(items) - active)


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    q = request.args.get("q", "").strip()[:100]
    reports = db.execute(
        """SELECT r.id, r.reason, r.created_at, i.id AS item_id, i.name AS item_name,
                  i.type AS item_type, rep.name AS reporter_name, poster.name AS poster_name
           FROM reports r
           JOIN items i ON i.id = r.item_id
           JOIN users rep ON rep.id = r.reporter_id
           JOIN users poster ON poster.id = i.user_id
           WHERE r.status = 'open'
           ORDER BY r.created_at DESC""").fetchall()

    sql = """SELECT i.*, u.name AS poster_name, u.email AS poster_email,
                    (SELECT COUNT(*) FROM reports r WHERE r.item_id = i.id AND r.status = 'open') AS open_reports
             FROM items i JOIN users u ON u.id = i.user_id"""
    params = []
    if q:
        sql += " WHERE i.name LIKE ? ESCAPE '\\' OR u.name LIKE ? ESCAPE '\\' OR u.email LIKE ? ESCAPE '\\'"
        params = [like_pattern(q)] * 3
    items = db.execute(sql + " ORDER BY i.created_at DESC, i.id DESC LIMIT 200", params).fetchall()

    stats = {
        "users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "items": db.execute("SELECT COUNT(*) FROM items").fetchone()[0],
        "reports": len(reports),
    }
    return render_template("admin.html", reports=reports, items=items, stats=stats, q=q)


@app.route("/admin/report/<int:report_id>/dismiss", methods=["POST"])
@admin_required
def dismiss_report(report_id):
    db = get_db()
    db.execute("UPDATE reports SET status = 'dismissed' WHERE id = ?", (report_id,))
    db.commit()
    flash("Flag dismissed. The post stays up.", "success")
    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------------------------------
# Error pages
# --------------------------------------------------------------------------
def render_error(code, title, message):
    return render_template("error.html", code=code, title=title, message=message), code


@app.errorhandler(400)
def bad_request(_e):
    return render_error(400, "That form expired",
                        "Go back, refresh the page and try again.")


@app.errorhandler(403)
def forbidden(_e):
    return render_error(403, "You don't have access to this page",
                        "This area is limited to the post's owner or to admins.")


@app.errorhandler(404)
def not_found(_e):
    return render_error(404, "We can't find that page",
                        "The link may be wrong, or the post was removed.")


@app.errorhandler(413)
def too_large(_e):
    return render_error(413, "That image is too large",
                        "Photos can be up to 5 MB. Choose a smaller file and try again.")


@app.errorhandler(500)
def server_error(_e):
    return render_error(500, "Something went wrong on our side",
                        "Please try again in a moment.")


# --------------------------------------------------------------------------
# Command line: flask --app app create-admin
# --------------------------------------------------------------------------
@app.cli.command("create-admin")
@click.option("--name", prompt="Name")
@click.option("--email", prompt="Email")
@click.option("--password", prompt="Password", hide_input=True, confirmation_prompt=True)
def create_admin(name, email, password):
    """Create an admin account, or promote an existing user to admin."""
    email = email.strip().lower()
    if not EMAIL_RE.match(email) or len(password) < 8:
        raise click.ClickException("Use a valid email and a password of 8+ characters.")
    db = get_db()
    existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        db.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (existing["id"],))
        click.echo(f"{email} is now an admin.")
    else:
        db.execute("INSERT INTO users (name, email, password_hash, is_admin) VALUES (?, ?, ?, 1)",
                   (name.strip(), email, generate_password_hash(password)))
        click.echo(f"Admin account created for {email}.")
    db.commit()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
