from flask import Flask, render_template, request, redirect, url_for, session
import requests

app = Flask(__name__)
app.secret_key = "leads_frontend_secret_key"

API_BASE = "http://localhost:5000"


def api_get(endpoint):
    token = session.get("token")
    if not token:
        return None
    try:
        r = requests.get(
            f"{API_BASE}{endpoint}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=5,
        )
        if r.status_code == 200:
            return r.json().get("data", r.json())
    except Exception:
        pass
    return None


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if "token" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def index():
    if "token" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        try:
            r = requests.post(
                f"{API_BASE}/api/auth/login",
                json={"username": username, "password": password},
                timeout=5,
            )
            if r.status_code == 200:
                data = r.json()
                session["token"] = data.get("access_token") or data.get("data", {}).get("access_token")
                session["username"] = username
                return redirect(url_for("dashboard"))
            else:
                error = "Identifiants incorrects."
        except Exception:
            error = "Impossible de joindre l'API."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    stats = api_get("/api/leads/stats") or {}
    top_leads = api_get("/api/leads/top?n=5") or []
    clusters = api_get("/api/leads/clusters") or []
    secteurs = api_get("/api/leads/secteurs") or []
    return render_template(
        "dashboard.html",
        stats=stats,
        top_leads=top_leads,
        clusters=clusters,
        secteurs=secteurs,
        username=session.get("username", "Admin"),
    )


@app.route("/leads")
@login_required
def leads():
    page = request.args.get("page", 1, type=int)
    secteur = request.args.get("secteur", "")
    search = request.args.get("search", "")
    priorite = request.args.get("priorite", "")

    params = f"?page={page}&per_page=10"
    if secteur:
        params += f"&secteur={secteur}"
    if search:
        params += f"&search={search}"
    if priorite:
        params += f"&priorite={priorite}"

    data = api_get(f"/api/leads{params}") or {}
    leads_list = data.get("leads", []) if isinstance(data, dict) else data
    total = data.get("total", 0) if isinstance(data, dict) else 0
    total_pages = (total // 10) + 1 if total else 1

    secteurs = api_get("/api/leads/secteurs") or []

    return render_template(
        "leads.html",
        leads=leads_list,
        page=page,
        total=total,
        total_pages=total_pages,
        secteur=secteur,
        search=search,
        priorite=priorite,
        secteurs=secteurs,
        username=session.get("username", "Admin"),
    )


@app.route("/leads/<int:lead_id>")
@login_required
def lead_detail(lead_id):
    lead = api_get(f"/api/leads/{lead_id}") or {}
    return render_template(
        "lead_detail.html",
        lead=lead,
        username=session.get("username", "Admin"),
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)