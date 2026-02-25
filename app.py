from flask import Flask, render_template, request, redirect, session, jsonify
import pandas as pd
import pickle
import os
import random
import sqlite3
from werkzeug.utils import secure_filename
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import string
from PIL import Image, ImageDraw, ImageFont
import io
import base64
import random
import string
from io import BytesIO
import base64
from PIL import Image, ImageDraw, ImageFont
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "supersecretkey123"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------- PATHS ----------------
model_path = os.path.join(BASE_DIR, "models", "model.pkl")
dataset_path = os.path.join(BASE_DIR, "dataset", "scheme_details.csv")
db_path = os.path.join(BASE_DIR, "database", "users.db")
upload_folder = os.path.join(BASE_DIR, "uploads")

os.makedirs(upload_folder, exist_ok=True)

# ---------------- LOAD DATA ----------------
scheme_df = pd.read_csv(dataset_path)
vectorizer = TfidfVectorizer()
scheme_vectors = vectorizer.fit_transform(scheme_df["Description"].astype(str))

# ---------------- DATABASE INIT ----------------


def init_db():
    conn = sqlite3.connect(db_path)
    c = conn.cursor()

    c.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT,
        role TEXT DEFAULT 'user'
    )
    ''')

    conn.commit()
    conn.close()


def create_admin():
    conn = sqlite3.connect(db_path)
    c = conn.cursor()

    hashed = generate_password_hash("admin123")

    try:
        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                  ("admin", hashed, "admin"))
        conn.commit()
    except:
        pass

    conn.close()


init_db()
create_admin()

# ---------------- CAPTCHA ----------------
def generate_captcha():
    characters = string.ascii_letters + string.digits
    captcha_text = ''.join(random.choices(characters, k=6))

    session["captcha"] = captcha_text  # store once

    image = Image.new("RGB", (180, 70), "white")
    draw = ImageDraw.Draw(image)

    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except:
        font = ImageFont.load_default()

    draw.text((30, 10), captcha_text, font=font, fill="black")

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)

    image_base64 = base64.b64encode(buffer.getvalue()).decode()

    return image_base64

# ---------------- REGISTER ----------------
# ---------------- REGISTER ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        hashed_password = generate_password_hash(password)

        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                  (username, hashed_password, "user"))

        conn.commit()
        conn.close()

        return redirect("/")

    return render_template("register.html")
# ---------------- LOGIN ----------------
@app.route("/", methods=["GET", "POST"])
def login():

    if request.method == "GET":
        captcha_image = generate_captcha()
        return render_template("login.html", captcha_image=captcha_image)

    # POST request
    username = request.form.get("username")
    password = request.form.get("password")
    captcha_input = request.form.get("captcha")

    stored_captcha = session.get("captcha")

    print("Entered Captcha:", captcha_input)
    print("Stored Captcha:", stored_captcha)

    if not stored_captcha or captcha_input.strip().upper() != stored_captcha.upper():
        return "Captcha Incorrect ❌"

    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=?", (username,))
    user = c.fetchone()
    conn.close()

    if user and check_password_hash(user[2], password):
        session["user"] = username
        session["role"] = user[3]

        if user[3] == "admin":
            return redirect("/admin_dashboard")
        else:
            return redirect("/dashboard")

    return "Invalid Credentials ❌"
# ---------------- DASHBOARD ----------------
@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/")

    genders = sorted(scheme_df["Gender"].dropna().unique())
    categories = sorted(scheme_df["Category"].dropna().unique())
    occupations = sorted(scheme_df["Occupation"].dropna().unique())
    states = sorted(scheme_df["Applicable_State"].dropna().unique())
    area_types = sorted(scheme_df["Area_Type"].dropna().unique())
    disabilities = sorted(scheme_df["Disability_Required"].dropna().unique())

    return render_template(
        "dashboard.html",
        genders=genders,
        categories=categories,
        occupations=occupations,
        states=states,
        area_types=area_types,
        disabilities=disabilities
    )

# ---------------- RECOMMEND ----------------
@app.route("/recommend", methods=["POST"])
def recommend():

    age = int(request.form["age"])
    income = int(request.form["income"])
    gender = request.form["gender"]
    category = request.form["category"]
    occupation = request.form["occupation"]
    state = request.form["state"]
    area_type = request.form["area_type"]
    disability = request.form["disability"]



    # ---------------- RULE-BASED FILTERING ----------------

    eligible = scheme_df[
        (scheme_df["Min_Age"] <= age) &
        (scheme_df["Max_Age"] >= age) &
        (scheme_df["Max_Income"] >= income) &
        ((scheme_df["Gender"] == gender) | (scheme_df["Gender"] == "All")) &
        ((scheme_df["Category"] == category) | (scheme_df["Category"] == "All")) &
        ((scheme_df["Occupation"] == occupation) | (scheme_df["Occupation"] == "All")) &
        ((scheme_df["Area_Type"] == area_type) | (scheme_df["Area_Type"] == "All")) &
        ((scheme_df["Disability_Required"] == disability) | 
         (scheme_df["Disability_Required"] == "No")) &
        (
            (scheme_df["Scheme_Type"] == "Central") |
            ((scheme_df["Scheme_Type"] == "State") &
             (scheme_df["Applicable_State"] == state))
        )
    ]

    if eligible.empty:
        return "No schemes found for your eligibility criteria."

    # ---------------- AI RANKING ----------------

    user_text = f"{occupation} {category} income {income} age {age}"
    user_vector = vectorizer.transform([user_text])
    scheme_vectors = vectorizer.transform(eligible["Description"].astype(str))

    similarity_scores = cosine_similarity(user_vector, scheme_vectors)[0]

    eligible["Score"] = similarity_scores

    top_schemes = eligible.sort_values(by="Score", ascending=False).head(5)

    return render_template("result.html",
                           schemes=top_schemes.to_dict(orient="records"))
# ---------------- FILE UPLOAD ----------------
@app.route("/upload", methods=["POST"])
def upload():
    file = request.files["document"]
    filename = secure_filename(file.filename)
    file.save(os.path.join(upload_folder, filename))
    return "Document Uploaded Successfully ✅"

# ---------------- CHATBOT ----------------
@app.route("/chatbot", methods=["POST"])
def chatbot():
    msg = request.json["message"].lower()

    for _, row in scheme_df.iterrows():
        if row["Scheme_Name"].lower() in msg:
            return jsonify({
                "reply": f"Required Documents: {row['Required_Documents']}"
            })

    return jsonify({"reply": "Please ask about scheme documents or eligibility."})

@app.route("/admin_dashboard")
def admin_dashboard():
    if session.get("role") != "admin":
        return redirect("/")

    conn = sqlite3.connect(db_path)
    c = conn.cursor()

    c.execute("SELECT COUNT(*) FROM users")
    user_count = c.fetchone()[0]

    conn.close()

    scheme_count = len(scheme_df)

    return render_template("admin_dashboard.html",
                           user_count=user_count,
                           scheme_count=scheme_count)

@app.route("/admin_users")
def admin_users():
    if session.get("role") != "admin":
        return redirect("/")

    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT id, username, role FROM users")
    users = c.fetchall()
    conn.close()

    return render_template("admin_users.html", users=users)

@app.route("/add_scheme", methods=["GET", "POST"])
def add_scheme():
    if session.get("role") != "admin":
        return redirect("/")

    if request.method == "POST":
        new_scheme = request.form.to_dict()

        global scheme_df
        scheme_df = pd.concat([scheme_df, pd.DataFrame([new_scheme])],
                              ignore_index=True)

        scheme_df.to_csv(dataset_path, index=False)

        return redirect("/admin_dashboard")

    return render_template("add_scheme.html")

@app.route("/delete_scheme/<scheme_name>")
def delete_scheme(scheme_name):
    if session.get("role") != "admin":
        return redirect("/")

    global scheme_df
    scheme_df = scheme_df[scheme_df["Scheme_Name"] != scheme_name]
    scheme_df.to_csv(dataset_path, index=False)

    return redirect("/admin_dashboard")

# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

if __name__ == "__main__":
    app.run(debug=True)