import streamlit as st
import pandas as pd
import sqlite3
import json
import os
import io
import urllib.request
from datetime import date, datetime
from urllib.parse import quote
from pathlib import Path

# Optional semantic-search packages. The app still works if they are unavailable.
try:
    from fastembed import TextEmbedding
    import faiss
    import numpy as np
    FAISS_AVAILABLE = True
except Exception:
    FAISS_AVAILABLE = False

st.set_page_config(
    page_title="Parwaz | Scholarship Finder",
    page_icon="🕊️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ----------------------------- DESIGN ---------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {font-family: 'DM Sans', sans-serif;}
.stApp {background: #f5f8f6;}
[data-testid="stSidebar"] {background: #102d27;}
[data-testid="stSidebar"] * {color: #f4fff8 !important;}
.hero {
 background: linear-gradient(120deg,#102d27 0%,#176b52 100%);
 padding: 30px; border-radius: 22px; color: white; margin-bottom: 20px;
}
.hero h1 {color:white; font-size:2.5rem; margin:0;}
.hero p {color:#d8eee4; font-size:1.05rem;}
.stat {
 background:white; border:1px solid #e2ebe5; border-radius:16px;
 padding:18px; min-height:100px;
}
.scholarship {
 background:white; border:1px solid #e2ebe5; border-radius:16px;
 padding:18px; margin:10px 0;
}
.pill {display:inline-block; background:#e7f5ed; color:#176b52;
 padding:4px 10px; border-radius:20px; font-size:12px; margin:2px;}
.smallmuted {color:#65766d; font-size:0.88rem;}
div.stButton > button {border-radius:10px; font-weight:600;}
</style>
""", unsafe_allow_html=True)

# ----------------------------- DATA -----------------------------------
# Replace/add records only after checking the official source.
# Demo records are intentionally empty so the app never presents invented deadlines.
DEFAULT_SCHOLARSHIPS = []

DB_PATH = "parwaz_users.db"
DOCS = [
    "CNIC / B-Form", "Recent photograph", "Academic transcripts",
    "Matric certificate", "Intermediate certificate",
    "Domicile certificate", "Income certificate / proof",
    "Father / guardian CNIC", "Admission letter", "Other documents required by provider"
]

def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scholarship TEXT, message TEXT, created_at TEXT
    )""")
    con.commit()
    con.close()

def load_scholarships():
    data = DEFAULT_SCHOLARSHIPS.copy()
    # Optional public Google Sheets CSV export URL via Streamlit secrets or env var.
    sheet_url = ""
    try:
        sheet_url = st.secrets.get("SCHOLARSHIP_CSV_URL", "")
    except Exception:
        sheet_url = os.getenv("SCHOLARSHIP_CSV_URL", "")
    if sheet_url:
        try:
            df = pd.read_csv(sheet_url).fillna("")
            for _, row in df.iterrows():
                item = {k: str(row.get(k, "")).strip() for k in [
                    "id","name","provider","degree_levels","fields","provinces",
                    "description","eligibility","deadline","source_url","checked_on","documents","status"
                ]}
                if item["name"]:
                    data.append(item)
        except Exception as e:
            st.warning(f"Google Sheets data load nahi ho saka: {e}")
    # Session-added admin entries
    data.extend(st.session_state.get("admin_scholarships", []))
    # Deduplicate by name
    seen, result = set(), []
    for item in data:
        key = item.get("name", "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(item)
    return result

def as_list(value):
    if isinstance(value, list):
        return value
    return [x.strip() for x in str(value or "").replace("|", ",").split(",") if x.strip()]

def days_left(deadline):
    try:
        return (date.fromisoformat(str(deadline)[:10]) - date.today()).days
    except Exception:
        return None

def match_score(s, profile):
    checks = []
    level = profile.get("level", "")
    field = profile.get("field", "")
    province = profile.get("province", "")
    levels = as_list(s.get("degree_levels", ""))
    fields = as_list(s.get("fields", ""))
    provinces = as_list(s.get("provinces", ""))
    if levels:
        checks.append((level in levels or "All" in levels, 40, f"Degree level: {level}"))
    if fields:
        checks.append((field in fields or "All" in fields or "General" in fields, 40, f"Field: {field}"))
    if provinces:
        checks.append((province in provinces or "All" in provinces or "Pakistan" in provinces, 20, f"Location: {province}"))
    if not checks:
        return 0, ["Eligibility details abhi add nahi ki gayin."]
    score = sum(weight for ok, weight, _ in checks if ok)
    reasons = [reason for ok, _, reason in checks if ok]
    if not reasons:
        reasons = ["Aapki profile ke selected criteria is listing se match nahi karte."]
    return score, reasons

@st.cache_resource(show_spinner=False)
def build_faiss_index(texts):
    if not FAISS_AVAILABLE or not texts:
        return None, None, None
    try:
        model = TextEmbedding("sentence-transformers/all-MiniLM-L6-v2")
        vectors = np.array(list(model.embed(texts)), dtype="float32")
        index = faiss.IndexFlatL2(vectors.shape[1])
        index.add(vectors)
        return model, index, vectors
    except Exception:
        return None, None, None

def semantic_order(query, scholarships):
    if not query.strip() or not FAISS_AVAILABLE or not scholarships:
        return scholarships, False
    texts = [
        " ".join(str(s.get(k, "")) for k in
                 ["name","provider","degree_levels","fields","description","eligibility"])
        for s in scholarships
    ]
    model, index, _ = build_faiss_index(tuple(texts))
    if model is None:
        return scholarships, False
    try:
        qv = np.array(list(model.embed([query])), dtype="float32")
        _, ids = index.search(qv, len(scholarships))
        return [scholarships[i] for i in ids[0] if i < len(scholarships)], True
    except Exception:
        return scholarships, False

def safe_date_label(s):
    d = days_left(s.get("deadline", ""))
    if d is None:
        return "Deadline not confirmed"
    if d < 0:
        return "Deadline passed"
    if d == 0:
        return "Last date: today"
    return f"{d} days left"

def scholarship_card(s, profile, key):
    score, reasons = match_score(s, profile)
    left = safe_date_label(s)
    with st.container(border=True):
        c1, c2 = st.columns([4, 1])
        with c1:
            st.subheader(s.get("name", "Scholarship"))
            st.caption(f"{s.get('provider','Provider not listed')}  ·  {s.get('degree_levels','Degree level not listed')}")
            scholarship_status = str(s.get("status", "")).strip().title()
            if scholarship_status:
                st.caption(f"**Application availability:** {scholarship_status}")
        with c2:
            st.metric("Profile match", f"{score}%")
        st.write(s.get("description", "Description not added yet."))
        st.markdown(f"**Deadline:** {left}")
        if s.get("deadline"):
            st.caption(f"Date: {s.get('deadline')}")
        st.caption("Match details: " + " · ".join(reasons))
        with st.expander("Eligibility, documents & source"):
            st.write("**Eligibility:**", s.get("eligibility", "Please check the official provider website."))
            docs = as_list(s.get("documents", "")) or DOCS[:]
            st.write("**Documents:**")
            for doc in docs:
                st.write(f"☐ {doc}")
            st.write("**Last checked:**", s.get("checked_on", "Not recorded"))
            if s.get("source_url"):
                st.link_button("Open official source", s["source_url"])
            else:
                st.warning("Official source link add karna zaroori hai.")
        a, b, c = st.columns(3)
        with a:
            if st.button("♡ Save", key=f"fav_{key}"):
                favs = st.session_state.favorites
                name = s.get("name")
                if name in favs: favs.remove(name)
                else: favs.append(name)
                st.rerun()
        with b:
            status = st.selectbox("Application status", ["Not started","In progress","Submitted","Result received"],
                                  key=f"status_{key}")
            st.session_state.tracker[s.get("name","")] = status
        with c:
            wa = "https://wa.me/?text=" + quote(
                f"{s.get('name','Scholarship')} - {s.get('source_url','')}"
            )
            st.link_button("Share WhatsApp", wa)

# ----------------------------- SESSION --------------------------------
init_db()
for name, default in [
    ("favorites", []), ("tracker", {}), ("checklist", {}),
    ("admin_scholarships", []), ("profile", {})
]:
    if name not in st.session_state:
        st.session_state[name] = default

# ----------------------------- SIDEBAR --------------------------------
st.sidebar.markdown("# 🕊️ Parwaz")
st.sidebar.caption("Scholarship Finder · Pakistan")
page = st.sidebar.radio("Navigation", [
    "🏠 Home", "🔎 Find Scholarships", "👤 Student Profile",
    "❤️ Favorites", "📊 My Dashboard", "⚖️ Compare",
    "📄 Documents Checklist", "✍️ SOP Helper", "🤖 Scholarship Assistant",
    "🛠️ Admin & Data", "ℹ️ About"
])
st.sidebar.markdown("---")
st.sidebar.caption("Roman Urdu + English | Free & open-source project")

# ----------------------------- HERO -----------------------------------
st.markdown("""
<div class="hero">
<h1>🕊️ Parwaz</h1>
<p>Your Future. Your Opportunity.<br>Pakistan ki scholarships discover karein aur apni education journey ko agay barhayein.</p>
</div>
""", unsafe_allow_html=True)

scholarships = load_scholarships()
profile = st.session_state.profile

if page == "🏠 Home":
    st.subheader("Welcome to Parwaz!")
    st.write("Apni profile complete karein, scholarships explore karein aur deadlines miss na karein.")
    a,b,c = st.columns(3)
    a.metric("Scholarships listed", len(scholarships))
    b.metric("Saved scholarships", len(st.session_state.favorites))
    c.metric("Applications tracked", len(st.session_state.tracker))
    st.info("Start karne ke liye Student Profile complete karein. Official deadline aur eligibility hamesha provider ki website par confirm karein.")
    if scholarships:
        st.subheader("Featured opportunities")
        for i, s in enumerate(scholarships[:3]):
            scholarship_card(s, profile, f"home_{i}")
    else:
        st.warning("Abhi verified scholarship records add nahi kiye gaye. Admin & Data page se records add karein ya Google Sheets CSV connect karein.")

elif page == "👤 Student Profile":
    st.subheader("🎓 Student Profile")
    st.write("Yeh details scholarship matching ke liye use hongi.")
    with st.form("profile_form"):
        name = st.text_input("Your name (optional)", profile.get("name",""))
        level = st.selectbox("Degree level", ["Bachelors","Masters","PhD","Intermediate","Diploma"],
                             index=["Bachelors","Masters","PhD","Intermediate","Diploma"].index(profile.get("level","Bachelors"))
                             if profile.get("level","Bachelors") in ["Bachelors","Masters","PhD","Intermediate","Diploma"] else 0)
        field = st.selectbox("Area of interest", [
            "Computer Science / IT","Engineering","Medical / Health Sciences","Business",
            "Social Sciences","Arts & Humanities","Natural Sciences","Agriculture","General"
        ], index=0)
        province = st.selectbox("Domicile / Province", [
            "Punjab","Sindh","Khyber Pakhtunkhwa","Balochistan","Islamabad","Gilgit-Baltistan","Azad Jammu & Kashmir"
        ])
        if st.form_submit_button("Save my profile", type="primary"):
            st.session_state.profile = {"name":name,"level":level,"field":field,"province":province}
            st.success("Profile save ho gayi!")
            st.rerun()
    st.caption("Privacy: is starter version mein profile sirf current browser session mein rehti hai.")

elif page == "🔎 Find Scholarships":
    st.subheader("🔎 Find your opportunity")
    if not scholarships:
        st.warning("Scholarship data abhi available nahi. Admin & Data mein verified records add karein.")
    else:
        query = st.text_input("Smart search", placeholder="e.g. Masters scholarship for computer science in Punjab")
        f1,f2,f3,f4 = st.columns(4)
        level_filter = f1.selectbox("Degree", ["All","Bachelors","Masters","PhD","Intermediate","Diploma"])
        field_filter = f2.selectbox("Field", ["All","Computer Science / IT","Engineering","Medical / Health Sciences","Business","Social Sciences","Arts & Humanities","Natural Sciences","Agriculture","General"])
        availability_filter = f3.selectbox("Availability", ["All","Open","Upcoming","Closed","Not specified"])
        sort = f4.selectbox("Sort by", ["Best match","Nearest deadline","Name"])
        ordered, used_faiss = semantic_order(query, scholarships)
        if query and not used_faiss:
            st.caption("Semantic search unavailable; showing keyword/profile-filter results.")
        filtered = []
        for s in ordered:
            record_status = str(s.get("status", "")).strip().title()
            if availability_filter != "All":
                wanted_status = "" if availability_filter == "Not specified" else availability_filter
                if record_status != wanted_status:
                    continue
            if level_filter != "All" and level_filter not in as_list(s.get("degree_levels","")) and "All" not in as_list(s.get("degree_levels","")):
                continue
            if field_filter != "All" and field_filter not in as_list(s.get("fields","")) and "All" not in as_list(s.get("fields","")) and "General" not in as_list(s.get("fields","")):
                continue
            if query and not used_faiss:
                hay = " ".join(str(s.get(k,"")) for k in ["name","provider","description","eligibility","fields"]).lower()
                if not any(w.lower() in hay for w in query.split() if len(w)>2):
                    continue
            filtered.append(s)
        if sort == "Best match":
            filtered.sort(key=lambda x: match_score(x, profile)[0], reverse=True)
        elif sort == "Nearest deadline":
            filtered.sort(key=lambda x: days_left(x.get("deadline","")) if days_left(x.get("deadline","")) is not None else 999999)
        else:
            filtered.sort(key=lambda x: x.get("name","").lower())
        st.write(f"**{len(filtered)} opportunities found**")
        for i,s in enumerate(filtered):
            scholarship_card(s, profile, f"find_{i}")

elif page == "❤️ Favorites":
    st.subheader("❤️ Your saved scholarships")
    saved = [s for s in scholarships if s.get("name") in st.session_state.favorites]
    if not saved: st.info("Abhi koi favorite save nahi. Find Scholarships se ♡ Save karein.")
    for i,s in enumerate(saved): scholarship_card(s, profile, f"favpage_{i}")

elif page == "📊 My Dashboard":
    st.subheader("📊 Your application dashboard")
    x,y,z = st.columns(3)
    x.metric("Saved", len(st.session_state.favorites))
    y.metric("In progress", sum(v=="In progress" for v in st.session_state.tracker.values()))
    z.metric("Submitted", sum(v=="Submitted" for v in st.session_state.tracker.values()))
    if st.session_state.tracker:
        st.write("**Application tracker**")
        st.dataframe(pd.DataFrame([{"Scholarship":k,"Status":v} for k,v in st.session_state.tracker.items()]), use_container_width=True)
    else: st.info("Scholarships explore karke application status update karein.")
    upcoming = [(s,days_left(s.get("deadline",""))) for s in scholarships]
    upcoming = [(s,d) for s,d in upcoming if d is not None and d >= 0]
    if upcoming:
        st.write("**Upcoming deadlines**")
        for s,d in sorted(upcoming,key=lambda x:x[1])[:5]:
            st.write(f"• {s['name']} — {d} days left")

elif page == "⚖️ Compare":
    st.subheader("⚖️ Compare scholarships")
    names = [s.get("name") for s in scholarships]
    chosen = st.multiselect("Select up to 3 scholarships", names, max_selections=3)
    selected = [s for s in scholarships if s.get("name") in chosen]
    if selected:
        rows = []
        for s in selected:
            score,_ = match_score(s,profile)
            rows.append({"Scholarship":s.get("name"),"Provider":s.get("provider"),
                         "Degree":s.get("degree_levels"),"Fields":s.get("fields"),
                         "Deadline":s.get("deadline") or "Not confirmed",
                         "Availability":s.get("status") or "Not specified",
                         "Match":f"{score}%","Last checked":s.get("checked_on")})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

elif page == "📄 Documents Checklist":
    st.subheader("📄 Documents checklist")
    st.write("Apni application ke documents tick karein. Progress current session mein save hogi.")
    for doc in DOCS:
        checked = st.checkbox(doc, value=st.session_state.checklist.get(doc,False), key=f"doc_{doc}")
        st.session_state.checklist[doc] = checked
    done = sum(st.session_state.checklist.values())
    st.progress(done/len(DOCS))
    st.caption(f"{done} / {len(DOCS)} documents ready")

elif page == "✍️ SOP Helper":
    st.subheader("✍️ Statement of Purpose helper")
    st.info("Yeh offline draft helper hai. Isay apni asli achievements aur goals ke mutabiq edit karein; fabricated achievements add na karein.")
    full_name = st.text_input("Name")
    course = st.text_input("Degree / program you want to study")
    institution = st.text_input("Target university")
    goals = st.text_area("Your goals, achievements and why you need this scholarship")
    if st.button("Generate SOP draft", type="primary"):
        if not course or not goals:
            st.error("Program aur apne goals zaroor likhein.")
        else:
            draft = f"""Statement of Purpose

My name is {full_name or '[Your name]'}. I am applying for support to pursue {course} at {institution or '[University name]'}.

My academic interests and future goals are closely connected to this field. {goals}

This scholarship would help me focus on my education and work towards making a positive contribution to my community and Pakistan. I understand the responsibilities that come with this opportunity and will work hard to make the most of it.

Thank you for considering my application.

Sincerely,
{full_name or '[Your name]'}"""
            st.text_area("Your editable draft", draft, height=300)

elif page == "🤖 Scholarship Assistant":
    from groq import Groq
    from groq import AuthenticationError, RateLimitError, APIConnectionError, APIStatusError

    st.subheader("🤖 Parwaz AI Scholarship Assistant")
    st.caption("GPT-OSS 120B · Roman Urdu + English · Verified Parwaz data")

    question = st.text_area(
        "Apna sawal likhein",
        placeholder="Punjab ke students ke liye Masters scholarships konsi hain?",
        height=100
    )

    if st.button("Ask Parwaz AI", type="primary"):
        if not question.strip():
            st.warning("Pehle apna sawal likhein.")
        else:
            try:
                api_key = st.secrets.get("GROQ_API_KEY", "")
                model_name = st.secrets.get("GROQ_MODEL", "openai/gpt-oss-120b")

                if not api_key:
                    st.error("GROQ_API_KEY Streamlit Secrets mein configure nahi hai.")
                else:
                    # Retrieve a small, relevant set of records; never invent listings.
                    if scholarships:
                        matches, _ = semantic_order(question, scholarships)
                        if not FAISS_AVAILABLE:
                            terms = [w.lower() for w in question.split() if len(w) > 2]
                            matches = sorted(
                                scholarships,
                                key=lambda s: sum(
                                    term in " ".join(
                                        str(s.get(k, "")) for k in
                                        ["name", "provider", "description", "eligibility", "fields", "degree_levels"]
                                    ).lower()
                                    for term in terms
                                ),
                                reverse=True
                            )
                        relevant_records = matches[:8]
                    else:
                        relevant_records = []

                    # Keep context compact to reduce token use and protect student privacy.
                    allowed_fields = [
                        "name", "provider", "degree_levels", "fields", "provinces",
                        "description", "eligibility", "deadline", "source_url",
                        "checked_on", "documents", "status"
                    ]
                    compact_records = [
                        {key: str(record.get(key, ""))[:1200] for key in allowed_fields}
                        for record in relevant_records
                    ]
                    context_text = json.dumps(compact_records, ensure_ascii=False)

                    system_prompt = """
You are Parwaz AI, a careful scholarship assistant for students in Pakistan.

Language:
- Reply in the same language as the student.
- If the student writes Roman Urdu, reply in simple Roman Urdu.
- Otherwise reply in clear English.

Scholarship accuracy rules:
- Use ONLY the supplied Parwaz records for specific scholarship names, providers,
  deadlines, eligibility, funding amounts, documents, and official links.
- Never invent a scholarship, deadline, eligibility rule, amount, or URL.
- If no matching record or a detail is missing, say clearly that this information
  is not available in the verified Parwaz database.
- Do not say a student is officially selected or guaranteed eligible.
- Explain that the provider's official website is the final authority.
- You may give general application guidance, but clearly distinguish it from
  verified scholarship information.
- Do not request or expose sensitive personal information unnecessarily.
Keep the answer helpful, structured, and concise.
"""

                    client = Groq(api_key=api_key, max_retries=1, timeout=45.0)
                    with st.spinner("Parwaz AI jawab tayar kar raha hai..."):
                        completion = client.chat.completions.create(
                            model=model_name,
                            messages=[
                                {"role": "system", "content": system_prompt},
                                {
                                    "role": "user",
                                    "content": (
                                        "VERIFIED PARWAZ SCHOLARSHIP RECORDS (JSON):\n"
                                        + context_text
                                        + "\n\nSTUDENT QUESTION:\n"
                                        + question
                                    )
                                }
                            ],
                            max_completion_tokens=700
                        )

                    answer = completion.choices[0].message.content
                    if answer and answer.strip():
                        st.markdown("### 🕊️ Parwaz AI ka jawab")
                        st.markdown(answer)
                    else:
                        st.warning("AI se readable response nahi mila.")

                    if not scholarships:
                        st.info(
                            "Parwaz database abhi empty hai. AI general guidance de sakta hai, "
                            "lekin specific verified scholarships list nahi kar sakta. "
                            "Admin & Data ya Google Sheets se official records add karein."
                        )
                    st.caption("Official deadlines aur eligibility provider ki website par confirm karein.")

            except AuthenticationError:
                st.error("Groq API key invalid hai. Groq Console mein key check karein.")
            except RateLimitError:
                st.error(
                    "Groq free quota ya rate limit filhal khatam hai. "
                    "Quota reset hone par dobara try karein; paid plan activate karna zaroori nahi."
                )
            except APIConnectionError:
                st.error("Groq service se connection nahi ho saka. Kuch der baad dobara try karein.")
            except APIStatusError as error:
                st.error(f"Groq API error (HTTP {error.status_code}). Model availability aur API status check karein.")
            except Exception as error:
                st.error(f"AI request complete nahi hui: {error}")

elif page == "🛠️ Admin & Data":
    st.subheader("🛠️ Admin & scholarship data")
    st.warning("Public deployment mein admin page ko authentication ke baghair expose na karein. Is starter page ko local testing ke liye samjhein.")
    with st.expander("Add a verified scholarship"):
        with st.form("add_scholarship"):
            name = st.text_input("Scholarship name")
            provider = st.text_input("Provider / organization")
            degree = st.text_input("Degree levels (comma separated)", "Bachelors,Masters")
            fields = st.text_input("Fields (comma separated)", "General")
            provinces = st.text_input("Eligible provinces (comma separated)", "Pakistan")
            description = st.text_area("Short description")
            eligibility = st.text_area("Eligibility conditions")
            deadline = st.text_input("Deadline (YYYY-MM-DD; blank if not confirmed)")
            source = st.text_input("Official source URL")
            checked = st.date_input("Date checked", value=date.today())
            documents = st.text_input("Documents (comma separated)", ", ".join(DOCS[:5]))
            availability = st.selectbox("Availability status", ["Open", "Upcoming", "Closed"])
            submitted = st.form_submit_button("Add scholarship")
            if submitted:
                if not name or not source.startswith("https://"):
                    st.error("Name aur valid official HTTPS source URL zaroori hain.")
                else:
                    st.session_state.admin_scholarships.append({
                        "id":str(len(st.session_state.admin_scholarships)+1),"name":name,
                        "provider":provider,"degree_levels":degree,"fields":fields,
                        "provinces":provinces,"description":description,"eligibility":eligibility,
                        "deadline":deadline,"source_url":source,"checked_on":str(checked),
                        "documents":documents,"status":availability
                    })
                    st.success("Record current session mein add ho gaya.")
                    st.rerun()
    st.write(f"Loaded records: **{len(scholarships)}**")
    if scholarships:
        st.dataframe(pd.DataFrame(scholarships), use_container_width=True)
        csv = pd.DataFrame(scholarships).to_csv(index=False).encode("utf-8")
        st.download_button("Download scholarship data CSV", csv, "parwaz_scholarships.csv", "text/csv")
    st.markdown("**Google Sheets connection:** CSV ko web par publish karein, phir Streamlit Secrets mein `SCHOLARSHIP_CSV_URL` set karein. Sheet ke columns: `id, name, provider, degree_levels, fields, provinces, description, eligibility, deadline, source_url, checked_on, documents, status`.")
    with st.form("feedback_form"):
        st.write("**Report incorrect information**")
        issue_name = st.text_input("Scholarship name")
        issue_message = st.text_area("What needs correction?")
        if st.form_submit_button("Send feedback"):
            con=sqlite3.connect(DB_PATH); con.execute(
                "INSERT INTO feedback(scholarship,message,created_at) VALUES(?,?,?)",
                (issue_name,issue_message,datetime.now().isoformat()))
            con.commit(); con.close()
            st.success("Feedback is saved in this app instance.")

elif page == "ℹ️ About":
    st.subheader("About Parwaz")
    st.write("Parwaz aik student-focused scholarship discovery tool hai jo Pakistan ki opportunities ko aik jagah organize karne ke liye banaya gaya hai.")
    st.warning("Important: Parwaz kisi scholarship provider ka official platform nahi. Eligibility, availability, funding aur deadlines hamesha official source se verify karein.")
    st.write("Data quality rule: har listing ke saath official source URL aur last-checked date honi chahiye.")
    st.write("Privacy note: is starter version mein favorites, profile, tracker aur checklist browser session mein rehte hain. Streamlit Cloud par local files persistent database ka substitute nahi hain.")
    st.write("Semantic search: FAISS + FastEmbed optional hai; package install/model download fail ho to app basic search par fallback karegi.")

st.markdown("---")
st.caption("🕊️ Parwaz Scholarship Finder · Independent student information tool · Always verify details with official providers.")
