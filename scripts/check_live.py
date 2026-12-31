"""Check the live Neo4j database and local data file. Reads only; changes nothing.

Usage (from the project root, with .env in place):
    python scripts/check_live.py

Prints counts and pass/fail lines, never credentials or the database address.
"""
from __future__ import annotations

import json
import logging
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from neo4j import READ_ACCESS

from app import neo4j_client
from app.tekaim.store import CONSTRAINTS

DETAIL_FIELDS = ("sustainability_score", "durability_rating", "strength")
MAHUA = {6: "seed", 25: "flower"}
DATA_FILE = ROOT / "data" / "enriched_mfp_data.json"


def check_database(session) -> list[tuple[str, str]]:
    """Return (level, message) lines; level is OK, WARN or FAIL."""
    lines = []

    def report(good: bool, message: str, bad: str = "FAIL") -> None:
        lines.append(("OK" if good else bad, message))

    rows = [dict(row["m"]) for row in session.run("MATCH (m:Material) RETURN m {.*} AS m")]
    ids = Counter(row.get("mfp_id") for row in rows)
    report(bool(rows), f"{len(rows)} materials found")
    report(max(ids.values(), default=0) <= 1 and None not in ids, "Every material has its own ID")
    names = {row.get("mfp_id"): row.get("name") or "" for row in rows}
    for mfp_id, word in MAHUA.items():
        name = names.get(mfp_id, "missing")
        report("mahua" in name.lower() and word in name.lower(), f"Material {mfp_id} is Mahua {word}: {name}")
    for field in DETAIL_FIELDS:
        filled = sum(row.get(field) is not None for row in rows)
        report(filled == len(rows), f"{field} is filled for {filled} of {len(rows)} materials", "WARN")

    # These are the results the website reuses, so unreadable or empty ones matter.
    tasks, unreadable, empty = Counter(), 0, 0
    for row in session.run("MATCH (r:IntelligenceRun) RETURN r.task AS task, r.payload_json AS payload"):
        tasks[row["task"]] += 1
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            unreadable += 1
            continue
        if row["task"] == "marketing" and not (isinstance(payload, dict) and payload.get("enhancement")):
            empty += 1
    saved = ", ".join(f"{task} {count}" for task, count in sorted(tasks.items(), key=str)) or "none"
    report(bool(tasks), f"Saved results: {saved}", "WARN")
    report(not unreadable, f"{unreadable} saved results cannot be read")
    report(not empty, f"{empty} empty blueprints saved (the app now skips these)", "WARN")

    # Expert knowledge needs unique names that nothing else is using.
    existing = {row["name"]: (row["labelsOrTypes"], row["properties"]) for row in session.run("SHOW CONSTRAINTS")}
    clash = [n for n, (label, key) in CONSTRAINTS.items() if n in existing and existing[n] != ([label], [key])]
    report(not clash, "Expert knowledge can be stored alongside the existing data")
    return lines


def check_data_file(path: Path, database_names: dict[int, str]) -> list[tuple[str, str]]:
    if not path.is_file():
        return [("FAIL", f"data/{path.name} is missing; What to Make and Market Prices need it")]
    try:
        names = {item["mfp_id"]: item.get("name") or "" for item in json.loads(path.read_text(encoding="utf-8"))}
    except (ValueError, TypeError, KeyError):
        return [("FAIL", f"data/{path.name} cannot be read")]
    missing = sorted(set(database_names) - set(names))
    lines = [("FAIL" if missing else "OK", f"Data file has {len(names)} materials; missing IDs: {missing or 'none'}")]
    differ = sorted(i for i in set(names) & set(database_names) if names[i].strip() != database_names[i].strip())
    lines.append(("WARN" if differ else "OK", f"Names that differ from the database, by ID: {differ or 'none'}"))
    return lines


def main() -> int:
    logging.getLogger("neo4j").setLevel(logging.CRITICAL)  # keep the report readable
    try:
        driver = neo4j_client.get_driver()
        driver.verify_connectivity()
        with driver.session(default_access_mode=READ_ACCESS) as session:
            lines = check_database(session)
        materials = neo4j_client.list_materials()
        broken = [m["mfp_id"] for m in materials if m["mfp_id"] in MAHUA and not neo4j_client.get_material_detail(m["mfp_id"])]
        lines.append(("FAIL" if broken else "OK", "The website's own material queries work"))
        lines += check_data_file(DATA_FILE, {m["mfp_id"]: m["name"] or "" for m in materials})
    except Exception as exc:
        print(f"FAIL  Could not finish the check ({type(exc).__name__}). Is the instance running and .env correct?")
        return 1
    finally:
        neo4j_client.close_driver()
    for level, message in lines:
        print(f"{level:<5} {message}")
    failed = sum(level == "FAIL" for level, _ in lines)
    print(f"\n{failed} failed. Nothing in the database was changed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
