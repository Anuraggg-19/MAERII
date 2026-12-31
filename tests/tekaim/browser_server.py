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



def fake_choose(prompt):
    """Stands in for Gemini: finds everything relevant and tries to add a claim of its own."""
    sources = json.loads(prompt.rsplit("Sources:\n", 1)[1])
    return {"choices": [{"id": s["id"], "topic": "other", "text": "INVENTED CLAIM"} for s in sources]}


# No test ever contacts the real services.
outside.choose = fake_choose
outside.search = lambda query: [
    {"title": "Sample paper", "link": "https://example.org/paper", "site": "example.org", "text": "Mahua flowers are kept in closed bags."}
]



if "demo" in sys.argv:
    from app.tekaim import demo
    from app.tekaim.media import LocalFiles

    for username, role in (("coord", "coordinator"), ("rev", "reviewer")):
        service.create_user(username, "Test " + username, role, "browser-test-pass")
    demo.add_samples(service.store, LocalFiles(service.settings.media_dir), "coord")

uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
