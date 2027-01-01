"""The 63-KPI catalogue, as agreed in the Dashboards and KPIs plan (version 3).

Each entry keeps the plan's name, calculation, unit, period, standard target, dashboards and chart, and says
how this system works it out: the named query that returns the records behind it (app/db/queries/kpi.sql), how
the figure follows from those records, whether it is a month-end position, and the module it needs. A KPI the
system cannot measure yet carries the reason instead of a query, and shows "Not measured yet".
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kpi:
    id: str
    name: str
    calculation: str
    unit: str
    measured: str  # "Month", "Month end" or "12 months"
    target_kind: str  # min, max, falling or rising
    target_value: float | None
    dashboards: tuple[str, ...]
    chart: str
    query: str | None = None
    mode: str | None = None  # ratio, count, avg, sum, availability, mtbf, inherent, failure_rate, downtime_rate
    position: str | None = None  # month-end positions: "asof" (worked out for any past month end) or "live" (saved at month end)
    module: str = "analytics"
    not_measured: str | None = None
    note: str | None = None
    params: dict = field(default_factory=dict)


CATALOGUE: dict[str, Kpi] = {k.id: k for k in [
    Kpi('KPI-01', 'Critical equipment qualified and in calibration', 'Critical equipment in use that is qualified and in calibration ÷ critical equipment in use', '%', 'Month end', 'min', 100.0, ('Eng', 'Val'), 'Line + target',
        query='kpi_01', mode='ratio', position='live', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-02', 'Validated systems with a current periodic review', 'Validated computerised systems whose periodic review is not overdue ÷ validated systems', '%', 'Month end', 'min', 100.0, ('Val',), 'Line + target',
        query='kpi_02', mode='ratio', position='live', module='analytics', not_measured=None, note=None, params={}),
    Kpi('KPI-03', 'Audits done on schedule', 'Planned audits that started within 7 days of the planned date ÷ planned audits', '%', '12 months', 'min', 95.0, ('QA',), 'Line + target',
        query='kpi_03', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-04', 'Critical and major findings closed on time', 'Critical and major findings verified closed by their due date ÷ findings due', '%', '12 months', 'min', 90.0, ('QA',), 'Line + target',
        query='kpi_04', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-05', 'Staff trained before doing the task', 'People with GMP roles whose required training is complete ÷ people with GMP roles', '%', 'Month end', 'min', 100.0, ('QA',), 'Line + target',
        query='kpi_05', mode='ratio', position='asof', module='training', not_measured=None, note=None, params={}),
    Kpi('KPI-06', 'CAPA effectiveness checks done on time', 'Effectiveness checks done by their due date ÷ checks due', '%', '12 months', 'min', 90.0, ('QA',), 'Line + target',
        query='kpi_06', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-07', 'Repeat deviations', 'Quality events raised that repeat an earlier event in the same area and on the same equipment or source', 'events', 'Month', 'falling', None, ('QA',), 'Monthly bars',
        query='kpi_07', mode='count', position=None, module='quality', not_measured=None, note='A repeat is an earlier event in the same place and category within the year before.', params={}),
    Kpi('KPI-08', 'Days to close deviations', 'Average days from raising to closing, for quality events closed', 'days', 'Month', 'falling', None, ('QA',), 'Line',
        query='kpi_08', mode='avg', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-09', 'Critical findings from client audits and inspections', 'Critical findings raised by clients or inspectors', 'findings', 'Month', 'max', 0.0, ('QA', 'Exec'), 'Monthly bars',
        query='kpi_09', mode='count', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-10', 'Audit trail reviews on schedule', 'Audit trail reviews done by their due date ÷ reviews due', '%', 'Month', 'min', 100.0, ('Val',), 'Line + target',
        query='kpi_10', mode='ratio', position=None, module='analytics', not_measured=None, note=None, params={}),
    Kpi('KPI-11', 'ALCOA+ assessments current', 'Systems whose ALCOA+ assessment is not overdue ÷ systems in scope', '%', 'Month end', 'min', 100.0, ('Val',), 'Line + target',
        query='kpi_11', mode='ratio', position='live', module='analytics', not_measured=None, note=None, params={}),
    Kpi('KPI-12', 'Approved suppliers with a current re-evaluation', 'Approved suppliers whose re-evaluation is not overdue ÷ approved suppliers', '%', 'Month end', 'min', 100.0, ('QA', 'WH'), 'Line + target',
        query='kpi_12', mode='ratio', position='live', module='quality', not_measured=None, note='Approved suppliers whose next review date has not passed.', params={}),
    Kpi('KPI-13', 'Audit programme done to plan', 'Audits in the year’s programme done by the end of their planned month ÷ audits planned to date', '%', 'Month end', 'min', 95.0, ('QA',), 'Line + target',
        query='kpi_13', mode='ratio', position='asof', module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-14', 'Approved suppliers with a current quality agreement', 'Approved suppliers with a signed, unexpired quality agreement ÷ approved suppliers', '%', 'Month end', 'min', 100.0, ('QA', 'WH'), 'Line + target',
        query='kpi_14', mode='ratio', position='live', module='quality', not_measured=None, note='No expiry date is kept for quality agreements yet, so a signed agreement counts as current.', params={}),
    Kpi('KPI-15', 'Critical calibration compliance', 'Instruments on direct-impact equipment in use whose calibration is not overdue ÷ those instruments', '%', 'Month end', 'min', 100.0, ('Exec', 'Eng', 'Lab'), 'Line + target',
        query='kpi_15', mode='ratio', position='asof', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-16', 'Qualification compliance', 'Direct-impact equipment in use that is qualified with no open requalification ÷ that equipment', '%', 'Month end', 'min', 100.0, ('Exec', 'Eng', 'Val'), 'Line + target',
        query='kpi_16', mode='ratio', position='asof', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-17', 'Critical asset availability', '(Required operating hours − breakdown hours) ÷ required operating hours, critical equipment', '%', 'Month', 'rising', None, ('Exec', 'Eng'), 'Line + target',
        query='kpi_breakdown_hours', mode='availability', position=None, module='engineering', not_measured=None, note='Required hours are calendar hours of GMP-critical equipment in use, as no operating calendars are kept yet.', params={}),
    Kpi('KPI-18', 'PM compliance', 'Time-based preventive maintenance plans not overdue ÷ plans', '%', 'Month end', 'min', 95.0, ('Exec', 'Maint'), 'Line + target',
        query='kpi_18', mode='ratio', position='live', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-19', 'On-time deviation closure', 'Quality events closed within 30 days of being raised ÷ events closed', '%', 'Month', 'min', 90.0, ('Exec', 'QA'), 'Line + target',
        query='kpi_19', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-20', 'CAPA effectiveness rate', 'Effectiveness checks found “Effective” ÷ checks due', '%', 'Month', 'min', 90.0, ('Exec', 'QA'), 'Line + target',
        query='kpi_20', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-21', 'Batch rejection rate', 'Batches rejected ÷ batches released or rejected', '%', 'Month', 'falling', None, ('Exec', 'Mfg'), 'Line',
        query='kpi_21', mode='ratio', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-22', 'Unplanned downtime', 'Hours from failure to end of repair, all breakdowns ended', 'hours', 'Month', 'falling', None, ('Exec', 'Maint'), 'Monthly bars',
        query='kpi_22', mode='sum', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-23', 'OOT frequency', 'Finished product results within specification but more than 3 standard deviations from the mean of at least 5 earlier results', 'results', 'Month', 'falling', None, ('Exec', 'Lab'), 'Monthly bars',
        query='kpi_23', mode='count', position=None, module='production', not_measured=None, note='Out-of-trend records opened in the month (stability and process).', params={}),
    Kpi('KPI-24', 'Operational asset percentage', 'Equipment in use that is Operational ÷ equipment in use', '%', 'Month end', 'min', 90.0, ('Eng',), 'Line + target',
        query='kpi_24', mode='ratio', position='live', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-25', 'Critical asset downtime', 'Breakdown hours on direct-impact equipment (open breakdowns counted to month end)', 'hours', 'Month', 'falling', None, ('Eng',), 'Monthly bars',
        query='kpi_breakdown_hours', mode='sum', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-26', 'Equipment alarm frequency', 'Equipment and environment alarms raised (from monitoring records, replacing today’s typed series)', 'alarms', 'Month', 'falling', None, ('Eng',), 'Monthly bars',
        query='kpi_26', mode='count', position=None, module='engineering', not_measured=None, note='Alert and action readings at monitoring points.', params={}),
    Kpi('KPI-27', 'Qualification and requalification overdue', 'Qualifications past requalification date + critical equipment not qualified + open requalification assessments', 'items', 'Month end', 'max', 0.0, ('Eng', 'Val'), 'Line',
        query='kpi_27', mode='count', position='live', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-28', 'Equipment inspection compliance', 'Engineering inspections done within 7 days of due ÷ inspections due', '%', 'Month', 'min', 95.0, ('Eng',), 'Line + target',
        query=None, mode=None, position=None, module='engineering', not_measured='Inspections can be planned as maintenance plans of their own kind now; this figure is not worked out from them yet. Preventive maintenance is measured by PM compliance.', note=None, params={}),
    Kpi('KPI-29', 'Repeat failure rate', 'Breakdowns repeating a failure mode on the same asset within 90 days ÷ coded breakdowns', '%', 'Month', 'falling', None, ('Eng', 'Rel'), 'Line',
        query='kpi_repeat_failures', mode='ratio', position=None, module='engineering', not_measured=None, note='Breakdowns with the same recorded cause on the same asset within 90 days.', params={'days': 90}),
    Kpi('KPI-30', 'Utility excursions', 'Quality events raised from water, HVAC, compressed air, steam and environmental monitoring', 'events', 'Month', 'falling', None, ('Eng',), 'Monthly bars',
        query='kpi_30', mode='count', position=None, module='engineering', not_measured=None, note='Action-level readings at monitoring points.', params={}),
    Kpi('KPI-31', 'Work-order completion rate', 'Work orders raised in the month and completed by month end ÷ work orders raised', '%', 'Month', 'min', 90.0, ('Maint',), 'Line + target',
        query='kpi_31', mode='ratio', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-32', 'Maintenance backlog', 'Work orders not completed', 'work orders', 'Month end', 'max', 10.0, ('Maint',), 'Line + target',
        query='kpi_32', mode='count', position='asof', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-33', 'MTTR', 'Total repair hours ÷ breakdowns ended', 'hours', 'Month', 'falling', None, ('Maint', 'Rel'), 'Line',
        query='kpi_22', mode='avg', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-34', 'Emergency maintenance ratio', 'Emergency work orders ÷ work orders with a priority', '%', 'Month', 'falling', None, ('Maint',), 'Line',
        query='kpi_34', mode='ratio', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-35', 'Planned maintenance ratio', 'Labour hours on planned work ÷ all maintenance labour hours', '%', 'Month', 'rising', None, ('Maint',), 'Line',
        query=None, mode=None, position=None, module='engineering', not_measured='Labour hours can be recorded on work orders now; this figure is not worked out from them yet.', note=None, params={}),
    Kpi('KPI-36', 'Repeat maintenance rate', 'Breakdowns within 30 days of an earlier repair of the same failure mode on the same asset ÷ coded breakdowns', '%', 'Month', 'falling', None, ('Maint',), 'Line',
        query='kpi_repeat_failures', mode='ratio', position=None, module='engineering', not_measured=None, note='Breakdowns with the same recorded cause on the same asset within 30 days.', params={'days': 30}),
    Kpi('KPI-37', 'MTBF', 'Operating hours ÷ breakdowns, equipment with an operating calendar', 'hours', 'Month', 'rising', None, ('Rel',), 'Line',
        query='kpi_breakdown_hours', mode='mtbf', position=None, module='engineering', not_measured=None, note='Operating hours are calendar hours less breakdown hours, as no operating calendars are kept yet.', params={}),
    Kpi('KPI-38', 'Inherent availability', 'MTBF ÷ (MTBF + MTTR)', '%', 'Month', 'rising', None, ('Rel',), 'Line',
        query='kpi_breakdown_hours', mode='inherent', position=None, module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-39', 'Failure rate', 'Breakdowns × 1,000 ÷ operating hours', 'per 1,000 h', 'Month', 'falling', None, ('Rel',), 'Line',
        query='kpi_breakdown_hours', mode='failure_rate', position=None, module='engineering', not_measured=None, note='Operating hours are calendar hours less breakdown hours, as no operating calendars are kept yet.', params={}),
    Kpi('KPI-40', 'Downtime rate', 'Breakdown hours ÷ required operating hours', '%', 'Month', 'falling', None, ('Rel',), 'Line',
        query='kpi_breakdown_hours', mode='downtime_rate', position=None, module='engineering', not_measured=None, note='Required hours are calendar hours of GMP-critical equipment in use.', params={}),
    Kpi('KPI-41', 'Repeat deviation rate', 'Repeat events raised ÷ events raised', '%', 'Month', 'falling', None, ('QA',), 'Line',
        query='kpi_07', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-42', 'Overdue critical quality actions', 'Overdue CAPA on critical and major events + overdue critical and major findings + overdue effectiveness checks', 'actions', 'Month end', 'max', 0.0, ('Exec', 'QA'), 'Line + target',
        query='kpi_42', mode='count', position='asof', module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-43', 'Batch yield', 'Average actual yield as a share of theoretical yield', '%', 'Month', 'rising', None, ('Mfg',), 'Line',
        query='kpi_43', mode='avg', position=None, module='production', not_measured=None, note="Theoretical yield is the batch's planned quantity.", params={}),
    Kpi('KPI-44', 'Right-first-time rate', 'Batches released with no deviation and no rework ÷ batches released', '%', 'Month', 'rising', None, ('Mfg',), 'Line',
        query='kpi_44', mode='ratio', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-45', 'Batch cycle time', 'Average hours from batch record issue to production review', 'hours', 'Month', 'falling', None, ('Mfg',), 'Line',
        query='kpi_45', mode='avg', position=None, module='production', not_measured=None, note="From the batch record's issue to its completion.", params={}),
    Kpi('KPI-46', 'Process deviation frequency', 'Quality events raised that are linked to a batch', 'events', 'Month', 'falling', None, ('Mfg',), 'Monthly bars',
        query='kpi_46', mode='count', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-47', 'Equipment utilisation', 'Hours lines were In use on the status board ÷ required operating hours', '%', 'Month', 'rising', None, ('Mfg',), 'Line',
        query=None, mode=None, position=None, module='production', not_measured='A line status board (hours in use) is not kept yet.', note=None, params={}),
    Kpi('KPI-48', 'Laboratory turnaround time', 'Average days from logging a sample to approving its results', 'days', 'Month', 'max', 7.0, ('Lab',), 'Line + target',
        query='kpi_48', mode='avg', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-49', 'On-time testing', 'Samples approved within 7 days ÷ samples approved', '%', 'Month', 'min', 90.0, ('Lab',), 'Line + target',
        query='kpi_48', mode='ratio', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-50', 'OOS frequency', 'Out-of-specification results', 'results', 'Month', 'falling', None, ('Lab',), 'Monthly bars',
        query='kpi_50', mode='count', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-51', 'Repeat-test rate', 'Results that replaced an invalidated first result ÷ results recorded', '%', 'Month', 'falling', None, ('Lab',), 'Line',
        query='kpi_51', mode='ratio', position=None, module='production', not_measured=None, note=None, params={}),
    Kpi('KPI-52', 'Instrument availability', 'Laboratory instruments operational and in calibration ÷ instruments in use', '%', 'Month end', 'rising', None, ('Lab',), 'Line',
        query='kpi_52', mode='ratio', position='live', module='engineering', not_measured=None, note=None, params={}),
    Kpi('KPI-53', 'Validation completion', 'Validation master plan items current or validated ÷ items in the plan', '%', 'Month end', 'min', 100.0, ('Val',), 'Line + target',
        query='kpi_53', mode='ratio', position='live', module='analytics', not_measured=None, note='Items in the validation master plan that are validated and not past their revalidation date.', params={}),
    Kpi('KPI-54', 'Open validation deviations', 'Open quality events from qualification, validation and calibration', 'events', 'Month end', 'max', 2.0, ('Val',), 'Line + target',
        query='kpi_54', mode='count', position='asof', module='quality', not_measured=None, note='Deviations named by calibrations and qualifications that are still open.', params={}),
    Kpi('KPI-55', 'Change-control assessment compliance', 'Change controls approved with every impact review done first ÷ change controls approved', '%', 'Month', 'min', 100.0, ('Val',), 'Line + target',
        query='kpi_55', mode='ratio', position=None, module='quality', not_measured=None, note=None, params={}),
    Kpi('KPI-56', 'Stock accuracy', 'Cycle counts within 0.5% of the system ÷ cycle counts', '%', 'Month', 'min', 98.0, ('WH',), 'Line + target',
        query='kpi_56', mode='ratio', position=None, module='warehouse', not_measured=None, note=None, params={}),
    Kpi('KPI-57', 'Stock near expiry', 'Usable lots expiring within 90 days', 'lots', 'Month end', 'max', 3.0, ('WH',), 'Line + target',
        query='kpi_57', mode='count', position='asof', module='warehouse', not_measured=None, note=None, params={}),
    Kpi('KPI-58', 'Receipt-to-release lead time', 'Average days from goods receipt to QA decision', 'days', 'Month', 'max', 10.0, ('WH',), 'Line + target',
        query='kpi_58', mode='avg', position=None, module='warehouse', not_measured=None, note=None, params={}),
    Kpi('KPI-59', 'On-time, in-full delivery', 'Orders dispatched within 3 days, every line fully allocated ÷ orders dispatched', '%', 'Month', 'min', 95.0, ('WH',), 'Line + target',
        query='kpi_59', mode='ratio', position=None, module='warehouse', not_measured=None, note=None, params={}),
    Kpi('KPI-60', 'Customer returns rate', 'Return authorisations ÷ orders dispatched', '%', 'Month', 'falling', None, ('WH',), 'Line',
        query='kpi_60', mode='ratio', position=None, module='warehouse', not_measured=None, note=None, params={}),
    Kpi('KPI-61', 'Models within their acceptance criteria', 'Models in use, validated, latest monitoring within 45 days and within threshold ÷ models in use', '%', 'Month end', 'min', 100.0, ('AI',), 'Line + target',
        query='kpi_61', mode='ratio', position='live', module='analytics', not_measured=None, note='Models in use, validated, whose monitoring in the last 45 days is within threshold.', params={}),
    Kpi('KPI-62', 'Model drift alerts', 'Drift alerts raised when monitoring passed its threshold', 'alerts', 'Month', 'falling', None, ('AI',), 'Monthly bars',
        query='kpi_62', mode='count', position=None, module='analytics', not_measured=None, note="Monitoring results outside the model's threshold.", params={}),
    Kpi('KPI-63', 'Model outputs overridden by people', 'Outputs a person reviewed and changed ÷ outputs reviewed', '%', 'Month', 'falling', None, ('AI',), 'Line',
        query='kpi_63', mode='ratio', position=None, module='documents', not_measured=None, note='Paper logbook entries whose saved values differ from what the page reader proposed.', params={}),
]}

# The ten dashboards: their headline tiles and charts, as in the plan.
DASHBOARDS: dict[str, dict] = {
    "executive": {"title": "Executive intelligence", "tiles": ["KPI-19", "KPI-44", "KPI-21", "KPI-15", "KPI-18", "KPI-42", "KPI-17", "KPI-09"],
                  "charts": ["KPI-19", "KPI-21", "KPI-44", "KPI-42"]},
    "engineering": {"title": "Engineering and asset health", "tiles": ["KPI-15", "KPI-16", "KPI-01", "KPI-24", "KPI-27", "KPI-28", "KPI-17"],
                    "charts": ["KPI-15", "KPI-16", "KPI-25", "KPI-26"]},
    "maintenance": {"title": "Maintenance operations", "tiles": ["KPI-18", "KPI-31", "KPI-32", "KPI-33", "KPI-22", "KPI-34", "KPI-35"],
                    "charts": ["KPI-31", "KPI-32", "KPI-34", "KPI-33"]},
    "reliability": {"title": "Reliability intelligence", "tiles": ["KPI-37", "KPI-38", "KPI-39", "KPI-40", "KPI-29", "KPI-33"],
                    "charts": ["KPI-37", "KPI-39", "KPI-40", "KPI-29"]},
    "quality": {"title": "Quality assurance", "tiles": ["KPI-19", "KPI-20", "KPI-42", "KPI-04", "KPI-03", "KPI-05", "KPI-06", "KPI-41", "KPI-08",
                                                       "KPI-09", "KPI-12", "KPI-13", "KPI-14"],
                "charts": ["KPI-19", "KPI-08", "KPI-07", "KPI-42"]},
    "manufacturing": {"title": "Manufacturing and batch intelligence", "tiles": ["KPI-44", "KPI-43", "KPI-21", "KPI-45", "KPI-46", "KPI-47"],
                      "charts": ["KPI-21", "KPI-43", "KPI-45", "KPI-46"]},
    "laboratory": {"title": "Laboratory and QC intelligence", "tiles": ["KPI-49", "KPI-48", "KPI-50", "KPI-23", "KPI-51", "KPI-52", "KPI-15"],
                   "charts": ["KPI-48", "KPI-49", "KPI-50", "KPI-23"]},
    "validation": {"title": "Validation and compliance", "tiles": ["KPI-53", "KPI-16", "KPI-01", "KPI-02", "KPI-10", "KPI-11", "KPI-27", "KPI-54",
                                                                   "KPI-55"],
                   "charts": ["KPI-16", "KPI-54", "KPI-55", "KPI-53"]},
    "ai": {"title": "AI and model performance", "tiles": ["KPI-61", "KPI-62", "KPI-63"], "charts": ["KPI-61", "KPI-62", "KPI-63"]},
    "warehouse": {"title": "Warehouse, supply and sales", "tiles": ["KPI-56", "KPI-57", "KPI-58", "KPI-59", "KPI-60", "KPI-12", "KPI-14"],
                  "charts": ["KPI-59", "KPI-58", "KPI-57", "KPI-60"]},
}

