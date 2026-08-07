import os
from aiocryptopay import AioCryptoPay, Networks

# Токен CryptoBot (получать в @CryptoBot -> Crypto Pay)
CRYPTO_PAY_TOKEN = os.environ.get("CRYPTO_PAY_TOKEN", "617648:AApEt0Wc8Txs5MU5tTwo2jtaV1rip0NKzz8")

# Инициализация клиента CryptoPay (без аргумента proxy, который вызывал ошибку)
crypto = AioCryptoPay(token=CRYPTO_PAY_TOKEN, network=Networks.MAIN_NET)


async def create_crypto_invoice(amount_rub: float):
    """
    Создает инвойс в CryptoBot на указанную сумму в рублях (RUB).
    Автоматически конвертирует рубли в эквивалент USDT (или запрашивается в fiat).
    """
    # Создаем счет в рублях (RUB), CryptoBot сам переведет в криптовалюту по курсу
    invoice = await crypto.create_invoice(
        asset='RUB',
        amount=amount_rub,
        description=f"Пополнение баланса на {amount_rub} руб."
    )
    return invoice


async def check_crypto_invoice(invoice_id: int) -> bool:
    """
    Проверяет статус инвойса по его ID.
    Возвращает True, если счет оплачен, иначе False.
    """
    try:
        invoices = await crypto.get_invoices(invoice_ids=invoice_id)
        if invoices:
            status = invoices[0].status
            # Возможные статусы: 'active', 'paid', 'expired'
            if status == 'paid':
                return True
        return False
    except Exception as e:
        print(f"[CryptoPay Error] Ошибка проверки инвойса {invoice_id}: {e}")
        return False