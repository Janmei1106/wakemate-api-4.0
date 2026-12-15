"""Serialize record writes per owner and commit a receipt with the mutation."""
import hashlib
import json
from typing import Annotated
from uuid import UUID

from fastapi import Header, HTTPException

from app import models


OperationKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


def lock_owner(db, owner):
    if db.query(models.User.user_id).filter_by(user_id=owner).with_for_update().first() is None:
        raise HTTPException(404, "user_not_found")


class RecordWrite:
    def __init__(self, db, owner, key, action, data=None):
        self.db = db
        self.receipt = None
        self.replay = None
        # All writers, including old phones, take the same PostgreSQL row lock
        # before reading active versions. Auth checks run before receipt lookup.
        lock_owner(db, owner)
        if key is None:
            return
        payload = data.model_dump(mode="json") if data is not None else None
        encoded = json.dumps([action, payload], sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        prior = db.get(models.RecordReceipt, (owner, key))
        if prior is not None:
            if prior.fingerprint != digest:
                raise HTTPException(409, "operation_conflict")
            self.replay = {**prior.result, "calculation": {"status": "already_saved"}}
        elif db.get(models.IntakeSubmission, (owner, key)) is not None:
            raise HTTPException(409, "operation_conflict")
        else:
            self.receipt = models.RecordReceipt(
                user_id=owner, operation_id=key, fingerprint=digest,
            )

    def commit(self, **outcome):
        if self.receipt is not None:
            self.receipt.result = {"status": "success", **outcome}
            self.db.add(self.receipt)
        self.db.commit()
