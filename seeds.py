from datetime import datetime, timezone
from auth import hash_password, verify_password
from slugify import slugify
import os
import logging

logger = logging.getLogger(__name__)

async def seed_admin(db):
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@trendforge.com")
    admin_password = os.environ.get("ADMIN_PASSWORD", "Admin@2024")

    existing = await db.users.find_one({"email": admin_email})
    if existing is None:
        hashed = hash_password(admin_password)
        await db.users.insert_one({
            "email": admin_email,
            "password_hash": hashed,
            "name": "Admin TrendForge",
            "role": "admin",
            "phone": None,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        logger.info(f"[Seed] Admin created: {admin_email}")
    elif not verify_password(admin_password, existing["password_hash"]):
        await db.users.update_one(
            {"email": admin_email},
            {"$set": {"password_hash": hash_password(admin_password)}}
        )
        logger.info(f"[Seed] Admin password updated: {admin_email}")

    # Write test credentials
    try:
        os.makedirs("/app/memory", exist_ok=True)
        with open("/app/memory/test_credentials.md", "w") as f:
            f.write(f"# Test Credentials\n\n")
            f.write(f"## Admin\n- Email: {admin_email}\n- Password: {admin_password}\n- Role: admin\n\n")
            f.write(f"## Auth Endpoints\n- POST /api/auth/register\n- POST /api/auth/login\n- POST /api/auth/logout\n- GET /api/auth/me\n- POST /api/auth/refresh\n- POST /api/auth/forgot-password\n- POST /api/auth/reset-password\n")
    except Exception as e:
        logger.warning(f"Could not write test_credentials.md: {e}")

async def seed_products(db):
    count = await db.products.count_documents({})
    if count > 0:
        return

    products = [
        {
            "name": "Oversized Tee Black",
            "description": "Camiseta oversized premium em algodao 100%. Caimento amplo com costura reforçada.",
            "price_pix": 170.10,
            "price_card": 189.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1618354691373-d851c5c3a990?w=800&q=80", "alt": "Oversized Tee Black", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1618354691438-25bc04584c23?w=800&q=80", "alt": "Oversized Tee Black back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "OTB-M", "stock": 25},
                {"size": "G", "sku": "OTB-G", "stock": 30},
                {"size": "GG", "sku": "OTB-GG", "stock": 15}
            ],
            "tags": ["tee", "oversized", "black", "new"],
            "is_active": True,
            "featured": True
        },
        {
            "name": "Signature Red Tee",
            "description": "Camiseta signature com detalhe vermelho exclusivo TREND FORGE.",
            "price_pix": 179.10,
            "price_card": 199.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=800&q=80", "alt": "Signature Red Tee", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1583743814966-8936f5b7be1a?w=800&q=80", "alt": "Signature Red Tee back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "SRT-M", "stock": 20},
                {"size": "G", "sku": "SRT-G", "stock": 25},
                {"size": "GG", "sku": "SRT-GG", "stock": 10}
            ],
            "tags": ["tee", "red", "signature", "limited"],
            "is_active": True,
            "featured": True
        },
        {
            "name": "Essential Hoodie",
            "description": "Hoodie essential premium com capuz duplo e bolso canguru.",
            "price_pix": 314.10,
            "price_card": 349.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1636170030727-11b73d53e1eb?w=800&q=80", "alt": "Essential Hoodie", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1635715226585-004fef5a55a4?w=800&q=80", "alt": "Essential Hoodie back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "EH-M", "stock": 15},
                {"size": "G", "sku": "EH-G", "stock": 20},
                {"size": "GG", "sku": "EH-GG", "stock": 10}
            ],
            "tags": ["hoodie", "essential", "bestseller"],
            "is_active": True,
            "featured": True
        },
        {
            "name": "Tactical Windbreaker",
            "description": "Windbreaker tatico com acabamento impermeavel e zíper YKK.",
            "price_pix": 449.10,
            "price_card": 499.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1635715226585-004fef5a55a4?w=800&q=80", "alt": "Tactical Windbreaker", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1636170030727-11b73d53e1eb?w=800&q=80", "alt": "Tactical Windbreaker back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "TW-M", "stock": 8},
                {"size": "G", "sku": "TW-G", "stock": 12},
                {"size": "GG", "sku": "TW-GG", "stock": 5}
            ],
            "tags": ["windbreaker", "tactical", "exclusive"],
            "is_active": True,
            "featured": False
        },
        {
            "name": "Utility Cargo Pants",
            "description": "Calça cargo utility com bolsos laterais e ajuste no tornozelo.",
            "price_pix": 359.10,
            "price_card": 399.00,
            "category_id": None,
            "images": [
                {"url": "https://images.pexels.com/photos/5365647/pexels-photo-5365647.jpeg?auto=compress&cs=tinysrgb&w=800", "alt": "Utility Cargo Pants", "is_primary": True},
                {"url": "https://images.pexels.com/photos/3395708/pexels-photo-3395708.jpeg?auto=compress&cs=tinysrgb&w=800", "alt": "Utility Cargo back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "UCP-M", "stock": 18},
                {"size": "G", "sku": "UCP-G", "stock": 22},
                {"size": "GG", "sku": "UCP-GG", "stock": 10}
            ],
            "tags": ["pants", "cargo", "utility"],
            "is_active": True,
            "featured": False
        },
        {
            "name": "Vintage Wash Hoodie",
            "description": "Hoodie com lavagem vintage e tingimento artesanal unico.",
            "price_pix": 332.10,
            "price_card": 369.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1636170029620-73014ed8d0ab?w=800&q=80", "alt": "Vintage Wash Hoodie", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1647540977003-9a9e6f3b5fb9?w=800&q=80", "alt": "Vintage Wash Hoodie back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "VWH-M", "stock": 12},
                {"size": "G", "sku": "VWH-G", "stock": 15},
                {"size": "GG", "sku": "VWH-GG", "stock": 8}
            ],
            "tags": ["hoodie", "vintage", "wash"],
            "is_active": True,
            "featured": True
        },
        {
            "name": "Street Oversized Tee",
            "description": "Camiseta oversized street com estampa minimalista.",
            "price_pix": 170.10,
            "price_card": 189.00,
            "category_id": None,
            "images": [
                {"url": "https://images.pexels.com/photos/3395708/pexels-photo-3395708.jpeg?auto=compress&cs=tinysrgb&w=800", "alt": "Street Oversized Tee", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1618354691373-d851c5c3a990?w=800&q=80", "alt": "Street Tee back", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "SOT-M", "stock": 30},
                {"size": "G", "sku": "SOT-G", "stock": 35},
                {"size": "GG", "sku": "SOT-GG", "stock": 20}
            ],
            "tags": ["tee", "oversized", "street", "core"],
            "is_active": True,
            "featured": False
        },
        {
            "name": "Signature Snapback",
            "description": "Boné snapback com bordado TREND FORGE e aba reta.",
            "price_pix": 134.10,
            "price_card": 149.00,
            "category_id": None,
            "images": [
                {"url": "https://images.unsplash.com/photo-1647540977003-9a9e6f3b5fb9?w=800&q=80", "alt": "Signature Snapback", "is_primary": True},
                {"url": "https://images.unsplash.com/photo-1636170029620-73014ed8d0ab?w=800&q=80", "alt": "Snapback side", "is_primary": False}
            ],
            "variations": [
                {"size": "M", "sku": "SS-M", "stock": 40},
                {"size": "G", "sku": "SS-G", "stock": 40},
                {"size": "GG", "sku": "SS-GG", "stock": 40}
            ],
            "tags": ["accessory", "snapback", "cap"],
            "is_active": True,
            "featured": False
        },
    ]

    for p in products:
        p["slug"] = slugify(p["name"])
        p["created_at"] = datetime.now(timezone.utc).isoformat()
        p["updated_at"] = datetime.now(timezone.utc).isoformat()
        p["sold_count"] = 0

    await db.products.insert_many(products)
    logger.info(f"[Seed] {len(products)} products seeded")

async def seed_categories(db):
    count = await db.categories.count_documents({})
    if count > 0:
        return
    categories = [
        {"name": "Camisetas", "slug": "camisetas", "description": "Camisetas premium oversized", "created_at": datetime.now(timezone.utc).isoformat()},
        {"name": "Moletons", "slug": "moletons", "description": "Hoodies e moletons premium", "created_at": datetime.now(timezone.utc).isoformat()},
        {"name": "Calças", "slug": "calcas", "description": "Calças cargo e jogger", "created_at": datetime.now(timezone.utc).isoformat()},
        {"name": "Acessórios", "slug": "acessorios", "description": "Bonés, meias e acessórios", "created_at": datetime.now(timezone.utc).isoformat()},
        {"name": "Jaquetas", "slug": "jaquetas", "description": "Windbreakers e jaquetas", "created_at": datetime.now(timezone.utc).isoformat()},
    ]
    await db.categories.insert_many(categories)
    logger.info(f"[Seed] {len(categories)} categories seeded")

async def seed_coupons(db):
    count = await db.coupons.count_documents({})
    if count > 0:
        return
    coupons = [
        {"code": "WELCOME10", "discount_type": "percentage", "discount_value": 10, "min_purchase": 100, "max_uses": 100, "is_active": True, "used_count": 0, "created_at": datetime.now(timezone.utc).isoformat()},
        {"code": "FRETE0", "discount_type": "fixed", "discount_value": 25, "min_purchase": 200, "max_uses": 50, "is_active": True, "used_count": 0, "created_at": datetime.now(timezone.utc).isoformat()},
    ]
    await db.coupons.insert_many(coupons)
    logger.info("[Seed] Coupons seeded")

async def seed_store_settings(db):
    existing = await db.store_settings.find_one({"key": "general"})
    if not existing:
        await db.store_settings.insert_one({
            "key": "general",
            "store_name": "TREND FORGE",
            "store_email": "TRENDEFORGE1234@GMAIL.COM)",
            "store_phone": "(21) 99999-0000",
            "shipping_origin_zip": "21340190",
            "local_delivery_enabled": True,
            "local_delivery_zones": [
                {"name": "Zona Sul", "zip_prefixes": ["2200", "2201", "2202", "2203", "2204", "2205", "2206", "2207"], "price": 15.00, "estimated_days": 0},
                {"name": "Centro", "zip_prefixes": ["2000", "2001", "2002", "2003", "2004", "2005"], "price": 12.00, "estimated_days": 0},
                {"name": "Zona Norte", "zip_prefixes": ["2070", "2080", "2090", "2100", "2110", "2120"], "price": 18.00, "estimated_days": 0},
            ],
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        logger.info("[Seed] Store settings seeded")

async def run_all_seeds(db):
    await seed_admin(db)
    await seed_categories(db)
    await seed_products(db)
    await seed_coupons(db)
    await seed_store_settings(db)
