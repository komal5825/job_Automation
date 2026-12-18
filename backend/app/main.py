from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import agent, analytics, applications, auth, health, outcomes, jobs, preferences, profile, resumes, sources, tailored
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    sched = None
    if get_settings().enable_scheduler:
        from app.services.discovery.scheduler import start
        sched = start()
    yield
    if sched:
        sched.shutdown(wait=False)


app = FastAPI(title="ATS System API", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Agent-Token"],
)

for r in (health, auth, profile, resumes, preferences, sources, jobs, tailored, applications, outcomes, agent, analytics):
    app.include_router(r.router, prefix="/api")
