from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router

app = FastAPI(
    title="SkillFinder API",
    version="2.0.0",
    description="Search GitHub live for AI agent skills and instruction files.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "app": "SkillFinder API", "version": "2.0.0"}


@app.get("/")
async def root():
    return {"message": "Welcome to SkillFinder API.", "endpoints": ["/api/agents", "/api/search", "/api/suggest", "/health"]}
