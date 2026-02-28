import logging
import sqlite3
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes
)

TIMEZONE = ZoneInfo("Europe/Moscow")  # Поменяй если нужно другой часовой пояс

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# =============================================
# НАСТРОЙКИ — ЗАПОЛНИ СВОИМИ ДАННЫМИ
# =============================================
TOKEN = "8391193774:AAGeJeGNQ80evrp-W5SDjx-1szxnwLr1j-Y"
CHAT_ID = 364500978  # Твой chat_id числом

# Вопросы для рефлексии по дням недели (0=пн, 6=вс)
REFLECTION_QUESTIONS = {
    0: "На что хочу направить энергию на этой неделе?",
    1: "Что сегодня далось легко — и почему?",
    2: "Что сейчас забирает у меня энергию?",
    3: "Что я сделала для себя сегодня?",
    4: "Что хочу отпустить перед выходными?",
    5: "Как я себя чувствую в теле прямо сейчас?",
    6: "Что на этой неделе стало для меня открытием?",
}

import json as _json
import os as _os

def _load_astro():
    path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "astro.json")
    if _os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return _json.load(f)
    return {}

ASTRO_TEXTS = _load_astro()

# =============================================
DB_PATH = "bot.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS habits (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS habit_status (id INTEGER PRIMARY KEY AUTOINCREMENT, habit_id INTEGER, date TEXT, status TEXT, UNIQUE(habit_id, date))")
    c.execute("CREATE TABLE IF NOT EXISTS cycle (id INTEGER PRIMARY KEY, start_date TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS daily_log (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT UNIQUE, sleep TEXT, energy INTEGER, mood INTEGER, sport TEXT, symptoms TEXT, reflection TEXT)")
    conn.commit()
    conn.close()

def get_cycle_day():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT start_date FROM cycle WHERE id=1")
    row = c.fetchone()
    conn.close()
    if not row:
        return None
    start = datetime.strptime(row[0], "%Y-%m-%d").date()
    return (date.today() - start).days + 1

def get_habits():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, name FROM habits")
    habits = c.fetchall()
    conn.close()
    return habits

def get_habit_statuses(habit_ids):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    today = str(date.today())
    statuses = {}
    for hid in habit_ids:
        c.execute("SELECT status FROM habit_status WHERE habit_id=? AND date=?", (hid, today))
        row = c.fetchone()
        statuses[hid] = row[0] if row else None
    conn.close()
    return statuses

def set_habit_status(habit_id, status):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    today = str(date.today())
    c.execute("INSERT OR REPLACE INTO habit_status (habit_id, date, status) VALUES (?,?,?)",
              (habit_id, today, status))
    conn.commit()
    conn.close()

CYCLE_TEXTS = {
    range(1, 7): "Эстроген и прогестерон на минимуме. Возможны усталость, спазмы, эмоциональная чувствительность, желание уйти в себя. Время для рефлексии и отдыха. Движение: йога, стретчинг, прогулки. Питание: железосодержащие продукты — красное мясо, бобовые, зелень. Не нагружай себя важными решениями и конфликтами.",
    range(7, 11): "Энергия возвращается, настроение улучшается, появляется ясность мышления. Хорошее время для новых начинаний, планирования, обучения. Движение: постепенно увеличивай нагрузку.",
    range(11, 15): "Максимальная энергия, общительность, уверенность. Лучшее время для важных переговоров, презентаций, новых знакомств. Движение: интенсивные тренировки хорошо переносятся. Питание: лёгкая еда, больше овощей.",
    range(15, 20): "Энергия чуть снижается, появляется тяга к уюту и стабильности. Хорошее время для детальной работы и завершения начатого. Питание: сложные углеводы, орехи.",
    range(20, 27): "Оба гормона снижаются. Возможны перепады настроения, раздражительность, тяга к сладкому, отёчность. Не принимай эмоциональные решения за чистую монету. Движение: умеренное, слушай тело. Питание: магний — шоколад, орехи, бананы, меньше соли и кофе.",
}

def get_cycle_text(cycle_day):
    if not cycle_day:
        return ""
    for r, text in CYCLE_TEXTS.items():
        if cycle_day in r:
            return f"\n💡 {text}"
    return ""

def get_astro_text():
    today_key = date.today().strftime("%d.%m")
    return ASTRO_TEXTS.get(today_key, "Астро-текст на сегодня не добавлен. Используй /setastro")

def build_habits_keyboard(habits, statuses):
    keyboard = []
    for hid, name in habits:
        status = statuses.get(hid)
        done_btn = InlineKeyboardButton(
            "✅" if status == "done" else "☑️ Выполнено",
            callback_data=f"habit_done_{hid}"
        )
        skip_btn = InlineKeyboardButton(
            "❌" if status == "skip" else "✖️ Пропустить",
            callback_data=f"habit_skip_{hid}"
        )
        keyboard.append([InlineKeyboardButton(f"• {name}", callback_data="noop")])
        keyboard.append([done_btn, skip_btn])
    return InlineKeyboardMarkup(keyboard)

# =============================================
# КОМАНДЫ
# =============================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я твой личный бот.\n\n"
        "Команды:\n"
        "/addhabit — добавить привычку\n"
        "/habits — список привычек\n"
        "/deletehabit — удалить привычку\n"
        "/setcycle ГГГГ-ММ-ДД — установить дату начала цикла\n"
        "/setastro — добавить астро-текст на сегодня\n"
        "/preview — предпросмотр утреннего сообщения\n"
        "/report — отчёт за неделю"
    )

async def add_habit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Напиши название: /addhabit Медитация")
        return
    name = " ".join(context.args)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO habits (name) VALUES (?)", (name,))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Привычка добавлена: {name}")

async def list_habits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    habits = get_habits()
    if not habits:
        await update.message.reply_text("Привычек пока нет. Добавь через /addhabit")
        return
    text = "Твои привычки:\n" + "\n".join([f"• {name} (id:{hid})" for hid, name in habits])
    await update.message.reply_text(text)

async def delete_habit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Укажи id: /deletehabit 1\nId смотри в /habits")
        return
    hid = int(context.args[0])
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM habits WHERE id=?", (hid,))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"Привычка удалена.")

async def set_cycle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Формат: /setcycle 2024-02-01")
        return
    date_str = context.args[0]
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        await update.message.reply_text("Неверный формат. Пример: /setcycle 2024-02-01")
        return
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO cycle (id, start_date) VALUES (1, ?)", (date_str,))
    conn.commit()
    conn.close()
    cycle_day = get_cycle_day()
    await update.message.reply_text(f"✅ Цикл установлен. Сегодня день цикла: {cycle_day}")

async def set_astro(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Напиши текст: /setastro Луна в Деве, хороший день для...")
        return
    text = " ".join(context.args)
    today_key = date.today().strftime("%d.%m")
    ASTRO_TEXTS[today_key] = text
    await update.message.reply_text(f"✅ Астро-текст на сегодня сохранён.")

async def preview(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_morning_message(context, preview_mode=True, chat_id=update.effective_chat.id)

async def report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_weekly_report(context, chat_id=update.effective_chat.id)

# =============================================
# ПЛАНОВЫЕ СООБЩЕНИЯ
# =============================================
async def send_morning_message(context: ContextTypes.DEFAULT_TYPE, preview_mode=False, chat_id=None):
    cid = chat_id or CHAT_ID
    cycle_day = get_cycle_day()
    cycle_text = f"🌸 День цикла: {cycle_day}" if cycle_day else "🌸 День цикла: не установлен (/setcycle)"
    cycle_advice = get_cycle_text(cycle_day)
    astro = get_astro_text()
    habits = get_habits()
    habits_text = "\n".join([f"• {name}" for _, name in habits]) if habits else "Привычек нет. Добавь через /addhabit"
    text = (
        f"☀️ Доброе утро!\n\n"
        f"📅 {date.today().strftime('%d.%m.%Y')}\n"
        f"{cycle_text}\n"
        f"{cycle_advice}\n\n"
        f"🔮 Астро:\n{astro}\n\n"
        f"📋 Привычки на сегодня:\n{habits_text}"
    )
    await context.bot.send_message(chat_id=cid, text=text)

async def send_habits_check(context: ContextTypes.DEFAULT_TYPE):
    habits = get_habits()
    if not habits:
        return
    statuses = get_habit_statuses([hid for hid, _ in habits])
    # Оставляем только невыполненные (кроме первой отправки в 12:00)
    pending = [(hid, name) for hid, name in habits if statuses.get(hid) is None]
    if not pending:
        return
    keyboard = build_habits_keyboard(pending, statuses)
    await context.bot.send_message(
        chat_id=CHAT_ID,
        text="📋 Отметь выполненные привычки:",
        reply_markup=keyboard
    )

async def send_evening_tracker(context: ContextTypes.DEFAULT_TYPE):
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("😴 Хорошо", callback_data="sleep_good"),
         InlineKeyboardButton("😵 Плохо", callback_data="sleep_bad"),
         InlineKeyboardButton("🌙 Прерывистый", callback_data="sleep_broken")]
    ])
    await context.bot.send_message(
        chat_id=CHAT_ID,
        text="🌙 Как спала сегодня ночью?",
        reply_markup=keyboard
    )

async def send_mood_tracker(context: ContextTypes.DEFAULT_TYPE):
    energy_keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(str(i), callback_data=f"energy_{i}") for i in range(1, 6)
    ]])
    await context.bot.send_message(
        chat_id=CHAT_ID,
        text="⚡ Энергия сегодня (1-5):",
        reply_markup=energy_keyboard
    )

async def send_reflection(context: ContextTypes.DEFAULT_TYPE):
    weekday = date.today().weekday()
    question = REFLECTION_QUESTIONS.get(weekday, "Как прошёл твой день?")
    text = (
        "🌿 День заканчивается. Время замедлиться и подготовиться ко сну.\n\n"
        f"💭 Вопрос дня:\n{question}\n\n"
        "Напиши ответ — я сохраню его в твой дневник."
    )
    await context.bot.send_message(chat_id=CHAT_ID, text=text)
    # Сохраняем что ждём рефлексию
    context.bot_data["waiting_reflection"] = True

async def send_weekly_report(context: ContextTypes.DEFAULT_TYPE, chat_id=None):
    cid = chat_id or CHAT_ID
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    habits = get_habits()
    today = date.today()
    week_ago = today - timedelta(days=7)
    lines = ["📊 Отчёт за неделю"]
    for hid, name in habits:
        c.execute("SELECT COUNT(*) FROM habit_status WHERE habit_id=? AND status='done' AND date >=?",
                  (hid, str(week_ago)))
        done_count = c.fetchone()[0]
        lines.append(f"• {name}: {done_count}/7 дней")

    # Настроение и энергия
    c.execute("SELECT AVG(energy), AVG(mood) FROM daily_log WHERE date >=?", (str(week_ago),))
    row = c.fetchone()
    if row and row[0]:
        lines.append(f"\n⚡ Средняя энергия: {row[0]:.1f}")
        lines.append(f"😊 Среднее настроение: {row[1]:.1f}")

    conn.close()
    await context.bot.send_message(chat_id=cid, text="\n".join(lines))

# =============================================
# ОБРАБОТКА КНОПОК
# =============================================
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if data == "noop":
        return

    if data.startswith("habit_done_") or data.startswith("habit_skip_"):
        parts = data.split("_")
        status = parts[1]  # done или skip
        hid = int(parts[2])
        set_habit_status(hid, status)

        # Обновляем клавиатуру
        habits = get_habits()
        statuses = get_habit_statuses([h[0] for h in habits])
        pending = [(hid2, name) for hid2, name in habits if statuses.get(hid2) is None]
        if pending:
            keyboard = build_habits_keyboard(pending, statuses)
            await query.edit_message_reply_markup(reply_markup=keyboard)
        else:
            await query.edit_message_text("✅ Все привычки отмечены!")
        return

    today = str(date.today())
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    if data.startswith("sleep_"):
        sleep_map = {"sleep_good": "хорошо", "sleep_bad": "плохо", "sleep_broken": "прерывистый"}
        sleep_val = sleep_map.get(data, "")
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("UPDATE daily_log SET sleep=? WHERE date=?", (sleep_val, today))
        conn.commit()
        await query.edit_message_text(f"Сон записан: {sleep_val}")

        # Сразу спрашиваем настроение
        mood_keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(str(i), callback_data=f"mood_{i}") for i in range(1, 6)
        ]])
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="😊 Настроение сегодня (1-5):",
            reply_markup=mood_keyboard
        )

    elif data.startswith("energy_"):
        val = int(data.split("_")[1])
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("UPDATE daily_log SET energy=? WHERE date=?", (val, today))
        conn.commit()
        await query.edit_message_text(f"Энергия записана: {val}/5")

    elif data.startswith("mood_"):
        val = int(data.split("_")[1])
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("UPDATE daily_log SET mood=? WHERE date=?", (val, today))
        conn.commit()
        await query.edit_message_text(f"Настроение записано: {val}/5")

        # Спорт
        sport_keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Была активность", callback_data="sport_yes"),
            InlineKeyboardButton("❌ Нет", callback_data="sport_no")
        ]])
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="🏃 Была физическая активность?",
            reply_markup=sport_keyboard
        )

    elif data.startswith("sport_"):
        val = "да" if data == "sport_yes" else "нет"
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("UPDATE daily_log SET sport=? WHERE date=?", (val, today))
        conn.commit()
        await query.edit_message_text(f"Спорт: {val}")

        # Симптомы
        symptoms_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("😣 Спазмы", callback_data="sym_спазмы"),
             InlineKeyboardButton("🫧 Вздутие", callback_data="sym_вздутие")],
            [InlineKeyboardButton("🫀 Грудь", callback_data="sym_грудь"),
             InlineKeyboardButton("🤯 Голова", callback_data="sym_голова")],
            [InlineKeyboardButton("✨ Всё ок", callback_data="sym_ок")]
        ])
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="🩺 Физические симптомы сегодня? (можно несколько)",
            reply_markup=symptoms_keyboard
        )

    elif data.startswith("sym_"):
        sym = data.split("_")[1]
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("SELECT symptoms FROM daily_log WHERE date=?", (today,))
        row = c.fetchone()
        current = row[0] if row and row[0] else ""
        if sym == "ок":
            new_syms = "ок"
        else:
            syms = [s for s in current.split(",") if s and s != "ок"]
            if sym not in syms:
                syms.append(sym)
            new_syms = ", ".join(syms)
        c.execute("UPDATE daily_log SET symptoms=? WHERE date=?", (new_syms, today))
        conn.commit()
        await query.answer(f"Отмечено: {sym}")

    conn.close()

# =============================================
# ОБРАБОТКА ТЕКСТОВЫХ СООБЩЕНИЙ (рефлексия)
# =============================================
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.bot_data.get("waiting_reflection"):
        today = str(date.today())
        text = update.message.text
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT OR IGNORE INTO daily_log (date) VALUES (?)", (today,))
        c.execute("UPDATE daily_log SET reflection=? WHERE date=?", (text, today))
        conn.commit()
        conn.close()
        context.bot_data["waiting_reflection"] = False
        await update.message.reply_text("💾 Записала в дневник. Спокойной ночи 🌙")

# =============================================
# ЗАПУСК
# =============================================
def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    # Команды
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("addhabit", add_habit))
    app.add_handler(CommandHandler("habits", list_habits))
    app.add_handler(CommandHandler("deletehabit", delete_habit))
    app.add_handler(CommandHandler("setcycle", set_cycle))
    app.add_handler(CommandHandler("setastro", set_astro))
    app.add_handler(CommandHandler("preview", preview))
    app.add_handler(CommandHandler("report", report))

    # Кнопки и текст
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    # Расписание
    job_queue = app.job_queue

    def t(hhmm):
        return datetime.strptime(hhmm, "%H:%M").time().replace(tzinfo=TIMEZONE)

    job_queue.run_daily(send_morning_message, time=t("10:00"))
    job_queue.run_daily(send_habits_check, time=t("12:00"))
    job_queue.run_daily(send_habits_check, time=t("14:00"))
    job_queue.run_daily(send_habits_check, time=t("16:00"))
    job_queue.run_daily(send_habits_check, time=t("18:00"))
    job_queue.run_daily(send_habits_check, time=t("20:00"))
    job_queue.run_daily(send_evening_tracker, time=t("21:00"))
    job_queue.run_daily(send_reflection, time=t("21:30"))

    # Еженедельный отчёт — воскресенье 20:00
    job_queue.run_daily(send_weekly_report, time=t("20:00"), days=(6,))

    print("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()