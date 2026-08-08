from fastapi import APIRouter, Request, HTTPException
from bson import ObjectId
from datetime import datetime, timezone, timedelta
from auth import get_admin_user
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["Admin"])

def get_db(request: Request):
    return request.app.state.db

# ─── Dashboard ──────────────────────────────────────
@router.get("/dashboard")
async def dashboard(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)

    total_orders = await db.orders.count_documents({})
    pending_orders = await db.orders.count_documents({"status": "pending"})
    confirmed_orders = await db.orders.count_documents({"status": "confirmed"})
    total_products = await db.products.count_documents({})
    total_customers = await db.users.count_documents({"role": "customer"})

    # Revenue
    pipeline = [
        {"$match": {"payment_status": "confirmed"}},
        {"$group": {"_id": None, "total": {"$sum": "$total"}}}
    ]
    revenue_result = await db.orders.aggregate(pipeline).to_list(1)
    total_revenue = revenue_result[0]["total"] if revenue_result else 0

    # Recent orders
    recent = await db.orders.find().sort("created_at", -1).limit(10).to_list(10)
    for o in recent:
        o["_id"] = str(o["_id"])
        o["id"] = o["_id"]

    # Top selling products
    top_pipeline = [
        {"$match": {"is_active": True}},
        {"$sort": {"sold_count": -1}},
        {"$limit": 5}
    ]
    top_products = await db.products.aggregate(top_pipeline).to_list(5)
    for p in top_products:
        p["_id"] = str(p["_id"])
        p["id"] = p["_id"]

    # Low stock products
    low_stock = await db.products.find({
        "variations": {"$elemMatch": {"stock": {"$lte": 5}}}
    }).limit(10).to_list(10)
    for p in low_stock:
        p["_id"] = str(p["_id"])
        p["id"] = p["_id"]

    return {
        "stats": {
            "total_orders": total_orders,
            "pending_orders": pending_orders,
            "confirmed_orders": confirmed_orders,
            "total_products": total_products,
            "total_customers": total_customers,
            "total_revenue": round(total_revenue, 2),
        },
        "recent_orders": recent,
        "top_products": top_products,
        "low_stock_products": low_stock,
    }

# ─── Admin Orders ───────────────────────────────────
@router.get("/orders")
async def admin_list_orders(request: Request, status: str = None, page: int = 1, limit: int = 20):
    db = get_db(request)
    await get_admin_user(request, db)

    query = {}
    if status:
        query["status"] = status
    total = await db.orders.count_documents(query)
    orders = await db.orders.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    for o in orders:
        o["_id"] = str(o["_id"])
        o["id"] = o["_id"]
        # Enrich user_phone from user profile if missing
        if not o.get("user_phone") and o.get("user_id"):
            user = await db.users.find_one({"_id": ObjectId(o["user_id"]) if len(o["user_id"]) == 24 else None}, {"phone": 1}) if isinstance(o["user_id"], str) and len(o["user_id"]) == 24 else None
            if user and user.get("phone"):
                o["user_phone"] = user["phone"]
    return {"orders": orders, "total": total, "page": page, "pages": (total + limit - 1) // limit}

@router.put("/orders/{order_id}")
async def admin_update_order(order_id: str, request: Request):
    db = get_db(request)
    admin = await get_admin_user(request, db)
    body = await request.json()

    order = await db.orders.find_one({"_id": ObjectId(order_id)})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    update = {}
    if "status" in body:
        update["status"] = body["status"]
    if "tracking_code" in body:
        update["tracking_code"] = body["tracking_code"]
        # Add to tracking history
        history_entry = {
            "status": body.get("status", order.get("status")),
            "tracking_code": body["tracking_code"],
            "notes": body.get("notes", ""),
            "updated_by": admin.get("name", "admin"),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.orders.update_one({"_id": ObjectId(order_id)}, {"$push": {"tracking_history": history_entry}})
    if "notes" in body:
        update["notes"] = body["notes"]

    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.orders.update_one({"_id": ObjectId(order_id)}, {"$set": update})

    # Restore stock on cancellation
    if body.get("status") == "cancelled" and order.get("status") != "cancelled":
        for item in order.get("items", []):
            await db.products.update_one(
                {"_id": ObjectId(item["product_id"]), "variations.size": item["size"]},
                {"$inc": {"variations.$.stock": item["quantity"], "sold_count": -item["quantity"]}}
            )

    # Log
    await db.order_logs.insert_one({
        "order_id": order_id,
        "action": "status_updated",
        "status": body.get("status", ""),
        "details": f"Updated by {admin.get('email')}. {body.get('notes', '')}",
        "created_at": datetime.now(timezone.utc).isoformat()
    })

    updated = await db.orders.find_one({"_id": ObjectId(order_id)})
    updated["_id"] = str(updated["_id"])
    updated["id"] = updated["_id"]
    return {"order": updated}

# ─── Admin Customers ────────────────────────────────
@router.get("/customers")
async def admin_list_customers(request: Request, page: int = 1, limit: int = 20):
    db = get_db(request)
    await get_admin_user(request, db)

    total = await db.users.count_documents({"role": "customer"})
    customers = await db.users.find({"role": "customer"}, {"password_hash": 0}).sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    for c in customers:
        c["_id"] = str(c["_id"])
        c["id"] = c["_id"]
        # Get order count
        c["order_count"] = await db.orders.count_documents({"user_id": c["_id"]})
    return {"customers": customers, "total": total}

@router.put("/customers/{customer_id}")
async def admin_update_customer(customer_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()

    allowed = {"name", "phone"}
    update = {k: v for k, v in body.items() if k in allowed}
    if not update:
        raise HTTPException(status_code=400, detail="No fields to update")

    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    result = await db.users.update_one({"_id": ObjectId(customer_id), "role": "customer"}, {"$set": update})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Customer not found")

    customer = await db.users.find_one({"_id": ObjectId(customer_id)}, {"password_hash": 0})
    customer["_id"] = str(customer["_id"])
    customer["id"] = customer["_id"]
    return {"customer": customer}

# ─── Admin Products (all, including inactive) ───────
@router.get("/products")
async def admin_list_products(request: Request, page: int = 1, limit: int = 50):
    db = get_db(request)
    await get_admin_user(request, db)

    total = await db.products.count_documents({})
    products = await db.products.find().sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    for p in products:
        p["_id"] = str(p["_id"])
        p["id"] = p["_id"]
    return {"products": products, "total": total}

# ─── Store Settings ─────────────────────────────────
@router.get("/settings")
async def get_settings(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    settings = await db.store_settings.find_one({"key": "general"})
    if settings:
        settings["_id"] = str(settings["_id"])
    return {"settings": settings or {}}

@router.put("/settings")
async def update_settings(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()
    body["key"] = "general"
    body["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.store_settings.update_one({"key": "general"}, {"$set": body}, upsert=True)
    return {"settings": body}

# ─── Logs ───────────────────────────────────────────
@router.get("/logs")
async def get_logs(request: Request, page: int = 1, limit: int = 50):
    db = get_db(request)
    await get_admin_user(request, db)
    total = await db.order_logs.count_documents({})
    logs = await db.order_logs.find().sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    for l in logs:
        l["_id"] = str(l["_id"])
    return {"logs": logs, "total": total}

# ─── Reports ────────────────────────────────────────
@router.get("/reports/sales")
async def sales_report(request: Request, days: int = 30):
    db = get_db(request)
    await get_admin_user(request, db)

    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    pipeline = [
        {"$match": {"created_at": {"$gte": since}}},
        {"$group": {
            "_id": {"$substr": ["$created_at", 0, 10]},
            "orders": {"$sum": 1},
            "revenue": {"$sum": "$total"},
        }},
        {"$sort": {"_id": 1}}
    ]
    data = await db.orders.aggregate(pipeline).to_list(100)
    return {"report": data, "days": days}
