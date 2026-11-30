import os
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask, abort, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from analysis_engine import CATEGORIES, analyse, board, coach, suggest, turns
from demo import INTERVIEWS, PROJECT

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, idea TEXT NOT NULL,
    customer TEXT NOT NULL, problem TEXT NOT NULL, solution TEXT NOT NULL,
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS assumptions (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    category TEXT NOT NULL, statement TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS interviews (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL, transcript TEXT NOT NULL, duration INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY);
CREATE INDEX IF NOT EXISTS assumption_project ON assumptions(project_id);
CREATE INDEX IF NOT EXISTS interview_project ON interviews(project_id);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def rows(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


def insert_project(db, project, demo=False):
    project_id = db.execute(
        "INSERT INTO projects (name, idea, customer, problem, solution, demo) VALUES (?, ?, ?, ?, ?, ?)",
        (*(project[key] for key in PROJECT), int(demo)),
    ).lastrowid
    db.executemany("INSERT INTO assumptions (project_id, category, statement) VALUES (?, ?, ?)",
                   [(project_id, a["category"], a["statement"]) for a in suggest(project)])
    return project_id


def seed(db):
    project_id = insert_project(db, PROJECT, True)
    db.execute("INSERT INTO interviews (project_id, title, transcript, duration) VALUES (?, ?, ?, 0)",
               (project_id, *INTERVIEWS[0]))
    return project_id


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(DATABASE=os.environ.get("PROOFBEFORE_DB", "data/proofbefore.sqlite3"),
                            MAX_CONTENT_LENGTH=512 * 1024,
                            TRUSTED_HOSTS=["localhost", "127.0.0.1"])
    app.config.update(config or {})
    path = app.config["DATABASE"]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
        with db:
            if db.execute("INSERT OR IGNORE INTO settings (key) VALUES ('demo_initialized')").rowcount:
                seed(db)

    def database():
        if "db" not in g:
            g.db = connect(path)
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def secure(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def error(exc):
        return jsonify(error=exc.description), exc.code

    @app.before_request
    def same_origin():
        if request.method in {"POST", "PATCH", "DELETE"}:
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                abort(403, "Open ProofBefore directly on localhost to make changes.")
            if not request.is_json:
                abort(415, "Send application/json.")

    def body():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400, "Expected a JSON object.")
        return data

    def field(data, name, limit):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or "\x00" in value:
            abort(400, f"{name.capitalize()} must contain 1 to {limit} characters.")
        return value.strip()

    def project(pid):
        result = rows(database(), "SELECT * FROM projects WHERE id = ?", (pid,))
        if not result:
            abort(404, "Project not found.")
        return result[0]

    def project_data(pid):
        return (
            rows(database(), "SELECT id, category, statement FROM assumptions WHERE project_id = ? ORDER BY id", (pid,)),
            rows(database(), "SELECT * FROM interviews WHERE project_id = ? ORDER BY id", (pid,)),
        )

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        database().execute("SELECT 1 FROM projects LIMIT 1").fetchone()
        return jsonify(status="ok")

    @app.get("/api/projects")
    def projects():
        return jsonify(rows(database(), "SELECT * FROM projects ORDER BY demo DESC, id DESC"))

    @app.post("/api/projects")
    def create_project():
        data = body()
        clean = {key: field(data, key, 120 if key == "name" else 1500) for key in PROJECT}
        db = database()
        with db:
            pid = insert_project(db, clean)
        return jsonify(project(pid)), 201

    @app.get("/api/projects/<int:pid>")
    def details(pid):
        record = project(pid)
        assumptions, interviews = project_data(pid)
        return jsonify(project=record, assumptions=assumptions, interviews=interviews,
                       categories=CATEGORIES, board=board(assumptions, interviews))

    @app.delete("/api/projects/<int:pid>")
    def delete_project(pid):
        db = database()
        with db:
            if not db.execute("DELETE FROM projects WHERE id = ?", (pid,)).rowcount:
                abort(404, "Project not found.")
        return jsonify(ok=True)

    @app.post("/api/projects/<int:pid>/demo")
    def next_demo(pid):
        if not project(pid)["demo"]:
            abort(404, "Sample project not found.")
        db = database()
        title, transcript = INTERVIEWS[1]
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT id FROM interviews WHERE project_id = ? AND title = ? AND transcript = ?",
                                 (pid, title, transcript)).fetchone()
            if current:
                return jsonify(id=current["id"])
            iid = db.execute("INSERT INTO interviews (project_id, title, transcript, duration) VALUES (?, ?, ?, 0)",
                             (pid, title, transcript)).lastrowid
        return jsonify(id=iid), 201

    @app.post("/api/demo")
    def restore_demo():
        db = database()
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT id FROM projects WHERE demo = 1").fetchone()
            pid = current["id"] if current else seed(db)
        return jsonify(id=pid)

    def assumption_fields():
        data = body()
        category = field(data, "category", 30)
        if category not in CATEGORIES:
            abort(400, "Choose a valid category.")
        return category, field(data, "statement", 2200)

    @app.post("/api/projects/<int:pid>/assumptions")
    def add_assumption(pid):
        project(pid)
        category, statement = assumption_fields()
        db = database()
        with db:
            aid = db.execute("INSERT INTO assumptions (project_id, category, statement) VALUES (?, ?, ?)",
                             (pid, category, statement)).lastrowid
        return jsonify(id=aid), 201

    @app.route("/api/projects/<int:pid>/assumptions/<int:aid>", methods=["PATCH", "DELETE"])
    def change_assumption(pid, aid):
        db = database()
        with db:
            if request.method == "PATCH":
                category, statement = assumption_fields()
                result = db.execute("UPDATE assumptions SET category = ?, statement = ? WHERE id = ? AND project_id = ?",
                                    (category, statement, aid, pid))
            else:
                result = db.execute("DELETE FROM assumptions WHERE id = ? AND project_id = ?", (aid, pid))
            if not result.rowcount:
                abort(404, "Assumption not found.")
        return jsonify(ok=True)

    @app.post("/api/projects/<int:pid>/interviews")
    def save_interview(pid):
        project(pid)
        data = body()
        title = field(data, "title", 120)
        transcript = field(data, "transcript", 30000)
        if not any(speaker == "customer" for speaker, _ in turns(transcript)):
            abort(400, "Add at least one customer statement starting with Customer:.")
        duration = data.get("duration", 0)
        if type(duration) is not int or not 0 <= duration <= 86400:
            abort(400, "Duration must be a whole number between 0 and 86400 seconds.")
        db = database()
        with db:
            iid = db.execute("INSERT INTO interviews (project_id, title, transcript, duration) VALUES (?, ?, ?, ?)",
                             (pid, title, transcript, duration)).lastrowid
        return jsonify(id=iid), 201

    @app.route("/api/projects/<int:pid>/interviews/<int:iid>", methods=["GET", "DELETE"])
    def interview(pid, iid):
        db = database()
        if request.method == "DELETE":
            with db:
                if not db.execute("DELETE FROM interviews WHERE id = ? AND project_id = ?", (iid, pid)).rowcount:
                    abort(404, "Interview not found.")
            return jsonify(ok=True)
        assumptions, interviews = project_data(pid)
        item = next((i for i in interviews if i["id"] == iid), None)
        if not item:
            abort(404, "Interview not found.")
        return jsonify(interview=item, **analyse(item["transcript"], assumptions))

    @app.post("/api/projects/<int:pid>/coach")
    def coaching(pid):
        project(pid)
        data = body()
        question = field(data, "question", 1000)
        iid = data.get("interview_id")
        assumptions, interviews = project_data(pid)
        if iid is not None and (type(iid) is not int or not any(i["id"] == iid for i in interviews)):
            abort(400, "Choose an interview from this project.")
        selected = next((i for i in interviews if i["id"] == iid), None)
        if iid is None and interviews:
            selected = interviews[-1]
        return jsonify(answer=coach(question, assumptions, interviews, selected))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8000)
