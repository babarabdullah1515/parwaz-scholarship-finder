
from datetime import date

from opportunity_reader import load_published_opportunities


def clean(value):

    if value is None:
        return ""

    return str(value).strip()


def convert_opportunity(record):

    deadline = clean(record.get("deadline"))

    try:
        if date.fromisoformat(deadline) < date.today():
            return None
    except ValueError:
        return None

    title = clean(record.get("title"))
    opportunity_id = clean(record.get("id"))

    if not title or not opportunity_id:
        return None

    opportunity_type = clean(
        record.get("opportunity_type")
    )

    description = clean(record.get("description"))

    details = []

    if opportunity_type:
        details.append(
            f"Type: {opportunity_type.title()}"
        )

    country = clean(record.get("country"))

    if country:
        details.append(f"Country: {country}")

    funding = clean(record.get("funding_type"))

    if funding:
        details.append(f"Funding: {funding}")

    benefits = clean(record.get("benefits"))

    if benefits:
        details.append(f"Benefits: {benefits}")

    if description:
        details.append(description)

    return {
        "id": opportunity_id,
        "name": title,
        "provider": clean(
            record.get("institution")
        ),
        "degree_levels": clean(
            record.get("education_level")
        ),
        "fields": "",
        "provinces": "",
        "description": "\n".join(details),
        "eligibility": clean(
            record.get("eligibility")
        ),
        "deadline": deadline,
        "source_url": clean(
            record.get("official_url")
        ),
        "checked_on": "",
        "documents": "",
        "status": "Open",
        "country": country,
        "opportunity_type": opportunity_type,
        "funding_type": funding,
        "application_url": clean(
            record.get("application_url")
        ),
        "data_source": "Parwaz AI Automation",
    }


def load_automated_scholarships():

    dataframe = load_published_opportunities()

    results = []

    for record in dataframe.to_dict("records"):

        opportunity = convert_opportunity(record)

        if opportunity:
            results.append(opportunity)

    return results


def merge_opportunities(existing, automated):

    results = []
    seen = set()

    for item in list(existing) + list(automated):

        name = clean(item.get("name"))

        key = " ".join(name.casefold().split())

        if not key or key in seen:
            continue

        seen.add(key)
        results.append(item)

    return results
