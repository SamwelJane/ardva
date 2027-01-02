"""The real application on a fresh database, for the browser journeys of frontend/e2e/live_journeys.py.

    PGHOST=... PGUSER=postgres python -m tests.live_server [port]        (from backend/, after `npm run build`)

It makes a company with one person per duty, an Ardva staff member per console role, and serves the built web app and the
API from one address, like nginx does. /live.json says who can sign in. For tests only: it is started by hand or by CI,
never by the product."""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import Settings
from app.db.base import Context
from app.main import create_app
from app.security import passwords, totp
from app.security.tokens import SecretBox
from tests.pgwire import WireTxFactory
from tests.test_stream_c import world
from tests.test_training_library import PW, person, switch_on

DB = os.environ.get("ARDVA_LIVE_DB", "ardva_live")
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
STAFF_PW = "platform-staff-passphrase-1"
PEOPLE = [
    ("amina.otieno", "Amina Otieno", ["doc_author", "logbook_designer", "logbook_user", "qa_specialist", "deviation_reporter"]),
    ("brian.kamau", "Brian Kamau", ["doc_reviewer", "config_reviewer", "logbook_user", "logbook_transcriber"]),
    ("carol.njeri", "Carol Njeri", ["doc_approver", "qa_head", "qa_decision_maker"]),
    ("david.mwangi", "David Mwangi", ["doc_qa_release", "logbook_approver", "logbook_verifier", "config_reviewer"]),
    ("esther.wanjiru", "Esther Wanjiru", ["doc_controller"]),
    ("frank.odhiambo", "Frank Odhiambo", ["doc_reader", "logbook_user"]),
    ("henry.mutua", "Henry Mutua", ["doc_reader"]),
    ("irene.achieng", "Irene Achieng", ["label_officer", "material_controller", "engineering_planner"]),
    ("julia.wambui", "Julia Wambui", ["company_admin", "material_controller"]),
    ("grace.auditor", "Grace Auditor", ["auditor", "doc_reader"]),
]


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    x = world(DB)
    for module in ("documents", "quality", "training", "engineering"):
        try:
            switch_on(x, module)
        except Exception as e:  # noqa: BLE001  (a module that world() has switched on already)
            print("module", module, e)
    for username, name, roles in PEOPLE:
        person(x, username, name, roles)
    key = base64.b64encode(os.urandom(32)).decode()
    settings = Settings(environment="development", secret_box_key=key, badge_pepper=key, cookie_secure=False, file_storage_dir=tempfile.mkdtemp(), public_url=os.environ.get("ARDVA_PUBLIC_URL", f"http://127.0.0.1:{port}"),
                        database_url=f"postgresql+psycopg://ardva_app@{os.environ.get('PGHOST', 'localhost')}:{os.environ.get('PGPORT', '5432')}/{DB}",
                        platform_database_url=f"postgresql+psycopg://ardva_platform@{os.environ.get('PGHOST', 'localhost')}:{os.environ.get('PGPORT', '5432')}/{DB}")
    box = SecretBox(key)
    staff = {}
    with WireTxFactory(DB, "ardva_platform")(Context()) as db:
        for email, name, role in (("root@ardva.example", "Root Person", "super_admin"), ("tpl@ardva.example", "Tina Templates", "templates"), ("sup@ardva.example", "Sam Support", "support")):
            secret = totp.new_secret()
            i = db.sql("INSERT INTO platform.staff (email, full_name, password_hash, role) VALUES ($1, $2, $3, $4) RETURNING id", email, name, passwords.hash_password(STAFF_PW), role)[0]["id"]
            db.sql("UPDATE platform.staff SET mfa_secret_enc = $1, mfa_enabled = true WHERE id = $2", box.seal(secret, context=f"staff:{i}"), str(i))
            staff[email] = secret
    app = create_app(settings)

    @app.get("/live.json")
    def live():
        return JSONResponse({"company": "ALPHA", "password": PW, "people": [p[0] for p in PEOPLE] + ["admin.alpha"], "staff": staff, "staff_password": STAFF_PW})

    @app.post("/live/due/{document_id}", status_code=204)
    def due(document_id: str):
        """The clock of the journeys: the periodic review of this document is due today."""
        with WireTxFactory(DB, "postgres")(Context(tenant_id=x.tenant, actor="Test clock", reason="The review date has come")) as db:
            db.sql("UPDATE docs.document SET review_due = current_date WHERE id = $1", document_id)

    @app.get("/{path:path}")
    def web(path: str):
        file = (DIST / path).resolve()
        ok = path.startswith("assets/") and file.is_file() and DIST.resolve() in file.parents
        csp = {"Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}
        return FileResponse(file if ok else DIST / "index.html", headers=csp)  # the same rules for the browser as behind nginx

    threading.Thread(target=reader, args=(app,), daemon=True).start()
    print(json.dumps({"ready": port}), flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


def reader(app) -> None:
    """The scheduled worker under its own database role, every few seconds instead of every five minutes."""
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory
    from app.reading.tesseract import TesseractReader
    from app.worker import run_once
    svc, read = app.state.services, TesseractReader()
    tx = SqlAlchemyTxFactory(f"postgresql+psycopg://ardva_worker@{os.environ.get('PGHOST', 'localhost')}:{os.environ.get('PGPORT', '5432')}/{DB}", pool_size=1)
    while True:
        time.sleep(3)
        try:
            run_once(tx, svc.documents, svc.paper, svc.files.storage, read, training=svc.training_records)
        except Exception as e:  # noqa: BLE001  (a run that fails is tried again, like the scheduled one)
            print("worker:", str(e)[:200], flush=True)


if __name__ == "__main__":
    main()
