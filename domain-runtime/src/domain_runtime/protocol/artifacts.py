from __future__ import annotations

from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from domain_runtime.protocol.canonical import (
    content_hash,
    decode_typed_json,
    encode_typed_json,
)
from domain_runtime.protocol.enums import ArtifactKind, RoleName

JsonValue = Any


class ArtifactRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: str = Field(min_length=1)
    kind: ArtifactKind
    version: int = Field(gt=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class VersionedArtifact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: ArtifactRef
    producing_role: RoleName
    producing_cycle: int = Field(ge=0)
    dependencies: tuple[ArtifactRef, ...] = ()
    payload: JsonValue

    @field_validator("payload", mode="before")
    @classmethod
    def decode_exact_payload(cls, value: JsonValue) -> JsonValue:
        return decode_typed_json(value)

    @field_serializer("payload", when_used="json")
    def encode_exact_payload(self, value: JsonValue) -> JsonValue:
        return encode_typed_json(value)

    def hash_envelope(self) -> dict[str, Any]:
        return {
            "object_id": self.ref.object_id,
            "kind": self.ref.kind,
            "version": self.ref.version,
            "producing_role": self.producing_role,
            "producing_cycle": self.producing_cycle,
            "dependencies": self.dependencies,
            "payload": self.payload,
        }

    @model_validator(mode="after")
    def validate_content_hash(self) -> "VersionedArtifact":
        actual = content_hash(self.hash_envelope())
        if self.ref.content_hash != actual:
            raise ValueError(
                f"artifact content hash mismatch: expected {self.ref.content_hash}, got {actual}"
            )
        return self

    @classmethod
    def create(
        cls,
        *,
        object_id: str,
        kind: ArtifactKind,
        version: int,
        producing_role: RoleName,
        producing_cycle: int,
        dependencies: tuple[ArtifactRef, ...] = (),
        payload: JsonValue,
    ) -> "VersionedArtifact":
        envelope = {
            "object_id": object_id,
            "kind": kind,
            "version": version,
            "producing_role": producing_role,
            "producing_cycle": producing_cycle,
            "dependencies": dependencies,
            "payload": payload,
        }
        return cls(
            ref=ArtifactRef(
                object_id=object_id,
                kind=kind,
                version=version,
                content_hash=content_hash(envelope),
            ),
            producing_role=producing_role,
            producing_cycle=producing_cycle,
            dependencies=dependencies,
            payload=payload,
        )
