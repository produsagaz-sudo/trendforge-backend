from fastapi import APIRouter, Request, HTTPException, UploadFile, File, Form
from bson import ObjectId
from datetime import datetime, timezone
from slugify import slugify
from models import ProductInput, ProductUpdate
from auth import get_admin_user
from typing import Optional
import logging, uuid

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/products", tags=["Products"])

def get_db(request: Request):
    return request.app.state.db

def serialize_product(p: dict) -> dict:
    p["_id"] = str(p["_id"])
    p["id"] = p["_id"]
    return p

@router.get("")
async def list_products(
    request: Request,
    category: Optional[str] = None,
    collection: Optional[str] = None,
    featured: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = 1,
    limit: int = 20
):
    db = get_db(request)
    query = {"is_active": True}
    if category:
        query["category_id"] = category
    if collection:
        query["collection_id"] = collection
    if featured is not None:
        query["featured"] = featured
    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"tags": {"$in": [search.lower()]}},
        ]

    skip = (page - 1) * limit
    total = await db.products.count_documents(query)
    products = await db.products.find(query).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    return {
        "products": [serialize_product(p) for p in products],
        "total": total,
        "page": page,
        "pages": (total + limit - 1) // limit
    }

@router.get("/{product_id}")
async def get_product(product_id: str, request: Request):
    db = get_db(request)
    try:
        product = await db.products.find_one({"_id": ObjectId(product_id)})
    except Exception:
        product = await db.products.find_one({"slug": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"product": serialize_product(product)}

@router.post("")
async def create_product(data: ProductInput, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)

    slug = slugify(data.name)
    existing = await db.products.find_one({"slug": slug})
    if existing:
        slug = f"{slug}-{uuid.uuid4().hex[:6]}"

    doc = data.model_dump()
    doc["slug"] = slug
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    doc["updated_at"] = datetime.now(timezone.utc).isoformat()
    doc["sold_count"] = 0

    result = await db.products.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    doc["id"] = doc["_id"]

    logger.info(f"[Product] Created: {data.name} (slug: {slug})")
    return {"product": doc}

@router.put("/{product_id}")
async def update_product(product_id: str, data: ProductUpdate, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)

    update_data = {k: v for k, v in data.model_dump().items() if v is not None}
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update")

    if "name" in update_data:
        update_data["slug"] = slugify(update_data["name"])

    update_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    result = await db.products.update_one({"_id": ObjectId(product_id)}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")

    product = await db.products.find_one({"_id": ObjectId(product_id)})
    return {"product": serialize_product(product)}

@router.delete("/{product_id}")
async def delete_product(product_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    result = await db.products.delete_one({"_id": ObjectId(product_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"message": "Product deleted"}

# ─── Categories ─────────────────────────────────────
cat_router = APIRouter(prefix="/api/categories", tags=["Categories"])

@cat_router.get("")
async def list_categories(request: Request):
    db = get_db(request)
    cats = await db.categories.find().to_list(100)
    for c in cats:
        c["_id"] = str(c["_id"])
        c["id"] = c["_id"]
    return {"categories": cats}

@cat_router.post("")
async def create_category(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()
    doc = {
        "name": body.get("name", ""),
        "description": body.get("description", ""),
        "image_url": body.get("image_url", ""),
        "slug": slugify(body.get("name", "")),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    result = await db.categories.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    doc["id"] = doc["_id"]
    return {"category": doc}

@cat_router.put("/{cat_id}")
async def update_category(cat_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()
    update = {k: v for k, v in body.items() if v is not None}
    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.categories.update_one({"_id": ObjectId(cat_id)}, {"$set": update})
    cat = await db.categories.find_one({"_id": ObjectId(cat_id)})
    cat["_id"] = str(cat["_id"])
    cat["id"] = cat["_id"]
    return {"category": cat}

@cat_router.delete("/{cat_id}")
async def delete_category(cat_id: str, request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    await db.categories.delete_one({"_id": ObjectId(cat_id)})
    return {"message": "Category deleted"}

# ─── Collections ────────────────────────────────────
col_router = APIRouter(prefix="/api/collections", tags=["Collections"])

@col_router.get("")
async def list_collections(request: Request):
    db = get_db(request)
    cols = await db.collections.find().to_list(100)
    for c in cols:
        c["_id"] = str(c["_id"])
        c["id"] = c["_id"]
    return {"collections": cols}

@col_router.post("")
async def create_collection(request: Request):
    db = get_db(request)
    await get_admin_user(request, db)
    body = await request.json()
    doc = {
        "name": body.get("name", ""),
        "description": body.get("description", ""),
        "image_url": body.get("image_url", ""),
        "slug": slugify(body.get("name", "")),
        "is_active": body.get("is_active", True),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    result = await db.collections.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    doc["id"] = doc["_id"]
    return {"collection": doc}
