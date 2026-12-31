"""The workflow engine: each record type declares its states and transitions.

A transition names the states it leaves from, the state it reaches, the
permission it needs, the signature meaning it records (if any), whether a
reason is needed and which fields must be filled. ``plan`` checks all of that
and returns what the service must do; the service then writes the status, the
signature and (through the database triggers) the audit trail in one transaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

from .errors import Conflict, Invalid, ReasonRequired
from .policy import Principal, require

SIGNATURE_MEANINGS = ("authored", "reviewed", "approved", "verified", "released", "rejected", "witnessed")


@dataclass(frozen=True)
class Transition:
    name: str
    label: str
    sources: tuple[str, ...]
    target: str
    permission: str
    signature: str | None = None
    requires_reason: bool = False
    required_fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.signature is not None and self.signature not in SIGNATURE_MEANINGS:
            raise ValueError(f"unknown signature meaning {self.signature!r}")


@dataclass(frozen=True)
class TransitionPlan:
    transition: Transition
    from_state: str
    to_state: str
    signature_meaning: str | None
    reason: str | None


@dataclass(frozen=True)
class Workflow:
    name: str
    states: tuple[str, ...]
    initial: str
    transitions: tuple[Transition, ...]
    # States in which the record's content can no longer be edited.
    locked_states: frozenset[str] = field(default_factory=frozenset)
    final_states: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        states = set(self.states)
        if len(states) != len(self.states):
            raise ValueError(f"{self.name}: duplicate states")
        if self.initial not in states:
            raise ValueError(f"{self.name}: initial state {self.initial!r} is not a state")
        names: set[str] = set()
        for t in self.transitions:
            if t.name in names:
                raise ValueError(f"{self.name}: duplicate transition {t.name!r}")
            names.add(t.name)
            if t.target not in states or any(s not in states for s in t.sources):
                raise ValueError(f"{self.name}: transition {t.name!r} uses an unknown state")
            if any(s in self.final_states for s in t.sources):
                raise ValueError(f"{self.name}: transition {t.name!r} leaves a final state")
        for s in self.locked_states | self.final_states:
            if s not in states:
                raise ValueError(f"{self.name}: unknown locked or final state {s!r}")

    def transition(self, name: str) -> Transition:
        for t in self.transitions:
            if t.name == name:
                return t
        raise Invalid(f"Unknown action {name!r} for {self.name}.", code="unknown_transition")

    def available(self, state: str, principal: Principal, department_id: uuid.UUID | None = None) -> list[Transition]:
        from .policy import can
        return [t for t in self.transitions
                if state in t.sources and can(principal, t.permission, department_id)]

    def can_edit(self, state: str) -> bool:
        return state not in self.locked_states and state not in self.final_states

    def plan(
        self,
        *,
        state: str,
        transition_name: str,
        principal: Principal,
        record: Mapping[str, Any],
        reason: str | None = None,
        department_id: uuid.UUID | None = None,
    ) -> TransitionPlan:
        t = self.transition(transition_name)
        if state not in t.sources:
            raise Conflict(f"'{t.label}' is not possible while the record is {state}.",
                           code="transition_not_allowed", details={"state": state, "action": t.name})
        require(principal, t.permission, department_id)
        missing = [f for f in t.required_fields if record.get(f) in (None, "", [], {})]
        if missing:
            raise Invalid("Fill in the required fields first.", code="required_fields",
                          details={"fields": missing})
        clean_reason = reason.strip() if reason else None
        if t.requires_reason and not clean_reason:
            raise ReasonRequired(f"Give a reason for '{t.label}'.")
        return TransitionPlan(t, state, t.target, t.signature, clean_reason)
