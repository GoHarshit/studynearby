from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import PyMongoError

from app.core.config import settings
from app.db import client, ensure_indexes

from app.routers import (
    auth,
    profiles,
    ads,
    attachments,
    conversations,
    chat,
    marketplace,
    payments,
    payout_onboarding,
    support,
    admin,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Check MongoDB connection
    client.admin.command("ping")

    # Create database indexes
    ensure_indexes()

    print("StudyNearby database connected successfully")

    yield

    # Close MongoDB connection
    client.close()


app = FastAPI(
    title="StudyNearby API",
    description=(
        "Student assignment marketplace with advertisements, "
        "private messaging, price negotiation, orders "
        "and payment integration."
    ),
    version="0.4.0",
    lifespan=lifespan,
)


# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {
        "message": "Welcome to StudyNearby API",
        "status": "running",
        "docs": "/docs",
    }


# Health endpoint
@app.get("/health", tags=["Health"])
def health():
    try:
        client.admin.command("ping")
    except PyMongoError as exc:
        raise HTTPException(
            status_code=503, detail="MongoDB is unavailable"
        ) from exc

    return {"status": "ok", "service": "StudyNearby API", "database": "mongodb"}


# Authentication
app.include_router(auth.router)

# User profiles
app.include_router(profiles.router)

# Advertisement marketplace
app.include_router(ads.router)

# Advertisement document uploads
app.include_router(attachments.router)

# Private conversations
app.include_router(conversations.router)

# Chat messages
app.include_router(chat.router)

# Existing marketplace and order functionality
app.include_router(marketplace.router)

# Existing payment functionality
app.include_router(payments.router)

# Helper payout onboarding
app.include_router(payout_onboarding.router)

# User support tickets
app.include_router(support.router)

# Separate support and marketplace administration portal
app.include_router(admin.router)
