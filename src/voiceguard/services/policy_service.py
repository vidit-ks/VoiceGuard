from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from voiceguard.core.exceptions import NotFoundError
from voiceguard.detection.policies_catalog import DEFAULT_POLICIES
from voiceguard.models import Policy


def seed_policies(db: Session) -> list[Policy]:
    """Idempotently ensure default policies exist in the database."""
    existing = {p.code: p for p in db.scalars(select(Policy)).all()}
    created = False

    for spec in DEFAULT_POLICIES:
        if spec.code not in existing:
            policy = Policy(
                code=spec.code,
                name=spec.name,
                description=spec.description,
                category=spec.category,
                severity=spec.severity,
                detection_method=spec.detection_method,
                associated_invariants=spec.associated_invariants,
                enabled=spec.enabled,
                config_json=spec.config_json,
            )
            db.add(policy)
            existing[spec.code] = policy
            created = True

    if created:
        db.commit()

    return list(db.scalars(select(Policy).order_by(Policy.code)).all())


def get_enabled_policy_codes(db: Session) -> dict[str, Policy]:
    policies = db.scalars(select(Policy)).all()
    if not policies:
        policies = seed_policies(db)
    return {p.code: p for p in policies if p.enabled}


def toggle_policy(db: Session, code: str, enabled: bool) -> Policy:
    policy = db.scalar(select(Policy).where(Policy.code == code))
    if not policy:
        raise NotFoundError(f"Policy '{code}' not found")
    policy.enabled = enabled
    db.commit()
    db.refresh(policy)
    return policy
