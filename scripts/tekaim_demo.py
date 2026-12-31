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
from app.tekaim.media import LocalFiles
from app.tekaim.questions import MAHUA_FLOWERS
from app.tekaim.store import Neo4jStore


def rehearse(store, search=outside.search, write=outside.write) -> tuple[str, list[tuple[bool, str]]]:
    """Ask the demonstration question. Returns the answer as text and what was checked."""
    sent, found = [], []

    def recorded_search(query):
        sent.append(query)
        results = search(query)
        found.extend(results)
        return results

    def recorded_write(prompt):
        sent.append(prompt)
        return write(prompt)

    answer = AskService(store, 5, recorded_search, recorded_write).ask(MAHUA_FLOWERS, demo.QUESTION)
    sources = {source["id"]: source for source in answer["sources"]}
    lines, kinds = [f"Question: {demo.QUESTION}"], set()
    for section in answer["sections"]:
        lines.append(f"\n{section['title']}")
        if not section["statements"]:
            lines.append("  Not known yet")
        for statement in section["statements"]:
            kinds.add(statement["kind"])
            credit = "; ".join(
                sources[key].get("credit") or f"{sources[key]['title']} <{sources[key]['link']}>" for key in statement["sources"]
            )
            lines.append(f"  - {statement['text']}\n    [{credit}]")
    everything = json.dumps(answer, ensure_ascii=False) + "".join(sent)
    return "\n".join(lines), [
        (bool(found), "Serper found published sources"),
        (answer["written_by_ai"], "Gemini wrote an answer that passed the checks"),
        ("expert" in kinds, "The answer uses verified local accounts"),
        ("published" in kinds, "The answer uses published sources"),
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
