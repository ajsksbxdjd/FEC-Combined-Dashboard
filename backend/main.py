from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from database import Base, engine, run_migrations
from routers import batches, detections, images, inference, overlaps, reports

STORAGE_ROOT = Path(__file__).parent / "storage"
UPLOADS_DIR = STORAGE_ROOT / "uploads"
MODELS_DIR = STORAGE_ROOT / "models"
# Created here (not only in lifespan) because the static mount below needs it at import time
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure directories exist before mounting static files
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    # Create all DB tables, then apply additive column migrations
    Base.metadata.create_all(bind=engine)
    run_migrations()
    # Warm up the ML model (combined.pt)
    try:
        from ml.detector import load_models
        load_models()
    except Exception as e:
        print(f"[startup] Model warm-up failed: {e}")
    yield


app = FastAPI(title="FEC Combined API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # allow any origin (localhost or LAN IP)
    allow_credentials=False,    # must be False when allow_origins=["*"]
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve uploaded images as static files
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")

# Register routers
app.include_router(batches.router)
app.include_router(images.router)
app.include_router(detections.router)
app.include_router(inference.router)
app.include_router(reports.router)
app.include_router(overlaps.router)


@app.get("/health")
def health():
    return {"status": "ok"}
