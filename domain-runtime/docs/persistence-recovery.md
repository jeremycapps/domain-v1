# Persistence and recovery

The Domain admission database is authoritative for admitted state. LangGraph
checkpoints preserve execution. Local exact-recovery runs use synchronous
durability and a unique thread ID derived from the run.

If Domain admission is ahead of a checkpoint, reproject the admitted frontier.
If a checkpoint contains unadmitted proposals, revalidate them. A converged run
cannot resume in place; replay preserves history and fork creates new identity.

