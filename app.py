import os, json, sqlite3
from datetime import datetime, timedelta
from flask import Flask, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__, static_folder="static", static_url_path="")
app.secret_key = os.getenv("SECRET_KEY", "caretrack-dev-secret-change-me")
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "caretrack.db")
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
KEY = os.getenv("GEMINI_API_KEY", "").strip()
client = None
if KEY and KEY != "your_key_here":
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=KEY)
    except Exception as e:
        print("Gemini init failed:", e)

def q(sql, args=(), one=False, commit=False):
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    cur = c.execute(sql, args)
    if commit:
        c.commit(); out = cur.lastrowid
    else:
        rows = [dict(r) for r in cur.fetchall()]
        out = (rows[0] if rows else None) if one else rows
    c.close(); return out

def init_db():
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, pw TEXT, role TEXT, name TEXT);
    CREATE TABLE IF NOT EXISTS plan(id INTEGER PRIMARY KEY, day INT, category TEXT, task TEXT, done INT DEFAULT 0);
    CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY, ts TEXT, pain INT, fever REAL, swelling TEXT, sleep REAL,
        appetite TEXT, notes TEXT, risk TEXT, ai_note TEXT);
    CREATE TABLE IF NOT EXISTS family(id INTEGER PRIMARY KEY, name TEXT, relation TEXT, phone TEXT, can_view INT DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sos(id INTEGER PRIMARY KEY, ts TEXT, lat REAL, lng REAL, status TEXT DEFAULT 'OPEN');
    CREATE TABLE IF NOT EXISTS appts(id INTEGER PRIMARY KEY, date TEXT, time TEXT, mode TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS summaries(id INTEGER PRIMARY KEY, ts TEXT, text TEXT);
    CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY, name TEXT, age TEXT, gender TEXT, surgery TEXT, surgeon TEXT,
        hospital TEXT, surgery_date TEXT, discharge_date TEXT, allergies TEXT, emergency_contact TEXT, emergency_phone TEXT);
    """)
    c.commit(); c.close()
    if not q("SELECT 1 FROM users", one=True):
        for un, pw, role, name in [("patient", "patient123", "patient", "Ravi Kumar"),
                                   ("family", "family123", "family", "Lakshmi Kumar"),
                                   ("doctor", "doctor123", "doctor", "Dr. Anitha Reddy")]:
            q("INSERT INTO users(username,pw,role,name) VALUES(?,?,?,?)", (un, generate_password_hash(pw), role, name), commit=True)

def ai(prompt, as_json=False):
    """Call Gemini. Returns None if no key or on any error (app then uses rule-based fallback)."""
    if not client:
        return None
    try:
        cfg = types.GenerateContentConfig(response_mime_type="application/json") if as_json else None
        r = client.models.generate_content(model=MODEL, contents=prompt, config=cfg)
        t = (r.text or "").strip()
        return json.loads(t) if as_json else t
    except Exception as e:
        print("Gemini error:", e)
        return None

def now(): return datetime.now().strftime("%Y-%m-%d %H:%M")
LANGS = {"en": "English", "hi": "Hindi", "te": "Telugu"}
def lang(): return LANGS.get(request.headers.get("X-Lang", "en"), "English")
ORDER = {"low": 0, "medium": 1, "high": 2}

# ---------- auth ----------
OPEN = {"/api/login", "/api/register", "/api/logout", "/api/status", "/api/me"}
RULES = {  # what family and doctor may call; patients may call everything
    "family": [("GET", "/api/dashboard"), ("GET", "/api/profile"), ("GET", "/api/sos"), ("POST", "/api/sos")],
    "doctor": [("GET", "/api/dashboard"), ("GET", "/api/profile"), ("GET", "/api/logs"), ("GET", "/api/plan"),
               ("GET", "/api/sos"), ("POST", "/api/sos"), ("GET", "/api/appts"), ("POST", "/api/appts"),
               ("DELETE", "/api/appts"), ("GET", "/api/summaries"), ("POST", "/api/summary")]}

@app.before_request
def guard():
    p = request.path
    if not p.startswith("/api/") or p in OPEN: return
    u = session.get("user")
    if not u: return jsonify(error="Please log in"), 401
    if u["role"] != "patient" and not any(request.method == m and p.startswith(x) for m, x in RULES.get(u["role"], [])):
        return jsonify(error="Not allowed for your role"), 403

def start_session(u):
    session["user"] = {"id": u["id"], "username": u["username"], "role": u["role"], "name": u["name"]}
    return session["user"]

@app.post("/api/login")
def login():
    d = request.json or {}
    u = q("SELECT * FROM users WHERE username=?", ((d.get("username") or "").strip().lower(),), one=True)
    if not u or not check_password_hash(u["pw"], d.get("password") or ""):
        return jsonify(error="Wrong username or password"), 401
    return jsonify(start_session(u))

@app.post("/api/register")
def register():
    d = request.json or {}
    un, pw, role = (d.get("username") or "").strip().lower(), d.get("password") or "", d.get("role")
    if len(un) < 3 or len(pw) < 4 or role not in ("patient", "family", "doctor"):
        return jsonify(error="Username 3+ characters, password 4+ characters and a role are required"), 400
    if q("SELECT 1 FROM users WHERE username=?", (un,), one=True): return jsonify(error="Username already taken"), 400
    name = (d.get("name") or un).strip()
    i = q("INSERT INTO users(username,pw,role,name) VALUES(?,?,?,?)", (un, generate_password_hash(pw), role, name), commit=True)
    return jsonify(start_session({"id": i, "username": un, "role": role, "name": name}))

@app.post("/api/logout")
def logout():
    session.clear(); return jsonify(ok=True)

@app.get("/api/me")
def me(): return jsonify(session.get("user") or {})

# ---------- status ----------
@app.get("/")
def home(): return app.send_static_file("index.html")

@app.get("/api/status")
def status(): return jsonify(ai_enabled=client is not None, model=MODEL)

# ---------- plan ----------
CATS = {"Medication": ["tablet", "medicine", "antibiotic", "mg", "pill", "painkiller", "dose"],
        "Wound care": ["wound", "dressing", "stitch", "incision", "bandage", "shower"],
        "Diet": ["diet", "eat", "drink", "water", "food", "fluid"],
        "Activity": ["walk", "rest", "lift", "exercise", "drive", "activity"],
        "Follow-up": ["follow", "appointment", "visit", "review", "doctor"]}

def guess_cat(t):
    t = t.lower()
    for c, ws in CATS.items():
        if any(w in t for w in ws): return c
    return "Activity"

@app.post("/api/plan/generate")
def plan_generate():
    text = (request.json or {}).get("text", "").strip()
    if not text: return jsonify(error="Paste the discharge instructions first."), 400
    prompt = ("You convert doctor-provided discharge instructions into a simple 7-day recovery plan. "
              "Do NOT add medical advice beyond the text. Return ONLY JSON: a list of objects "
              '{"day":1-7,"category":"Medication|Wound care|Diet|Activity|Follow-up","task":"short plain-language task"}. '
              "Include every instruction on the relevant days. Write each task in " + lang() + " (keep JSON keys and category names in English).\n\nINSTRUCTIONS:\n" + text)
    items = ai(prompt, True); used_ai = bool(items)
    if not isinstance(items, list):
        parts = [s.strip() for s in text.replace("\n", ". ").split(".") if len(s.strip()) > 5][:6]
        items = [{"day": d, "category": guess_cat(s), "task": s} for d in range(1, 8) for s in parts]
    q("DELETE FROM plan", commit=True)
    for i in items:
        try: q("INSERT INTO plan(day,category,task) VALUES(?,?,?)",
               (int(i["day"]), str(i["category"]), str(i["task"])), commit=True)
        except Exception: pass
    return jsonify(ok=True, ai=used_ai, count=len(items))

@app.get("/api/plan")
def plan_get(): return jsonify(q("SELECT * FROM plan ORDER BY day, id"))

@app.post("/api/plan/<int:i>/toggle")
def plan_toggle(i):
    q("UPDATE plan SET done = 1 - done WHERE id=?", (i,), commit=True); return jsonify(ok=True)

# ---------- symptom logs ----------
RED = ["chest pain", "breath", "pus", "bleeding", "faint", "vomit", "confus", "numb", "spreading", "foul"]

def rule_check(d):
    risk, why = "low", []
    def bump(r, m):
        nonlocal risk
        why.append(m)
        if ORDER[r] > ORDER[risk]: risk = r
    f, p = float(d.get("fever") or 0), int(d.get("pain") or 0)
    if f >= 38.0: bump("high", f"Fever {f}°C")
    elif f >= 37.5: bump("medium", f"Raised temperature {f}°C")
    if p >= 8: bump("high", f"Severe pain ({p}/10)")
    elif p >= 6: bump("medium", f"Moderate-high pain ({p}/10)")
    if d.get("swelling") == "Severe": bump("high", "Severe swelling")
    elif d.get("swelling") == "Moderate": bump("medium", "Moderate swelling")
    if d.get("appetite") == "None": bump("medium", "No appetite")
    for w in RED:
        if w in (d.get("notes") or "").lower(): bump("high", f"Warning word in notes: '{w}'")
    return risk, why

@app.post("/api/logs")
def logs_add():
    d = request.json or {}
    risk, why = rule_check(d)
    prompt = ("You support a post-surgery care team. You do NOT diagnose. Review this patient report and return ONLY JSON "
              '{"risk":"low|medium|high","message":"2 short sentences for the patient, plain language, advise contacting the care team if worried"}.\n'
              f"Report: {json.dumps(d, ensure_ascii=False)}\nRule-based flags: {why}\nWrite the message value in {lang()}; keep the risk value in English.")
    r = ai(prompt, True); msg = None
    if isinstance(r, dict) and r.get("risk") in ORDER:
        if ORDER[r["risk"]] > ORDER[risk]: risk = r["risk"]   # AI can escalate, never lower safety rules
        msg = r.get("message")
    if not msg:
        msg = ("Flags: " + "; ".join(why) + ". Please contact your care team." if why
               else "Looks stable today. Keep following your plan and log again tomorrow.")
    q("INSERT INTO logs(ts,pain,fever,swelling,sleep,appetite,notes,risk,ai_note) VALUES(?,?,?,?,?,?,?,?,?)",
      (now(), d.get("pain"), d.get("fever"), d.get("swelling"), d.get("sleep"), d.get("appetite"),
       d.get("notes", ""), risk, msg), commit=True)
    return jsonify(risk=risk, message=msg, flags=why)

@app.get("/api/logs")
def logs_get(): return jsonify(q("SELECT * FROM logs ORDER BY id DESC LIMIT 30"))

# ---------- family ----------
@app.get("/api/family")
def fam_get(): return jsonify(q("SELECT * FROM family"))

@app.post("/api/family")
def fam_add():
    d = request.json or {}
    if not d.get("name"): return jsonify(error="Name required"), 400
    q("INSERT INTO family(name,relation,phone,can_view) VALUES(?,?,?,1)",
      (d["name"], d.get("relation", ""), d.get("phone", "")), commit=True)
    return jsonify(ok=True)

@app.post("/api/family/<int:i>/toggle")
def fam_toggle(i):
    q("UPDATE family SET can_view = 1 - can_view WHERE id=?", (i,), commit=True); return jsonify(ok=True)

@app.delete("/api/family/<int:i>")
def fam_del(i):
    q("DELETE FROM family WHERE id=?", (i,), commit=True); return jsonify(ok=True)

# ---------- SOS ----------
@app.post("/api/sos")
def sos_add():
    d = request.json or {}
    i = q("INSERT INTO sos(ts,lat,lng) VALUES(?,?,?)", (now(), d.get("lat"), d.get("lng")), commit=True)
    contacts = [{"name": f["name"], "phone": f["phone"]} for f in q("SELECT * FROM family")]
    contacts.append({"name": "Care Team (hospital desk)", "phone": ""})
    return jsonify(id=i, notified=contacts)

@app.get("/api/sos")
def sos_get(): return jsonify(q("SELECT * FROM sos ORDER BY id DESC LIMIT 10"))

@app.post("/api/sos/<int:i>/resolve")
def sos_resolve(i):
    q("UPDATE sos SET status='RESOLVED' WHERE id=?", (i,), commit=True); return jsonify(ok=True)

# ---------- doctor connect ----------
@app.get("/api/appts")
def appt_get(): return jsonify(q("SELECT * FROM appts ORDER BY date, time"))

@app.post("/api/appts")
def appt_add():
    d = request.json or {}
    if not d.get("date"): return jsonify(error="Date required"), 400
    q("INSERT INTO appts(date,time,mode,note) VALUES(?,?,?,?)",
      (d["date"], d.get("time", ""), d.get("mode", "Video"), d.get("note", "")), commit=True)
    return jsonify(ok=True)

@app.delete("/api/appts/<int:i>")
def appt_del(i):
    q("DELETE FROM appts WHERE id=?", (i,), commit=True); return jsonify(ok=True)

@app.post("/api/summary")
def summary_make():
    since = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    logs = q("SELECT ts,pain,fever,swelling,sleep,appetite,notes,risk FROM logs WHERE ts>=? ORDER BY id", (since,))
    plan = q("SELECT done FROM plan"); adh = round(100 * sum(p["done"] for p in plan) / len(plan)) if plan else 0
    prompt = ("Write a concise weekly post-surgery recovery summary for a doctor: trend of pain/fever/swelling/sleep/appetite, "
              "warning signs reported, plan adherence, and questions to review. Do not diagnose. Max 150 words. Write it in " + lang() + ".\n"
              f"Adherence: {adh}%\nLogs: {json.dumps(logs, ensure_ascii=False)}")
    text = ai(prompt)
    if not text:
        hi = sum(1 for l in logs if l["risk"] == "high"); me = sum(1 for l in logs if l["risk"] == "medium")
        text = (f"Weekly summary (auto): {len(logs)} reports, {hi} high-risk and {me} medium-risk alerts. "
                f"Plan adherence {adh}%. Please review flagged reports.")
    q("INSERT INTO summaries(ts,text) VALUES(?,?)", (now(), text), commit=True)
    return jsonify(text=text)

@app.get("/api/summaries")
def summ_get(): return jsonify(q("SELECT * FROM summaries ORDER BY id DESC LIMIT 5"))

# ---------- dashboard ----------
@app.get("/api/dashboard")
def dash():
    plan = q("SELECT done FROM plan"); logs = q("SELECT * FROM logs ORDER BY id DESC LIMIT 5")
    today = datetime.now().strftime("%Y-%m-%d")
    if session["user"]["role"] == "family" and not q("SELECT 1 FROM family WHERE can_view=1"):
        logs = [{"ts": l["ts"], "risk": l["risk"], "ai_note": ""} for l in logs]  # hide details server-side
    return jsonify(
        adherence=round(100 * sum(p["done"] for p in plan) / len(plan)) if plan else 0,
        tasks=len(plan), latest=logs[0] if logs else None, recent=logs,
        alerts=[l for l in logs if l["risk"] != "low"],
        open_sos=q("SELECT * FROM sos WHERE status='OPEN'"),
        next_appt=q("SELECT * FROM appts WHERE date>=? ORDER BY date,time LIMIT 1", (today,), one=True),
        summary=q("SELECT * FROM summaries ORDER BY id DESC LIMIT 1", one=True),
        profile=q("SELECT * FROM profile WHERE id=1", one=True),
        family_can_view=bool(q("SELECT 1 FROM family WHERE can_view=1")))

# ---------- patient profile ----------
PF = ["name", "age", "gender", "surgery", "surgeon", "hospital", "surgery_date",
      "discharge_date", "allergies", "emergency_contact", "emergency_phone"]

@app.get("/api/profile")
def profile_get(): return jsonify(q("SELECT * FROM profile WHERE id=1", one=True) or {})

@app.post("/api/profile")
def profile_save():
    d = request.json or {}
    if not (d.get("name") or "").strip(): return jsonify(error="Patient name is required"), 400
    vals = [str(d.get(k, "") or "").strip() for k in PF]
    q("INSERT OR REPLACE INTO profile(id," + ",".join(PF) + ") VALUES(1," + ",".join("?" * len(PF)) + ")", vals, commit=True)
    return jsonify(ok=True)

# ---------- demo data / reset ----------
@app.post("/api/reset")
def reset_all():
    for t in ["plan", "logs", "family", "sos", "appts", "summaries", "profile"]:
        q(f"DELETE FROM {t}", commit=True)
    return jsonify(ok=True)

@app.post("/api/demo")
def demo():
    reset_all()
    t0 = datetime.now()
    day = lambda n: (t0 + timedelta(days=n)).strftime("%Y-%m-%d")
    q("INSERT INTO profile(id," + ",".join(PF) + ") VALUES(1," + ",".join("?" * len(PF)) + ")",
      ["Ravi Kumar", "45", "Male", "Laparoscopic appendectomy", "Dr. Anitha Reddy", "City Care Hospital, Hyderabad",
       day(-4), day(-3), "Sulfa drugs", "Lakshmi Kumar (Wife)", "9876543210"], commit=True)
    for d in range(1, 8):
        rows = [("Medication", "Take the prescribed antibiotic after breakfast and dinner"),
                ("Medication", "Take paracetamol only if pain is above 5/10"),
                ("Wound care", "Keep the wound dry and check for redness or discharge"),
                ("Diet", "Eat light protein-rich meals and drink 2-3 litres of water"),
                ("Activity", "Walk 10 minutes; do not lift anything above 5 kg")]
        if d % 2 == 0: rows.append(("Wound care", "Change the dressing"))
        if d == 7: rows.append(("Follow-up", "Follow-up visit with the surgeon"))
        for c, t in rows:
            q("INSERT INTO plan(day,category,task,done) VALUES(?,?,?,?)", (d, c, t, 1 if d <= 3 else 0), commit=True)
    logs = [(3, 4, 37.0, "Mild", 6, "Good", "", "low", "Looks stable today. Keep following your plan and log again tomorrow."),
            (2, 5, 37.2, "Mild", 6.5, "Good", "", "low", "Looks stable today. Keep following your plan and log again tomorrow."),
            (1, 6, 37.8, "Moderate", 5, "Reduced", "Slight redness around the wound",
             "medium", "Flags: Raised temperature 37.8°C; Moderate-high pain (6/10); Moderate swelling. Please contact your care team."),
            (0, 3, 36.9, "Mild", 7, "Good", "Feeling better after the dressing change", "low",
             "Looks stable today. Keep following your plan and log again tomorrow.")]
    for n, p, f, s, sl, ap, no, r, msg in logs:
        ts = (t0 - timedelta(days=n)).strftime("%Y-%m-%d %H:%M")
        q("INSERT INTO logs(ts,pain,fever,swelling,sleep,appetite,notes,risk,ai_note) VALUES(?,?,?,?,?,?,?,?,?)",
          (ts, p, f, s, sl, ap, no, r, msg), commit=True)
    for n, r, ph in [("Lakshmi Kumar", "Wife", "9876543210"), ("Arjun Kumar", "Son", "9123456780")]:
        q("INSERT INTO family(name,relation,phone,can_view) VALUES(?,?,?,1)", (n, r, ph), commit=True)
    q("INSERT INTO appts(date,time,mode,note) VALUES(?,?,?,?)", (day(3), "10:30", "Video", "Weekly review with Dr. Anitha Reddy"), commit=True)
    q("INSERT INTO appts(date,time,mode,note) VALUES(?,?,?,?)", (day(10), "11:00", "In-person", "Wound check"), commit=True)
    q("INSERT INTO summaries(ts,text) VALUES(?,?)", (now(),
      "Pain trended 4 to 6 and back to 3/10. One medium alert on day 3 (temperature 37.8°C, moderate swelling, mild redness) "
      "that settled after a dressing change. Sleep and appetite recovered. Plan adherence is on track. "
      "Suggested review: wound appearance and antibiotic course."), commit=True)
    return jsonify(ok=True)

if __name__ == "__main__":
    init_db()
    print("Gemini AI:", "ON (" + MODEL + ")" if client else "OFF (add key to .env) - using rule-based fallback")
    app.run(debug=True, port=int(os.getenv("PORT", 5000)))
