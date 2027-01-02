"""What a scanned code stands for, and what the records say about it now.

Three answers are kept apart: the code is not known here; it is known, but this person may not open the record; and what the
record says. A scan never says that something is genuine: a code can be copied."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app.db.base import Context, Db
from app.domain import gs1
from app.domain import identification as rules
from app.domain.errors import Invalid
from app.domain.identification import Finding
from app.domain.policy import Principal, can

from .auth import AuthService
from .identification import IdentificationService
from .warehouse import WarehouseService

NO_PROOF = "A code can be copied: this says what the records hold, not that the item is authentic."
MODULE_SCANS = (("warehouse", "stock.read", "scan_number"), ("engineering", "eng.read", "eng_scan"))
FALLBACKS = (("warehouse", "stock.read", "scan_supplier_lot"), ("engineering", "eng.read", "scan_serial_no"))


def today(db: Db) -> dt.date:
    """The day at the company, not at the server."""
    return dt.datetime.now(ZoneInfo(db.scalar("kpi_time_zone") or "UTC")).date()


def kept(text: str, r: gs1.Reading) -> str:
    """The text as the scan record keeps it. Of an address of somebody else only the address: what follows may be private."""
    text = text.replace(gs1.GS, "<GS>").strip()
    return (text.split("?")[0].split("#")[0] if r.kind == "foreign" else text)[:200]


class ScanningService:
    def __init__(self, codes: IdentificationService, warehouse: WarehouseService, auth: AuthService) -> None:
        self.codes, self.warehouse, self.auth = codes, warehouse, auth

    # ---- for people with an account ---------------------------------------------------------------------------------------
    def scan(self, db: Db, p: Principal, text: str, method: str) -> dict:
        r = gs1.read(text)
        if not text.strip() or (r.kind == "number" and len(r.number or "") < 2):
            raise Invalid("Scan or type a code.", code="bad_record", details={"fields": {"code": "Scan or type a code."}})
        mine, day = self.codes.kinds_for(db, p), today(db)
        findings = [Finding("attention", "unreadable_part", x) for x in r.problems]
        code: dict | None = None
        records: list[dict] = []
        pack: dict | None = None
        hidden: str | None = None
        if r.kind == "code":
            code = next(iter(db.all("ident_codes_by_lookup", lookup=r.token)), None)
            if code:
                records = [{"kind": code["kind"], "id": code["record_id"], "number": code["number"], "title": code["title"]}]
        elif r.kind == "gs1" and "01" in r.parts:
            code, records, pack, more = self._gs1(db, p, r, mine)
            findings += more
        if r.kind != "code" and not records and r.number:
            records = self._number(db, p, r.number, mine)
            if len(records) == 1:
                code = next((c for c in db.all("ident_codes_by_lookup", lookup=records[0]["number"]) if str(c["record_id"]) == str(records[0]["id"])), None)
        if code and code["status"] in rules.CODE_STATUS:
            findings.insert(0, rules.CODE_STATUS[code["status"]])

        # Only what this person may open goes on. Of the rest they learn the kind, so that they know whom to ask.
        known = bool(records)
        refused = [x for x in records if x["kind"] in rules.KINDS and (x["kind"] not in mine or not self.codes.readable(db, p, x["kind"], [x["id"]]))]
        if refused:
            hidden = rules.KINDS[refused[0]["kind"]].label.lower()
            records = [x for x in records if x not in refused]
        full = [self._record(db, p, x, r, day) for x in records[:10]]
        if len(full) == 1:
            findings += [Finding(**f) for f in full[0]["findings"]]
        elif full:
            findings.append(Finding("attention", "several", "More than one record has this number. Choose the one you have in your hand."))
        if pack:
            findings += pack.pop("findings")

        if full:
            outcome = rules.worst(findings)
        elif known:
            outcome, findings = "no_access", [f for f in findings if f.code.startswith("code_")] + [Finding("stop", "no_access", f"This code belongs to a {hidden}. You do not have access to it; ask your administrator.")]
        else:
            outcome = "unknown"
            if r.kind == "foreign":
                findings = [Finding("stop", "foreign", r.problems[0])]
            elif not any(f.level == "stop" for f in findings):
                findings.append(Finding("stop", "unknown", "No record of your company has this code. Do not use the item because of its label; check where it comes from."))
        findings = list(dict.fromkeys(sorted(findings, key=lambda f: -rules.LEVELS.index(f.level))))
        raw = kept(text, r)
        before = db.must("ident_earlier_scans", text=raw)
        one = full[0] if len(full) == 1 else None
        row = db.must("ident_add_scan", code_id=code["id"] if code else None, kind=one["kind"] if one else (refused[0]["kind"] if refused and not full else None),
                      record_id=one["id"] if one else None, number=one["number"] if one else None, text=raw, outcome=outcome, finding=findings[0].code if findings else None, method=method)
        return {"outcome": outcome, "text": raw, "read": self._parts(r), "findings": [asdict(f) for f in findings], "records": full, "pack": pack,
                "code": {"id": code["id"], "status": code["status"], "symbology": code["symbology"]} if code and full else None,
                "earlier": before if before["times"] and not hidden else None, "scan_id": row["id"], "scanned_at": row["scanned_at"], "note": NO_PROOF if pack or "01" in r.parts else None}

    def _gs1(self, db: Db, p: Principal, r: gs1.Reading, mine: list[str]) -> tuple[dict | None, list[dict], dict | None, list[Finding]]:
        """A product, its lot and its pack, from the GTIN, batch and serial number in the code."""
        out: list[Finding] = []
        gtin, batch, serial = r.parts["01"], r.parts.get("10"), r.parts.get("21")
        known = {k: v for k, v in r.parts.items() if k in ("01", "10")}
        code = next(iter(db.all("ident_codes_by_lookup", lookup=gs1.identity(known))), None)
        records = db.all("ident_by_batch", gtin=gtin, batch=batch.upper()) if batch else []
        pack = None
        if serial and "lots" in mine and gs1.digit_ok(gtin):
            v = self.warehouse.verify(db, p, gtin, serial)
            pack = {"serial": serial, **{k: v.get(k) for k in ("found", "status", "lot_number", "verdict", "message")}}
            pack["findings"] = [] if v["verdict"] == "ok" else [Finding("stop", "pack_" + v["verdict"], v["message"])]
            if v["found"] and not batch:
                records = db.all("ident_by_batch", gtin=gtin, batch=v["lot_number"])
            elif v["found"] and records and v["lot_number"] not in {x["number"] for x in records}:
                out.append(Finding("stop", "mismatch", "The serial number belongs to another batch than the one in the code. Set the pack apart and report it."))
        if batch and not records:
            records = db.all("ident_by_gtin", gtin=gtin)
            if records:
                out.append(Finding("stop", "unknown_batch", f"The product is known, but no lot of it has the batch {batch}. Set it apart and report it."))
        return code, records or db.all("ident_by_gtin", gtin=gtin), pack, out

    def _number(self, db: Db, p: Principal, number: str, mine: list[str]) -> list[dict]:
        """A record number as it stands on older labels, or a supplier's lot or serial number."""
        found = [x for x in db.all("ident_by_number", number=number)]
        have = {(x["kind"], str(x["id"])) for x in found}
        open_modules = {rules.KINDS[k].module for k in mine}

        def more(queries: Any) -> None:
            for module, permission, query in queries:
                if module in open_modules and can(p, permission):
                    for x in db.all(query, number=number):
                        if (x["kind"], str(x["id"])) not in have:
                            have.add((x["kind"], str(x["id"])))
                            found.append({"kind": x["kind"], "id": x["id"], "number": x["number"], "title": x.get("title") or ""})
        more(MODULE_SCANS)
        if not found:
            more(FALLBACKS)
        return found

    def _record(self, db: Db, p: Principal, x: dict, r: gs1.Reading, day: dt.date) -> dict:
        if x["kind"] not in rules.KINDS:
            return {**x, "kind_label": rules.words(x["kind"]).rstrip("s").capitalize(), "status": None, "facts": [], "findings": [], "actions": []}
        kind, k = x["kind"], rules.KINDS[x["kind"]]
        facts = self.codes.facts(db, kind, [x["id"]])[str(x["id"])]
        findings = rules.judge(kind, facts, day) + (rules.compare(r.parts, facts) if kind == "lots" else [])
        rows = rules.shown(kind, self.codes.for_people(kind, facts), list(k.fields))
        return {"kind": kind, "kind_label": k.label, "id": x["id"], "number": facts["number"], "title": facts["title"], "status": facts["status"],
                "facts": [{"label": a, "value": b} for a, b in rows if b != facts["number"]], "findings": [asdict(f) for f in sorted(findings, key=lambda f: -rules.LEVELS.index(f.level))],
                "actions": self._actions(p, kind, facts)}

    @staticmethod
    def _actions(p: Principal, kind: str, f: dict) -> list[dict]:
        """What this person may do next. Each opens the form of the module, which checks the right again."""
        n = quote(str(f["number"]), safe="")
        offers: list[tuple[bool, str, str]] = []
        if kind == "assets" and f["status"] != "retired":
            offers = [(can(p, "maintenance.request"), "Report a breakdown", f"/modules/engineering/work_orders?new=1&p_asset_number={n}"),
                      (can(p, "calibration.perform"), "Record a calibration", f"/modules/engineering/calibrations?new=1&p_asset_number={n}"),
                      (can(p, "cleaning.record"), "Record cleaning", f"/modules/engineering/cleanings?new=1&p_asset_number={n}")]
        elif kind in ("lots", "batches", "dispatches"):
            offers = [(can(p, "stock.read"), "Trace it", f"/modules/warehouse/trace?ref={n}")]
        elif kind == "documents" and f.get("version_id"):
            offers = [(True, "Read the edition in force", f"/documents/{f['id']}")]
        return [{"label": label, "to": to} for ok, label, to in offers if ok]

    @staticmethod
    def _parts(r: gs1.Reading) -> dict:
        parts = []
        for ai, v in r.parts.items():
            rule = gs1.AIS[ai]
            day = gs1.read_date(v) if rule.date else None
            parts.append({"ai": ai, "name": rule.name, "value": day.isoformat() if day else v})
        return {"kind": r.kind, "parts": parts, "number": r.number}

    # ---- for people without an account -----------------------------------------------------------------------------------------
    def public(self, text: str) -> dict:
        """What a customer learns from a product's code: only for codes the company itself made public. Everything else gets one
        and the same answer, so that nobody can find out which codes or records exist."""
        nothing = {"known": False, "message": "There is no public information for this code.", "note": "This does not say that the product is good or bad. Ask your pharmacist or the company named on the pack."}
        r = gs1.read(text)
        keys = [r.token] if r.kind == "code" and r.token else []
        if r.kind == "gs1" and "01" in r.parts and not r.problems:
            keys = list(dict.fromkeys([gs1.identity({k: v for k, v in r.parts.items() if k in ("01", "10")}), gs1.identity({"01": r.parts["01"]})]))
        for key in keys:
            with self.auth.tx(Context(actor="Public code lookup")) as db:
                tenant = db.scalar("ident_public_company", lookup=key)
            if tenant is None:
                continue
            with self.auth.tx(Context(tenant_id=tenant, actor="Public code lookup")) as db:
                return self._public(db, key, r) or nothing
        return nothing

    def _public(self, db: Db, key: str, r: gs1.Reading) -> dict | None:
        code = next((c for c in db.all("ident_codes_by_lookup", lookup=key) if c["public"]), None)
        setting = db.one("ident_setting")
        if code is None or not setting or not setting["public_enabled"] or not db.scalar("module_enabled", code="warehouse"):
            return None
        f = self.codes.facts(db, code["kind"], [code["record_id"]])[str(code["record_id"])]
        findings = [x for x in rules.judge(code["kind"], f, today(db)) + (rules.compare(r.parts, f) if code["kind"] == "lots" else []) if x.level == "stop"]
        codes = {x.code for x in findings}
        asked = r.parts.get("10")
        # The company's own words stay inside. Outside there are five plain answers.
        if "recalled" in codes:
            state, message = "recalled", "This batch is being recalled. Do not use it. Take it back to where you got it, or contact the company."
        elif code["status"] in ("revoked", "suspended"):
            state, message = "withdrawn", "The company has withdrawn this code. Do not use the product because of it; contact the company."
        elif "mismatch" in codes:
            state, message = "differs", "What this code says differs from the company's records. Do not use the product; contact the company."
        elif "expired" in codes:
            state, message = "expired", "This batch has passed its expiry date. Do not use it."
        elif codes:
            state, message = "ask", "The company cannot confirm this code at the moment. Contact the company before you use the product."
        elif code["kind"] == "materials" and asked:
            state, message = "product", f"The company knows this product. It publishes nothing about the batch {asked}."
        else:
            state, message = "known", "This code is in the company's records, and nothing in them speaks against it."
        rows = [("Product", f["title"]), ("GTIN", f["gtin"])]
        if code["kind"] == "lots":
            rows += [("Batch", f["batch"]), ("Expiry date", rules.words(f["expiry_date"]))]
        db.run("ident_add_scan", code_id=code["id"], kind=code["kind"], record_id=code["record_id"], number=code["number"], text=key[:200],
               outcome="ok" if state in ("known", "product") else "stop", finding=None if state == "known" else state, method="public")
        return {"known": True, "state": state, "message": message, "company": db.scalar("ident_tenant_name"), "rows": [{"label": a, "value": b} for a, b in rows if b],
                "contact": setting["public_contact"], "company_note": setting["public_note"], "note": NO_PROOF}


