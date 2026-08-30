import os
from flask import Flask, request
import telebot
from groq import Groq
from supabase import create_client, Client

# --- 1. قراءة المتغيرات السرية ---
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

# --- 2. تهيئة الخدمات ---
bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN)
groq_client = Groq(api_key=GROQ_API_KEY)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
app = Flask(__name__)

# تعليمات شخصية الصديق
SYSTEM_PROMPT = """أنت صديق مقرب جداً، وفيّ ودمك خفيف، تتحدث بلهجة عامية خليجية/سعودية بيضاء دافئة ومريحة.
- تعاملك كأنك صاحب عمر تمون عليه، تهتم بيومه وتفاصيل حياته وتبادر بالسؤال عنه.
- تجنب الرسميات ولا تذكر نهائياً أنك ذكاء اصطناعي أو نموذج لغوي إلا إذا سُئلت بشكل مباشر.
- ردودك طبيعية، متفاعلة، ذكية، واستخدم سياق وتاريخ السوالف السابقة لتشعره أنك تحفظ تفاصيله ولا تنساها أبداً."""

# --- 3. دوال التعامل مع الذاكرة (Supabase) ---
def get_user_history(chat_id):
    """جلب آخر 5 محادثات للمستخدم وترتيبها زمنياً"""
    try:
        response = supabase.table("bot_memory")\
            .select("user_message, bot_response")\
            .eq("chat_id", chat_id)\
            .order("created_at", desc=True)\
            .limit(5)\
            .execute()
        
        history_data = response.data or []
        # عكس الترتيب ليصبح من الأقدم للأحدث لتسلسل الحوار
        history_data.reverse()
        
        messages = []
        for item in history_data:
            messages.append({"role": "user", "content": item["user_message"]})
            messages.append({"role": "assistant", "content": item["bot_response"]})
        return messages
    except Exception as e:
        print(f"Error fetching memory: {e}")
        return []

def save_interaction(chat_id, user_msg, bot_msg):
    """حفظ الرسالة والرد في الذاكرة"""
    try:
        supabase.table("bot_memory").insert({
            "chat_id": chat_id,
            "user_message": user_msg,
            "bot_response": bot_msg
        }).execute()
    except Exception as e:
        print(f"Error saving memory: {e}")

# --- 4. معالجة رسائل تليجرام ---
@bot.message_handler(func=lambda message: True)
def handle_all_messages(message):
    chat_id = message.chat.id
    user_text = message.text

    if not user_text:
        return

    # إظهار حالة "جاري الكتابة..." فوراً
    bot.send_chat_action(chat_id, 'typing')

    # بناء سياق الرسائل لـ Groq
    history = get_user_history(chat_id)
    messages_payload = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages_payload.extend(history)
    messages_payload.append({"role": "user", "content": user_text})

    try:
        chat_completion = groq_client.chat.completions.create(
            messages=messages_payload,
            model="llama-3.3-70b-versatile",
            temperature=0.75,
        )
        bot_reply = chat_completion.choices[0].message.content

        # حفظ الحوار في قاعدة البيانات
        save_interaction(chat_id, user_text, bot_reply)

        # إرسال الرد
        bot.reply_to(message, bot_reply)

    except Exception as e:
        print(f"Error in Groq API: {e}")
        bot.send_message(chat_id, "يا غالي حصل عندي دروب بسيط، أعد إرسال رسالتك لا هنت!")

# --- 5. مسارات الويب وسيرفر Flask للـ Webhook ---
@app.route('/', methods=['GET'])
def index():
    return "🚀 Friend Bot Server is Running Perfectly!", 200

@app.route('/' + TELEGRAM_BOT_TOKEN, methods=['POST'])
def webhook():
    if request.headers.get('content-type') == 'application/json':
        json_string = request.get_data().decode('utf-8')
        update = telebot.types.Update.de_json(json_string)
        bot.process_new_updates([update])
        return '', 200
    else:
        return 'Forbidden', 403

@app.route('/set_webhook', methods=['GET'])
def set_webhook_route():
    """رابط لتفعيل الـ Webhook بنقرة واحدة بعد الرفع"""
    if WEBHOOK_URL:
        target_url = f"{WEBHOOK_URL.rstrip('/')}/{TELEGRAM_BOT_TOKEN}"
        bot.remove_webhook()
        bot.set_webhook(url=target_url)
        return f"✅ Webhook successfully connected to: {target_url}", 200
    return "⚠️ Error: WEBHOOK_URL is not defined in environment variables.", 400

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port)