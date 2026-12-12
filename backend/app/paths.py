from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
REPO_ROOT = BACKEND_DIR.parent
SANDBOX_ROOT = REPO_ROOT / "sandbox"
DATA_DIR = REPO_ROOT / "data"
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
EVALS_AUTO = REPO_ROOT / "evals" / "cases" / "auto"
