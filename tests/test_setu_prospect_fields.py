"""
A lead can hold a sales prospect, not only a LinkedIn engager.
=============================================================

Inox Hydra is being pointed at selling a product (Setu Solutions) through the
same studio, so a lead now has to keep what a sales prospect leaves: a phone and
an email to reach them on, the town they are in, what their business sells,
which offering they asked about, how they got in touch and when to call. These
were added as plain, optional columns (migration 44), so nothing a LinkedIn
capture already stores changes and nothing is forced on an older row.

The columns are generic on purpose: the studio is sold to other creators, so the
product names (OmniLead AI, Invoice AI) are values a creator's data carries, not
anything fixed in the schema. These tests cover the migration, that add_lead and
the export carry the fields, the booking-message reader, and the two routes.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "studio", "backend")))

from fastapi.testclient import TestClient  # noqa: E402

import app as app_module  # noqa: E402
from database import get_db  # noqa: E402
from leads import add_lead, list_leads, parse_booking_message, parse_leads_csv, export_leads_csv  # noqa: E402

client = TestClient(app_module.app)

PREFIX = "setuproz-"
MARKER_CO = "SetuProzTestCo"
PROSPECT_COLUMNS = {"phone", "email", "city", "industry", "interest", "source", "contact_channel", "preferred_time"}


def _cleanup():
    conn = get_db()
    try:
        conn.execute("DELETE FROM leads WHERE id LIKE ?", (PREFIX + "%",))
        conn.execute("DELETE FROM leads WHERE company = ?", (MARKER_CO,))
        conn.commit()
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def clean():
    _cleanup()
    yield
    _cleanup()


def _lead(lead_id):
    return next((l for l in list_leads() if l["id"] == lead_id), None)


# ---------------------------------------------------------------------------
# Migration 44
# ---------------------------------------------------------------------------

def test_leads_table_has_the_prospect_columns():
    conn = get_db()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(leads)").fetchall()}
    finally:
        conn.close()
    assert PROSPECT_COLUMNS <= cols, f"missing: {PROSPECT_COLUMNS - cols}"


# ---------------------------------------------------------------------------
# add_lead carries the fields; a LinkedIn lead leaves them unset
# ---------------------------------------------------------------------------

def test_add_lead_saves_the_prospect_fields_and_folds_case():
    result = add_lead({
        "id": PREFIX + "a1", "name": "Test Prospect", "company": MARKER_CO,
        "phone": "+91 91739 57220", "email": "X@Example.COM", "city": "Ahmedabad",
        "industry": "pipes and fittings", "interest": "Invoice AI",
        "source": "Manual", "contact_channel": "WhatsApp", "preferred_time": "Morning, 10 to 1",
    })
    assert result["status"] == "success"
    lead = _lead(PREFIX + "a1")
    assert lead["phone"] == "+91 91739 57220"
    assert lead["email"] == "x@example.com"          # email is folded
    assert lead["city"] == "Ahmedabad"
    assert lead["industry"] == "pipes and fittings"
    assert lead["interest"] == "Invoice AI"          # kept as the creator's own word
    assert lead["source"] == "manual"                # source is folded
    assert lead["contact_channel"] == "whatsapp"     # channel is folded
    assert lead["preferred_time"] == "Morning, 10 to 1"


def test_a_linkedin_captured_lead_leaves_the_prospect_fields_unset():
    add_lead({"id": PREFIX + "b1", "name": "Commenter", "headline": "Head of Ops",
              "company": MARKER_CO, "engagement_type": "Liked"})
    lead = _lead(PREFIX + "b1")
    for field in PROSPECT_COLUMNS:
        assert lead[field] is None, f"{field} was forced to {lead[field]!r}"


# ---------------------------------------------------------------------------
# The booking-message reader
# ---------------------------------------------------------------------------

def test_parse_booking_message_both_products_and_all_lines():
    msg = (
        "Namaste, I would like a demonstration of OmniLead AI and Invoice AI.\n\n"
        "Name: Rajesh Kumar\n"
        "Company: " + MARKER_CO + "\n"
        "Phone: 9876543210\n"
        "City: Surat\n"
        "We sell: PVC pipes\n"
        "Best time to call: Afternoon, 1 to 5\n"
        "Note: Please send a demo link"
    )
    fields = parse_booking_message(msg)
    assert fields["interest"] == "OmniLead AI and Invoice AI"  # kept verbatim
    assert fields["name"] == "Rajesh Kumar"
    assert fields["company"] == MARKER_CO
    assert fields["phone"] == "9876543210"
    assert fields["city"] == "Surat"
    assert fields["industry"] == "PVC pipes"
    assert fields["preferred_time"] == "Afternoon, 1 to 5"
    assert fields["notes"] == "Please send a demo link"
    assert fields["source"] == "website_booking"


def test_parse_booking_message_single_product_and_omitted_optionals():
    msg = ("Namaste, I would like a demonstration of Invoice AI.\n\n"
           "Name: Asha\nCompany: " + MARKER_CO + "\nPhone: 1234567890\nBest time to call: Any time")
    fields = parse_booking_message(msg)
    assert fields["interest"] == "Invoice AI"
    assert fields["preferred_time"] == "Any time"
    for absent in ("city", "industry", "notes"):
        assert absent not in fields

    omni = parse_booking_message("Namaste, I would like a demonstration of OmniLead AI.\n\nName: A\nCompany: X\nPhone: 1")
    assert omni["interest"] == "OmniLead AI"

    both = parse_booking_message("Namaste, I would like a demonstration of Both.\n\nName: B\nCompany: Y\nPhone: 2")
    assert both["interest"] == "Both"


# ---------------------------------------------------------------------------
# The routes
# ---------------------------------------------------------------------------

def test_api_add_prospect_defaults_source_to_manual():
    resp = client.post("/api/leads/manual", json={
        "name": "Web Prospect", "company": MARKER_CO, "phone": "999", "interest": "OmniLead AI",
    })
    assert resp.status_code == 200, resp.text
    lead = _lead(resp.json()["id"])
    assert lead["source"] == "manual"
    assert lead["interest"] == "OmniLead AI"
    assert lead["phone"] == "999"


def test_api_add_prospect_requires_a_name():
    resp = client.post("/api/leads/manual", json={"company": MARKER_CO})
    assert resp.status_code == 422  # name is required by the model


def test_api_booking_import_creates_a_website_lead():
    msg = ("Namaste, I would like a demonstration of Both.\n\n"
           "Name: Imran\nCompany: " + MARKER_CO + "\nPhone: 8888888888\nWe sell: signage")
    resp = client.post("/api/leads/booking", json={"text": msg, "contact_channel": "WhatsApp"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["parsed"]["source"] == "website_booking"
    lead = _lead(body["id"])
    assert lead["interest"] == "Both"
    assert lead["industry"] == "signage"
    assert lead["contact_channel"] == "whatsapp"
    assert lead["source"] == "website_booking"
    assert lead["name"] == "Imran"


def test_api_booking_without_a_name_is_refused():
    msg = "Namaste, I would like a demonstration of Invoice AI.\n\nCompany: " + MARKER_CO + "\nPhone: 7"
    resp = client.post("/api/leads/booking", json={"text": msg})
    assert resp.status_code == 400


def test_api_booking_rejects_a_pasted_question_with_guidance():
    # A site "ask a question" WhatsApp opener names no person and has no phone
    # line (those come from the chat itself). It is not a booking, and the
    # refusal says what to do instead of saving a nameless row.
    question = "Namaste, I have a question about OmniLead AI: does it read voice notes?"
    resp = client.post("/api/leads/booking", json={"text": question})
    assert resp.status_code == 400
    assert "names no person" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# The CSV list importer
# ---------------------------------------------------------------------------

def test_parse_leads_csv_maps_aliased_headers_and_skips_nameless_rows():
    csv_text = (
        "Contact Name,Company Name,Mobile,Email,City,We Sell,Extra Column\n"
        "Rajesh,Acme Pipes,9876543210,rajesh@acme.com,Surat,PVC pipes,ignore me\n"
        ",No Name Co,111,,,,junk\n"
        "Asha,Beta Signs,222,asha@beta.com,Rajkot,signage,x\n"
    )
    leads, skipped = parse_leads_csv(csv_text)
    assert len(leads) == 2
    assert len(skipped) == 1
    assert skipped[0]["row"] == 3 and skipped[0]["reason"] == "no name"
    first = leads[0]
    assert first["name"] == "Rajesh"
    assert first["company"] == "Acme Pipes"       # "Company Name" alias
    assert first["phone"] == "9876543210"          # "Mobile" alias
    assert first["industry"] == "PVC pipes"        # "We Sell" alias
    assert first["source"] == "competitor_list"    # default when the caller is silent
    assert "headline" not in first                 # unknown "Extra Column" is dropped


def test_parse_leads_csv_defaults_fill_only_missing_fields():
    csv_text = "Name,Interest\nRaj,\nMeena,Invoice AI\n"
    leads, _ = parse_leads_csv(csv_text, {"interest": "OmniLead AI", "industry": "pipes"})
    by_name = {l["name"]: l for l in leads}
    assert by_name["Raj"]["interest"] == "OmniLead AI"   # row empty -> import default
    assert by_name["Meena"]["interest"] == "Invoice AI"  # row has its own -> kept
    assert by_name["Raj"]["industry"] == "pipes"         # no column at all -> default
    assert by_name["Raj"]["source"] == "competitor_list"


def test_api_import_csv_creates_leads_and_reports_skips():
    csv_text = (
        "Name,Company,Phone,Email\n"
        "Priya," + MARKER_CO + ",5551112222,PRIYA@X.com\n"
        "," + MARKER_CO + ",000,\n"
    )
    resp = client.post(
        "/api/leads/import-csv",
        json={"text": csv_text, "source": "Competitor_List", "interest": "Invoice AI"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["added"] == 1
    assert body["total"] == 2
    assert len(body["skipped"]) == 1
    lead = next(l for l in list_leads() if l["company"] == MARKER_CO and l["name"] == "Priya")
    assert lead["email"] == "priya@x.com"        # folded on insert
    assert lead["source"] == "competitor_list"   # folded
    assert lead["interest"] == "Invoice AI"       # import-wide default
    assert lead["phone"] == "5551112222"


def test_api_import_csv_is_idempotent_on_reimport():
    csv_text = "Name,Company,Phone\nNeha," + MARKER_CO + ",4443332222\n"
    first = client.post("/api/leads/import-csv", json={"text": csv_text}).json()
    assert first["added"] == 1
    second = client.post("/api/leads/import-csv", json={"text": csv_text}).json()
    assert second["added"] == 0 and second["updated"] == 1
    matches = [l for l in list_leads() if l["company"] == MARKER_CO and l["name"] == "Neha"]
    assert len(matches) == 1


def test_api_import_csv_rejects_a_list_with_no_names():
    resp = client.post("/api/leads/import-csv", json={"text": "Phone,City\n111,Surat\n"})
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# The export carries the fields
# ---------------------------------------------------------------------------

def test_export_includes_the_prospect_columns_and_values():
    add_lead({"id": PREFIX + "e1", "name": "Exported", "company": MARKER_CO,
              "phone": "777", "interest": "Invoice AI", "source": "manual"})
    csv_str = export_leads_csv()
    header = csv_str.splitlines()[0]
    for col in ("Phone", "Email", "City", "Industry", "Interest", "Source", "Contact Channel", "Preferred Time"):
        assert col in header
    assert "Invoice AI" in csv_str and "777" in csv_str
