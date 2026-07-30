# Architecture

Domain's work-state graph is three active responsibilities plus one sink. Its
six maintained relations are typed state; they are not LangGraph edges.
LangGraph's control graph starts at Orchestrator, routes to an eligible active
node, and returns to Orchestrator after every active execution.

Roles propose immutable, owned writes. The deterministic Orchestrator validates
and atomically admits them through the Domain admission store. SQLite Domain
state and SQLite LangGraph checkpoints are separate.

