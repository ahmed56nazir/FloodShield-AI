from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.ai_agents import router as agents_router
from backend.api.auth import router as auth_router
from backend.api.flood import router as flood_router
from backend.api.incidents import router as incidents_router
from backend.api.public import router as public_router
from backend.api.resources import router as resources_router
from backend.core.config import get_cors_origins, is_production
from backend.database.db import initialize_database

prod = is_production()

app = FastAPI(
    title="FloodShield AI API",
    description="AI-Powered Disaster Response Coordination System",
    version="2.0.0",
    docs_url=None if prod else "/docs",
    redoc_url=None if prod else "/redoc",
    openapi_url=None if prod else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Exception)
async def safe_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred. Please try again later."},
    )


initialize_database()

app.include_router(public_router)
app.include_router(auth_router)
app.include_router(incidents_router)
app.include_router(resources_router)
app.include_router(flood_router)
app.include_router(agents_router)


@app.get("/")
def home():
    return {
        "project": "FloodShield AI",
        "status": "operational",
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}
