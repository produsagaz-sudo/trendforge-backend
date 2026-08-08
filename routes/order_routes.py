from fastapi import APIRouter, Request, HTTPException
from bson import ObjectId
from datetime import datetime, timezone
from auth import get_current_user, get_admin_user
from providers.payment_provider import get_payment_provider
from providers.shipping_provider import correios_provider, local_delivery_provider
import uuid
import logging
import os

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/orders", tags=["Orders"])

def get_db(request: Request):
    return request.app.state.db

def serialize_order(o: dict) -> dict:
    o["_id"] = str(o["_id"])
    o["id"] = o["_id"]
    return o

STATUS_MAP = {
    "pending": "pending",
    "confirmed": "confirmed",
    "paid": "confirmed",
    "approved": "confirmed",
    "failed": "cancelled",
    "expired": "cancelled",
    "cancelled": "cancelled",
    "refunded": "refunded",
}

def map_payment_status(external_status: str) -> str:
    return STATUS_MAP.get(external_status.lower(), "pending")


@router.post("")
async def create_order(request: Request):
    """
    Create order with FULL server-side validation.
    NEVER trust prices/totals from frontend.
    """
    db = get_db(request)
    user = await get_current_user(request, db)
    body = await request.json()

    address_id = body.get("address_id")
    shipping_method = body.get("shipping_method")
    payment_method = body.get("payment_method")  # "pix" or "card"
    coupon_code = body.get("coupon_code")
    cart_items = body.get("items", [])

    if not address_id or not shipping_method or not payment_method or not cart_items:
        raise HTTPException(status_code=400, detail="Missing required fields: address_id, shipping_method, payment_method, items")

    if payment_method not in ("pix", "card"):
        raise HTTPException(status_code=400, detail="payment_method must be 'pix' or 'card'")

    # 1. Validate address
    address = await db.addresses.find_one({"_id": ObjectId(address_id), "user_id": user["_id"]})
    if not address:
        raise HTTPException(status_code=404, detail="Address not found")

    # 2-5. Validate products, sizes, stock, get REAL prices from DB
    order_items = []
    subtotal_centavos = 0
    for item_data in cart_items:
        product = await db.products.find_one({"_id": ObjectId(item_data["product_id"])})
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item_data['product_id']} not found")
        if not product.get("is_active", True):
            raise HTTPException(status_code=400, detail=f"Product {product['name']} is not available")

        size = item_data.get("size")
        quantity = int(item_data.get("quantity", 1))
        if quantity < 1:
            raise HTTPException(status_code=400, detail="Quantity must be at least 1")

        # Validate size exists and has stock
        size_found = False
        sku = ""
        for var in product.get("variations", []):
            if var["size"] == size:
                size_found = True
                sku = var.get("sku", "")
                if var["stock"] < quantity:
                    raise HTTPException(status_code=400, detail=f"Estoque insuficiente para {product['name']} tamanho {size}. Disponivel: {var['stock']}")
                break
        if not size_found:
            raise HTTPException(status_code=400, detail=f"Tamanho {size} nao disponivel para {product['name']}")

        # Get REAL price from database (NEVER from frontend)
        unit_price = product.get("price_pix", 0) if payment_method == "pix" else product.get("price_card", 0)
        unit_price_centavos = int(round(unit_price * 100))
        item_total_centavos = unit_price_centavos * quantity
        subtotal_centavos += item_total_centavos

        order_items.append({
            "product_id": item_data["product_id"],
            "product_name": product.get("name", ""),
            "sku": sku,
            "size": size,
            "quantity": quantity,
            "unit_price": unit_price,
            "unit_price_centavos": unit_price_centavos,
            "total": round(unit_price * quantity, 2),
            "total_centavos": item_total_centavos,
            "image": product.get("images", [{}])[0].get("url", "") if product.get("images") else "",
        })

    subtotal = subtotal_centavos / 100.0

    # 7-8. Validate coupon and calculate discount
    discount_centavos = 0
    applied_coupon = None
    if coupon_code:
        coupon = await db.coupons.find_one({"code": coupon_code.upper(), "is_active": True})
        if coupon:
            if coupon.get("expires_at"):
                try:
                    exp = datetime.fromisoformat(coupon["expires_at"]) if isinstance(coupon["expires_at"], str) else coupon["expires_at"]
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) > exp:
                        raise HTTPException(status_code=400, detail="Cupom expirado")
                except (ValueError, TypeError):
                    pass
            if coupon.get("min_purchase", 0) > subtotal:
                raise HTTPException(status_code=400, detail=f"Compra minima de R${coupon['min_purchase']:.2f} para usar este cupom")
            if coupon.get("max_uses") and coupon.get("used_count", 0) >= coupon["max_uses"]:
                raise HTTPException(status_code=400, detail="Limite de uso do cupom atingido")
            if coupon["discount_type"] == "percentage":
                discount_centavos = int(round(subtotal_centavos * coupon["discount_value"] / 100))
            else:
                discount_centavos = min(int(round(coupon["discount_value"] * 100)), subtotal_centavos)
            applied_coupon = coupon_code.upper()

    discount = discount_centavos / 100.0

    # 9. Validate shipping - recalculate on server
    settings = await db.store_settings.find_one({"key": "general"})
    origin_zip = os.environ.get("SHIPPING_ORIGIN_ZIP", "21340190")
    if settings and settings.get("shipping_origin_zip"):
        origin_zip = settings["shipping_origin_zip"]

    ship_items = [{"quantity": i["quantity"], "unit_price": i["unit_price"], "product_id": i["product_id"]} for i in order_items]
    carrier_rates = await correios_provider.calculate_shipping(origin_zip, address.get("zip_code", ""), ship_items)

    local_option = local_delivery_provider.is_eligible(address.get("zip_code", ""))

    all_options = carrier_rates + ([local_option] if local_option else [])
    selected_shipping = None
    for opt in all_options:
        if opt["service_code"] == shipping_method:
            selected_shipping = opt
            break

    if not selected_shipping:
        raise HTTPException(status_code=400, detail=f"Metodo de frete '{shipping_method}' nao disponivel para este CEP")

    shipping_price_centavos = int(round(selected_shipping["price"] * 100))
    shipping_price = shipping_price_centavos / 100.0

    # 10. Calculate total on SERVER
    total_centavos = subtotal_centavos - discount_centavos + shipping_price_centavos
    total = total_centavos / 100.0

    # 11-12. Create order with unique order_nsu
    order_nsu = f"TF-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"

    order_doc = {
        "order_number": order_nsu,
        "order_nsu": order_nsu,
        "user_id": user["_id"],
        "user_email": user.get("email", ""),
        "user_name": user.get("name", ""),
        "user_phone": user.get("phone", ""),
        "items": order_items,
        "subtotal": round(subtotal, 2),
        "subtotal_centavos": subtotal_centavos,
        "discount": round(discount, 2),
        "discount_centavos": discount_centavos,
        "coupon_code": applied_coupon,
        "shipping_method": shipping_method,
        "shipping_method_name": selected_shipping.get("service_name", ""),
        "shipping_price": round(shipping_price, 2),
        "shipping_price_centavos": shipping_price_centavos,
        "total": round(total, 2),
        "total_centavos": total_centavos,
        "payment_method": payment_method,
        "payment_status": "pending",
        "payment_provider": None,
        "payment_id": None,
        "checkout_url": None,
        "transaction_nsu": None,
        "slug": None,
        "paid_at": None,
        "status": "pending",
        "address": {
            "street": address.get("street", ""),
            "number": address.get("number", ""),
            "complement": address.get("complement", ""),
            "neighborhood": address.get("neighborhood", ""),
            "city": address.get("city", ""),
            "state": address.get("state", ""),
            "zip_code": address.get("zip_code", ""),
        },
        "tracking_code": None,
        "tracking_history": [],
        "notes": "",
        "webhook_events": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    result = await db.orders.insert_one(order_doc)
    order_id = str(result.inserted_id)
    order_doc["_id"] = order_id
    order_doc["id"] = order_id

    # 13-15. Call PaymentProvider
    provider = get_payment_provider()

    # Build items for InfinitePay (description includes size)
    payment_items = []
    for item in order_items:
        desc = f"{item['product_name']} - Tamanho {item['size']}"
        payment_items.append({
            "description": desc,
            "quantity": item["quantity"],
            "price": item["unit_price"],
        })

    payment = await provider.create_payment(
        order_id=order_id,
        amount=total,
        method=payment_method,
        customer={
            "name": user.get("name", ""),
            "email": user.get("email", ""),
            "phone": user.get("phone", ""),
        },
        order_nsu=order_nsu,
        items=payment_items,
        shipping_price=shipping_price,
        address=order_doc["address"],
    )

    # Save payment data
    checkout_url = payment.get("checkout_url")
    payment_provider_name = payment.get("provider", "unknown")
    await db.orders.update_one({"_id": result.inserted_id}, {"$set": {
        "payment_id": payment.get("payment_id"),
        "checkout_url": checkout_url,
        "slug": payment.get("slug"),
        "payment_provider": payment_provider_name,
    }})
    order_doc["payment_id"] = payment.get("payment_id")
    order_doc["checkout_url"] = checkout_url
    order_doc["payment_provider"] = payment_provider_name

    # Reserve stock (deduct now, restore on cancellation)
    for item in order_items:
        await db.products.update_one(
            {"_id": ObjectId(item["product_id"]), "variations.size": item["size"]},
            {"$inc": {"variations.$.stock": -item["quantity"], "sold_count": item["quantity"]}}
        )

    # Update coupon usage
    if applied_coupon:
        await db.coupons.update_one({"code": applied_coupon}, {"$inc": {"used_count": 1}})

    # Clear cart
    await db.carts.update_one({"user_id": user["_id"]}, {"$set": {"items": []}})

    # Log
    await db.order_logs.insert_one({
        "order_id": order_id,
        "action": "order_created",
        "status": "pending",
        "details": f"Order {order_nsu} created. Total: R${total:.2f}. Provider: {payment_provider_name}. Checkout: {checkout_url}",
        "created_at": datetime.now(timezone.utc).isoformat()
    })

    logger.info(f"[Order] Created {order_nsu} for {user.get('email')} - R${total:.2f} via {payment_provider_name}")

    # 16-18. Return response
    return {
        "success": True,
        "order": order_doc,
        "payment": payment,
        "data": {
            "orderId": order_id,
            "orderNumber": order_nsu,
            "status": "PENDING_PAYMENT",
            "checkoutUrl": checkout_url,
        }
    }


@router.get("")
async def list_orders(request: Request, page: int = 1, limit: int = 20):
    db = get_db(request)
    user = await get_current_user(request, db)
    query = {"user_id": user["_id"]}
    total = await db.orders.count_documents(query)
    orders = await db.orders.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(limit)
    return {"orders": [serialize_order(o) for o in orders], "total": total, "page": page}


@router.get("/{order_id}")
async def get_order(order_id: str, request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    order = await db.orders.find_one({"_id": ObjectId(order_id)})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("user_id") != user["_id"] and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    return {"order": serialize_order(order)}


# ─── InfinitePay Webhook ────────────────────────────
webhook_router = APIRouter(prefix="/api/webhooks", tags=["Webhooks"])

@webhook_router.post("/infinitepay")
async def infinitepay_webhook(request: Request):
    """
    InfinitePay webhook endpoint.
    Receives payment notifications, verifies via payment_check, updates order.
    IDEMPOTENT: same transaction_nsu processed only once.
    """
    db = get_db(request)
    body = await request.json()
    headers = dict(request.headers)

    order_nsu = body.get("order_nsu", "")
    transaction_nsu = body.get("transaction_nsu", "")

    if not order_nsu:
        logger.warning("[Webhook] Missing order_nsu in payload")
        return {"status": "ok", "message": "missing order_nsu"}

    # Find order
    order = await db.orders.find_one({"order_nsu": order_nsu})
    if not order:
        logger.warning(f"[Webhook] Order not found: order_nsu={order_nsu}")
        return {"status": "ok", "message": "order not found"}

    # IDEMPOTENCY: check if this transaction_nsu was already processed
    if transaction_nsu:
        already = any(
            evt.get("transaction_nsu") == transaction_nsu
            for evt in order.get("webhook_events", [])
        )
        if already:
            logger.info(f"[Webhook] Duplicate transaction_nsu={transaction_nsu} for order_nsu={order_nsu} — skipping")
            return {"status": "ok", "message": "already processed"}

    # Verify payment via provider
    provider = get_payment_provider()
    result = await provider.confirm_webhook(body, headers)

    is_paid = result.get("paid", False)
    verified = result.get("verified", False)

    # Record webhook event (for idempotency + audit)
    event_record = {
        "transaction_nsu": transaction_nsu,
        "received_at": datetime.now(timezone.utc).isoformat(),
        "payload_summary": {"order_nsu": order_nsu, "event": body.get("event", ""), "status": body.get("status", "")},
        "verified": verified,
        "paid": is_paid,
    }

    if is_paid and verified and order.get("payment_status") != "confirmed":
        # PAYMENT CONFIRMED — update order, stock already deducted at creation
        await db.orders.update_one(
            {"_id": order["_id"]},
            {"$set": {
                "payment_status": "confirmed",
                "status": "confirmed",
                "transaction_nsu": transaction_nsu,
                "paid_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            "$push": {"webhook_events": event_record}}
        )

        await db.order_logs.insert_one({
            "order_id": str(order["_id"]),
            "action": "payment_confirmed",
            "status": "confirmed",
            "details": f"Payment confirmed. transaction_nsu={transaction_nsu}. Capture: {result.get('capture_method', 'N/A')}",
            "created_at": datetime.now(timezone.utc).isoformat()
        })

        logger.info(f"[Webhook] PAID: order_nsu={order_nsu}, transaction_nsu={transaction_nsu}")
    else:
        # Record event but don't change status
        await db.orders.update_one(
            {"_id": order["_id"]},
            {"$push": {"webhook_events": event_record},
             "$set": {"updated_at": datetime.now(timezone.utc).isoformat()}}
        )
        logger.info(f"[Webhook] Received but not paid: order_nsu={order_nsu}, verified={verified}, paid={is_paid}")

    return {"status": "ok"}


# Keep legacy webhook for FakePaymentProvider compatibility
@webhook_router.post("/payment")
async def legacy_payment_webhook(request: Request):
    """Legacy webhook for FakePaymentProvider."""
    db = get_db(request)
    body = await request.json()
    headers = dict(request.headers)

    provider = get_payment_provider()
    result = await provider.confirm_webhook(body, headers)

    payment_id = result.get("payment_id", "")
    is_paid = result.get("paid", False)

    if payment_id:
        order = await db.orders.find_one({"$or": [{"payment_id": payment_id}, {"order_nsu": payment_id}]})
        if order and is_paid and order.get("payment_status") != "confirmed":
            await db.orders.update_one(
                {"_id": order["_id"]},
                {"$set": {
                    "payment_status": "confirmed",
                    "status": "confirmed",
                    "paid_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }}
            )
            await db.order_logs.insert_one({
                "order_id": str(order["_id"]),
                "action": "payment_confirmed",
                "status": "confirmed",
                "details": f"Payment confirmed via legacy webhook",
                "created_at": datetime.now(timezone.utc).isoformat()
            })

    return {"received": True}
