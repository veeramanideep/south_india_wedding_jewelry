import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Application configuration loaded from environment variables."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-this-secret-key-in-production")
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"

    # Local Flask server settings (used by `python app.py` on Windows/local dev)
    FLASK_HOST = os.environ.get("FLASK_HOST", "127.0.0.1")
    FLASK_PORT = int(os.environ.get("FLASK_PORT", "5000"))
    FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"

    # AWS & DynamoDB configuration (uses EC2 IAM Instance Role automatically via boto3)
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")
    DYNAMODB_ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "").strip() or None
    USERS_TABLE = os.environ.get("DYNAMODB_USERS_TABLE", "JewelryUsers")
    PRODUCTS_TABLE = os.environ.get("DYNAMODB_PRODUCTS_TABLE", "JewelryProducts")
    ORDERS_TABLE = os.environ.get("DYNAMODB_ORDERS_TABLE", "JewelryOrders")

    # Local SQLite fallback ('auto' uses SQLite only when no AWS creds & no DYNAMODB_ENDPOINT_URL)
    USE_LOCAL_SQLITE = os.environ.get("USE_LOCAL_SQLITE", "auto").strip().lower()
    SQLITE_DB_PATH = os.environ.get("SQLITE_DB_PATH") or os.path.join(BASE_DIR, "local_jewelry.db")

    # Admin configuration (set strong credentials in production environment)
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@srianandhajewellers.com")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AnandhaAdmin@2026")
    ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")

    # Store business rules
    QUIZ_PASS_SCORE = 7
    COUPON_CODE = "BRIDE10"
    COUPON_DISCOUNT_PERCENT = 10

    CATEGORIES = [
        "Temple Jewellery",
        "Gold Necklaces",
        "Bridal Haram",
        "Antique Jewellery",
        "Jhumkas",
        "Bangles",
        "Vaddanam (Waist Belt)",
        "Maang Tikka",
        "Bridal Sets",
        "Kasu Mala",
        "Earrings",
        "Traditional Chains",
    ]
