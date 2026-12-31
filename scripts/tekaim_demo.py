"""Prepare, rehearse and clean up the Mahua demonstration.

Usage (from the project root, with .env in place):
    python scripts/tekaim_demo.py add --coordinator USERNAME   add 4 made-up sample accounts
    python scripts/tekaim_demo.py ask                          ask the mentors' question for real
    python scripts/tekaim_demo.py remove                       delete the samples

`ask` uses the real Gemini and Serper accounts: up to 3 searches and usually 1 AI request.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.neo4j_client import close_driver
from app.tekaim import demo, outside
from app.tekaim.accounts import AccountError
from app.tekaim.ask import AskService
from app.tekaim.config import Settings
from app.tekaim.evidence import may_use
from app.tekaim.media import LocalFiles
from app.tekaim.questions import MAHUA_FLOWERS
from app.tekaim.store import Neo4jStore


BLOCKED = {"How do I dry Mahua seeds?": "switch", "What is the railway timetable to Delhi?": "outside"}


def rehearse(store, search=outside.search, choose=outside.choose) -> tuple[str, list[tuple[bool, str]]]:
    """Ask the demonstration question. Returns the answer as text and what was checked."""
    sent = []

    def recorded_search(query):
        sent.append(query)
        return search(query)

    def recorded_choose(prompt):
        sent.append(prompt)
        return choose(prompt)

    asker = AskService(store, 5, recorded_search, recorded_choose)
    refused = all(asker.ask(MAHUA_FLOWERS, question).get("reason") == reason for question, reason in BLOCKED.items()) and not sent
    answer = asker.ask(MAHUA_FLOWERS, demo.QUESTION)
    sources = {source["id"]: source for source in answer["sources"]}
    lines, words = [f"Question: {demo.QUESTION}"], {}
    for section in answer["sections"]:
        statements = section["statements"]
        lines.append(f"\n{section['title']}")
        words[section["topic"]] = " ".join(s["text"] for s in statements if s["kind"] == "expert")
        for statement in statements:
            source = sources[statement["source"]]
            credit = source.get("credit") or f"{source['title']} <{source['link']}>"
            lines.append(f"  - \"{statement['text']}\"\n    [{credit}]")
        if section["topic"] in answer["asked_topics"]:
            if not any(s["kind"] == "expert" for s in statements):
                lines.append("  No verified local account yet")
            if not any(s["kind"] == "published" for s in statements):
                failed = answer["published_search"] == "unavailable"
                lines.append("  Published search is not available" if failed else "  No published source found")

    storage = next(s["answers"]["storage"] for s in demo.SAMPLES if not s["verify"])
    approved = any(c["status"] == "verified" and storage in c["answers_json"] and may_use(c, store.get_profile(c["profile_id"]))
                   for c in store.list_submitted(MAHUA_FLOWERS))
    everything = json.dumps(answer, ensure_ascii=False) + "".join(sent)
    expert = [s for s in sources.values() if s["kind"] == "expert"]
    return "\n".join(lines), [
        (refused, "Questions about seeds and railways were stopped without using any service"),
        (answer["published_search"] == "found", "Serper found suitable published sources"),
        (answer["chosen_by_ai"], "Gemini chose the evidence"),
        (answer["asked_topics"] == ["collection", "drying", "preservation"], "Collecting, drying and storing are answered separately"),
        ("4 days" in words["drying"] and "6 days" in words["drying"], "The answer shows both drying methods from the samples"),
        ((storage in words["preservation"]) == approved,
         "The storage sample is used" if approved else "The unverified storage sample is not used"),
        (all(s["sample"] == s["credit"].startswith("Made-up sample") for s in expert), "Samples are labelled as made up"),
        (demo.PRIVATE_MARK not in everything, "Private samples stayed out of the answer and out of what was sent"),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("--coordinator", required=True)
    commands.add_parser("ask")
    commands.add_parser("remove")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # older Windows consoles cannot show every letter
    store, files = Neo4jStore(), LocalFiles(Settings().media_dir)
    try:
        if args.command == "add":
            count = demo.add_samples(store, files, args.coordinator)
            print(f"{count} made-up sample accounts added: 3 verified, 1 waiting for review.")
        elif args.command == "remove":
            print(f"{demo.remove_samples(store, files)} sample accounts removed. Real records were not touched.")
        else:
            text, results = rehearse(store)
            print(text + "\n")
            for good, message in results:
                print(f"{'OK' if good else 'FAIL':<5} {message}")
            return 0 if all(good for good, _ in results) else 1
        return 0
    except AccountError as exc:
        print(f"Not done: {exc}")
        return 1
    except Exception as exc:
        print(f"Could not finish ({type(exc).__name__}). Is the Aura instance running and .env correct?")
        return 1
    finally:
        close_driver()


if __name__ == "__main__":
    raise SystemExit(main())
