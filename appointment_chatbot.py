import streamlit as st
import csv
import os
import requests
import resend
from datetime import datetime, timedelta
from groq import Groq
from dotenv import load_dotenv

load_dotenv()
resend.api_key = os.getenv("RESEND_API_KEY")

# ============ CUSTOMIZE PER CLIENT ============
BUSINESS_NAME = "Dr. Mehta Dental Clinic"
SERVICES      = ["Checkup", "Cleaning", "Root Canal", "Braces Consultation"]
OPEN_HOUR     = 10   # 10 AM
CLOSE_HOUR    = 18   # 6 PM
SLOT_MINUTES  = 30
CLOSED_DAYS   = [6]  # 6 = Sunday
BOOKINGS_FILE = "appointments.csv"
# ==============================================

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

def all_slots():
    slots, t = [], OPEN_HOUR * 60
    while t < CLOSE_HOUR * 60:
        slots.append(f"{t // 60:02d}:{t % 60:02d}")
        t += SLOT_MINUTES
    return slots

def booked_slots(date_str):
    return [r["Time"] for r in read_all()
            if r["Date"] == date_str and r["Status"] == "Confirmed"]

def free_slots(date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return []
    if d.weekday() in CLOSED_DAYS or d.date() < datetime.now().date():
        return []
    taken = booked_slots(date_str)
    return [s for s in all_slots() if s not in taken]

def save_booking(name, phone, service, date, time):
    exists = os.path.exists(BOOKINGS_FILE)
    with open(BOOKINGS_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not exists:
            w.writerow(["Created", "Name", "Phone", "Service", "Date", "Time", "Status"])
        w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M"),
                    name, phone, service, date, time, "Confirmed"])

def read_all():
    if not os.path.exists(BOOKINGS_FILE):
        return []
    with open(BOOKINGS_FILE, encoding="utf-8") as f:
        return list(csv.DictReader(f))

def write_all(rows):
    cols = ["Created", "Name", "Phone", "Service", "Date", "Time", "Status"]
    with open(BOOKINGS_FILE, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

def find_active(phone):
    today = datetime.now().strftime("%Y-%m-%d")
    return [r for r in read_all()
            if r["Phone"] == phone and r["Status"] == "Confirmed" and r["Date"] >= today]

def cancel_booking(phone, date, time):
    rows = read_all()
    done = False
    for r in rows:
        if r["Phone"] == phone and r["Date"] == date and r["Time"] == time and r["Status"] == "Confirmed":
            r["Status"] = "Cancelled"
            done = True
    if done:
        write_all(rows)
    return done

def notify_owner(name, phone, service, date, time):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    text = (f"📅 New Appointment!\n👤 {name}\n📞 {phone}\n🩺 {service}\n🗓 {date} at {time}")
    for attempt in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              data={"chat_id": chat_id, "text": text}, timeout=15)
            print("TELEGRAM:", attempt + 1, r.status_code)
            if r.ok:
                return True
        except Exception as e:
            print(f"Telegram error (try {attempt + 1}): {e}")
    return False

def email_owner(name, phone, service, date, time):
    try:
        resend.Emails.send({
            "from": "onboarding@resend.dev",
            "to": os.getenv("OWNER_EMAIL"),
            "subject": f"📅 New Appointment: {service} | {date} {time}",
            "html": f"""
            <div style="font-family:Arial,sans-serif;max-width:500px;margin:auto;border:1px solid #ddd;border-radius:10px;overflow:hidden;">
              <div style="background:linear-gradient(135deg,#0f766e,#14b8a6);padding:20px;text-align:center;">
                <h2 style="color:white;margin:0;">📅 New Appointment Booked!</h2>
                <p style="color:#ccfbf1;margin:5px 0;">{BUSINESS_NAME}</p>
              </div>
              <div style="padding:20px;background:#f9fafb;">
                <table style="width:100%;border-collapse:collapse;">
                  <tr style="border-bottom:1px solid #e5e7eb;">
                    <td style="padding:12px;color:#6b7280;width:40%;">👤 Patient</td>
                    <td style="padding:12px;font-weight:bold;">{name}</td></tr>
                  <tr style="border-bottom:1px solid #e5e7eb;">
                    <td style="padding:12px;color:#6b7280;">📞 Phone</td>
                    <td style="padding:12px;font-weight:bold;">
                      <a href="tel:{phone}" style="color:#0f766e;text-decoration:none;">{phone}</a></td></tr>
                  <tr style="border-bottom:1px solid #e5e7eb;">
                    <td style="padding:12px;color:#6b7280;">🩺 Service</td>
                    <td style="padding:12px;font-weight:bold;">{service}</td></tr>
                  <tr style="border-bottom:1px solid #e5e7eb;">
                    <td style="padding:12px;color:#6b7280;">🗓 Date</td>
                    <td style="padding:12px;font-weight:bold;">{date}</td></tr>
                  <tr>
                    <td style="padding:12px;color:#6b7280;">⏰ Time</td>
                    <td style="padding:12px;font-weight:bold;">{time}</td></tr>
                </table>
              </div>
              <div style="background:#ccfbf1;padding:14px;text-align:center;">
                <p style="color:#115e59;margin:0;font-weight:bold;">✅ Status: Confirmed</p>
              </div>
            </div>
            """
        })
    except Exception as e:
        print(f"Email error: {e}")

def parse_booking(text):
    try:
        data = {}
        info = text.replace("BOOKING_REQUEST:", "").strip()
        for part in info.split(","):
            k, v = part.strip().split("=", 1)
            data[k.strip()] = v.strip()
        return data
    except Exception:
        return None

def get_system_prompt():
    today = datetime.now()
    return f"""You are a friendly appointment assistant for {BUSINESS_NAME}.
Today is {today.strftime('%Y-%m-%d')} ({today.strftime('%A')}).
Services: {', '.join(SERVICES)}.
Open Mon-Sat, {OPEN_HOUR}:00 to {CLOSE_HOUR}:00. Closed Sunday.

Collect in this order: service, preferred date, preferred time, name, phone (10 digits).
Convert dates like "kal" or "Monday" into YYYY-MM-DD and times into 24-hour HH:MM
(slots are every {SLOT_MINUTES} minutes, e.g. 10:00, 10:30).
Reply in Hinglish, short and friendly.

When you have all 5 details, output exactly:
BOOKING_REQUEST: name=<name>, phone=<phone>, service=<service>, date=<YYYY-MM-DD>, time=<HH:MM>

If the customer wants to CANCEL: ask their phone number, then output exactly:
CANCEL_REQUEST: phone=<phone>

If the customer wants to RESCHEDULE: ask their phone number, the new date and new time, then output exactly:
RESCHEDULE_REQUEST: phone=<phone>, date=<YYYY-MM-DD>, time=<HH:MM>

Never invent cancellations. The system confirms them.
If the system tells you a slot is unavailable, offer the free slots it lists.
Never invent availability yourself.
Never repeat the welcome greeting. The customer has already seen it. Only ask for the next missing detail.
"""

def clean_history(msgs):
    out = []
    for i, m in enumerate(msgs):
        if i == 0 and m["role"] == "assistant":
            continue  # welcome message model ko mat bhejo
        if any(k in m["content"] for k in ("BOOKING_REQUEST:", "CANCEL_REQUEST:", "RESCHEDULE_REQUEST:")):
            continue
        if out and out[-1]["role"] == m["role"] and out[-1]["content"] == m["content"]:
            continue
        out.append(m)
    return out

def get_ai_response(messages):
    r = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[{"role": "system", "content": get_system_prompt()}] + clean_history(messages),
        temperature=0.2,
    )
    return r.choices[0].message.content

st.set_page_config(page_title=BUSINESS_NAME, page_icon="🦷")
st.title(f"🦷 {BUSINESS_NAME}")
st.caption("Appointment book karein, hum confirm karenge!")

if "messages" not in st.session_state:
    st.session_state.messages = [{
        "role": "assistant",
        "content": f"Namaste! 🙏 {BUSINESS_NAME} mein swagat hai.\n\n"
                   f"Kaunsi service chahiye?\n" +
                   "\n".join(f"• {s}" for s in SERVICES)}]
    st.session_state.booked = False

for m in st.session_state.messages:
    if any(k in m["content"] for k in ("BOOKING_REQUEST:", "CANCEL_REQUEST:", "RESCHEDULE_REQUEST:")):
        continue
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if st.session_state.booked:
    st.success("✅ Appointment confirmed! Clinic aapko yaad dilayegi.")
else:
    user_input = st.chat_input("Apna message likhein...")
    if user_input:
        st.session_state.messages.append({"role": "user", "content": user_input})
        response = get_ai_response(st.session_state.messages)

        if "CANCEL_REQUEST:" in response:
            p = parse_booking(response.replace("CANCEL_REQUEST:", ""))
            active = find_active(p.get("phone", "")) if p else []
            if not active:
                reply = "Is number pe koi upcoming booking nahi mili. Number dobara check karein."
            else:
                r = active[0]
                cancel_booking(r["Phone"], r["Date"], r["Time"])
                notify_text = f"❌ Cancelled: {r['Name']}, {r['Service']}, {r['Date']} {r['Time']}"
                try:
                    requests.post(f"https://api.telegram.org/bot{os.getenv('TELEGRAM_BOT_TOKEN')}/sendMessage",
                                  data={"chat_id": os.getenv("TELEGRAM_CHAT_ID"), "text": notify_text}, timeout=15)
                except Exception as e:
                    print("Telegram error:", e)
                reply = f"✅ Aapki {r['Date']} {r['Time']} wali booking cancel ho gayi."
            st.session_state.messages.append({"role": "assistant", "content": reply})
            st.rerun()

        elif "RESCHEDULE_REQUEST:" in response:
            p = parse_booking(response.replace("RESCHEDULE_REQUEST:", ""))
            active = find_active(p.get("phone", "")) if p else []
            if not active:
                reply = "Is number pe koi upcoming booking nahi mili."
            elif p.get("time") not in free_slots(p.get("date", "")):
                opts = ", ".join(free_slots(p.get("date", ""))[:6]) or "koi slot nahi"
                reply = f"Wo slot available nahi hai. Free slots: {opts}"
            else:
                r = active[0]
                rows = read_all()
                for x in rows:
                    if x["Phone"] == r["Phone"] and x["Date"] == r["Date"] and x["Time"] == r["Time"] and x["Status"] == "Confirmed":
                        x["Date"], x["Time"] = p["date"], p["time"]
                write_all(rows)
                notify_text = f"🔁 Rescheduled: {r['Name']} → {p['date']} {p['time']}"
                try:
                    requests.post(f"https://api.telegram.org/bot{os.getenv('TELEGRAM_BOT_TOKEN')}/sendMessage",
                                  data={"chat_id": os.getenv("TELEGRAM_CHAT_ID"), "text": notify_text}, timeout=15)
                except Exception as e:
                    print("Telegram error:", e)
                reply = f"✅ Booking {p['date']} {p['time']} pe shift ho gayi."
            st.session_state.messages.append({"role": "assistant", "content": reply})
            st.rerun()
        
        if "BOOKING_REQUEST:" in response:
            b = parse_booking(response)
            if b and b.get("date") and b.get("time"):
                free = free_slots(b["date"])
                if b["time"] in free:
                    save_booking(b.get("name",""), b.get("phone",""),
                                 b.get("service",""), b["date"], b["time"])
                    notify_owner(b.get("name",""), b.get("phone",""),
                                 b.get("service",""), b["date"], b["time"])
                    email_owner(b.get("name",""), b.get("phone",""),
                                 b.get("service",""), b["date"], b["time"])
                    st.session_state.booked = True
                    st.session_state.messages.append({"role": "assistant",
                        "content": f"🎉 Confirmed! {b['date']} ko {b['time']} baje. Dhanyavaad {b.get('name','')}!"})
                else:
                    options = ", ".join(free[:6]) if free else "koi slot nahi (band din ya purani date)"
                    note = {"role": "system",
                            "content": f"Slot {b['time']} on {b['date']} is NOT available. Free slots: {options}. Tell the customer and ask them to choose another time. Do NOT output BOOKING_REQUEST."}
                    response = get_ai_response(st.session_state.messages + [note])
                    st.session_state.messages.append({"role": "assistant", "content": response})
            else:
                st.session_state.messages.append({"role": "assistant",
                    "content": "Date ya time samajh nahi aaya, dobara batayein?"})
        else:
            st.session_state.messages.append({"role": "assistant", "content": response})
        st.rerun()