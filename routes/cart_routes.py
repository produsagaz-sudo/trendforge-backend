from fastapi import APIRouter, Request, HTTPException
from bson import ObjectId
from datetime import datetime, timezone
from auth import get_current_user
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/cart", tags=["Cart"])

def get_db(request: Request):
    return request.app.state.db

async def get_or_create_cart(db, user_id: str) -> dict:
    cart = await db.carts.find_one({"user_id": user_id})
    if not cart:
        cart = {"user_id": user_id, "items": [], "created_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat()}
        result = await db.carts.insert_one(cart)
        cart["_id"] = result.inserted_id
    return cart

async def calculate_cart(db, cart: dict) -> dict:
    items_out = []
    subtotal_pix = 0
    subtotal_card = 0
    for item in cart.get("items", []):
        try:
            product = await db.products.find_one({"_id": ObjectId(item["product_id"])})
        except Exception:
            continue
        if not product:
            continue

        # Check stock
        stock_ok = True
        for var in product.get("variations", []):
            if var["size"] == item["size"]:
                if var["stock"] < item["quantity"]:
                    stock_ok = False
                break

        item_pix = product.get("price_pix", 0) * item["quantity"]
        item_card = product.get("price_card", 0) * item["quantity"]
        subtotal_pix += item_pix
        subtotal_card += item_card

        items_out.append({
            "product_id": item["product_id"],
            "product_name": product.get("name", ""),
            "size": item["size"],
            "quantity": item["quantity"],
            "price_pix": product.get("price_pix", 0),
            "price_card": product.get("price_card", 0),
            "total_pix": item_pix,
            "total_card": item_card,
            "image": product.get("images", [{}])[0].get("url", "") if product.get("images") else "",
            "slug": product.get("slug", ""),
            "in_stock": stock_ok,
        })

    return {
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        "subtotal_pix": round(subtotal_pix, 2),
        "subtotal_card": round(subtotal_card, 2),
    }

@router.get("")
async def get_cart(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    cart = await get_or_create_cart(db, user["_id"])
    calculated = await calculate_cart(db, cart)
    return {"cart": calculated}

@router.post("/items")
async def add_item(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    body = await request.json()
    product_id = body.get("product_id")
    size = body.get("size")
    quantity = body.get("quantity", 1)

    if not product_id or not size:
        raise HTTPException(status_code=400, detail="product_id and size are required")

    product = await db.products.find_one({"_id": ObjectId(product_id)})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Check stock
    var_found = False
    for var in product.get("variations", []):
        if var["size"] == size:
            var_found = True
            if var["stock"] < quantity:
                raise HTTPException(status_code=400, detail=f"Only {var['stock']} items available in size {size}")
            break
    if not var_found and product.get("variations"):
        raise HTTPException(status_code=400, detail=f"Size {size} not available")

    cart = await get_or_create_cart(db, user["_id"])
    items = cart.get("items", [])

    # Check if item already in cart
    found = False
    for item in items:
        if item["product_id"] == product_id and item["size"] == size:
            item["quantity"] += quantity
            found = True
            break
    if not found:
        items.append({"product_id": product_id, "size": size, "quantity": quantity})

    await db.carts.update_one(
        {"_id": cart["_id"]},
        {"$set": {"items": items, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    cart["items"] = items
    calculated = await calculate_cart(db, cart)
    return {"cart": calculated}

@router.put("/items/{product_id}")
async def update_item(product_id: str, request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    body = await request.json()
    new_quantity = body.get("quantity")
    new_size = body.get("size")

    cart = await get_or_create_cart(db, user["_id"])
    items = cart.get("items", [])

    found = False
    for item in items:
        if item["product_id"] == product_id:
            if new_quantity is not None:
                if new_quantity <= 0:
                    items.remove(item)
                else:
                    item["quantity"] = new_quantity
            if new_size is not None:
                item["size"] = new_size
            found = True
            break

    if not found:
        raise HTTPException(status_code=404, detail="Item not in cart")

    await db.carts.update_one(
        {"_id": cart["_id"]},
        {"$set": {"items": items, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    cart["items"] = items
    calculated = await calculate_cart(db, cart)
    return {"cart": calculated}

@router.delete("/items/{product_id}")
async def remove_item(product_id: str, request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)

    cart = await get_or_create_cart(db, user["_id"])
    items = [i for i in cart.get("items", []) if i["product_id"] != product_id]

    await db.carts.update_one(
        {"_id": cart["_id"]},
        {"$set": {"items": items, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    cart["items"] = items
    calculated = await calculate_cart(db, cart)
    return {"cart": calculated}

@router.delete("")
async def clear_cart(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    await db.carts.update_one(
        {"user_id": user["_id"]},
        {"$set": {"items": [], "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    return {"cart": {"items": [], "item_count": 0, "subtotal_pix": 0, "subtotal_card": 0}}
