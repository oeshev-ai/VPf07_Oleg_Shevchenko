"""Безопасный калькулятор на ast (без eval произвольного кода)."""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

SCHEMA = {
    "type": "function",
    "function": {
        "name": "calculate",
        "description": "Вычислить математическое выражение (арифметика и sqrt/sin/log/...).",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "Выражение, например 2+2*2"},
            },
            "required": ["expression"],
            "additionalProperties": False,
        },
    },
}

_BIN_OPS: dict[type, Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type, Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_FUNCS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "abs": abs,
    "round": round,
}
_NAMES: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


class _UnsafeExpression(ValueError):
    pass


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func = _FUNCS.get(node.func.id)
        if func is None or node.keywords:
            raise _UnsafeExpression("недопустимое выражение")
        args = [_eval_node(arg) for arg in node.args]
        return func(*args)
    if isinstance(node, ast.Name):
        if node.id in _NAMES:
            return _NAMES[node.id]
        if node.id in _FUNCS:
            raise _UnsafeExpression("недопустимое выражение")
        raise _UnsafeExpression("недопустимое выражение")
    raise _UnsafeExpression("недопустимое выражение")


def calculate(expression: str) -> dict[str, Any]:
    """Безопасный разбор выражения через ast."""
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval_node(tree)
    except (
        _UnsafeExpression,
        SyntaxError,
        TypeError,
        ValueError,
        ZeroDivisionError,
        OverflowError,
    ):
        return {"error": "недопустимое выражение"}
    if isinstance(value, bool) or not isinstance(value, int | float):
        return {"error": "недопустимое выражение"}
    return {"result": value}
