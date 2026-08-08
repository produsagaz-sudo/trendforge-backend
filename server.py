from pathlib import Path
import os
import logging

from dotenv import load_dotenv

# ============================================================
# CARREGAR .ENV
# ============================================================

ROOT_DIR = Path(__file__).resolve().parent
ENV_FILE = ROOT_DIR / ".env"

load_dotenv(ENV_FILE)

# ============================================================
# FASTAPI
# ============================================================

from fastapi import FastAPI, APIRouter
from starlette.middleware.cors import CORSMiddleware

# ============================================================
# MONGODB
# ============================================================

from motor.motor_asyncio import AsyncIOMotorClient

# ============================================================
# ROTAS
# ============================================================

from routes.auth_routes import router as auth_router
from routes.product_routes import (
    router as product_router,
    cat_router,
    col_router,
)
from routes.cart_routes import router as cart_router
from routes.order_routes import (
    router as order_router,
    webhook_router,
)
from routes.shipping_routes import router as shipping_router
from routes.coupon_routes import router as coupon_router
from routes.admin_routes import router as admin_router

from seeds import run_all_seeds

# ============================================================
# LOGGING
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)

# ============================================================
# VALIDAR VARIÁVEIS DO .ENV
# ============================================================

mongo_url = os.getenv("MONGO_URL")
db_name = os.getenv("DB_NAME")

if not mongo_url:
    raise RuntimeError(
        f"MONGO_URL não encontrada no arquivo: {ENV_FILE}"
    )

if not db_name:
    raise RuntimeError(
        f"DB_NAME não encontrada no arquivo: {ENV_FILE}"
    )

logger.info("[ENV] .env carregado de: %s", ENV_FILE)
logger.info("[ENV] MONGO_URL encontrada: SIM")
logger.info("[ENV] DB_NAME: %s", db_name)

# ============================================================
# MONGODB
# ============================================================

client = AsyncIOMotorClient(mongo_url)

db = client[db_name]

# ============================================================
# CREATE APP
# ============================================================

app = FastAPI(
    title="TrendForge API",
    version="1.0.0",
    description="E-commerce backend for TREND FORGE streetwear",
)

# Disponibiliza o banco para as rotas
app.state.db = db

# ============================================================
# API BASE
# ============================================================

api_base = APIRouter(prefix="/api")


@api_base.get("/")
async def root():
    return {
        "message": "TrendForge API v1.0",
        "status": "running",
    }


@api_base.get("/health")
async def health():
    return {
        "status": "ok",
    }


# ============================================================
# INCLUIR ROTAS
# ============================================================

app.include_router(api_base)

app.include_router(auth_router)

app.include_router(product_router)
app.include_router(cat_router)
app.include_router(col_router)

app.include_router(cart_router)

app.include_router(order_router)
app.include_router(webhook_router)

app.include_router(shipping_router)

app.include_router(coupon_router)

app.include_router(admin_router)

# ============================================================
# CORS
# ============================================================

frontend_url = os.getenv(
    "FRONTEND_URL",
    "http://localhost:3000",
)

cors_origins_raw = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000",
)

cors_origins = [
    origin.strip()
    for origin in cors_origins_raw.split(",")
    if origin.strip()
]

# Adiciona o frontend automaticamente
if frontend_url not in cors_origins:
    cors_origins.append(frontend_url)

# Desenvolvimento local
if "http://localhost:3000" not in cors_origins:
    cors_origins.append("http://localhost:3000")

if "http://127.0.0.1:3000" not in cors_origins:
    cors_origins.append("http://127.0.0.1:3000")

logger.info("[CORS] Origins permitidas: %s", cors_origins)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================
# STARTUP
# ============================================================

@app.on_event("startup")
async def startup():

    logger.info("[Startup] Conectando ao MongoDB...")

    try:
        await db.command("ping")
        logger.info("[Startup] MongoDB conectado com sucesso!")
    except Exception as e:
        logger.error(
            "[Startup] Erro ao conectar no MongoDB: %s",
            e,
        )
        raise

    # --------------------------------------------------------
    # INDEXES
    # --------------------------------------------------------

    logger.info("[Startup] Criando indexes...")

    await db.users.create_index(
        "email",
        unique=True,
    )

    await db.products.create_index(
        "slug",
        unique=True,
    )

    await db.products.create_index(
        "category_id",
    )

    await db.products.create_index(
        "is_active",
    )

    await db.categories.create_index(
        "slug",
        unique=True,
    )

    await db.coupons.create_index(
        "code",
        unique=True,
    )

    await db.carts.create_index(
        "user_id",
        unique=True,
    )

    await db.orders.create_index(
        "user_id",
    )

    await db.orders.create_index(
        "order_number",
        unique=True,
    )

    await db.login_attempts.create_index(
        "identifier",
    )

    await db.password_reset_tokens.create_index(
        "expires_at",
        expireAfterSeconds=3600,
    )

    await db.addresses.create_index(
        "user_id",
    )

    logger.info("[Startup] Indexes criados com sucesso!")

    # --------------------------------------------------------
    # SEEDS
    # --------------------------------------------------------

    logger.info("[Startup] Executando seeds...")

    await run_all_seeds(db)

    logger.info(
        "[Startup] Seeds concluídos. TrendForge API pronta!"
    )


# ============================================================
# SHUTDOWN
# ============================================================

@app.on_event("shutdown")
async def shutdown():

    logger.info("[Shutdown] Fechando conexão com MongoDB...")

    client.close()

    logger.info("[Shutdown] MongoDB desconectado.")