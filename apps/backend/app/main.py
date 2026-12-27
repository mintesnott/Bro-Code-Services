import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.api.routes import health
from app.core.config import settings
from app.services.expiry_scheduler import expiry_scheduler_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler_task = asyncio.create_task(
        expiry_scheduler_loop(),
        name="expiry-scheduler",
    )
    try:
        yield
    finally:
        scheduler_task.cancel()
        await asyncio.gather(scheduler_task, return_exceptions=True)


app = FastAPI(
    lifespan=lifespan,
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




