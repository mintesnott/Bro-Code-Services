from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.router import api_router
from app.db.session import engine
from app.api.routes import health


app = FastAPI(
    title="Bro Code 5G API",
    description="Backend API for the Bro Code 5G Sales Automation System",
    version="0.1.0",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.FRONTEND_ORIGINS.split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(health.router)


@app.get("/")
async def root():
    return {
        "message": "Welcome to Bro Code 5G API",
        "status": "running",
        "version": "0.1.0",
    }




