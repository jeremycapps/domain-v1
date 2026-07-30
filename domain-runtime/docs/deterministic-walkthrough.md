# Deterministic walkthrough

1. Frontier 0 contains only the admitted `start`; Orchestrator schedules Author.
2. Author proposes contract v1 and validation v1 and settles.
3. Orchestrator admits frontier 1 and schedules Implementer.
4. Implementer proposes result v1 and evidence v1 against contract v1.
5. Orchestrator admits frontier 2 and schedules Verifier.
6. Verifier proposes a conforming verdict against all exact dependencies.
7. Orchestrator admits frontier 3, proves convergence, atomically appends one
   `end`, admits one portable snapshot, and routes LangGraph to `END`.

