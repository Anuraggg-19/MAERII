"""The real website on in-memory data, for browser tests. Needs no database, keys or network."""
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
from tests.tekaim.memory_store import MATERIALS, MemoryStore

service = AccountService(MemoryStore(), Settings(enabled=True))
service.create_user("admin", "Test Admin", "admin", "browser-test-pass")
server.app.dependency_overrides[get_service] = lambda: service
materials = [{"mfp_id": i, "name": name, "category": "Forest Produce", "msp": 30, "unit": "kg"} for i, name in MATERIALS.items()]
server.list_materials = lambda: materials
server.get_material_detail = lambda i: {"material": next(m for m in materials if m["mfp_id"] == i), "graph": {}}

uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
