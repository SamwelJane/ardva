import datetime as dt
import uuid

import pytest

from app.domain import numbering, signatures
from app.domain.errors import Conflict, Forbidden, Invalid, ReasonRequired
from app.domain.policy import Grant, Principal, can, departments_for, require
from app.domain.workflow import Transition, Workflow

QA = uuid.uuid4()
PROD = uuid.uuid4()


def principal(*grants: Grant) -> Principal:
    return Principal(user_id=uuid.uuid4(), tenant_id=uuid.uuid4(), username="jane.doe", full_name="Jane Doe",
                     grants=frozenset(grants), mfa_verified=True)


# ---- policy ----------------------------------------------------------------
def test_unscoped_grant_applies_everywhere():
    p = principal(Grant("audit.read"))
    assert can(p, "audit.read") and can(p, "audit.read", QA)
    assert departments_for(p, "audit.read") is None


def test_department_grant_applies_only_to_that_department():
    p = principal(Grant("doc.edit", QA))
    assert can(p, "doc.edit", QA)
    assert not can(p, "doc.edit", PROD)
    assert not can(p, "doc.edit"), "a company-wide action needs an unscoped grant"
    assert departments_for(p, "doc.edit") == frozenset({QA})
    assert departments_for(p, "other") == frozenset()


def test_require_raises_with_permission_code():
    with pytest.raises(Forbidden) as e:
        require(principal(), "users.manage")
    assert e.value.details == {"permission": "users.manage"}


# ---- workflow --------------------------------------------------------------
def sop_workflow() -> Workflow:
    return Workflow(
        name="SOP",
        states=("draft", "in_review", "approved", "effective", "retired"),
        initial="draft",
        transitions=(
            Transition("submit", "Submit for review", ("draft",), "in_review", "doc.edit",
                       signature="authored", required_fields=("title", "body")),
            Transition("approve", "Approve", ("in_review",), "approved", "doc.approve", signature="approved"),
            Transition("return", "Return to author", ("in_review",), "draft", "doc.approve",
                       requires_reason=True),
            Transition("make_effective", "Make effective", ("approved",), "effective", "doc.approve"),
            Transition("retire", "Retire", ("effective",), "retired", "doc.approve", requires_reason=True),
        ),
        locked_states=frozenset({"in_review", "approved", "effective"}),
        final_states=frozenset({"retired"}),
    )


def test_workflow_happy_path_plan():
    wf = sop_workflow()
    author = principal(Grant("doc.edit", QA))
    plan = wf.plan(state="draft", transition_name="submit", principal=author,
                   record={"title": "Cleaning", "body": "..."}, department_id=QA)
    assert (plan.from_state, plan.to_state, plan.signature_meaning) == ("draft", "in_review", "authored")


def test_workflow_refuses_wrong_state_permission_fields_and_reason():
    wf = sop_workflow()
    author = principal(Grant("doc.edit", QA))
    approver = principal(Grant("doc.approve"))
    with pytest.raises(Conflict):
        wf.plan(state="effective", transition_name="submit", principal=author, record={}, department_id=QA)
    with pytest.raises(Forbidden):
        wf.plan(state="in_review", transition_name="approve", principal=author, record={}, department_id=QA)
    with pytest.raises(Invalid) as e:
        wf.plan(state="draft", transition_name="submit", principal=author, record={"title": "x"}, department_id=QA)
    assert e.value.details["fields"] == ["body"]
    with pytest.raises(ReasonRequired):
        wf.plan(state="in_review", transition_name="return", principal=approver, record={}, reason="  ")
    plan = wf.plan(state="in_review", transition_name="return", principal=approver, record={},
                   reason=" Section 4 unclear ")
    assert plan.reason == "Section 4 unclear"


def test_workflow_lists_only_allowed_actions_and_locks_content():
    wf = sop_workflow()
    approver = principal(Grant("doc.approve"))
    assert [t.name for t in wf.available("in_review", approver)] == ["approve", "return"]
    assert wf.available("in_review", principal(Grant("doc.edit"))) == []
    assert wf.can_edit("draft") and not wf.can_edit("approved") and not wf.can_edit("retired")


def test_workflow_definition_errors_are_caught_at_start_up():
    with pytest.raises(ValueError):
        Workflow("X", ("a",), "b", ())
    with pytest.raises(ValueError):
        Workflow("X", ("a", "b"), "a", (Transition("t", "T", ("a",), "zzz", "p"),))
    with pytest.raises(ValueError):
        Workflow("X", ("a", "b"), "a", (Transition("t", "T", ("b",), "a", "p"),), final_states=frozenset({"b"}))
    with pytest.raises(ValueError):
        Transition("t", "T", ("a",), "b", "p", signature="blessed")


# ---- signatures ------------------------------------------------------------
def test_content_hash_ignores_key_order_and_bookkeeping():
    a = {"title": "Cleaning", "steps": [1, 2], "row_version": 3, "owner": uuid.UUID(int=1)}
    b = {"owner": uuid.UUID(int=1), "steps": [1, 2], "title": "Cleaning", "row_version": 9}
    assert signatures.content_hash(a) == signatures.content_hash(b)
    assert signatures.content_hash(a) != signatures.content_hash({**a, "title": "Cleaning v2"})


def test_content_hash_refuses_naive_timestamps():
    with pytest.raises(ValueError):
        signatures.content_hash({"at": dt.datetime(2027, 1, 1, 10, 0)})


def test_manifestation_shows_name_meaning_time_and_reason():
    text = signatures.manifestation(meaning="approved", signer_name="Jane Doe", signer_username="jane.doe",
                                    signed_at=dt.datetime(2027, 3, 1, 10, 22, tzinfo=dt.timezone.utc),
                                    time_zone="Africa/Nairobi", reason="Content verified")
    assert text == "Approved by Jane Doe (jane.doe) on 2027-03-01 13:22 EAT (10:22 UTC) - Reason: Content verified"


# ---- numbering -------------------------------------------------------------
@pytest.mark.parametrize("pattern,seq,expected", [
    ("DEV-{YYYY}-{SEQ:4}", 7, "DEV-2027-0007"),
    ("{SEQ:3}/{YYYY}", 12345, "12345/2027"),
    ("CC/{YY}{MM}/{SEQ}", 5, "CC/2703/5"),
])
def test_number_format(pattern, seq, expected):
    assert numbering.format_number(pattern, seq, dt.date(2027, 3, 9)) == expected


@pytest.mark.parametrize("bad", ["DEV-{YYYY}", "{SEQ}{SEQ}", "DEV {SEQ}", "DEV-{DATE}-{SEQ}"])
def test_bad_patterns(bad):
    with pytest.raises(Invalid):
        numbering.validate_pattern(bad)
