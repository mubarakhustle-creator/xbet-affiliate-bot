import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
import aiosqlite
from config import BOT_TOKEN, ADMIN_ID, AFFILIATE_LINK, GROUP_LINK
from states import DepositState

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

async def init_db():
    async with aiosqlite.connect("database.db") as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                screenshot_id TEXT,
                xbet_id TEXT,
                status TEXT
            )
        """)
        await db.commit()

@dp.message(Command("start"))
async def start_handler(message: Message):
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Register on 1xBet", callback_data="register")],
            [InlineKeyboardButton(text="Confirm Deposit", callback_data="deposit")]
        ]
    )

    vip_message = (
        "💎 Welcome to the Exclusive VIP Club!\n\n"
        "To gain full access to *premium predictions*, *private tips*, and *winning strategies*,\n"
        "please register with our official 1xBet link below.\n\n"
        "Your VIP access begins *after registration and first deposit confirmation*.\n\n"
        "👇 Select an option to continue:"
    )

    await message.answer(vip_message, reply_markup=keyboard)


@dp.callback_query(lambda c: c.data == "register")
async def register_user(callback: CallbackQuery):
    await callback.message.answer(f"Click to register: {AFFILIATE_LINK}")
    await callback.answer()

@dp.callback_query(lambda c: c.data == "deposit")
async def deposit_start(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute("SELECT status FROM deposits WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()

    if row:
        return await callback.message.answer("You already submitted before.")

    await callback.message.answer("Send your deposit screenshot.")
    await state.set_state(DepositState.waiting_for_screenshot)
    await callback.answer()

@dp.message(DepositState.waiting_for_screenshot)
async def receive_screenshot(message: Message, state: FSMContext):
    if not message.photo:
        return await message.answer("Send a valid screenshot image.")
    await state.update_data(screenshot_id=message.photo[-1].file_id)
    await message.answer("Enter your 1xBet ID:")
    await state.set_state(DepositState.waiting_for_xbet_id)

@dp.message(DepositState.waiting_for_xbet_id)
async def receive_xbet_id(message: Message, state: FSMContext):
    data = await state.get_data()
    screenshot_id = data["screenshot_id"]
    user_id = message.from_user.id
    username = message.from_user.username
    xbet_id = message.text.strip()

    async with aiosqlite.connect("database.db") as db:
        await db.execute(
            "INSERT INTO deposits (user_id, username, screenshot_id, xbet_id, status) VALUES (?, ?, ?, ?, ?)",
            (user_id, username, screenshot_id, xbet_id, "pending")
        )
        await db.commit()

    await message.answer("Deposit submitted. Wait for admin approval.")
    await bot.send_message(ADMIN_ID, f"📥 New submission: {user_id} (@{username}), XBet ID: {xbet_id}")
    await state.clear()

@dp.message(Command("pending"))
async def pending(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute("SELECT user_id, username, xbet_id FROM deposits WHERE status='pending'")
        rows = await cursor.fetchall()

    if not rows:
        return await message.answer("No pending submissions.")

    for user_id, username, xbet_id in rows:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Approve", callback_data=f"approve_{user_id}"),
                    InlineKeyboardButton(text="Reject", callback_data=f"reject_{user_id}")
                ]
            ]
        )
        await message.answer(
            f"Pending: {user_id} (@{username}), XBet ID: {xbet_id}",
            reply_markup=kb
        )

@dp.callback_query(lambda c: c.data.startswith("approve_"))
async def approve_user(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    user_id = int(callback.data.split("_")[1])
    async with aiosqlite.connect("database.db") as db:
        await db.execute("UPDATE deposits SET status='approved' WHERE user_id=?", (user_id,))
        await db.commit()
    try:
        await bot.send_message(user_id, f"🎉 Approved! Join VIP group: {GROUP_LINK}")
    except:
        pass
    await callback.message.answer(f"Approved user {user_id}")
    await callback.answer()

@dp.callback_query(lambda c: c.data.startswith("reject_"))
async def reject_user(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return
    user_id = int(callback.data.split("_")[1])
    async with aiosqlite.connect("database.db") as db:
        await db.execute("UPDATE deposits SET status='rejected' WHERE user_id=?", (user_id,))
        await db.commit()
    try:
        await bot.send_message(user_id, "❌ Your deposit was rejected.")
    except:
        pass
    await callback.message.answer(f"Rejected user {user_id}")
    await callback.answer()

async def main():
    print("Bot is running...")
    await init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
