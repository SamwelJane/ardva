"""The rest of Pharm Dawa's records: warehouse, laboratory, documents, logbooks, training, audits, complaints, returns,
a mock recall, management reviews, maintenance plans, qualifications, cleaning, monitoring, pest control, waste and
the validation registers. Run after app.demo.pharm_dawa; it builds on the batches, suppliers and deviations loaded there.

    python -m app.demo.pharm_dawa_more --tenant PHARMDAWA --user anthony.maina --register --dry-run
    python -m app.demo.pharm_dawa_more --tenant PHARMDAWA --user anthony.maina

The records keep past dates, so they go through migration.load, the one function allowed to do that: it checks every
field and foreign key and writes the audit trail. The loader knows nine record types as delivered. --register adds the
others to its list (migration.target) as the database owner, with ARDVA_MIGRATION_DATABASE_URL. Do that only in a
local demonstration database: it also makes these types appear in the import tool.

No electronic signatures are made, so these records show none, and nobody has a personal qualification (it cannot exist
without the assessor's signature). Everything is invented.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import random
import sys
import uuid
from collections import defaultdict
from typing import Any, cast
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.domain import logbook_schema
from app.services.documents import DOCUMENT_TYPES
from app.services.governance import PRINCIPLES
from app.services.migration import load_demo
from app.services.personnel import HEALTH_QUESTIONS, _add_months
from app.services.production import _tests

TARGETS = [  # kind, table, title, module; in loading order
    ("materials", "stock.material", "Materials", "warehouse"), ("lots", "stock.lot", "Lots", "warehouse"),
    ("dispatches", "stock.dispatch", "Dispatches", "warehouse"), ("movements", "stock.movement", "Stock movements", "warehouse"),
    ("dispatch_lines", "stock.dispatch_line", "Dispatch lines", "warehouse"), ("counts", "stock.stock_count", "Stock counts", "warehouse"),
    ("methods", "lab.method", "Analytical methods", "production"), ("specs", "lab.spec", "Specifications", "production"),
    ("samples", "lab.sample", "Samples", "production"), ("results", "lab.result", "Results", "production"), ("oos", "lab.oos", "OOS", "production"),
    ("studies", "lab.stability_study", "Stability studies", "production"), ("pulls", "lab.stability_pull", "Stability pulls", "production"),
    ("documents", "docs.document", "Documents", "documents"), ("versions", "docs.document_version", "Document versions", "documents"),
    ("copies", "docs.controlled_copy", "Controlled copies", "documents"), ("templates", "logbook.template", "Logbook templates", "documents"),
    ("logbooks", "logbook.logbook", "Logbooks", "documents"), ("entries", "logbook.entry", "Logbook entries", "documents"),
    ("curricula", "training.curriculum", "Curricula", "training"), ("curriculum_roles", "training.curriculum_role", "Curriculum roles", "training"),
    ("curriculum_documents", "training.curriculum_document", "Curriculum documents", "training"),
    ("assignments", "training.assignment", "Training assignments", "training"), ("effect_checks", "training.effectiveness_check", "Training effectiveness", "training"),
    ("qualification_types", "training.qualification_type", "Qualification types", "training"), ("visits", "training.visit", "Visitors", "training"),
    ("pm_plans", "eng.pm_plan", "Maintenance plans", "engineering"), ("qualifications", "eng.qualification", "Equipment qualifications", "engineering"),
    ("cleanings", "eng.cleaning", "Cleaning", "engineering"), ("points", "eng.monitoring_point", "Monitoring points", "engineering"),
    ("readings", "eng.monitoring_result", "Monitoring readings", "engineering"), ("stations", "eng.pest_station", "Pest control stations", "engineering"),
    ("pest_checks", "eng.pest_check", "Pest control checks", "engineering"), ("waste", "eng.waste", "Waste", "engineering"),
    ("change_actions", "quality.change_action", "Change actions", "quality"), ("complaints", "quality.complaint", "Complaints", "quality"),
    ("returns", "quality.product_return", "Returns", "quality"), ("recalls", "quality.recall", "Recalls", "quality"),
    ("recall_contacts", "quality.recall_contact", "Recall contacts", "quality"), ("audits", "quality.audit", "Audits", "quality"),
    ("findings", "quality.audit_finding", "Audit findings", "quality"), ("systems", "gov.system", "Computerised systems", "analytics"),
    ("system_reviews", "gov.system_review", "System reviews", "analytics"), ("at_reviews", "gov.at_review", "Audit trail reviews", "analytics"),
    ("alcoa", "gov.alcoa_assessment", "ALCOA+ assessments", "analytics"), ("vmp", "gov.vmp_item", "Validation plan items", "analytics"),
    ("reviews", "quality.management_review", "Management reviews", "quality"),
]
ORDER = [t[0] for t in TARGETS[:-1]] + ["work_orders", "capas", "reviews"]
SEQUENCES = {  # record type -> numbering key and pattern (the services' own)
    "lots": ("stock.lot", "LOT-{YYYY}-{SEQ:5}"), "dispatches": ("stock.dispatch", "DSP-{YYYY}-{SEQ:5}"), "samples": ("lab.sample", "S-{YYYY}-{SEQ:5}"),
    "oos": ("lab.oos", "OOS-{YYYY}-{SEQ:3}"), "studies": ("lab.stability_study", "STB-{YYYY}-{SEQ:3}"), "logbooks": ("logbook.logbook", "LB-{SEQ:5}"),
    "qualifications": ("eng.qualification", "QUAL-{YYYY}-{SEQ:3}"), "cleanings": ("eng.cleaning", "CLN-{YYYY}-{SEQ:5}"), "waste": ("eng.waste", "WST-{YYYY}-{SEQ:4}"),
    "complaints": ("quality.complaint", "CMP-{YYYY}-{SEQ:4}"), "returns": ("quality.return", "RET-{YYYY}-{SEQ:4}"), "recalls": ("quality.recall", "RCL-{YYYY}-{SEQ:3}"),
    "audits": ("quality.audit", "AUD-{YYYY}-{SEQ:3}"), "reviews": ("quality.review", "MR-{YYYY}-{SEQ:2}"),
}

QA, MANAGER, RELEASE, SPECIALIST, OFFICERS = "esther.gitau", "daniel.ouma", "priscilla.rono", "faith.musyoka", ("brian.mutwiri", "lydia.nyakundi")
VALIDATION, VAL_ENGINEER, QC_HEAD, MICRO_HEAD, MICRO = "victor.okoth", "naomi.koech", "peter.kilonzo", "zainab.omar", "dennis.gichuki"
CHEMISTS = ("kevin.sang", "grace.owino", "mercy.mwangi")
STORES, RAW, FINISHED, DISPATCH = "charles.kirimi", "irene.ogutu", "abdullahi.ali", "joyce.mogaka"
ENG_MANAGER, PLANNER, UTILITIES = "francis.githinji", "linda.mutai", "emmanuel.shikuku"

# ---- warehouse -------------------------------------------------------------------------------------------------
MATERIALS = [  # code, name, kind, unit, storage, months, supplier code, usual delivery
    ("RM-PCM", "Paracetamol BP", "active_substance", "kg", "Below 25 C, dry", 48, "SUP-0001", 2500), ("RM-IBU", "Ibuprofen BP", "active_substance", "kg", "Below 25 C", 48, "SUP-0001", 1000),
    ("RM-MET", "Metformin hydrochloride BP", "active_substance", "kg", "Below 25 C, dry", 48, "SUP-0002", 1500), ("RM-AML", "Amlodipine besylate BP", "active_substance", "kg", "Below 25 C, away from light", 36, "SUP-0003", 25),
    ("RM-CET", "Cetirizine dihydrochloride BP", "active_substance", "kg", "Below 25 C", 36, "SUP-0003", 25), ("RM-STA", "Maize starch BP", "excipient", "kg", "Below 25 C, dry", 36, "SUP-0004", 500),
    ("RM-POV", "Povidone K30", "excipient", "kg", "Below 25 C, dry", 36, "SUP-0004", 200), ("RM-MGS", "Magnesium stearate BP", "excipient", "kg", "Below 25 C", 36, "SUP-0004", 50),
    ("RM-MCC", "Microcrystalline cellulose PH102", "excipient", "kg", "Below 25 C, dry", 36, "SUP-0005", 600), ("RM-CCS", "Croscarmellose sodium", "excipient", "kg", "Below 25 C, dry", 36, "SUP-0005", 100),
    ("RM-SUC", "Sucrose, pharmaceutical grade", "excipient", "kg", "Below 25 C, dry", 24, "SUP-0006", 4000),
    ("PM-FOIL", "Printed blister foil", "packaging", "kg", "Below 30 C", 36, "SUP-0007", 600), ("PM-CTN", "Cartons and leaflets, printed", "packaging", "units", "Locked cage", 60, "SUP-0007", 60000),
    ("PM-BOT", "PET bottle 100 ml with cap", "packaging", "units", "Below 30 C", 60, "SUP-0008", 100000),
]
RECIPES: dict[str, dict[str, float]] = {  # quantity for one batch
    "PCM-500": {"RM-PCM": 250, "RM-STA": 25, "RM-POV": 6, "RM-MGS": 2, "PM-FOIL": 45, "PM-CTN": 5050}, "MET-500": {"RM-MET": 150, "RM-MCC": 20, "RM-POV": 8, "RM-MGS": 1.5, "PM-FOIL": 28, "PM-CTN": 3030},
    "IBU-400": {"RM-IBU": 120, "RM-MCC": 40, "RM-CCS": 8, "RM-MGS": 1.5, "PM-FOIL": 28, "PM-CTN": 3030}, "AML-005": {"RM-AML": 2.8, "RM-MCC": 60, "RM-STA": 15, "RM-MGS": 0.8, "PM-FOIL": 30, "PM-CTN": 4040},
    "CET-010": {"RM-CET": 4, "RM-MCC": 45, "RM-STA": 20, "RM-MGS": 0.7, "PM-FOIL": 30, "PM-CTN": 4040}, "PCS-120": {"RM-PCM": 48, "RM-SUC": 900, "PM-BOT": 20300, "PM-CTN": 20200},
}
CUSTOMERS = ["Afya Bora Distributors", "Mkoa Medical Supplies", "Tiba Njema Wholesalers", "Kilima Hospital Stores", "Pwani Pharma Traders", "Ziwa Health Supplies", "Savanna Chemists Group", "Bonde Mission Hospital"]

# ---- laboratory ------------------------------------------------------------------------------------------------
METHODS = [  # code, title, technique, basis, reference
    ("MTH-0001", "Assay of paracetamol by HPLC", "hplc", "compendial", "BP monograph, Paracetamol Tablets"), ("MTH-0002", "Assay of metformin by HPLC", "hplc", "verified", "Verification report VR-021"),
    ("MTH-0003", "Assay of ibuprofen by HPLC", "hplc", "compendial", "BP monograph, Ibuprofen Tablets"), ("MTH-0004", "Assay of amlodipine by HPLC", "hplc", "validated", "Validation report VR-034"),
    ("MTH-0005", "Assay of cetirizine by HPLC", "hplc", "validated", "Validation report VR-035"), ("MTH-0006", "Dissolution of tablets, paddle apparatus", "dissolution", "compendial", "BP Appendix XII B"),
    ("MTH-0007", "Water content by Karl Fischer", "karl_fischer", "compendial", "BP Appendix IX C"), ("MTH-0008", "Identification by infrared spectrum", "ir", "compendial", "BP Appendix II A"),
    ("MTH-0009", "Total aerobic microbial count", "microbiology", "verified", "Suitability report VR-040"), ("MTH-0010", "Loss on drying", "physical", "compendial", "BP Appendix IX D"),
    ("MTH-0011", "pH of liquids", "physical", "compendial", "BP Appendix V L"), ("MTH-0012", "Printed packaging inspection", "physical", "verified", "Internal method, report VR-044"),
]
ASSAY = {"PCM-500": "MTH-0001", "MET-500": "MTH-0002", "IBU-400": "MTH-0003", "AML-005": "MTH-0004", "CET-010": "MTH-0005", "PCS-120": "MTH-0001"}


def t(name: str, method: str, unit: str = "", low: float | None = None, high: float | None = None, expected: str | None = None) -> dict:
    return {"name": name, "method": method, "unit": unit, "min": low, "max": high, "expected": expected}


def product_tests(code: str) -> list[dict]:
    common = [t("Appearance", "", expected="Complies"), t("Identification", "MTH-0008", expected="Complies"), t("Assay", ASSAY[code], "%", 95, 105)]
    own = [t("pH", "MTH-0011", "", 5.0, 6.0)] if code == "PCS-120" else [t("Dissolution", "MTH-0006", "%", 80, None), t("Water content", "MTH-0007", "%", None, 5.0)]
    return _tests([*common, *own, t("Microbial count", "MTH-0009", "CFU/g", None, 1000)])


def material_tests(kind: str) -> list[dict]:
    if kind == "packaging":
        return _tests([t("Identity and text", "MTH-0012", expected="Matches approved proof"), t("Defects found", "MTH-0012", "%", None, 1.0)])
    out = [t("Appearance", "", expected="Complies"), t("Identification", "MTH-0008", expected="Complies"), t("Loss on drying", "MTH-0010", "%", None, 0.5 if kind == "active_substance" else 14.0)]
    return _tests([*out, t("Assay", "MTH-0001", "%", 98.5, 101.0)] if kind == "active_substance" else out)


# ---- documents and training ------------------------------------------------------------------------------------
DOCS = [  # key, type, title, department, author, purpose, steps, changed in the year
    ("SMF", "site_master_file", "Site master file", "QA", "samuel.njenga", "Describe the site, its products and its quality system.", ["Premises: one plant with solids, liquids, packing, laboratory and stores.", "Products: five tablets and one suspension.", "Update after any major change and at least once a year."], True),
    ("QM", "quality_manual", "Quality manual", "QA", "samuel.njenga", "Set out how quality is managed at Pharm Dawa.", ["Quality policy and responsibilities.", "Structure of procedures and records.", "Management review twice a year."], False),
    ("POL", "policy", "Data integrity policy", "QA", "samuel.njenga", "Keep records attributable, legible, contemporaneous, original and accurate.", ["Never share a password.", "Record work when it is done.", "Correct an entry with a reason; never erase."], False),
    ("DOC", "sop", "Control of documents", "QA", "samuel.njenga", "Write, review, approve and withdraw documents.", ["Use the current template.", "Return the old controlled copy before a new one is issued.", "Review every document before its due date."], True),
    ("DEV", "sop", "Handling of deviations", "QA", "samuel.njenga", "Report, investigate and close deviations.", ["Make the area safe and stop if product is at risk.", "Report within the shift.", "Classify within one working day.", "Close within 30 days."], False),
    ("CHG", "sop", "Change control", "QA", "samuel.njenga", "Assess and approve changes before they are made.", ["Describe the change and the reason.", "Assess registration, validation and training.", "Do not start before approval."], False),
    ("GMP", "sop", "Good manufacturing practice and hygiene", "QA", "samuel.njenga", "Basic rules for everyone on site.", ["Wash and dry hands before entering.", "No food, jewellery or phones in production.", "Report illness to the supervisor."], False),
    ("GWN", "sop", "Gowning for production areas", "PROD", "agnes.ombati", "Enter production without carrying contamination.", ["Remove outer shoes at the bench.", "Put on hair cover, then coat, then overshoes.", "Check yourself in the mirror."], True),
    ("DSP", "sop", "Dispensing of materials", "PROD", "agnes.ombati", "Weigh the right quantity of the right material.", ["Check the balance with a test weight.", "Calculate the active substance for assay and water content.", "A second person checks each weight and label."], True),
    ("GRN", "sop", "Wet granulation and drying", "PROD", "agnes.ombati", "Make granules within the moisture limits.", ["Check the dryer filter pressure.", "Add the binder over 3 to 4 minutes.", "Dry to 1.0 to 2.5% loss on drying."], False),
    ("CMP", "sop", "Tablet compression", "PROD", "patrick.cheruiyot", "Compress tablets of the right weight and hardness.", ["Check feeder clearance after a tooling change.", "Discard start-up tablets until three checks pass.", "Check weight every 30 minutes."], True),
    ("CLN", "sop", "Cleaning of equipment and rooms", "PROD", "agnes.ombati", "Remove the previous product before the next.", ["Take the equipment apart as shown.", "Wash, rinse with purified water and dry.", "Attach the clean label with the expiry."], False),
    ("LCL", "sop", "Line clearance and reconciliation", "PACK", "rose.wanyama", "Prevent mix-ups in packing.", ["Clear the line, bins and the space under conveyors.", "Count printed materials issued, used and returned.", "Stop if the difference is above 0.5%."], True),
    ("PCK", "sop", "Blister and bottle packing", "PACK", "rose.wanyama", "Pack product safely and traceably.", ["Check batch and expiry print at start-up.", "Do a leak test every hour.", "Compare the leaflet code with the order."], False),
    ("SMP", "sop", "Sampling of materials and products", "QC", "grace.owino", "Take samples that represent the lot.", ["Sample in the booth.", "Take the number of containers in the table.", "Label and sign at the point of sampling."], False),
    ("OOS", "sop", "Out-of-specification results", "QC", "grace.owino", "Investigate a failed result before any repeat.", ["Keep the solutions and tell the supervisor.", "Look for a laboratory cause first.", "Never average a failed result away."], False),
    ("STB", "sop", "Stability testing programme", "QC", "grace.owino", "Follow products over their shelf life.", ["Pull samples within the window.", "Test within 30 days.", "Report any trend."], True),
    ("LAB", "test_procedure", "Operation of the HPLC systems", "QC", "grace.owino", "Get reliable chromatographic results.", ["Run system suitability before samples.", "Record the column and injections.", "Save every run; never delete one."], False),
    ("RCV", "sop", "Receipt and storage of materials", "WHS", "samuel.njenga", "Accept only intact, identified goods.", ["Check the order, labels and seals.", "Keep new lots in quarantine.", "Scan the location when putting away."], False),
    ("SHP", "sop", "Dispatch and good distribution practice", "WHS", "samuel.njenga", "Ship released product in good condition.", ["Pick the earliest expiry first.", "Check vehicle cleanliness.", "Keep the customer's signed note."], False),
    ("MNT", "sop", "Preventive maintenance", "ENG", "samuel.njenga", "Keep equipment fit for use.", ["Follow the plan and its due date.", "Use only the listed grease and parts.", "Hand back clean equipment with a signature."], False),
    ("CAL", "sop", "Calibration of instruments", "ENG", "samuel.njenga", "Keep measurements traceable.", ["Use a reference with a valid certificate.", "Record values as found and as left.", "Raise a deviation when out of tolerance."], False),
    ("RCL", "sop", "Product recall", "QA", "samuel.njenga", "Remove product from the market quickly.", ["Head of QA decides within 24 hours.", "Tell the authority and every customer.", "Test the procedure once a year."], False),
    ("WIB", "work_instruction", "Daily check of balances", "QC", "grace.owino", "Find a faulty balance before it is used.", ["Check the level.", "Weigh the two test weights.", "Tag a failed balance and tell QA."], True),
]
CURRICULA = [  # code, name, roles, documents, effectiveness days
    ("GMP-BASIC", "GMP basics for everyone", ["staff"], ["GMP", "POL"], None),
    ("QUALITY-SYS", "Quality system for GMP staff", ["deviation_reporter"], ["DEV", "CHG"], None),
    ("PROD-OPS", "Production operations", ["production_operator", "production_supervisor"], ["GWN", "CLN", "LCL"], 60),
    ("PROD-PROCESS", "Processing supervisors", ["production_supervisor"], ["DSP", "GRN", "CMP", "PCK"], None),
    ("QC-LAB", "Laboratory work", ["qc_analyst", "qc_reviewer"], ["SMP", "OOS", "STB", "LAB", "WIB"], 60),
    ("STORES", "Warehouse work", ["warehouse_operator"], ["RCV", "SHP"], None),
    ("ENG-MAINT", "Maintenance and calibration", ["maintenance_technician", "engineering_supervisor"], ["MNT", "CAL"], None),
    ("QA-STAFF", "Quality assurance staff", ["qa_officer", "qa_specialist", "qa_decision_maker"], ["DOC", "RCL", "OOS"], None),
]
LOGBOOKS = [  # library form, title, department, place, header, what fills it
    ("1.1", "Tablet press 1 usage", "PROD", "Compression room 1", {"equipment_name_and_id": "Tablet press 1, TPR-01", "location": "Compression room 1"}, "use"),
    ("1.2", "Coating pan cleaning", "PROD", "Coating room", {"equipment_name_and_id": "Film coating pan, COT-01"}, "clean"),
    ("1.3", "Packing hall usage", "PACK", "Packing hall", {"room_name_and_id": "Packing hall, PK-01"}, "room"),
    ("4.1", "Raw materials store temperature and humidity", "WHS", "Raw materials store", {"room_id": "WH-01", "instrument_id": "TH-07", "limits": "NMT 25 C, RH NMT 60%"}, "climate"),
    ("6.1", "HPLC system 1 usage", "QC", "Instrument room", {"instrument_id": "HPL-01", "make_and_model": "Chromelia"}, "hplc"),
    ("7.1", "Goods receipt register", "WHS", "Receiving bay", {"warehouse": "Raw materials store"}, "receipt"),
]

# ---- engineering -----------------------------------------------------------------------------------------------
PLANS = [("TPR-01", "Lubricate, inspect cams and check compression rollers", 90), ("TPR-02", "Lubricate with the named grease, inspect turret bearing", 90), ("RMG-01", "Check seals, impeller clearance and interlocks", 90),
         ("FBD-01", "Check inlet filter, bags and air flow", 90), ("COT-01", "Check drive chain, spray guns and steam valve", 90), ("LQM-01", "Check agitator seal and jacket", 180), ("BLS-01", "Service sealing station and drives", 90),
         ("BLS-02", "Service sealing station and drives", 90), ("BTL-01", "Replace filling nozzle seals", 90), ("AHU-01", "Change pre-filters, check belts and coils", 60), ("AHU-02", "Change pre-filters, check belts and coils", 60),
         ("PWS-01", "Sanitise the loop and check the resin bed", 90), ("ACP-01", "Change filters and check the dryer desiccant", 180), ("GEN-01", "Run under load for 30 minutes and check the battery", 30), ("COL-01", "Check door seals, alarm and evaporator", 90)]
POINTS = [  # code, name, area, grade, kind, unit, direction, alert low/high, action low/high, days, asset, usual value, spread
    ("EM-0001", "Humidity, granulation room 1", "Granulation", "D", "humidity", "%", "upper", None, 50, None, 55, 7, "AHU-01", 45, 3), ("EM-0002", "Temperature, granulation room 1", "Granulation", "D", "temperature", "C", "both", 19, 24, 18, 25, 7, "AHU-01", 22, 1),
    ("EM-0003", "Pressure, compression room 2 to corridor", "Compression", "D", "pressure", "Pa", "lower", 12, None, 10, None, 7, "AHU-02", 15, 1.2), ("EM-0004", "Settle plate, compression room 1", "Compression", "D", "viable", "CFU/plate", "upper", None, 50, None, 100, 14, "AHU-02", 18, 10),
    ("EM-0005", "Settle plate, liquids room", "Liquids", "D", "viable", "CFU/plate", "upper", None, 50, None, 100, 14, None, 20, 11), ("EM-0006", "Settle plate, packing hall", "Packing", "CNC", "viable", "CFU/plate", "upper", None, 100, None, 200, 28, None, 45, 18),
    ("EM-0007", "Purified water conductivity, return loop", "Water system", "utility", "conductivity", "uS/cm", "upper", None, 1.0, None, 1.3, 7, "PWS-01", 0.7, 0.1), ("EM-0008", "Purified water microbial count, liquids room", "Water system", "utility", "water_micro", "CFU/ml", "upper", None, 50, None, 100, 7, "PWS-01", 14, 9),
    ("EM-0009", "Purified water total organic carbon", "Water system", "utility", "toc", "ppb", "upper", None, 300, None, 500, 28, "PWS-01", 160, 35), ("EM-0010", "Compressed air dew point", "Compression", "utility", "air_quality", "C", "upper", None, -45, None, -40, 28, "ACP-01", -52, 2),
    ("EM-0011", "Cold room temperature", "Warehouse", "CNC", "temperature", "C", "both", 3, 7, 2, 8, 7, "COL-01", 5, 0.6), ("EM-0012", "Stability chamber humidity", "Laboratory", "CNC", "humidity", "%", "both", 71, 79, 70, 80, 7, "STB-01", 75, 1.2),
]
FORCED = {"Room humidity above limit during granulation": ("EM-0001", 64), "Pressure difference between corridor and room below limit": ("EM-0003", 8), "Purified water conductivity above alert limit": ("EM-0007", 1.1),
          "Cold room temperature above 8 C for 40 minutes": ("EM-0011", 9.4), "Compressed air dew point above limit": ("EM-0010", -28)}
STATIONS = [("PC-0001", "Main gate, outside", "rodent_bait", "external"), ("PC-0002", "Loading bay, outside", "rodent_bait", "external"), ("PC-0003", "Waste yard", "rodent_bait", "external"), ("PC-0004", "Raw materials store", "rodent_trap", "internal_non_gmp"),
            ("PC-0005", "Finished goods store", "rodent_trap", "internal_non_gmp"), ("PC-0006", "Packing hall entrance", "insect_light", "internal_gmp"), ("PC-0007", "Personnel entrance", "insect_light", "internal_gmp"), ("PC-0008", "Canteen", "glue_board", "internal_non_gmp")]

# ---- quality ---------------------------------------------------------------------------------------------------
AUDITS = [  # days from the start (negative: days ahead of today), kind, title, scope, department or supplier, lead, findings
    (25, "internal", "Internal audit of production", "Batch records, cleaning and gowning", "PROD", MANAGER, [("minor", "Cleaning procedure 5.2", "Two clean labels had no expiry time.", "agnes.ombati"), ("observation", "Good practice", "The gowning pictures at the entrance are faded.", "agnes.ombati")]),
    (60, "supplier", "Audit of the starch supplier", "Hygiene, traceability and pest control", "SUP-0004", SPECIALIST, [("minor", "Quality agreement 4.1", "Pest control maps were a year old.", SPECIALIST)]),
    (95, "internal", "Internal audit of the warehouse", "Receipt, storage and dispatch", "WHS", MANAGER, [("major", "Storage procedure 6.3", "Temperature mapping of the finished goods store had expired.", "charles.kirimi"), ("minor", "Storage procedure 7.1", "One pallet had no status label.", "charles.kirimi")]),
    (140, "inspection", "GMP inspection by the national medicines regulator", "Whole site, three-yearly inspection", None, "Two inspectors of the national regulator", [("major", "GMP chapter 5", "The dispensing record does not show the assay correction of the active substance.", "james.onyango"), ("minor", "GMP chapter 4", "A superseded procedure was found at a workstation.", MANAGER), ("minor", "GMP chapter 3", "Paint was peeling near the washing area.", "francis.githinji")]),
    (175, "internal", "Internal audit of the laboratory", "Data integrity, standards and OOS", "QC", MANAGER, [("minor", "Reference standards procedure 4.4", "One standard had no opening date.", "peter.kilonzo")]),
    (215, "supplier", "Audit of the carton and foil supplier", "Printing control and mix-up prevention", "SUP-0007", MANAGER, [("major", "Quality agreement 5.2", "Leaflets of different customers are bundled on the same table.", SPECIALIST)]),
    (250, "client", "Audit by Afya Bora Distributors", "Quality agreement and complaints", None, "Quality manager of Afya Bora Distributors", [("observation", "Quality agreement 9", "Complaint replies could name the investigation number.", SPECIALIST)]),
    (290, "internal", "Internal audit of engineering", "Maintenance, calibration and utilities", "ENG", SPECIALIST, [("major", "Maintenance procedure 5.1", "Two maintenance tasks were done after their due date without a deviation.", "francis.githinji"), ("minor", "Calibration procedure 6.2", "One certificate copy could not be read.", "francis.githinji")]),
    (345, "internal", "Internal audit of packing", "Line clearance and reconciliation", "PACK", SPECIALIST, [("minor", "Line clearance procedure 4.2", "The reject box was not counted at the end of the shift.", "rose.wanyama"), ("major", "Printed materials procedure 3.3", "Unused leaflets were returned to the store without a second count.", "rose.wanyama")]),
    (-25, "internal", "Internal audit of production", "Dispensing and granulation", "PROD", MANAGER, []), (-55, "supplier", "Audit of the paracetamol supplier", "Follow-up audit on site", "SUP-0001", MANAGER, []), (-85, "internal", "Internal audit of the warehouse", "Temperature mapping and returns", "WHS", SPECIALIST, []),
]
COMPLAINTS = [  # category, channel, level, description, finding, cause, conclusion, adverse event
    ("quality", "phone", "minor", "Two tablets in a blister were chipped at the edge.", "confirmed", "Edge damage from the blister feeder", "Within the defect limit; the feeder brushes were replaced.", False),
    ("packaging", "distributor", "minor", "Four cartons were crushed on arrival.", "not_confirmed", "Damage happened in transport", "Retained cartons are in good condition; the transporter was told.", False),
    ("efficacy", "visit", "major", "The patient says the tablets did not relieve the pain.", "not_confirmed", "No product cause was found", "The retained sample meets the specification.", False),
    ("packaging", "phone", "minor", "One pocket of a blister was empty.", "confirmed", "The camera missed an empty pocket", "Single event; the camera sensitivity was raised.", False),
    ("adverse_event", "email", "major", "A patient had a skin rash two days after starting the tablets.", "inconclusive", "Known side effect listed in the leaflet", "The report was passed to pharmacovigilance; no batch defect.", True),
    ("labelling", "distributor", "major", "The expiry date on some cartons is hard to read.", "confirmed", "The printer ribbon was at its end", "The affected cartons were replaced at no cost.", False),
    ("quality", "phone", "minor", "The suspension is thicker than usual.", "not_confirmed", "The bottle was kept in a refrigerator", "The retained sample has normal viscosity.", False),
    ("packaging", "visit", "minor", "The bottle cap is hard to open.", "confirmed", "Capping torque at the upper limit", "Torque was set back to the middle of the range.", False),
    ("suspected_falsified", "regulator", "critical", "A market sample has a carton colour that differs from the approved one.", "not_confirmed", "The carton faded in sunlight on a shop shelf", "Print code and tablets are genuine.", False),
    ("quality", "email", "minor", "Tablets have a slight smell when the pack is opened.", "not_confirmed", "Normal smell of the active substance", "The retained sample is the same.", False),
]
CHANGE_TASKS = ["Update the procedures and records concerned", "Train the people concerned and record it", "Confirm that the change works as intended"]
SYSTEMS = [("CS-0001", "Ardva Solutions production system", 4, 12), ("CS-0002", "Chromatography data system", 4, 3), ("CS-0003", "Building management system", 4, 12), ("CS-0004", "Weighing and dispensing terminals", 3, 6), ("CS-0005", "Stability chamber monitoring", 3, 6)]
VMP = [("Tablet press 2 after bearing replacement", "equipment", "TPR-02", "validated"), ("Purified water system, yearly review", "utility", "PWS-01", "validated"), ("Air handling of the granulation area", "utility", "AHU-01", "in_progress"),
       ("Dawamol tablets process validation", "process", None, "validated"), ("Glucodawa tablets process validation", "process", None, "validated"), ("Cleaning validation of the granulator", "cleaning", "RMG-01", "validated"),
       ("Cleaning validation of the liquids vessel", "cleaning", "LQM-01", "planned"), ("Temperature mapping of the finished goods store", "facility", None, "validated"), ("Chromatography data system", "computer_system", "CS-0002", "validated"), ("Leaflet code reader on the cartoning machine", "equipment", "CTN-01", "in_progress")]


def build(past: dict[str, Any], tz: ZoneInfo, now: dt.datetime, seed: int = 11) -> dict[str, list[dict]]:
    """The rows per record type. past holds what the company has: people, roles, departments, assets, suppliers, batches,
    deviations, changes and logbook library forms (see read_past)."""
    rnd = random.Random(seed)
    cut = now - dt.timedelta(hours=1)
    who, dept, asset = past["people"], past["departments"], past["assets"]
    batches = sorted(past["batches"], key=lambda b: b["started_at"])
    today = cut.astimezone(tz).date()
    start = batches[0]["started_at"].astimezone(tz).date().replace(day=1)
    out: dict[str, list[dict]] = defaultdict(list)
    new_id = lambda: str(uuid.UUID(int=rnd.getrandbits(128), version=4))  # noqa: E731
    local = lambda x: x.astimezone(tz).date()  # noqa: E731

    def workday(day: dt.date) -> dt.date:
        while day.weekday() > 4:
            day += dt.timedelta(days=1)
        return day

    def moment(day: dt.date, hour: int) -> dt.datetime:
        return dt.datetime.combine(workday(day), dt.time(hour, rnd.randrange(0, 60, 5)), tzinfo=tz).astimezone(dt.timezone.utc)

    later = lambda x, days, hour: moment(local(x) + dt.timedelta(days=days), hour)  # noqa: E731

    def add(kind: str, /, **row: Any) -> dict:
        row.setdefault("id", new_id())
        out[kind].append(row)
        return row

    # ---- materials, deliveries and use in batches -------------------------------------------------------
    old = moment(start - dt.timedelta(days=200), 10)
    material = {}
    for code, name, kind, unit, storage, months, _supplier, _size in MATERIALS:
        material[code] = add("materials", code=code, name=name, kind=kind, unit=unit, storage=storage, shelf_life_months=months, created_by=who[STORES])["id"]
    names = {}
    for b in batches:
        names[b["code"]] = b["product"]
    for code, name in sorted(names.items()):
        material[f"FG-{code}"] = add("materials", code=f"FG-{code}", name=name, kind="finished", unit="packs", storage="Below 30 C", shelf_life_months=36, created_by=who[STORES])["id"]
    stock: dict[str, float] = {}

    def move(lot: dict, kind: str, quantity: float, at: dt.datetime, by: str, **more: Any) -> dict:
        stock[lot["id"]] = round(stock.get(lot["id"], 0) + quantity, 3)
        return add("movements", lot_id=lot["id"], kind=kind, quantity=round(quantity, 3), at=at, by_id=who[by], **more)

    sampled: list[dict] = []  # lots and batches with a laboratory sample: numbers follow the dates
    uses = defaultdict(list)
    for b in batches:
        for code, quantity in RECIPES[b["code"]].items():
            uses[code].append((b["started_at"] - dt.timedelta(hours=20), quantity, b))
    supplier_of = {s["code"]: s["name"] for s in past["suppliers"]}
    for code, name, kind, unit, _storage, months, supplier, size in MATERIALS:
        open_lots: list[dict] = []

        def receive(at: dt.datetime, state: str = "released") -> dict:
            released = later(at, rnd.randint(9, 13), 15)
            lot = add("lots", material_id=material[code], supplier_name=supplier_of[supplier], supplier_lot=f"{supplier[-2:]}{at:%y%m}-{rnd.randint(100, 999)}", received_qty=size, received_at=at,
                      received_by=who[RAW], expiry_date=local(at) + dt.timedelta(days=int(months * 30.4) - rnd.randint(30, 120)), location=f"{'P' if kind == 'packaging' else 'R'}-{rnd.randint(1, 6):02d}-{rnd.randint(1, 20):02d}", status="quarantine")
            if state == "released":
                lot.update(status="released", release_basis="Tests comply with the specification; certificate of analysis checked", decided_by=who[RELEASE], decided_at=released)
            elif state == "rejected":
                lot.update(status="rejected", status_reason="Colour of the print differs from the approved proof", decided_by=who[RELEASE], decided_at=released, location="Reject cage")
            move(lot, "receipt", size, at, RAW, location=lot["location"], reference="Purchase order PO-" + str(rnd.randint(4100, 4999)))
            sampled.append({"kind": "lot", "row": lot, "code": code, "from": at, "until": released, "state": state})
            return lot

        for at, quantity, b in uses[code]:
            while sum(stock[x["id"]] for x in open_lots) < quantity:
                open_lots.append(receive(later(at, -rnd.randint(24, 34), 10)))
            need = quantity
            for lot in open_lots:
                take = min(need, stock[lot["id"]])
                if take > 0:
                    move(lot, "issue", -take, at, RAW, reference=b["number"])
                    need = round(need - take, 3)
            open_lots = [x for x in open_lots if stock[x["id"]] > 0]
        if code in ("RM-PCM", "RM-MCC", "PM-FOIL"):  # delivered this week, waiting for tests and release
            receive(moment(today - dt.timedelta(days=6), 9), "quarantine")
        if code == "PM-CTN":
            receive(moment(start + dt.timedelta(days=150), 9), "rejected")

    # ---- finished product and customer orders -----------------------------------------------------------
    finished = defaultdict(list)
    for b in batches:
        if b["status"] != "released":
            continue
        packs = int(b["yield_qty"] if b["code"] == "PCS-120" else b["yield_qty"] // 100)
        at = b["released_at"] + dt.timedelta(minutes=30)
        lot = add("lots", material_id=material[f"FG-{b['code']}"], supplier_name="Own production", supplier_lot=b["number"], received_qty=packs, received_at=at, received_by=who[FINISHED],
                  expiry_date=(local(b["started_at"]) + dt.timedelta(days=1095)).replace(day=1), location=f"F-{rnd.randint(1, 8):02d}-{rnd.randint(1, 30):02d}", status="released",
                  release_basis=f"Batch {b['number']} certified by the batch release pharmacist", decided_by=who[RELEASE], decided_at=min(at + dt.timedelta(minutes=20), cut))
        if at <= cut:
            move(lot, "receipt", packs, at, FINISHED, location=lot["location"], reference=b["number"])
            finished[b["code"]].append((at, lot, b))
        else:
            out["lots"].remove(lot)
    shipped_to = []
    day = local(min(x[0][0] for x in finished.values())) + dt.timedelta(days=4)
    while day <= today:
        if day.weekday() < 5:
            for code in rnd.sample(sorted(finished), rnd.choice((1, 1, 2, 3))):
                asked = moment(day, rnd.randint(8, 11))
                ready = [x for x in finished[code] if x[0] < asked and stock[x[1]["id"]] > 0]
                available = sum(stock[x[1]["id"]] for x in ready)
                quantity = int(min(rnd.choice((800, 1200, 2000, 3000, 4000)) * (3 if code == "PCS-120" else 1), available) // 100 * 100)
                if quantity < 300 or asked > cut:
                    continue
                gone = later(asked, rnd.choice(((1, 2), (1, 2), (1, 2), (0, 1), (0,))[day.weekday()]) if rnd.random() < 0.93 else rnd.randint(5, 7), 14)  # within three days, mostly
                customer = rnd.choice(CUSTOMERS)
                order = add("dispatches", customer=customer, order_ref=f"LPO {rnd.randint(10000, 99999)}", material_id=material[f"FG-{code}"], quantity=quantity, status="open", created_by=who[DISPATCH], created_at=asked)
                if gone > cut:
                    continue
                order.update(status="shipped", shipped_by=who[DISPATCH], shipped_at=gone)
                for _at, lot, b in ready:
                    take = int(min(quantity, stock[lot["id"]]))
                    if take <= 0:
                        continue
                    mv = move(lot, "dispatch", -take, gone, DISPATCH, reference=("dispatch", order["id"], customer))
                    add("dispatch_lines", dispatch_id=order["id"], lot_id=lot["id"], quantity=take, movement_id=mv["id"])
                    shipped_to.append((gone, customer, b, take))
                    quantity -= take
        day += dt.timedelta(days=1)

    # ---- stock counts each quarter: the balance at the time of the count --------------------------------
    trail = defaultdict(list)
    for m in out["movements"]:
        trail[m["lot_id"]].append(m)
    for q in range(1, 5):
        at = moment(start + dt.timedelta(days=q * 88), 16)
        for lot in rnd.sample([x for x in out["lots"] if x["status"] == "released"], len(out["lots"])// 3)[:30]:
            balance = round(sum(m["quantity"] for m in trail[lot["id"]] if m["at"] <= at), 3)
            if balance <= 0 or at > cut:
                continue
            row = add("counts", lot_id=lot["id"], system_qty=balance, counted_qty=balance, counted_by=who[DISPATCH], counted_at=at, status="matched")
            if rnd.random() < 0.08 and stock[lot["id"]] > 30:
                gap = 0.4 if lot["material_id"] in [material[m[0]] for m in MATERIALS if m[3] == "kg"] else 10
                row.update(counted_qty=round(balance - gap, 3), status="adjusted", reason="Difference explained by handling loss", approved_by=who[STORES], approved_at=at + dt.timedelta(hours=20))
                move(lot, "adjustment", -gap, at + dt.timedelta(hours=20), STORES, reason="Stock count difference approved")
    waiting = next(x for x in reversed(out["lots"]) if x["status"] == "released" and stock[x["id"]] > 100)
    add("counts", lot_id=waiting["id"], system_qty=stock[waiting["id"]], counted_qty=stock[waiting["id"]] - 12, counted_by=who[DISPATCH], counted_at=cut - dt.timedelta(minutes=30), status="open")

    # ---- methods, specifications, samples, results -------------------------------------------------------
    for code, title, technique, basis, reference in METHODS:
        add("methods", code=code, version=1, title=title, technique=technique, basis=basis, reference=reference, validated_on=None if basis == "compendial" else local(old), review_due=today + dt.timedelta(days=rnd.randint(60, 700)),
            status="approved", author_id=who[MICRO_HEAD], approved_by=who[RELEASE], approved_at=old)
    spec = {}
    for code, name in sorted(names.items()):
        spec[code] = add("specs", code=f"SPEC-{code}", version=1, subject=name, tests=product_tests(code), status="approved", author_id=who[QC_HEAD], approved_by=who[RELEASE], approved_at=old)
    for code, name, kind, *_ in MATERIALS:
        spec[code] = add("specs", code=f"SPEC-{code}", version=1, subject=name, tests=material_tests(kind), status="approved", author_id=who[QC_HEAD], approved_by=who[RELEASE], approved_at=old)

    def result_value(test: dict, code: str, shift: float = 0) -> dict:
        if "expected" in test:
            return {"value": None, "text_value": test["expected"]}
        low, high = test.get("min"), test.get("max")
        name = test["name"]
        v = {"Assay": 99.6 + rnd.uniform(-0.8, 0.8) - shift, "Dissolution": 92 + rnd.uniform(-4, 5) - shift, "pH": 5.5 + rnd.uniform(-0.2, 0.2), "Water content": 2.4 + rnd.uniform(-0.6, 0.8) + shift / 4}.get(name)
        if v is None:
            assert high is not None, (code, name)
            v = high * rnd.uniform(0.02, 0.12) if name == "Microbial count" else high * rnd.uniform(0.3, 0.75)
        v = round(v) if name == "Microbial count" else round(v, 2)
        assert (low is None or v >= low) and (high is None or v <= high), (code, name, v)
        return {"value": v, "text_value": None}

    def sample(kind: str, ref: Any, code: str, at: dt.datetime, until: dt.datetime, state: str = "approved", fail: dict | None = None, shift: float = 0) -> dict:
        """One sample with its results. state: approved, rejected, review or testing; fail: an OOS to include."""
        analyst = rnd.choice(CHEMISTS)
        until = min(until, at + dt.timedelta(days=rnd.uniform(5, 8) if rnd.random() < 0.94 else 10.5))  # the review target is seven days
        s = add("samples", spec_id=spec[code]["id"], source_kind=kind, source_ref=ref, sampled_by=who[analyst], sampled_at=at, status=state)
        span = (min(until, cut) - at) * 0.7
        tests = spec[code]["tests"]
        done = tests if state != "testing" else tests[:2]
        for i, test in enumerate(done):
            by = MICRO if test["name"] == "Microbial count" else analyst
            when = at + span * ((i + 1) / (len(tests) + 1))
            if fail and test["name"] == fail["test"]:
                bad = add("results", sample_id=s["id"], test_key=test["key"], value=fail["value"], within_spec=False, entered_by=who[by], entered_at=when, status="valid")
                oos = add("oos", sample_id=s["id"], result_id=bad["id"], status=fail["status"], opened_at=when, **fail.get("fields", {}))
                if fail["status"] == "closed":
                    oos["approved_at"] = when + span * 0.15
                if fail.get("repeat"):
                    bad.update(status="invalidated", invalidated_reason=fail["fields"]["conclusion"])
                    add("results", sample_id=s["id"], test_key=test["key"], **result_value(test, code), within_spec=True, entered_by=who[by], entered_at=when + span * 0.18, status="valid")
                continue
            add("results", sample_id=s["id"], test_key=test["key"], **result_value(test, code, shift), within_spec=True, entered_by=who[by], entered_at=when, status="valid")
        if state != "testing":
            s["submitted_by"] = who[analyst]
        if state in ("approved", "rejected"):
            s.update(reviewed_by=who[QC_HEAD], reviewed_at=at + span * 1.2, review_note=None if state == "approved" else "A confirmed result is out of specification")
        return s

    def lab_error(value: float, cause: str, test: str = "Assay") -> dict:
        others = [c for c in CHEMISTS]
        return {"test": test, "value": value, "status": "closed", "repeat": True, "fields": {"investigator_id": who[others[1]], "phase1": f"Solutions, calculations and instrument checked. {cause}.", "assignable_cause": True,
                "outcome": "invalidated", "conclusion": f"{cause}; the test was repeated from a new preparation", "approved_by": who[RELEASE]}}

    causes = iter([(93.8, "Sample solution diluted in the wrong flask"), (106.1, "Standard weight entered wrongly"), (94.2, "Air bubble in the detector cell"), (71.0, "Vessel paddle was not at the right height")])
    released = [b for b in batches if b["status"] == "released" and b["code"] != "PCS-120"]
    errors = {b["number"]: c for b, c in zip([released[int(len(released) * f)] for f in (0.15, 0.4, 0.62, 0.85)], causes)}
    open_states = iter(["approved", "review", "testing", None])
    assay_failures = {n: d["number"] for d in past["deviations"] if d["title"].startswith("Assay out of specification") for n in d["batches"]}
    for b in batches:
        at = b["completed_at"] + dt.timedelta(minutes=40)
        if b["number"] in assay_failures:
            end = b["completed_at"] + dt.timedelta(days=3)
            sample("batch", b["number"], b["code"], at, end, "rejected", {"test": "Assay", "value": 93.2, "status": "closed", "fields": {"investigator_id": who["grace.owino"], "phase1": "No laboratory cause was found", "assignable_cause": False,
                   "phase2": "Retest by a second analyst gave the same result. The ibuprofen lot had a high water content.", "outcome": "confirmed", "conclusion": "The batch does not meet its assay limit", "deviation_ref": assay_failures[b["number"]], "approved_by": who[RELEASE]}})
        elif b["status"] in ("released", "rejected"):
            error = errors.get(b["number"])
            sample("batch", b["number"], b["code"], at, min(b["released_at"], at + dt.timedelta(days=9)), fail=lab_error(*error, "Dissolution" if error[0] < 80 else "Assay") if error else None)
        elif b["status"] == "completed":
            state = next(open_states, None)
            if state and at < cut:
                sample("batch", b["number"], b["code"], at, cut, state)
    for x in sampled:
        at = later(x["from"], 1, 11)
        if x["state"] == "quarantine":
            if at < cut:
                fail = {"test": "Loss on drying", "value": 0.71, "status": "phase1"} if x["code"] == "RM-PCM" else None
                s = sample("lot", x["row"], x["code"], at, cut, "review" if fail else "testing", fail)
                if fail:
                    s.update(status="testing", submitted_by=None)
        elif x["state"] == "rejected":
            fail = {"test": "Defects found", "value": 3.4, "status": "closed", "fields": {"investigator_id": who["grace.owino"], "phase1": "Count repeated by a second analyst with the same result", "assignable_cause": False, "phase2": "The printer changed the ink without notice",
                    "outcome": "confirmed", "conclusion": "The delivery is rejected and returned", "deviation_ref": None, "approved_by": who[RELEASE]}}
            sample("lot", x["row"], x["code"], at, x["until"], "rejected", fail)
        else:
            sample("lot", x["row"], x["code"], at, x["until"])

    # ---- stability: the first batch of each product ------------------------------------------------------
    for code in sorted(names):
        first = next(b for b in batches if b["code"] == code and b["status"] == "released")
        begun = workday(local(first["released_at"]) + dt.timedelta(days=5))
        study = add("studies", product=names[code], batch_ref=first["number"], spec_id=spec[code]["id"], study_type="long_term", condition="30C_75RH", start_date=begun, timepoints=[0, 3, 6, 9, 12, 18, 24, 36], oot_limits={}, status="active",
                    author_id=who["grace.owino"], approved_by=who[RELEASE], approved_at=moment(begun - dt.timedelta(days=2), 14) if begun.weekday() > 1 else moment(begun - dt.timedelta(days=4), 14))
        for month in study["timepoints"]:
            due = _add_months(begun, month)  # as the database works it out
            pull = add("pulls", study_id=study["id"], month=month, due_date=due)
            at = moment(due, 10)
            if at + dt.timedelta(days=9) < cut:
                s = sample("stability", (study, month), code, at, at + dt.timedelta(days=9), shift=month * 0.09)
                s["sampled_by"] = who["collins.wekesa"]
                pull.update(sample_id=s["id"], pulled_by=who["collins.wekesa"], pulled_at=at)

    # ---- documents ---------------------------------------------------------------------------------------
    doc, effective, doc_number = {}, {}, {}
    count: dict[str, int] = defaultdict(int)
    for i, (key, kind, title, d, author, purpose, steps, changed) in enumerate(DOCS):
        count[kind] += 1
        group, prefix = DOCUMENT_TYPES[kind]
        number = f"{prefix}-{count[kind]:04d}"
        first = moment(start - dt.timedelta(days=260 - i * 7), 10)
        second = moment(start + dt.timedelta(days=70 + i * 9), 10)
        active = second if changed else first
        def text(body: list[str]) -> str:
            lines = "\n".join(f"{n}. {s}" for n, s in enumerate(body, start=1))
            return f"1 PURPOSE\n{purpose}\n\n2 SCOPE\nEveryone who does this work at the Nairobi plant.\n\n3 RESPONSIBILITY\nThe department head makes sure the procedure is followed. Quality assurance checks it.\n\n4 PROCEDURE\n{lines}\n\n5 RECORDS\nKeep records for at least five years.\n"
        row = add("documents", number=number, title=title, group_code=group, doc_type=kind, department_id=dept[d], review_period_months=24, review_due=local(active) + dt.timedelta(days=730), status="effective",
                  created_by=who[author], created_at=first - dt.timedelta(days=30))
        if key == "WIB":  # one document past its review date
            row["review_due"] = today - dt.timedelta(days=16)
        doc[key], doc_number[key] = row["id"], number
        v1 = add("versions", document_id=row["id"], version_no=1, status="superseded" if changed else "effective", title=title, body=text(steps[:-1] if changed else steps), change_summary="First issue", author_id=who[author], effective_from=local(first), effective_at=first,
                 ended_at=second if changed else None, created_at=first - dt.timedelta(days=30))
        current = v1
        if changed:
            current = add("versions", document_id=row["id"], version_no=2, status="effective", title=title, body=text(steps), change_summary=f"Added: {steps[-1]}", author_id=who[author], effective_from=local(second), effective_at=second, created_at=second - dt.timedelta(days=25))
        effective[key] = (current["id"], active)
        if key in ("PCK", "LAB", "SHP"):  # new versions on their way
            state = {"PCK": "in_review", "LAB": "in_approval", "SHP": "draft"}[key]
            add("versions", document_id=row["id"], version_no=current["version_no"] + 1, status=state, title=title, body=text([*steps, "Record the check in the electronic logbook."]), change_summary="Electronic logbook replaces the paper form", author_id=who[author], created_at=moment(today - dt.timedelta(days=9), 11))
        if kind in ("sop", "work_instruction"):
            add("copies", version_id=current["id"], copy_no=1, holder=f"{past['department_names'][d]}, notice board", location="Workstation", issued_by=who["samuel.njenga"], issued_at=active + dt.timedelta(hours=3), status="issued")
            if changed:
                add("copies", version_id=v1["id"], copy_no=1, holder=f"{past['department_names'][d]}, notice board", location="Workstation", issued_by=who["samuel.njenga"], issued_at=first + dt.timedelta(hours=3), status="retrieved",
                    retrieved_by=who["samuel.njenga"], retrieved_at=second + dt.timedelta(hours=3))

    # ---- training ----------------------------------------------------------------------------------------
    given: set[tuple[str, str]] = set()
    for code, title, roles, documents, effect in CURRICULA:
        cur = add("curricula", code=code, name=title, description=f"Reading for: {title.lower()}", due_days=14, effectiveness_days=effect)
        for r in roles:
            add("curriculum_roles", curriculum_id=cur["id"], role_id=past["role_ids"][r])
        people = sorted(u for u, have in past["roles"].items() if have & set(roles))
        for key in documents:
            add("curriculum_documents", curriculum_id=cur["id"], document_id=doc[key])
            version, since = effective[key]
            assigned = max(since, moment(start + dt.timedelta(days=3), 8))
            for u in people:
                if (u, version) in given:
                    continue
                given.add((u, version))
                finished_at = later(assigned, rnd.randint(1, 13) if rnd.random() < 0.94 else rnd.randint(16, 30), rnd.randint(9, 16))
                row = add("assignments", user_id=who[u], document_id=doc[key], version_id=version, curriculum_id=cur["id"], source="curriculum", due_date=local(assigned) + dt.timedelta(days=14), status="assigned", assigned_at=assigned)
                if u != "anthony.maina" and rnd.random() > 0.015 and finished_at <= cut:
                    row.update(status="completed", completed_at=finished_at)
                    if effect and rnd.random() < 0.5:
                        due = local(finished_at) + dt.timedelta(days=effect)
                        checker = {"QC-LAB": "grace.owino"}.get(code, "agnes.ombati")
                        checker = "patrick.cheruiyot" if u == checker else checker
                        check = add("effect_checks", assignment_id=row["id"], user_id=who[u], due_date=due, status="pending")
                        when = moment(due - dt.timedelta(days=4), 11)
                        if when <= cut:
                            check.update(status="effective", checked_by=who[checker], checked_at=when, observation="Watched at work; follows the procedure without help")
    # two people with a refresher that is due soon
    for u in ("stephen.kimani", "joyce.mogaka"):
        key = "DSP" if u == "stephen.kimani" else "GWN"
        add("assignments", user_id=who[u], document_id=doc[key], version_id=effective[key][0], source="manual", due_date=today + dt.timedelta(days=9), status="assigned", assigned_at=moment(today - dt.timedelta(days=5), 9))
    for code, title, months, sop in (("GOWNING", "Gowning for grade D areas", 12, "GWN"), ("DISPENSING", "Independent dispensing", 24, "DSP"), ("LINE-CLEAR", "Line clearance check", 24, "LCL"), ("SAMPLING", "Sampling of raw materials", 24, "SMP"), ("FORKLIFT", "Forklift driving", 36, None)):
        add("qualification_types", code=code, name=title, description="Practical assessment by a qualified assessor", valid_months=months, document_id=doc[sop] if sop else None)
    guests = [("Grace Muthoni", "Vipimo Calibration Services", "Calibration of instruments", "titus.kirui", "gmp"), ("Ahmed Salim", "Afya Bora Distributors", "Commercial meeting", "joseph.bett", "office"), ("John Mbugua", "Paktron service partner", "Service of blister line", "francis.githinji", "gmp"),
              ("Sarah Atieno", "Kifurushi Cartons and Foils Ltd", "Printed material samples", "winnie.mutiso", "non_gmp"), ("Paul Kiptoo", "County fire office", "Fire safety check", "francis.githinji", "non_gmp"), ("Leah Wanza", "Zuriveda Actives Pvt Ltd", "Supplier visit", "faith.musyoka", "office")]
    day = start + dt.timedelta(days=4)
    while day <= today:
        name, firm, purpose, host, areas = rnd.choice(guests)
        came = moment(day, rnd.randint(8, 13))
        if came + dt.timedelta(hours=4) <= cut:
            add("visits", visitor_name=name, organisation=firm, purpose=purpose, host_id=who[host], areas=areas, badge_no=f"V-{rnd.randint(1, 30):02d}", health_answers={k: False for k in HEALTH_QUESTIONS}, health_ok=True, briefing_given=areas != "office",
                arrived_at=came, signed_in_by=who["diana.okello"], departed_at=came + dt.timedelta(minutes=rnd.randrange(45, 235, 5)), signed_out_by=who["diana.okello"])
        day += dt.timedelta(days=rnd.randint(4, 8))

    # ---- maintenance, qualification, cleaning ------------------------------------------------------------
    n = 0
    preventive = []
    for number, task, days in PLANS:
        plan = add("pm_plans", asset_id=asset[number]["id"], task=task, interval_days=days, created_by=who[PLANNER])
        due = start + dt.timedelta(days=rnd.randint(2, min(days, 45)))
        late = rnd.randrange(3, 9) if number in ("BLS-01", "GEN-01") else 0
        while moment(due + dt.timedelta(days=late), 14) <= cut:
            asked = moment(due - dt.timedelta(days=5), 8)
            began = moment(due + dt.timedelta(days=late), 8)
            late = 0
            preventive.append((asked, began, number, plan["id"], task))
            due = local(began) + dt.timedelta(days=days)
        plan["next_due"] = due
        if number == "FBD-01":  # one plan is overdue today
            plan["next_due"] = today - dt.timedelta(days=4)
    for asked, began, number, plan_id, task in sorted(preventive):
        n += 1
        tech = UTILITIES if asset[number]["kind"] == "utility" or number == "COL-01" else "robert.muasya"
        ended = began + dt.timedelta(minutes=rnd.randrange(60, 300, 15))
        add("work_orders", number=f"PM-{asked.year}-{n:05d}", asset_id=asset[number]["id"], kind="preventive", pm_plan_id=plan_id, description=task, priority="normal", requested_by=who[PLANNER], requested_at=asked, status="verified", assigned_to=who[tech],
            started_at=began, performed_by=who[tech], completed_at=ended, work_done="Plan completed; no abnormal wear", gmp_impact=False, verified_by=who[ENG_MANAGER], verified_at=ended + dt.timedelta(minutes=50), verify_note="Checked and returned to use")
    for i, (number, a) in enumerate(sorted(asset.items())):
        if not a["gmp_critical"]:
            continue
        base = start - dt.timedelta(days=700 - i * 11)
        for j, stage in enumerate(("iq", "oq", "pq", "requalification")):
            on = workday(base + dt.timedelta(days=14 * j) if stage != "requalification" else start + dt.timedelta(days=20 + i * 12))
            if on >= today - dt.timedelta(days=5):
                continue
            until = None if stage in ("iq", "oq") else on + dt.timedelta(days=730)
            if stage == "pq":
                until = start + dt.timedelta(days=60 + i * 12)
            if number == "DIS-01" and stage == "requalification":  # overdue
                continue
            add("qualifications", asset_id=a["id"], stage=stage, protocol_ref=f"{stage.upper()[:3]}P-{number}", report_ref=f"{stage.upper()[:3]}R-{number}", executed_on=on, outcome="pass", valid_until=until, summary="All acceptance criteria were met. The equipment is suitable for use.",
                status="approved", author_id=who[VAL_ENGINEER], approved_by=who[VALIDATION], approved_at=moment(on + dt.timedelta(days=4), 15))
    previous: dict[str, str] = {}
    for b in batches:
        solid = b["code"] != "PCS-120"
        for number, by in ((("RMG-01", "caroline.odero"), ("TPR-01", "janet.nyaboke")) if solid else (("LQM-01", "alex.nzioka"),)):
            at = b["completed_at"] - dt.timedelta(hours=30 if number == "RMG-01" else 4)
            checked = at + dt.timedelta(hours=1)
            change = previous.get(number) != b["code"]
            previous[number] = b["code"]
            add("cleanings", asset_id=asset[number]["id"], cleaning_type="change_over" if change else "routine", previous_product=b["product"], sop_ref=doc_number["CLN"], agent="Alkaline detergent 1%" if change else "Purified water", hold_hours=168, done_by=who[by], done_at=at,
                status="checked", checked_by=who[ENG_MANAGER], checked_at=checked, check_note="Visually clean and dry", clean_until=checked + dt.timedelta(hours=168))

    # ---- monitoring --------------------------------------------------------------------------------------
    forced = defaultdict(list)
    for d in past["deviations"]:
        if d["title"] in FORCED:
            forced[FORCED[d["title"]][0]].append((d["occurred_at"], FORCED[d["title"]][1], d))
    for code, title, area, grade, kind, unit, direction, alert_low, alert_high, action_low, action_high, days, asset_no, usual, spread in POINTS:
        p = add("points", code=code, name=title, area=area, grade=grade, kind=kind, unit=unit, direction=direction, alert_low=alert_low, alert_high=alert_high, action_low=action_low, action_high=action_high, frequency_days=days,
                asset_id=asset[asset_no]["id"] if asset_no else None, created_by=who[MICRO_HEAD])
        by = MICRO if kind in ("viable", "water_micro") else UTILITIES
        series = []
        day = start + dt.timedelta(days=rnd.randint(1, days))
        while moment(day, 9) <= cut:
            value = max(rnd.gauss(usual, spread), 0) if usual > 0 else rnd.gauss(usual, spread)
            if kind == "humidity" and code == "EM-0001" and day.month in (3, 4):
                value = min(value + 4, 54.5)  # the long rains
            value = round(value) if kind in ("viable", "water_micro", "toc") else round(value, 2 if kind == "conductivity" else 1)
            if action_high is not None:
                value = min(value, action_high)
            if action_low is not None:
                value = max(value, action_low)
            series.append((moment(day, 9), value, None))
            day += dt.timedelta(days=days)
        series += [x for x in forced[code] if x[0] <= cut]
        for at, value, event in sorted(series, key=lambda x: x[0]):
            level = "action" if (action_high is not None and value > action_high) or (action_low is not None and value < action_low) else "alert" if (alert_high is not None and value > alert_high) or (alert_low is not None and value < alert_low) else "within"
            row = add("readings", point_id=p["id"], sampled_at=at, value=value, level=level, entered_by=who[by], entered_at=at + dt.timedelta(minutes=10), excursion="none")
            if level != "within":
                assessed, closed = later(at, 3, 11), later(at, 8, 15)
                row["excursion"] = "open"
                if assessed <= cut:
                    row.update(excursion="assessed", assessed_by=who[MICRO_HEAD], assessed_at=assessed, assessment="Handled in the deviation" if event else "Single alert; the next readings were normal. No action needed", deviation_ref=event["number"] if event else None)
                    if closed <= cut and (not event or event["status"] == "closed"):
                        row.update(excursion="closed", closed_by=who[VALIDATION], closed_at=closed)
    for code, place, kind, zone in STATIONS:
        s = add("stations", code=code, location=place, kind=kind, zone=zone, created_by=who[MICRO_HEAD])
        day = start + dt.timedelta(days=6)
        while moment(day, 14) <= cut:
            level = rnd.choices(("none", "low", "high"), (85, 13, 2) if zone == "external" else (94, 6, 0))[0]
            add("pest_checks", station_id=s["id"], checked_at=moment(day, 14), activity=level, count={"none": 0, "low": rnd.randint(1, 3), "high": rnd.randint(6, 12)}[level], action="Contractor called and bait renewed" if level == "high" else None, checked_by=who[UTILITIES])
            day += dt.timedelta(days=30)
    day = start + dt.timedelta(days=9)
    kinds = [("pharmaceutical", "Rejected tablets and dust collector waste", "kg", (40, 160)), ("hazardous_chemical", "Spent HPLC solvents", "l", (20, 60)), ("biological", "Used culture plates after autoclaving", "kg", (4, 12)), ("recyclable", "Clean cardboard and drums", "kg", (150, 420))]
    while moment(day, 10) <= cut:
        category, text_, unit, span = rnd.choice(kinds)
        at = moment(day, 10)
        row = add("waste", category=category, description=text_, quantity=rnd.randint(*span), unit=unit, location="Waste yard", status="stored", recorded_by=who[PLANNER], recorded_at=at)
        gone, certified = later(at, rnd.randint(4, 10), 12), later(at, rnd.randint(16, 26), 12)
        if gone <= cut:
            row.update(status="handed_over", contractor="Mazingira Safi Waste Services", consignment_note=f"CN-{rnd.randint(2000, 9999)}", handed_over_at=gone, handed_over_by=who[PLANNER])
            if certified <= cut:
                row.update(status="closed", certificate_ref=f"CD-{rnd.randint(2000, 9999)}", closed_by=who[PLANNER], closed_at=certified)
        day += dt.timedelta(days=rnd.randint(12, 18))

    # ---- logbooks ----------------------------------------------------------------------------------------
    recent = [b for b in batches if b["status"] != "rejected"][-28:]
    raw_lots = sorted((x for x in out["lots"] if x["supplier_name"] != "Own production"), key=lambda x: x["received_at"])
    material_name = {v: k for k, v in material.items()}
    full_name = {m["code"]: m["name"] for m in out["materials"]}
    for library, title, d, place, header, source in LOGBOOKS:
        form = past["forms"][library]
        code = f"LBT-{library.replace('.', '-')}"
        template = add("templates", code=code, version_no=1, name=form["name"], purpose="Standard form from the logbook library", columns=form["columns"], header=form["header"], library_id=library, status="effective", created_by=who["samuel.njenga"], created_at=old)
        book = add("logbooks", title=title, template_id=template["id"], department_id=dept[d], location=place, status="open", opened_at=moment(start, 8), header_values=header, opened_by=who[{"PROD": "agnes.ombati", "PACK": "rose.wanyama", "WHS": RAW, "QC": "grace.owino"}[d]])
        lines: list[tuple[dt.datetime, str, str, dict]] = []
        if source == "use":
            lines = [(b["completed_at"] - dt.timedelta(hours=5), "janet.nyaboke", "patrick.cheruiyot", {"product_name": b["product"], "batch_no": b["number"], "stage_or_operation": "Compression", "start_time": "07:30", "end_time": "15:45", "cleaning_status_verified_befor": True}) for b in recent if b["code"] != "PCS-120"]
        elif source == "clean":
            lines = [(b["completed_at"] - dt.timedelta(hours=3), "eunice.ndungu", "patrick.cheruiyot", {"previous_product": b["product"], "previous_batch_no": b["number"], "type_of_cleaning": "Product changeover", "cleaning_start": "09:00", "cleaning_end": "11:20", "cleaning_agent": "Alkaline detergent 1%",
                      "clean_label_affixed": True, "clean_status_valid_until": (local(b["completed_at"]) + dt.timedelta(days=7)).isoformat()}) for b in recent if b["code"] in ("MET-500", "IBU-400")]
        elif source == "room":
            lines = [(b["completed_at"], "beatrice.langat", "george.adongo", {"product": b["product"], "batch_no": b["number"], "activity": "Packing", "time_in": "07:15", "time_out": "16:00"}) for b in recent]
        elif source == "climate":
            days_ = [today - dt.timedelta(days=i) for i in range(60, 0, -1) if (today - dt.timedelta(days=i)).weekday() < 5]
            lines = [(moment(x, 9), RAW, STORES, {"time": "09:00", "temperature": round(rnd.uniform(21, 24), 1), "relative_humidity": round(rnd.uniform(46, 57)), "within_limits": True}) for x in days_]
        elif source == "hplc":
            lines = [(b["completed_at"] + dt.timedelta(hours=20), "kevin.sang", "lydia.nyakundi", {"product_or_sample_name": b["product"], "batch_or_ar_no": b["number"], "test": "Assay", "column_id": "COL-C18-014", "start_time": "10:00", "end_time": "14:30", "instrument_condition_after_use": "Good"}) for b in recent]
        else:
            lines = [(x["received_at"] + dt.timedelta(minutes=20), RAW, STORES, {"grn_no": ("lot", x), "supplier": x["supplier_name"], "material_name": full_name[material_name[x["material_id"]]], "material_code": material_name[x["material_id"]], "supplier_batch_no": x["supplier_lot"],
                      "quantity": x["received_qty"], "condition_on_receipt": "Intact", "status": "Quarantine"}) for x in raw_lots]
        seq = 0
        for at, by, checker, values in sorted(lines, key=lambda x: x[0]):
            if at > cut:
                continue
            seq += 1
            row = add("entries", logbook_id=book["id"], seq_no=seq, values={"date": local(at).isoformat(), **values}, entered_by=who[by], entered_at=at, needs_verification=True, status="awaiting_verification")
            row["_columns"] = form["columns"]
            verified = later(at, 1, 10)
            if verified <= cut - dt.timedelta(days=2):
                row.update(status="verified", verified_by=who[checker], verified_at=verified)

    # ---- change actions, complaints, returns, a mock recall ----------------------------------------------
    for c in past["changes"]:
        if c["status"] in ("proposed", "approval", "rejected"):
            continue
        for i, task in enumerate(CHANGE_TASKS, start=1):
            due = local(c["approved_at"]) + dt.timedelta(days=20 * i)
            finished_at = later(c["approved_at"], 7 * i, 13)
            done = finished_at <= cut and (c["status"] in ("review", "closed") or i == 1)
            add("change_actions", change_id=c["id"], seq=i, description=task, owner_id=c["proposed_by"], due_date=due, status="done" if done else "open", note="Done and checked" if done else None, done_at=finished_at if done else None)
    sold = [x for x in shipped_to if x[0] < cut - dt.timedelta(days=4)]
    picks = [sold[int(len(sold) * (i + 0.5) / 24)] for i in range(24)]
    for i, (gone, customer, b, quantity) in enumerate(picks):
        category, channel, level, words, finding, cause, conclusion, adverse = COMPLAINTS[i % len(COMPLAINTS)]
        if "suspension" in words or "bottle" in words:
            b = next((x[2] for x in reversed(sold) if x[2]["code"] == "PCS-120" and x[0] <= gone), None)
            if b is None:
                continue
        elif b["code"] == "PCS-120":
            b = next(x[2] for x in sold if x[2]["code"] != "PCS-120")
        got = min(max(later(gone, rnd.randint(8, 40), rnd.randint(9, 15)), later(b["released_at"], 6, 10)), later(cut, -rnd.randint(1, 4) - 3, 10)) if i > 20 else max(later(gone, rnd.randint(8, 40), 11), later(b["released_at"], 6, 10))
        if got > cut:
            continue
        triaged, closed = later(got, 1, 10), later(got, rnd.randint(12, 27), 15)
        row = add("complaints", received_at=got, channel=channel, complainant=customer, product=b["product"], batch=b["number"], description=words, category=category, adverse_event=adverse, recorded_by=who[SPECIALIST], recorded_at=got + dt.timedelta(minutes=20), status="received")
        row["_quantity"], row["_code"] = quantity, b["code"]
        if triaged <= cut:
            row.update(status="investigation", classification=level, investigator_id=who[MANAGER], due_date=local(got) + dt.timedelta(days=30), triaged_by=who[SPECIALIST], pv_reference=f"PV-{got.year}-{40 + i}" if adverse else None)
        if closed <= cut:
            row.update(status="closed", batch_record_reviewed=True, retained_sample_tested=level != "minor", finding=finding, root_cause=cause, conclusion=conclusion, response=f"We thank you for your report. {conclusion}", responded_on=local(closed), closed_by=who[QA], closed_at=closed)
    for i, c in enumerate([c for c in out["complaints"] if c["category"] in ("packaging", "labelling") and c["status"] == "closed"][:8]):
        at = later(c["received_at"], 4, 14)
        decided, completed = later(at, 6, 11), later(at, 14, 11)
        row = add("returns", customer=c["complainant"], product=c["product"], batch=c["batch"], quantity=rnd.randint(4, 60), unit="packs", reason="Damaged or badly printed packs sent back", complaint_id=c["id"], packaging_intact=False, storage_assured=False, received_at=at, recorded_by=who[SPECIALIST], status="quarantine")
        if decided <= cut:
            row.update(status="decided", disposition="destroy", justification="The packaging is damaged and storage is not assured", decided_by=who[MANAGER], decided_at=decided)
            if completed <= cut:
                row.update(status="completed", completed_note="Destroyed by the waste contractor", completed_by=who[MANAGER], completed_at=completed)
    middle = next(b for b in batches[len(batches) // 2:] if b["status"] == "released" and len({x[1] for x in shipped_to if x[2] is b}) >= 2)
    supplied: dict[str, int] = defaultdict(int)
    for _at, customer, b, quantity in shipped_to:
        if b is middle:
            supplied[customer] += quantity
    proposed = later(max(x[0] for x in shipped_to if x[2] is middle), 10, 9)
    recall = add("recalls", product=middle["product"], batches=[middle["number"]], reason="Yearly test of the recall procedure with a real batch", recall_class="II", recall_level="wholesale", is_mock=True, proposed_by=who[SPECIALIST], proposed_at=proposed, status="closed", decided_by=who[QA],
                 decided_at=proposed + dt.timedelta(hours=1), decision_note="Mock recall started to test the contact list", quantity_distributed=sum(supplied.values()), quantity_recovered=0, effectiveness="Every customer was reached within four hours; two contacts were out of date", closed_by=who[QA], closed_at=later(proposed, 4, 15))
    for customer, quantity in supplied.items():
        add("recall_contacts", recall_id=recall["id"], customer=customer, batch=middle["number"], quantity_supplied=quantity, notified_at=proposed + dt.timedelta(hours=rnd.randint(2, 4)), quantity_returned=0, note="Mock recall: stock confirmed, nothing returned")

    # ---- audits, findings and their CAPAs ----------------------------------------------------------------
    capa_number = past["next_capa"]
    for days, kind, title, scope, target, lead, findings in AUDITS:
        on = workday(start + dt.timedelta(days=days) if days > 0 else today - dt.timedelta(days=days))
        internal = kind in ("internal", "supplier")
        row = add("audits", kind=kind, title=title, scope=scope, department_id=dept[target] if kind == "internal" else None, supplier_id=next(s["id"] for s in past["suppliers"] if s["code"] == target) if kind == "supplier" else None, auditor=past["full_names"][lead] if internal else lead,
                  lead_auditor_id=who[lead] if internal else None, planned_on=on, status="planned", created_by=who[MANAGER])
        if days < 0 or on > today:
            continue
        last_day = workday(on + dt.timedelta(days=1 if kind != "inspection" else 3))
        rows = []
        for seq, (level, requirement, words, owner) in enumerate(findings, start=1):
            due = last_day + dt.timedelta(days=45)
            answered, closed = moment(last_day + dt.timedelta(days=rnd.randint(8, 18)), 12), moment(last_day + dt.timedelta(days=rnd.randint(28, 42)), 12)
            owner_id = who[owner]
            f = add("findings", audit_id=row["id"], seq=seq, classification=level, requirement=requirement, description=words, owner_id=owner_id, due_date=due, status="open")
            rows.append(f)
            if answered <= cut:
                f.update(status="responded", response="Cause found and corrected; the team was briefed on the requirement", responded_at=answered)
                if closed <= cut:
                    f.update(status="closed", closed_by=who[MANAGER if owner != MANAGER else SPECIALIST], closed_at=closed, close_note="Evidence reviewed and accepted")
            if level == "major" and answered <= cut:
                corrected, check_due = closed - dt.timedelta(days=2), due + dt.timedelta(days=90)
                c = add("capas", number=f"CAPA-{answered.year}-{capa_number:04d}", source="audit", source_id=f["id"], source_ref=("audit", row, seq), kind="corrective", action=f"Correct the finding: {words}", owner_id=owner_id, due_date=due,
                        effectiveness_criteria="No repeat of the finding at the next audit", effectiveness_due=check_due, status="open", created_by=who[SPECIALIST], created_at=answered)
                capa_number += 1
                verified = moment(check_due - dt.timedelta(days=8), 11)
                if corrected <= cut:
                    c.update(status="implemented", implementation="Procedure and practice corrected; staff trained", implemented_at=corrected)
                    if verified <= cut:
                        c.update(status="effective", effectiveness_result="Checked on the floor; the correction holds", verified_by=who[OFFICERS[0]], verified_at=verified)
        row.update(status="reported", conducted_from=on, conducted_to=last_day, summary=f"{len(findings)} findings. The area is generally under control.", reported_by=who[lead if internal else MANAGER])
        if rows and all(f["status"] == "closed" for f in rows):
            row.update(status="closed", closed_by=who[QA], closed_at=max(f["closed_at"] for f in rows) + dt.timedelta(days=1))

    # ---- validation registers ----------------------------------------------------------------------------
    for i, (code, title, gamp, months) in enumerate(SYSTEMS):
        validated = local(old) - dt.timedelta(days=60 * i)
        s = add("systems", code=code, name=title, gamp_category=gamp, gxp=True, owner_id=who[VALIDATION], validated_on=validated, review_months=24, at_review_months=months, created_by=who[VALIDATION])
        on = workday(start + dt.timedelta(days=40 + 50 * i))
        if on < today:
            add("system_reviews", system_id=s["id"], reviewed_on=on, outcome="remains_validated", summary="Changes, incidents, access and backups reviewed; the system stays validated.", reviewed_by=who[VALIDATION], status="approved", approved_by=who[QA], approved_at=min(moment(on + dt.timedelta(days=3), 14), cut))
            scores = {p: "met" for p in PRINCIPLES}
            if i in (1, 3):
                scores["contemporaneous"] = "partly"
            add("alcoa", system_id=s["id"], assessed_on=on, scores=scores, actions="Remind users to record work at the time it is done" if i in (1, 3) else None, next_due=on + dt.timedelta(days=365), assessed_by=who[VALIDATION], status="approved", approved_by=who[QA], approved_at=min(moment(on + dt.timedelta(days=3), 15), cut))
        begins = start
        while begins < today:
            ends = begins + dt.timedelta(days=round(months * 30.4) - 1)
            due = ends + dt.timedelta(days=14)
            row = add("at_reviews", system_id=s["id"], period_from=begins, period_to=ends, due_date=due, status="due", planned_by=who[VALIDATION])
            on = workday(ends + dt.timedelta(days=6))
            if on < today:
                row.update(status="done", done_on=on, outcome="no_issues", findings="Changes, deletions and failed sign-ins reviewed; nothing unexplained", reviewed_by=who[VALIDATION])
            begins = ends + dt.timedelta(days=1)
    for i, (title, kind, ref, state) in enumerate(VMP, start=1):
        on = workday(start + dt.timedelta(days=30 + 25 * i))
        state = "in_progress" if state == "validated" and on >= today else state
        add("vmp", code=f"VMP-{i:04d}", title=title, kind=kind, subject_ref=ref, status=state, planned_by_date=on + dt.timedelta(days=20) if state == "validated" else today + dt.timedelta(days=30 * (1 + i % 3)), validated_on=on if state == "validated" else None,
            report_ref=f"VR-{100 + i}" if state == "validated" else None, revalidation_months=36, created_by=who[VALIDATION])

    # ---- management reviews: their inputs are calculated from the records when they are loaded ------------
    half = start
    while half < today:
        end = (half + dt.timedelta(days=184)).replace(day=1) - dt.timedelta(days=1)
        held = workday(end + dt.timedelta(days=16))
        if end >= today:
            add("reviews", period_from=half, period_to=end, prepared_by=who[MANAGER], status="draft")
        elif held < today:
            add("reviews", period_from=half, period_to=end, prepared_by=who[MANAGER], status="approved", held_on=held, attendees="M. Kariuki, J. Bett, E. Gitau, D. Ouma, P. Kilonzo, J. Onyango, F. Githinji, C. Kirimi",
                conclusions="The quality system works. Late closing of deviations in the rainy season needs attention.", decisions="Add investigation time for supervisors; fit a larger dehumidifier; review carton supplier", approved_by=who["margaret.kariuki"], approved_at=min(moment(held + dt.timedelta(days=2), 15), cut))
        half = end + dt.timedelta(days=1)

    return finish(out, past, tz)


def finish(out: dict[str, list[dict]], past: dict, tz: ZoneInfo) -> dict[str, list[dict]]:
    """Numbers in the order of the dates, then the references that use them."""
    dated = {"lots": "received_at", "dispatches": "created_at", "samples": "sampled_at", "oos": "opened_at", "studies": "start_date", "logbooks": "opened_at", "qualifications": "executed_on", "cleanings": "done_at", "waste": "recorded_at", "complaints": "received_at",
             "returns": "received_at", "recalls": "proposed_at", "audits": "planned_on", "reviews": "period_to"}
    for kind, field in dated.items():
        out[kind].sort(key=lambda r: r[field])
        pattern = SEQUENCES[kind][1]
        width = int(pattern.split("SEQ:")[1][0])
        for i, r in enumerate(out[kind], start=1):
            when = r[field].astimezone(tz) if isinstance(r[field], dt.datetime) else r[field]
            r["number"] = pattern.split("{")[0] + (f"{when.year}-" if "YYYY" in pattern else "") + f"{i:0{width}d}"
    orders = {d["id"]: d["number"] for d in out["dispatches"]}
    for s in out["samples"]:
        ref = s["source_ref"]
        s["source_ref"] = ref if isinstance(ref, str) else ref["number"] if isinstance(ref, dict) else f"{ref[0]['number']} M{ref[1]}"
    for m in out["movements"]:
        if isinstance(m.get("reference"), tuple):
            m["reference"] = f"{orders[m['reference'][1]]} {m['reference'][2]}"
    for c in out["capas"]:
        _, audit, seq = c["source_ref"]
        c["source_ref"] = f"{audit['number']} finding {seq}"
    for e in out["entries"]:
        if isinstance(e["values"].get("grn_no"), tuple):
            e["values"]["grn_no"] = e["values"]["grn_no"][1]["number"]
        checked = logbook_schema.check_values(e.pop("_columns"), e["values"], verify_all=False, comment=None)
        e["values"] = checked.values
    for c in out["complaints"]:
        c.pop("_quantity"), c.pop("_code")
    return dict(out)


def read_past(db: Db) -> dict[str, Any]:
    from sqlalchemy import text

    from app.db.sqlalchemy_db import SqlAlchemyDb
    conn = cast(SqlAlchemyDb, db)._conn  # free-form reads: the production driver only
    rows = lambda q: [dict(r) for r in conn.execute(text(q)).mappings()]  # noqa: E731
    users = rows("SELECT id::text, username, full_name FROM core.app_user")
    roles: dict[str, set[str]] = defaultdict(set)
    for r in rows("SELECT u.username, r.code FROM core.role_assignment a JOIN core.app_user u ON u.id = a.user_id JOIN core.role r ON r.id = a.role_id WHERE a.valid_to IS NULL OR a.valid_to >= current_date"):
        roles[r["username"]].add(r["code"])
    depts = rows("SELECT id::text, code, name FROM core.department")
    return {
        "people": {u["username"]: u["id"] for u in users}, "full_names": {u["username"]: u["full_name"] for u in users}, "roles": dict(roles),
        "role_ids": {r["code"]: r["id"] for r in rows("SELECT id::text, code FROM core.role")},
        "departments": {d["code"]: d["id"] for d in depts}, "department_names": {d["code"]: d["name"] for d in depts},
        "assets": {a["number"]: a for a in rows("SELECT id::text, number, kind, gmp_critical FROM eng.asset")}, "suppliers": rows("SELECT id::text, code, name FROM quality.supplier"),
        "batches": rows("SELECT b.number, m.code, m.product, b.status, b.yield_qty::float, b.started_at, b.completed_at, b.released_at FROM prod.batch b JOIN prod.mbr m ON m.id = b.mbr_id WHERE b.completed_at IS NOT NULL AND m.code IN ('"
                        + "','".join(RECIPES) + "')"),
        "deviations": rows("SELECT number, title, batches, occurred_at, status FROM quality.deviation"),
        "changes": rows("SELECT id::text, status, approved_at, proposed_by::text FROM quality.change_request"),
        "forms": {f["id"]: f for f in rows("SELECT id, name, columns, header FROM platform.logbook_library")},
        "next_capa": rows("SELECT coalesce(max(next_value), 1) AS n FROM core.number_sequence WHERE key = 'quality.capa'")[0]["n"],
    }


def load(db: Db, user_id: Any, now: dt.datetime | None = None) -> dict[str, dict]:
    if not db.scalar("company_is_demo"):
        raise RuntimeError("Only for a demo company.")
    if db.one("material_by_code", code="RM-PCM"):
        raise RuntimeError("These records are loaded already for this company.")
    past = read_past(db)
    if not past["batches"]:
        raise RuntimeError("Load app.demo.pharm_dawa first.")
    rows = build(past, ZoneInfo(db.scalar("kpi_time_zone")), now or dt.datetime.now(dt.timezone.utc))
    reports = {}
    for kind in ORDER:
        if kind == "reviews":
            for r in rows[kind]:
                r["inputs"] = db.scalar("review_inputs", period_from=r["period_from"], period_to=r["period_to"])
        reports[kind] = load_demo(db, user_id, kind, rows[kind])
    db.set_reason("Numbering continues after the loaded records")
    counters = {key: (pattern, len(rows[kind]) + 1) for kind, (key, pattern) in SEQUENCES.items()}
    counters["quality.capa"] = ("CAPA-{YYYY}-{SEQ:4}", past["next_capa"] + len(rows["capas"]))
    for doc_type, (_group, prefix) in DOCUMENT_TYPES.items():
        counters[f"documents.{doc_type}"] = (f"{prefix}-{{SEQ:4}}", 1 + sum(d["doc_type"] == doc_type for d in rows["documents"]))
    for key, pattern, kind in (("lab.method", "MTH-{SEQ:4}", "methods"), ("eng.monitoring_point", "EM-{SEQ:4}", "points"), ("eng.pest_station", "PC-{SEQ:4}", "stations"), ("gov.system", "CS-{SEQ:4}", "systems"), ("gov.vmp_item", "VMP-{SEQ:4}", "vmp")):
        counters[key] = (pattern, len(rows[kind]) + 1)
    for key, (pattern, following) in counters.items():
        db.run("ensure_numbering", key=key, pattern=pattern)
        db.scalar("advance_numbering", key=key, next_value=following)
    db.set_reason(None)
    return reports


def register() -> None:
    """Adds the record types to the loader's list, as the database owner."""
    from sqlalchemy import create_engine, text
    with create_engine(os.environ["ARDVA_MIGRATION_DATABASE_URL"]).begin() as conn:
        conn.execute(text("SET ROLE ardva_owner"))
        for kind, table, title, module in TARGETS:
            conn.execute(text("INSERT INTO migration.target VALUES (:k, :t, :n, :m) ON CONFLICT DO NOTHING"), {"k": kind, "t": table, "n": title, "m": module})
    print(f"{len(TARGETS)} record types registered with the loader.")


class _Undo(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    from sqlalchemy import create_engine, text

    from app.core.config import Settings
    from app.db.base import Context
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory

    parser = argparse.ArgumentParser(prog="python -m app.demo.pharm_dawa_more")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    settings = Settings()
    with create_engine(settings.platform_database_url).begin() as conn:
        row = conn.execute(text("SELECT id, is_demo FROM platform.tenant WHERE code = upper(:c)"), {"c": args.tenant}).first()
    if row is None or not row.is_demo:
        print("No demo company has this code.", file=sys.stderr)
        return 1
    if args.register:
        register()
    tx = SqlAlchemyTxFactory(settings.database_url, pool_size=1)
    with tx(Context(tenant_id=row.id, actor="Demo history")) as db:
        user_id = db.scalar("migration_user", value=args.user)
    if user_id is None:
        print("No person has this user name in the company.", file=sys.stderr)
        return 1
    try:
        with tx(Context(tenant_id=row.id, user_id=user_id)) as db:
            for kind, rep in load(db, user_id).items():
                print(f"{kind:22} {rep['loaded']:5} loaded, reconciled: {rep['reconciled']}")
            if args.dry_run:
                raise _Undo
    except _Undo:
        print("Dry run: everything was undone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
