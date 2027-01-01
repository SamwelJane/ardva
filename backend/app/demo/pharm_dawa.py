"""A year of linked history for the fictional company Pharm Dawa, for simulating a working tablet and liquids plant.

    python -m app.demo.pharm_dawa --tenant PHARMDAWA --user anthony.maina --dry-run     loads, reports, undoes
    python -m app.demo.pharm_dawa --tenant PHARMDAWA --user anthony.maina

Like app/demo/history.py it goes through the migration loader, only into a demo company and only once. Unlike it,
each record names the people whose job it is (PEOPLE below must exist), the text is specific, and it runs up to
today, leaving open work to carry on with: new deviations, investigations, changes, a repair and batches
waiting for release. Everything is invented: the people, suppliers, batches and events.

The year's story, by calendar month:
  February    a metformin batch rejected at 91.4% yield        August     wrong leaflet in amlodipine cartons (critical)
  March, April  long rains: humidity events, late closures     September  dispensing balance out of tolerance
  June        an ibuprofen batch rejected on assay             October    power failure stops the air handling
  July        three bearing failures of tablet press 2         November   the carton supplier's re-evaluation is missed
"""

from __future__ import annotations

import argparse
import datetime as dt
import random
import sys
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from app.db.base import Db
from app.kpi.engine import KpiEngine
from app.services.migration import load_demo

ORDER = ["suppliers", "assets", "mbrs", "deviations", "capas", "changes", "batches", "work_orders", "calibrations"]
# key, pattern, first number of the window: the company is older than its electronic records
NUMBERING = {"deviations": ("quality.deviation", "DEV-{YYYY}-{SEQ:4}", 212), "capas": ("quality.capa", "CAPA-{YYYY}-{SEQ:4}", 87),
             "changes": ("quality.change", "CC-{YYYY}-{SEQ:4}", 64), "batches": ("prod.batch", "B{YYYY}-{SEQ:4}", 431),
             "work_orders": ("eng.work_order", "WO-{YYYY}-{SEQ:5}", 1180), "calibrations": ("eng.calibration", "CAL-{YYYY}-{SEQ:5}", 356)}

HEAD_QA, QA_MANAGER, RELEASE = "esther.gitau", "daniel.ouma", "priscilla.rono"
QA_OFFICERS = ("brian.mutwiri", "lydia.nyakundi")
ENG_MANAGER, MECHANIC, CALIBRATION, UTILITIES = "francis.githinji", "robert.muasya", "titus.kirui", "emmanuel.shikuku"
INVESTIGATOR = {"PROD": ("agnes.ombati", "patrick.cheruiyot"), "PACK": ("rose.wanyama",), "QC": ("peter.kilonzo",)}  # else a QA officer

SUPPLIERS = [  # code, name, kind, address, materials, risk
    ("SUP-0001", "Zuriveda Actives Pvt Ltd", "active_substance", "Hyderabad, India", "Paracetamol, ibuprofen", "high"),
    ("SUP-0002", "Qinghai Lanbei Pharmachem Co", "active_substance", "Zhejiang, China", "Metformin hydrochloride", "high"),
    ("SUP-0003", "Medisynta Laboratories", "active_substance", "Gujarat, India", "Amlodipine besylate, cetirizine dihydrochloride", "high"),
    ("SUP-0004", "Tamu Starch and Excipients Ltd", "excipient", "Thika, Kenya", "Maize starch, povidone, magnesium stearate", "medium"),
    ("SUP-0005", "Rhenavia Cellulose GmbH", "excipient", "Hamburg, Germany", "Microcrystalline cellulose, croscarmellose sodium", "medium"),
    ("SUP-0006", "Sukari Bora Refiners", "excipient", "Kisumu, Kenya", "Pharmaceutical grade sucrose", "medium"),
    ("SUP-0007", "Kifurushi Cartons and Foils Ltd", "packaging", "Industrial Area, Nairobi", "Printed cartons, leaflets, blister foil", "medium"),
    ("SUP-0008", "Chupa Plastiki Kenya", "packaging", "Athi River, Kenya", "PET bottles, caps, measuring cups", "medium"),
    ("SUP-0009", "Vipimo Calibration Services", "service", "Nairobi, Kenya", "Calibration with traceable reference standards", "low"),
    ("SUP-0010", "Maabara Huru Contract Laboratory", "laboratory", "Nairobi, Kenya", "Elemental impurities and residual solvents testing", "medium"),
]

B, T, P, H, V = "balance", "temperature", "pressure", "hplc", "volume"
ASSETS = [  # number, name, kind, location, department, critical, calibration days, calibration type, manufacturer
    ("DSP-01", "Dispensing booth 1", "equipment", "Dispensary", "PROD", True, 180, P, "Safiflow"),
    ("RMG-01", "Rapid mixer granulator 300 L", "equipment", "Granulation room 1", "PROD", True, 180, T, "Granitek"),
    ("FBD-01", "Fluid bed dryer 200 kg", "equipment", "Granulation room 1", "PROD", True, 180, T, "Granitek"),
    ("BLN-01", "Bin blender 800 L", "equipment", "Blending room", "PROD", True, None, None, "Granitek"),
    ("TPR-01", "Tablet press 1, 45 stations", "equipment", "Compression room 1", "PROD", True, 180, P, "Pressomat"),
    ("TPR-02", "Tablet press 2, 45 stations", "equipment", "Compression room 2", "PROD", True, 180, P, "Pressomat"),
    ("COT-01", "Film coating pan 150 kg", "equipment", "Coating room", "PROD", True, 180, T, "Coatwell"),
    ("LQM-01", "Liquids mixing vessel 2,500 L", "equipment", "Liquids room", "PROD", True, 180, T, "Mixora"),
    ("BLS-01", "Blister packing line 1", "equipment", "Packing hall", "PACK", True, 180, T, "Paktron"),
    ("BLS-02", "Blister packing line 2", "equipment", "Packing hall", "PACK", True, 180, T, "Paktron"),
    ("BTL-01", "Bottle filling line", "equipment", "Liquids packing room", "PACK", True, 180, V, "Paktron"),
    ("CTN-01", "Cartoning machine", "equipment", "Packing hall", "PACK", False, None, None, "Paktron"),
    ("BAL-01", "Floor balance 300 kg", "instrument", "Dispensary", "PROD", True, 90, B, "Mizani"),
    ("BAL-02", "Dispensing balance 30 kg", "instrument", "Dispensary", "PROD", True, 90, B, "Mizani"),
    ("BAL-03", "Analytical balance", "instrument", "Chemistry laboratory", "QC", True, 90, B, "Mizani"),
    ("HPL-01", "HPLC system 1", "instrument", "Instrument room", "QC", True, 180, H, "Chromelia"),
    ("HPL-02", "HPLC system 2", "instrument", "Instrument room", "QC", True, 180, H, "Chromelia"),
    ("DIS-01", "Dissolution tester", "instrument", "Chemistry laboratory", "QC", True, 180, T, "Dissotek"),
    ("PHM-01", "pH meter", "instrument", "Chemistry laboratory", "QC", False, 90, V, "Chromelia"),
    ("STB-01", "Stability chamber 30 C / 75% RH", "equipment", "Stability room", "QC", True, 180, T, "Klimabox"),
    ("INC-01", "Incubator 30 to 35 C", "instrument", "Microbiology laboratory", "QC", True, 180, T, "Klimabox"),
    ("COL-01", "Cold room 2 to 8 C", "equipment", "Warehouse", "WHS", True, 180, T, "Klimabox"),
    ("FLT-01", "Electric forklift", "equipment", "Warehouse", "WHS", False, None, None, "Inuaji"),
    ("AHU-01", "Air handling unit, granulation", "utility", "Plant room", "ENG", True, 180, P, "Safiflow"),
    ("AHU-02", "Air handling unit, compression and coating", "utility", "Plant room", "ENG", True, 180, P, "Safiflow"),
    ("PWS-01", "Purified water system", "utility", "Water treatment room", "ENG", True, 90, V, "Majisafi"),
    ("ACP-01", "Oil-free air compressor", "utility", "Plant room", "ENG", True, 180, P, "Pumuzi"),
    ("GEN-01", "Standby generator 500 kVA", "utility", "Generator yard", "ENG", False, None, None, "Nguvu"),
]
POINTS = {  # nominal, normal error, tolerance, reference
    B: ((5.0, 20.0, 30.0), 0.002, 0.01, "Mass set MS-07, certificate VCS-M-2291"), T: ((25.0, 60.0, 80.0), 0.15, 0.5, "Reference thermometer RT-03, certificate VCS-T-1184"),
    P: ((15.0, 30.0, 45.0), 0.2, 1.0, "Pressure calibrator PC-02, certificate VCS-P-0873"), H: ((0.5, 1.0, 1.5), 0.004, 0.02, "Flow and wavelength kit, certificate VCS-H-0419"),
    V: ((4.0, 7.0, 10.0), 0.01, 0.05, "Certified buffer solutions, lot BS-2511"),
}


def check(text: str, critical: bool = False) -> dict:
    return {"instruction": text, "kind": "check", "critical": critical}


def value(text: str, unit: str, low: float, high: float, critical: bool = False) -> dict:
    return {"instruction": text, "kind": "value", "critical": critical, "unit": unit, "min": low, "max": high}


def tablet_steps(weight: float, hard: tuple[float, float], coated: bool) -> list[dict]:
    coat = [value("Coat in the film coating pan. Record the weight gain", "%", 2.5, 3.5)] if coated else []
    return [check("Dispense all materials against the bill of materials; a second person checks each weight", True),
            check("Sift the materials through a 40 mesh screen and check the screen is intact"),
            value("Granulate in the rapid mixer granulator. Record the end-point load", "A", 12, 18),
            value("Dry in the fluid bed dryer. Record the loss on drying of the granules", "%", 1.0, 2.5, True),
            value("Blend with the lubricant. Record the blending time", "min", 9, 11),
            value("Compress. Record the average tablet weight", "mg", round(weight * 0.97, 1), round(weight * 1.03, 1), True),
            value("Record the average tablet hardness", "N", *hard), *coat,
            value("Pack in blisters. Record the leak test vacuum held", "kPa", 55, 65),
            check("Reconcile blisters, cartons and leaflets; a second person checks the count", True)]


LIQUID_STEPS = [check("Dispense all materials against the bill of materials; a second person checks each weight", True),
                value("Dissolve the sucrose in purified water. Record the syrup temperature", "C", 70, 80),
                check("Disperse the paracetamol and add the suspending agent, flavour and colour"),
                value("Make up to volume and mix. Record the pH", "pH", 5.0, 6.0, True),
                value("Fill the bottles. Record the average fill volume", "ml", 100, 103, True),
                check("Reconcile bottles, labels and cartons; a second person checks the count", True)]
PRODUCTS = [  # code, name, batch size, unit, steps, kind, weight in the schedule
    ("PCM-500", "Dawamol 500 mg tablets (paracetamol)", 500000, "tablets", tablet_steps(580, (80, 140), False), "tablet", 4),
    ("MET-500", "Glucodawa 500 mg film-coated tablets (metformin)", 300000, "tablets", tablet_steps(620, (100, 170), True), "coated", 3),
    ("IBU-400", "Ibudawa 400 mg film-coated tablets (ibuprofen)", 300000, "tablets", tablet_steps(610, (90, 150), True), "coated", 3),
    ("AML-005", "Amlodawa 5 mg tablets (amlodipine)", 400000, "tablets", tablet_steps(200, (50, 90), False), "tablet", 2),
    ("CET-010", "Cetridawa 10 mg tablets (cetirizine)", 400000, "tablets", tablet_steps(180, (40, 80), False), "tablet", 2),
    ("PCS-120", "Dawamol 120 mg/5 ml suspension, 100 ml (paracetamol)", 20000, "bottles", LIQUID_STEPS, "liquid", 2),
]


def ev(title, category, dept, place, by, level, found, action, cause_kind, cause, conclusion, capa=None, batch=None) -> dict:
    return dict(title=title, category=category, dept=dept, place=place, by=by, level=level, found=found, action=action,
                cause_kind=cause_kind, cause=cause, conclusion=conclusion, capa=capa, batch=batch)


NO_IMPACT = "No effect on product quality."
EVENTS = [
    ev("Granule moisture above limit after drying", "process", "PROD", "Granulation room 1", "caroline.odero", "major", "Loss on drying of {batch} ({product}) was 3.1% against a limit of 2.5%.", "Drying continued for 15 minutes and the granules retested at 2.1%.", "equipment", "The inlet air filter of the fluid bed dryer was partly blocked, so drying was slower than validated.", "The retest and tablet results were within limits. " + NO_IMPACT, "Add a differential pressure check of the dryer inlet filter before every batch", "solid"),
    ev("Average tablet weight above alert limit at start-up", "process", "PROD", "Compression room 1", "janet.nyaboke", "minor", "The first three weight checks of {batch} ({product}) were above the alert limit.", "Press stopped, tablets since the last good check set aside and destroyed.", "method", "The start-up instruction does not say how many tablets to discard before the first check.", "Affected tablets were removed. " + NO_IMPACT, None, "solid"),
    ev("Tablet capping seen during compression", "process", "PROD", "Compression room 2", "hassan.mwinyi", "major", "Capped tablets were found at the 11:00 check of {batch} ({product}).", "Press speed reduced, affected containers quarantined and sorted.", "equipment", "Upper punches of the set were worn beyond the replacement limit.", "Sorted tablets met friability and hardness limits.", "Measure punch length after every 20 batches and replace worn sets", "solid"),
    ev("Colour variation between coated tablets", "process", "PROD", "Coating room", "eunice.ndungu", "minor", "Slight shade differences were seen in one pan load of {batch} ({product}).", "Load held and compared with the approved colour standard.", "method", "The spray gun distance was set by eye after cleaning.", "All tablets were within the approved colour range.", None, "coated"),
    ev("Coating pan outlet temperature below range for 12 minutes", "equipment", "PROD", "Coating room", "eunice.ndungu", "minor", "The outlet temperature fell to 38 C against a minimum of 40 C during coating of {batch}.", "Spraying paused until the temperature recovered.", "equipment", "The steam control valve was sticking.", "Weight gain, moisture and dissolution were within limits.", None, "coated"),
    ev("pH of suspension below limit before adjustment", "process", "PROD", "Liquids room", "alex.nzioka", "minor", "The bulk pH of {batch} was 4.8 against a range of 5.0 to 6.0.", "Bulk held and QC informed before any adjustment.", "material", "The citric acid lot had a higher assay than usual.", "The pH was corrected within the registered adjustment range.", None, "liquid"),
    ev("Batch record page not signed at the time of the step", "documentation", "PROD", "Granulation room 1", "moses.simiyu", "minor", "The sifting step of {batch} was done but not signed until the end of the shift.", "Entry made late, marked as late and explained.", "human_error", "The operator was called to help another room and forgot the entry.", "The step was witnessed by a second operator. " + NO_IMPACT, None, "solid"),
    ev("Room humidity above limit during granulation", "environment", "PROD", "Granulation room 1", "caroline.odero", "major", "Relative humidity reached 64% against a limit of 55% for 50 minutes.", "Processing stopped and open containers closed.", "environment", "The dehumidifier could not cope with the outside humidity of the rainy season.", "Exposed granules met the moisture limit.", "Fit a larger dehumidifier coil to air handling unit AHU-01"),
    ev("Pressure difference between corridor and room below limit", "environment", "PROD", "Compression room 2", "hassan.mwinyi", "minor", "The gauge showed 8 Pa against a minimum of 10 Pa at the morning check.", "Door kept closed and engineering called.", "equipment", "The door seal was worn.", "No open product was in the room.", None),
    ev("Operator entered the granulation area with an expired gowning qualification", "personnel", "PROD", "Granulation room 1", "agnes.ombati", "minor", "A gowning qualification had expired two days before the shift.", "Operator taken off the area and requalified the same day.", "management", "The expiry list was not checked when the shift was planned.", "The gowning check after the event was satisfactory.", "Check gowning qualifications each Friday when planning the next week"),
    ev("Metal detector challenge test failed at end of run", "equipment", "PROD", "Compression room 1", "janet.nyaboke", "major", "The 0.4 mm ferrous test piece was not rejected at the end of {batch}.", "All tablets since the last good test quarantined.", "equipment", "The reject flap was slow because of low air pressure.", "Quarantined tablets passed a second detector with no rejects.", "Interlock the metal detector with the compressed air pressure switch", "solid"),
    ev("Weighing slip missing from dispensing record", "documentation", "PROD", "Dispensary", "stephen.kimani", "minor", "The printed slip for magnesium stearate was missing from the record of {batch}.", "Weight confirmed from the balance memory and reprinted.", "human_error", "The slip was left in the printer tray.", "The balance memory shows the correct weight.", None, "solid"),
    ev("Blister leak test failure at start of packing", "process", "PACK", "Packing hall", "beatrice.langat", "minor", "Two of ten blisters of {batch} failed the leak test at start-up.", "Line stopped, blisters since start-up destroyed.", "equipment", "The sealing roller had not reached its temperature.", "Leak tests after the adjustment all passed.", None, "solid"),
    ev("Carton count difference at reconciliation", "process", "PACK", "Packing hall", "martin.waweru", "minor", "Reconciliation of {batch} showed 46 cartons fewer than issued, outside the 0.5% limit.", "Line and waste bins searched; line clearance repeated.", "human_error", "Damaged cartons were thrown away without being counted.", "The missing cartons were traced in the waste record.", "Provide a counted reject box for printed materials at each packing line", "solid"),
    ev("Expiry date print faint on cartons", "equipment", "PACK", "Packing hall", "susan.kioko", "minor", "The overprint on about 300 cartons of {batch} was hard to read.", "Cartons removed and repacked.", "equipment", "The printer ribbon was at its end and the sensor did not stop the line.", "All affected cartons were replaced.", None, "solid"),
    ev("Fill volume below minimum on two bottles", "process", "PACK", "Liquids packing room", "george.adongo", "major", "Two bottles of {batch} held 97 ml against a minimum of 100 ml.", "Filling stopped, bottles since the last good check set aside.", "equipment", "Air was drawn into one filling nozzle through a worn seal.", "Set-aside bottles were weighed and low ones destroyed.", "Replace filling nozzle seals every three months", "liquid"),
    ev("Previous batch carton found at line clearance", "process", "PACK", "Packing hall", "george.adongo", "major", "One carton of the previous batch was found under the conveyor before packing {batch}.", "Line cleared again and checked by QA before starting.", "human_error", "The space under the conveyor was not on the clearance checklist.", "Found before packing started. " + NO_IMPACT, "Add the space under each conveyor to the line clearance checklist", "solid"),
    ev("System suitability failure on HPLC", "laboratory", "QC", "Instrument room", "kevin.sang", "minor", "The tailing factor was 2.3 against a limit of 2.0.", "Run stopped and no sample results used.", "equipment", "The column had reached the end of its life.", "Samples were run on a new column. No result was affected.", None),
    ev("Sample label missing the analyst's initials", "documentation", "QC", "Chemistry laboratory", "mercy.mwangi", "minor", "A raw material sample label had no initials.", "Identity confirmed from the sampling record.", "human_error", "Labels were written after sampling and not at the point of sampling.", "The sample's identity was confirmed.", None),
    ev("Stability samples pulled two days late", "laboratory", "QC", "Stability room", "collins.wekesa", "major", "The six-month samples of Cetridawa were pulled two days after the permitted window.", "Samples pulled at once and QA informed.", "management", "The pull calendar was kept by one person who was on leave.", "The two-day delay does not affect the evaluation of the study.", "Move the stability pull calendar to a shared schedule with a deputy"),
    ev("Reference standard used one day after its expiry", "laboratory", "QC", "Chemistry laboratory", "grace.owino", "major", "A working standard was used one day after its expiry date.", "Results withdrawn and the tests repeated.", "human_error", "Expired standards were not removed from the refrigerator each month.", "Repeat results agreed with the first ones.", "Remove expired standards on the last working day of each month with a signed check"),
    ev("Incubator temperature above range overnight", "laboratory", "QC", "Microbiology laboratory", "dennis.gichuki", "minor", "The logger showed 35.8 C against a maximum of 35.0 C for three hours.", "Plates moved to the back-up incubator.", "equipment", "The door was not fully closed.", "Growth promotion controls were acceptable.", None),
    ev("Torn sacks of excipient on receipt", "material", "WHS", "Receiving bay", "irene.ogutu", "minor", "Three of 80 sacks of maize starch were torn on arrival.", "Torn sacks set aside, labelled and rejected.", "material", "The transporter stacked the pallets two high.", "Only intact sacks were accepted.", None),
    ev("Material stored outside its assigned location", "material", "WHS", "Raw materials store", "irene.ogutu", "minor", "A pallet of povidone was found in the packaging store.", "Pallet moved and the stock card corrected.", "human_error", "The location was not scanned when the pallet was put away.", "Storage conditions are the same in both stores.", None),
    ev("Cold room temperature above 8 C for 40 minutes", "environment", "WHS", "Cold room", "abdullahi.ali", "major", "The cold room reached 9.4 C during a delivery.", "Door closed and stock moved away from the door.", "method", "The delivery was unloaded with the door held open.", "Stability data allow short excursions up to 25 C.", "Fit a strip curtain and a door-open alarm to the cold room"),
    ev("Rodent bait station found damaged", "environment", "WHS", "Loading bay", "joyce.mogaka", "minor", "One outside bait station was crushed.", "Station replaced and the area inspected.", "other", "A reversing truck hit the station.", "No sign of pests was found.", None),
    ev("Purified water conductivity above alert limit", "utilities", "ENG", "Water treatment room", "emmanuel.shikuku", "minor", "Conductivity at the return loop reached 1.1 uS/cm against an alert limit of 1.0.", "Loop flushed and sampled again.", "equipment", "The resin bed was close to exhaustion.", "The action limit was not reached and later samples passed.", None),
    ev("Preventive maintenance of blister line done nine days late", "equipment", "ENG", "Packing hall", "linda.mutai", "minor", "The quarterly maintenance passed its due date.", "Maintenance done and the line checked before use.", "management", "Spare parts were ordered after the due date.", "The line was found in good condition.", None),
    ev("Compressed air dew point above limit", "utilities", "ENG", "Plant room", "emmanuel.shikuku", "major", "The dew point was -28 C against a limit of -40 C.", "Standby dryer switched on.", "equipment", "The desiccant in the air dryer was saturated.", "Air quality tests at the points of use passed.", "Replace the dryer desiccant every year as planned maintenance"),
    ev("Superseded procedure found at workstation", "documentation", "QA", "Dispensary", "samuel.njenga", "major", "The previous version of the dispensing procedure was still on the wall.", "Copy withdrawn and all stations checked.", "management", "Controlled copies were not collected when the new version was issued.", "The changed steps had already been trained.", "Require return of old controlled copies before issuing new ones"),
    ev("Validation sample labels printed with the wrong run number", "documentation", "QA", "Granulation room 1", "naomi.koech", "minor", "Six swab samples carried run 2 instead of run 3.", "Labels corrected and signed with the reason.", "human_error", "The label template was copied from the previous run.", "The sampling times identify the run without doubt.", None),
    ev("Cleaning record of mixer not completed before next use", "documentation", "PROD", "Granulation room 1", "moses.simiyu", "minor", "The cleaning entry was missing when the mixer was set up.", "Use stopped until the cleaning was confirmed by swab.", "human_error", "The shift change came before the entry was made.", "The swab result was below the limit.", None),
]
STORY = {
    2: ev("Batch yield below limit after compression", "process", "PROD", "Compression room 1", "janet.nyaboke", "major", "The yield of {batch} ({product}) was 91.4% against a limit of 95%.", "Batch held and all waste weighed.", "equipment", "The feeder was set wrongly after a change of tooling, and tablets were lost as dust over two shifts.", "The loss could not be fully explained by the waste weighed, so the batch is rejected.", "Verify feeder clearance with a gauge after every tooling change", "MET-500"),
    6: ev("Assay out of specification on release testing", "laboratory", "QC", "Chemistry laboratory", "grace.owino", "major", "The assay of {batch} ({product}) was 93.2% against a range of 95.0 to 105.0%.", "Batch kept in quarantine; laboratory investigation opened.", "material", "No laboratory error was found. The ibuprofen lot had a high water content that was not corrected for at dispensing.", "The result is confirmed and the batch is rejected.", "Correct the dispensed quantity of ibuprofen for assay and water content of each lot", "IBU-400"),
    7: ev("Repeated stops of tablet press 2 during production", "equipment", "PROD", "Compression room 2", "hassan.mwinyi", "major", "Tablet press TPR-02 stopped three times in one month with the same bearing noise.", "Press taken out of use and production moved to press 1.", "equipment", "The lower bearing was lubricated with the wrong grade of grease.", "Tablets made before each stop met all in-process limits.", "Replace the turret bearing of TPR-02 and lock the grease grade in the maintenance plan"),
    8: ev("Wrong leaflet found in packed cartons", "process", "PACK", "Packing hall", "beatrice.langat", "critical", "Leaflets of Cetridawa were found in 12 cartons of {batch} ({product}).", "Packing stopped, the whole batch quarantined and the head of QA informed.", "management", "The two leaflets look alike and were delivered in one mixed bundle; the line has no leaflet code reader.", "Every carton was opened and repacked with the right leaflet. No packs had left the site.", "Fit a pharmacode reader for leaflets on the cartoning machine", "AML-005"),
    9: ev("Dispensing balance found out of tolerance at calibration", "equipment", "PROD", "Dispensary", "titus.kirui", "major", "Balance BAL-02 read 0.03 kg high at 20 kg against a tolerance of 0.01 kg.", "Balance taken out of use and adjusted.", "measurement", "The balance had been moved for cleaning and was not levelled or checked afterwards.", "Weights since the last good daily check were recalculated and stay within the 1% limit.", "Check the level and a test weight whenever a balance is moved"),
    10: ev("Loss of air handling during power failure", "utilities", "ENG", "Plant room", "emmanuel.shikuku", "major", "Mains power failed and the generator took 14 minutes to take the load.", "Open product covered and all rooms cleared until pressures recovered.", "equipment", "The generator's starter battery was weak and the monthly test does not run it under load.", "Particle counts and pressures were back in range before work restarted.", "Test the generator under load every month and replace the battery every two years"),
}

CHANGES = [  # title, type, department, proposer, risk, description, justification, regulatory, validation, training
    ("Replace paper pressure logs with digital gauges in production rooms", "equipment", "ENG", "francis.githinji", "low", "Digital gauges with a local display replace the dial gauges in eight rooms.", "Dial gauges are hard to read and drift between calibrations.", 0, 1, 1),
    ("Add a second approved source of maize starch", "supplier", "PROC", "winnie.mutiso", "medium", "Qualify a second supplier of maize starch of the same grade.", "One source has caused two late deliveries this year.", 0, 1, 0),
    ("Increase batch size of Dawamol tablets to 1,000,000", "process", "PROD", "james.onyango", "high", "Two granulation loads are blended into one compression batch.", "Demand from county hospitals has grown.", 1, 1, 1),
    ("Revise the line clearance checklist", "document", "PACK", "rose.wanyama", "low", "The space under conveyors and inside the printer housing is added.", "A carton from an earlier batch was found under a conveyor.", 0, 0, 1),
    ("Move the stability pull calendar to a shared schedule", "document", "QC", "peter.kilonzo", "low", "The calendar has an owner and a deputy and warns a week ahead.", "Samples were pulled late while one person was on leave.", 0, 0, 1),
    ("Install larger dehumidifier coil on AHU-01", "facility", "ENG", "francis.githinji", "medium", "The cooling coil and drain of the granulation air handling unit are replaced.", "Room humidity goes above the limit in the rainy season.", 0, 1, 0),
    ("Change the print layout of Cetridawa leaflets", "material", "REG", "catherine.muturi", "medium", "The leaflet gets a coloured band and its own pharmacode.", "Leaflets of two products look alike.", 1, 0, 1),
    ("Fit pharmacode reader on cartoning machine", "equipment", "PACK", "rose.wanyama", "medium", "A camera reads the code of each leaflet and stops the line on a mismatch.", "A wrong leaflet was found in packed cartons.", 0, 1, 1),
    ("Replace turret bearing and grease grade of tablet press 2", "equipment", "ENG", "linda.mutai", "medium", "The bearing is replaced and the maintenance plan names one grease grade.", "The press stopped three times with the same failure.", 0, 1, 1),
    ("Update dispensing procedure for assay and water correction", "process", "PROD", "agnes.ombati", "medium", "The quantity of active substance is calculated for each lot before dispensing.", "A batch failed assay because the correction was not made.", 1, 0, 1),
    ("New column type for the metformin assay", "process", "QC", "grace.owino", "medium", "The assay uses an equivalent column from another maker.", "The present column is discontinued by its maker.", 1, 1, 1),
    ("Extend the warehouse racking by 120 pallet places", "facility", "WHS", "charles.kirimi", "medium", "Two aisles of racking are added in the finished goods store.", "The store is above 90% full at the end of each quarter.", 0, 1, 0),
    ("Add strip curtain and door alarm to the cold room", "facility", "WHS", "charles.kirimi", "low", "A strip curtain and an alarm after two minutes are fitted.", "The temperature rose while deliveries were unloaded.", 0, 1, 1),
    ("Change cleaning agent for liquids mixing vessel", "process", "PROD", "patrick.cheruiyot", "medium", "An alkaline detergent replaces the present neutral one.", "Residues of the suspending agent need repeated cleaning.", 0, 1, 1),
    ("Introduce monthly load test of the standby generator", "process", "ENG", "francis.githinji", "low", "The generator takes the plant load for 30 minutes each month.", "The generator was slow to start in a power failure.", 0, 0, 1),
    ("Update gowning procedure for granulation area", "document", "PROD", "agnes.ombati", "low", "The order of gowning steps is shown with pictures at the entrance.", "New operators ask for clearer instructions.", 0, 0, 1),
    ("Replace desktop computers of the chemistry laboratory", "computer_system", "QC", "peter.kilonzo", "medium", "Four computers that run the HPLC software are replaced.", "The operating system is no longer supported by its maker.", 0, 1, 0),
    ("Change blister foil thickness for Amlodawa", "material", "RND", "philip.ogolla", "medium", "Lidding foil changes from 20 to 25 micrometres.", "Pinholes were seen in moisture tests of retained samples.", 1, 1, 0),
    ("Add environmental sampling points in the packing hall", "process", "QC", "zainab.omar", "low", "Two settle plate positions are added near the blister lines.", "The risk review of the hall found areas not covered.", 0, 0, 1),
    ("Reorganise shift handover in compression", "organisation", "PROD", "patrick.cheruiyot", "low", "Shifts overlap by 15 minutes with a written handover.", "Late entries are often made at the change of shift.", 0, 0, 1),
    ("Qualify second purified water sampling loop", "facility", "ENG", "francis.githinji", "medium", "A second return loop serves the liquids room.", "Flow is low when both users draw water together.", 0, 1, 1),
    ("Update the recall contact list procedure", "document", "QA", "faith.musyoka", "low", "The customer list is checked every quarter instead of every year.", "Several contacts were out of date in the last mock recall.", 0, 0, 1),
    ("New label printer for raw material status labels", "computer_system", "WHS", "irene.ogutu", "low", "A thermal printer replaces hand-written status labels.", "Hand-written labels are sometimes hard to read.", 0, 1, 1),
    ("Reduce the hold time of coated tablets before packing", "process", "PACK", "rose.wanyama", "medium", "The maximum hold time goes from 30 to 20 days.", "Data from the humid season show a small moisture gain.", 0, 1, 1),
]
REPAIRS = [  # asset, requested by, what, what was done, parts
    ("TPR-01", "janet.nyaboke", "Lower punch seals leaking powder", "Seals replaced and the press cleaned", "Punch seal set"),
    ("BLS-01", "beatrice.langat", "Forming station heater slow to reach temperature", "Heater cartridge replaced", "Heater cartridge 400 W"),
    ("BLS-02", "martin.waweru", "Foil tracking drifts to the left", "Guide roller aligned and tested for 30 minutes", None),
    ("CTN-01", "susan.kioko", "Cartons not opening at the pick-up station", "Suction cups replaced", "Suction cups, 6"),
    ("BTL-01", "alex.nzioka", "Capping head torque uneven", "Clutch cleaned and torque set to 1.4 Nm", None),
    ("FBD-01", "moses.simiyu", "Filter bag torn at the seam", "Filter bag replaced and integrity checked", "Filter bag"),
    ("RMG-01", "caroline.odero", "Chopper motor makes a high noise", "Coupling tightened and motor mounting renewed", "Rubber mounting, 4"),
    ("COT-01", "eunice.ndungu", "Steam valve sticking", "Valve cleaned and actuator adjusted", None),
    ("AHU-01", "caroline.odero", "Pre-filter pressure drop close to limit", "Pre-filters replaced", "Pre-filter G4, 12"),
    ("PWS-01", "grace.owino", "Sampling valve in the liquids room dripping", "Diaphragm replaced and the valve sanitised", "Valve diaphragm"),
    ("COL-01", "abdullahi.ali", "Ice on the evaporator", "Defrost timer reset and drain cleared", None),
    ("FLT-01", "joyce.mogaka", "Forklift brake pedal soft", "Brake fluid replaced and brakes tested", "Brake fluid 1 L"),
    ("HPL-01", "kevin.sang", "Pump pressure fluctuates", "Pump seals and check valves replaced", "Pump seal kit"),
    ("ACP-01", "robert.muasya", "Oil-free compressor belt worn", "Belt replaced and tension set", "Drive belt"),
    ("STB-01", "collins.wekesa", "Humidity reservoir not filling", "Float valve cleaned", None),
    ("DSP-01", "stephen.kimani", "Booth light flickering", "Lamp and starter replaced", "LED lamp"),
]
BREAKDOWNS = [  # asset, requested by, what stopped, cause, what was done
    ("BLS-01", "beatrice.langat", "Blister line stopped with a drive fault", "Servo drive overheated", "Cooling fan of the drive replaced"),
    ("TPR-01", "janet.nyaboke", "Tablet press 1 stopped on overload", "Punch jammed", "Punch and die replaced, press tested"),
    ("RMG-01", "caroline.odero", "Granulator lid interlock would not close", "Interlock switch failed", "Switch replaced and interlock tested"),
    ("BTL-01", "alex.nzioka", "Bottle line stopped, conveyor not moving", "Gearbox failure", "Gearbox replaced from stock"),
    ("ACP-01", "emmanuel.shikuku", "Compressed air pressure lost", "Pressure switch failed", "Pressure switch replaced"),
    ("COT-01", "eunice.ndungu", "Coating pan does not turn", "Drive chain broken", "Chain replaced and lubricated"),
    ("BLS-02", "martin.waweru", "Blister line 2 stopped, no sealing pressure", "Air cylinder leaking", "Cylinder seals replaced"),
    ("AHU-02", "hassan.mwinyi", "Air handling unit tripped", "Fan belt broken", "Fan belt replaced, room pressures checked"),
]

PEOPLE = sorted({HEAD_QA, QA_MANAGER, RELEASE, *QA_OFFICERS, ENG_MANAGER, MECHANIC, CALIBRATION, UTILITIES, "faith.musyoka", "victor.okoth",
                 "linda.mutai", "james.onyango", "charles.kirimi", "winnie.mutiso", *(n for v in INVESTIGATOR.values() for n in v),
                 *(e["by"] for e in [*EVENTS, *STORY.values()]), *(c[3] for c in CHANGES), *(r[1] for r in [*REPAIRS, *BREAKDOWNS])})
DEPARTMENTS = sorted({a[4] for a in ASSETS} | {e["dept"] for e in [*EVENTS, *STORY.values()]} | {c[2] for c in CHANGES})


def build(people: dict[str, str], departments: dict[str, str], tz: ZoneInfo, now: dt.datetime, seed: int = 7) -> dict[str, list[dict]]:
    """The rows per record type, from twelve complete months ago up to an hour before now. The same for a seed and a time."""
    rnd = random.Random(seed)
    new_id = lambda: str(uuid.UUID(int=rnd.getrandbits(128), version=4))  # noqa: E731
    cut = now - dt.timedelta(hours=1)
    today = cut.astimezone(tz).date()
    months = [dt.date(today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1, 1) for i in range(-12, 1)]
    out: dict[str, list[dict]] = {k: [] for k in ORDER}

    def workday(day: dt.date) -> dt.date:
        while day.weekday() > 4 or (day.month, day.day) in {(1, 1), (5, 1), (6, 1), (10, 20), (12, 12), (12, 25), (12, 26)}:
            day += dt.timedelta(days=1)
        return day

    def moment(day: dt.date, hour: int, minute: int | None = None) -> dt.datetime:
        minute = rnd.randrange(0, 60, 5) if minute is None else minute
        return dt.datetime.combine(workday(day), dt.time(hour, minute), tzinfo=tz).astimezone(dt.timezone.utc)

    def later(start: dt.datetime, days: int, hour: int) -> dt.datetime:
        return moment(start.astimezone(tz).date() + dt.timedelta(days=days), hour)

    local = lambda t: t.astimezone(tz).date()  # noqa: E731
    before = moment(months[0] - dt.timedelta(days=200), 10)

    # ---- suppliers, equipment and master records from before the window
    for i, (code, name, kind, address, materials, risk) in enumerate(SUPPLIERS):
        review = today + dt.timedelta(days=40 + 31 * i)
        if code == "SUP-0007":  # missed in November
            review = next(m for m in reversed(months) if m.month == 11) + dt.timedelta(days=13)
            if review >= today:
                review = today - dt.timedelta(days=20)
        out["suppliers"].append({"id": new_id(), "code": code, "name": name, "kind": kind, "address": address, "materials": materials, "risk": risk,
                                 "status": "approved", "proposed_by": people["faith.musyoka"], "approved_by": people[HEAD_QA],
                                 "approved_at": before + dt.timedelta(days=i), "next_review": review,
                                 "quality_agreement_on": None if code == "SUP-0006" else local(before) + dt.timedelta(days=i),
                                 "qualification_basis": "On-site audit and three trial lots" if risk == "high" else "Questionnaire, samples and trial delivery"})
    asset_id = {}
    for i, (asset_no, name, kind, place, dept, critical, days, _type, maker) in enumerate(ASSETS):
        asset_id[asset_no] = new_id()
        out["assets"].append({"id": asset_id[asset_no], "number": asset_no, "name": name, "kind": kind, "location": place, "department_id": departments[dept],
                              "manufacturer": maker, "serial_no": f"{maker[:2].upper()}{20140 + i * 37}", "gmp_critical": critical,
                              "calibration_days": days, "status": "active", "created_by": people["linda.mutai"]})
    mbr_id = {}
    for i, (code, name, size, unit, steps, _kind, _weight) in enumerate(PRODUCTS):
        mbr_id[code] = new_id()
        out["mbrs"].append({"id": mbr_id[code], "code": code, "version": 1, "product": name, "batch_size": size, "unit": unit, "status": "approved",
                            "steps": [{"seq": n, **s} for n, s in enumerate(steps, start=1)], "author_id": people["james.onyango"],
                            "approved_by": people[RELEASE], "approved_at": before + dt.timedelta(days=i)})

    # ---- batches: three or four started each week
    product = {p[0]: p for p in PRODUCTS}
    batches: list[dict] = []
    plan = [p[0] for p in PRODUCTS for _ in range(p[6])]
    queue: list[str] = []
    week = months[0] + dt.timedelta(days=(7 - months[0].weekday()) % 7)
    while week <= today:
        for day in rnd.sample(range(5), rnd.choice((3, 3, 4))):
            if not queue:
                queue = rnd.sample(plan, len(plan))
            code = queue.pop()
            kind = product[code][5]
            started = moment(week + dt.timedelta(days=day), 7)
            completed = later(started, {"tablet": 5, "coated": 7, "liquid": 3}[kind] + rnd.randint(0, 2), 15)
            if completed > cut:
                continue  # batches still in process need their steps, which are made on screen
            operator = {"liquid": "alex.nzioka", "coated": "eunice.ndungu"}.get(kind) or rnd.choice(("janet.nyaboke", "hassan.mwinyi"))
            supervisor = "agnes.ombati" if kind == "liquid" else "patrick.cheruiyot"
            batches.append({"code": code, "kind": kind, "started": started, "completed": completed, "by": operator, "supervisor": supervisor,
                            "yield": rnd.uniform(96.6, 99.4), "events": [], "reject": None})
        week += dt.timedelta(days=7)
    batches.sort(key=lambda b: b["started"])

    # ---- deviations: four or five a month, more in the long rains, and the year's story
    pool: list[dict] = []
    deviations: list[dict] = []
    told: set[int] = set()
    officer = 0

    def raise_deviation(event: dict, month: dt.date, on: dt.date | None = None) -> dict | None:
        nonlocal officer
        batch = None
        if event["batch"]:
            fits = {"solid": ("tablet", "coated"), "coated": ("coated",), "liquid": ("liquid",)}.get(event["batch"])
            choice = [b for b in batches if not b["events"] and local(b["started"]).replace(day=1) == month
                      and (b["kind"] in fits if fits else b["code"] == event["batch"])]
            if on:
                choice = [b for b in choice if local(b["started"]) <= on <= local(b["completed"])] or choice
            if not choice:
                return None
            batch = rnd.choice(choice)
            seen = batch["completed"] + dt.timedelta(hours=1) if event in (STORY[2], STORY[6], STORY[8]) else \
                later(batch["started"], rnd.randint(0, 2), rnd.randint(9, 14))
            if event is STORY[6]:
                seen = later(batch["completed"], 3, 11)
        else:
            seen = moment(on or month + dt.timedelta(days=rnd.randint(0, 26)), rnd.randint(8, 15))
        reported = seen + dt.timedelta(minutes=rnd.randrange(15, 90, 5))
        if reported > cut:
            return None
        qa = QA_OFFICERS[officer % 2]
        officer += 1
        names = INVESTIGATOR.get(event["dept"])
        investigator = QA_OFFICERS[officer % 2] if not names else names[-1] if "Granulation" not in event["place"] else names[0]
        if investigator == event["by"]:
            investigator = next(n for n in (names or QA_OFFICERS) if n != event["by"])
        late = month.month in (3, 4)
        days = rnd.randint(34, 52) if late else 29 if event["level"] == "critical" else rnd.randint(16, 28) if event["level"] == "major" else rnd.randint(7, 21)
        d = {"event": event, "batch": batch, "seen": seen, "reported": reported, "qa": qa, "investigator": investigator,
             "closed": later(reported, days, 16), "closer": HEAD_QA if event["level"] != "minor" else QA_MANAGER, "id": new_id()}
        if batch:
            batch["events"].append(d)
        deviations.append(d)
        return d

    for month in months:
        current = month == months[-1]
        if month.month in STORY and month.month not in told and not current:
            told.add(month.month)
            made = raise_deviation(STORY[month.month], month, month + dt.timedelta(days=24) if month.month == 7 else None)
            if made and month.month == 2:
                made["batch"].update({"yield": 91.4, "reject": "Rejected: yield 91.4% is below the 95% limit and the loss is not fully explained"})
            if made and month.month == 6:
                made["batch"]["reject"] = "Rejected: assay 93.2% confirmed out of specification"
        ages = [a for a in (1, 5, 12, 19, 26) if (today - dt.timedelta(days=a)) >= month] if current else [None] * (rnd.randint(4, 5) + (2 if month.month in (3, 4) else 0))
        for age in ages:
            for _ in range(len(EVENTS)):
                if not pool:
                    pool = rnd.sample(EVENTS, len(EVENTS))
                event = pool.pop()
                if age is not None and event["batch"]:
                    continue  # recent open events are kept off batches, so that those can be released
                on_day = today - dt.timedelta(days=age) if age is not None else None
                if raise_deviation(event, month, on_day):
                    break
    deviations.sort(key=lambda d: d["reported"])

    def number(kind: str, i: int, when: dt.datetime) -> str:
        _key, pattern, first = NUMBERING[kind]
        width = 5 if "SEQ:5" in pattern else 4
        return pattern.split("{")[0] + f"{when.astimezone(tz).year}-{first + i:0{width}d}"

    for i, b in enumerate(batches):
        b["number"] = number("batches", i, b["started"])
    for i, d in enumerate(deviations):
        d["number"] = number("deviations", i, d["reported"])

    # ---- deviation and CAPA rows
    capas = []
    for d in deviations:
        e, b = d["event"], d["batch"]
        words = {"batch": b["number"], "product": product[b["code"]][1]} if b else {}
        age = (cut - d["reported"]).days
        done, submitted = d["closed"] <= cut, later(d["closed"], -3, 10)
        status = "closed" if done else "reported" if age < 3 else "approval" if d["reported"] < submitted <= cut else "investigation"
        row = {"id": d["id"], "number": d["number"], "title": e["title"], "description": e["found"].format(**words), "category": e["category"],
               "department_id": departments[e["dept"]], "location": e["place"], "batches": [b["number"]] if b else [], "occurred_at": d["seen"] - dt.timedelta(minutes=20),
               "discovered_at": d["seen"], "immediate_action": e["action"], "reported_by": people[e["by"]], "reported_at": d["reported"], "status": status}
        if status != "reported":
            reason = {"minor": "No direct effect on product; isolated event", "major": "Possible effect on product or on a validated condition",
                      "critical": "Possible risk to patients if packs had reached the market"}[e["level"]]
            row.update(classification=e["level"], classification_reason=reason, triaged_by=people[d["qa"]],
                       triaged_at=d["reported"] + dt.timedelta(hours=min(3, max(1, age))), investigator_id=people[d["investigator"]],
                       due_date=local(d["reported"]) + dt.timedelta(days=30))
        if status in ("closed", "approval"):
            row.update(root_cause_method=rnd.choice(["five_whys", "five_whys", "fishbone"]), root_cause_category="unknown" if e["cause_kind"] == "other" else e["cause_kind"],
                       root_cause=e["cause"], product_impact=e["conclusion"], other_batches="Batches made in the same week were reviewed; none affected",
                       conclusion=e["conclusion"], submitted_at=max(submitted, d["reported"] + dt.timedelta(hours=5)),
                       no_capa_reason=None if e["capa"] else "Isolated event; corrected at once and discussed with the team")
        if done:
            row.update(closed_by=people[d["closer"]], closed_at=d["closed"])
        out["deviations"].append(row)
        planned = later(d["reported"], 5, 14)
        if e["capa"] and status != "reported" and planned <= cut:
            capas.append((planned, d))
    capas.sort(key=lambda c: c[0])
    for i, (planned, d) in enumerate(capas):
        e = d["event"]
        due = local(d["reported"]) + dt.timedelta(days=45)
        implemented = later(d["reported"], rnd.randint(22, 43) if rnd.random() < 0.85 else rnd.randint(47, 60), 13)
        check_due = due + dt.timedelta(days=90)
        verified = later(implemented, (check_due - local(implemented)).days - rnd.randint(4, 15), 11)
        failed = e["title"].startswith("Room humidity")  # the rains came back before the coil was large enough
        row = {"id": new_id(), "number": number("capas", i, planned), "source": "deviation", "deviation_id": d["id"],
               "kind": "preventive" if e["capa"].startswith(("Add", "Fit", "Test")) else "corrective", "action": e["capa"], "owner_id": people[d["investigator"]],
               "due_date": due, "effectiveness_criteria": f"No repeat of this event in {e['place'].lower()} within three months", "effectiveness_due": check_due,
               "status": "open", "created_by": people[d["investigator"]], "created_at": planned}
        if implemented <= cut:
            row.update(status="implemented", implementation="Done as planned; the people concerned are trained", implemented_at=implemented)
            if verified <= cut:
                checker = next(q for q in QA_OFFICERS if q != d["investigator"])
                row.update(status="not_effective" if failed else "effective", verified_by=people[checker], verified_at=verified,
                           effectiveness_result="Humidity went above the limit again; a further action is needed" if failed else "Records of three months checked; no repeat found")
        out["capas"].append(row)

    # ---- batch rows: the decision follows the closing of every linked deviation
    for b in batches:
        size = product[b["code"]][2]
        decided = later(b["completed"], rnd.randint(6, 12), 14)
        for d in b["events"]:
            decided = max(decided, later(d["closed"], 1, 11))
        row = {"id": new_id(), "number": b["number"], "mbr_id": mbr_id[b["code"]], "planned_qty": size, "status": "completed", "created_by": people[b["supervisor"]],
               "created_at": b["started"] - dt.timedelta(days=2), "clearance_by": people[b["by"]], "clearance_at": b["started"] - dt.timedelta(minutes=40),
               "clearance_note": "Rooms and equipment clean, no material of the previous batch", "clearance_verified_by": people[b["supervisor"]],
               "started_at": b["started"], "yield_qty": round(size * b["yield"] / 100), "completed_by": people[b["by"]], "completed_at": b["completed"],
               "deviations": [d["number"] for d in b["events"]]}
        if decided <= cut:
            row.update(status="rejected" if b["reject"] else "released", released_by=people[RELEASE], released_at=decided,
                       release_note=b["reject"] or "Batch record, laboratory results and deviations reviewed; complies")
        out["batches"].append(row)

    # ---- changes: about two a month
    for i, (title, kind, dept, by, risk, text, why, regulatory, validation, training) in enumerate(CHANGES):
        span = (today - months[0]).days
        proposed = moment(months[0] + dt.timedelta(days=4 + i * (span - 8) // (len(CHANGES) - 1)), 10)
        if proposed > cut:
            continue
        assessed, approved = later(proposed, rnd.randint(3, 7), 11), later(proposed, rnd.randint(10, 18), 15)
        finished = later(approved, rnd.randint(25, 60), 12)
        closed = later(finished, rnd.randint(20, 35), 15)
        row = {"id": new_id(), "number": number("changes", i, proposed), "title": title, "description": text, "justification": why, "change_type": kind,
               "department_id": departments[dept], "proposed_by": people[by], "proposed_at": proposed, "status": "proposed"}
        if assessed <= cut:
            assessor = "daniel.ouma" if by == "faith.musyoka" else "faith.musyoka"
            row.update(status="approval", risk=risk, regulatory_impact=bool(regulatory), validation_needed=bool(validation), training_needed=bool(training),
                       impact_assessment="Variation to be filed before use" if regulatory else "No effect on the registered details", assessed_by=people[assessor],
                       assessed_at=assessed, documents_affected="Procedures and records of the area")
        if approved <= cut:
            if title.startswith("Increase batch size"):
                row.update(status="rejected", rejected_reason="Blender capacity does not cover the larger batch; propose again with a new blender",
                           approved_by=people[HEAD_QA], approved_at=approved)
            else:
                row.update(status="implementation", approved_by=people[HEAD_QA], approved_at=approved)
                if finished <= cut:
                    row.update(status="review", implemented_note="Change made as described; documents updated and people trained")
                if closed <= cut:
                    row.update(status="closed", review_text="The change works as intended; no related events since", closed_by=people[HEAD_QA], closed_at=closed)
        out["changes"].append(row)

    # ---- repairs and breakdowns
    orders: list[tuple] = []
    fixes: list[tuple] = []
    stops: list[tuple] = []
    press = False
    for month in months:
        for _ in range(rnd.randint(3, 4)):
            fixes = fixes or rnd.sample(REPAIRS, len(REPAIRS))
            asset, by, what, work, parts = fixes.pop()
            asked = moment(month + dt.timedelta(days=rnd.randint(0, 27)), rnd.randint(8, 16))
            orders.append((asked, asset, by, what, work, parts, None))
        for _ in range(rnd.choice((0, 1, 1, 2))):
            stops = stops or rnd.sample(BREAKDOWNS, len(BREAKDOWNS))
            asset, by, what, cause, work = stops.pop()
            orders.append((moment(month + dt.timedelta(days=rnd.randint(0, 27)), rnd.randint(7, 13)), asset, by, what, work, None, cause))
        if month.month == 7 and not press:
            press = True
            for day in (4, 12, 21):
                orders.append((moment(month + dt.timedelta(days=day), 9), "TPR-02", "hassan.mwinyi", "Tablet press 2 stopped with bearing noise",
                               "Lower turret bearing replaced and the press run for one hour" if day == 21 else "Bearing cleaned and greased, press tested", "Turret bearing" if day == 21 else None, "Worn bearing"))
    # work to carry on with today
    orders.append((later(cut, -2, 9), "CTN-01", "susan.kioko", "Cartoning machine glue unit blocks after one hour", "", None, None))
    orders = sorted((o for o in orders if o[0] <= cut), key=lambda o: o[0])
    utility = {a[0] for a in ASSETS if a[2] == "utility"} | {"COL-01"}
    for i, (asked, asset, by, what, work, parts, cause) in enumerate(orders):
        name = UTILITIES if asset in utility else CALIBRATION if asset[:3] in ("HPL", "STB", "BAL") else MECHANIC
        if by == name:
            by = "linda.mutai"
        if cause:
            started, completed = asked + dt.timedelta(minutes=40), asked + dt.timedelta(minutes=40 + rnd.randrange(60, 420, 15))
        else:
            started = later(asked, rnd.randint(1, 6), 9)
            completed = started + dt.timedelta(hours=rnd.randint(1, 5))
        verified = completed + dt.timedelta(hours=1)
        row = {"id": new_id(), "number": number("work_orders", i, asked), "asset_id": asset_id[asset], "kind": "breakdown" if cause else "corrective", "description": what,
               "priority": "urgent" if cause else rnd.choice(["normal", "normal", "low", "high"]), "failed_at": asked - dt.timedelta(minutes=10) if cause else None,
               "requested_by": people[by], "requested_at": asked, "status": "open"}
        if started <= cut and work:
            row.update(status="in_progress", assigned_to=people[name], started_at=started)
            if verified <= cut:
                row.update(status="verified", performed_by=people[name], completed_at=completed, work_done=work, parts_used=parts, failure_cause=cause,
                           gmp_impact=False, verified_by=people[ENG_MANAGER], verified_at=verified, verify_note="Tested and returned to use")
        out["work_orders"].append(row)

    # ---- calibrations: each on time, but the pH meter is overdue and one balance was out of tolerance
    balance = next((d for d in deviations if d["event"] is STORY[9]), None)
    results: list[Any] = []
    for number_, _name, _kind, _place, _dept, _critical, days, instrument, _maker in ASSETS:
        if not days:
            continue
        on = workday(months[0] + dt.timedelta(days=rnd.randint(0, 24)))
        while on < today:
            results.append([on, number_, instrument, None])
            on = workday(on + dt.timedelta(days=days - rnd.randint(4, 12)))
        if number_ == "PHM-01":
            while results[-1][0] > today - dt.timedelta(days=days + 5):
                results.pop()
    if balance:
        results = [r for r in results if not (r[1] == "BAL-02" and abs((r[0] - local(balance["seen"])).days) < 45)]
        results.append([local(balance["seen"]), "BAL-02", B, balance["number"]])
    results.sort(key=lambda r: (r[0], r[1]))
    for i, (on, asset, instrument, ref) in enumerate(results):
        nominals, error, tolerance, standard = POINTS[instrument]
        points = [{"nominal": n, "as_found": round(n + (0.03 if ref and n == 20.0 else rnd.uniform(-error, error)), 4), "tolerance": tolerance} for n in nominals]
        reviewed = min(moment(on, 16), cut)
        out["calibrations"].append({"id": new_id(), "number": number("calibrations", i, reviewed), "asset_id": asset_id[asset], "points": points, "standard_ref": standard,
                                    "performed_by": people[CALIBRATION], "performed_on": on, "result": "out_of_tolerance" if ref else "pass", "as_left_ok": True,
                                    "deviation_ref": ref, "status": "approved", "reviewed_by": people[ENG_MANAGER], "reviewed_at": reviewed,
                                    "review_note": "Adjusted and within tolerance; deviation raised" if ref else None})
    return out


def load(db: Db, user_id: Any, now: dt.datetime | None = None) -> dict[str, dict]:
    """Loads the history into the demo company in context. Returns the loader's report per record type."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if db.scalar("demo_history_loaded"):
        raise RuntimeError("A demo history is loaded already for this company.")
    people = {name: db.scalar("migration_user", value=name) for name in PEOPLE}
    departments = {code: db.scalar("migration_department", value=code) for code in DEPARTMENTS}
    missing = [k for k, v in {**people, **departments}.items() if v is None]
    if missing:
        raise RuntimeError(f"Not in this company: {', '.join(missing)}.")
    rows = build({k: str(v) for k, v in people.items()}, {k: str(v) for k, v in departments.items()}, KpiEngine().time_zone(db), now)
    reports = {kind: load_demo(db, user_id, kind, rows[kind]) for kind in ORDER}
    db.set_reason("Numbering continues after the loaded history")
    for kind, (key, pattern, first) in NUMBERING.items():
        db.run("ensure_numbering", key=key, pattern=pattern)
        db.scalar("advance_numbering", key=key, next_value=first + len(rows[kind]))
    db.run("ensure_numbering", key="quality.supplier", pattern="SUP-{SEQ:4}")
    db.scalar("advance_numbering", key="quality.supplier", next_value=len(rows["suppliers"]) + 1)
    db.set_reason(None)
    return reports


class _Undo(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    from sqlalchemy import create_engine, text

    from app.core.config import Settings
    from app.db.base import Context
    from app.db.sqlalchemy_db import SqlAlchemyTxFactory

    parser = argparse.ArgumentParser(prog="python -m app.demo.pharm_dawa")
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    settings = Settings()
    with create_engine(settings.platform_database_url).begin() as conn:
        row = conn.execute(text("SELECT id, is_demo FROM platform.tenant WHERE code = upper(:c)"), {"c": args.tenant}).first()
    if row is None or not row.is_demo:
        print("No demo company has this code.", file=sys.stderr)
        return 1
    tx = SqlAlchemyTxFactory(settings.database_url, pool_size=1)
    with tx(Context(tenant_id=row.id, actor="Demo history")) as db:
        user_id = db.scalar("migration_user", value=args.user)
    if user_id is None:
        print("No person has this user name in the company.", file=sys.stderr)
        return 1
    try:
        with tx(Context(tenant_id=row.id, user_id=user_id)) as db:
            for kind, rep in load(db, user_id).items():
                print(f"{kind:13} {rep['loaded']:5} loaded, reconciled: {rep['reconciled']}")
            if args.dry_run:
                raise _Undo
    except _Undo:
        print("Dry run: everything was undone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
