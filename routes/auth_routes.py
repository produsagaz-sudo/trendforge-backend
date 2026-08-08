from fastapi import APIRouter, Request, Response, HTTPException
from bson import ObjectId
from datetime import datetime, timezone, timedelta
from models import RegisterInput, LoginInput, ForgotPasswordInput, ResetPasswordInput, AddressInput
from auth import (
    hash_password, verify_password, create_access_token, create_refresh_token,
    get_current_user, generate_reset_token, check_brute_force, record_failed_attempt, clear_failed_attempts,
    get_jwt_secret, JWT_ALGORITHM
)
from email_service import send_email, build_reset_email
import jwt
import os
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Auth"])

def get_db(request: Request):
    return request.app.state.db

def set_auth_cookies(response: Response, access_token: str, refresh_token: str):
    is_production = os.environ.get("ENVIRONMENT", "development") == "production"

    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=is_production,
        samesite="none" if is_production else "lax",
        max_age=3600,
        path="/",
    )

    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=is_production,
        samesite="none" if is_production else "lax",
        max_age=604800,
        path="/",
    )

def serialize_user(user: dict) -> dict:
    return {
        "id": str(user["_id"]),
        "name": user.get("name", ""),
        "email": user.get("email", ""),
        "role": user.get("role", "customer"),
        "phone": user.get("phone"),
        "created_at": user.get("created_at", ""),
    }

@router.post("/register")
async def register(data: RegisterInput, request: Request, response: Response):
    db = get_db(request)
    email = data.email.lower().strip()
    if await db.users.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="Email already registered")
    if len(data.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    user_doc = {
        "name": data.name.strip(),
        "email": email,
        "password_hash": hash_password(data.password),
        "role": "customer",
        "phone": data.phone,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    result = await db.users.insert_one(user_doc)
    user_id = str(result.inserted_id)

    access = create_access_token(user_id, email)
    refresh = create_refresh_token(user_id)
    set_auth_cookies(response, access, refresh)

    user_doc["_id"] = result.inserted_id
    return {"user": serialize_user(user_doc), "access_token": access}

@router.post("/login")
async def login(data: LoginInput, request: Request, response: Response):
    db = get_db(request)
    email = data.email.lower().strip()
    ip = request.client.host if request.client else "unknown"
    identifier = f"{ip}:{email}"

    await check_brute_force(db, identifier)

    user = await db.users.find_one({"email": email})
    if not user or not verify_password(data.password, user["password_hash"]):
        await record_failed_attempt(db, identifier)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    await clear_failed_attempts(db, identifier)
    user_id = str(user["_id"])
    access = create_access_token(user_id, email)
    refresh = create_refresh_token(user_id)
    set_auth_cookies(response, access, refresh)

    return {"user": serialize_user(user), "access_token": access}

@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Logged out"}

@router.get("/me")
async def me(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    return {"user": user}

@router.post("/refresh")
async def refresh(request: Request, response: Response):
    db = get_db(request)
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=401, detail="No refresh token")
    try:
        payload = jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        access = create_access_token(str(user["_id"]), user["email"])
        set_auth_cookies(response, access, token)
        return {"access_token": access}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

@router.post("/forgot-password")
async def forgot_password(data: ForgotPasswordInput, request: Request):
    db = get_db(request)
    email = data.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user:
        # Don't reveal whether email exists
        return {"message": "Se o email existir, um link de recuperacao foi enviado"}
    token = generate_reset_token()
    await db.password_reset_tokens.insert_one({
        "token": token,
        "user_id": str(user["_id"]),
        "email": email,
        "used": False,
        "expires_at": datetime.now(timezone.utc) + timedelta(hours=1),
        "created_at": datetime.now(timezone.utc).isoformat()
    })

    # Send real email
    frontend_url = os.environ.get("FRONTEND_URL", "")
    reset_url = f"{frontend_url}/reset-password?token={token}"
    html = build_reset_email(reset_url, user.get("name", "Cliente"))
    await send_email(email, "TREND FORGE — Redefinir Senha", html)

    logger.info(f"[Auth] Password reset sent to {email}")
    return {"message": "Se o email existir, um link de recuperacao foi enviado"}

@router.post("/reset-password")
async def reset_password(data: ResetPasswordInput, request: Request):
    db = get_db(request)
    record = await db.password_reset_tokens.find_one({"token": data.token, "used": False})
    if not record:
        raise HTTPException(status_code=400, detail="Token invalido ou expirado")
    # Check expiry
    expires_at = record.get("expires_at")
    if expires_at and datetime.now(timezone.utc) > expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at:
        raise HTTPException(status_code=400, detail="Token expirado. Solicite um novo link.")
    if len(data.new_password) < 6:
        raise HTTPException(status_code=400, detail="Senha deve ter pelo menos 6 caracteres")
    await db.users.update_one(
        {"_id": ObjectId(record["user_id"])},
        {"$set": {"password_hash": hash_password(data.new_password)}}
    )
    await db.password_reset_tokens.update_one({"token": data.token}, {"$set": {"used": True}})
    return {"message": "Password reset successful"}

# ─── Addresses ──────────────────────────────────────
@router.get("/addresses")
async def list_addresses(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    addresses = await db.addresses.find({"user_id": user["_id"]}).to_list(50)
    for a in addresses:
        a["_id"] = str(a["_id"])
    return {"addresses": addresses}

@router.post("/addresses")
async def create_address(data: AddressInput, request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    doc = data.model_dump()
    doc["user_id"] = user["_id"]
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    if data.is_default:
        await db.addresses.update_many({"user_id": user["_id"]}, {"$set": {"is_default": False}})
    result = await db.addresses.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    return {"address": doc}

@router.delete("/addresses/{address_id}")
async def delete_address(address_id: str, request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    result = await db.addresses.delete_one({"_id": ObjectId(address_id), "user_id": user["_id"]})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Address not found")
    return {"message": "Address deleted"}

# ─── Profile Update ─────────────────────────────────
@router.put("/profile")
async def update_profile(request: Request):
    db = get_db(request)
    user = await get_current_user(request, db)
    body = await request.json()

    allowed_fields = {"name", "phone"}
    update = {k: v for k, v in body.items() if k in allowed_fields and v is not None}

    if not update:
        raise HTTPException(status_code=400, detail="No fields to update")

    if "name" in update:
        update["name"] = update["name"].strip()
        if len(update["name"]) < 2:
            raise HTTPException(status_code=400, detail="Name must be at least 2 characters")

    update["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.users.update_one({"_id": ObjectId(user["_id"])}, {"$set": update})

    updated_user = await db.users.find_one({"_id": ObjectId(user["_id"])})
    return {"user": serialize_user(updated_user)}

@router.put("/change-password")
async def change_password(request: Request):
    db = get_db(request)
    user_data = await get_current_user(request, db)

    body = await request.json()
    current_password = body.get("current_password", "")
    new_password = body.get("new_password", "")

    if not current_password or not new_password:
        raise HTTPException(status_code=400, detail="Senha atual e nova senha sao obrigatorias")
    if len(new_password) < 6:
        raise HTTPException(status_code=400, detail="Nova senha deve ter pelo menos 6 caracteres")

    # Verify current password
    full_user = await db.users.find_one({"_id": ObjectId(user_data["_id"])})
    if not verify_password(current_password, full_user["password_hash"]):
        raise HTTPException(status_code=400, detail="Senha atual incorreta")

    await db.users.update_one(
        {"_id": ObjectId(user_data["_id"])},
        {"$set": {"password_hash": hash_password(new_password), "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    logger.info(f"[Auth] Password changed for {user_data.get('email')}")
    return {"message": "Senha alterada com sucesso"}
