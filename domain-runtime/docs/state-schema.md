# State schema

`DomainFrontier` contains run identity, canonical policy, cycle and event
ordinals, exactly six `RelationHeads`, current verdict, append-only objects and
events, unresolved signals/escalation, derived staleness, status, and a
canonical SHA-256 hash.

Artifacts are immutable `(object_id, kind, version, content_hash)` references
plus producer, cycle, exact dependencies, and validated JSON payload.

