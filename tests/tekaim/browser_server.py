"""The real website on in-memory data, for browser tests. Needs no database, keys or network."""
import json
import os
import sys
import tempfile
from dataclasses import replace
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

service = AccountService(MemoryStore(), Settings(enabled=True, offline="offline" in sys.argv))
service.create_user("admin", "Test Admin", "admin", "browser-test-pass")
server.app.dependency_overrides[get_service] = lambda: service
materials = [{"mfp_id": i, "name": name, "category": "Forest Produce", "msp": 30, "unit": "kg"} for i, name in MATERIALS.items()]
server.list_materials = lambda: materials
server.get_material_detail = lambda i: {"material": next(m for m in materials if m["mfp_id"] == i), "graph": {}}

# What the two existing engines saved long ago. The local knowledge must appear next to it.
server.get_product_categories = lambda i, refresh=False: {
    "status": "complete", "mfp_id": i, "cached": True, "elapsed_seconds": 0, "product_categories": [
        {"category_name": "Food", "products": [
            {"name": name, "difficulty": "Easy", "market_potential": "medium", "required_skills": ["Cooking"],
             "manufacturing_process": ["Clean", "Mix", "Pack"]} for name in ("Mahua Flower Laddu", "Mahua Jam")
        ]},
    ],
}
server.analyze_market_realtime = lambda i: {
    "status": "complete", "mfp_id": i, "products_found": 1, "products_matched": 1, "market_summary": {"demand_score": 0.42},
    **dict.fromkeys(("top_products", "all_products"), [
        {"title": "Mahua sweets 500 g", "price": 300, "product_type": "derived", "is_matched": True},
    ]),
}


def fake_choose(prompt):
    """Stands in for Gemini: finds everything relevant and tries to add a claim of its own."""
    sources = json.loads(prompt.rsplit("Sources:\n", 1)[1])
    return {"choices": [{"id": s["id"], "topic": topic, "text": "INVENTED CLAIM"}
                        for s in sources for topic in s.get("topics", ["other"])]}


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

if "statements" in sys.argv:
    # Two made-up accounts with two prices each. An old report names only "Price" in the second one.
    from app.tekaim import demo
    from app.tekaim.media import LocalFiles
    from app.tekaim.reviews import ReviewService

    for username, role in (("coord", "coordinator"), ("rev", "reviewer")):
        service.create_user(username, "Test " + username, role, "browser-test-pass")
    reviews = ReviewService(service.store, LocalFiles(service.settings.media_dir))
    for number, amounts in enumerate(((80, 120), (60, 65)), 1):
        demo._add(reviews, service.store.get_user("coord"), {**demo.SAMPLES[0], "name": f"Sample person {number} (not real)", "answers": {"prices": [
            {"sold": "Dried flowers", "amount": amount, "basis": "1/2 kg", "place": "Weekly market", "period": "May"} for amount in amounts
        ]}})
    at = "2026-01-01T00:00:00+00:00"
    service.store.create_feedback({
        "feedback_id": "old", "kind": "interpretation", "comment": "An old report", "mfp_id": 25, "topic": "market",
        "target_kind": "expert", "contribution_id": list(service.store.contributions)[1], "version": 1, "label": "Price",
        "status": "resolved", "outcome": "excluded", "by_user_id": "someone", "by_role": "expert", "created_at": at, "updated_at": at,
    }, {"event_id": "old", "action": "report", "note": "", "by_user_id": "someone", "by": "someone", "by_role": "expert", "at": at})

if "offline" in sys.argv:
    from app.tekaim import options, questions

    for username, role in (("coord", "coordinator"), ("coord2", "coordinator"), ("rev", "reviewer")):
        service.create_user(username, "Test " + username, role, "browser-test-pass")

    # Lets the test change the rules while a device is away, and count what arrived.
    @server.app.post("/test/rules")
    def change_rules(consent: str = "", questionnaire: str = "", offline: bool = True):
        service.settings = replace(service.settings, offline=offline)
        options.CONSENT_VERSION = consent or options.CONSENT_VERSION
        questions.QUESTIONNAIRE_VERSION = questionnaire or questions.QUESTIONNAIRE_VERSION
        from app.tekaim import router
        router.QUESTIONNAIRE_VERSION = questions.QUESTIONNAIRE_VERSION

    @server.app.get("/test/records")
    def records():
        store = service.store
        return {
            "profiles": len(store.profiles), "media": len(store.media),
            "contributions": [
                {"status": c["status"], "answers": json.loads(c["answers_json"])} for c in store.contributions.values()
            ],
        }

uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
