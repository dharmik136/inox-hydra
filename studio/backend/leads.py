"""
Leads & Relationship CRM Service Layer
======================================
Manages high-value post engagers (commenters, reactors) across the conversion pipeline.
Stored in local SQLite table 'leads' with 0 cloud data leakage.

Lifecycle States:
- New Lead: Prospect recently commented/reacted on post.
- Outreach Sent: 1-on-1 direct message script sent.
- Connected: 1st-degree connection established on LinkedIn.
- Meeting Booked: Collaboration, consulting, or client discussion scheduled.
"""

import json
import sqlite3
import uuid
import re
from typing import List, Dict, Optional, Any
from datetime import datetime, timezone

try:
    from .text_cut import clip
except ImportError:
    from text_cut import clip

try:
    from .crm import qualification_tier, reverse_crm
    from . import universal_search
except ImportError:
    from crm import qualification_tier, reverse_crm
    import universal_search

try:
    from .database import get_db
    from .support import _cell as csv_cell
except ImportError:
    from database import get_db
    from support import _cell as csv_cell


# -- Validation constants --------------------------------------------------
MAX_NAME_LENGTH = 200
MAX_HEADLINE_LENGTH = 500
MAX_COMPANY_LENGTH = 300
MAX_NOTES_LENGTH = 2000
MAX_BATCH_SIZE = 500
VALID_LEAD_STATUSES = {"New Lead", "Outreach Sent", "Connected", "Meeting Booked"}

# The same entity carries two status vocabularies. `status` is what the CRM
# screen shows a person; `lead_status` is what every analytic reads, including
# the funnel and conversion_rate_pct. They were written by different code paths
# and never by the same one, so moving a lead to "Meeting Booked" changed
# nothing any chart could see.
#
# This mapping is the one already used by the schema migration in
# database.py:283-287. It lives here so the two stay in step.
LEAD_STATUS_TO_PIPELINE = {
    "New Lead": "NEW",
    "Outreach Sent": "DM_SENT",
    "Connected": "ENGAGED",
    "Meeting Booked": "CONVERTED",
}

# What a sales prospect leaves, beyond a LinkedIn engager's post: a way to reach
# them, where they are, what their business sells, which offering they asked
# about, how they got in touch and when to call. All optional, each a plain
# string the creator fills; a lead captured from LinkedIn simply has none set
# until they are added. The map is field name to its length cap.
PROSPECT_TEXT_FIELDS = {
    "phone": 40,
    "email": 200,
    "city": 120,
    "industry": 200,
    "interest": 120,
    "source": 40,
    "contact_channel": 40,
    "preferred_time": 120,
}
# Folded to lower case so a filter or a duplicate check does not split on case.
_PROSPECT_LOWER_FIELDS = {"email", "source", "contact_channel"}


def _prospect_fields(lead_data: Dict) -> Dict[str, Optional[str]]:
    """The optional prospect columns, cleaned to what the schema holds, or None."""
    out: Dict[str, Optional[str]] = {}
    for field, limit in PROSPECT_TEXT_FIELDS.items():
        value = clip((lead_data.get(field) or "").strip(), limit)
        if field in _PROSPECT_LOWER_FIELDS:
            value = value.lower()
        out[field] = value or None
    return out


# The booking message the Setu demo site builds for WhatsApp or email. It is a
# fixed shape, so it is read by its labels rather than guessed at. The first
# line names the product; the rest are "Label: value" lines, the optional ones
# present only when filled. Kept here, next to the columns it fills, so the two
# stay in step if the site's wording changes.
_BOOKING_LABELS = {
    "name": "name",
    "company": "company",
    "phone": "phone",
    "city": "city",
    "we sell": "industry",
    "best time to call": "preferred_time",
    "note": "notes",
}


def parse_booking_message(text: str) -> Dict[str, Optional[str]]:
    """
    Read a Setu demo-site booking message into lead fields.

    The site sends the same message by WhatsApp or email and stores nothing
    itself, so a booking reaches the studio as pasted text. This reads it back:
    whatever the first line names becomes `interest`, kept verbatim, each
    "Label: value" line fills its column, and `source` is set to
    website_booking. Returns the fields it found; a line it does not recognise
    is ignored, and a missing optional line simply leaves its column unset.
    """
    fields: Dict[str, Optional[str]] = {"source": "website_booking"}
    if not text:
        return fields
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if "demonstration of" in low and "interest" not in fields:
            # Whatever the message names is kept verbatim as the interest. The
            # studio holds no fixed list of a creator's offerings, so it does
            # not translate the named product into a code of its own.
            named = line.split("demonstration of", 1)[1].strip().rstrip(".").strip()
            if named:
                fields["interest"] = named
            continue
        if ":" in line:
            label, _, value = line.partition(":")
            key = _BOOKING_LABELS.get(label.strip().lower())
            if key and value.strip():
                fields[key] = value.strip()
    return fields


# A column heading in a list, as different people write it, to the lead field
# it fills. The headings are matched case folded and with runs of spaces or
# underscores treated as one space, so "Company Name", "company_name" and
# "COMPANY NAME" all land on company. A heading that matches nothing is left
# out, so an extra column in someone's spreadsheet is ignored, not an error.
_CSV_ALIASES = {
    "name": {"name", "full name", "contact", "contact name", "contact person", "person", "lead", "lead name"},
    "company": {"company", "company name", "firm", "business", "business name", "organisation",
                "organization", "account", "party"},
    "phone": {"phone", "phone number", "mobile", "mobile number", "contact number", "whatsapp",
              "whatsapp number", "tel", "telephone", "number", "contact no", "mobile no"},
    "email": {"email", "email address", "e mail", "mail", "email id"},
    "city": {"city", "town", "location", "place", "area", "district"},
    "industry": {"industry", "we sell", "sells", "category", "segment", "sector", "products",
                 "product category", "trade", "line"},
    "interest": {"interest", "product", "solution", "offering", "wants", "product interest"},
    "headline": {"headline", "title", "designation", "role", "position", "job title"},
    "notes": {"notes", "note", "remark", "remarks", "comment", "comments", "description"},
    "profile_url": {"profile", "profile url", "linkedin", "linkedin url", "url", "website", "web"},
}
_REVERSE_ALIASES = {alias: field for field, aliases in _CSV_ALIASES.items() for alias in aliases}
# The import-wide defaults a caller may set: a whole list is one source, and can
# be tagged with one interest or one industry when its rows do not carry their own.
_CSV_DEFAULTABLE = ("source", "interest", "industry")


def _norm_header(heading: Optional[str]) -> str:
    return re.sub(r"[\s_]+", " ", (heading or "").strip().lower())


def parse_leads_csv(csv_text: str, defaults: Optional[Dict] = None) -> "tuple[List[Dict], List[Dict]]":
    """
    Read a CSV (or tab or semicolon separated) list into lead dictionaries.

    A column is kept only when its heading is one this understands (see
    `_CSV_ALIASES`); anything else is ignored. A row with no name is not a lead
    and is skipped, with its line number and the reason, so an import says what
    it did not take rather than inventing nameless rows. Import-wide defaults
    (source, interest, industry) fill a field only when the row left it empty,
    so a list of one kind of firm can be tagged in one go; source defaults to
    competitor_list when the caller does not say. Returns (leads, skipped).
    """
    import csv
    import io

    defaults = defaults or {}
    leads: List[Dict] = []
    skipped: List[Dict] = []
    if not csv_text or not csv_text.strip():
        return leads, skipped
    try:
        dialect = csv.Sniffer().sniff(csv_text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(csv_text), dialect=dialect)
    header_map = {}
    for heading in (reader.fieldnames or []):
        field = _REVERSE_ALIASES.get(_norm_header(heading))
        if field:
            header_map[heading] = field
    # Row 1 is the heading, so the first data row is line 2.
    for line_no, raw in enumerate(reader, start=2):
        lead: Dict[str, str] = {}
        for src_col, field in header_map.items():
            value = (raw.get(src_col) or "").strip()
            if value:
                lead[field] = value
        for key in _CSV_DEFAULTABLE:
            if defaults.get(key) and not lead.get(key):
                lead[key] = defaults[key]
        lead.setdefault("source", "competitor_list")
        if not lead.get("name"):
            skipped.append({"row": line_no, "reason": "no name"})
            continue
        leads.append(lead)
    return leads, skipped


def list_leads(status: Optional[str] = None, search: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_db()
    try:
        c = conn.cursor()
    
        query = "SELECT * FROM leads WHERE 1=1"
        params = []
    
        if status and status != "All":
            query += " AND status = ?"
            params.append(status)
        
        if search and search.strip():
            term = f"%{search.strip()}%"
            query += " AND (name LIKE ? OR company LIKE ? OR headline LIKE ? OR notes LIKE ?)"
            params.extend([term, term, term, term])
        
        query += " ORDER BY created_at DESC"
    
        c.execute(query, tuple(params))
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows
    finally:
        conn.close()


# The Leads list reads a page at a time. All 49,142 leads of three years were
# one 24 MB response (0.8 s, most of it serialising), drawn 200 at a time.
LEADS_PAGE_DEFAULT = 200
LEADS_PAGE_MAX = 2000


def _leads_cursor(row) -> str:
    return json.dumps([row["created_at"] or "", row["rowid"]])


def page_leads(status: Optional[str] = None, query: Optional[str] = None, limit: int = LEADS_PAGE_DEFAULT,
               cursor: Optional[str] = None) -> Dict[str, Any]:
    """
    One page of the Leads list, newest first, filtered on the server.

    status is the stage the list shows (leads.status). query is the search
    box: every word must be the start of a word in the person's name,
    company, headline or notes, accents and case folded, through the search
    index (universal_search.lead_filter). The order is list_leads' order,
    created_at newest first, with ties in the order the table holds them, and
    cursor is the next_cursor of the page before.

    Returns the page, how many leads match, how many there are in all, and
    the cursor for the next page (None on the last).
    """
    try:
        limit = max(1, min(int(limit), LEADS_PAGE_MAX))
    except (TypeError, ValueError):
        limit = LEADS_PAGE_DEFAULT
    where, params = [], []
    if status and status != "All":
        where.append("l.status = ?")
        params.append(status)
    terms = universal_search.terms_of(query)
    conn = get_db()
    try:
        total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
        if terms:
            found = universal_search.lead_filter(terms)
            if found is None:
                return {"leads": [], "matching": 0, "total": total, "next_cursor": None}
            universal_search.refold_pending(conn)
            where.append(found[0])
            params += found[1]
        condition = " AND ".join(where) or "1=1"
        try:
            matching = conn.execute(f"SELECT COUNT(*) FROM leads l WHERE {condition}", params).fetchone()[0]
        except sqlite3.OperationalError as exc:
            # Text the search index refuses matches nobody; it is not an error.
            if "fts5" not in str(exc).lower() and "syntax" not in str(exc).lower():
                raise
            return {"leads": [], "matching": 0, "total": total, "next_cursor": None}
        page_where, page_params = condition, list(params)
        if cursor:
            try:
                created, rowid = json.loads(cursor)
                page_where += " AND (COALESCE(l.created_at, '') < ? OR (COALESCE(l.created_at, '') = ? AND l.rowid > ?))"
                page_params += [str(created), str(created), int(rowid)]
            except (TypeError, ValueError):
                pass
        rows = conn.execute(
            f"SELECT l.rowid AS rowid, l.* FROM leads l WHERE {page_where} "
            f"ORDER BY COALESCE(l.created_at, '') DESC, l.rowid LIMIT ?", (*page_params, limit + 1)).fetchall()
    finally:
        conn.close()
    more = len(rows) > limit
    rows = rows[:limit]
    leads = []
    for r in rows:
        lead = dict(r)
        lead.pop("rowid", None)
        leads.append(lead)
    return {"leads": leads, "matching": matching, "total": total,
            "next_cursor": _leads_cursor(rows[-1]) if more and rows else None}


def add_lead(lead_data: Dict) -> Dict:
    name = clip((lead_data.get("name") or "").strip(), MAX_NAME_LENGTH)
    if not name:
        return {"status": "error", "message": "Name is required"}

    headline = clip((lead_data.get("headline") or "").strip(), MAX_HEADLINE_LENGTH)
    company = clip((lead_data.get("company") or "").strip(), MAX_COMPANY_LENGTH)
    notes = clip((lead_data.get("notes") or "").strip(), MAX_NOTES_LENGTH)

    lead_id = lead_data.get("id") or f"lead_{uuid.uuid4().hex[:8]}"
    conn = get_db()
    try:
        c = conn.cursor()

        # Deduplicate if lead with same profile_url or exact name exists
        profile_url = (lead_data.get("profile_url") or "").strip()
        if profile_url:
            c.execute("SELECT id FROM leads WHERE profile_url = ?", (profile_url,))
            existing = c.fetchone()
            if existing:
                # Update notes or engagement if new comment
                c.execute("UPDATE leads SET engagement_type = ?, notes = ? WHERE id = ?", (
                    lead_data.get("engagement_type", "Commented"),
                    notes,
                    existing["id"]
                ))
                conn.commit()
                conn.close()
                return {"status": "success", "id": existing["id"], "action": "updated"}
            
        # Both status columns, for the same reason update_lead_status writes both:
        # the CRM list reads `status` and every analytic reads `lead_status`. Setting
        # only the first meant a lead created as "Meeting Booked" showed as converted
        # in the list and NEW in the funnel.
        initial_status = lead_data.get("status", "New Lead")
        extra = _prospect_fields(lead_data)
        c.execute("""
        INSERT INTO leads (id, name, headline, company, profile_url, engagement_type, post_id, status, lead_status, notes,
                           phone, email, city, industry, interest, source, contact_channel, preferred_time)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            lead_id,
            name,
            headline,
            company,
            profile_url,
            lead_data.get("engagement_type", "Commented"),
            lead_data.get("post_id", ""),
            initial_status,
            LEAD_STATUS_TO_PIPELINE.get(initial_status, "NEW"),
            notes,
            extra["phone"],
            extra["email"],
            extra["city"],
            extra["industry"],
            extra["interest"],
            extra["source"],
            extra["contact_channel"],
            extra["preferred_time"],
        ))
        conn.commit()
        conn.close()
        return {"status": "success", "id": lead_id, "action": "created"}
    finally:
        conn.close()


def batch_add_leads(leads_list: List[Dict]) -> Dict:
    """
    Ingests multiple leads captured passively or actively from LinkedIn.
    Safely ignores duplicates without raising errors.
    Capped at MAX_BATCH_SIZE (500) per request to prevent DB lock starvation.
    """
    if len(leads_list) > MAX_BATCH_SIZE:
        return {
            "status": "error",
            "message": f"Batch size {len(leads_list)} exceeds maximum of {MAX_BATCH_SIZE} leads per request"
        }
    conn = get_db()
    try:
        c = conn.cursor()
        added_count = 0
        updated_count = 0
    
        for l in leads_list:
            name = (l.get("name") or "").strip()
            if not name or len(name) < 2:
                continue
            
            profile_url = (l.get("profile_url") or "").strip()
            l_id = l.get("id") or f"lead_{uuid.uuid4().hex[:8]}"
            notes = l.get("notes") or "Captured live from LinkedIn engagement"
            headline = l.get("headline") or ""
            company = l.get("company") or ""
        
            # Extract company from headline if not provided
            if not company and headline:
                if " at " in headline:
                    company = headline.split(" at ")[1].split("|")[0].split(",")[0].strip()
                elif " @ " in headline:
                    company = headline.split(" @ ")[1].split("|")[0].split(",")[0].strip()
                
            # Check existing by profile_url or exact name
            existing_id = None
            if profile_url:
                c.execute("SELECT id FROM leads WHERE profile_url = ?", (profile_url,))
                row = c.fetchone()
                if row:
                    existing_id = row["id"]
            if not existing_id:
                c.execute("SELECT id FROM leads WHERE name = ? AND headline = ?", (name, headline))
                row = c.fetchone()
                if row:
                    existing_id = row["id"]
                
            if existing_id:
                c.execute("UPDATE leads SET engagement_type = ?, notes = ? WHERE id = ?", (
                    l.get("engagement_type", "Commented"),
                    notes,
                    existing_id
                ))
                updated_count += 1
            else:
                extra = _prospect_fields(l)
                c.execute("""
                INSERT INTO leads (id, name, headline, company, profile_url, engagement_type, post_id, status, lead_status, notes,
                                   phone, email, city, industry, interest, source, contact_channel, preferred_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    l_id,
                    name,
                    headline,
                    company,
                    profile_url,
                    l.get("engagement_type", "Commented"),
                    l.get("post_id", ""),
                    l.get("status", "New Lead"),
                    # Both vocabularies, always. add_lead and
                    # update_lead_status already did this; this path did not,
                    # so forty commenters captured as "Meeting Booked" showed
                    # as forty in the CRM list and zero in the funnel, because
                    # the list filters on status and the funnel reads
                    # lead_status.
                    LEAD_STATUS_TO_PIPELINE.get(l.get("status", "New Lead"), "NEW"),
                    notes,
                    extra["phone"],
                    extra["email"],
                    extra["city"],
                    extra["industry"],
                    extra["interest"],
                    extra["source"],
                    extra["contact_channel"],
                    extra["preferred_time"],
                ))
                added_count += 1
            
        conn.commit()
        conn.close()
        return {"status": "success", "added": added_count, "updated": updated_count}
    finally:
        conn.close()


def update_lead_status(lead_id: str, new_status: str, notes: Optional[str] = None,
                       post_urn: Optional[str] = None) -> Dict:
    """
    Moves a lead to a stage and records the change. post_urn is the post the
    change came from, which the caller has checked the person engaged with
    (routers/crm.py); None when the change was made with no post in view.
    """
    if new_status not in VALID_LEAD_STATUSES:
        return {
            "status": "error",
            "message": f"Invalid status '{new_status}'. Must be one of: {', '.join(sorted(VALID_LEAD_STATUSES))}"
        }
    conn = get_db()
    try:
        c = conn.cursor()
        previous = c.execute("SELECT status FROM leads WHERE id = ?", (lead_id,)).fetchone()
        # Dual write for one release. `status` is the older human-facing vocabulary
        # ("Meeting Booked"); `lead_status` is the machine vocabulary every analytic
        # reads. Writing only the first meant the funnel and the conversion rate
        # could never move no matter what the creator did. `status` is scheduled for
        # removal once nothing reads it.
        mapped_status = LEAD_STATUS_TO_PIPELINE.get(new_status, "NEW")
        if notes is not None:
            sanitized_notes = clip(notes.strip(), MAX_NOTES_LENGTH)
            c.execute(
                "UPDATE leads SET status = ?, lead_status = ?, notes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_status, mapped_status, sanitized_notes, lead_id),
            )
        else:
            c.execute(
                "UPDATE leads SET status = ?, lead_status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_status, mapped_status, lead_id),
            )
        updated = c.rowcount
        # The change itself, kept. The status column holds only where the lead
        # is now; this is how the studio knows it moved, when, and from where.
        # Re-selecting the current status is not a change and is not recorded.
        if updated and previous is not None and previous[0] != new_status:
            c.execute(
                "INSERT INTO lead_stage_events (lead_id, from_status, to_status, changed_at, post_urn) "
                "VALUES (?,?,?,?,?)",
                (lead_id, previous[0], new_status, datetime.now(timezone.utc).isoformat(), post_urn),
            )
        conn.commit()
        conn.close()
        if updated == 0:
            return {"status": "not_found", "id": lead_id}
        return {"status": "success", "id": lead_id, "new_status": new_status}
    finally:
        conn.close()


def update_lead_notes(lead_id: str, notes: str) -> Dict:
    """The creator's own notes on a lead, written from the dossier. The stage is left alone."""
    sanitized = clip((notes or "").strip(), MAX_NOTES_LENGTH)
    conn = get_db()
    try:
        updated = conn.execute(
            "UPDATE leads SET notes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (sanitized, lead_id)
        ).rowcount
        conn.commit()
    finally:
        conn.close()
    if updated == 0:
        return {"status": "not_found", "id": lead_id}
    return {"status": "success", "id": lead_id, "notes": sanitized}


def delete_lead(lead_id: str) -> Dict:
    # The same removal as the purge route, so deleting someone here forgets
    # their stage history and engagements too, not only the lead row.
    if not reverse_crm.purge_lead(lead_id)["lead_deleted"]:
        return {"status": "not_found", "id": lead_id}
    return {"status": "success", "id": lead_id}


def generate_dm_script(
    lead_id: str,
    style: str = "value_add",
    post_topic: Optional[str] = None,
    offer: Optional[str] = None,
) -> Dict:
    """
    A first message to a lead, built only from what is known to be true.

    That is the lead's record (first name, company, how they engaged, their
    comment) and what the creator typed: the post's subject and, for an offer,
    what they would share. These templates used to carry the original author's
    background, "a practical architecture blueprint and checklist", "the
    diagram", "foundational observability and decoupling logic", "engineering
    architecture", which every creator then sent under their own name.

    Styles:
    - value_add: thanks them and asks how it looks from where they sit.
    - resource_share: offers what the creator names in `offer`, and is refused
      without it, because there is nothing true to offer otherwise.
    - quick_chat: suggests a short call.
    """
    conn = get_db()
    try:
        c = conn.cursor()
        c.execute("SELECT * FROM leads WHERE id = ?", (lead_id,))
        lead = c.fetchone()
        conn.close()

        if not lead:
            return {"error": "Lead not found"}

        first_name = lead["name"].split()[0] if lead["name"] else "there"
        # No stand-in. "your team" put a team the studio knows nothing about
        # into the sentence.
        company = (lead["company"] or "").strip()
        action_saw = "commented on" if lead["engagement_type"] == "Commented" else "reacted to"
        action_thanks = "commenting on" if lead["engagement_type"] == "Commented" else "reacting to"
        # No invented subject. This used to fall back to "enterprise systems and
        # architecture", so a creator who left the topic blank sent a stranger a
        # message naming a post about something they may never have written.
        # The studio does not know which post the lead engaged with, so without
        # a topic the sentence says "my recent post" and stops there.
        topic = (post_topic or "").strip()
        about = f" on {topic}" if topic else ""
        regarding = f" regarding {topic}" if topic else ""
        what = (offer or "").strip()
    
        # Check if we have specific comment notes to reference
        notes = lead["notes"] or ""
        comment_ref = ""
        if "Commented:" in notes:
            # Extract quoted comment
            match = re.search(r'Commented:\s*"(.*?)"', notes)
            if match:
                extracted = match.group(1).strip()
                if len(extracted) > 10:
                    comment_ref = f' Your point about "{clip(extracted, 60)}..." really stood out.'

        if style == "resource_share":
            if not what:
                return {
                    "status": "needs_input",
                    "error": (
                        "Say what you would share with them, in the box above, and this draft "
                        "can be written. The studio does not offer anything you have not named."
                    ),
                    "lead_name": lead["name"],
                    "style": style,
                    "dm_script": "",
                }
            script = (
                f"Hi {first_name},\n\n"
                f"Thanks for {action_thanks} my recent post{about}!{comment_ref}\n\n"
                f"Happy to share {what} if it would be useful. Would you like me to send it over?"
            )
        elif style == "quick_chat":
            action_eng = "in the comments on" if lead["engagement_type"] == "Commented" else "engaging with"
            script = (
                f"Hi {first_name},\n\n"
                f"Great seeing you {action_eng} my post{regarding}!{comment_ref}\n\n"
                f"If you are ever open to a short call to swap notes{about}, I would be glad to set one up."
            )
        else:  # value_add (default)
            # Only a comment carries a perspective. Thanking someone for theirs
            # when they clicked a reaction attributes an opinion they did not
            # state, in a message going out under the creator's name, so the
            # sentence is conditional on there being something to appreciate.
            appreciation = (
                " Really appreciated your perspective!"
                if lead["engagement_type"] == "Commented"
                else ""
            )
            where = f" at {company}" if company else ""
            script = (
                f"Hi {first_name},\n\n"
                f"Saw that you {action_saw} my recent post{about}."
                f"{appreciation}{comment_ref}\n\n"
                f"How does it look from where you sit{where}?\n\n"
                f"Would love to exchange notes if you're open to connecting."
            )

        # Strict zero em-dash verification
        script = script.replace("\u2014", ", ").replace("--", ", ")

        return {
            "status": "success",
            "lead_name": lead["name"],
            "lead_company": company,
            "style": style,
            "profile_url": lead["profile_url"],
            "dm_script": script
        }
    finally:
        conn.close()


def export_leads_csv(status: Optional[str] = None, search: Optional[str] = None) -> str:
    """
    Exports leads as RFC-4180 compliant CSV string for CRM sync or manual outreach.
    """
    import csv
    import io
    leads = list_leads(status, search)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Name", "Headline", "Company", "Seniority Level",
        "ICP Score", "Qualification Tier", "Status", "Profile URL",
        "Engagement Type", "Notes", "Created At",
        # The sales-prospect columns, appended so the older columns keep their
        # places and a reader that wants only them still works.
        "Phone", "Email", "City", "Industry", "Interest", "Source",
        "Contact Channel", "Preferred Time"
    ])
    for l in leads:
        score = float(l.get("icp_score") or 0.0)
        tier = qualification_tier(score)

        # Every cell through the support export's sanitiser. Names, headlines
        # and notes are written by other people, and one starting with = or @
        # ran as a formula in the creator's spreadsheet. The status is the one
        # the Leads screen shows, not the machine vocabulary behind it.
        writer.writerow([csv_cell(value) for value in (
            l.get("id", ""),
            l.get("full_name") or l.get("name", ""),
            l.get("headline", ""),
            l.get("company", ""),
            l.get("seniority_level", "Unknown"),
            f"{score:.1f}",
            tier,
            l.get("status") or l.get("lead_status") or "New Lead",
            l.get("profile_url", ""),
            l.get("engagement_type", ""),
            l.get("notes", ""),
            l.get("created_at", ""),
            l.get("phone", "") or "",
            l.get("email", "") or "",
            l.get("city", "") or "",
            l.get("industry", "") or "",
            l.get("interest", "") or "",
            l.get("source", "") or "",
            l.get("contact_channel", "") or "",
            l.get("preferred_time", "") or ""
        )])
    return output.getvalue()
