from __future__ import annotations

from dataclasses import dataclass, field

from domain_runtime.protocol.enums import RoleName
from domain_runtime.protocol.frontier import RunPolicy
from domain_runtime.protocol.proposals import RoleProposal
from domain_runtime.roles.base import RoleContext, RoleFunction
from domain_runtime.storage.base import AdmissionStore


@dataclass(frozen=True)
class DomainRuntimeContext:
    roles: dict[RoleName, RoleFunction]
    role_context: RoleContext
    admission_store: AdmissionStore
    run_policy: RunPolicy
    prepared_operations: dict[str, RoleProposal] = field(default_factory=dict)
