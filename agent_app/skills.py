from __future__ import annotations

import ast
import operator
import re
from datetime import datetime
from typing import Any


class Calculator:
    name = "calculator"
    description = "Safely evaluates basic arithmetic expressions."

    def can_handle(self, prompt: str) -> bool:
        return bool(re.search(r"\b(calculate|compute|what is|what's)\b", prompt, re.I))

    def run(self, prompt: str, **_: Any) -> str:
        match = re.search(r"(?:calculate|compute|what is|what's)\s+(.+)", prompt, re.I)
        if not match:
            raise ValueError("An arithmetic expression is required.")
        expression = match.group(1).rstrip("?.!").replace(" plus ", "+").replace(" minus ", "-")
        expression = expression.replace(" times ", "*").replace(" divided by ", "/")
        tree = ast.parse(expression, mode="eval")
        operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

        def evaluate(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return evaluate(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = evaluate(node.operand)
                return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.BinOp) and type(node.op) in operations:
                return operations[type(node.op)](evaluate(node.left), evaluate(node.right))
            raise ValueError("Only numbers and +, -, *, / are allowed.")

        result = evaluate(tree)
        if not isinstance(result, (int, float)) or result != result or result in (float("inf"), float("-inf")):
            raise ValueError("The result is not finite.")
        return f"{expression.strip()} = {result:g}"


class CurrentTime:
    name = "current-time"
    description = "Reports the current local date and time."

    def can_handle(self, prompt: str) -> bool:
        return bool(re.search(r"\b(current time|what time is it|current date|what is today)\b", prompt, re.I))

    def run(self, prompt: str, **_: Any) -> str:
        now = datetime.now().astimezone()
        return now.isoformat(timespec="seconds") if re.search(r"\b(date|today)\b", prompt, re.I) else now.strftime("%I:%M:%S %p %Z")


class MemorySearch:
    name = "memory-search"
    description = "Searches relevant lessons and interactions stored locally."

    def can_handle(self, prompt: str) -> bool:
        return bool(re.search(r"\b(recall|remember|search memory|what did i (save|tell you|learn))\b", prompt, re.I))

    def run(self, prompt: str, memory: Any = None, **_: Any) -> str:
        query = re.sub(r"\b(recall|remember|search memory|what did i (save|tell you|learn))\b", "", prompt, flags=re.I).strip()
        entries = memory.retrieve(query or prompt, 5) if memory else []
        if not entries:
            return "No relevant local memory was found."
        return "\n".join(f"- [{entry['type']}] {entry.get('lesson') or entry.get('prompt')}" for entry in entries)


class TextAnalysis:
    name = "text-analysis"
    description = "Counts words, characters, and sentences in supplied text."

    def can_handle(self, prompt: str) -> bool:
        return bool(re.search(r"\b(count (words|characters)|analyze (this )?text|text (statistics|stats))\b", prompt, re.I))

    def run(self, prompt: str, **_: Any) -> str:
        match = re.search(r"(?:text|following)[\s:]+([\s\S]+)", prompt, re.I)
        text = match.group(1).strip() if match else re.sub(
            r"\b(count (words|characters)|analyze (this )?text|text (statistics|stats))\b",
            "",
            prompt,
            flags=re.I,
        ).strip()
        if not text:
            raise ValueError("Text to analyze is required.")
        words = len(re.findall(r"\b[\w'-]+\b", text, re.UNICODE))
        sentences = len([part for part in re.split(r"[.!?]+(?=\s|$)", text) if part.strip()])
        return f"Words: {words}\nCharacters: {len(text)}\nSentences: {sentences}"


BUILTIN_SKILLS = [Calculator(), CurrentTime(), MemorySearch(), TextAnalysis()]
