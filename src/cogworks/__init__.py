"""cogworks (V.01).

A framework-agnostic, plug-and-play agentic orchestration pattern.

cogworks is the neutral core: interchangeable components (cogs) assembled by
manifests into one neutral Plan that any runtime can execute.

The runtime is intentionally split into small, swappable components so that a
pattern can be assembled by *adding and removing* pieces via manifests:

    loader        -> reads app.yaml / pattern.yaml / workflow.yaml + schemas
    tool_registry -> registers/looks up tool components by id
    engine        -> resolves a pattern definition into an executable plan
    execution     -> framework-agnostic in-process executor (default runtime)
    langgraph_runtime -> optional adapter that compiles the plan onto LangGraph

Nothing here imports LangGraph at module load time; the adapter is opt-in.
"""

from __future__ import annotations

__version__ = "5.0.0"

# Contracts version negotiated between manifests and the runtime.
CONTRACTS_VERSION = "metadata/v5"

# Public surface. Kept small on purpose — these are the plug points.
__all__ = [
    "__version__",
    "CONTRACTS_VERSION",
]
