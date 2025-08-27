from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Routers
from app.routers.email_router import router as email_router

app = FastAPI(
    title="Banking Email Agent API",
    version="0.1.0",
    description="Drafts user emails about missing KYC/profile fields via an Ollama-backed agent.",
)

# CORS: allow everything (tighten for prod)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # set specific origins for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount routers
app.include_router(email_router)

# Optional health check
@app.get("/health")
def health():
    return {"status": "ok"}
