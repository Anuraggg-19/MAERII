"""The real website on in-memory data, for browser tests. Needs no database, keys or network."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(TEKAIM_ENABLED="true", ASSISTANT_ENABLED="false")
media_folder = tempfile.TemporaryDirectory()
os.environ["TEKAIM_MEDIA_DIR"] = media_folder.name

import uvicorn

from app import server
from app.tekaim.accounts import AccountService
from app.tekaim.config import Settings
from app.tekaim.router import get_service
from app.tekaim import outside
from tests.tekaim.memory_store import MATERIALS, MemoryStore

service = AccountService(MemoryStore(), Settings(enabled=True))
service.create_user("admin", "Test Admin", "admin", "browser-test-pass")
server.app.dependency_overrides[get_service] = lambda: service
materials = [{"mfp_id": i, "name": name, "category": "Forest Produce", "msp": 30, "unit": "kg"} for i, name in MATERIALS.items()]
server.list_materials = lambda: materials
server.get_material_detail = lambda i: {"material": next(m for m in materials if m["mfp_id"] == i), "graph": {}}



def fake_write(prompt):
    """Stands in for Gemini: quotes the drying account and the web page, plus one invented claim."""
    sources = json.loads(prompt.rsplit("Sources:\n", 1)[1])
    drying = next((s for s in sources if s["id"][0] == "E" and "Sample drying" in s["text"]), None)
    statement = lambda topic, text, key, quote: {"topic": topic, "text": text, "evidence": [{"id": key, "quote": quote}]}
    result = [
        statement("preservation", "Dried flowers may be kept in closed bags.", "W1", "kept in closed bags"),
        statement("collection", "INVENTED CLAIM", "W1", "words that are not there"),
    ]
    if drying:
        result.append(statement("drying", "The contributor describes a sample way of drying.", drying["id"], "Sample drying"))
    return {"statements": result}


# No test ever contacts the real services.
outside.write = fake_write
outside.search = lambda query: [
    {"title": "Sample paper", "link": "https://example.org/paper", "site": "example.org", "text": "Flowers are kept in closed bags."}
]



def demo_write(prompt):
    """Stands in for Gemini in the demonstration: repeats every source with its own words as the quote."""
    sources = json.loads(prompt.rsplit("Sources:\n", 1)[1])
    topic = lambda text: "drying" if "dry" in text[:18] else "preservation" if "store" in text or "kept" in text else "collection"
    return {"statements": [
        {"topic": topic(s["text"]), "text": s["text"], "evidence": [{"id": s["id"], "quote": s["text"]}]} for s in sources
    ]}


if "demo" in sys.argv:
    from app.tekaim import demo
    from app.tekaim.media import LocalFiles

    outside.write = demo_write
    for username, role in (("coord", "coordinator"), ("rev", "reviewer")):
        service.create_user(username, "Test " + username, role, "browser-test-pass")
    demo.add_samples(service.store, LocalFiles(service.settings.media_dir), "coord")

uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
