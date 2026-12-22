
import hashlib
import re

from datetime import date, datetime, timezone
from urllib.parse import urlparse, urljoin


def clean_text(value, limit=5000):

    if not isinstance(value, str):
        return None

    value = " ".join(value.split())

    return value[:limit] if value else None


def normalize(value):

    value = (value or "").casefold()

    return re.sub(r"\W+", " ", value).strip()


def valid_url(value):

    if not isinstance(value, str):
        return False

    try:
        parsed = urlparse(value)

        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
        )

    except ValueError:
        return False


def generate_fingerprint(record):

    identity = "|".join([
        normalize(record.get("title")),
        normalize(record.get("institution")),
        normalize(record.get("country")),
        record["opportunity_type"],
        normalize(record.get("education_level")),
    ])

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


def validate_opportunity(item, document):

    title = clean_text(item.get("title"), 300)
    opportunity_type = item.get("opportunity_type")
    official_url = document.get("url")
    evidence = clean_text(item.get("evidence"))

    if not title or len(title) < 5:
        return None

    if opportunity_type not in (
        "scholarship",
        "admission",
    ):
        return None

    if not valid_url(official_url):
        return None

    content = clean_text(
        document.get("content"),
        30000,
    ) or ""

    if not evidence or evidence not in content:
        return None

    deadline = None
    raw_deadline = item.get("deadline")

    if isinstance(raw_deadline, str):

        try:
            parsed_date = date.fromisoformat(
                raw_deadline
            )

            deadline = parsed_date.isoformat()

        except ValueError:
            deadline = None

    application_url = clean_text(
        item.get("application_url"),
        2000,
    )

    if application_url:

        application_url = urljoin(
            official_url,
            application_url,
        )

        if not valid_url(application_url):
            application_url = None

    now = datetime.now(timezone.utc).isoformat()

    record = {
        "source_id": document["source_id"],
        "title": title,
        "opportunity_type": opportunity_type,
        "institution": clean_text(
            item.get("institution"), 300
        ),
        "country": clean_text(
            item.get("country"), 150
        ) or clean_text(
            document.get("country"), 150
        ),
        "education_level": clean_text(
            item.get("education_level"), 150
        ),
        "funding_type": clean_text(
            item.get("funding_type"), 150
        ),
        "description": clean_text(
            item.get("description")
        ),
        "eligibility": clean_text(
            item.get("eligibility")
        ),
        "benefits": clean_text(
            item.get("benefits")
        ),
        "deadline": deadline,
        "official_url": official_url,
        "application_url": application_url,
        "status": "pending",
        "verified_at": None,
        "last_checked_at": now,
        "updated_at": now,
    }

    record["fingerprint"] = generate_fingerprint(
        record
    )

    return record


def validate_opportunities(items, document):

    records = []
    seen = set()

    for item in items:

        if not isinstance(item, dict):
            continue

        record = validate_opportunity(
            item,
            document,
        )

        if not record:
            print("[VALIDATION] Invalid record skipped")
            continue

        fingerprint = record["fingerprint"]

        if fingerprint in seen:
            print("[DUPLICATE] Record skipped")
            continue

        seen.add(fingerprint)
        records.append(record)

    print(
        f"[VALIDATION] "
        f"{len(records)} candidate records accepted"
    )

    return records
