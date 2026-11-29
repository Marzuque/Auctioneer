"""Auctioneer API.  Run:  uvicorn app.main:app --reload   (docs at /docs)"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import valuation
from .config import get_settings
from .routers import appraisals, orgs, vehicles, watchlist

log = logging.getLogger("auctioneer")


@asynccontextmanager
async def lifespan(app: FastAPI):
    path = get_settings().model_path
    try:
        app.state.valuator = valuation.load(path)
        log.warning("Loaded valuation model %s from %s", app.state.valuator.version, path)
    except (OSError, ValueError) as e:
        # Keep serving everything else; POST /appraisals answers 503 until a model is in place.
        app.state.valuator = None
        log.warning("No valuation model loaded (%s): %s", path, e)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Auctioneer API", version="0.1.0", lifespan=lifespan,
                  description="Backend for the Auctioneer car auction assistant. "
                              "Send the Supabase access token as `Authorization: Bearer <token>`.")
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins,
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    for r in (orgs.router, vehicles.router, appraisals.router, watchlist.router):
        app.include_router(r)

    @app.get("/health", tags=["ops"])
    def health():
        v = app.state.valuator
        return {"status": "ok", "model_version": v.version if v else None}

    return app


app = create_app()
