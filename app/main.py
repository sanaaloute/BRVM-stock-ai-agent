"""Single entry point: FastAPI app. Run with: python main.py or uvicorn app.main:app."""
from __future__ import annotations

import logging

from app.api.app_factory import create_app
from app.services.lifespan import api_lifespan as lifespan

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

app = create_app()
