import asyncio
import os
import sqlite3
import uuid
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import ReplyKeyboardBuilder
from aiogram.types import (
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    Message,
    BufferedInputFile
)

# Импорты из файлов, которые лежат в корне проекта
from lolz import create_lzt_invoice, check_lzt_invoice, check_lzt_auth
from crypto_pay import create_crypto_invoice, check_crypto_invoice

# --- Настройки бота ---
TOKEN = os.environ.get("TOKEN_BOT", "8493873034:AAGPUcyQhYta6AwYUTdf9snMpxJxpnOMsqI")
PROXY_URL = "socks5://sXJyEY:W6Fkv5@168.80.81.139:8000"

ADMIN_ID = 5273136273  # Ваш ID администратора

TOKEN_FILE = "token.txt"
DB_FILE = "database.db"
LOG_FILE = "activity_log.txt"

# Инициализация бота с SOCKS5 прокси
session = AiohttpSession(proxy=PROXY_URL)
bot = Bot(token=TOKEN, session=session)
dp = Dispatcher(storage=MemoryStorage())

# Временное хранилище платежей LZT: payment_id -> (user_id, amount)
pending_lzt = {}


# --- Система логирования в txt ---

def log_user_action(user_id: int, username: str, full_name: str, action: str):
    """Записывает действие пользователя в txt файл с временной меткой."""
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    username_str = f"@{username}" if username else "нет юзернейма"
    log_line = f"[{current_time}] | ID: {user_id} | {full_name} ({username_str}) | Действие: {action}\n"

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(log_line)


# --- Работа с базой данных SQLite ---

def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                balance REAL DEFAULT 0.0
            )
        """)
        conn.commit()


def get_user_balance(user_id: int) -> float:
    with sqlite3.connect(DB_FILE) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        if row:
            return row[0]
        else:
            cursor.execute("INSERT INTO users (user_id, balance) VALUES (?, ?)", (user_id, 0.0))
            conn.commit()
            return 0.0


def update_user_balance(user_id: int, amount: float):
    with sqlite3.connect(DB_FILE) as conn:
        cursor = conn.cursor()
        cursor.execute("INSERT OR IGNORE INTO users (user_id, balance) VALUES (?, ?)", (user_id, 0.0))
        cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
        conn.commit()


# --- Работа с файлом товаров ---

def get_tokens_count() -> int:
    if not os.path.exists(TOKEN_FILE):
        return 0
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        return len([line for line in f if line.strip()])


def get_and_remove_tokens(count: int) -> list[str]:
    if not os.path.exists(TOKEN_FILE):
        return []

    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]

    if len(lines) < count:
        return []

    extracted = lines[:count]
    remaining = lines[count:]

    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.writelines([f"{line}\n" for line in remaining])

    return extracted


def add_tokens_from_file_content(file_content: str) -> int:
    new_tokens = [line.strip() for line in file_content.splitlines() if line.strip()]
    if not new_tokens:
        return 0

    with open(TOKEN_FILE, "a", encoding="utf-8") as f:
        for token in new_tokens:
            f.write(token + "\n")

    return len(new_tokens)


# --- Состояния FSM ---

class DepositStates(StatesGroup):
    waiting_for_amount = State()


class BuyTokenStates(StatesGroup):
    waiting_for_tokens_count = State()


class AdminStates(StatesGroup):
    waiting_for_token_file = State()
    waiting_for_user_id_balance = State()
    waiting_for_balance_amount = State()


# --- Клавиатуры ---

def get_main_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.add(KeyboardButton(text="👤 Профиль"))
    builder.add(KeyboardButton(text="🛒 Магазин"))
    builder.add(KeyboardButton(text="ℹ️ О нас"))
    builder.adjust(2)
    return builder.as_markup(resize_keyboard=True)


def get_admin_keyboard():
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📥 Загрузить токены (.txt)", callback_data="admin_upload_tokens")],
            [InlineKeyboardButton(text="🗄 Скачать базу токенов (TXT)", callback_data="admin_download_tokens_file")],
            [InlineKeyboardButton(text="💰 Выдать / Снять баланс", callback_data="admin_manage_balance")],
            [InlineKeyboardButton(text="📊 Статистика токенов", callback_data="admin_stats")],
            [InlineKeyboardButton(text="📄 Скачать лог файл", callback_data="admin_download_logs")],
            [InlineKeyboardButton(text="🗄 Скачать базу данных (DB)", callback_data="admin_download_db")]
        ]
    )
    return keyboard


# --- Хэндлеры ---

@dp.message(Command("start"))
async def start(message: types.Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    username = message.from_user.username
    full_name = message.from_user.full_name

    get_user_balance(user_id)
    log_user_action(user_id, username, full_name, "Запустил бота (/start)")

    welcome_text = (
        f"✨ <b>Добро пожаловать, {full_name}!</b>\n\n"
        f"🤖 Рады видеть вас в нашем автоматизированном магазине цифровых товаров.\n"
        f"👇 Выберите нужный раздел в меню ниже:"
    )
    await message.answer(
        welcome_text,
        parse_mode="HTML",
        reply_markup=get_main_keyboard()
    )


@dp.message(Command("admin"))
async def admin_panel(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                        "Попытка зайти в админку без прав")
        return

    log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                    "Открыл панель администратора")
    await state.clear()
    await message.answer(
        "🛠 <b>Панель администратора:</b>\n\n"
        "Выберите необходимое действие для управления магазином:",
        parse_mode="HTML",
        reply_markup=get_admin_keyboard()
    )


@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    count = get_tokens_count()
    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Просмотрел статистику токенов")

    await callback.message.edit_text(
        f"📊 <b>Статистика магазина:</b>\n\n"
        f"📦 Токенов в наличии: <b>{count} шт.</b>\n"
        f"📂 Файл базы: <code>{TOKEN_FILE}</code>",
        parse_mode="HTML",
        reply_markup=get_admin_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_download_logs")
async def admin_download_logs(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    if not os.path.exists(LOG_FILE) or os.path.getsize(LOG_FILE) == 0:
        await callback.answer("⚠️ Лог-файл пока пуст!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Скачал файл логов активности")
    document_file = BufferedInputFile.from_file(LOG_FILE, filename="activity_log.txt")

    await callback.message.answer_document(
        document=document_file,
        caption="📄 <b>История действий всех пользователей бота</b>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_download_db")
async def admin_download_db(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    if not os.path.exists(DB_FILE) or os.path.getsize(DB_FILE) == 0:
        await callback.answer("⚠️ База данных пока пуста или не найдена!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Скачал файл базы данных")
    document_file = BufferedInputFile.from_file(DB_FILE, filename="database.db")

    await callback.message.answer_document(
        document=document_file,
        caption="🗄 <b>Актуальная база данных SQLite бота (клиенты и балансы)</b>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_download_tokens_file")
async def admin_download_tokens_file(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    if not os.path.exists(TOKEN_FILE) or os.path.getsize(TOKEN_FILE) == 0:
        await callback.answer("⚠️ Файл с токенами пуст или не найден!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Скачал файл базы токенов")
    document_file = BufferedInputFile.from_file(TOKEN_FILE, filename="token.txt")

    await callback.message.answer_document(
        document=document_file,
        caption="📦 <b>Актуальная база токенов</b>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_upload_tokens")
async def admin_upload_tokens_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Начал процесс загрузки токенов")
    await callback.message.answer(
        "📥 <b>Загрузка токенов</b>\n\n"
        "Отправьте мне <b>.txt файл</b> с токенами.\n"
        "<i>Каждый токен должен располагаться с новой строки.</i>",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.waiting_for_token_file)
    await callback.answer()


@dp.message(AdminStates.waiting_for_token_file, F.document)
async def admin_receive_token_file(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    document = message.document
    if not document.file_name.endswith(".txt"):
        await message.answer("❌ <b>Ошибка:</b> Пожалуйста, отправьте документ с расширением <code>.txt</code>",
                             parse_mode="HTML")
        return

    try:
        file_info = await bot.get_file(document.file_id)
        file_bytes = await bot.download_file(file_info.file_path)

        file_content = file_bytes.read().decode("utf-8")
        added_count = add_tokens_from_file_content(file_content)

        log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                        f"Загрузил токены через файл: {added_count} шт.")
        await message.answer(
            f"✅ <b>Загрузка успешно завершена!</b>\n\n"
            f"➕ Добавлено новых токенов: <b>{added_count} шт.</b>\n"
            f"📦 Всего в наличии: <b>{get_tokens_count()} шт.</b>",
            parse_mode="HTML",
            reply_markup=get_admin_keyboard()
        )
    except Exception as e:
        await message.answer(f"❌ <b>Произошла ошибка при обработке файла:</b>\n<code>{e}</code>", parse_mode="HTML")

    await state.clear()


@dp.callback_query(F.data == "admin_manage_balance")
async def admin_manage_balance_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Запросил управление балансом пользователя")
    await callback.message.answer(
        "💰 <b>Управление балансом</b>\n\n"
        "👤 Введите <b>ID пользователя</b>, которому хотите изменить баланс:\n\n"
        "<i>💡 Чтобы списать баланс, укажите сумму со знаком минус, например: <code>-100</code></i>",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.waiting_for_user_id_balance)
    await callback.answer()


@dp.message(AdminStates.waiting_for_user_id_balance)
async def admin_receive_user_id(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    if not message.text.isdigit():
        await message.answer("❌ <b>Ошибка:</b> ID должен состоять только из цифр. Попробуйте снова:", parse_mode="HTML")
        return

    user_id = int(message.text)
    await state.update_data(target_user_id=user_id)

    current_bal = get_user_balance(user_id)
    await message.answer(
        f"👤 Пользователь ID: <code>{user_id}</code>\n"
        f"💰 Текущий баланс: <b>{current_bal:.2f} руб.</b>\n\n"
        f"📥 Введите сумму для добавления (или снятия, например: <code>-50</code>):",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.waiting_for_balance_amount)


@dp.message(AdminStates.waiting_for_balance_amount)
async def admin_receive_balance_amount(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return

    try:
        amount = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer(
            "❌ <b>Некорректная сумма.</b> Введите число (например: <code>150</code> или <code>-50</code>):",
            parse_mode="HTML")
        return

    data = await state.get_data()
    target_user_id = data.get("target_user_id")

    update_user_balance(target_user_id, amount)
    new_bal = get_user_balance(target_user_id)

    log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                    f"Изменил баланс юзеру {target_user_id} на {amount:+.2f} руб.")
    await message.answer(
        f"✅ <b>Баланс успешно обновлен!</b>\n\n"
        f"👤 Пользователь: <code>{target_user_id}</code>\n"
        f"🔄 Изменение: <b>{amount:+.2f} руб.</b>\n"
        f"💰 Новый баланс: <b>{new_bal:.2f} руб.</b>",
        parse_mode="HTML",
        reply_markup=get_admin_keyboard()
    )
    await state.clear()


@dp.message(F.text == "ℹ️ О нас")
async def show_o_nas(message: types.Message, state: FSMContext):
    log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                    "Открыл раздел 'О нас'")
    o_nas_text = (
        f"⭐ <b>О нашем магазине</b>\n\n"
        f"🛍 Мы специализируемся на быстрой и надежной продаже качественных телеграм-токенов.\n"
        f"🧑‍💼 В случае возникновения проблем или невалида обращайтесь к менеджеру: @bedorasik\n"
        f"🛡 Гарантируем качественный сервис и поддержку.\n"
    )
    inline_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📖 Тема на LOLZTEAM", callback_data="tema_lolz"
                )
            ]
        ]
    )
    await message.answer(
        o_nas_text, parse_mode="HTML", reply_markup=inline_keyboard
    )


@dp.message(Command("addbalance"))
async def admin_add_balance(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    args = message.text.split()
    if len(args) == 3 and args[1].isdigit():
        target_id = int(args[1])
        try:
            amount = float(args[2])
            update_user_balance(target_id, amount)
            log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                            f"Команда addbalance: зачислил {amount} руб. пользователю {target_id}")
            await message.answer(f"✅ Успешно зачислено <b>{amount} руб.</b> пользователю <code>{target_id}</code>",
                                 parse_mode="HTML")
        except ValueError:
            await message.answer("❌ Некорректная сумма.")


@dp.message(F.text == "👤 Профиль")
async def show_profile(message: types.Message):
    user_id = message.from_user.id
    log_user_action(user_id, message.from_user.username, message.from_user.full_name, "Открыл профиль")

    first_name = message.from_user.first_name
    username = message.from_user.username
    username_text = f"@{username}" if username else "Не установлен"

    user_bal = get_user_balance(user_id)

    profile_text = (
        f"📂 <b>Личный кабинет</b>\n\n"
        f"👤 <b>Имя:</b> {first_name}\n"
        f"🏷 <b>Юзернейм:</b> {username_text}\n"
        f"🆔 <b>Telegram ID:</b> <code>{user_id}</code>\n"
        f"💰 <b>Баланс:</b> <b>{user_bal:.2f} руб.</b>"
    )
    inline_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💚 Пополнить через LOLZ", callback_data="pay_select_lzt"),
                InlineKeyboardButton(text="💳 Пополнить через CryptoBot", callback_data="pay_select_crypto")
            ]
        ]
    )
    await message.answer(profile_text, parse_mode="HTML", reply_markup=inline_keyboard)


@dp.callback_query(F.data.startswith("pay_select_"))
async def process_select_pay_method(callback: CallbackQuery, state: FSMContext):
    method = callback.data.replace("pay_select_", "")
    await state.update_data(pay_method=method)

    method_name = "LOLZTEAM" if method == "lzt" else "CryptoBot"
    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    f"Выбрал способ пополнения: {method_name}")

    await callback.message.answer(
        f"💳 <b>Пополнение баланса ({method_name})</b>\n\n"
        f"Введите сумму пополнения в рублях (минимум <b>10 руб.</b>):",
        parse_mode="HTML"
    )
    await state.set_state(DepositStates.waiting_for_amount)
    await callback.answer()


@dp.callback_query(F.data == "tema_lolz")
async def process_tema_lolz(callback: CallbackQuery):
    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Нажал на кнопку 'Тема на лолзе'")
    await callback.answer()
    await callback.message.answer("🚧 Раздел темы на форуме находится в разработке.")


@dp.message(DepositStates.waiting_for_amount)
async def process_amount_input(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ <b>Ошибка:</b> Пожалуйста, введите целое число!", parse_mode="HTML")
        return

    amount = int(message.text)
    if amount < 10:
        await message.answer("⚠️ <b>Минимальная сумма пополнения — 10 рублей.</b>", parse_mode="HTML")
        return

    user_data = await state.get_data()
    pay_method = user_data.get("pay_method", "lzt")
    user_id = message.from_user.id

    log_user_action(user_id, message.from_user.username, message.from_user.full_name,
                    f"Создал счет на пополнение: {amount} руб. через {pay_method}")

    if pay_method == "lzt":
        payment_id = f"{user_id}_{uuid.uuid4().hex[:8]}"
        pending_lzt[payment_id] = (user_id, amount)

        try:
            res = await create_lzt_invoice(user_id, amount, payment_id)

            invoice_data = res.get("invoice", {})
            pay_url = invoice_data.get("url") or res.get("url")

            if not pay_url:
                errors = res.get("errors", [])
                error_msg = errors[0] if errors else res.get("error_description",
                                                             res.get("message", "Ошибка создания счета"))
                await message.answer(f"❌ <b>Не удалось создать счет LOLZ:</b>\n{error_msg}", parse_mode="HTML")
                return

            inline_keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🔗 Оплатить на LOLZ", url=pay_url)],
                    [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check_lzt_{payment_id}")]
                ]
            )

            await message.answer(
                f"🧾 <b>Счет LOLZTEAM создан!</b>\n\n"
                f"💵 Сумма к оплате: <b>{amount} руб.</b>\n\n"
                f"<i>Нажмите кнопку ниже для перехода к оплате, после чего нажмите «Проверить оплату».</i>",
                parse_mode="HTML",
                reply_markup=inline_keyboard
            )
        except Exception as e:
            await message.answer(f"❌ <b>Ошибка соединения с API Lolzteam:</b>\n<code>{e}</code>", parse_mode="HTML")

    else:
        try:
            invoice = await create_crypto_invoice(amount)
            inline_keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🔗 Оплатить в CryptoBot", url=invoice.bot_invoice_url)],
                    [InlineKeyboardButton(text="🔄 Проверить оплату",
                                          callback_data=f"check_crypto_{invoice.invoice_id}_{amount}")]
                ]
            )

            await message.answer(
                f"🧾 <b>Счет CryptoBot создан!</b>\n\n"
                f"💵 Сумма к оплате: <b>{amount} руб.</b>\n\n"
                f"<i>Оплатите по ссылке и нажмите «Проверить оплату».</i>",
                parse_mode="HTML",
                reply_markup=inline_keyboard
            )
        except Exception as e:
            await message.answer(f"❌ <b>Ошибка при создании счета CryptoBot:</b>\n<code>{e}</code>", parse_mode="HTML")

    await state.clear()


@dp.callback_query(F.data.startswith("check_lzt_"))
async def check_lzt_payment(callback: CallbackQuery):
    payment_id = callback.data.replace("check_lzt_", "")
    record = pending_lzt.get(payment_id)

    if await check_lzt_invoice(payment_id):
        if record:
            user_id, amount = record
            pending_lzt.pop(payment_id, None)
        else:
            try:
                user_id = int(payment_id.split("_")[0])
                amount = 0.0
            except ValueError:
                user_id = callback.from_user.id
                amount = 0.0

        if amount > 0:
            update_user_balance(user_id, amount)
            new_balance = get_user_balance(user_id)
            log_user_action(user_id, callback.from_user.username, callback.from_user.full_name,
                            f"Успешно пополнил баланс через LOLZ на {amount} руб.")

            await callback.message.edit_text(
                f"✅ <b>Оплата прошла успешно!</b>\n\n"
                f"💰 Ваш баланс пополнен на: <b>{amount} руб.</b>\n"
                f"💳 Текущий баланс: <b>{new_balance:.2f} руб.</b>",
                parse_mode="HTML"
            )
            await callback.answer("Баланс успешно пополнен!")
        else:
            await callback.answer("✅ Счет успешно оплачен!", show_alert=True)
    else:
        await callback.answer("⏳ Оплата еще не поступила. Попробуйте позже.", show_alert=True)


@dp.callback_query(F.data.startswith("check_crypto_"))
async def check_crypto_payment(callback: CallbackQuery):
    user_id = callback.from_user.id
    _, _, invoice_id, amount = callback.data.split("_")
    invoice_id = int(invoice_id)
    amount = float(amount)

    if await check_crypto_invoice(invoice_id):
        update_user_balance(user_id, amount)
        new_balance = get_user_balance(user_id)

        log_user_action(user_id, callback.from_user.username, callback.from_user.full_name,
                        f"Успешно пополнил баланс через CryptoBot на {amount} руб.")
        await callback.message.edit_text(
            f"✅ <b>Оплата прошла успешно!</b>\n\n"
            f"💰 Ваш баланс пополнен на: <b>{amount} руб.</b>\n"
            f"💳 Текущий баланс: <b>{new_balance:.2f} руб.</b>",
            parse_mode="HTML"
        )
        await callback.answer("Баланс успешно пополнен!")
    else:
        await callback.answer("⏳ Оплата еще не поступила. Попробуйте позже.", show_alert=True)


@dp.message(F.text == "🛒 Магазин")
async def show_magasin(message: types.Message):
    log_user_action(message.from_user.id, message.from_user.username, message.from_user.full_name,
                    "Открыл каталог магазина")
    inline_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📦 Телеграм токены", callback_data="tokeni_bot")]]
    )
    await message.answer(
        "🛍 <b>Каталог товаров</b>\n\n"
        "Выберите интересующую вас категорию:",
        parse_mode="HTML",
        reply_markup=inline_keyboard
    )


@dp.callback_query(F.data == "tokeni_bot")
async def process_tokeni_bot(callback: CallbackQuery, state: FSMContext):
    shet_tokeni = get_tokens_count()
    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Открыл категорию товаров 'Телеграм токены'")

    inline_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛒 Купить токены", callback_data="start_buy_tokens")]
        ]
    )
    await callback.message.answer(
        f"📦 <b>Товары: Телеграм токены</b>\n\n"
        f"📊 В наличии: <b>{shet_tokeni} шт.</b>\n"
        f"⏳ Отлега: <b>нет</b>\n"
        f"💵 Цена за 1 шт: <b>2 рубля</b>",
        parse_mode="HTML",
        reply_markup=inline_keyboard
    )
    await callback.answer()


@dp.callback_query(F.data == "start_buy_tokens")
async def start_buy_tokens_process(callback: CallbackQuery, state: FSMContext):
    shet_tokeni = get_tokens_count()
    if shet_tokeni <= 0:
        await callback.answer("❌ Товар временно отсутствует на складе!", show_alert=True)
        return

    log_user_action(callback.from_user.id, callback.from_user.username, callback.from_user.full_name,
                    "Запустил процесс покупки токенов")
    await callback.message.answer(
        f"🛒 <b>Покупка токенов</b>\n\n"
        f"Введите количество токенов для покупки (доступно: <b>{shet_tokeni} шт.</b>):",
        parse_mode="HTML"
    )
    await state.set_state(BuyTokenStates.waiting_for_tokens_count)
    await callback.answer()


@dp.message(BuyTokenStates.waiting_for_tokens_count)
async def process_tokens_count_input(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ <b>Ошибка:</b> Пожалуйста, введите целое число!", parse_mode="HTML")
        return

    amount = int(message.text)
    if amount <= 0:
        await message.answer("⚠️ Количество должно быть больше нуля!")
        return

    available_tokens = get_tokens_count()
    if available_tokens < amount:
        await message.answer(f"❌ <b>Недостаточно товара в наличии!</b>\nДоступно: <b>{available_tokens} шт.</b>",
                             parse_mode="HTML")
        return

    price_per_item = 2.0
    total_price = price_per_item * amount
    user_id = message.from_user.id
    user_balance = get_user_balance(user_id)

    if user_balance < total_price:
        log_user_action(user_id, message.from_user.username, message.from_user.full_name,
                        f"Попытка купить {amount} токенов: не хватило средств")
        await message.answer(
            f"❌ <b>Недостаточно средств на балансе!</b>\n\n"
            f"🛒 Требуется: <b>{total_price:.2f} руб.</b>\n"
            f"💰 Ваш баланс: <b>{user_balance:.2f} руб.</b>\n\n"
            f"<i>Пополните баланс в разделе «👤 Профиль».</i>",
            parse_mode="HTML"
        )
        await state.clear()
        return

    tokens = get_and_remove_tokens(amount)
    if not tokens:
        await message.answer("❌ Ошибка при выдаче товара!")
        await state.clear()
        return

    update_user_balance(user_id, -total_price)
    new_bal = get_user_balance(user_id)

    log_user_action(user_id, message.from_user.username, message.from_user.full_name,
                    f"Успешно купил {amount} токенов на сумму {total_price:.2f} руб.")

    file_content = "\n".join(tokens)
    file_bytes = file_content.encode("utf-8")
    document_file = BufferedInputFile(file_bytes, filename=f"tokens_{amount}_pcs.txt")

    await message.answer_document(
        document=document_file,
        caption=(
            f"✅ <b>Успешная покупка!</b>\n\n"
            f"📦 Куплено: <b>{amount} шт.</b>\n"
            f"💵 Списано: <b>{total_price:.2f} руб.</b>\n"
            f"💰 Ваш баланс: <b>{new_bal:.2f} руб.</b>\n\n"
            f"🛠 <i>Если токены невалидны — отпишите менеджеру: @bedorasik</i>"
        ),
        parse_mode="HTML"
    )

    await state.clear()


async def main():
    init_db()

    print("Проверка подключения к LZT...")
    try:
        auth_success = await check_lzt_auth()
        if auth_success:
            print("[LZT API] Авторизация успешна!")
        else:
            print("[LZT API WARNING] Не удалось проверить токен LZT (проблема сети или токена).")
    except Exception as e:
        print(f"[LZT Auth Exception] {e}")

    print("Запуск бота...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())