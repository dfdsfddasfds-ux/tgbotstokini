from aiocryptopay import AioCryptoPay, Networks

CRYPTO_PAY_TOKEN = "617648:AApEt0Wc8Txs5MU5tTwo2jtaV1rip0NKzz8"
PROXY_URL = "socks5://sXJyEY:W6Fkv5@168.80.81.139:8000"

# Инициализация CryptoPay с прокси
crypto = AioCryptoPay(token=CRYPTO_PAY_TOKEN, network=Networks.MAIN_NET, proxy=PROXY_URL)


async def create_crypto_invoice(amount: float):
    """Создает инвойс в CryptoBot."""
    return await crypto.create_invoice(
        asset="USDT",
        amount=amount,
        fiat="RUB",
        currency_type="fiat"
    )


async def check_crypto_invoice(invoice_id: int) -> bool:
    """Проверяет статус оплаты CryptoBot."""
    try:
        invoices = await crypto.get_invoices(invoice_ids=invoice_id)
        if invoices and invoices.status == "paid":
            return True
    except Exception as e:
        print(f"[CryptoBot Check Error] {e}")
    return False