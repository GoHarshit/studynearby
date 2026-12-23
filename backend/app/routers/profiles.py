from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException
from app.db import get_db
from app.dependencies import get_current_user
from app.schemas import ProfileResponse, ProfileUpdate

router = APIRouter(prefix="/profiles", tags=["Profiles"])


def helper_rating_summary(db, helper_id):
    ratings = []
    for order in db.marketplace_orders.find({"helper_id": helper_id}):
        rating = order.get("helper_rating")
        if not rating:
            continue
        ratings.append(
            {
                "score": rating["score"],
                "comment": rating.get("comment"),
                "created_at": rating["created_at"],
                "late_delivery": rating.get("late_delivery", False),
                "delay_days": rating.get("delay_days"),
            }
        )

    ratings.sort(key=lambda item: item["created_at"], reverse=True)
    return {
        "rating_average": (
            round(sum(item["score"] for item in ratings) / len(ratings), 2)
            if ratings
            else None
        ),
        "rating_count": len(ratings),
        "reviews": ratings[:20],
    }


@router.get("/me", response_model=ProfileResponse)
def get_my_profile(user=Depends(get_current_user), db=Depends(get_db)):
    p = db.profiles.find_one({"user_id": user["id"]})
    if not p:
        raise HTTPException(404, "Profile not found")
    result = {
        key: p.get(key)
        for key in ("bio", "skills", "experience", "availability", "hourly_rate")
    }
    result["portfolio"] = p.get("portfolio", [])
    if user["role"] == "helper":
        result.update(
            {
                key: value
                for key, value in helper_rating_summary(db, user["id"]).items()
                if key != "reviews"
            }
        )
    return result


@router.get("/helpers/{helper_id}")
def get_helper_profile(helper_id: str, db=Depends(get_db)):
    try:
        helper_object_id = ObjectId(helper_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid helper ID")

    helper = db.users.find_one(
        {"_id": helper_object_id, "role": "helper", "is_active": {"$ne": False}}
    )
    if not helper:
        raise HTTPException(status_code=404, detail="Helper profile not found")

    profile = db.profiles.find_one({"user_id": helper_id}) or {}
    return {
        "id": helper_id,
        "full_name": helper["full_name"],
        "city": helper.get("city"),
        "locality": helper.get("locality"),
        "bio": profile.get("bio"),
        "skills": profile.get("skills"),
        "experience": profile.get("experience"),
        "availability": profile.get("availability", "unavailable"),
        "portfolio": profile.get("portfolio", []),
        "hourly_rate": profile.get("hourly_rate"),
        **helper_rating_summary(db, helper_id),
    }


@router.put("/me", response_model=ProfileResponse)
def update_my_profile(
    payload: ProfileUpdate, user=Depends(get_current_user), db=Depends(get_db)
):
    if user["role"] != "helper" and payload.hourly_rate is not None:
        raise HTTPException(400, "Only helpers can set a rate")
    profile = db.profiles.find_one({"user_id": user["id"]}) or {}
    values = {
        "bio": payload.bio,
        "skills": payload.skills if user["role"] == "helper" else None,
        "hourly_rate": payload.hourly_rate if user["role"] == "helper" else None,
    }
    if user["role"] == "helper":
        values.update(
            {
                "experience": (
                    payload.experience
                    if "experience" in payload.model_fields_set
                    else profile.get("experience")
                ),
                "availability": (
                    payload.availability
                    if "availability" in payload.model_fields_set
                    else profile.get("availability", "unavailable")
                ),
                "portfolio": (
                    [item.model_dump(mode="json") for item in payload.portfolio]
                    if "portfolio" in payload.model_fields_set
                    else profile.get("portfolio", [])
                ),
            }
        )
    else:
        values.update(
            {"experience": None, "availability": None, "portfolio": []}
        )
    db.profiles.update_one({"user_id": user["id"]}, {"$set": values}, upsert=True)
    if user["role"] == "helper":
        values.update(
            {
                key: value
                for key, value in helper_rating_summary(db, user["id"]).items()
                if key != "reviews"
            }
        )
    return values
