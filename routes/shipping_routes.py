from fastapi import APIRouter, Request, HTTPException
from providers.shipping_provider import melhor_envio_provider, local_delivery_provider
import os
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/shipping", tags=["Shipping"])

def get_db(request: Request):
    return request.app.state.db

@router.post("/calculate")
async def calculate_shipping(request: Request):
    db = get_db(request)
    body = await request.json()
    zip_code = body.get("zip_code", "")
    items = body.get("items", [])

    if not zip_code:
        raise HTTPException(status_code=400, detail="zip_code is required")

    # Get origin ZIP from settings or env
    settings = await db.store_settings.find_one({"key": "general"})
    origin_zip = os.environ.get("SHIPPING_ORIGIN_ZIP", "21340190")
    if settings and settings.get("shipping_origin_zip"):
        origin_zip = settings["shipping_origin_zip"]

    # Get real shipping rates from Melhor Envio
    shipping_rates = await melhor_envio_provider.calculate_shipping(origin_zip, zip_code, items)

    # Check Uber/Moto eligibility (RJ only, no price)
    local_option = local_delivery_provider.is_eligible(zip_code)

    options = shipping_rates
    if local_option:
        options.append(local_option)

    return {"shipping_options": options, "zip_code": zip_code, "origin_zip": origin_zip}

@router.post("/validate-cep")
async def validate_cep(request: Request):
    body = await request.json()
    zip_code = body.get("zip_code", "")
    result = await melhor_envio_provider.validate_cep(zip_code)
    return result

@router.get("/services")
async def get_services():
    services = await melhor_envio_provider.get_available_services()
    return {"services": services}
