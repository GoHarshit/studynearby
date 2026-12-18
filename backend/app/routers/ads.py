from datetime import datetime, timezone
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
import re

from app.db import get_db
from app.dependencies import get_current_user

from app.models.ad import AdCreate, AdUpdate, AdStatusUpdate, create_ad_document


router = APIRouter(prefix="/ads", tags=["Advertisements"])


# =========================================
# HELPER: SERIALIZE ADVERTISEMENT
# =========================================


def serialize_ad(ad: dict) -> dict:
    if not ad:
        return None

    result = dict(ad)

    result["id"] = str(result.pop("_id"))

    result["student_id"] = str(result["student_id"])

    return result


# =========================================
# HELPER: VALIDATE OBJECT ID
# =========================================


def get_object_id(ad_id: str):
    if not ObjectId.is_valid(ad_id):
        raise HTTPException(status_code=400, detail="Invalid advertisement ID")

    return ObjectId(ad_id)


# =========================================
# CREATE ADVERTISEMENT
# =========================================


@router.post("", status_code=201)
def create_ad(payload: AdCreate, user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "student":
        raise HTTPException(
            status_code=403, detail="Only students can post advertisements"
        )

    # Students can post only in their registered city.
    if payload.city.strip().lower() != user["city"].strip().lower():
        raise HTTPException(
            status_code=400, detail="Advertisement city must match your registered city"
        )

    ad = create_ad_document(payload, user)

    result = db.assignment_ads.insert_one(ad)

    ad["_id"] = result.inserted_id

    return serialize_ad(ad)


# =========================================
# BROWSE ADVERTISEMENTS
# =========================================


@router.get("")
def browse_ads(
    city: str | None = None,
    category: str | None = None,
    search: str | None = None,
    min_budget: int | None = Query(default=None, ge=0),
    max_budget: int | None = Query(default=None, ge=0),
    page: int = Query(default=1, ge=1),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if min_budget is not None and max_budget is not None:
        if min_budget > max_budget:
            raise HTTPException(
                status_code=400, detail="Minimum budget cannot exceed maximum budget"
            )

    filters = {"status": "open"}

    # Helpers see advertisements only in their city.
    if user["role"] == "helper":
        filters["city"] = {
            "$regex": "^" + re.escape(user["city"].strip()) + "$",
            "$options": "i",
        }

    else:
        if city:
            filters["city"] = {
                "$regex": "^" + re.escape(city.strip()) + "$",
                "$options": "i",
            }

    if category:
        filters["category"] = {
            "$regex": "^" + re.escape(category.strip()) + "$",
            "$options": "i",
        }

    # API accepts rupees; MongoDB stores paise.
    if min_budget is not None:
        filters["budget_max_paise"] = {"$gte": min_budget * 100}

    if max_budget is not None:
        filters["budget_min_paise"] = {"$lte": max_budget * 100}

    if search and search.strip():
        filters["$text"] = {"$search": search.strip()}

    cursor = (
        db.assignment_ads.find(filters)
        .sort("created_at", -1)
        .skip((page - 1) * 20)
        .limit(20)
    )

    ads = cursor.to_list(length=20)

    return [serialize_ad(ad) for ad in ads]


# =========================================
# GET MY ADVERTISEMENTS
# =========================================


@router.get("/my")
def my_ads(user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "student":
        raise HTTPException(
            status_code=403, detail="Only students can access their advertisements"
        )

    cursor = (
        db.assignment_ads.find({"student_id": user["id"]})
        .sort("created_at", -1)
        .limit(100)
    )

    return [serialize_ad(ad) for ad in cursor]


# =========================================
# GET SINGLE ADVERTISEMENT
# =========================================


@router.get("/{ad_id}")
def get_ad(ad_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    object_id = get_object_id(ad_id)

    ad = db.assignment_ads.find_one({"_id": object_id})

    if not ad:
        raise HTTPException(status_code=404, detail="Advertisement not found")

    is_owner = ad["student_id"] == user["id"]

    if user["role"] == "helper":
        if user["city"].strip().lower() != ad["city"].strip().lower():
            raise HTTPException(
                status_code=403, detail="Advertisement is not available in your city"
            )

    if ad["status"] == "closed" and not is_owner:
        raise HTTPException(status_code=404, detail="Advertisement not found")

    # Count views only for other users.
    if not is_owner:
        db.assignment_ads.update_one({"_id": object_id}, {"$inc": {"views": 1}})

        ad["views"] = ad.get("views", 0) + 1

    ad["attachments"] = [
        {
            "id": str(attachment["_id"]),
            "filename": attachment["filename"],
            "content_type": attachment["content_type"],
            "size": attachment["size"],
        }
        for attachment in db.ad_attachments.find({"ad_id": object_id}).sort(
            "created_at", 1
        )
    ]

    return serialize_ad(ad)


# =========================================
# UPDATE ADVERTISEMENT
# =========================================


@router.put("/{ad_id}")
def update_ad(
    ad_id: str, payload: AdUpdate, user=Depends(get_current_user), db=Depends(get_db)
):
    if user["role"] != "student":
        raise HTTPException(
            status_code=403, detail="Only students can update advertisements"
        )

    object_id = get_object_id(ad_id)

    ad = db.assignment_ads.find_one({"_id": object_id, "student_id": user["id"]})

    if not ad:
        raise HTTPException(status_code=404, detail="Advertisement not found")

    if ad["status"] not in ("open", "paused"):
        raise HTTPException(
            status_code=409, detail="This advertisement cannot be edited"
        )

    updates = payload.model_dump(exclude_unset=True)

    # Convert budget values from rupees to paise.
    if "budget_min_rupees" in updates:
        value = updates.pop("budget_min_rupees")

        updates["budget_min_paise"] = value * 100 if value is not None else None

    if "budget_max_rupees" in updates:
        value = updates.pop("budget_max_rupees")

        updates["budget_max_paise"] = value * 100 if value is not None else None

    minimum = updates.get("budget_min_paise", ad.get("budget_min_paise"))

    maximum = updates.get("budget_max_paise", ad.get("budget_max_paise"))

    if minimum is not None and maximum is not None:
        if minimum > maximum:
            raise HTTPException(status_code=400, detail="Invalid budget range")

    updates["updated_at"] = datetime.now(timezone.utc)

    db.assignment_ads.update_one(
        {"_id": object_id, "student_id": user["id"]}, {"$set": updates}
    )

    updated = db.assignment_ads.find_one({"_id": object_id})

    return serialize_ad(updated)


# =========================================
# UPDATE ADVERTISEMENT STATUS
# =========================================


@router.patch("/{ad_id}/status")
def update_ad_status(
    ad_id: str,
    payload: AdStatusUpdate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    if user["role"] != "student":
        raise HTTPException(
            status_code=403, detail="Only students can update advertisement status"
        )

    object_id = get_object_id(ad_id)

    ad = db.assignment_ads.find_one({"_id": object_id, "student_id": user["id"]})

    if not ad:
        raise HTTPException(status_code=404, detail="Advertisement not found")

    if ad["status"] == "closed":
        raise HTTPException(
            status_code=409, detail="Closed advertisements cannot be reopened"
        )

    result = db.assignment_ads.update_one(
        {"_id": object_id, "student_id": user["id"], "status": ad["status"]},
        {"$set": {"status": payload.status, "updated_at": datetime.now(timezone.utc)}},
    )

    if result.modified_count != 1:
        raise HTTPException(
            status_code=409, detail="Advertisement status changed. Please retry."
        )

    return {"message": "Advertisement status updated", "status": payload.status}
