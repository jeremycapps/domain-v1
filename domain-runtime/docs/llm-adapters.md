# Optional model adapters

Model-backed roles are optional implementations of the same `RoleFunction`
boundary. They return one structured proposal, retain raw provider output
outside canonical state, use bounded retries, and pass the same ownership,
dependency, version, and admission checks. They never decide convergence.

