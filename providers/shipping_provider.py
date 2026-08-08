"""
Shipping Providers:
1. MelhorEnvioShippingProvider — Real API (Correios, JadLog, etc.)
2. LocalDeliveryProvider — Moto Flash for configured RJ zones (configurable prices in admin)
"""

from abc import ABC, abstractmethod
from typing import List, Optional
import logging
import os
import aiohttp

logger = logging.getLogger(__name__)


class ShippingProvider(ABC):
    @abstractmethod
    async def calculate_shipping(self, origin_zip: str, dest_zip: str, items: list) -> List[dict]:
        pass

    @abstractmethod
    async def validate_cep(self, zip_code: str) -> dict:
        pass

    @abstractmethod
    async def get_available_services(self) -> List[dict]:
        pass


class MelhorEnvioShippingProvider(ShippingProvider):
    """
    Real shipping calculation via Melhor Envio API.
    Docs: https://docs.melhorenvio.com.br/reference/calculo-de-fretes-por-produtos
    """

    VIACEP_URL = "https://viacep.com.br/ws/{}/json/"

    # Default product dimensions for streetwear items (cm / kg)
    DEFAULT_WIDTH = 30
    DEFAULT_HEIGHT = 5
    DEFAULT_LENGTH = 40
    DEFAULT_WEIGHT = 0.4  # 400g per item

    def __init__(self):
        self.token = os.environ.get("MELHOR_ENVIO_TOKEN", "")
        self.base_url = os.environ.get("MELHOR_ENVIO_URL", "https://melhorenvio.com.br")

    async def validate_cep(self, zip_code: str) -> dict:
        clean = zip_code.replace("-", "").strip()
        if len(clean) != 8 or not clean.isdigit():
            return {"valid": False, "message": "CEP invalido. Use 8 digitos."}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.VIACEP_URL.format(clean), timeout=aiohttp.ClientTimeout(total=5)) as resp:
                    if resp.status != 200:
                        return {"valid": False, "message": "Erro ao consultar CEP"}
                    data = await resp.json()
                    if data.get("erro"):
                        return {"valid": False, "message": "CEP nao encontrado"}
                    return {
                        "valid": True,
                        "zip_code": data.get("cep", f"{clean[:5]}-{clean[5:]}"),
                        "street": data.get("logradouro", ""),
                        "neighborhood": data.get("bairro", ""),
                        "city": data.get("localidade", ""),
                        "state": data.get("uf", ""),
                        "complement": data.get("complemento", ""),
                    }
        except Exception as e:
            logger.warning(f"[ViaCEP] Error: {e}")
            return {"valid": True, "zip_code": f"{clean[:5]}-{clean[5:]}", "city": "", "state": ""}

    async def calculate_shipping(self, origin_zip: str, dest_zip: str, items: list) -> List[dict]:
        if not self.token:
            logger.error("[MelhorEnvio] Token not configured")
            return []

        clean_origin = origin_zip.replace("-", "").strip()
        clean_dest = dest_zip.replace("-", "").strip()
        if len(clean_dest) != 8 or not clean_dest.isdigit():
            return []

        # Build products array from cart items
        products = []
        for item in items:
            qty = item.get("quantity", 1)
            price = item.get("insurance_value", item.get("unit_price", 50))
            products.append({
                "id": str(item.get("product_id", "1")),
                "width": item.get("width", self.DEFAULT_WIDTH),
                "height": item.get("height", self.DEFAULT_HEIGHT),
                "length": item.get("length", self.DEFAULT_LENGTH),
                "weight": item.get("weight", self.DEFAULT_WEIGHT),
                "insurance_value": float(price),
                "quantity": qty,
            })

        if not products:
            products = [{"id": "1", "width": 30, "height": 5, "length": 40, "weight": 0.4, "insurance_value": 50, "quantity": 1}]

        payload = {
            "from": {"postal_code": clean_origin},
            "to": {"postal_code": clean_dest},
            "products": products,
        }

        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "TrendForge/TREND FORGE (TRENDEFORGE1234@GMAIL.COM)",
        }

        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.base_url}/api/v2/me/shipment/calculate"
                async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status != 200:
                        text = await resp.text()
                        logger.error(f"[MelhorEnvio] HTTP {resp.status}: {text[:300]}")
                        return []

                    data = await resp.json()

            options = []
            for svc in data:
                if svc.get("error"):
                    logger.debug(f"[MelhorEnvio] Service {svc.get('name')} error: {svc.get('error')}")
                    continue

                price = svc.get("custom_price") or svc.get("price")
                delivery_time = svc.get("custom_delivery_time") or svc.get("delivery_time")

                if not price:
                    continue

                try:
                    price_float = float(price)
                except (ValueError, TypeError):
                    continue

                company = svc.get("company", {})
                company_name = company.get("name", "")
                service_name = svc.get("name", "")

                display_name = f"{service_name}" if not company_name else f"{company_name} - {service_name}"

                options.append({
                    "service_code": str(svc.get("id", "")),
                    "service_name": display_name,
                    "company": company_name,
                    "price": round(price_float, 2),
                    "estimated_days": int(delivery_time) if delivery_time else 0,
                    "description": f"Entrega em ate {delivery_time} dias uteis" if delivery_time else "",
                    "currency": svc.get("currency", "R$"),
                })

            # Sort by price
            options.sort(key=lambda x: x["price"])
            logger.info(f"[MelhorEnvio] {clean_origin} -> {clean_dest}: {len(options)} services available")
            return options

        except aiohttp.ClientError as e:
            logger.error(f"[MelhorEnvio] Connection error: {e}")
            return []
        except Exception as e:
            logger.error(f"[MelhorEnvio] Error: {e}")
            return []

    async def get_available_services(self) -> List[dict]:
        return [
            {"code": "melhor_envio", "name": "Melhor Envio", "description": "Correios, JadLog e mais transportadoras"},
        ]


class LocalDeliveryProvider:
    """
    Uber/Moto delivery option for RJ CEPs.
    No price — seller contacts buyer via WhatsApp to arrange.
    Only shown for CEPs within Rio de Janeiro state (starts with 20-28).
    """

    def is_eligible(self, zip_code: str, custom_zones: list = None) -> Optional[dict]:
        clean = zip_code.replace("-", "").strip()
        if len(clean) != 8:
            return None
        # RJ CEPs: 20000-000 to 28999-999
        prefix = int(clean[:2])
        if 20 <= prefix <= 28:
            return {
                "service_name": "Uber / Moto",
                "service_code": "uber_moto",
                "price": 0,
                "estimated_days": 0,
                "description": "Entrega via Uber/Moto — combinaremos pelo WhatsApp",
                "zone": "RJ",
                "is_local_delivery": True,
            }
        return None


# Singletons
melhor_envio_provider = MelhorEnvioShippingProvider()
local_delivery_provider = LocalDeliveryProvider()

# Keep backwards-compatible name
correios_provider = melhor_envio_provider
