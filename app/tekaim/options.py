"""Fixed choices and the consent statement shown to contributors."""
from __future__ import annotations

from .media import LIMITS, STAGES

CONTRIBUTOR_TYPES = {
    "collector": "Collector or gatherer",
    "artisan": "Artisan or handicraft producer",
    "processor": "Processor",
    "manufacturer": "Maker of value-added products",
    "knowledge_holder": "Traditional knowledge holder",
    "specialist": "Other specialist",
}
LANGUAGES = [
    "Assamese", "Bengali", "Bhili", "Bodo", "English", "Gondi", "Gujarati", "Hindi", "Ho", "Kannada",
    "Khasi", "Kui", "Kurukh", "Malayalam", "Manipuri", "Marathi", "Mizo", "Mundari", "Nepali", "Odia",
    "Punjabi", "Santali", "Tamil", "Telugu", "Urdu", "Other",
]
STATES = [
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
]
AUDIENCES = {
    "internal": "Only the MAERII team",
    "authorised": "The MAERII team and partners it approves",
    "public": "Anyone who uses MAERII",
}
ATTRIBUTIONS = {
    "named": "Use my name",
    "role_place": "Say only my work and state, for example “a collector from Odisha”",
    "anonymous": "Keep me anonymous",
}
METHODS = {
    "self": "I am giving consent myself",
    "verbal": "The contributor agreed verbally",
    "written": "The contributor signed or marked a paper form",
}

# Change the version whenever the wording changes; each consent stores the version agreed to.
# Draft wording: needs review by the project mentors before real contributors use it.
CONSENT_VERSION = "draft-3"
# Versions that explain the outside AI service. Older consent is never used for AI answers.
AI_CONSENT_VERSIONS = {"draft-2", "draft-3"}
CONSENT_STATEMENT = [
    "MAERII would like to record your knowledge about forest produce.",
    "Taking part is your choice. You can skip any question.",
    "You decide who may see what you share and whether your name is used.",
    "A person will review what you share before MAERII uses it.",
    "Your contact details are never published.",
    "If you allow AI answers, the words you make public are sent to an outside AI service (Google Gemini) to help choose what answers a question. "
    "Your name, contact details, village and files are not sent.",
    "MAERII will not use what you share to train AI models.",
    "You can change these choices or withdraw at any time.",
]


def as_dict() -> dict:
    return {
        "contributor_types": CONTRIBUTOR_TYPES, "languages": LANGUAGES, "states": STATES,
        "audiences": AUDIENCES, "attributions": ATTRIBUTIONS, "methods": METHODS,
        "media": {"limits": LIMITS, "stages": STAGES},
        "consent": {"version": CONSENT_VERSION, "statement": CONSENT_STATEMENT},
    }
