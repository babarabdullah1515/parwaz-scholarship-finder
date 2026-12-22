
import os

# Supabase configuration
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv(
    "SUPABASE_SERVICE_ROLE_KEY", ""
)

# Groq AI configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv(
    "GROQ_MODEL", "openai/gpt-oss-120b"
)

# Website collection settings
REQUEST_TIMEOUT = 30
MAX_RETRIES = 2
REQUEST_DELAY = 2

USER_AGENT = "ParwazAI/2.0 Scholarship Discovery"

# Database tables
SOURCES_TABLE = "scholarship_sources"
OPPORTUNITIES_TABLE = "opportunities"
LOGS_TABLE = "automation_logs"

# Safety settings
DRY_RUN = os.getenv(
    "DRY_RUN", "true"
).lower() != "false"
