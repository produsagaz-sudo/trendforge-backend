from fastapi import APIRouter, Request, HTTPException
from bson import ObjectId
from datetime import datetime, timezone
from auth import get_current_user, get_admin_user
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/coupons", tags=["Coupons"])

def get_db(request: Request):
    return request.app.state.db

@router.post("/validate")
async def validate_coupon(request: Request):
    db = get_db(request)
    await get_current_user(request, db)
    body = await request.json()
    code = body.get("code", "").upper().strip()
    subtotal = body.get("subtotal", 0)

    coupon = await db.coupons.find_one({"code": code, "is_active": True})
    if not coupon:
        raise HTTPException(status_code=404, detail="Coupon not found or inactive")

    if coupon.get("expires_at"):
        exp = datetime.fromisoformat(coupon["expires_at"]) if isinstance(coupon["expires_at"], str) else coupon["expires_at"]
        if datetime.now(timezone.utc) > exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp:
            raise HTTPException(status_code=400, detail="Coupon expired")

    if coupon.get("max_uses") and coupon.get("used_count", 0) >= coupon["max_uses"]:
        raise HTTPException(status_code=400, detail="Coupon usage limit reached")

    if coupon.get("min_purchase", 0) > subtotal:
        raise HTTPException(status_code=400, detail=f"Minimum purchase R${coupon['min_purchase']} required")

    discount = 0
    if coupon["discount_type"] == "percentage":
        discount = round(subtotal * coupon["discount_value"] / 100, 2)
    else:
        discount = min(coupon["discount_value"], subtotal)

    return {
        "valid": True,
        "code": code,
        "discount_type": coupon["discount_type"],
        "discount_value": coupon["discount_value"],
        "calculated_discount": discount,
    }

# Admin CRUD
@router.get("")
async def list_coupons(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    coupons = await db.coupons.find().sort("created_at", -1).to_list(100)
    for c in coupons:
        c["_id"] = str(c["_id"])
        c["id"] = c["_id"]
    return {"coupons": coupons}

@router.post("")
async def create_coupon(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()

    code = body.get("code", "").upper().strip()
    if await db.coupons.find_one({"code": code}):
        raise HTTPException(status_code=400, detail="Coupon code already exists")

    doc = {
        "code": code,
        "discount_type": body.get("discount_type", "percentage"),
        "discount_value": body.get("discount_value", 0),
        "min_purchase": body.get("min_purchase", 0),
        "max_uses": body.get("max_uses"),
        "expires_at": body.get("expires_at"),
        "is_active": body.get("is_active", True),
        "used_count": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    result = await db.coupons.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    doc["id"] = doc["_id"]
    return {"coupon": doc}

@router.put("/{coupon_id}")
async def update_coupon(coupon_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()
    update = {k: v for k, v in body.items() if v is not None and k != "id" and k != "_id"}
    if "code" in update:
        update["code"] = update["code"].upper().strip()
    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.coupons.update_one({"_id": ObjectId(coupon_id)}, {"$set": update})
    coupon = await db.coupons.find_one({"_id": ObjectId(coupon_id)})
    coupon["_id"] = str(coupon["_id"])
    coupon["id"] = coupon["_id"]
    return {"coupon": coupon}

@router.delete("/{coupon_id}")
async def delete_coupon(coupon_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    await db.coupons.delete_one({"_id": ObjectId(coupon_id)})
    return {"message": "Coupon deleted"}
