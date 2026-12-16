import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import BotoCoreError, ClientError

from catalog import SAMPLE_PRODUCTS
from config import Config

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Raised when a database operation fails."""


def to_dynamo(value: Any) -> Any:
    """Convert Python floats/numbers recursively into DynamoDB-safe types."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(round(value, 2)))
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, dict):
        return {str(k): to_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_dynamo(item) for item in value]
    return value


def from_dynamo(value: Any) -> Any:
    """Convert DynamoDB Decimal objects recursively into Python ints/floats."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamo(item) for item in value]
    return value


def should_use_sqlite() -> bool:
    """Return True when running in local SQLite development mode."""
    mode = getattr(Config, "USE_LOCAL_SQLITE", "auto")
    if mode in ("true", "1", "yes"):
        return True
    if mode in ("false", "0", "no"):
        return False
    # 'auto': use DynamoDB whenever DYNAMODB_ENDPOINT_URL is set or AWS credentials exist
    if Config.DYNAMODB_ENDPOINT_URL:
        return False
    return boto3.Session().get_credentials() is None


def get_dynamodb_resource():
    """Return a boto3 DynamoDB resource for AWS DynamoDB (IAM role) or DynamoDB Local."""
    kwargs: Dict[str, Any] = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL
        if boto3.Session().get_credentials() is None:
            kwargs["aws_access_key_id"] = "local"
            kwargs["aws_secret_access_key"] = "local"
    return boto3.resource("dynamodb", **kwargs)


def _get_table(table_name: str):
    return get_dynamodb_resource().Table(table_name)


# ---------------------------------------------------------------------------
# Local SQLite Support (auto-initialized & idempotently seeded for offline dev)
# ---------------------------------------------------------------------------

@contextmanager
def _get_sqlite_conn():
    """Yield an auto-closed SQLite connection for deterministic Windows file handling."""
    db_path = Config.SQLITE_DB_PATH
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_sqlite_db(seed: bool = True) -> None:
    """Create SQLite tables mirroring DynamoDB schema and seed catalog without duplicates."""
    with _get_sqlite_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS JewelryUsers (
                email TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                wishlist TEXT NOT NULL DEFAULT '[]',
                cart TEXT NOT NULL DEFAULT '{}',
                coupon TEXT NOT NULL DEFAULT '{}',
                quiz_score INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS JewelryProducts (
                product_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price INTEGER NOT NULL,
                description TEXT NOT NULL,
                image_url TEXT NOT NULL,
                stock INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS JewelryOrders (
                order_id TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                address TEXT NOT NULL,
                items TEXT NOT NULL,
                subtotal INTEGER NOT NULL,
                discount INTEGER NOT NULL,
                coupon_code TEXT NOT NULL DEFAULT '',
                total INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        if seed:
            for p in SAMPLE_PRODUCTS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO JewelryProducts
                    (product_id, name, category, price, description, image_url, stock)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["product_id"],
                        p["name"],
                        p["category"],
                        int(p["price"]),
                        p["description"],
                        p["image_url"],
                        int(p["stock"]),
                    ),
                )
        conn.commit()


def _sqlite_row_to_user(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {
        "email": row["email"],
        "name": row["name"],
        "password_hash": row["password_hash"],
        "wishlist": json.loads(row["wishlist"] or "[]"),
        "cart": json.loads(row["cart"] or "{}"),
        "coupon": json.loads(row["coupon"] or "{}"),
        "quiz_score": row["quiz_score"],
        "created_at": row["created_at"],
    }


def _sqlite_row_to_product(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return dict(row)


def _sqlite_row_to_order(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    d = dict(row)
    d["items"] = json.loads(d.get("items") or "[]")
    return d


def _normalize_text(value: Optional[str]) -> str:
    return " ".join((value or "").strip().lower().split())


def _filter_and_sort_products(
    products: List[Dict[str, Any]],
    category: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    norm_cat = _normalize_text(category)
    if norm_cat and norm_cat != "all":
        products = [p for p in products if _normalize_text(p.get("category")) == norm_cat]

    if search:
        q = _normalize_text(search)
        products = [
            p
            for p in products
            if q in _normalize_text(p.get("name"))
            or q in _normalize_text(p.get("category"))
            or q in _normalize_text(p.get("description"))
            or q in _normalize_text(p.get("product_id"))
        ]

    if sort_by == "price_asc":
        products.sort(key=lambda item: (int(item.get("price", 0)), item.get("product_id", "")))
    elif sort_by == "price_desc":
        products.sort(key=lambda item: (-int(item.get("price", 0)), item.get("product_id", "")))
    else:
        products.sort(key=lambda item: item.get("product_id", ""))
    return products


def _scan_all(table, filter_expression=None) -> List[Dict[str, Any]]:
    """Scan all pages of a DynamoDB table safely."""
    items: List[Dict[str, Any]] = []
    scan_kwargs: Dict[str, Any] = {}
    if filter_expression is not None:
        scan_kwargs["FilterExpression"] = filter_expression

    try:
        response = table.scan(**scan_kwargs)
        items.extend(response.get("Items", []))
        while "LastEvaluatedKey" in response:
            scan_kwargs["ExclusiveStartKey"] = response["LastEvaluatedKey"]
            response = table.scan(**scan_kwargs)
            items.extend(response.get("Items", []))
        return [from_dynamo(item) for item in items]
    except (ClientError, BotoCoreError) as exc:
        logger.exception("DynamoDB scan failed on table %s", table.name)
        raise DatabaseError(f"Unable to read records from {table.name}.") from exc


# ---------------------------------------------------------------------------
# Product Operations (JewelryProducts)
# ---------------------------------------------------------------------------

def list_products(
    category: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return all products, filtered by category and search keyword, and sorted."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            rows = conn.execute("SELECT * FROM JewelryProducts").fetchall()
        products = [_sqlite_row_to_product(r) for r in rows if r]
        return _filter_and_sort_products(products, category=category, search=search, sort_by=sort_by)

    table = _get_table(Config.PRODUCTS_TABLE)
    products = _scan_all(table)
    return _filter_and_sort_products(products, category=category, search=search, sort_by=sort_by)


def get_product(product_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a single product by product_id."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM JewelryProducts WHERE product_id = ?",
                (product_id,),
            ).fetchone()
        return _sqlite_row_to_product(row)

    table = _get_table(Config.PRODUCTS_TABLE)
    try:
        response = table.get_item(Key={"product_id": product_id})
        item = response.get("Item")
        return from_dynamo(item) if item else None
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to fetch product %s", product_id)
        raise DatabaseError("Unable to retrieve product details.") from exc


def create_product(product_data: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new jewellery product."""
    clean = {
        "product_id": product_data["product_id"].strip(),
        "name": product_data["name"].strip(),
        "category": product_data["category"].strip(),
        "price": int(round(float(product_data["price"]))),
        "description": product_data["description"].strip(),
        "image_url": product_data["image_url"].strip(),
        "stock": int(product_data["stock"]),
    }

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        try:
            with _get_sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO JewelryProducts
                    (product_id, name, category, price, description, image_url, stock)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean["product_id"],
                        clean["name"],
                        clean["category"],
                        clean["price"],
                        clean["description"],
                        clean["image_url"],
                        clean["stock"],
                    ),
                )
                conn.commit()
            return clean
        except sqlite3.IntegrityError as exc:
            raise DatabaseError(f"Product ID '{clean['product_id']}' already exists.") from exc

    table = _get_table(Config.PRODUCTS_TABLE)
    item = {
        **clean,
        "price": to_dynamo(clean["price"]),
        "stock": to_dynamo(clean["stock"]),
    }
    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(product_id)",
        )
        return from_dynamo(item)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError(f"Product ID '{item['product_id']}' already exists.") from exc
        logger.exception("Failed to create product %s", item["product_id"])
        raise DatabaseError("Unable to add product to DynamoDB.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError creating product")
        raise DatabaseError("Database connection error while creating product.") from exc


def update_product(product_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    """Update product fields in JewelryProducts."""
    clean = {
        "name": updates["name"].strip(),
        "category": updates["category"].strip(),
        "price": int(round(float(updates["price"]))),
        "description": updates["description"].strip(),
        "image_url": updates["image_url"].strip(),
        "stock": int(updates["stock"]),
    }

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            cur = conn.execute(
                """
                UPDATE JewelryProducts
                SET name = ?, category = ?, price = ?, description = ?, image_url = ?, stock = ?
                WHERE product_id = ?
                """,
                (
                    clean["name"],
                    clean["category"],
                    clean["price"],
                    clean["description"],
                    clean["image_url"],
                    clean["stock"],
                    product_id,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise DatabaseError("Product not found.")
        return {"product_id": product_id, **clean}

    table = _get_table(Config.PRODUCTS_TABLE)
    try:
        response = table.update_item(
            Key={"product_id": product_id},
            UpdateExpression=(
                "SET #name = :name, category = :category, price = :price, "
                "description = :description, image_url = :image_url, stock = :stock"
            ),
            ExpressionAttributeNames={"#name": "name"},
            ExpressionAttributeValues={
                ":name": clean["name"],
                ":category": clean["category"],
                ":price": to_dynamo(clean["price"]),
                ":description": clean["description"],
                ":image_url": clean["image_url"],
                ":stock": to_dynamo(clean["stock"]),
            },
            ConditionExpression="attribute_exists(product_id)",
            ReturnValues="ALL_NEW",
        )
        return from_dynamo(response["Attributes"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError("Product not found.") from exc
        logger.exception("Failed to update product %s", product_id)
        raise DatabaseError("Unable to update product.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError updating product %s", product_id)
        raise DatabaseError("Database connection error while updating product.") from exc


def update_product_stock(product_id: str, stock: int) -> None:
    """Update only the stock quantity of a product."""
    new_stock = max(0, int(stock))
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            cur = conn.execute(
                "UPDATE JewelryProducts SET stock = ? WHERE product_id = ?",
                (new_stock, product_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise DatabaseError("Product not found.")
        return

    table = _get_table(Config.PRODUCTS_TABLE)
    try:
        table.update_item(
            Key={"product_id": product_id},
            UpdateExpression="SET stock = :stock",
            ExpressionAttributeValues={":stock": to_dynamo(new_stock)},
            ConditionExpression="attribute_exists(product_id)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError("Product not found.") from exc
        logger.exception("Failed to update stock for %s", product_id)
        raise DatabaseError("Unable to update stock.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError updating stock for %s", product_id)
        raise DatabaseError("Database connection error while updating stock.") from exc


def decrement_product_stock(product_id: str, quantity: int) -> None:
    """Atomically decrement stock if sufficient stock exists."""
    qty_int = int(quantity)
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            cur = conn.execute(
                "UPDATE JewelryProducts SET stock = stock - ? WHERE product_id = ? AND stock >= ?",
                (qty_int, product_id, qty_int),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise DatabaseError(f"Insufficient stock for product {product_id}.")
        return

    table = _get_table(Config.PRODUCTS_TABLE)
    qty = to_dynamo(qty_int)
    try:
        table.update_item(
            Key={"product_id": product_id},
            UpdateExpression="SET stock = stock - :qty",
            ConditionExpression="attribute_exists(product_id) AND stock >= :qty",
            ExpressionAttributeValues={":qty": qty},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError(f"Insufficient stock for product {product_id}.") from exc
        logger.exception("Failed to decrement stock for %s", product_id)
        raise DatabaseError("Unable to reserve stock for your order.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError decrementing stock for %s", product_id)
        raise DatabaseError("Database connection error while updating stock.") from exc


def delete_product(product_id: str) -> None:
    """Delete a product from JewelryProducts."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            cur = conn.execute("DELETE FROM JewelryProducts WHERE product_id = ?", (product_id,))
            conn.commit()
            if cur.rowcount == 0:
                raise DatabaseError("Product does not exist.")
        return

    table = _get_table(Config.PRODUCTS_TABLE)
    try:
        table.delete_item(
            Key={"product_id": product_id},
            ConditionExpression="attribute_exists(product_id)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError("Product does not exist.") from exc
        logger.exception("Failed to delete product %s", product_id)
        raise DatabaseError("Unable to delete product.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError deleting product %s", product_id)
        raise DatabaseError("Database connection error while deleting product.") from exc


# ---------------------------------------------------------------------------
# User Operations (JewelryUsers)
# ---------------------------------------------------------------------------

def get_user(email: str) -> Optional[Dict[str, Any]]:
    """Fetch a user profile by normalized email."""
    normalized_email = email.strip().lower()
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM JewelryUsers WHERE email = ?",
                (normalized_email,),
            ).fetchone()
        return _sqlite_row_to_user(row)

    table = _get_table(Config.USERS_TABLE)
    try:
        response = table.get_item(Key={"email": normalized_email})
        item = response.get("Item")
        return from_dynamo(item) if item else None
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to fetch user %s", normalized_email)
        raise DatabaseError("Unable to retrieve customer profile.") from exc


def create_user(email: str, name: str, password_hash: str) -> Dict[str, Any]:
    """Register a new customer with duplicate prevention."""
    normalized_email = email.strip().lower()
    created_at = datetime.now(timezone.utc).isoformat()
    user_item = {
        "email": normalized_email,
        "name": name.strip(),
        "password_hash": password_hash,
        "wishlist": [],
        "cart": {},
        "coupon": {},
        "quiz_score": None,
        "created_at": created_at,
    }

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        try:
            with _get_sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO JewelryUsers
                    (email, name, password_hash, wishlist, cart, coupon, quiz_score, created_at)
                    VALUES (?, ?, ?, '[]', '{}', '{}', NULL, ?)
                    """,
                    (normalized_email, name.strip(), password_hash, created_at),
                )
                conn.commit()
            return user_item
        except sqlite3.IntegrityError as exc:
            raise DatabaseError("An account with this email already exists.") from exc

    table = _get_table(Config.USERS_TABLE)
    try:
        table.put_item(
            Item=user_item,
            ConditionExpression="attribute_not_exists(email)",
        )
        return from_dynamo(user_item)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError("An account with this email already exists.") from exc
        logger.exception("Failed to create user %s", normalized_email)
        raise DatabaseError("Unable to create account.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError creating user %s", normalized_email)
        raise DatabaseError("Database connection error while registering.") from exc


def list_users() -> List[Dict[str, Any]]:
    """List all registered users (password hashes stripped for safety)."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            rows = conn.execute("SELECT * FROM JewelryUsers ORDER BY created_at DESC").fetchall()
        sanitized = []
        for row in rows:
            u = _sqlite_row_to_user(row)
            if u:
                u.pop("password_hash", None)
                sanitized.append(u)
        return sanitized

    table = _get_table(Config.USERS_TABLE)
    users = _scan_all(table)
    sanitized = []
    for u in users:
        u.pop("password_hash", None)
        sanitized.append(u)
    sanitized.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return sanitized


def update_user_wishlist(email: str, wishlist: List[str]) -> None:
    """Persist user's wishlist product IDs."""
    normalized_email = email.strip().lower()
    deduped = list(dict.fromkeys(wishlist))

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            conn.execute(
                "UPDATE JewelryUsers SET wishlist = ? WHERE email = ?",
                (json.dumps(deduped), normalized_email),
            )
            conn.commit()
        return

    table = _get_table(Config.USERS_TABLE)
    try:
        table.update_item(
            Key={"email": normalized_email},
            UpdateExpression="SET wishlist = :wishlist",
            ExpressionAttributeValues={":wishlist": deduped},
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to update wishlist for %s", normalized_email)
        raise DatabaseError("Unable to save wishlist changes.") from exc


def update_user_cart(email: str, cart: Dict[str, int]) -> None:
    """Persist user's shopping cart {product_id: quantity}."""
    normalized_email = email.strip().lower()
    clean_int_cart = {pid: int(qty) for pid, qty in cart.items() if int(qty) > 0}

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            conn.execute(
                "UPDATE JewelryUsers SET cart = ? WHERE email = ?",
                (json.dumps(clean_int_cart), normalized_email),
            )
            conn.commit()
        return

    table = _get_table(Config.USERS_TABLE)
    clean_cart = {pid: to_dynamo(qty) for pid, qty in clean_int_cart.items()}
    try:
        table.update_item(
            Key={"email": normalized_email},
            UpdateExpression="SET cart = :cart",
            ExpressionAttributeValues={":cart": clean_cart},
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to update cart for %s", normalized_email)
        raise DatabaseError("Unable to save shopping cart.") from exc


def update_user_quiz_and_coupon(
    email: str,
    quiz_score: int,
    coupon: Optional[Dict[str, Any]] = None,
) -> None:
    """Save quiz score and optionally issue a coupon."""
    normalized_email = email.strip().lower()
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            if coupon is not None:
                conn.execute(
                    "UPDATE JewelryUsers SET quiz_score = ?, coupon = ? WHERE email = ?",
                    (int(quiz_score), json.dumps(coupon), normalized_email),
                )
            else:
                conn.execute(
                    "UPDATE JewelryUsers SET quiz_score = ? WHERE email = ?",
                    (int(quiz_score), normalized_email),
                )
            conn.commit()
        return

    table = _get_table(Config.USERS_TABLE)
    try:
        if coupon is not None:
            table.update_item(
                Key={"email": normalized_email},
                UpdateExpression="SET quiz_score = :score, coupon = :coupon",
                ExpressionAttributeValues={
                    ":score": to_dynamo(int(quiz_score)),
                    ":coupon": to_dynamo(coupon),
                },
            )
        else:
            table.update_item(
                Key={"email": normalized_email},
                UpdateExpression="SET quiz_score = :score",
                ExpressionAttributeValues={":score": to_dynamo(int(quiz_score))},
            )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to save quiz result for %s", normalized_email)
        raise DatabaseError("Unable to save quiz result.") from exc


def mark_coupon_used(email: str, order_id: str) -> None:
    """Mark the user's active coupon as used after checkout."""
    normalized_email = email.strip().lower()
    used_at = datetime.now(timezone.utc).isoformat()

    if should_use_sqlite():
        init_sqlite_db(seed=True)
        user = get_user(normalized_email)
        coupon = dict((user or {}).get("coupon") or {})
        coupon["status"] = "used"
        coupon["used_at"] = used_at
        coupon["order_id"] = order_id
        with _get_sqlite_conn() as conn:
            conn.execute(
                "UPDATE JewelryUsers SET coupon = ? WHERE email = ?",
                (json.dumps(coupon), normalized_email),
            )
            conn.commit()
        return

    table = _get_table(Config.USERS_TABLE)
    try:
        table.update_item(
            Key={"email": normalized_email},
            UpdateExpression="SET coupon.#status = :used, coupon.used_at = :used_at, coupon.order_id = :order_id",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":used": "used",
                ":used_at": used_at,
                ":order_id": order_id,
            },
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to mark coupon used for %s", normalized_email)
        raise DatabaseError("Unable to update coupon status.") from exc


# ---------------------------------------------------------------------------
# Order Operations (JewelryOrders)
# ---------------------------------------------------------------------------

def create_order(order_data: Dict[str, Any]) -> Dict[str, Any]:
    """Save a completed order in JewelryOrders."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            conn.execute(
                """
                INSERT INTO JewelryOrders
                (order_id, email, customer_name, phone, address, items, subtotal, discount, coupon_code, total, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_data["order_id"],
                    order_data["email"],
                    order_data["customer_name"],
                    order_data["phone"],
                    order_data["address"],
                    json.dumps(order_data.get("items", [])),
                    int(order_data["subtotal"]),
                    int(order_data["discount"]),
                    order_data.get("coupon_code", ""),
                    int(order_data["total"]),
                    order_data["status"],
                    order_data["created_at"],
                ),
            )
            conn.commit()
        return order_data

    table = _get_table(Config.ORDERS_TABLE)
    item = to_dynamo(order_data)
    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(order_id)",
        )
        return from_dynamo(item)
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to create order %s", order_data.get("order_id"))
        raise DatabaseError("Unable to save your order.") from exc


def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a single order by order_id."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            row = conn.execute(
                "SELECT * FROM JewelryOrders WHERE order_id = ?",
                (order_id,),
            ).fetchone()
        return _sqlite_row_to_order(row)

    table = _get_table(Config.ORDERS_TABLE)
    try:
        response = table.get_item(Key={"order_id": order_id})
        item = response.get("Item")
        return from_dynamo(item) if item else None
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to fetch order %s", order_id)
        raise DatabaseError("Unable to retrieve order details.") from exc


def get_orders_by_email(email: str) -> List[Dict[str, Any]]:
    """Return all orders placed by a specific customer, newest first."""
    normalized_email = email.strip().lower()
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM JewelryOrders WHERE email = ? ORDER BY created_at DESC",
                (normalized_email,),
            ).fetchall()
        return [_sqlite_row_to_order(r) for r in rows if r]

    table = _get_table(Config.ORDERS_TABLE)
    orders = _scan_all(table, filter_expression=Attr("email").eq(normalized_email))
    orders.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return orders


def list_all_orders() -> List[Dict[str, Any]]:
    """Return all customer orders for the admin dashboard, newest first."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            rows = conn.execute("SELECT * FROM JewelryOrders ORDER BY created_at DESC").fetchall()
        return [_sqlite_row_to_order(r) for r in rows if r]

    table = _get_table(Config.ORDERS_TABLE)
    orders = _scan_all(table)
    orders.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return orders


def update_order_status(order_id: str, status: str) -> None:
    """Update order status in JewelryOrders."""
    if should_use_sqlite():
        init_sqlite_db(seed=True)
        with _get_sqlite_conn() as conn:
            cur = conn.execute(
                "UPDATE JewelryOrders SET status = ? WHERE order_id = ?",
                (status, order_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                raise DatabaseError("Order not found.")
        return

    table = _get_table(Config.ORDERS_TABLE)
    try:
        table.update_item(
            Key={"order_id": order_id},
            UpdateExpression="SET #status = :status",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={":status": status},
            ConditionExpression="attribute_exists(order_id)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise DatabaseError("Order not found.") from exc
        logger.exception("Failed to update order status for %s", order_id)
        raise DatabaseError("Unable to update order status.") from exc
    except BotoCoreError as exc:
        logger.exception("BotoCoreError updating order status for %s", order_id)
        raise DatabaseError("Database connection error while updating order.") from exc
