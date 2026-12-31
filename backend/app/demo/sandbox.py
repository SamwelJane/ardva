"""The training and sandbox company: a labelled demo company where the pilot client's people learn and try the
system before go-live, with the 12-month demo history and one training account per standard role.

  1. Ardva staff provision the company in the platform console like any other, marked as a demo company and
     named "... (training)"; the administrator's temporary password is shown once there;
  2. the administrator signs in, sets a password and the authenticator, and switches modules on with a signature,
     as in any company (nothing here signs in anyone's name);
  3. python -m app.cli training-accounts --tenant TRAIN --user admin.train
     makes one account per standard role of the modules switched on, in the administrator's name, each with a
     temporary password changed at first sign-in, and prints them once;
  4. python -m app.cli demo-history --tenant TRAIN --user admin.train
     loads the history (app/demo/history.py).
"""

from __future__ import annotations

from typing import Any

from app.db.base import Db
from app.domain.policy import Grant, Principal
from app.services.admin import UserService

TRAINEE_PREFIX = "trainee."


def principal_for(db: Db, tenant_id: Any, user_id: Any) -> Principal:
    u = db.must("get_user", user_id=user_id)
    grants = frozenset(Grant(r["permission"], r["department_id"]) for r in db.all("grants_for_user", user_id=user_id))
    return Principal(user_id=user_id, tenant_id=tenant_id, username=u["username"], full_name=u["full_name"], grants=grants)


def training_accounts(db: Db, users: UserService, admin: Principal) -> list[dict]:
    """One trainee per standard role of the modules switched on; existing trainees are left as they are."""
    if not db.scalar("company_is_demo"):
        raise RuntimeError("Training accounts are made only in a demo company.")
    existing = {u["username"] for u in db.all("list_users", search=TRAINEE_PREFIX, status=None, limit=1000, offset=0)}
    made = []
    for role in db.all("list_roles"):
        if not role["is_system"] or role["code"] in ("staff", "company_admin") or not role["active"]:
            continue
        username = f"{TRAINEE_PREFIX}{role['code'].replace('_', '.')}"
        if username in existing:
            continue
        db.set_reason("Training account for the pilot")
        out = users.create(db, admin, username=username, full_name=f"Trainee, {role['name']} (demo)", email=None, job_title="Trainee",
                           department_id=None, role_ids=[role["id"]])
        db.set_reason(None)
        made.append({"username": username, "role": role["name"], "temporary_password": out["temporary_password"]})
    return made
