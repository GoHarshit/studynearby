from fastapi import APIRouter, Depends, HTTPException
from app.db import get_db
from app.dependencies import get_current_user
from app.schemas import ProfileResponse, ProfileUpdate

router = APIRouter(prefix="/profiles", tags=["Profiles"])


@router.get("/me", response_model=ProfileResponse)
def get_my_profile(user=Depends(get_current_user), db=Depends(get_db)):
    p = db.profiles.find_one({"user_id": user["id"]})
    if not p:
        raise HTTPException(404, "Profile not found")
    return {k: p.get(k) for k in ("bio", "skills", "hourly_rate")}


@router.put("/me", response_model=ProfileResponse)
def update_my_profile(
    payload: ProfileUpdate, user=Depends(get_current_user), db=Depends(get_db)
):
    if user["role"] != "helper" and payload.hourly_rate is not None:
        raise HTTPException(400, "Only helpers can set a rate")
    values = {
        "bio": payload.bio,
        "skills": payload.skills if user["role"] == "helper" else None,
        "hourly_rate": payload.hourly_rate if user["role"] == "helper" else None,
    }
    db.profiles.update_one({"user_id": user["id"]}, {"$set": values}, upsert=True)
    return values
