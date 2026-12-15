from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.api.router import register_fetcher_routes
from app.database import init_db
from app.scheduler import start_scheduler, stop_scheduler

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure DB tables exist before background fetchers start writing snapshots
    await init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title="Datapi",
    description="Open-source modular API for Sri Lankan public financial and energy data.",
    version="1.0.0",
    docs_url=None,
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Walk app/fetchers/ and mount individual, deep-query, and aggregate GET routes
register_fetcher_routes(app)


@app.get("/")
async def root():
    return {
        "name": "Datapi",
        "docs": "/redoc",
        "health": "/api/v1/health",
    }
