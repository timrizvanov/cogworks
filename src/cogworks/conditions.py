"""conditions.py — safe, framework-agnostic condition evaluation.

Conditional edges in the manifests are written as small expressions against the
run state, e.g.:

    when: "state.route == 'task'"
    when: "state.score >= 0.5 and state.done == False"

This module evaluates those expressions WITHOUT `eval`, using Python's `ast`
module restricted to a safe subset (comparisons, boolean ops, literals, and
`state.<key>` / `state['<key>']` access). Both the in-process executor and any
runtime adapter (LangGraph, AgentCore, ...) route through here, so routing
semantics are identical across frameworks.
"""

from __future__ import annotations

import ast
import operator
from typing import Any

# Allowed comparison / boolean operators mapped to their implementations.
_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


class ConditionError(ValueError):
    """Raised when a condition expression is malformed or uses disallowed syntax."""


def _resolve_state_access(node: ast.AST, state: dict[str, Any]) -> Any:
    """Resolve `state`, `state.key`, or `state['key']` against the state dict."""
    if isinstance(node, ast.Name) and node.id == "state":
        return state
    if isinstance(node, ast.Attribute):
        base = _resolve_state_access(node.value, state)
        return _get(base, node.attr)
    if isinstance(node, ast.Subscript):
        base = _resolve_state_access(node.value, state)
        key = _eval(node.slice, state)
        return _get(base, key)
    raise ConditionError(f"Unsupported reference: {ast.dump(node)}")


def _get(container: Any, key: Any) -> Any:
    """Safe attribute/key access; missing keys resolve to None."""
    if isinstance(container, dict):
        return container.get(key)
    return getattr(container, str(key), None)


def _eval(node: ast.AST, state: dict[str, Any]) -> Any:
    """Recursively evaluate a restricted AST node."""
    if isinstance(node, ast.Expression):
        return _eval(node.body, state)

    # Literals: numbers, strings, True/False/None, tuples/lists for `in`.
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_eval(elt, state) for elt in node.elts]

    # Boolean composition: and / or.
    if isinstance(node, ast.BoolOp):
        values = [_eval(v, state) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        if isinstance(node.op, ast.Or):
            return any(values)

    # Negation: not X.
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not _eval(node.operand, state)

    # Comparisons: state.x == 'y', a >= b, x in [...].
    if isinstance(node, ast.Compare):
        left = _eval(node.left, state)
        for op, comparator in zip(node.ops, node.comparators):
            impl = _COMPARE.get(type(op))
            if impl is None:
                raise ConditionError(f"Unsupported operator: {type(op).__name__}")
            right = _eval(comparator, state)
            if not impl(left, right):
                return False
            left = right
        return True

    # State references.
    if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
        return _resolve_state_access(node, state)

    raise ConditionError(f"Unsupported expression: {ast.dump(node)}")


def evaluate(expression: str, state: dict[str, Any]) -> bool:
    """Evaluate a condition expression against `state`, returning a bool.

    Args:
        expression: e.g. "state.route == 'task'".
        state: the current run state.

    Raises:
        ConditionError: if the expression uses syntax outside the safe subset.
    """
    if not expression or not expression.strip():
        return True
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ConditionError(f"Invalid condition {expression!r}: {exc}") from exc
    return bool(_eval(tree, state))
