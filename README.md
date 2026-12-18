# Campus Lost & Found Portal

A web app where students report lost items, post found items, and get belongings back to their owners.
Built with **Flask**, **SQLite**, and plain **HTML/CSS/JavaScript**.

## Architecture

- `app.py` holds every route (Flask), validation, image handling and the admin command.
- `schema.sql` defines three tables: `users`, `items` (belongs to a user) and `reports` (a user flags an item). Foreign keys use `ON DELETE CASCADE`, so deleting an item also removes its flags.
- `templates/` are Jinja2 pages that extend `base.html`. `static/css/style.css` and `static/js/main.js` style and enhance them.
- Uploaded photos are saved in `static/uploads/` under random names. The database stores only the filename.
- Request flow: browser, Flask route, validation, SQLite, rendered template.

## Folder structure

```
campus-lost-found/
├── app.py
├── schema.sql
├── requirements.txt
├── README.md
├── .gitignore
├── templates/
│   ├── base.html  _macros.html  index.html  items.html  item_detail.html
│   ├── item_form.html  login.html  register.html  dashboard.html  admin.html  error.html
└── static/
    ├── css/style.css
    ├── js/main.js
    └── uploads/            (user photos; created automatically)
```

## Run it locally

Requires Python 3.9+.

```bash
cd campus-lost-found
python -m venv venv
# Windows:      venv\Scripts\activate
# macOS/Linux:  source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The database file `lostfound.db` is created on first run and keeps your data between restarts.

For auto-reload while coding: `FLASK_DEBUG=1 python app.py` (Windows PowerShell: `$env:FLASK_DEBUG=1; python app.py`).

### Create an admin account

Admins cannot be created from the website. Use the command line:

```bash
flask --app app create-admin
```

It asks for a name, email and password. Running it with an existing email promotes that user to admin.

### Optional settings (environment variables)

| Variable | Purpose |
|---|---|
| `COLLEGE_EMAIL_DOMAIN` | Only allow sign-ups from this domain, e.g. `mycollege.edu.in` |
| `SECRET_KEY` | Session signing key (otherwise generated and saved in `.secret_key`) |
| `SESSION_COOKIE_SECURE=1` | Set when serving over HTTPS |
| `DATABASE_PATH` | Use a different database file |

## Security features

- Passwords hashed with Werkzeug (`generate_password_hash`); never stored in plain text.
- CSRF token on every POST form.
- Parameterised SQL everywhere (no SQL injection); Jinja autoescaping (no XSS).
- Ownership checks: only the owner can edit or mark returned; the owner or an admin can delete; `/admin` is admin-only (403 otherwise).
- Uploads: 5 MB limit, file type verified from the file's real bytes (not its name), random filenames, SVG not allowed.
- Redirects after login only go to paths on this site.
- Contact details are visible to logged-in users only.
- Security headers including a Content-Security-Policy (so inline scripts are blocked).

## Test checklist

**Authentication**
- [ ] Register with a short password: error appears. Register with valid details: you land on My posts.
- [ ] Register again with the same email: "already exists" error.
- [ ] Log out, then log in with a wrong password: generic error. Correct password: success.
- [ ] While logged out, open `/report/lost`: you are sent to login, then back to the form.

**Reporting**
- [ ] Submit the lost form with empty fields: errors show. Choose a future date: rejected.
- [ ] Submit a valid lost item with a JPG/PNG: post page shows the photo.
- [ ] Rename a `.txt` file to `.png` and upload it: rejected.
- [ ] Submit a found item without a photo: card shows "No photo".

**Search and filters** (`/items`)
- [ ] Search a word from a name, then a word from a description.
- [ ] Filter by Lost/Found, by category, by location, and combine them.
- [ ] A search with no matches shows the empty state. "Clear" resets filters.

**Item page**
- [ ] Logged out: contact is hidden. Logged in: contact is shown.
- [ ] Another user sees "Flag this post" but no edit/delete buttons.

**Dashboard**
- [ ] Edit a post (change text, replace and remove the photo).
- [ ] Mark returned: disappears from Browse, shows "Returned" on dashboard. Reopen restores it.
- [ ] Delete asks for confirmation; the post and its photo file are removed.
- [ ] Logged in as user B, open `/item/<A's id>/edit`: 403.

**Admin**
- [ ] Normal user opens `/admin`: 403.
- [ ] Admin sees flagged posts, can dismiss a flag or remove a post, and can search all posts.

**Persistence**
- [ ] Stop the server, start it again: users, posts and photos are still there.

## Ideas to extend it

Login attempt limits, email verification, a messaging system between users, password reset, pagination on the admin page, and deployment (for example Render or PythonAnywhere with `gunicorn`).
