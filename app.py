import csv, hashlib, hmac, html, io, json, os, re, sqlite3, time
from collections import defaultdict, deque
from flask import Flask, Response, abort, jsonify, render_template, request

app = Flask(__name__)
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "site.db")
LIB = os.path.join(BASE, "data", "library.json")
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
_lib = {"mtime": 0, "data": None}
_hits = defaultdict(deque)


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, ts REAL, ip TEXT, browser TEXT, os TEXT, language TEXT);
    CREATE TABLE IF NOT EXISTS searches(id INTEGER PRIMARY KEY, ts REAL, ip TEXT, q TEXT, mode TEXT);""")


def library():
    m = os.path.getmtime(LIB)
    if m != _lib["mtime"]:  # يعيد التحميل تلقائيًا عند تعديل الملف
        with open(LIB, encoding="utf-8") as f:
            _lib.update(mtime=m, data=json.load(f))
    return _lib["data"]


def client_ip():
    return (request.headers.get("CF-Connecting-IP")
            or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request.remote_addr)


def browser_of(ua):
    for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung"), ("Chrome/", "Chrome"),
                      ("Firefox/", "Firefox"), ("Safari/", "Safari")):
        if key in ua:
            return name
    return "أخرى"


def os_of(ua):
    for key, name in (("Android", "Android"), ("iPhone", "iOS"), ("iPad", "iOS"), ("Windows", "Windows"),
                      ("Mac OS", "macOS"), ("Linux", "Linux")):
        if key in ua:
            return name
    return "أخرى"


def norm(t):
    t = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", t or "")
    return re.sub("[أإآ]", "ا", t).replace("ى", "ي").replace("ة", "ه")


def log_search(q, mode):
    with db() as c:
        c.execute("INSERT INTO searches(ts,ip,q,mode) VALUES(?,?,?,?)", (time.time(), client_ip(), q, mode))


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/library")
def api_library():
    return jsonify(library())


@app.route("/collect", methods=["POST"])
def collect():
    d = request.get_json(silent=True) or {}
    ua = request.headers.get("User-Agent", "")
    with db() as c:
        c.execute("INSERT INTO visits(ts,ip,browser,os,language) VALUES(?,?,?,?,?)",
                  (time.time(), client_ip(), browser_of(ua), os_of(ua),
                   (d.get("language") or request.accept_languages.best or "—")[:12]))
    return jsonify({"status": "success"})


# ---------- البحث الذكي ----------
def local_search(q, lib, limit=6):
    toks = [t for t in norm(q).split() if len(t) > 1]
    names = {p["id"]: norm(p["name"]) for p in lib["poets"]}
    scored = []
    for p in lib["poems"]:
        hay = {"t": norm(p["title"]), "v": norm(p["verses"]), "c": norm(p["cat"]), "n": names[p["poet"]]}
        s = sum(3 * (t in hay["t"]) + 2 * (t in hay["n"]) + 2 * (t in hay["c"]) + (t in hay["v"]) for t in toks)
        if s:
            scored.append((s, p["id"]))
    return [i for _, i in sorted(scored, reverse=True)[:limit]]


def ai_search(q, lib):
    from anthropic import Anthropic
    names = {p["id"]: p["name"] for p in lib["poets"]}
    rows = "\n".join(f'{p["id"]}|{names[p["poet"]]}|{p["title"]}|{p["cat"]}|'
                     + " ".join(p["verses"].strip().split("\n")[:2]) for p in lib["poems"])
    system = ("أنت مساعد بحث لموسوعة «ديوان العرب». أمامك فهرس القصائد الموجودة فيها فقط بصيغة: "
              "المعرّف|الشاعر|العنوان|التصنيف|مطلع القصيدة. أجب بالعربية في ثلاث جمل كحد أقصى، "
              "واختر حتى خمس قصائد من الفهرس تناسب السؤال. لا تخترع قصائد ولا أبياتًا ولا معلومات غير موجودة في الفهرس، "
              "وإن لم تجد ما يناسب فقل ذلك صراحة. أعد JSON فقط بالشكل: {\"answer\": \"...\", \"poem_ids\": [1, 2]}")
    r = Anthropic().messages.create(model=MODEL, max_tokens=600, system=system,
                                    messages=[{"role": "user", "content": f"الفهرس:\n{rows}\n\nالسؤال: {q}"}])
    txt = "".join(b.text for b in r.content if b.type == "text")
    data = json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
    valid = {p["id"] for p in lib["poems"]}
    return data.get("answer", ""), [i for i in data.get("poem_ids", []) if i in valid][:5]


@app.route("/api/ask", methods=["POST"])
def ask():
    q = ((request.get_json(silent=True) or {}).get("q") or "").strip()[:300]
    if not q:
        return jsonify({"answer": "اكتب سؤالك أولًا.", "poems": []})
    ip, now = client_ip(), time.time()
    h = _hits[ip]
    while h and now - h[0] > 600:
        h.popleft()
    if len(h) >= 15:
        return jsonify({"answer": "كثرت الطلبات، حاول بعد قليل.", "poems": []}), 429
    h.append(now)
    lib = library()
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            answer, ids = ai_search(q, lib)
            log_search(q, "ai")
            return jsonify({"answer": answer, "poems": ids})
        except Exception as e:
            app.logger.warning("AI search failed: %s", e)
    ids = local_search(q, lib)
    log_search(q, "local")
    return jsonify({"answer": "هذه أقرب النتائج في الموسوعة." if ids else "لم أجد نتائج مطابقة.", "poems": ids})


# ---------- القراءة الصوتية ----------
VOICE = os.environ.get("AZURE_VOICE", "ar-SA-HamedNeural")  # أو ar-SA-ZariyahNeural (صوت نسائي)


def poem_ssml(verses):
    parts = []
    for block in re.split(r"\n\s*\n", verses.strip()):
        lines = [html.escape(x.strip()) for x in block.split("\n") if x.strip()]
        parts.append('<break time="450ms"/>'.join(lines))
    body = '<break time="1000ms"/>'.join(parts)
    return ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="ar-SA">'
            f'<voice name="{VOICE}"><prosody rate="-15%">{body}</prosody></voice></speak>')


@app.route("/api/tts/<int:pid>")
def tts(pid):
    key, region = os.environ.get("AZURE_SPEECH_KEY"), os.environ.get("AZURE_SPEECH_REGION")
    poem = next((p for p in library()["poems"] if p["id"] == pid), None)
    if not (key and region) or not poem:
        abort(404)  # الواجهة تنتقل تلقائيًا إلى صوت المتصفح
    ssml = poem_ssml(poem["verses"])
    cache_dir = os.path.join(BASE, "cache", "tts")
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{pid}-{hashlib.sha1(ssml.encode()).hexdigest()[:12]}.mp3")
    if not os.path.exists(path):  # يُولَّد الصوت مرة واحدة فقط ثم يُحفظ
        import requests
        r = requests.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                          headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                                   "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
                                   "User-Agent": "diwan-al-arab"},
                          data=ssml.encode("utf-8"), timeout=30)
        if r.status_code != 200:
            app.logger.warning("TTS failed: %s %s", r.status_code, r.text[:200])
            abort(502)
        with open(path, "wb") as f:
            f.write(r.content)
    return Response(open(path, "rb").read(), mimetype="audio/mpeg")


# ---------- لوحة التحكم ----------
def authorized():
    key = os.environ.get("DASH_KEY")
    return bool(key) and hmac.compare_digest(request.args.get("key", ""), key)


@app.route("/dashboard")
def dashboard():
    if not authorized():
        abort(404)
    return render_template("dashboard.html")


@app.route("/dashboard/data")
def dashboard_data():
    if not authorized():
        abort(404)
    now = time.time()
    day0 = now - now % 86400
    with db() as c:
        one = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        grp = lambda col: [dict(r) for r in c.execute(
            f"SELECT {col} AS k, COUNT(*) AS n FROM visits GROUP BY {col} ORDER BY n DESC LIMIT 6")]
        per = {r["d"]: r["n"] for r in c.execute(
            "SELECT date(ts,'unixepoch') d, COUNT(*) n FROM visits WHERE ts>=? GROUP BY d", (day0 - 13 * 86400,))}
        days = [{"d": time.strftime("%m-%d", time.gmtime(day0 - i * 86400)),
                 "n": per.get(time.strftime("%Y-%m-%d", time.gmtime(day0 - i * 86400)), 0)} for i in range(13, -1, -1)]
        return jsonify({
            "total": one("SELECT COUNT(*) FROM visits"), "unique": one("SELECT COUNT(DISTINCT ip) FROM visits"),
            "today": one("SELECT COUNT(*) FROM visits WHERE ts>=?", day0),
            "searches": one("SELECT COUNT(*) FROM searches"),
            "ai": one("SELECT COUNT(*) FROM searches WHERE mode='ai'"),
            "days": days, "browsers": grp("browser"), "os": grp("os"), "languages": grp("language"),
            "recent": [dict(r) for r in c.execute("SELECT ts,ip,browser,os,language FROM visits ORDER BY id DESC LIMIT 25")],
            "top_q": [dict(r) for r in c.execute("SELECT q AS k, COUNT(*) AS n FROM searches GROUP BY q ORDER BY n DESC LIMIT 8")],
            "recent_q": [dict(r) for r in c.execute("SELECT ts,q,mode FROM searches ORDER BY id DESC LIMIT 15")],
        })


@app.route("/dashboard/export.csv")
def export_csv():
    if not authorized():
        abort(404)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["time_utc", "ip", "browser", "os", "language"])
    with db() as c:
        for r in c.execute("SELECT * FROM visits ORDER BY id DESC"):
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r["ts"])), r["ip"], r["browser"], r["os"], r["language"]])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=visits.csv"})


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))