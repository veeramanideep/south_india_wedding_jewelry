import logging
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

import dynamodb as db
from config import Config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config.from_object(Config)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_REGEX = re.compile(r"^(?:\+91[\-\s]?)?[6-9]\d{9}$")
ORDER_STATUSES = [
    "Placed",
    "Confirmed",
    "Crafted & Packed",
    "Shipped",
    "Delivered",
    "Cancelled",
]

QUIZ_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "q1",
        "topic": "Temple Jewellery",
        "question": "Which historic South Indian dynasties are most celebrated for patronizing traditional Temple Jewellery?",
        "options": [
            "Chola and Pandya dynasties",
            "Mughal and Maratha dynasties",
            "Gupta and Maurya dynasties",
            "Ahom and Pala dynasties",
        ],
        "answer": 0,
        "explanation": "South Indian temple jewellery flourished under the Chola and Pandya dynasties, originally crafted to adorn temple deities and classical dancers.",
    },
    {
        "id": "q2",
        "topic": "Kasu Mala",
        "question": "What does the Tamil and Malayalam term 'Kasu' refer to in a traditional Kasu Mala necklace?",
        "options": [
            "Uncut diamonds",
            "Gold coins embossed with Goddess Lakshmi",
            "Freshwater pearls",
            "Mango-shaped gold beads",
        ],
        "answer": 1,
        "explanation": "'Kasu' means coin; a Kasu Mala is an iconic South Indian necklace of overlapping gold coins depicting Goddess Lakshmi.",
    },
    {
        "id": "q3",
        "topic": "Vaddanam (Waist Belt)",
        "question": "Which traditional South Indian bridal ornament is worn around the waist over a Kanjeevaram silk saree?",
        "options": [
            "Nethichutti",
            "Vaddanam (Oddiyanam)",
            "Jimikki Kammal",
            "Saradu",
        ],
        "answer": 1,
        "explanation": "The Vaddanam (also known as Oddiyanam in Tamil) is an ornate gold waist belt that secures the bridal saree drape and accentuates the waist.",
    },
    {
        "id": "q4",
        "topic": "Bridal Haram",
        "question": "In a South Indian bridal ensemble, how is a Bridal Haram traditionally worn?",
        "options": [
            "As an ankle chain during the reception",
            "As a long necklace layered beneath a shorter choker or Kasu Mala",
            "As a hair ornament braided into the plait",
            "As a wrist cuff paired with glass bangles",
        ],
        "answer": 1,
        "explanation": "A Bridal Haram is a majestic long necklace typically layered below a choker or Manga Mala to create a grand cascading bridal look.",
    },
    {
        "id": "q5",
        "topic": "Jhumkas",
        "question": "Which distinctive silhouette defines traditional South Indian bridal Jhumkas (Jimikki)?",
        "options": [
            "Flat geometric triangles",
            "Bell-shaped domes suspended from ornamental studs",
            "Minimalist thin wire hoops",
            "Square box lockets",
        ],
        "answer": 1,
        "explanation": "Jhumkas feature an unmistakable bell-shaped dome edged with gold beads or pearls, often paired with peacock or lotus studs.",
    },
    {
        "id": "q6",
        "topic": "Maang Tikka",
        "question": "What is the traditional South Indian name for the forehead ornament worn along the hair parting (Maang Tikka)?",
        "options": [
            "Nethichutti",
            "Vanki",
            "Ottiyanam",
            "Kadas",
        ],
        "answer": 0,
        "explanation": "Nethichutti (often accompanied by Surya-Chandra hair ornaments) is the traditional South Indian bridal forehead jewel.",
    },
    {
        "id": "q7",
        "topic": "Antique Jewellery",
        "question": "What gives South Indian Nakshi antique jewellery its signature heirloom appearance?",
        "options": [
            "Neon enamel coating over silver",
            "Deep hand-embossed mythological reliefs with a warm matte-oxidized gold finish",
            "Mirror-polished white platinum plating",
            "Synthetic resin inlays",
        ],
        "answer": 1,
        "explanation": "Nakshi work involves intricate hand-chiseled divine and floral reliefs finished in a rich, muted antique gold patina.",
    },
    {
        "id": "q8",
        "topic": "Traditional Wedding Ornaments",
        "question": "Which gemstones are quintessential to classic South Indian Kemp temple jewellery?",
        "options": [
            "Deep crimson spinels/rubies and green emeralds set in 22K gold",
            "Blue sapphires set in rose-plated brass",
            "Black onyx beads on leather cord",
            "Turquoise cabochons in hammered copper",
        ],
        "answer": 0,
        "explanation": "Kemp jewellery is renowned for vibrant red cabochon stones paired with green accents and pearls against warm 22K gold.",
    },
    {
        "id": "q9",
        "topic": "Gold Necklaces",
        "question": "The traditional South Indian 'Manga Mala' necklace is inspired by which auspicious motif?",
        "options": [
            "Conch shell",
            "Paisley / mango bud",
            "Lotus stem",
            "Banyan leaf",
        ],
        "answer": 1,
        "explanation": "'Manga' means mango in Tamil and Malayalam; the Manga Mala arranges mango-shaped gold motifs symbolizing fertility and abundance.",
    },
    {
        "id": "q10",
        "topic": "Traditional Wedding Ornaments",
        "question": "What is a 'Vanki' in traditional South Indian bridal jewellery?",
        "options": [
            "A V-shaped or curved gold armlet worn on the upper arm",
            "A toe ring worn after the wedding",
            "A heavy gold nose stud",
            "A braided silk tassel for the saree pallu",
        ],
        "answer": 0,
        "explanation": "A Vanki (Bajubandh) is a sculpted South Indian armlet, traditionally featuring peacock or Nagas motifs worn on the upper arm.",
    },
]


# ---------------------------------------------------------------------------
# Template Helpers & Filters
# ---------------------------------------------------------------------------

@app.template_filter("inr")
def format_inr(value: Any) -> str:
    """Format a numeric amount in Indian Rupee notation, e.g. ₹1,85,000."""
    try:
        amount = int(round(float(value)))
    except (TypeError, ValueError):
        return "₹0"

    sign = "-" if amount < 0 else ""
    s = str(abs(amount))
    if len(s) <= 3:
        return f"{sign}₹{s}"
    last_three = s[-3:]
    remaining = s[:-3]
    groups = []
    while len(remaining) > 2:
        groups.insert(0, remaining[-2:])
        remaining = remaining[:-2]
    if remaining:
        groups.insert(0, remaining)
    return f"{sign}₹{','.join(groups)},{last_three}"


def build_cart_summary(user: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve cart items against JewelryProducts and compute subtotal, discount, and total."""
    raw_cart = user.get("cart") or {}
    items: List[Dict[str, Any]] = []
    subtotal = 0
    total_qty = 0
    cleaned_cart: Dict[str, int] = {}

    for product_id, qty_raw in raw_cart.items():
        try:
            qty = int(qty_raw)
        except (TypeError, ValueError):
            continue
        if qty <= 0:
            continue
        product = db.get_product(product_id)
        if not product:
            continue
        price = int(round(float(product.get("price", 0))))
        stock = int(product.get("stock", 0))
        line_total = price * qty
        subtotal += line_total
        total_qty += qty
        cleaned_cart[product_id] = qty
        items.append(
            {
                "product": product,
                "quantity": qty,
                "line_total": line_total,
                "in_stock": stock >= qty,
                "available_stock": stock,
            }
        )

    coupon = user.get("coupon") or {}
    coupon_active = (
        coupon.get("code") == Config.COUPON_CODE
        and coupon.get("status") == "active"
        and subtotal > 0
    )
    discount_percent = int(coupon.get("discount_percent", Config.COUPON_DISCOUNT_PERCENT)) if coupon_active else 0
    discount_amount = int(round(subtotal * discount_percent / 100)) if coupon_active else 0
    final_total = max(0, subtotal - discount_amount)

    return {
        "items": items,
        "total_qty": total_qty,
        "subtotal": subtotal,
        "coupon": coupon,
        "coupon_active": coupon_active,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "final_total": final_total,
        "cleaned_cart": cleaned_cart,
    }


def get_logged_in_user() -> Tuple[Any, int, int]:
    """Return (user_dict, cart_count, wishlist_count) safely for templates."""
    email = session.get("user_email")
    if not email:
        return None, 0, 0
    try:
        user = db.get_user(email)
    except db.DatabaseError:
        return None, 0, 0
    if not user:
        return None, 0, 0
    cart = user.get("cart") or {}
    cart_count = sum(int(q) for q in cart.values() if int(q) > 0)
    wishlist_count = len(user.get("wishlist") or [])
    return user, cart_count, wishlist_count


@app.context_processor
def inject_global_context():
    user, cart_count, wishlist_count = get_logged_in_user()
    return {
        "current_user": user,
        "cart_count": cart_count,
        "wishlist_count": wishlist_count,
        "categories": Config.CATEGORIES,
        "is_admin": bool(session.get("is_admin")),
        "current_year": datetime.now().year,
    }


# ---------------------------------------------------------------------------
# Auth Decorators
# ---------------------------------------------------------------------------

def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("user_email"):
            flash("Please log in to access your bridal jewellery account.", "warning")
            return redirect(url_for("login", next=request.path))
        return view_func(*args, **kwargs)

    return wrapped


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Administrator authentication is required to access this portal.", "danger")
            return redirect(url_for("admin_login"))
        return view_func(*args, **kwargs)

    return wrapped


# ---------------------------------------------------------------------------
# Public Storefront Routes
# ---------------------------------------------------------------------------

@app.route("/health")
def health():
    """Lightweight health check endpoint for EC2 load balancers."""
    return {"status": "ok", "service": "Sri Anandha Jewellers"}, 200


@app.route("/")
def index():
    """Home page with hero banner, featured jewellery, categories, and quiz promo."""
    featured_products: List[Dict[str, Any]] = []
    special_collections: List[Dict[str, Any]] = []
    try:
        all_products = db.list_products()
        featured_products = all_products[:4]
        special_ids = {"SAJ-SET-001", "SAJ-HRM-001", "SAJ-VDD-001", "SAJ-KAS-001"}
        special_collections = [p for p in all_products if p.get("product_id") in special_ids]
        if len(special_collections) < 4:
            special_collections = all_products[4:8]
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    category_highlights = [
        {"name": "Temple Jewellery", "subtitle": "Chola-inspired divine motifs", "image": "/static/images/temple_necklace.jpg"},
        {"name": "Bridal Haram", "subtitle": "Grand layered wedding harams", "image": "/static/images/bridal_haram.jpg"},
        {"name": "Vaddanam (Waist Belt)", "subtitle": "Regal Kanjeevaram waist belts", "image": "/static/images/vaddanam_belt.jpg"},
        {"name": "Kasu Mala", "subtitle": "Auspicious Lakshmi coin garlands", "image": "/static/images/kasu_mala.svg"},
        {"name": "Jhumkas", "subtitle": "Bell-shaped pearl & Kemp drops", "image": "/static/images/bridal_jhumkas.jpg"},
        {"name": "Bridal Sets", "subtitle": "Complete Muhurtham trousseau", "image": "/static/images/bridal_set.jpg"},
    ]

    return render_template(
        "index.html",
        featured_products=featured_products,
        special_collections=special_collections,
        category_highlights=category_highlights,
    )


@app.route("/collections")
def collections():
    """Browse jewellery collections with search, category filtering, and price sorting."""
    selected_category = request.args.get("category", "All").strip() or "All"
    search_query = request.args.get("q", "").strip()
    sort_by = request.args.get("sort", "default").strip()
    if sort_by not in ("default", "price_asc", "price_desc"):
        sort_by = "default"

    products: List[Dict[str, Any]] = []
    try:
        products = db.list_products(
            category=selected_category,
            search=search_query,
            sort_by=sort_by,
        )
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    wishlist_ids = set()
    if session.get("user_email"):
        try:
            user = db.get_user(session["user_email"])
            if user:
                wishlist_ids = set(user.get("wishlist") or [])
        except db.DatabaseError:
            pass

    return render_template(
        "collections.html",
        products=products,
        selected_category=selected_category,
        search_query=search_query,
        sort_by=sort_by,
        wishlist_ids=wishlist_ids,
    )


@app.route("/product/<product_id>")
def product_detail(product_id: str):
    """Display full product details and related jewellery."""
    try:
        product = db.get_product(product_id)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("collections"))

    if not product:
        flash("The requested jewellery piece was not found.", "warning")
        return redirect(url_for("collections"))

    related_products: List[Dict[str, Any]] = []
    try:
        all_products = db.list_products()
        same_cat = [
            p for p in all_products
            if p.get("category") == product.get("category") and p.get("product_id") != product_id
        ]
        others = [
            p for p in all_products
            if p.get("product_id") != product_id and p not in same_cat
        ]
        related_products = (same_cat + others)[:4]
    except db.DatabaseError:
        pass

    in_wishlist = False
    if session.get("user_email"):
        try:
            user = db.get_user(session["user_email"])
            if user and product_id in (user.get("wishlist") or []):
                in_wishlist = True
        except db.DatabaseError:
            pass

    return render_template(
        "product_detail.html",
        product=product,
        related_products=related_products,
        in_wishlist=in_wishlist,
    )


# ---------------------------------------------------------------------------
# User Authentication Routes
# ---------------------------------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new customer in DynamoDB with email validation and hashed password."""
    if session.get("user_email"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if len(name) < 2:
            flash("Please enter your full name (at least 2 characters).", "danger")
            return render_template("register.html", form_name=name, form_email=email)

        if not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.", "danger")
            return render_template("register.html", form_name=name, form_email=email)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html", form_name=name, form_email=email)

        if password != confirm_password:
            flash("Passwords do not match. Please verify and try again.", "danger")
            return render_template("register.html", form_name=name, form_email=email)

        try:
            existing = db.get_user(email)
            if existing:
                flash("An account with this email already exists. Please log in instead.", "warning")
                return redirect(url_for("login"))

            password_hash = generate_password_hash(password)
            db.create_user(email=email, name=name, password_hash=password_hash)
            session.permanent = True
            session["user_email"] = email
            session["user_name"] = name
            flash(f"Welcome to Sri Anandha Jewellers, {name}! Your bridal account is ready.", "success")
            return redirect(url_for("dashboard"))
        except db.DatabaseError as exc:
            flash(str(exc), "danger")
            return render_template("register.html", form_name=name, form_email=email)

    return render_template("register.html", form_name="", form_email="")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing customer against DynamoDB."""
    if session.get("user_email"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.args.get("next") or request.form.get("next") or ""

        if not EMAIL_REGEX.match(email) or not password:
            flash("Please enter a valid email address and password.", "danger")
            return render_template("login.html", form_email=email)

        try:
            user = db.get_user(email)
            if not user or not check_password_hash(user.get("password_hash", ""), password):
                flash("Invalid email or password. Please try again.", "danger")
                return render_template("login.html", form_email=email)

            session.permanent = True
            session["user_email"] = user["email"]
            session["user_name"] = user["name"]
            flash(f"Welcome back, {user['name']}!", "success")

            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("dashboard"))
        except db.DatabaseError as exc:
            flash(str(exc), "danger")
            return render_template("login.html", form_email=email)

    return render_template("login.html", form_email="")


@app.route("/logout")
def logout():
    """Clear user session and redirect home."""
    session.pop("user_email", None)
    session.pop("user_name", None)
    flash("You have been signed out gracefully.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Wishlist Routes
# ---------------------------------------------------------------------------

@app.route("/wishlist")
@login_required
def wishlist():
    """View saved wishlist jewellery items."""
    try:
        user = db.get_user(session["user_email"])
        wishlist_ids = user.get("wishlist") or [] if user else []
        products = []
        for pid in wishlist_ids:
            prod = db.get_product(pid)
            if prod:
                products.append(prod)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        products = []

    return render_template("wishlist.html", products=products)


@app.route("/wishlist/add/<product_id>", methods=["POST"])
@login_required
def add_to_wishlist(product_id: str):
    """Add a jewellery item to the user's DynamoDB wishlist."""
    try:
        product = db.get_product(product_id)
        if not product:
            flash("Product not found.", "warning")
            return redirect(request.referrer or url_for("collections"))

        user = db.get_user(session["user_email"])
        current_wishlist = list(user.get("wishlist") or [])
        if product_id not in current_wishlist:
            current_wishlist.append(product_id)
            db.update_user_wishlist(session["user_email"], current_wishlist)
            flash(f"Added '{product['name']}' to your Wishlist.", "success")
        else:
            flash(f"'{product['name']}' is already in your Wishlist.", "info")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(request.referrer or url_for("wishlist"))


@app.route("/wishlist/remove/<product_id>", methods=["POST"])
@login_required
def remove_from_wishlist(product_id: str):
    """Remove a jewellery item from the user's DynamoDB wishlist."""
    try:
        user = db.get_user(session["user_email"])
        current_wishlist = [pid for pid in (user.get("wishlist") or []) if pid != product_id]
        db.update_user_wishlist(session["user_email"], current_wishlist)
        flash("Removed item from your Wishlist.", "info")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(request.referrer or url_for("wishlist"))


@app.route("/wishlist/move-to-cart/<product_id>", methods=["POST"])
@login_required
def move_wishlist_to_cart(product_id: str):
    """Move a product from the user's wishlist to their shopping cart."""
    try:
        product = db.get_product(product_id)
        if not product or int(product.get("stock", 0)) <= 0:
            flash("Sorry, this piece is currently out of stock.", "warning")
            return redirect(url_for("wishlist"))

        user = db.get_user(session["user_email"])
        cart = dict(user.get("cart") or {})
        current_qty = int(cart.get(product_id, 0))
        if current_qty + 1 > int(product.get("stock", 0)):
            flash("Maximum available stock is already in your shopping cart.", "warning")
            return redirect(url_for("cart"))

        cart[product_id] = current_qty + 1
        new_wishlist = [pid for pid in (user.get("wishlist") or []) if pid != product_id]
        db.update_user_cart(session["user_email"], cart)
        db.update_user_wishlist(session["user_email"], new_wishlist)
        flash(f"Moved '{product['name']}' to your Shopping Cart.", "success")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("cart"))


# ---------------------------------------------------------------------------
# Shopping Cart Routes
# ---------------------------------------------------------------------------

@app.route("/cart")
@login_required
def cart():
    """Display shopping cart with INR subtotal, coupon discount, and final total."""
    try:
        user = db.get_user(session["user_email"])
        summary = build_cart_summary(user)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        summary = {
            "items": [],
            "total_qty": 0,
            "subtotal": 0,
            "coupon": {},
            "coupon_active": False,
            "discount_percent": 0,
            "discount_amount": 0,
            "final_total": 0,
        }

    return render_template("cart.html", summary=summary)


@app.route("/cart/add/<product_id>", methods=["POST"])
@login_required
def add_to_cart(product_id: str):
    """Add product quantity to the user's DynamoDB cart."""
    try:
        qty = int(request.form.get("quantity", 1))
    except ValueError:
        qty = 1
    qty = max(1, qty)

    try:
        product = db.get_product(product_id)
        if not product:
            flash("Product not found.", "warning")
            return redirect(url_for("collections"))

        stock = int(product.get("stock", 0))
        if stock <= 0:
            flash(f"'{product['name']}' is currently out of stock.", "warning")
            return redirect(request.referrer or url_for("product_detail", product_id=product_id))

        user = db.get_user(session["user_email"])
        user_cart = dict(user.get("cart") or {})
        new_qty = int(user_cart.get(product_id, 0)) + qty
        if new_qty > stock:
            new_qty = stock
            flash(f"Adjusted quantity to available stock ({stock}) for '{product['name']}'.", "warning")
        else:
            flash(f"Added '{product['name']}' to your Shopping Cart.", "success")

        user_cart[product_id] = new_qty
        db.update_user_cart(session["user_email"], user_cart)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(request.referrer or url_for("cart"))


@app.route("/cart/update/<product_id>", methods=["POST"])
@login_required
def update_cart_item(product_id: str):
    """Increase, decrease, or set quantity of a cart item."""
    action = request.form.get("action", "set")
    try:
        user = db.get_user(session["user_email"])
        user_cart = dict(user.get("cart") or {})
        current_qty = int(user_cart.get(product_id, 0))

        if action == "increase":
            new_qty = current_qty + 1
        elif action == "decrease":
            new_qty = current_qty - 1
        else:
            new_qty = int(request.form.get("quantity", current_qty))

        if new_qty <= 0:
            user_cart.pop(product_id, None)
            db.update_user_cart(session["user_email"], user_cart)
            flash("Item removed from your Shopping Cart.", "info")
            return redirect(url_for("cart"))

        product = db.get_product(product_id)
        if not product:
            user_cart.pop(product_id, None)
            db.update_user_cart(session["user_email"], user_cart)
            flash("Product is no longer available and was removed.", "warning")
            return redirect(url_for("cart"))

        stock = int(product.get("stock", 0))
        if new_qty > stock:
            new_qty = stock
            flash(f"Only {stock} unit(s) available in stock for '{product['name']}'.", "warning")

        user_cart[product_id] = new_qty
        db.update_user_cart(session["user_email"], user_cart)
    except (ValueError, db.DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("cart"))


@app.route("/cart/remove/<product_id>", methods=["POST"])
@login_required
def remove_from_cart(product_id: str):
    """Remove an item from the user's DynamoDB cart."""
    try:
        user = db.get_user(session["user_email"])
        user_cart = dict(user.get("cart") or {})
        if product_id in user_cart:
            user_cart.pop(product_id, None)
            db.update_user_cart(session["user_email"], user_cart)
            flash("Item removed from your Shopping Cart.", "info")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("cart"))


# ---------------------------------------------------------------------------
# Jewellery Heritage Quiz & BRIDE10 Coupon Routes
# ---------------------------------------------------------------------------

@app.route("/quiz", methods=["GET", "POST"])
@login_required
def quiz():
    """10-question South Indian wedding jewellery quiz awarding BRIDE10 (10% off) for >= 7/10."""
    try:
        user = db.get_user(session["user_email"])
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("dashboard"))

    result = None

    if request.method == "POST":
        answers: Dict[str, int] = {}
        missing = []
        for q in QUIZ_QUESTIONS:
            raw = request.form.get(q["id"])
            if raw is None or not raw.isdigit():
                missing.append(q["id"])
            else:
                answers[q["id"]] = int(raw)

        if missing:
            flash("Please answer all 10 questions before submitting the Jewellery Quiz.", "warning")
            return render_template(
                "quiz.html",
                questions=QUIZ_QUESTIONS,
                user=user,
                selected_answers=answers,
                result=None,
            )

        score = 0
        breakdown = []
        for q in QUIZ_QUESTIONS:
            chosen = answers[q["id"]]
            is_correct = chosen == q["answer"]
            if is_correct:
                score += 1
            breakdown.append(
                {
                    "question": q["question"],
                    "topic": q["topic"],
                    "chosen_text": q["options"][chosen] if 0 <= chosen < 4 else "Invalid",
                    "correct_text": q["options"][q["answer"]],
                    "is_correct": is_correct,
                    "explanation": q["explanation"],
                }
            )

        passed = score >= Config.QUIZ_PASS_SCORE
        existing_coupon = user.get("coupon") or {}
        coupon_status = existing_coupon.get("status")
        coupon_code = existing_coupon.get("code")
        coupon_message = ""
        newly_awarded = False

        try:
            if passed:
                if coupon_code == Config.COUPON_CODE and coupon_status == "active":
                    db.update_user_quiz_and_coupon(session["user_email"], score, coupon=None)
                    coupon_message = (
                        f"You already hold an active {Config.COUPON_CODE} (10% OFF) coupon in your profile. "
                        "Duplicate active coupons are not issued."
                    )
                elif coupon_code == Config.COUPON_CODE and coupon_status == "used":
                    db.update_user_quiz_and_coupon(session["user_email"], score, coupon=None)
                    coupon_message = (
                        f"Your {Config.COUPON_CODE} bridal quiz reward has already been redeemed on a previous order."
                    )
                else:
                    new_coupon = {
                        "code": Config.COUPON_CODE,
                        "discount_percent": Config.COUPON_DISCOUNT_PERCENT,
                        "status": "active",
                        "earned_at": datetime.now(timezone.utc).isoformat(),
                    }
                    db.update_user_quiz_and_coupon(session["user_email"], score, coupon=new_coupon)
                    newly_awarded = True
                    coupon_message = (
                        f"Congratulations! Coupon {Config.COUPON_CODE} (10% OFF) has been unlocked "
                        "and automatically linked to your shopping cart."
                    )
            else:
                db.update_user_quiz_and_coupon(session["user_email"], score, coupon=None)
                coupon_message = (
                    f"Score at least {Config.QUIZ_PASS_SCORE}/10 to unlock your exclusive "
                    f"{Config.COUPON_CODE} 10% bridal discount. You may retake the quiz anytime!"
                )
            user = db.get_user(session["user_email"])
        except db.DatabaseError as exc:
            flash(str(exc), "danger")

        result = {
            "score": score,
            "total": len(QUIZ_QUESTIONS),
            "passed": passed,
            "newly_awarded": newly_awarded,
            "coupon_message": coupon_message,
            "breakdown": breakdown,
        }

    return render_template(
        "quiz.html",
        questions=QUIZ_QUESTIONS,
        user=user,
        selected_answers={},
        result=result,
    )


# ---------------------------------------------------------------------------
# User Dashboard & Checkout Routes
# ---------------------------------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    """Customer profile dashboard showing wishlist, cart, orders, quiz score, and BRIDE10 coupon."""
    try:
        user = db.get_user(session["user_email"])
        orders = db.get_orders_by_email(session["user_email"])
        summary = build_cart_summary(user)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        user = {"name": session.get("user_name", "Customer"), "email": session.get("user_email")}
        orders = []
        summary = {"total_qty": 0}

    return render_template(
        "dashboard.html",
        user=user,
        orders=orders,
        cart_summary=summary,
    )


@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    """Demonstration checkout validating address, saving order in DynamoDB, clearing cart, and marking coupon used."""
    try:
        user = db.get_user(session["user_email"])
        summary = build_cart_summary(user)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("cart"))

    if not summary["items"]:
        flash("Your shopping cart is empty. Add jewellery before proceeding to checkout.", "warning")
        return redirect(url_for("collections"))

    if request.method == "POST":
        customer_name = request.form.get("customer_name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()

        if len(customer_name) < 2:
            flash("Please enter a valid delivery recipient name.", "danger")
            return render_template("checkout.html", summary=summary, user=user, form=request.form)

        if not PHONE_REGEX.match(phone):
            flash("Please enter a valid 10-digit Indian mobile number (e.g. 9876543210).", "danger")
            return render_template("checkout.html", summary=summary, user=user, form=request.form)

        if len(address) < 10:
            flash("Please enter a complete delivery address including city and PIN code.", "danger")
            return render_template("checkout.html", summary=summary, user=user, form=request.form)

        for entry in summary["items"]:
            if not entry["in_stock"]:
                flash(
                    f"Insufficient stock for '{entry['product']['name']}'. "
                    f"Available: {entry['available_stock']}.",
                    "danger",
                )
                return redirect(url_for("cart"))

        # Decrement stock in JewelryProducts with rollback if a subsequent item fails
        decremented: List[Tuple[str, int]] = []
        try:
            for entry in summary["items"]:
                pid = entry["product"]["product_id"]
                qty = entry["quantity"]
                db.decrement_product_stock(pid, qty)
                decremented.append((pid, qty))
        except db.DatabaseError as exc:
            for pid, qty in decremented:
                try:
                    prod = db.get_product(pid)
                    if prod:
                        db.update_product_stock(pid, int(prod.get("stock", 0)) + qty)
                except db.DatabaseError:
                    pass
            flash(str(exc), "danger")
            return redirect(url_for("cart"))

        order_id = f"SAJ-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        order_items = [
            {
                "product_id": entry["product"]["product_id"],
                "name": entry["product"]["name"],
                "category": entry["product"]["category"],
                "price": int(round(float(entry["product"]["price"]))),
                "quantity": entry["quantity"],
                "line_total": entry["line_total"],
                "image_url": entry["product"].get("image_url", ""),
            }
            for entry in summary["items"]
        ]

        order_record = {
            "order_id": order_id,
            "email": user["email"],
            "customer_name": customer_name,
            "phone": phone,
            "address": address,
            "items": order_items,
            "subtotal": summary["subtotal"],
            "discount": summary["discount_amount"],
            "coupon_code": Config.COUPON_CODE if summary["coupon_active"] else "",
            "total": summary["final_total"],
            "status": "Placed",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        try:
            db.create_order(order_record)
            db.update_user_cart(user["email"], {})
            if summary["coupon_active"]:
                db.mark_coupon_used(user["email"], order_id)
        except db.DatabaseError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("cart"))

        flash(f"Order {order_id} placed successfully!", "success")
        return redirect(url_for("order_success", order_id=order_id))

    return render_template("checkout.html", summary=summary, user=user, form={})


@app.route("/order-success/<order_id>")
@login_required
def order_success(order_id: str):
    """Display order confirmation details for the customer's placed order."""
    try:
        order = db.get_order(order_id)
    except db.DatabaseError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("dashboard"))

    if not order or order.get("email") != session.get("user_email"):
        flash("Order confirmation could not be found for your account.", "warning")
        return redirect(url_for("dashboard"))

    return render_template("order_success.html", order=order)


# ---------------------------------------------------------------------------
# Admin Portal Routes
# ---------------------------------------------------------------------------

def _verify_admin_credentials(email: str, password: str) -> bool:
    if email.strip().lower() != Config.ADMIN_EMAIL.strip().lower():
        return False
    if Config.ADMIN_PASSWORD_HASH:
        return check_password_hash(Config.ADMIN_PASSWORD_HASH, password)
    return password == Config.ADMIN_PASSWORD


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """Dedicated admin authentication route protected from standard user logins."""
    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if _verify_admin_credentials(email, password):
            session.permanent = True
            session["is_admin"] = True
            session["admin_email"] = email
            flash("Signed in to Sri Anandha Jewellers Admin Console.", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Invalid administrator credentials.", "danger")

    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    session.pop("admin_email", None)
    flash("Signed out of Admin Console.", "info")
    return redirect(url_for("index"))


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    """Admin management console for products, stock, customers, and orders."""
    products: List[Dict[str, Any]] = []
    users: List[Dict[str, Any]] = []
    orders: List[Dict[str, Any]] = []

    try:
        products = db.list_products()
        users = db.list_users()
        orders = db.list_all_orders()
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    total_revenue = sum(int(o.get("total", 0)) for o in orders if o.get("status") != "Cancelled")

    return render_template(
        "admin_dashboard.html",
        products=products,
        users=users,
        orders=orders,
        order_statuses=ORDER_STATUSES,
        total_revenue=total_revenue,
    )


@app.route("/admin/products/add", methods=["POST"])
@admin_required
def admin_add_product():
    """Add a new jewellery product to JewelryProducts."""
    product_id = request.form.get("product_id", "").strip().upper()
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    price_raw = request.form.get("price", "").strip()
    stock_raw = request.form.get("stock", "").strip()
    image_url = request.form.get("image_url", "").strip() or "/static/images/temple_necklace.jpg"
    description = request.form.get("description", "").strip()

    if not product_id or not name or category not in Config.CATEGORIES or not description:
        flash("Please provide valid product ID, name, category, and description.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        price = int(round(float(price_raw)))
        stock = int(stock_raw)
        if price <= 0 or stock < 0:
            raise ValueError("Invalid price or stock.")
    except ValueError:
        flash("Price must be a positive number and stock must be 0 or greater.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        db.create_product(
            {
                "product_id": product_id,
                "name": name,
                "category": category,
                "price": price,
                "stock": stock,
                "image_url": image_url,
                "description": description,
            }
        )
        flash(f"Product '{name}' ({product_id}) added to catalog.", "success")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/products/edit/<product_id>", methods=["POST"])
@admin_required
def admin_edit_product(product_id: str):
    """Edit an existing jewellery product."""
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    price_raw = request.form.get("price", "").strip()
    stock_raw = request.form.get("stock", "").strip()
    image_url = request.form.get("image_url", "").strip()
    description = request.form.get("description", "").strip()

    if not name or category not in Config.CATEGORIES or not description or not image_url:
        flash("All product fields are required when updating.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        price = int(round(float(price_raw)))
        stock = int(stock_raw)
        if price <= 0 or stock < 0:
            raise ValueError("Invalid numeric values.")
        db.update_product(
            product_id,
            {
                "name": name,
                "category": category,
                "price": price,
                "stock": stock,
                "image_url": image_url,
                "description": description,
            },
        )
        flash(f"Updated '{name}' ({product_id}).", "success")
    except (ValueError, db.DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/products/stock/<product_id>", methods=["POST"])
@admin_required
def admin_update_stock(product_id: str):
    """Quick-update stock quantity for a product."""
    try:
        stock = int(request.form.get("stock", 0))
        if stock < 0:
            raise ValueError("Stock cannot be negative.")
        db.update_product_stock(product_id, stock)
        flash(f"Updated stock for {product_id} to {stock}.", "success")
    except (ValueError, db.DatabaseError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/products/delete/<product_id>", methods=["POST"])
@admin_required
def admin_delete_product(product_id: str):
    """Delete a product from JewelryProducts."""
    try:
        db.delete_product(product_id)
        flash(f"Deleted product {product_id}.", "info")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/orders/status/<order_id>", methods=["POST"])
@admin_required
def admin_update_order_status(order_id: str):
    """Update order fulfillment status in JewelryOrders."""
    status = request.form.get("status", "").strip()
    if status not in ORDER_STATUSES:
        flash("Invalid order status selected.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        db.update_order_status(order_id, status)
        flash(f"Order {order_id} status updated to '{status}'.", "success")
    except db.DatabaseError as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin_dashboard"))


# ---------------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def page_not_found(_error):
    return render_template("404.html"), 404


@app.errorhandler(500)
def internal_server_error(_error):
    logger.exception("Unhandled 500 server error")
    return render_template("500.html"), 500


if __name__ == "__main__":
    # Local Windows/dev entrypoint; use Gunicorn in EC2 production (never debug=True publicly).
    app.run(host=Config.FLASK_HOST, port=Config.FLASK_PORT, debug=Config.FLASK_DEBUG)
