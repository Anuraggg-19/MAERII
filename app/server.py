"""
FastAPI server for the MAERII Knowledge Engine demo.

Endpoints:
  GET  /api/materials              → list all 115 MFP items (from Neo4j)
  GET  /api/materials/{mfp_id}     → full detail + graph neighbors (from Neo4j)
  POST /api/materials/{mfp_id}/market     → real-time market analysis (Serper + LLM)
  POST /api/materials/{mfp_id}/categories → product categories, processes & skills (LLM + cache)

Static frontend served at /
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on the path
PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.neo4j_client import list_materials, get_material_detail, get_graph_data, close_driver
from app.market_service import analyze_market_realtime
from app.product_service import get_product_categories
from app.recommendation_service import (
    RecommendationGenerationError,
    RecommendationValidationError,
    generate_recommendations,
)
from app.intelligence_store import latest_payload
from mfp_scraper.local_llm import LocalLLMClient
from app.enhancement_service import (
    EnhancementGenerationError,
    EnhancementValidationError,
    generate_enhancement,
)

# ── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="MAERII Knowledge Engine",
    description="Raw Material Knowledge Engine — Demo API",
    version="0.1.0",
)

# Additive assistant integration; disabled by default and independent of main LLM settings.
from app.assistant.router import router as assistant_router, AssistantContextMiddleware
app.include_router(assistant_router)
app.add_middleware(AssistantContextMiddleware)

# Expert knowledge module (TEKAIM); disabled unless TEKAIM_ENABLED=true.
from app.tekaim.router import router as tekaim_router, status_router as tekaim_status_router
app.include_router(tekaim_status_router)
app.include_router(tekaim_router)


@app.get("/api/health/local-llm")
def api_local_llm_health():
    ready, message = LocalLLMClient().healthcheck()
    return {"ready": ready, "message": message}


class MarketContextRequest(BaseModel):
    """Only the current market evidence needed for recommendation generation."""

    market_summary: dict = Field(...)
    competitor_analysis: dict = Field(default_factory=dict)
    top_products: list[dict] = Field(default_factory=list)
    product_demand_match: dict = Field(default_factory=dict)
    regional_market_fit: list = Field(default_factory=list)
    seasonal_demand: Any = None


class RecommendationRequest(BaseModel):
    artisan_skill_level: str
    budget_constraint: str
    production_time: str
    region_context: str
    cultural_motifs: Optional[str] = None
    market_context: MarketContextRequest


class EnhancementRequest(BaseModel):
    """Request body for product enhancement generation."""
    recommendation: dict = Field(...)
    market_context: MarketContextRequest


# ── API Routes ───────────────────────────────────────────────────────────────

@app.get("/api/materials")
def api_list_materials():
    """List all 87 MFP items with core properties."""
    try:
        materials = list_materials()
        return {"count": len(materials), "materials": materials}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Neo4j query failed: {e}")


@app.get("/api/materials/{mfp_id}")
def api_get_material(mfp_id: int):
    """Get full detail for one MFP item + knowledge graph neighbors."""
    try:
        result = get_material_detail(mfp_id)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Material with mfp_id {mfp_id} not found")
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Neo4j query failed: {e}")


@app.get("/api/materials/{mfp_id}/graph")
def api_get_graph(mfp_id: int):
    """Get knowledge graph data (nodes + edges) for visualization."""
    try:
        result = get_graph_data(mfp_id)
        if result is None:
            raise HTTPException(status_code=404, detail=f"No graph data for mfp_id {mfp_id}")
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Neo4j query failed: {e}")


@app.get("/api/materials/{mfp_id}/intelligence/{task}")
def api_latest_intelligence(mfp_id: int, task: str):
    if task not in {"categories", "market", "recommendations", "marketing"}:
        raise HTTPException(status_code=422, detail="Unknown intelligence task")
    result = latest_payload(mfp_id, task)
    if result is None:
        raise HTTPException(status_code=404, detail="No persisted result found")
    return result


@app.post("/api/materials/{mfp_id}/market")
def api_market_analysis(mfp_id: int):
    """Run real-time market analysis for one MFP item.

    This call takes 20-40 seconds as it makes live API calls
    to Serper (shopping search) and Groq (LLM classification).
    """
    try:
        result = analyze_market_realtime(mfp_id)
        if result.get("status") == "error":
            raise HTTPException(status_code=500, detail=result.get("error", "Unknown error"))
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Market analysis failed: {e}")


@app.post("/api/materials/{mfp_id}/categories")
def api_product_categories(mfp_id: int, refresh: bool = False):
    """Generate product categories with manufacturing processes and skills.

    First call takes 3-6 seconds (LLM generation).
    Subsequent calls return instantly from persistent cache.
    Pass ?refresh=true to force re-generation.
    """
    try:
        result = get_product_categories(mfp_id, refresh=refresh)
        if result.get("status") == "error":
            raise HTTPException(status_code=500, detail=result.get("error", "Unknown error"))
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Product categorization failed: {e}")


@app.post("/api/materials/{mfp_id}/recommend")
def api_recommend_products(mfp_id: int, request: RecommendationRequest):
    """Generate product recommendations from completed categories and live market evidence."""
    try:
        return generate_recommendations(
            mfp_id=mfp_id,
            artisan_skill_level=request.artisan_skill_level,
            budget_constraint=request.budget_constraint,
            production_time=request.production_time,
            region_context=request.region_context,
            cultural_motifs=request.cultural_motifs,
            market_context=request.market_context.dict(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RecommendationValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RecommendationGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Recommendation generation failed: {exc}")


@app.post("/api/materials/{mfp_id}/enhance")
def api_enhance_product(mfp_id: int, request: EnhancementRequest):
    """Generate Product Enhancement AI guidance for a specific recommendation."""
    try:
        return generate_enhancement(
            mfp_id=mfp_id,
            recommendation=request.recommendation,
            market_context=request.market_context.dict(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except EnhancementValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except EnhancementGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Enhancement generation failed: {exc}")


# ── Static Files (Frontend) ─────────────────────────────────────────────────

STATIC_DIR = Path(__file__).parent / "static"
REACT_DIR = PROJECT_ROOT / "frontend" / "dist"


@app.get("/")
def serve_index():
    # Serve the verified React build when installed; preserve no-Node startup fallback.
    index = REACT_DIR / "index.html"
    return FileResponse(
        index if index.is_file() else STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js", include_in_schema=False)
def serve_offline_worker():
    """Opens the website without internet on devices that were prepared for it. Must be served from the root."""
    worker = REACT_DIR / "sw.js"
    if not worker.is_file():
        return Response(status_code=404)
    return FileResponse(worker, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/legacy", include_in_schema=False)
def serve_legacy_index():
    """Rollback view; business API contracts are shared with the React frontend."""
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


# Mount static assets (CSS, JS)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/ui", StaticFiles(directory=str(REACT_DIR), html=True, check_dir=False), name="react")


# ── Lifecycle ────────────────────────────────────────────────────────────────

@app.on_event("shutdown")
def shutdown():
    close_driver()


# ── Entry Point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("  MAERII Knowledge Engine — Demo Server")
    print("  http://localhost:8000")
    print("=" * 50)
    uvicorn.run("app.server:app", host="0.0.0.0", port=8000, reload=True)
