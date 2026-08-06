import aiohttp
from aiohttp_socks import ProxyConnector

# Указываем SOCKS5 прокси
PROXY_URL = "socks5://sXJyEY:W6Fkv5@168.80.81.139:8000"

LZT_API_TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzUxMiJ9.eyJzdWIiOjEwMzg3MDE2LCJpc3MiOiJsenQiLCJpYXQiOjE3ODU5NTY4NTEsImp0aSI6IjEwMDI2NDYiLCJzY29wZSI6ImJhc2ljIHJlYWQgcG9zdCBjb252ZXJzYXRlIHBheW1lbnQgaW52b2ljZSBjaGF0Ym94IG1hcmtldCIsImV4cCI6MTk0MzYzNjg1MX0.VtqMKEdVTD3fj3QHpWWdNj5B57LJjeoqUCwWmCVpNf-jbxui5yIYpMO73Y1Dftion_pyozqphuChzgy6uOtecuZhXIdtTpbZDq7HTRWtr52PHTC2uB8gaLsM4yQjnsMWoJoIm1_tVLHrpUUt8l51ZJdtFNSOLoZWGnYSPVRCoyQ"
LZT_SECRET_KEY = "70ec892d0efef9109a62ea5c368e2697c8e7411206428434d79d62026f73f4de"
MERCHANT_ID = 2922
LZT_API_BASE = "https://api.lzt.market"
BOT_USERNAME = "MyShop_bot"


async def create_lzt_invoice(user_id: int, amount: float, payment_id: str) -> dict:
    """Создает счет на оплату через Lolzteam Market."""
    url = f"{LZT_API_BASE}/invoice"
    headers = {
        "Authorization": f"Bearer {LZT_API_TOKEN}",
        "Content-Type": "application/json"
    }
    redirect_url = f"https://t.me/{BOT_USERNAME}"

    payload = {
        "merchant_id": MERCHANT_ID,
        "secret_key": LZT_SECRET_KEY,
        "amount": amount,
        "currency": "rub",
        "payment_id": payment_id,
        "comment": f"Пополнение баланса | user {user_id}",
        "lifetime": 1800,
        "url_success": redirect_url,
        "url_user_cancel": redirect_url
    }

    connector = ProxyConnector.from_url(PROXY_URL)
    async with aiohttp.ClientSession(connector=connector) as http_session:
        async with http_session.post(url, json=payload, headers=headers, timeout=15) as response:
            return await response.json()


async def check_lzt_invoice(payment_id: str) -> bool:
    """Проверяет статус оплаты инвойса LZT."""
    url = f"{LZT_API_BASE}/invoice"
    headers = {
        "Authorization": f"Bearer {LZT_API_TOKEN}"
    }
    params = {
        "payment_id": payment_id,
        "merchant_id": MERCHANT_ID
    }

    try:
        connector = ProxyConnector.from_url(PROXY_URL)
        async with aiohttp.ClientSession(connector=connector) as http_session:
            async with http_session.get(url, params=params, headers=headers, timeout=15) as response:
                if response.status == 200:
                    data = await response.json()

                    invoice = data.get("invoice")
                    if isinstance(invoice, dict):
                        status = str(invoice.get("status") or invoice.get("state", "")).lower()
                        if status in ["paid", "success", "completed", "1"]:
                            return True

                    invoices = data.get("invoices") or data.get("data")
                    if isinstance(invoices, list):
                        for inv in invoices:
                            inv_pid = str(inv.get("payment_id", ""))
                            inv_status = str(inv.get("status") or inv.get("state", "")).lower()
                            if inv_pid == str(payment_id) and inv_status in ["paid", "success", "completed", "1"]:
                                return True
    except Exception as e:
        print(f"[LZT Check Error] {e}")

    return False


async def check_lzt_auth() -> bool:
    """Проверяет токен авторизации LZT."""
    try:
        connector = ProxyConnector.from_url(PROXY_URL)
        async with aiohttp.ClientSession(connector=connector) as check_session:
            headers = {"Authorization": f"Bearer {LZT_API_TOKEN}"}
            async with check_session.get(f"{LZT_API_BASE}/me", headers=headers, timeout=10) as resp:
                return resp.status == 200
    except Exception as e:
        print(f"[LZT Auth Error] {e}")
        return False