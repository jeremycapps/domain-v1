# Role authoring

A role implements `RoleFunction.propose(frontier, context) -> RoleProposal`.
The frontier is read-only. Author owns contract and validation; Implementer
owns result and evidence; Verifier owns verdict. No active role can admit
events, route another role, write run status, create snapshots, or emit `end`.

External effects must use the proposal's deterministic idempotency identity.

