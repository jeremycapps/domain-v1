from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, field_validator

ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,199}$")


class RunIdentity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str
    process_id: str
    run_id: str
    branch_id: str
    parent_run_id: str | None = None
    parent_snapshot_id: str | None = None

    @field_validator(
        "program_id",
        "process_id",
        "run_id",
        "branch_id",
        "parent_run_id",
        "parent_snapshot_id",
    )
    @classmethod
    def validate_id(cls, value: str | None) -> str | None:
        if value is not None and not ID_PATTERN.fullmatch(value):
            raise ValueError("identity must be stable, nonempty, and portable")
        return value

    @property
    def thread_id(self) -> str:
        return f"domain:{self.run_id}"[:240]

