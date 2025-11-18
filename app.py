# Updated app.py without daily line chart
from flask import Flask, render_template, request, redirect, url_for, flash
import pandas as pd
import os
import joblib
from datetime import datetime
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import json

app = Flask(__name__)
app.secret_key = "dev_secret"

CSV_FILE = "expenses.csv"
MODEL_FILE = "model.pkl"
SETTINGS_FILE = "settings.json"
STATIC_DIR = "static"
PIE_PATH = os.path.join(STATIC_DIR, "pie_chart.png")
MONTHLINE_PATH = os.path.join(STATIC_DIR, "month_line_chart.png")

# ---------------- helpers ----------------
def ensure_files():
    os.makedirs(STATIC_DIR, exist_ok=True)
    if not os.path.exists(CSV_FILE):
        df = pd.DataFrame(columns=["Date", "Description", "Amount", "Category"])
        df.to_csv(CSV_FILE, index=False)
    if not os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, "w") as f:
            json.dump({"monthly_limit": None}, f)

def load_model():
    if os.path.exists(MODEL_FILE):
        try:
            return joblib.load(MODEL_FILE)
        except Exception as e:
            print("[app] model load error:", e)
            return None
    return None

def read_settings():
    ensure_files()
    with open(SETTINGS_FILE, "r") as f:
        return json.load(f)

def write_settings(obj):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(obj, f)

def read_df():
    ensure_files()
    df = pd.read_csv(CSV_FILE)
    if 'Amount' in df.columns:
        df['Amount'] = pd.to_numeric(df['Amount'], errors='coerce').fillna(0.0)
    return df

def write_df(df):
    df.to_csv(CSV_FILE, index=False)

def generate_charts(df):
    os.makedirs(STATIC_DIR, exist_ok=True)

    # Pie chart
    if "Category" in df.columns and not df.empty:
        cat_totals = df.groupby("Category")["Amount"].sum()
        if not cat_totals.empty:
            fig, ax = plt.subplots(figsize=(5,5))
            cat_totals.plot.pie(ax=ax, autopct="%1.1f%%", startangle=90)
            ax.set_ylabel("")
            plt.tight_layout()
            plt.savefig(PIE_PATH)
            plt.close(fig)

    # Monthly totals
    try:
        df['Date_parsed'] = pd.to_datetime(df['Date'], errors='coerce')
        monthly = df.dropna(subset=['Date_parsed']).groupby(df['Date_parsed'].dt.to_period('M'))['Amount'].sum()
        if not monthly.empty:
            fig3, ax3 = plt.subplots(figsize=(7,4))
            x = [str(p) for p in monthly.index][-12:]
            y = list(monthly.values)[-12:]
            ax3.plot(x, y, marker='o', linewidth=1)
            ax3.set_xlabel("Month")
            ax3.set_ylabel("Amount (₹)")
            plt.xticks(rotation=45)
            plt.tight_layout()
            plt.savefig(MONTHLINE_PATH)
            plt.close(fig3)
    except Exception as e:
        print("[charts] monthly error:", e)

# ---------------- routes ----------------
ensure_files()
model = load_model()

@app.route("/", methods=["GET"])
def index():
    df = read_df()
    df['Date_parsed'] = pd.to_datetime(df['Date'], errors='coerce')

    total_all = df['Amount'].sum() if not df.empty else 0

    now = datetime.now()
    current_period = f"{now.year}-{now.month:02d}"
    month_mask = (df['Date_parsed'].dt.to_period('M') == pd.Period(current_period))
    month_df = df[month_mask]
    month_total = month_df['Amount'].sum() if not month_df.empty else 0
    month_by_category = month_df.groupby('Category')['Amount'].sum().to_dict() if not month_df.empty else {}

    try:
        monthly = df.dropna(subset=['Date_parsed']).groupby(df['Date_parsed'].dt.to_period('M'))['Amount'].sum()
        monthly = monthly.sort_index()
        last_6 = monthly[-6:]
    except:
        last_6 = {}

    generate_charts(df)

    settings = read_settings()
    monthly_limit = settings.get("monthly_limit", None)
    percent_used = None
    remaining = None
    limit_color = "secondary"

    if monthly_limit:
        monthly_limit = float(monthly_limit)
        percent_used = (month_total / monthly_limit) * 100 if monthly_limit > 0 else 0
        remaining = monthly_limit - month_total
        if percent_used < 50:
            limit_color = "success"
        elif percent_used < 80:
            limit_color = "warning"
        else:
            limit_color = "danger"

    expenses_table = df.sort_values('Date_parsed', ascending=False).to_dict(orient='records')

    return render_template("index.html",
                           total_all=total_all,
                           month_total=month_total,
                           month_by_category=month_by_category,
                           last_6=last_6.to_dict() if hasattr(last_6, 'to_dict') else {},
                           percent_used=percent_used,
                           remaining=remaining,
                           monthly_limit=monthly_limit,
                           limit_color=limit_color,
                           pie_path=PIE_PATH if os.path.exists(PIE_PATH) else None,
                           monthline_path=MONTHLINE_PATH if os.path.exists(MONTHLINE_PATH) else None,
                           expenses=expenses_table)

@app.route("/add", methods=["POST"])
def add_expense():
    desc = request.form.get("description", "").strip()
    amount_raw = request.form.get("amount", "").strip()
    date_raw = request.form.get("date", "").strip()
    category = request.form.get("category", "").strip()

    if not desc or not amount_raw:
        flash("Description and amount required.", "danger")
        return redirect(url_for("index"))

    try:
        amount = float(amount_raw)
    except:
        flash("Invalid amount.", "danger")
        return redirect(url_for("index"))

    date_obj = pd.to_datetime(date_raw) if date_raw else datetime.now()

    global model
    if not category:
        if model is None:
            model = load_model()
        if model:
            try:
                category = model.predict([desc])[0]
            except:
                category = "Uncategorized"
        else:
            category = "Uncategorized"

    df = read_df()
    new_row = {
        "Date": date_obj.strftime("%Y-%m-%d %H:%M:%S"),
        "Description": desc,
        "Amount": amount,
        "Category": category
    }
    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    write_df(df)

    flash("Expense added.", "success")
    return redirect(url_for("index"))

@app.route("/settings", methods=["GET", "POST"])
def settings():
    settings = read_settings()
    if request.method == "POST":
        limit_raw = request.form.get("monthly_limit", "").strip()
        if limit_raw == "":
            settings["monthly_limit"] = None
        else:
            try:
                settings["monthly_limit"] = float(limit_raw)
                flash("Monthly limit saved.", "success")
            except:
                flash("Enter a valid number.", "danger")
        write_settings(settings)
        return redirect(url_for("settings"))
    return render_template("settings.html", settings=settings)

if __name__ == "__main__":
    app.run(debug=True)

