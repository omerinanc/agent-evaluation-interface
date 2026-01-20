"""UI application entrypoint (separate container)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure repo root and evaluation_interface are on sys.path
BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent

sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "src"))

from ui.router import router as ui_router  # noqa: E402


def create_app() -> FastAPI:
    """Create and configure the UI FastAPI app."""
    app = FastAPI(
        title="Evaluation Interface",
        description="UI for CSV-based evaluation of the matcher agent.",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(ui_router)

    return app


def main() -> None:
    """Run the UI server."""
    import uvicorn

    host = os.getenv("UI_HOST", "0.0.0.0")
    port = int(os.getenv("UI_PORT", "8001"))

    uvicorn.run(
        create_app(),
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
