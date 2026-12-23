import os
import secrets
from pathlib import Path
from functools import wraps
from decimal import Decimal, InvalidOperation

import psycopg
from psycopg.rows import dict_row
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Load .env without additional packages
env_file = BASE_DIR / ".env"

if env_file.exists():
    for line in env_file.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))
app.config["MAX_CONTENT_LENGTH"] = 45 * 1024 * 1024

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def get_db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is missing from .env")

    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row,
        connect_timeout=10
    )


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please login to continue.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("admin_login"))

        if session.get("role") != "admin":
            abort(403)

        return f(*args, **kwargs)
    return decorated


def initialize_database():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGSERIAL PRIMARY KEY,
                name VARCHAR(150),
                fullname VARCHAR(150) NOT NULL,
                username VARCHAR(100),
                email VARCHAR(150) UNIQUE NOT NULL,
                phone VARCHAR(50),
                country VARCHAR(100),
                is_banned INTEGER DEFAULT 0,
                password TEXT NOT NULL,
                role VARCHAR(20) DEFAULT 'customer',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        for column, definition in [
            ("name", "VARCHAR(150)"),
            ("fullname", "VARCHAR(150)"),
            ("username", "VARCHAR(100)"),
            ("phone", "VARCHAR(50)"),
            ("country", "VARCHAR(100)"),
            ("is_banned", "INTEGER DEFAULT 0"),
            ("role", "VARCHAR(20) DEFAULT 'customer'")
        ]:
            conn.execute(
                f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column} {definition}"
            )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id BIGSERIAL PRIMARY KEY,
                name VARCHAR(200) NOT NULL,
                brand VARCHAR(100),
                car_model VARCHAR(150),
                category VARCHAR(100),
                description TEXT,
                price NUMERIC(12,2) NOT NULL,
                condition VARCHAR(30) NOT NULL,
                stock INTEGER DEFAULT 0,
                image TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            ALTER TABLE products
            ADD COLUMN IF NOT EXISTS image TEXT
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS product_images (
                id BIGSERIAL PRIMARY KEY,
                product_id BIGINT NOT NULL
                    REFERENCES products(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id BIGSERIAL PRIMARY KEY,
                sender_id BIGINT NOT NULL REFERENCES users(id),
                receiver_id BIGINT REFERENCES users(id),
                recipient_id BIGINT REFERENCES users(id),
                message TEXT,
                body TEXT,
                product_id BIGINT REFERENCES products(id) ON DELETE SET NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        for column, definition in [
            ("receiver_id", "BIGINT"),
            ("recipient_id", "BIGINT"),
            ("message", "TEXT"),
            ("body", "TEXT"),
            ("product_id", "BIGINT")
        ]:
            conn.execute(
                f"ALTER TABLE messages ADD COLUMN IF NOT EXISTS {column} {definition}"
            )

        conn.execute("""
            ALTER TABLE messages
            ADD COLUMN IF NOT EXISTS image_filename VARCHAR(255)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS messages_conversation_idx
            ON messages(sender_id, recipient_id, created_at)
        """)

        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")

        if admin_email and admin_password:
            existing = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = %s",
                (admin_email,)
            ).fetchone()

            if existing:
                conn.execute(
                    "UPDATE users SET role = 'admin' WHERE id = %s",
                    (existing["id"],)
                )
            else:
                conn.execute("""
                    INSERT INTO users
                    (name, fullname, username, email, phone, password,
                     country, is_banned, role)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 'admin')
                """, (
                    "Administrator",
                    "Administrator",
                    "administrator",
                    admin_email,
                    "",
                    generate_password_hash(admin_password),
                    "Not specified"
                ))


# Initialize database automatically for Render/Gunicorn.
initialize_database()


@app.route("/")
def home():
    with get_db() as conn:
        products = conn.execute("""
            SELECT p.*,
                (
                    SELECT filename
                    FROM product_images pi
                    WHERE pi.product_id = p.id
                    ORDER BY pi.id
                    LIMIT 1
                ) AS image
            FROM products p
            WHERE p.stock > 0
            ORDER BY p.created_at DESC
            LIMIT 12
        """).fetchall()

    return render_template("index.html", products=products)


@app.route("/products")
def products():
    search = request.args.get("search", "").strip()
    condition = request.args.get("condition", "").strip()
    brand = request.args.get("brand", "").strip()

    query = """
        SELECT p.*,
            COALESCE(
                (SELECT filename FROM product_images pi
                 WHERE pi.product_id = p.id
                 ORDER BY pi.id LIMIT 1),
                p.image
            ) AS image
        FROM products p
        WHERE p.stock > 0
    """

    params = []

    if search:
        query += " AND (p.name ILIKE %s OR p.description ILIKE %s OR p.category ILIKE %s)"
        params.extend([f"%{search}%"] * 3)

    if condition in ("New", "Second Hand"):
        query += " AND p.condition = %s"
        params.append(condition)

    if brand:
        query += " AND p.brand ILIKE %s"
        params.append(f"%{brand}%")

    query += " ORDER BY p.created_at DESC"

    with get_db() as conn:
        items = conn.execute(query, params).fetchall()

    return render_template("products.html", products=items)


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    with get_db() as conn:
        product = conn.execute(
            "SELECT * FROM products WHERE id = %s",
            (product_id,)
        ).fetchone()

        if not product:
            abort(404)

        images = conn.execute(
            "SELECT filename FROM product_images WHERE product_id = %s ORDER BY id",
            (product_id,)
        ).fetchall()

    return render_template(
        "product_detail.html",
        product=product,
        images=images
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        fullname = request.form.get("fullname", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not fullname or not email or not password:
            flash("Please complete all fields.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return redirect(url_for("register"))

        try:
            password_hash = generate_password_hash(password)

            with get_db() as conn:
                user = conn.execute("""
                    INSERT INTO users
                    (name, fullname, username, email, phone, password,
                     country, is_banned, role)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 'customer')
                    RETURNING id, fullname, email, role
                """, (
                    fullname,
                    fullname,
                    email.split("@")[0],
                    email,
                    "",
                    password_hash,
                    "Not specified"
                )).fetchone()

            session.clear()
            session["user_id"] = user["id"]
            session["fullname"] = user["fullname"]
            session["role"] = user["role"]

            flash("Your account has been created successfully.", "success")
            return redirect(url_for("products"))

        except Exception as e:
            if "unique" in str(e).lower():
                flash("That email or username is already registered.", "error")
            else:
                app.logger.exception("Registration failed")
                flash("Registration failed. Please try again.", "error")
            return redirect(url_for("register"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE email = %s",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["fullname"] = user["fullname"]
            session["role"] = user["role"]

            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("home"))

        flash("Incorrect email or password.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have logged out.", "success")
    return redirect(url_for("home"))




@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE LOWER(email) = %s",
                (email,)
            ).fetchone()

        if user and user["role"] == "admin" and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["fullname"] = user["fullname"]
            session["role"] = "admin"
            return redirect(url_for("admin_dashboard"))

        flash("Invalid administrator email or password.", "error")

    return render_template("admin_login.html")

@app.route("/admin")
@admin_required
def admin_dashboard():
    with get_db() as conn:
        products = conn.execute("""
            SELECT * FROM products ORDER BY created_at DESC
        """).fetchall()

        customers = conn.execute("""
            SELECT COUNT(*) AS total FROM users WHERE role = 'customer'
        """).fetchone()["total"]

        unread_messages = conn.execute("""
            SELECT COUNT(*) AS total FROM messages
        """).fetchone()["total"]

    return render_template(
        "admin.html",
        products=products,
        customers=customers,
        unread_messages=unread_messages
    )


@app.route("/admin/product/add", methods=["POST"])
@admin_required
def add_product():
    name = request.form.get("name", "").strip()
    brand = request.form.get("brand", "").strip()
    car_model = request.form.get("car_model", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    condition = request.form.get("condition", "")
    stock_text = request.form.get("stock", "1")

    try:
        price = Decimal(request.form.get("price", "0"))
        stock = int(stock_text)

        if not price.is_finite() or price <= 0 or price > Decimal("9999999999.99"):
            raise ValueError()

        if stock < 0 or stock > 1000000:
            raise ValueError()

    except (InvalidOperation, ValueError):
        flash("Enter a valid price and quantity.", "error")
        return redirect(url_for("admin_dashboard"))

    if not name or condition not in ("New", "Second Hand"):
        flash("Please provide a product name and valid condition.", "error")
        return redirect(url_for("admin_dashboard"))

    photos = request.files.getlist("images")
    photos = [photo for photo in photos if photo and photo.filename]

    if len(photos) > 5:
        flash("You can upload a maximum of 5 pictures.", "error")
        return redirect(url_for("admin_dashboard"))

    if any(not allowed_file(photo.filename) for photo in photos):
        flash("Only JPG, JPEG, PNG and WEBP pictures are allowed.", "error")
        return redirect(url_for("admin_dashboard"))

    saved_files = []

    try:
        with get_db() as conn:
            product = conn.execute("""
                INSERT INTO products
                (name, brand, car_model, category, description,
                 price, condition, stock)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                name, brand, car_model, category, description,
                price, condition, stock
            )).fetchone()

            for photo in photos:
                extension = photo.filename.rsplit(".", 1)[1].lower()
                filename = secure_filename(
                    f"{secrets.token_hex(16)}.{extension}"
                )

                photo.save(UPLOAD_DIR / filename)
                saved_files.append(filename)

                conn.execute("""
                    INSERT INTO product_images (product_id, filename)
                    VALUES (%s, %s)
                """, (product["id"], filename))

    except Exception:
        for filename in saved_files:
            path = UPLOAD_DIR / filename
            if path.exists():
                path.unlink()
        raise

    flash("Product published successfully.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/product/delete/<int:product_id>", methods=["POST"])
@admin_required
def delete_product(product_id):
    with get_db() as conn:
        images = conn.execute(
            "SELECT filename FROM product_images WHERE product_id = %s",
            (product_id,)
        ).fetchall()

        conn.execute("DELETE FROM products WHERE id = %s", (product_id,))

    for image in images:
        path = UPLOAD_DIR / image["filename"]
        if path.exists():
            path.unlink()

    flash("Product deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/messages")
@login_required
def messages():
    user_id = session["user_id"]

    with get_db() as conn:
        conversations = conn.execute("""
            SELECT
                CASE
                    WHEN m.sender_id = %s THEN COALESCE(m.recipient_id, m.receiver_id)
                    ELSE m.sender_id
                END AS other_id,
                u.fullname AS other_name,
                MAX(m.created_at) AS latest
            FROM messages m
            JOIN users u ON u.id = CASE
                WHEN m.sender_id = %s THEN COALESCE(m.recipient_id, m.receiver_id)
                ELSE m.sender_id
            END
            WHERE m.sender_id = %s
               OR m.receiver_id = %s
               OR m.recipient_id = %s
            GROUP BY other_id, u.fullname
            ORDER BY latest DESC
        """, (user_id, user_id, user_id, user_id, user_id)).fetchall()

    return render_template("messages.html", conversations=conversations)


@app.route("/chat/<int:other_id>", methods=["GET", "POST"])
@login_required
def chat(other_id):
    user_id = session["user_id"]

    if other_id == user_id:
        abort(400)

    with get_db() as conn:
        other = conn.execute(
            "SELECT id, fullname FROM users WHERE id = %s",
            (other_id,)
        ).fetchone()

        if not other:
            abort(404)

        if request.method == "POST":
            body = request.form.get("body", "").strip()
            photo = request.files.get("image")
            filename = None

            if photo and photo.filename:
                if not allowed_file(photo.filename):
                    flash("Only JPG, JPEG, PNG and WEBP images are allowed.", "error")
                    return redirect(url_for("chat", other_id=other_id))

                extension = photo.filename.rsplit(".", 1)[1].lower()
                filename = secure_filename(
                    f"chat_{secrets.token_hex(16)}.{extension}"
                )
                photo.save(UPLOAD_DIR / filename)

            if not body and not filename:
                flash("Write a message or select a picture.", "error")
                return redirect(url_for("chat", other_id=other_id))

            if len(body) > 5000:
                flash("Message is too long.", "error")
                return redirect(url_for("chat", other_id=other_id))

            try:
                conn.execute("""
                    INSERT INTO messages
                    (sender_id, receiver_id, recipient_id, message, body, image_filename)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    user_id, other_id, other_id,
                    body, body, filename
                ))
            except Exception:
                if filename and (UPLOAD_DIR / filename).exists():
                    (UPLOAD_DIR / filename).unlink()
                raise

            return redirect(url_for("chat", other_id=other_id))

        conversation = conn.execute("""
            SELECT
                m.*,
                COALESCE(m.message, m.body, '') AS body,
                u.fullname AS sender_name,
                NULL::text AS product_name
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE
                (m.sender_id = %s AND COALESCE(m.recipient_id, m.receiver_id) = %s)
                OR
                (m.sender_id = %s AND COALESCE(m.recipient_id, m.receiver_id) = %s)
            ORDER BY m.created_at ASC
        """, (user_id, other_id, other_id, user_id)).fetchall()

    return render_template(
        "chat.html",
        other=other,
        conversation=conversation
    )


@app.route("/message-admin")
@login_required
def message_admin():
    with get_db() as conn:
        admin = conn.execute("""
            SELECT id FROM users
            WHERE role = 'admin'
            ORDER BY id LIMIT 1
        """).fetchone()

    if not admin:
        flash("Administrator is currently unavailable.", "error")
        return redirect(url_for("home"))

    if admin["id"] == session["user_id"]:
        return redirect(url_for("admin_dashboard"))

    return redirect(url_for("chat", other_id=admin["id"]))


@app.route("/contact-admin/<int:product_id>", methods=["POST"])
@login_required
def contact_admin(product_id):
    with get_db() as conn:
        admin = conn.execute("""
            SELECT id FROM users WHERE role = 'admin'
            ORDER BY id LIMIT 1
        """).fetchone()

        product = conn.execute(
            "SELECT id FROM products WHERE id = %s",
            (product_id,)
        ).fetchone()

    if not admin or not product:
        flash("Unable to start a conversation.", "error")
        return redirect(url_for("product_detail", product_id=product_id))

    return redirect(url_for("chat", other_id=admin["id"]))


@app.errorhandler(413)
def file_too_large(error):
    flash("Your upload is too large. Please use smaller pictures.", "error")
    return redirect(url_for("admin_dashboard"))


@app.route("/health")
def health():
    with get_db() as conn:
        conn.execute("SELECT 1")

    return {"status": "ok", "database": "connected"}


if __name__ == "__main__":
    initialize_database()
    print("BREAKERS SPARE PARTS DATABASE READY")
    app.run(host="0.0.0.0", port=5000, debug=True)
