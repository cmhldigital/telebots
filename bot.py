"""Telegram entry point. Run one long-polling worker per bot token."""
import asyncio
import logging
import os
import secrets

from PIL import features
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Message
from telegram.error import TelegramError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from campaign import Register, Settings, WISH_ID, clean, valid_name, valid_wish
from card import render
from copybook import COPY, SCAN, START

LOG = logging.getLogger("call_and_wish")
PRIVATE = filters.ChatType.PRIVATE


def options(state, items):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=f"{state['nonce']}:{action}")]
        for label, action in items
    ])


def move(state, step):
    state.update(step=step, nonce=secrets.token_hex(6))


class CallAndWish:
    def __init__(self, settings):
        self.settings = settings
        self.register = Register(settings.db)

    async def start(self, update, context):
        branch = context.args[0] if len(context.args) == 1 else ""
        if self.settings.demo and not branch and "demo" in self.settings.branches:
            branch = "demo"
        context.user_data.pop("wish", None)
        if branch not in self.settings.branches:
            await update.effective_message.reply_text(SCAN)
            return
        if not self.settings.is_open():
            await update.effective_message.reply_text(
                f"{COPY['en']['closed']}\n{COPY['my']['closed']}"
            )
            return
        state = {"branch": branch, "language": "en"}
        self.register.record_start(branch, self.settings.demo)
        move(state, "language")
        context.user_data["wish"] = state
        branch_name = self.settings.branches[branch]["name"]
        await update.effective_message.reply_text(
            f"{START}\n\n📍 {branch_name}",
            reply_markup=options(state, [("မြန်မာ", "my"), ("English", "en")]),
        )

    async def ask_name(self, message, state):
        move(state, "name")
        await message.reply_text(COPY[state["language"]]["name"])

    async def ask_wish(self, message, state):
        move(state, "wish")
        for key in ("starter", "text", "code"):
            state.pop(key, None)
        copy = COPY[state["language"]]
        buttons = [(label, str(index)) for index, label in enumerate(copy["idea_buttons"])]
        await message.reply_text(copy["wish"], reply_markup=options(state, buttons))

    async def receive(self, update, context):
        message = update.effective_message
        state = context.user_data.get("wish")
        if not state:
            await message.reply_text(SCAN)
            return
        copy = COPY[state["language"]]
        if not self.settings.is_open():
            context.user_data.pop("wish", None)
            await message.reply_text(copy["closed"])
            return
        if not message.text or state["step"] not in {"name", "wish"}:
            await message.reply_text(copy["text"])
            return
        value = clean(message.text)
        if state["step"] == "name":
            if not valid_name(value, self.settings.terms):
                await message.reply_text(copy["invalid_name"])
                return
            state["name"] = value
            await self.ask_wish(message, state)
            return
        starter = state.get("starter")
        text = f"{starter} {value}" if starter and value else value
        if not valid_wish(text, self.settings.terms):
            await message.reply_text(copy["invalid_wish"])
            return
        state["text"] = text
        move(state, "preview")
        await message.reply_text(copy["preview"].format(name=state["name"], wish=text),
                                 reply_markup=self.preview_buttons(state, copy))

    def preview_buttons(self, state, copy):
        return options(state, [(copy["create"], "create"), (copy["edit"], "edit"),
                               (copy["change_name"], "rename")])

    async def tap(self, update, context):
        query = update.callback_query
        if not isinstance(query.message, Message) or query.message.chat.type != "private":
            await query.answer()
            return
        nonce, _, action = query.data.partition(":")
        if nonce == "redeem":
            await query.answer()
            await self.confirm_redemption(query, context)
            return
        state = context.user_data.get("wish")
        copy = COPY[state["language"]] if state else COPY["en"]
        if not state or nonce != state["nonce"]:
            await query.answer(copy["expired"] if state else "Scan the booth QR again. / ဆိုင်ခွဲ QR ကို ထပ်ဖတ်ပါ။",
                               show_alert=True)
            return
        await query.answer()
        if not self.settings.is_open():
            context.user_data.pop("wish", None)
            await query.message.reply_text(copy["closed"])
            return
        if state["step"] == "language" and action in COPY:
            state["language"] = action
            await self.ask_name(query.message, state)
        elif state["step"] == "wish" and action in {"0", "1", "2"}:
            copy = COPY[state["language"]]
            move(state, "wish")
            state["starter"] = copy["ideas"][int(action)]
            await query.message.reply_text(
                copy["complete"].format(idea=state["starter"]),
                reply_markup=options(state, [(copy["reset"], "reset")]),
            )
        elif state["step"] == "wish" and action == "reset":
            await self.ask_wish(query.message, state)
        elif state["step"] == "preview" and action == "create":
            await self.send_card(query.message, state, update.effective_user.id)
        elif state["step"] == "preview" and action == "edit":
            await self.ask_wish(query.message, state)
        elif (state["step"], action) in {("preview", "rename"), ("done", "again")}:
            for key in ("text", "name", "starter", "code"):
                state.pop(key, None)
            await self.ask_name(query.message, state)

    async def send_card(self, message, state, user_id):
        settings = self.settings
        copy = COPY[state["language"]]
        await message.reply_text(copy["working"])
        if "code" not in state:
            state["code"] = self.register.issue(
                state["branch"], settings.demo, state["language"], settings.account_ref(user_id),
            )
        code = state["code"]
        next_state = {"branch": state["branch"], "language": state["language"]}
        move(next_state, "done")
        caption = copy["demo" if settings.demo else "delivered"].format(
            name=state["name"], branch=settings.branches[state["branch"]]["name"], code=code,
        )
        if settings.account_cap and not settings.demo:
            caption += (f"\nVoucher limit per Telegram account • {settings.account_cap}"
                        if state["language"] == "en" else
                        f"\nTelegram အကောင့်တစ်ခုအတွက် ဘောက်ချာ အများဆုံး • {settings.account_cap}")
        keyboard = options(next_state, [(copy["again"], "again")]).inline_keyboard
        if not settings.demo:
            keyboard = ((InlineKeyboardButton(copy["facebook"], url=settings.facebook),), *keyboard)
        try:
            image = await asyncio.to_thread(
                render, state["name"], state["text"], code, state["language"], settings.demo, settings.logo,
            )
            await message.reply_photo(
                photo=InputFile(image, filename=f"{code}.png"), caption=caption,
                reply_markup=InlineKeyboardMarkup(keyboard),
            )
        except (OSError, ValueError, TelegramError) as error:
            LOG.warning("Card delivery failed (%s)", type(error).__name__)
            await message.reply_text(copy["retry"], reply_markup=self.preview_buttons(state, copy))
            return
        state.clear()
        state.update(next_state)

    async def cancel(self, update, context):
        state = context.user_data.pop("wish", None)
        await update.effective_message.reply_text(COPY[state["language"] if state else "en"]["cancelled"])

    async def whoami(self, update, context):
        await update.effective_message.reply_text(f"Your Telegram account ID • {update.effective_user.id}")

    def staff_wish(self, code, staff_id):
        if not WISH_ID.fullmatch(code):
            return None
        row = self.register.find(code)
        expected_mode = "demo" if self.settings.demo else "live"
        if row and row["mode"] == expected_mode and self.settings.staff_at(staff_id, row["branch"]):
            return row
        return None

    async def lookup(self, update, context):
        message = update.effective_message
        command = message.text.split()[0].split("@", 1)[0].lower()
        code = context.args[0].upper() if len(context.args) == 1 else ""
        if not code:
            await message.reply_text(f"Use {command} CW-2026-1234ABCD")
            return
        row = self.staff_wish(code, update.effective_user.id)
        if row is None:
            await message.reply_text("Wish ID unavailable for this staff account or branch.")
            return
        branch = self.settings.branches[row["branch"]]["name"]
        if row["redeemed_at"]:
            await message.reply_text(f"{code} • {branch}\nAlready recorded at {row['redeemed_at']} UTC.")
            return
        if not self.settings.is_open(redeem=True):
            await message.reply_text(f"{code} • {branch}\nRedemption is closed.")
            return
        if command == "/check":
            await message.reply_text(f"{code} • {branch}\nAvailable. Verify the live comment before issuing a voucher.")
            return
        instruction = (
            "DEMO • Confirm to test the register. No voucher is due."
            if self.settings.demo else
            "Check the live comment on the campaign post. Match the card’s Wish ID and #CallAndWish. "
            "Confirm only when you have a voucher ready to hand over."
        )
        await message.reply_text(
            f"{code} • {branch}\n{instruction}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("Confirm redemption", callback_data=f"redeem:{code}")
            ]]),
        )

    async def confirm_redemption(self, query, context):
        code = query.data.split(":", 1)[1]
        staff_id = query.from_user.id
        row = self.staff_wish(code, staff_id)
        if row is None or not self.settings.is_open(redeem=True):
            await query.message.reply_text("Redemption unavailable for this account, branch or date.")
            return
        result = self.register.redeem(
            code, staff_id, row["branch"], self.settings.demo, self.settings.account_cap,
        )
        await query.message.reply_text(f"{code} • {result}")
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except TelegramError:
            LOG.info("Redemption keyboard could not be removed.")

    async def on_error(self, update, context):
        # Avoid logging Telegram request URLs, user input, or draft data.
        LOG.error("Telegram operation failed (%s)", type(context.error).__name__)

    async def configure(self, app):
        await app.bot.set_my_commands([
            BotCommand("start", "Open Call & Wish"),
            BotCommand("cancel", "Clear your draft"),
        ])


def build_application(token, settings, request=None):
    bot = CallAndWish(settings)
    builder = Application.builder().token(token).post_init(bot.configure).concurrent_updates(False)
    if request is not None:
        builder.request(request)
    app = builder.build()
    app.add_handler(CommandHandler("start", bot.start, filters=PRIVATE))
    app.add_handler(CommandHandler("cancel", bot.cancel, filters=PRIVATE))
    app.add_handler(CommandHandler("whoami", bot.whoami, filters=PRIVATE))
    app.add_handler(CommandHandler(["check", "redeem"], bot.lookup, filters=PRIVATE))
    app.add_handler(CallbackQueryHandler(bot.tap))
    app.add_handler(MessageHandler(PRIVATE & ~filters.COMMAND, bot.receive))
    app.add_error_handler(bot.on_error)
    return app


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    settings = Settings.load()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN before starting the worker.")
    if not features.check("raqm"):
        raise SystemExit("Pillow needs RAQM. Use the provided Dockerfile or install a RAQM-enabled build.")
    build_application(token, settings).run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
