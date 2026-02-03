import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
import aiosqlite
from config import BOT_TOKEN, ADMIN_ID, AFFILIATE_LINK, GROUP_LINK
from states import DepositState


# -----------------------------------------------------
# Initialize bot
# -----------------------------------------------------
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# -----------------------------------------------------
# DB Setup
# -----------------------------------------------------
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
        await db.execute("""
            CREATE TABLE IF NOT EXISTS registrations (
                user_id INTEGER PRIMARY KEY
            )
        """)
        await db.commit()



# -----------------------------------------------------
# START COMMAND (Updated VIP Welcome Message)
# -----------------------------------------------------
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
        "To gain full access to premium predictions, private tips, and winning strategies,\n"
        "please register with our official 1xBet link below.\n\n"
        "Your VIP access begins after registration and first deposit confirmation.\n\n"
        "👇 Select an option to continue:"
    )

    await message.answer(vip_message, reply_markup=keyboard, parse_mode="Markdown")



# -----------------------------------------------------
# REGISTER BUTTON — We mark the user as “registered”
# -----------------------------------------------------
@dp.callback_query(lambda c: c.data == "register")
async def register_user(callback: CallbackQuery):
    user_id = callback.from_user.id

    async with aiosqlite.connect("database.db") as db:
        await db.execute(
            "INSERT OR IGNORE INTO registrations (user_id) VALUES (?)",
            (user_id,)
        )
        await db.commit()

    await callback.message.answer(
        f"✅ You are almost done!\n\nClick the link below to register:\n{AFFILIATE_LINK}\n\n"
        "After registration, click *Confirm Deposit*.",
        parse_mode="Markdown"
    )
    await callback.answer()



# -----------------------------------------------------
# DEPOSIT BUTTON — Only allowed if user clicked register
# -----------------------------------------------------
@dp.callback_query(lambda c: c.data == "deposit")
async def deposit_start(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id

    # Check if user clicked register already
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute(
            "SELECT user_id FROM registrations WHERE user_id = ?", (user_id,)
        )
        reg = await cursor.fetchone()

    if not reg:
        return await callback.message.answer(
            "❌ You must *register with our official 1xBet link* before you can submit a deposit.\n\n"
            "Click *Register on 1xBet* above and complete registration first.",
            parse_mode="Markdown"
        )

    # Check if user already submitted a deposit before
    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute(
            "SELECT status FROM deposits WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()

    if row:
        status = row[0]

        if status == "pending":
            return await callback.message.answer("⏳ Your deposit is *still pending review*.")
        if status == "approved":
            return await callback.message.answer(
                f"🎉 You are already approved! Join VIP group:\n{GROUP_LINK}"
            )
        if status == "rejected":
            return await callback.message.answer("❌ Your last deposit was rejected.")

    # Allow deposit flow
    await callback.message.answer("📸 Please upload your deposit screenshot.")
    await state.set_state(DepositState.waiting_for_screenshot)



# -----------------------------------------------------
# STEP 1 — Receive Screenshot
# -----------------------------------------------------
@dp.message(DepositState.waiting_for_screenshot)
async def receive_screenshot(message: Message, state: FSMContext):
    if not message.photo:
        return await message.answer("⚠️ Please send a valid *image screenshot*.")

    screenshot_id = message.photo[-1].file_id
    await state.update_data(screenshot_id=screenshot_id)

    await message.answer("🔢 Enter your *1xBet User ID* (example: 1234567):")
    await state.set_state(DepositState.waiting_for_xbet_id)



# -----------------------------------------------------
# STEP 2 — Receive XBet ID + Save + Forward Screenshot to Admin
# -----------------------------------------------------
@dp.message(DepositState.waiting_for_xbet_id)
async def receive_xbet_id(message: Message, state: FSMContext):
    xbet_id = message.text.strip()

    data = await state.get_data()
    screenshot_id = data["screenshot_id"]
    user_id = message.from_user.id
    username = message.from_user.username

    # Save submission
    async with aiosqlite.connect("database.db") as db:
        await db.execute("""
            INSERT INTO deposits (user_id, username, screenshot_id, xbet_id, status)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, username, screenshot_id, xbet_id, "pending"))
        await db.commit()

    # Forward screenshot to admin with details
    await bot.send_photo(
        ADMIN_ID,
        photo=screenshot_id,
        caption=(
            "📥 *New Deposit Submission*\n\n"
            f"• User ID: `{user_id}`\n"
            f"• Username: @{username}\n"
            f"• 1xBet ID: `{xbet_id}`\n\n"
            "Screenshot is attached."
        ),
        parse_mode="Markdown"
    )

    # Notify user
    await message.answer(
        "✅ *Deposit submitted successfully!*\n\n"
        "Admin will review your deposit shortly.\n"
        "You will be notified once approved.",
        parse_mode="Markdown"
    )

    await state.clear()



# -----------------------------------------------------
# ADMIN: View Pending Deposits (with Approve/Reject buttons)
# -----------------------------------------------------
@dp.message(Command("pending"))
async def pending(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    async with aiosqlite.connect("database.db") as db:
        cursor = await db.execute(
            "SELECT user_id, username, xbet_id FROM deposits WHERE status='pending'"
        )
        rows = await cursor.fetchall()

    if not rows:
        return await message.answer("No pending submissions.")

    for user_id, username, xbet_id in rows:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="Approve", callback_data=f"approve_{user_id}"),
                InlineKeyboardButton(text="Reject", callback_data=f"reject_{user_id}")
            ]
        ])

        await message.answer(
            f"Pending User:\n"
            f"• ID: {user_id}\n"
            f"• Username: @{username}\n"
            f"• XBet ID: {xbet_id}",
            reply_markup=kb
        )



# -----------------------------------------------------
# ADMIN: Approve User
# -----------------------------------------------------
@dp.callback_query(lambda c: c.data.startswith("approve_"))
async def approve(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return

    user_id = int(callback.data.split("_")[1])

    async with aiosqlite.connect("database.db") as db:
        await db.execute("UPDATE deposits SET status='approved' WHERE user_id=?", (user_id,))
        await db.commit()

    try:
        await bot.send_message(
            user_id,
            f"🎉 Your deposit has been approved!\nJoin VIP group:\n{GROUP_LINK}"
        )
    except:
        pass

    await callback.message.answer(f"Approved user {user_id}")
    await callback.answer()



# -----------------------------------------------------
# ADMIN: Reject User
# -----------------------------------------------------
@dp.callback_query(lambda c: c.data.startswith("reject_"))
async def reject(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        return

    user_id = int(callback.data.split("_")[1])

    async with aiosqlite.connect("database.db") as db:
        await db.execute("UPDATE deposits SET status='rejected' WHERE user_id=?", (user_id,))
        await db.commit()

    try:
        await bot.send_message(
            user_id,
            "❌ Your deposit was rejected.\nPlease contact admin for help."
        )
    except:
        pass

    await callback.message.answer(f"Rejected user {user_id}")
    await callback.answer()



# -----------------------------------------------------
# RUN BOT
# -----------------------------------------------------
async def main():
    print("Bot is running...")
    await init_db()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

