import os
import logging
import httpx

logger = logging.getLogger(__name__)

EMAIL_BASE_URL = "https://integrations.emergentagent.com"

async def send_email(to: str, subject: str, html: str):
    """Send email via Emergent managed Resend integration."""
    email_key = os.environ.get("EMERGENT_EMAIL_KEY")
    from_name = os.environ.get("EMAIL_FROM_NAME", "TREND FORGE")

    if not email_key:
        logger.warning("[Email] EMERGENT_EMAIL_KEY not set — email not sent")
        return None

    payload = {
        "to": [to],
        "subject": subject,
        "html": html,
        "from_name": from_name,
    }

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{EMAIL_BASE_URL}/api/v1/email/send",
                headers={"X-Email-Key": email_key},
                json=payload,
            )
        resp.raise_for_status()
        email_id = resp.json().get("id")
        logger.info(f"[Email] Sent to {to}: {subject} (id={email_id})")
        return email_id
    except httpx.HTTPStatusError as e:
        logger.error(f"[Email] HTTP error: {e.response.status_code} {e.response.text}")
        return None
    except Exception as e:
        logger.error(f"[Email] Error: {e}")
        return None


def build_reset_email(reset_url: str, user_name: str) -> str:
    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 500px; margin: 0 auto; background: #0A0A0A; color: #FAFAFA; padding: 40px 30px;">
      <h1 style="font-size: 28px; font-weight: 900; letter-spacing: -1px; margin: 0 0 8px 0; color: #FAFAFA;">TREND FORGE</h1>
      <p style="font-size: 10px; text-transform: uppercase; letter-spacing: 3px; color: #A1A1AA; margin: 0 0 30px 0;">FORJANDO TENDÊNCIAS</p>
      <hr style="border: none; border-top: 1px solid #27272A; margin: 0 0 30px 0;" />
      <p style="font-size: 14px; color: #FAFAFA; margin: 0 0 8px 0;">Ola, <strong>{user_name}</strong></p>
      <p style="font-size: 14px; color: #A1A1AA; line-height: 1.6; margin: 0 0 24px 0;">Recebemos uma solicitacao para redefinir sua senha. Clique no botao abaixo para criar uma nova senha:</p>
      <a href="{reset_url}" style="display: inline-block; background: #E60000; color: #FFFFFF; text-decoration: none; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 2px; padding: 14px 32px;"
      >Redefinir Senha</a>
      <p style="font-size: 12px; color: #52525B; margin: 24px 0 0 0; line-height: 1.5;">Se voce nao solicitou esta alteracao, ignore este email. O link expira em 1 hora.</p>
      <hr style="border: none; border-top: 1px solid #27272A; margin: 30px 0 16px 0;" />
      <p style="font-size: 10px; color: #52525B; text-transform: uppercase; letter-spacing: 1px;">TREND FORGE &mdash; Streetwear Premium</p>
    </div>
    """
