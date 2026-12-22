
import pandas as pd
import streamlit as st

from supabase import create_client


@st.cache_data(ttl=600, show_spinner=False)
def load_published_opportunities():

    client = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_ANON_KEY"],
    )

    records = []
    page_size = 500
    offset = 0

    while True:

        response = (
            client.table("opportunities")
            .select(
                "id,title,opportunity_type,"
                "institution,country,education_level,"
                "funding_type,description,eligibility,"
                "benefits,deadline,official_url,"
                "application_url"
            )
            .eq("status", "published")
            .order("id")
            .range(offset, offset + page_size - 1)
            .execute()
        )

        batch = response.data or []

        records.extend(batch)

        if len(batch) < page_size:
            break

        offset += page_size

    return pd.DataFrame(
        records,
        columns=[
            "id",
            "title",
            "opportunity_type",
            "institution",
            "country",
            "education_level",
            "funding_type",
            "description",
            "eligibility",
            "benefits",
            "deadline",
            "official_url",
            "application_url",
        ],
    )
