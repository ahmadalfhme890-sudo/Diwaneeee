from flask import Flask, jsonify, render_template, render_template_string, request

app = Flask(__name__)

visitors = []

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>لوحة الزوار | ديوان العرب</title>
<style>
body { background:#0f120e; color:#eee9dd; font-family:Tahoma,Arial,sans-serif; margin:0; padding:24px; }
h1 { color:#c9a568; margin-top:0; }
.box { background:#1a1e17; border:1px solid #39392c; border-radius:10px; padding:16px; margin-bottom:20px; }
table { width:100%; border-collapse:collapse; background:#1a1e17; }
th,td { border:1px solid #39392c; padding:10px; text-align:right; }
th { background:#232820; color:#ead4a6; }
a { color:#ead4a6; }
</style>
</head>
<body>
  <h1>لوحة زوار ديوان العرب</h1>
  <p><a href="/">العودة للرئيسية</a></p>
  <div class="box">إجمالي الزيارات: <strong>{{ visitors|length }}</strong></div>
  <table>
    <tr><th>#</th><th>IP</th><th>المتصفح</th><th>اللغة</th></tr>
    {% for v in visitors|reverse %}
    <tr>
      <td>{{ loop.index }}</td>
      <td>{{ v.ip or "—" }}</td>
      <td>{{ v.browser or "—" }}</td>
      <td>{{ v.language or "—" }}</td>
    </tr>
    {% endfor %}
  </table>
</body>
</html>"""


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/collect", methods=["POST"])
def collect():
    data = request.get_json(silent=True) or {}
    visitor_ip = (
        request.headers.get("CF-Connecting-IP")
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
    )
    visitors.append({
        "ip": visitor_ip,
        "browser": data.get("browser") or request.headers.get("User-Agent"),
        "platform": data.get("platform"),
        "language": data.get("language") or request.accept_languages.best,
    })
    return jsonify({"status": "success"})


@app.route("/dashboard")
def dashboard():
    return render_template_string(DASHBOARD_HTML, visitors=visitors)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)