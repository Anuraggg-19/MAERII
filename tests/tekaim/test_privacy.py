"""Personal details are found however they are typed. All details here are invented."""
import pytest

from app.tekaim.privacy import has_contact, is_personal

PERSON = {"name": "Phoolmati Oraon", "contact": "98765 43210", "village": "Kesarpur", "block": "Lal Tikri", "district": "Sundarpada"}


@pytest.mark.parametrize("text", [
    "Call 9876543210", "Call 98765 43210", "Call 98765-43210", "Call +91 (987) 654.3210", "Call 9 8 7 6 5 4 3 2 1 0",
    "Call 9876\u200b543210", "फ़ोन ९८७६५४३२१०", "Call ９８７６５４３２１０", "Call 98, 76, 54, 32, 10",
    "Call 0651 243 2100", "nine eight seven six five four three two one zero",
    "mail a.b@example.org", "mail person at example dot org", "see www.example.org", "find @sample_person",
    "Phoolmati dries them", "phool-mati dries them", "P h o o l m a t i dries them", "ORAON family method",
    "sold in Kesarpur", "sold in kesar pur", "at Lal-Tikri market", "Ask Shri Ramu", "Dr. Example says so",
    "in Sampletola village", "Weekly market in Sampletola village", "in the village of Exampur",
])
def test_personal_details_are_found(text):
    assert is_personal(text, PERSON, anonymous=False)


@pytest.mark.parametrize("text", [
    "Dry for 4 days, turn twice a day", "₹1,00,000 for 1200 kg in 2025", "Collect from 4 to 7 am, March and April",
    "Rs 80 per kg, 300 for 500 g", "Our village dries them. The village shares a yard", "In village yards, on a mat", "Weekly village market", "Local village traders",
    "फूल को 4 दिन धूप में सुखाते हैं", "Sold in Sundarpada", "Do not use a metal pan",
])
def test_ordinary_answers_are_kept(text):
    assert not is_personal(text, PERSON, anonymous=False)


def test_an_anonymous_contributors_district_is_personal_too():
    assert is_personal("Sold in Sundarpada", PERSON, anonymous=True)


def test_missing_details_do_no_harm():
    assert not is_personal("Dry in shade", {"name": None, "contact": None}, True)
    assert has_contact("98765 43210") and not has_contact("How do I dry it for 3 days?")
