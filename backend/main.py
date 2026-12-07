from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from paths import UPLOADS_DIR, WEB_DIR

# Created here (not only in lifespan) because the static mount below needs it at
# import time, and before the database module opens fec.db in the same folder
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

from database import Base, engine, run_migrations  # noqa: E402
from routers import batches, detections, images, inference, overlaps, reports  # noqa: E402

APP_ID = "fec-combined"   # /health answers with this, so the desktop app can tell its own server apart


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create all DB tables, then apply additive column migrations
    Base.metadata.create_all(bind=engine)
    run_migrations()
    # Warm up the ML model (combined.onnx)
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
    return {"status": "ok", "app": APP_ID}


# The web pages. In the desktop app the frontend is exported to static files
# (frontend: npm run export) and served from here, so one program on one port
# serves everything and Node is not needed. When run from source (no web/
# folder) the pages come from `npm run dev` on :3001 as before.
# Mounted last: the API routes and /uploads above take precedence.
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
