from __future__ import annotations

import os
import re
from typing import Any, Callable

from .memory import LocalMemory
from .knowledge import KnowledgeStore

DEFAULT_SYSTEM_PROMPT = (
    "You are a local, evidence-first AI agent. Answer directly and concisely. "
    "Distinguish facts, assumptions, and uncertainty. Do not invent sources, citations, "
    "actions, observations, or capabilities. If evidence is insufficient, say so."
    " Prefer verified details over impressive wording; remove filler, repetition, and generic advice."
)


class Agent:
    def __init__(
        self,
        memory: LocalMemory,
        provider_factory: Callable[[], Any] | None = None,
        system_prompt: str | None = None,
        skills: list[Any] | None = None,
        knowledge: KnowledgeStore | None = None,
    ) -> None:
        self.memory = memory
        self.provider_factory = provider_factory
        self.system_prompt = system_prompt or os.getenv("AI_AGENT_SYSTEM_PROMPT", DEFAULT_SYSTEM_PROMPT)
        self.skills = skills or []
        self.knowledge = knowledge

    def ask(self, prompt: str) -> dict[str, Any]:
        for skill in self.skills:
            if skill.can_handle(prompt):
                result = skill.run(prompt, memory=self.memory)
                interaction = self.memory.remember(type_="skill", prompt=prompt, response=result, source=skill.name)
                return {"response": result, "interaction_id": interaction["id"], "skill": skill.name}

        relevant = self.memory.retrieve(prompt)
        memory_context = "\n".join(
            f"- [{entry['type']}] {entry.get('lesson') or entry.get('prompt')}\n  {entry.get('response', '')}"
            for entry in relevant
        ) or "No relevant memory."
        knowledge_context = ""
        knowledge_hits: list[dict[str, Any]] = []
        if self.knowledge:
            knowledge_hits = self.knowledge.search(prompt, 5)
            knowledge_context = "\n".join(
                f"- [{hit['source_name']}#{hit['chunk_index'] + 1}] {hit['text']}"
                for hit in knowledge_hits
            )
        if knowledge_hits:
            memory_context += "\n\nRetrieved knowledge sources:\n" + knowledge_context
        recent = self.memory.recent("interaction", 4)
        recent_context = "\n\n".join(f"User: {entry['prompt']}\nAssistant: {entry['response']}" for entry in recent) or "No recent conversation."
        if not self.provider_factory:
            raise ValueError("No AI provider is configured.")
        messages = [
            {"role": "system", "content": f"{self.system_prompt}\n\nRelevant local memory and knowledge:\n{memory_context}\n\nRecent conversation:\n{recent_context}\n\nWhen using retrieved knowledge, cite source name and chunk number; say when evidence is insufficient."},
            {"role": "user", "content": prompt},
        ]
        provider = self.provider_factory()
        response = provider.chat(messages)
        interaction = self.memory.remember(
            type_="interaction",
            prompt=prompt,
            response=response,
            source="local-agent",
            provider=getattr(provider, "model", "unknown"),
            model=getattr(provider, "model", "unknown"),
        )
        candidates = self._extract_memory_candidates(prompt)
        for candidate in candidates:
            self.memory.remember(
                type_="lesson",
                lesson=candidate,
                source="conversation-analysis",
                score=1,
                scope="long",
            )
            self.memory._event("candidate_memory", interaction["id"], "explicit durable preference", candidate[:500])
        if not relevant and not knowledge_hits:
            self.memory._event("knowledge_gap", interaction["id"], "no relevant retrieved context", prompt[:500])
        return {
            "response": response,
            "interaction_id": interaction["id"],
            "knowledge_sources": [
                {"name": hit["source_name"], "chunk": hit["chunk_index"] + 1, "score": hit["score"]}
                for hit in knowledge_hits
            ],
            "learning": {
                "new_candidates": len(candidates),
                "memory_hits": len(relevant),
                "knowledge_hits": len(knowledge_hits),
            },
        }

    @staticmethod
    def _extract_memory_candidates(prompt: str) -> list[str]:
        text = prompt.strip()
        if len(text) < 12 or len(text) > 1200:
            return []
        patterns = [
            r"\bremember (?:that )?(.+)",
            r"\bmy (?:name|preference|role|timezone|language) (?:is|are) (.+)",
            r"\balways (.+)",
            r"\bprefer(?:red)? (.+)",
        ]
        candidates = []
        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match:
                candidate = match.group(1).strip().rstrip(".")
                if len(candidate) >= 6:
                    candidates.append(candidate)
        return candidates[:3]
