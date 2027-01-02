"""Codes on records: making them, printing their labels, their status, and the register of all of it.

One service for every module. A code points at a record that stays where it is; the permission of the module that owns the
record decides who may make, print or see its code. What a scan says is in scanning.py."""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import uuid
import zipfile
from dataclasses import asdict
from typing import Any

from PIL import Image, ImageDraw

from app.db.base import Db
from app.domain import identification as rules
from app.domain.errors import Conflict, DomainError, Forbidden, Invalid, NotFound, StaleVersion
from app.domain.policy import Principal, can, departments_for, require
from app.output import code_label, symbols
from app.output.labels import CONDITION

from .audit_files import FileService
from .common import need_reason
from .logbook_formats import logo_of
from .output import OutputService

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # 32 characters: 16 of them are 80 bits, which cannot be guessed or counted through
GENERATE_AT_ONCE, LABELS_AT_ONCE = 100, 250
MEDIA = {"pdf": "application/pdf", "zpl": "application/zpl", "png": "image/png", "svg": "image/svg+xml", "zip": "application/zip"}
STANDARD_LAYOUT = {"width": 100.0, "height": 50.0, "dpi": 203, "show_company": True, "show_logo": False}


def new_token() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(16))


def pg_array(values: Any) -> str:
    return "{" + ",".join('"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"' for v in values) + "}"


class IdentificationService:
    def __init__(self, files: FileService, public_url: str) -> None:
        self.files, self.public_url = files, public_url

    # ---- who may see what ------------------------------------------------------------------------------------------------
    @staticmethod
    def kinds_for(db: Db, p: Principal) -> list[str]:
        """The kinds of record this person may open: module switched on, and its read permission held."""
        on = {m: bool(db.scalar("module_enabled", code=m)) for m in sorted({k.module for k in rules.KINDS.values()})}
        return [c for c, k in rules.KINDS.items() if on[k.module] and (bool(departments_for(p, k.permission)) or can(p, k.permission))]

    @staticmethod
    def scope(p: Principal) -> dict[str, Any]:
        departments = departments_for(p, "docs.read")
        return {"user_id": p.user_id, "departments": None if departments is None else pg_array(sorted(departments, key=str))}

    def _kind(self, db: Db, p: Principal, kind: str) -> rules.Kind:
        if kind not in rules.KINDS:
            raise NotFound("There is no such kind of record.")
        if kind not in self.kinds_for(db, p):
            raise Forbidden("You do not have access to these records.", details={"permission": rules.KINDS[kind].permission})
        return rules.KINDS[kind]

    @staticmethod
    def readable(db: Db, p: Principal, kind: str, ids: list[Any]) -> set[str]:
        """Of these records, those the person may open. Only documents differ from one to the next."""
        if kind != "documents":
            return {str(i) for i in ids}
        d = departments_for(p, "docs.read")
        scope = None if d is None else sorted(d)
        return {str(i) for i in ids if db.scalar("may_read_document", document_id=i, user_id=p.user_id, departments=scope)}

    @staticmethod
    def facts(db: Db, kind: str, ids: list[Any]) -> dict[str, dict]:
        rows = db.all(f"ident_facts_{kind}", ids=pg_array(ids)) if ids else []
        for r in rows:
            if kind == "assets":
                r["condition"] = CONDITION[r["condition"]][0].capitalize() if r["condition"] in CONDITION else r["condition"]
                r["blocks"] = [rules.EQUIPMENT.get(b, rules.words(b)) for b in r["blocks"] or []]
                r["warnings"] = [rules.EQUIPMENT.get(b, rules.words(b)) for b in r["warnings"] or []]
            if kind == "lots" and r["balance"] is not None:
                r["balance_text"] = f"{r['balance'].normalize():f} {r['unit']}"
        return {str(r["id"]): r for r in rows}

    @staticmethod
    def for_people(kind: str, facts: dict[str, Any]) -> dict[str, Any]:
        """The same facts as they are printed or shown."""
        return {**facts, "balance": facts.get("balance_text")} if kind == "lots" else facts

    # ---- what there is to choose ---------------------------------------------------------------------------------------------
    def catalogue(self, db: Db, p: Principal) -> dict:
        """Everything the screens need to offer choices: kinds, their codes and fields, sizes, and what the person may do."""
        mine = self.kinds_for(db, p)
        return {
            "kinds": [{"code": c, "label": k.label, "plural": k.plural, "fields": [{"code": f, "label": w, "changes": f in rules.CHANGING} for f, w in k.fields.items()],
                       "usual": list(k.usual), "symbologies": list(rules.symbologies(c)), "public": c in rules.PUBLIC_KINDS} for c, k in rules.KINDS.items() if c in mine],
            "symbologies": [{"code": c, "label": k.name, "linear": k.linear, "gs1": k.gs1 or c in ("gs1_link", "ean13", "itf14")} for c, k in symbols.KINDS.items()],
            "layout": STANDARD_LAYOUT, "dpi": [203, 300, 600], "public_url": self.public_url or None, "generate_at_once": GENERATE_AT_ONCE, "labels_at_once": LABELS_AT_ONCE,
            "can": {a: can(p, f"code.{a}") for a in ("read", "generate", "control", "settings")}}

    def candidates(self, db: Db, p: Principal, kind: str, search: str | None, without: str | None) -> list[dict]:
        require(p, "code.generate")
        self._kind(db, p, kind)
        return db.all("ident_candidates", kind=kind, search=(search or "").strip() or None, without=without or None, most=500, **self.scope(p))

    # ---- making codes ------------------------------------------------------------------------------------------------------------
    def generate(self, db: Db, p: Principal, *, kind: str, symbology: str, record_ids: list[uuid.UUID], public: bool) -> dict:
        """One answer for each record: made, there already, or why not. What can be made is made."""
        require(p, "code.generate")
        self._kind(db, p, kind)
        if symbology not in rules.symbologies(kind):
            raise Invalid(f"A {rules.KINDS[kind].label.lower()} does not carry this kind of code.", code="bad_symbology")
        if public:
            require(p, "code.settings")
            if kind not in rules.PUBLIC_KINDS:
                raise Invalid("Only the codes of products and their lots can be shown to people without an account.", code="not_public")
        ids = list(dict.fromkeys(record_ids))
        if not ids or len(ids) > GENERATE_AT_ONCE:
            raise Invalid(f"Choose 1 to {GENERATE_AT_ONCE} records at a time.", code="too_many")
        records = {str(r["id"]): r for r in db.all("ident_records", kind=kind, ids=pg_array(ids))}
        facts = self.facts(db, kind, ids) if public else {}
        allowed = self.readable(db, p, kind, ids)
        live = {str(r["record_id"]): r["id"] for r in db.all("ident_live_codes", kind=kind, symbology=symbology, ids=pg_array(ids))}
        ready: list[tuple[str, dict, str, str, str]] = []
        out: dict[str, dict] = {}
        for key in map(str, ids):
            r = records.get(key)
            if r is None or key not in allowed:
                out[key] = {"record_id": key, "result": "refused", "message": "The record was not found."}
                continue
            out[key] = {"record_id": key, "number": r["number"], "title": r["title"]}
            if key in live:
                out[key] |= {"result": "exists", "code_id": live[key], "message": "It has this kind of code already."}
                continue
            token = new_token()
            try:
                if public and facts[key].get("material_kind") != "finished":
                    raise Invalid("Only finished products can be shown to people without an account.", code="not_public")
                text, lookup = rules.content(kind, symbology, r, token, self.public_url or None)
                symbols.make(symbology, text)
            except DomainError as e:
                out[key] |= {"result": "refused", "message": e.message}
                continue
            ready.append((key, r, token, text, lookup))
        gone = {r["lookup"] for r in db.all("ident_revoked", kind=kind, lookups=pg_array(x[4] for x in ready))} if ready and symbology != "qr" else set()
        for key, r, token, text, lookup in ready:
            if lookup in gone:
                out[key] |= {"result": "refused", "message": "This identity was revoked and is not issued again."}
                continue
            row = db.must("ident_add_code", token=token, kind=kind, record_id=r["id"], symbology=symbology, content=text, lookup=lookup, number=r["number"], title=r["title"], public=public)
            out[key] |= {"result": "made", "code_id": row["id"]}
        results = list(out.values())
        return {"results": results, "made": sum(r["result"] == "made" for r in results), "existed": sum(r["result"] == "exists" for r in results), "refused": sum(r["result"] == "refused" for r in results)}

    # ---- register and one code ---------------------------------------------------------------------------------------------------------
    def codes(self, db: Db, p: Principal, *, kind: str | None = None, status: str | None = None, search: str | None = None, record_id: Any = None) -> list[dict]:
        if record_id is None:
            require(p, "code.read")
        kinds = self.kinds_for(db, p)
        if kind:
            self._kind(db, p, kind)
            kinds = [kind]
        rows = db.all("ident_codes", kinds=pg_array(kinds), status=status or None, search=(search or "").strip() or None, record_id=record_id, most=1000, **self.scope(p))
        return [{k: v for k, v in r.items() if k != "token"} for r in rows]

    def _code(self, db: Db, p: Principal, code_id: Any) -> dict:
        c = db.one("ident_code", code_id=code_id)
        if c is None or c["kind"] not in self.kinds_for(db, p) or not self.readable(db, p, c["kind"], [c["record_id"]]):
            raise NotFound("The code was not found.")
        return c

    def code(self, db: Db, p: Principal, code_id: Any) -> dict:
        c = self._code(db, p, code_id)
        kinds, scope = pg_array([c["kind"]]), self.scope(p)
        s = symbols.make(c["symbology"], c["content"])
        out = {**{k: v for k, v in c.items() if k not in ("token", "replaced_by_token", "tenant_id")}, "symbology_name": symbols.KINDS[c["symbology"]].name,
               "symbol": {"modules": [s.width, s.height], "least_module_mm": s.rule.least_mm, "least_width_mm": round((s.width + 2 * s.rule.quiet) * s.rule.least_mm, 1), "quiet_zone": s.rule.quiet},
               "out_of_date": self._out_of_date(db, c)}
        if can(p, "code.read"):
            out["prints"] = db.all("ident_prints", kinds=kinds, code_id=c["id"], most=200, **scope)
            out["scans"] = db.all("ident_scans", kinds=kinds, code_id=c["id"], mine=None, outcome=None, most=200, **scope)
        if c["kind"] == "lots" and c["symbology"] == "gs1_datamatrix":
            out["serials"] = db.must("ident_serial_counts", lot_id=c["record_id"], code_id=c["id"])
        return out

    def _out_of_date(self, db: Db, c: dict) -> str | None:
        """Why the printed content no longer fits the record: a changed expiry date, another web address."""
        r = db.all("ident_records", kind=c["kind"], ids=pg_array([c["record_id"]]))
        if not r:
            return None
        try:
            now, _ = rules.content(c["kind"], c["symbology"], r[0], c["token"], self.public_url or None)
        except Invalid as e:
            return e.message
        return None if now == c["content"] else "The record or the address of this system changed since this code was made."

    def image(self, db: Db, p: Principal, code_id: Any, form: str) -> tuple[str, bytes, str]:
        """The symbol alone, for artwork and documents: SVG in real size, or PNG."""
        c = self._code(db, p, code_id)
        s = symbols.make(c["symbology"], c["content"])
        name = f"{c['number']}-{c['symbology']}"
        if form == "svg":
            return f"{name}.svg", symbols.svg(s, max(s.rule.least_mm, 0.33)).encode(), MEDIA["svg"]
        return f"{name}.png", code_label.png(symbols.draw(s, 8, 160), 300), MEDIA["png"]

    # ---- status ------------------------------------------------------------------------------------------------------------------------------
    def set_status(self, db: Db, p: Principal, code_id: Any, *, status: str, row_version: int, reason: str) -> dict:
        require(p, "code.control")
        c = self._code(db, p, code_id)
        if (c["status"], status) not in {("active", "suspended"), ("active", "revoked"), ("suspended", "active"), ("suspended", "revoked")}:
            raise Conflict(f"A code that is {c['status']} cannot become {status}.", code="code_final")
        db.set_reason(need_reason(reason))
        if db.one("ident_set_status", code_id=c["id"], row_version=row_version, status=status) is None:
            raise StaleVersion("Someone else changed this code. Reload it and try again.")
        db.set_reason(None)
        return self.code(db, p, c["id"])

    def set_public(self, db: Db, p: Principal, code_id: Any, *, public: bool, row_version: int, reason: str) -> dict:
        require(p, "code.settings")
        c = self._code(db, p, code_id)
        if public and (c["kind"] not in rules.PUBLIC_KINDS or self.facts(db, c["kind"], [c["record_id"]])[str(c["record_id"])]["material_kind"] != "finished"):
            raise Invalid("Only the codes of finished products and their lots can be shown to people without an account.", code="not_public")
        db.set_reason(need_reason(reason))
        if db.one("ident_set_public", code_id=c["id"], row_version=row_version, public=public) is None:
            raise StaleVersion("Someone else changed this code. Reload it and try again.")
        db.set_reason(None)
        return self.code(db, p, c["id"])

    def replace(self, db: Db, p: Principal, code_id: Any, *, row_version: int, reason: str) -> dict:
        """A new code for the same record; from now on a scan of the old one says that it was replaced."""
        require(p, "code.control")
        c = self._code(db, p, code_id)
        if c["status"] not in ("active", "suspended"):
            raise Conflict(f"A code that is {c['status']} cannot be replaced.", code="code_final")
        r = db.all("ident_records", kind=c["kind"], ids=pg_array([c["record_id"]]))[0]
        token = new_token()
        text, lookup = rules.content(c["kind"], c["symbology"], r, token, self.public_url or None)
        if text == c["content"]:
            raise Conflict("This kind of code always holds the same for this record, so a new one could not be told from the old one. Print the label again, or revoke the code.", code="same_content")
        symbols.make(c["symbology"], text)
        db.set_reason(need_reason(reason))
        new = db.scalar("ident_replace_code", code_id=c["id"], row_version=row_version, new_id=uuid.uuid4(), token=token, content=text, lookup=lookup, number=r["number"], title=r["title"])
        if new is None:
            raise StaleVersion("Someone else changed this code. Reload it and try again.")
        db.set_reason(None)
        return self.code(db, p, new)

    # ---- labels --------------------------------------------------------------------------------------------------------------------------------------
    def _design(self, db: Db, kind: str, template_id: Any, layout: dict | None) -> tuple[code_label.Design, Any]:
        if template_id:
            t = db.one("ident_template", template_id=template_id)
            if t is None or not t["active"]:
                raise NotFound("The label template was not found.")
            if t["kind"] != kind:
                raise Invalid(f"This template is for {rules.KINDS[t['kind']].plural.lower()}.", code="wrong_template")
            return code_label.Design(float(t["width_mm"]), float(t["height_mm"]), t["dpi"], t["symbology"], tuple(t["fields"]), t["show_company"], t["show_logo"]), t["id"]
        v = {**STANDARD_LAYOUT, **{k: x for k, x in (layout or {}).items() if x is not None}}
        fields = tuple(rules.KINDS[kind].usual if v.get("fields") is None else v["fields"])
        self._check_fields(kind, fields)
        return code_label.Design(float(v["width"]), float(v["height"]), int(v["dpi"]), "qr", fields, bool(v["show_company"]), bool(v["show_logo"])), None

    @staticmethod
    def _check_fields(kind: str, fields: Any) -> None:
        if wrong := [f for f in fields if f not in rules.KINDS[kind].fields]:
            raise Invalid(f"A label of this kind has no field “{wrong[0]}”.", code="bad_field")

    def _head(self, db: Db, d: code_label.Design) -> tuple[str, Image.Image | None]:
        company = OutputService(self.files).layout(db).display_name if d.show_company else ""
        logo = None
        if d.show_logo and (data := logo_of(db, self.files, db.scalar("identity_for", site_id=None, department_id=None))):
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as im:
                rgba = im.convert("RGBA")
            logo = Image.new("RGB", rgba.size, "white")
            logo.paste(rgba, mask=rgba.getchannel("A"))
        return company, logo

    def _content(self, d: code_label.Design, kind: str, facts: dict, symbology: str, text: str, *, serial: str | None = None) -> code_label.Content:
        rows = rules.shown(kind, self.for_people(kind, facts), [f for f in d.fields if f != "number"] if symbology == "code128" else d.fields)
        names = rules.KINDS[kind].fields
        if serial:
            rows.append(("Serial", serial))
        under = text if symbology != "qr" else str(facts["number"])
        if symbology in ("gs1_link", "gs1_datamatrix"):
            under = str(facts["number"])
        keep = frozenset({names[f] for f in ("number", "batch", "supplier_lot", "expiry_date", "gtin", "serial_no") if f in names} | {"Serial"})
        return code_label.Content(str(facts["title"]), under, tuple(rows), symbols.make(symbology, text), keep)

    def preview(self, db: Db, p: Principal, *, kind: str, record_id: Any, symbology: str, template_id: Any, layout: dict | None) -> bytes:
        """How the label will look. A QR code in it holds a number that no record has, and the word PREVIEW runs across it."""
        if not (can(p, "code.generate") or can(p, "code.settings")):
            require(p, "code.generate")
        self._kind(db, p, kind)
        r = db.all("ident_records", kind=kind, ids=pg_array([record_id]))
        if not r or not self.readable(db, p, kind, [record_id]):
            raise NotFound("The record was not found.")
        d, _ = self._design(db, kind, template_id, layout)
        text, _ = rules.content(kind, symbology, r[0], "0" * 16, self.public_url or None)
        company, logo = self._head(db, d)
        im = code_label.dots(d, self._content(d, kind, self.facts(db, kind, [record_id])[str(record_id)], symbology, text), company, logo).convert("RGB")
        size = max(12, im.width // 9)
        font = code_label._font(size * 72 / d.dpi, True, d.dpi)
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((im.width / 2, im.height / 2), "PREVIEW", font=font, anchor="mm", fill=(0, 87, 255, 90))
        out = io.BytesIO()
        Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB").save(out, "PNG")
        return out.getvalue()

    def labels(self, db: Db, p: Principal, *, code_ids: list[uuid.UUID], template_id: Any, layout: dict | None, form: str, copies: int, sheet: bool, reason: str | None,
               serial_count: int | None = None, serials: list[str] | None = None) -> tuple[str, bytes, str]:
        """The label file of one or more codes of one kind of record. Every file is recorded, with its fingerprint."""
        require(p, "code.generate")
        ids = list(dict.fromkeys(code_ids))
        if not ids or len(ids) > LABELS_AT_ONCE:
            raise Invalid(f"Choose 1 to {LABELS_AT_ONCE} codes for one file.", code="too_many")
        found = {c["id"]: c for c in db.all("ident_codes_by_id", ids=pg_array(ids))}
        codes = [found[i] for i in ids if i in found]
        kinds = {c["kind"] for c in codes}
        if len(codes) != len(ids) or len(kinds) != 1 or not kinds <= set(self.kinds_for(db, p)):
            raise NotFound("A code was not found, or the codes are of different kinds of record.")
        kind = kinds.pop()
        if len(self.readable(db, p, kind, [c["record_id"] for c in codes])) < len({c["record_id"] for c in codes}):
            raise NotFound("A code was not found.")
        if bad := [c for c in codes if c["status"] != "active"]:
            raise Conflict(f"The code of {bad[0]['number']} is {bad[0]['status']}: no label is printed for it.", code="code_not_active")
        d, template = self._design(db, kind, template_id, layout)
        facts = self.facts(db, kind, [c["record_id"] for c in codes])
        packs: list[str] = []
        if serial_count or serials:
            packs = self._serials(db, codes, serial_count, serials)
        why = (reason or "").strip() or None
        if (again := db.all("ident_printed_before", ids=pg_array(ids), serials=pg_array(packs))) and (why is None or len(why) < 3):
            raise Invalid("Labels of " + ", ".join(r["number"] for r in again[:5]) + (" and others" if len(again) > 5 else "") + " were made before. Say why they are needed again.", code="reason_required",
                          details={"fields": {"reason": "Say why, for example: damaged, lost, wrong size."}, "numbers": [r["number"] for r in again]})
        company, logo = self._head(db, d)
        one = lambda c, text, serial=None: self._content(d, kind, facts[str(c["record_id"])], c["symbology"], text, serial=serial)  # noqa: E731
        if packs:
            items = [(f"{codes[0]['number']}-{s}", one(codes[0], codes[0]["content"] + f"(21){s}", s)) for s in packs]
        else:
            twice = len({c["number"] for c in codes}) < len(codes)  # a record can have codes of several kinds
            items = [(f"{c['number']}-{c['symbology']}" if twice else c["number"], one(c, c["content"])) for c in codes]
        name, data, media = self._file(d, items, company, logo, form, copies, sheet)
        digest, run = hashlib.sha256(data).hexdigest(), uuid.uuid4()
        made = json.dumps({**asdict(d), "symbology": None, "sheet": sheet})
        for c in codes:
            db.run("ident_add_print", run_id=run, code_id=c["id"], template_id=template, layout=made, format=form, copies=copies, serials=pg_array(packs), reason=why, sha256=digest)
        return name, data, media

    @staticmethod
    def _serials(db: Db, codes: list[dict], count: int | None, serials: list[str] | None) -> list[str]:
        """Pack labels: the serial numbers the warehouse commissioned for the lot. None is invented here."""
        c = codes[0]
        if len(codes) != 1 or c["kind"] != "lots" or c["symbology"] != "gs1_datamatrix":
            raise Invalid("Pack labels with serial numbers are made from the GS1 DataMatrix of one lot.", code="bad_serials")
        if serials:
            wanted = list(dict.fromkeys(s.strip().upper() for s in serials if s.strip()))
            have = {r["serial"] for r in db.all("ident_serials_of_lot", lot_id=c["record_id"], serials=pg_array(wanted))}
            if missing := [s for s in wanted if s not in have]:
                raise Invalid(f"{missing[0]} is not a commissioned serial number of this lot.", code="bad_serials")
        else:
            wanted = [r["serial"] for r in db.all("ident_serials_to_print", lot_id=c["record_id"], code_id=c["id"], most=min(count or 0, LABELS_AT_ONCE))]
            if not wanted:
                raise Conflict("Every commissioned serial number of this lot has a label. Commission more on the lot, or name the ones to print again.", code="no_serials")
        if len(wanted) > LABELS_AT_ONCE:
            raise Invalid(f"At most {LABELS_AT_ONCE} labels in one file.", code="too_many")
        return wanted

    @staticmethod
    def _file(d: code_label.Design, items: list[tuple[str, code_label.Content]], company: str, logo: Image.Image | None, form: str, copies: int, sheet: bool) -> tuple[str, bytes, str]:
        stem = f"label-{items[0][0]}" if len(items) == 1 else f"labels-{len(items)}"
        if form == "svg":
            files = [(f"{n}.svg", symbols.svg(c.symbol, max(c.symbol.rule.least_mm, 0.33)).encode()) for n, c in items]
        else:
            # Drawn at the printer's resolution and read back, also when the file is a PDF.
            drawn = [(n, code_label.dots(d, c, company, logo)) for n, c in items]
            if form == "pdf":
                return f"{stem}.pdf", code_label.pdf(d, [c for _, c in items], company, logo, title=f"Labels: {items[0][0]}" + (f" and {len(items) - 1} more" if len(items) > 1 else ""), sheet=sheet, copies=copies), MEDIA["pdf"]
            if form == "zpl":
                return f"{stem}.zpl", "".join(code_label.zpl(im, copies) for _, im in drawn).encode(), MEDIA["zpl"]
            files = [(f"{n}.png", code_label.png(im, d.dpi)) for n, im in drawn]
        if len(files) == 1:
            return files[0][0], files[0][1], MEDIA[form]
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n, data in files:
                z.writestr(n.replace("/", "_").replace("\\", "_"), data)
        return f"{stem}-{form}.zip", out.getvalue(), MEDIA["zip"]

    def prints(self, db: Db, p: Principal) -> list[dict]:
        require(p, "code.read")
        return db.all("ident_prints", kinds=pg_array(self.kinds_for(db, p)), code_id=None, most=1000, **self.scope(p))

    def scans(self, db: Db, p: Principal, *, mine: bool, outcome: str | None) -> list[dict]:
        if not mine:
            require(p, "code.read")
        return db.all("ident_scans", kinds=pg_array(self.kinds_for(db, p)), code_id=None, mine=p.user_id if mine else None, outcome=outcome or None, most=50 if mine else 1000, **self.scope(p))

    # ---- templates, settings, overview ------------------------------------------------------------------------------------------------------------------
    def templates(self, db: Db, p: Principal) -> list[dict]:
        mine = self.kinds_for(db, p)
        return [t for t in db.all("ident_templates") if t["kind"] in mine or can(p, "code.settings")]

    def save_template(self, db: Db, p: Principal, *, template_id: Any, row_version: int, reason: str, values: dict) -> dict:
        require(p, "code.settings")
        kind = values["kind"]
        if kind not in rules.KINDS or values["symbology"] not in rules.symbologies(kind):
            raise Invalid("This kind of record does not carry this kind of code.", code="bad_symbology")
        self._check_fields(kind, values["fields"])
        db.set_reason(need_reason(reason))
        v = {**values, "fields": pg_array(values["fields"])}
        if template_id is None:
            v.pop("active")
            row = db.must("ident_add_template", **v)
        else:
            v.pop("kind")
            old = db.one("ident_template", template_id=template_id)
            if old is None:
                raise NotFound("The label template was not found.")
            if old["kind"] != kind:
                raise Invalid("A template stays with its kind of record. Make a new one.", code="wrong_template")
            changed = db.one("ident_update_template", template_id=template_id, row_version=row_version, **v)
            if changed is None:
                raise StaleVersion("Someone else changed this template. Reload it and try again.")
            row = changed
        db.set_reason(None)
        return db.must("ident_template", template_id=row["id"])

    def settings(self, db: Db, p: Principal) -> dict:
        if not can(p, "code.settings"):
            require(p, "code.read")
        return db.one("ident_setting") or {"public_enabled": False, "public_note": "", "public_contact": "", "row_version": 0, "updated_at": None, "updated_by_name": None}

    def save_settings(self, db: Db, p: Principal, *, row_version: int, reason: str, values: dict) -> dict:
        require(p, "code.settings")
        db.set_reason(need_reason(reason))
        if row_version == 0 and db.one("ident_setting") is None:
            db.run("ident_add_setting", **values)
        elif db.one("ident_update_setting", row_version=row_version, **values) is None:
            raise StaleVersion("Someone else changed the settings. Reload them and try again.")
        db.set_reason(None)
        return self.settings(db, p)

    def overview(self, db: Db, p: Principal) -> dict:
        require(p, "code.read")
        kinds = self.kinds_for(db, p)
        rows = {r["kind"]: r for r in db.all("ident_coverage", kinds=pg_array(kinds))}
        return {"counts": db.must("ident_counts"), "coverage": [{"kind": k, "label": rules.KINDS[k].plural, "records": rows[k]["records"], "with_code": rows[k]["with_code"]} for k in kinds if k in rows],
                "days": db.all("ident_scan_days", tz=db.scalar("kpi_time_zone") or "UTC"),
                "stops": db.all("ident_scans", kinds=pg_array(kinds), code_id=None, mine=None, outcome="stop", most=10, **self.scope(p))}

