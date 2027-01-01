"""The life cycle of a document version.

A company can set its own approval chain in the QMS settings: the review and
approval states then hold as many signed steps as the chain has, each for the
person or role it names (docs.version_step).

draft -> in_review -> in_approval -> approved -> released -> effective -> superseded
                                                                       -> retired
A reviewer, approver or releaser can return the version to draft with a reason.
The author signs when submitting ('authored'); review, approval and release are
each signed by a different person ('reviewed', 'approved', 'released').
Release with a future date waits as 'released' until that date.
"""

from .workflow import Transition, Workflow

DOCUMENT_TYPES = {
    "site_master_file": ("site", "SMF"), "policy": ("site", "POL"), "quality_manual": ("site", "QM"),
    "sop": ("sop_bmr", "SOP"), "bmr": ("sop_bmr", "BMR"),
    "protocol": ("protocols", "PRT"), "specification": ("protocols", "SPEC"),
    "work_instruction": ("protocols", "WI"), "test_procedure": ("protocols", "STP"),
    "form": ("records", "FRM"), "logbook_form": ("records", "LBF"),
    "report": ("protocols", "RPT"), "register": ("records", "REG"),
}

VERSION_WORKFLOW = Workflow(
    name="Document version",
    states=("draft", "in_review", "in_approval", "approved", "released", "effective", "superseded", "retired"),
    initial="draft",
    transitions=(
        Transition("submit", "Submitted for review", ("draft",), "in_review", "docs.author",
                   signature="authored", required_fields=("title", "change_summary")),
        Transition("review", "Reviewed", ("in_review",), "in_approval", "docs.review", signature="reviewed"),
        Transition("approve", "Approved", ("in_approval",), "approved", "docs.approve", signature="approved"),
        Transition("release", "Released for use", ("approved",), "released", "docs.release", signature="released"),
        Transition("return_review", "Returned by the reviewer", ("in_review",), "draft", "docs.review",
                   requires_reason=True),
        Transition("return_approval", "Returned by the approver", ("in_approval",), "draft", "docs.approve",
                   requires_reason=True),
        Transition("return_release", "Returned by quality assurance", ("approved",), "draft", "docs.release",
                   requires_reason=True),
        Transition("retire", "Retired", ("effective",), "retired", "docs.approve", signature="approved",
                   requires_reason=True),
    ),
    locked_states=frozenset({"in_review", "in_approval", "approved", "released", "effective"}),
    final_states=frozenset({"superseded", "retired"}),
)

# Signature meanings a single person may give on one version: only one of these.
STEP_MEANINGS = ("reviewed", "approved", "released")
