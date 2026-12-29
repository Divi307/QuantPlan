"""Settings: model name, API key, paths and limits. The model name is set only here."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
LOG_DIR = BACKEND_DIR / "logs"
DEFAULTS_DIR = BACKEND_DIR / "app" / "defaults"

# Real environment variables win over the .env file (this is what Docker/Azure will use).
load_dotenv(BACKEND_DIR / ".env")

GEMMA_MODEL = os.getenv("GEMMA_MODEL_OVERRIDE") or "gemma-4-26b-a4b-it"
if not GEMMA_MODEL.startswith("gemma-"):
    raise RuntimeError(f"Only Gemma models are allowed, but the model is set to '{GEMMA_MODEL}'.")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
ENABLE_THINKING = os.getenv("ENABLE_THINKING", "").lower() == "true"

MAX_IMAGE_SIDE_PX = 2000
READ_LIMIT_S = 300  # for one sheet, counted while Gemma is answering
PLAN_LIMIT_S = 60  # for choosing the work, in addition; without an answer the rules choose
RELOOK_LIMIT_S = 60  # of it for the second look; Gemma can go round in circles there

# The built Angular app; served by the backend when it exists.
STATIC_DIR = Path(os.getenv("STATIC_DIR") or BACKEND_DIR.parent / "frontend" / "dist" / "frontend" / "browser")

# Only matters for a separate browser frontend.
CORS_ORIGINS = ["http://localhost:4200"]
if os.getenv("FRONTEND_ORIGIN"):
    CORS_ORIGINS.append(os.environ["FRONTEND_ORIGIN"])
