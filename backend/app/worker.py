"""The scheduled worker: runs company jobs for every active company, one
transaction per company, under row-level security.

  python -m app.worker --once        run the jobs once (for a cron job or a test)
  python -m app.worker --every 300   run them every 5 minutes

Jobs: effective-date activation of released document versions (which also
assigns the training), a message once for each approval step past its date, reading scanned pages of paper logbooks, saving last
month's month-end KPI positions once (they never change afterwards), assigning
training that a role, a department or a refresher asks for (once an hour), and
delivering the integration outbox (webhooks, email, SMS) with retries.
Uses ARDVA_WORKER_DATABASE_URL (role ardva_worker).
"""

from __future__ import annotations

import argparse
import logging
import os
import time

from app.db.base import Context, TxFactory
from app.integrations.delivery import Sender
from app.services.analytics import AnalyticsService
from app.services.audit_files import Storage
from app.services.documents import DocumentService
from app.services.integrations import IntegrationService
from app.services.paper import PaperPageService, Reader
from app.services.training_records import TrainingRecordsService

log = logging.getLogger("ardva.worker")
ACTOR = "System (scheduled worker)"


def run_once(tx: TxFactory, documents: DocumentService, paper: PaperPageService | None = None,
             storage: Storage | None = None, reader: Reader | None = None, analytics: AnalyticsService | None = None,
             integrations: IntegrationService | None = None, sender: Sender | None = None,
             training: TrainingRecordsService | None = None) -> dict:
    with tx(Context(actor=ACTOR)) as db:
        tenants = [r["id"] for r in db.all("worker_tenants")]
    done = {"companies": len(tenants), "activated": 0, "pages_read": 0, "kpi_saved": 0, "assigned": 0, "escalated": 0, "sent": 0, "failed": 0}
    for tenant in tenants:
        try:
            with tx(Context(tenant_id=tenant, actor=ACTOR)) as db:
                if db.scalar("module_enabled", code="documents"):
                    done["activated"] += documents.activate_due(db)
                    done["escalated"] += documents.escalate_late_steps(db)
            if paper is not None and storage is not None and reader is not None:
                with tx(Context(tenant_id=tenant, actor="System (page reader)")) as db:
                    if db.scalar("module_enabled", code="documents"):
                        done["pages_read"] += paper.read_queued(db, storage, reader)
            if training is not None:  # before the outbox, so that a message about late training leaves in the same run
                with tx(Context(tenant_id=tenant, actor=ACTOR)) as db:
                    done["assigned"] += training.sync(db)["assigned"]
            if analytics is not None:
                with tx(Context(tenant_id=tenant, actor="System (scheduled worker)")) as db:
                    done["kpi_saved"] += analytics.save_month_end(db)
            if integrations is not None and sender is not None:
                with tx(Context(tenant_id=tenant, actor="System (outbox delivery)")) as db:
                    done["sent"] += integrations.deliver(db, sender)["sent"]
        except Exception:  # one company's failure never stops the others
            done["failed"] += 1
            log.exception("worker job failed for company %s", tenant)
    return done


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.worker")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--every", type=int, default=300)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    from app.core.config import Settings
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory
    from app.main import build_services

    settings = Settings()
    tx = SqlAlchemyTxFactory(os.environ["ARDVA_WORKER_DATABASE_URL"], pool_size=2)
    services = build_services(settings, tx, tx)
    from app.reading.tesseract import TesseractReader
    from app.integrations.delivery import NetworkSender

    storage, reader = services.files.storage, TesseractReader(lang=settings.reader_lang)
    sender = NetworkSender(smtp_host=settings.smtp_host, smtp_port=settings.smtp_port, smtp_user=settings.smtp_user,
                           smtp_password=settings.smtp_password, mail_from=settings.mail_from, sms_url=settings.sms_url,
                           sms_token=settings.sms_token)
    while True:
        log.info("worker run: %s", run_once(tx, services.documents, services.paper, storage, reader,
                                                 services.analytics, services.integrations, sender, services.training_records))
        if args.once:
            return
        time.sleep(max(30, args.every))


if __name__ == "__main__":
    main()
