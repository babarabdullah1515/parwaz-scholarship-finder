
import os

# Secure database configuration
DB_HOST = "aws-1-eu-west-1.pooler.supabase.com"
DB_PORT = 5432
DB_NAME = "postgres"
DB_USER = "parwaz_automation.lmrcgoonrcbanwmlnmfz"
DB_PASSWORD = os.getenv("PARWAZ_DB_PASSWORD", "")

# AI configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Collector settings
REQUEST_TIMEOUT = 30
MAX_RETRIES = 2
REQUEST_DELAY = 2
USER_AGENT = "ParwazAI/2.0 Scholarship Discovery"

# Database tables
SOURCES_TABLE = "scholarship_sources"
OPPORTUNITIES_TABLE = "opportunities"
LOGS_TABLE = "automation_logs"

# Safety settings
DRY_RUN = os.getenv("DRY_RUN", "true").lower() != "false"
