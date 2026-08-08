from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timezone

# ─── Auth Models ────────────────────────────────────
class RegisterInput(BaseModel):
    name: str
    email: str
    password: str
    phone: Optional[str] = None

class LoginInput(BaseModel):
    email: str
    password: str

class ForgotPasswordInput(BaseModel):
    email: str

class ResetPasswordInput(BaseModel):
    token: str
    new_password: str

class UserOut(BaseModel):
    id: str
    name: str
    email: str
    role: str
    phone: Optional[str] = None
    created_at: Optional[str] = None

# ─── Address Models ─────────────────────────────────
class AddressInput(BaseModel):
    label: Optional[str] = "Casa"
    street: str
    number: str
    complement: Optional[str] = ""
    neighborhood: str
    city: str
    state: str
    zip_code: str
    is_default: Optional[bool] = False

# ─── Product Models ─────────────────────────────────
class ProductVariation(BaseModel):
    size: str  # M, G, GG
    sku: str
    stock: int = 0

class ProductImageInput(BaseModel):
    url: str
    alt: Optional[str] = ""
    is_primary: Optional[bool] = False

class ProductInput(BaseModel):
    name: str
    description: Optional[str] = ""
    price_pix: float
    price_card: float
    category_id: Optional[str] = None
    collection_id: Optional[str] = None
    images: Optional[List[ProductImageInput]] = []
    variations: Optional[List[ProductVariation]] = []
    tags: Optional[List[str]] = []
    is_active: Optional[bool] = True
    featured: Optional[bool] = False

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price_pix: Optional[float] = None
    price_card: Optional[float] = None
    category_id: Optional[str] = None
    collection_id: Optional[str] = None
    images: Optional[List[ProductImageInput]] = None
    variations: Optional[List[ProductVariation]] = None
    tags: Optional[List[str]] = None
    is_active: Optional[bool] = None
    featured: Optional[bool] = None

# ─── Category Models ────────────────────────────────
class CategoryInput(BaseModel):
    name: str
    description: Optional[str] = ""
    image_url: Optional[str] = ""

class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None

# ─── Collection Models ──────────────────────────────
class CollectionInput(BaseModel):
    name: str
    description: Optional[str] = ""
    image_url: Optional[str] = ""
    is_active: Optional[bool] = True

# ─── Cart Models ────────────────────────────────────
class CartItemInput(BaseModel):
    product_id: str
    size: str
    quantity: int = 1

class CartItemUpdate(BaseModel):
    quantity: Optional[int] = None
    size: Optional[str] = None

# ─── Coupon Models ──────────────────────────────────
class CouponInput(BaseModel):
    code: str
    discount_type: str  # "percentage" or "fixed"
    discount_value: float
    min_purchase: Optional[float] = 0
    max_uses: Optional[int] = None
    expires_at: Optional[str] = None
    is_active: Optional[bool] = True

class CouponUpdate(BaseModel):
    code: Optional[str] = None
    discount_type: Optional[str] = None
    discount_value: Optional[float] = None
    min_purchase: Optional[float] = None
    max_uses: Optional[int] = None
    expires_at: Optional[str] = None
    is_active: Optional[bool] = None

# ─── Shipping Models ────────────────────────────────
class ShippingCalcInput(BaseModel):
    zip_code: str
    items: Optional[List[dict]] = []

class LocalDeliveryZone(BaseModel):
    name: str
    zip_prefixes: List[str]
    price: float
    estimated_days: int
    is_active: Optional[bool] = True

# ─── Order Models ───────────────────────────────────
class OrderItemInput(BaseModel):
    product_id: str
    size: str
    quantity: int
    unit_price: float

class CreateOrderInput(BaseModel):
    address_id: str
    shipping_method: str  # "pac", "sedex", "local_moto"
    shipping_price: float
    payment_method: str  # "pix" or "card"
    coupon_code: Optional[str] = None
    items: List[OrderItemInput]

class UpdateOrderStatus(BaseModel):
    status: str  # pending, confirmed, processing, shipped, delivered, cancelled
    tracking_code: Optional[str] = None
    notes: Optional[str] = None

# ─── Payment Models ─────────────────────────────────
class PaymentInput(BaseModel):
    order_id: str
    method: str  # "pix" or "card"
    amount: float

# ─── Store Settings ─────────────────────────────────
class StoreSettingsInput(BaseModel):
    store_name: Optional[str] = None
    store_email: Optional[str] = None
    store_phone: Optional[str] = None
    store_address: Optional[str] = None
    shipping_origin_zip: Optional[str] = None
    local_delivery_zones: Optional[List[dict]] = None
    local_delivery_enabled: Optional[bool] = None
