from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.backend.app.core.config import ALLOWED_ORIGINS
from apps.backend.app.routers.assistant import router as assistant_router
from apps.backend.app.routers.assistant import pilot_router
from apps.backend.app.routers.google import router as google_router
from apps.backend.app.routers.health import router as health_router
from apps.backend.app.routers.profiles import router as profiles_router
from apps.backend.app.routers.auth import router as auth_router
from apps.backend.app.routers.tasks import router as tasks_router
from apps.backend.app.routers.notes import router as notes_router
from apps.backend.app.routers.files import router as files_router
from apps.backend.app.routers.reminders import router as reminders_router
from apps.backend.app.routers.telegram import router as telegram_router
from apps.backend.app.routers.worker import router as worker_router

app = FastAPI(
    title="IKAROS API",
    version="1.0.0",
    description="Backend principal de IKAROS"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(health_router)
app.include_router(profiles_router)
app.include_router(auth_router)
app.include_router(tasks_router)
app.include_router(notes_router)
app.include_router(files_router)
app.include_router(reminders_router)
app.include_router(assistant_router)
app.include_router(pilot_router)
app.include_router(telegram_router)
app.include_router(google_router)
app.include_router(worker_router)


@app.get("/")
def root():
    return {
        "message": "Bienvenido a IKAROS 🚀"
    }
