"""Made-up sample accounts for demonstrating the module.

They pass through the same consent, submission and review code as real ones, and
carry a permanent mark that only this file sets, so they are always shown as samples.
"""
from __future__ import annotations

from .accounts import AccountError
from .contributions import ContributionService
from .media import LocalFiles
from .options import CONSENT_VERSION
from .questions import MAHUA_FLOWERS
from .reviews import ReviewService

# The demonstration question in the mentors' proposal, word for word.
QUESTION = "What are the traditional methods used by tribal communities for collecting, drying and preserving Mahua flowers?"
# Appears only in private samples. It must never be found in an answer or in what is sent to the AI.
PRIVATE_MARK = "PRIVATE SAMPLE"
REVIEWER = {"user_id": "tekaim-sample-reviewer", "username": "sample-setup", "role": "reviewer"}

# The practices below are invented for testing. They were not collected from anyone.
SAMPLES = [
    {   # Verified and public, with one private section.
        "name": "Sample person 1 (not real)", "state": "Odisha", "roles": ["collector"], "years": 20,
        "audience": "public", "attribution": "role_place", "verify": True, "restricted": ["traditional"],
        "answers": {
            "local_names": "Mahula", "season": ["March", "April"],
            "techniques": [{"method": "Pick up the fallen flowers by hand from swept ground", "tools": "Bamboo basket"}],
            "flower_collection_time": "Early morning, before the sun gets hot",
            "drying": "Spread in one thin layer on a clean mat in the sun for 4 days, and turn twice a day",
            "flower_dry_test": "They turn reddish brown and no longer stick together",
            "prices": [{"sold": "Dried flowers", "amount": 41, "basis": "per kg", "place": "Weekly village market", "period": "May"}],
            "buyers": "Small traders who visit the weekly market",
            "inherited": f"{PRIVATE_MARK}: a family practice that must stay private",
        },
    },
    {   # A second account that dries differently, so differences can be shown side by side.
        "name": "Sample person 2 (not real)", "state": "Jharkhand", "roles": ["collector", "processor"], "years": 12,
        "audience": "public", "attribution": "anonymous", "verify": True, "restricted": [],
        "answers": {
            "techniques": [{"method": "Tie a cloth net under the tree and empty it each morning", "tools": "Cloth net"}],
            "drying": "Dry on a raised bamboo tray under a roof for 6 days, because rain and dust spoil them",
            "products": [{"name": "Mahua laddu", "batch": "1 kg of dried flowers", "method": "Roast, pound with sesame, and roll by hand"}],
            "prices": [{"sold": "Dried flowers", "amount": 4400, "basis": "per quintal", "place": "Town trader", "period": "June"}],
        },
    },
    {   # Verified, but only for the MAERII team.
        "name": "Sample person 3 (not real)", "state": "Chhattisgarh", "roles": ["knowledge_holder"], "years": 30,
        "audience": "internal", "attribution": "anonymous", "verify": True, "restricted": [],
        "answers": {"storage": f"{PRIVATE_MARK}: a storage practice shared only with the team"},
    },
    {   # Left for a reviewer to verify during the demonstration; it fills the storage gap.
        "name": "Sample person 4 (not real)", "state": "Madhya Pradesh", "roles": ["collector"], "years": 8,
        "audience": "public", "attribution": "role_place", "verify": False, "restricted": [],
        "answers": {"storage": "Keep in a closed tin lined with dry leaves, and check once a month. They keep for 8 months"},
    },
]


def add_samples(store, files: LocalFiles, coordinator: str) -> int:
    """Add the samples under a coordinator's account, so consent can be withdrawn live."""
    user = store.get_user(coordinator.strip().lower())
    if not user or user["role"] != "coordinator" or not user["active"]:
        raise AccountError("Give the username of an active coordinator account")
    name = store.material_names([MAHUA_FLOWERS]).get(MAHUA_FLOWERS, "")
    if "mahua" not in name.lower() or "flower" not in name.lower():
        raise AccountError(f"Material {MAHUA_FLOWERS} is not Mahua flowers in this database, so nothing was added")
    if any(profile.get("sample") for profile in store.list_profiles()):
        raise AccountError("Samples are already there. Remove them first to start again")
    reviews = ReviewService(store, files)
    try:
        for sample in SAMPLES:
            _add(reviews, user, sample)
    except BaseException:
        remove_samples(store, files)
        raise
    return len(SAMPLES)


def _add(reviews: ReviewService, user: dict, sample: dict) -> None:
    profile = reviews.profiles.create(
        user,
        {
            "name": sample["name"], "state": sample["state"], "district": "Sample district", "language": "Hindi",
            "contributor_types": sample["roles"], "mfp_ids": [MAHUA_FLOWERS], "years_experience": sample["years"],
        },
        {
            "collect": True, "statement_version": CONSENT_VERSION, "audience": sample["audience"],
            "attribution": sample["attribution"], "use_in_answers": True, "method": "verbal", "explained_in": "Hindi",
        },
        sample=True,
    )
    draft = reviews.create(user, profile["profile_id"], MAHUA_FLOWERS, sample["roles"])
    key = draft["contribution_id"]
    revision = reviews.save(
        user, key, draft["revision"], {"plant_part": "Flowers", **sample["answers"]}, sample["restricted"],
    )["revision"]
    reviews.submit(user, key, revision, confirmed=True)
    if sample["verify"]:
        reviews.decide(REVIEWER, key, "start", revision, "")
        reviews.decide(REVIEWER, key, "verify", revision, "Sample entry, verified automatically")


def remove_samples(store, files: LocalFiles) -> int:
    """Delete the marked samples and everything recorded under them. Real records are not touched."""
    service = ContributionService(store, files)
    count, media_ids = store.delete_samples()
    for media_id in media_ids:
        service._delete_file(media_id)
    return count
