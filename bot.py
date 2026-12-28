# bot.py
import asyncio
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

import storage
from config import (
    BOT_TOKEN,
    CHANNEL_URL,
    COINS_PER_SEND,
    DEFAULT_DESIRED,
    OWNER_ID,
)
from follower import run_follow_job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

ASK_UID, ASK_COUPON, ADMIN_ADD_COINS, ADMIN_NEW_COUPON, ADMIN_MSG_USER = range(5)

# ---------- Keyboards with emojis ----------
MAIN_KB = ReplyKeyboardMarkup(
    [
        ["🚀 SEND FOLLOWER"],
        ["🎁 REFER", "🪙 MY COINS"],
        ["📢 OFFICIALS CHANNEL"],
        ["🎟️ REDEEM COUPON", "🏆 LEADERBOARD"],
    ],
    resize_keyboard=True,
)
BACK_KB = ReplyKeyboardMarkup([["🔙 BACK"]], resize_keyboard=True)
ADMIN_KB = ReplyKeyboardMarkup(
    [
        ["👥 ALL USERS"],
        ["🎟️ NEW COUPON", "📢 BROADCAST"],
        ["🔙 BACK"],
    ],
    resize_keyboard=True,
)


# ==================== HEALTH SERVER (Render Free Web Service) ====================
class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, format, *args):
        pass


def start_health_server():
    port = int(os.environ.get("PORT", "10000"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    log.info(f"Health server started on port {port}")


# ==================== START ====================
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    payload = ctx.args[0] if ctx.args else None
    referrer = None
    if payload and payload.startswith("ref_"):
        try:
            referrer = int(payload[4:])
        except ValueError:
            pass
    storage.ensure_user(u.id, u.username, u.first_name, referred_by=referrer)

    text = (
        "╭━━━ ✦ 💎 ✦ ━━━╮\n"
        "𝗪𝗘𝗟𝗖𝗢𝗠𝗘\n"
        "╰━━━ ✦ 💎 ✦ ━━━╯\n\n"
        f"👤 𝗛𝗘𝗟𝗟𝗢, {u.first_name} ✨\n\n"
        "⚡ 𝗦𝟵𝗫 𝗖𝗥𝗔𝗙𝗧𝗟𝗔𝗡\n"
        "🚀 𝗙𝗢𝗟𝗟𝗢𝗪𝗘𝗥 𝗕𝗢𝗧\n\n"
        "💫 𝗨𝗡𝗟𝗜𝗠𝗜𝗧𝗘𝗗 𝗙𝗢𝗟𝗟𝗢𝗪𝗘𝗥\n"
        "🎁 𝗙𝗢𝗥 𝗙𝗥𝗘𝗘 ♡\n"
        "━━━━━━━━━━━━━━\n"
        "👑 👑 𝐎𝐖𝐍𝐄𝗥\n"
        "↳ @SABBIR_XYZ10"
    )
    await update.message.reply_text(text, reply_markup=MAIN_KB)


# ==================== SEND FOLLOWER ====================
async def ask_uid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        "╭━━━ ✦ 🎮 ✦ ━━━╮\n"
        "𝗙𝗙 𝗨𝗜𝗗 𝗥𝗘𝗤𝗨𝗘𝗦𝗧\n"
        "╰━━━ ✦ 🎮 ✦ ━━━╯\n\n"
        "🔥 𝗦𝗘𝗡𝗗 𝗬𝗢𝗨𝗥 𝗙𝗥𝗘𝗘 𝗙𝗜𝗥𝗘 𝗨𝗜𝗗\n"
        "💠 𝗘𝗫𝗔𝗠𝗣𝗟𝗘 ➜ 123455677\n"
        "⚡ 𝗣𝗟𝗘𝗔𝗦𝗘 𝗘𝗡𝗧𝗘𝗥 𝗔 𝗩𝗔𝗟𝗜𝗗 𝗨𝗜𝗗!\n"
        "━━━━━━━━━━━━━━\n"
        "👑 👑 𝐎𝐖𝐍𝐄𝗥\n"
        "↳ @SABBIR_XYZ10"
    )
    await update.message.reply_text(text, reply_markup=BACK_KB)
    return ASK_UID


async def got_uid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    if text == "🔙 BACK":
        await update.message.reply_text("মেইন মেনু", reply_markup=MAIN_KB)
        return ConversationHandler.END
    if not text.isdigit() or len(text) < 5:
        await update.message.reply_text("❌ ভ্যালিড UID দাও (শুধু সংখ্যা)।", reply_markup=BACK_KB)
        return ASK_UID

    user_id = update.effective_user.id
    if not storage.spend_coins(user_id, COINS_PER_SEND):
        await update.message.reply_text(
            f"❌ তোমার কাছে {COINS_PER_SEND} কয়েন নেই।\n🎁 REFER করে কয়েন আর্ন করো।",
            reply_markup=BACK_KB,
        )
        return ASK_UID

    status_msg = await update.message.reply_text("⏳ শুরু হচ্ছে...")
    asyncio.create_task(run_job_and_report(update, status_msg, int(text)))
    return ConversationHandler.END


async def run_job_and_report(update, status_msg, target_uid):
    async def status_cb(txt):
        try:
            await status_msg.edit_text(txt)
        except Exception:
            pass

    try:
        res = await run_follow_job(target_uid, desired=DEFAULT_DESIRED, status_cb=status_cb)
        success = res["success"]
        failed = res["failed"]
        total = res["total"]
    except Exception as e:
        await status_msg.edit_text(f"❌ এরর: {e}")
        return

    result_text = (
        "╭━━━ ✦ ✅ ✦ ━━━╮\n"
        "𝗙𝗢𝗟𝗟𝗢𝗪𝗘𝗥 𝗥𝗘𝗦𝗨𝗟𝗧\n"
        "╰━━━ ✦ ✅ ✦ ━━━╯\n\n"
        f"🎯 𝗧𝗔𝗥𝗚𝗘𝗧 𝗨𝗜𝗗 ➜ {target_uid}\n"
        f"📦 𝗧𝗢𝗧𝗔𝗟 𝗧𝗥𝗜𝗘𝗗 ➜ {total}\n"
        f"✅ 𝗦𝗨𝗖𝗖𝗘𝗦𝗦 ➜ {success}\n"
        f"❌ 𝗙𝗔𝗜𝗟𝗘𝗗 ➜ {failed}\n"
        "━━━━━━━━━━━━━━\n"
        "👑 👑 𝐎𝐖𝐍𝐄𝗥\n"
        "↳ @SABBIR_XYZ10"
    )
    try:
        await status_msg.edit_text(result_text)
    except Exception:
        pass
    await update.effective_chat.send_message("মেইন মেনু", reply_markup=MAIN_KB)


# ==================== REFER / COINS / CHANNEL / COUPON / LEADERBOARD ====================
async def show_refer(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    me = await ctx.bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{update.effective_user.id}"
    text = (
        "╭━━━ ✦ 💎 ✦ ━━━╮\n𝗥𝗘𝗙𝗘𝗥 & 𝗘𝗔𝗥𝗡\n╰━━━ ✦ 💎 ✦ ━━━╯\n"
        "━━━━━━━━━━━━━━\n"
        f"🔗 {link}\n"
        "━━━━━━━━━━━━━━\n"
        "👥 𝗥𝗘𝗙𝗘𝗥 𝗙𝗥𝗜𝗘𝗡𝗗𝗦 & 𝗘𝗔𝗥𝗡 𝗖𝗢𝗜𝗡𝗦!\n"
        "🪙 𝗘𝗔𝗥𝗡 𝟭 𝗖𝗢𝗜𝗡 𝗣𝗘𝗥 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟\n"
        "🎁 𝟭𝟬𝟬 𝗙𝗢𝗟𝗟𝗢𝗪𝗘𝗥𝗦 𝗥𝗘𝗪𝗔𝗥𝗗\n"
        f"💰 𝗡𝗘𝗘𝗗 {COINS_PER_SEND} 𝗖𝗢𝗜𝗡𝗦 𝗧𝗢 𝗖𝗟𝗔𝗜𝗠!\n\n"
        "⚡ 𝗜𝗡𝗩𝗜𝗧𝗘 𝗠𝗢𝗥𝗘 • 𝗘𝗔𝗥𝗡 𝗠𝗢𝗥𝗘\n"
        "━━━━━━━━━━━━━━\n"
        "👑 👑 𝐎𝐖𝐍𝐄𝗥\n"
        "↳ @SABBIR_XYZ10"
    )
    await update.message.reply_text(text, reply_markup=MAIN_KB, disable_web_page_preview=True)


async def show_coins(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    c = storage.get_coins(update.effective_user.id)
    text = (
        "╭━━━ ✦ 🪙 ✦ ━━━╮\n"
        "𝗠𝗬 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 𝗖𝗢𝗜𝗡𝗦\n"
        "╰━━━ ✦ 🪙 ✦ ━━━╯\n\n"
        "👤 𝗬𝗢𝗨𝗥 𝗥𝗘𝗙𝗘𝗥𝗥𝗔𝗟 𝗦𝗧𝗔𝗧𝗦\n\n"
        f"💰 𝗧𝗢𝗧𝗔𝗟 𝗖𝗢𝗜𝗡𝗦 ➜ {c} 🪙\n"
        "🎁 𝗘𝗔𝗥𝗡 𝗠𝗢𝗥𝗘 𝗖𝗢𝗜𝗡𝗦 𝗕𝗬 𝗜𝗡𝗩𝗜𝗧𝗜𝗡𝗚 𝗙𝗥𝗜𝗘𝗡𝗗𝗦!\n\n"
        "⚡ 𝗥𝗘𝗙𝗘𝗥 • 𝗘𝗔𝗥𝗡 • 𝗚𝗥𝗢𝗪\n"
        "━━━━━━━━━━━━━━\n"
        "👑 👑 𝐎𝐖𝐍𝐄𝗥\n"
        "↳ @SABBIR_XYZ10"
    )
    await update.message.reply_text(text, reply_markup=MAIN_KB)


async def show_channel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 JOIN CHANNEL", url=CHANNEL_URL)]])
    await update.message.reply_text("📢 অফিসিয়াল চ্যানেলে জয়েন করো:", reply_markup=kb)


async def ask_coupon(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🎟 কুপন কোড পাঠাও:", reply_markup=BACK_KB)
    return ASK_COUPON


async def got_coupon(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    code = (update.message.text or "").strip().upper()
    if code == "🔙 BACK":
        await update.message.reply_text("মেইন মেনু", reply_markup=MAIN_KB)
        return ConversationHandler.END
    ok, info = storage.redeem_coupon(code, update.effective_user.id)
    if ok:
        await update.message.reply_text(f"✅ কুপন সফল! +{info} 🪙 যোগ হয়েছে।", reply_markup=MAIN_KB)
    else:
        await update.message.reply_text(f"❌ {info}", reply_markup=MAIN_KB)
    return ConversationHandler.END


async def show_leaderboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = storage.get_top_users(5)
    lines = ["╭━━━ ✦ 🏆 ✦ ━━━╮", "𝗟𝗘𝗔𝗗𝗘𝗥𝗕𝗢𝗔𝗥𝗗", "╰━━━ ✦ 🏆 ✦ ━━━╯", ""]
    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
    for i, r in enumerate(rows):
        name = r.get("first_name") or r.get("username") or f"user{r['user_id']}"
        lines.append(f"{medals[i]} {name} — {r.get('coins', 0)} 🪙")
    lines += ["", "━━━━━━━━━━━━━━", "👑 👑 𝐎𝐖𝐍𝐄𝗥", "↳ @SABBIR_XYZ10"]
    await update.message.reply_text("\n".join(lines), reply_markup=MAIN_KB)


# ==================== ADMIN ====================
async def cmd_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text("🛠 ADMIN PANEL", reply_markup=ADMIN_KB)


async def admin_all_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    users = storage.get_all_users()
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"{u.get('first_name') or u['user_id']} — {u.get('coins', 0)}🪙",
            callback_data=f"user_{u['user_id']}",
        )] for u in users[:40]
    ])
    await update.message.reply_text(f"মোট ইউজার: {len(users)}\nনিচ থেকে বাছাই করো:", reply_markup=kb)


async def cb_user(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != OWNER_ID:
        return
    await q.answer()
    uid = int(q.data.split("_")[1])
    coins = storage.get_coins(uid)
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("➕ ADD", callback_data=f"add_{uid}"),
        InlineKeyboardButton("➖ REMOVE", callback_data=f"rem_{uid}"),
    ], [
        InlineKeyboardButton("💬 MSG", callback_data=f"msg_{uid}"),
    ]])
    await q.edit_message_text(f"👤 User ID: {uid}\n💰 Coins: {coins}", reply_markup=kb)


async def cb_add_remove(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != OWNER_ID:
        return
    await q.answer()
    parts = q.data.split("_")
    kind, uid = parts[0], int(parts[1])
    ctx.user_data["admin_target"] = uid
    ctx.user_data["admin_action"] = kind
    ctx.user_data["expect_amount"] = True
    await q.edit_message_text(f"Amount পাঠাও ({'যোগ' if kind == 'add' else 'বিয়োগ'} হবে {uid}-এ):")
    return ADMIN_ADD_COINS


async def got_amount(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.user_data.get("expect_amount"):
        return ConversationHandler.END
    try:
        amount = int(update.message.text.strip())
    except ValueError:
        await update.message.reply_text("সংখ্যা দাও")
        return ADMIN_ADD_COINS
    uid = ctx.user_data["admin_target"]
    act = ctx.user_data["admin_action"]
    storage.add_coins(uid, amount if act == "add" else -amount)
    ctx.user_data["expect_amount"] = False
    await update.message.reply_text(
        f"✅ Done. {uid} → {storage.get_coins(uid)} 🪙", reply_markup=ADMIN_KB
    )
    return ConversationHandler.END


async def admin_new_coupon(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text("কুপন ফরম্যাটে পাঠাও: CODE AMOUNT\nযেমন: S9XNEW 100")
    return ADMIN_NEW_COUPON


async def got_new_coupon(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return ConversationHandler.END
    parts = update.message.text.strip().split()
    if len(parts) != 2 or not parts[1].isdigit():
        await update.message.reply_text("ভুল ফরম্যাট")
        return ADMIN_NEW_COUPON
    code, amount = parts[0].upper(), int(parts[1])
    if storage.create_coupon(code, amount, update.effective_user.id):
        await update.message.reply_text(f"✅ কুপন তৈরি: {code} = {amount}🪙", reply_markup=ADMIN_KB)
    else:
        await update.message.reply_text("❌ কুপন আগেই আছে।")
    return ConversationHandler.END


async def admin_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    users = storage.get_all_users()
    for u in users:
        try:
            await ctx.bot.send_message(u["user_id"], "📢 নোটিশ: আপডেট আসছে!")
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await update.message.reply_text("✅ ব্রডকাস্ট শেষ", reply_markup=ADMIN_KB)


async def msg_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    t = update.message.text
    if "SEND FOLLOWER" in t:
        return await ask_uid(update, ctx)
    if "REFER" in t:
        return await show_refer(update, ctx)
    if "MY COINS" in t:
        return await show_coins(update, ctx)
    if "OFFICIALS CHANNEL" in t:
        return await show_channel(update, ctx)
    if "REDEEM COUPON" in t:
        return await ask_coupon(update, ctx)
    if "LEADERBOARD" in t:
        return await show_leaderboard(update, ctx)
    if "ALL USERS" in t:
        return await admin_all_users(update, ctx)
    if "NEW COUPON" in t:
        return await admin_new_coupon(update, ctx)
    if "BROADCAST" in t:
        return await admin_broadcast(update, ctx)
    if "BACK" in t:
        return await update.message.reply_text("মেইন মেনু", reply_markup=MAIN_KB)


# ==================== MAIN ====================
def main():
    # Python 3.12+ / 3.14-এ event loop নিজে থেকে তৈরি হয় না —
    # তাই ম্যানুয়ালি সেট করে দিতে হয়, নইলে PTB ক্র্যাশ করে।
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("loop closed")
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    storage.init_db()
    start_health_server()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("SEND FOLLOWER"), ask_uid)],
        states={ASK_UID: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_uid)]},
        fallbacks=[],
    ))
    app.add_handler(ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("REDEEM COUPON"), ask_coupon)],
        states={ASK_COUPON: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_coupon)]},
        fallbacks=[],
    ))
    app.add_handler(ConversationHandler(
        entry_points=[CallbackQueryHandler(cb_add_remove, pattern="^(add|rem)_")],
        states={ADMIN_ADD_COINS: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_amount)]},
        fallbacks=[],
    ))
    app.add_handler(ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("NEW COUPON"), admin_new_coupon)],
        states={ADMIN_NEW_COUPON: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_new_coupon)]},
        fallbacks=[],
    ))

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("admin", cmd_admin))
    app.add_handler(CallbackQueryHandler(cb_user, pattern="^user_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, msg_router))

    log.info("🤖 S9X Follower Bot starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
