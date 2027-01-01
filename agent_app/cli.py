from __future__ import annotations

import argparse

from .agent import Agent
from .memory import LocalMemory
from .provider import Provider
from .skills import BUILTIN_SKILLS


def main() -> None:
    parser = argparse.ArgumentParser(description="Local continuously learning AI agent")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("skills")
    subparsers.add_parser("memory")
    subparsers.add_parser("consolidate")
    subparsers.add_parser("clear")
    learn = subparsers.add_parser("learn")
    learn.add_argument("lesson")
    learn.add_argument("source", nargs="?", default="user")
    feedback = subparsers.add_parser("feedback")
    feedback.add_argument("id")
    feedback.add_argument("rating", choices=["positive", "negative", "neutral"])
    feedback.add_argument("note", nargs="?", default="")
    parser.add_argument("prompt", nargs="*", help="Ask the agent")
    args = parser.parse_args()

    memory = LocalMemory()
    memory.load()
    if args.command == "skills":
        print("\n".join(f"- {skill.name}: {skill.description}" for skill in BUILTIN_SKILLS))
    elif args.command == "memory":
        print(memory.entries)
    elif args.command == "consolidate":
        print(f"Memory consolidated: {memory.consolidate()} entries.")
    elif args.command == "clear":
        memory.clear()
        print("All local memory deleted.")
    elif args.command == "learn":
        entry = memory.remember(type_="lesson", lesson=args.lesson, source=args.source, score=1)
        print(f"Lesson saved: {entry['id']}")
    elif args.command == "feedback":
        memory.feedback(args.id, args.rating, args.note)
        print("Feedback saved.")
    else:
        prompt = " ".join(args.prompt).strip()
        if not prompt:
            parser.print_help()
            return
        result = Agent(memory, provider_factory=Provider, skills=BUILTIN_SKILLS).ask(prompt)
        print(result["response"])
        print(f"\nInteraction ID: {result['interaction_id']}")


if __name__ == "__main__":
    main()
