"""Provider-neutral deterministic Domain convergence runtime."""

from domain_runtime.kernel.convergence import evaluate_convergence
from domain_runtime.protocol.canonical import canonicalize, content_hash, verify_hash
from domain_runtime.protocol.frontier import DomainFrontier

__all__ = [
    "DomainFrontier",
    "canonicalize",
    "content_hash",
    "evaluate_convergence",
    "verify_hash",
]

__version__ = "0.1.0"

