"""Initialize database tables and seed all 72 Sri Anandha Jewellers products.

Supports both Amazon DynamoDB (EC2 IAM Role / AWS CLI / DynamoDB Local) and
automatic local SQLite initialization when running offline on Windows 10.

Usage:
    python scripts/create_tables.py
"""

import os
import sys
from decimal import Decimal

from botocore.exceptions import BotoCoreError, ClientError

# Allow running directly from any working directory
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from catalog import SAMPLE_PRODUCTS  # noqa: E402
from config import Config  # noqa: E402
from dynamodb import get_dynamodb_resource, init_sqlite_db, should_use_sqlite  # noqa: E402


def ensure_table(dynamodb, table_name: str, partition_key: str):
    client = dynamodb.meta.client
    try:
        client.describe_table(TableName=table_name)
        print(f"[OK] Table '{table_name}' already exists.")
        return dynamodb.Table(table_name)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise

    print(f"[CREATE] Creating table '{table_name}' (PK: {partition_key})...")
    table = dynamodb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": partition_key, "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": partition_key, "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    table.wait_until_exists()
    print(f"[READY] Table '{table_name}' is active.")
    return table


def seed_products(products_table):
    inserted = 0
    for product in SAMPLE_PRODUCTS:
        item = {
            "product_id": product["product_id"],
            "name": product["name"],
            "category": product["category"],
            "price": Decimal(str(product["price"])),
            "description": product["description"],
            "image_url": product["image_url"],
            "stock": Decimal(str(product["stock"])),
        }
        try:
            products_table.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(product_id)",
            )
            inserted += 1
            print(f"  + Seeded {product['product_id']} ({product['name']})")
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                print(f"  = Skipped {product['product_id']} (already exists)")
            else:
                raise
    print(f"[DONE] Seeding complete. {inserted} new products added (catalog size: {len(SAMPLE_PRODUCTS)}).")


def main():
    if should_use_sqlite():
        print(f"[INFO] Initializing local SQLite database at '{Config.SQLITE_DB_PATH}'...")
        init_sqlite_db(seed=True)
        print(f"[DONE] SQLite tables ready and {len(SAMPLE_PRODUCTS)} products seeded (duplicates skipped).")
        return

    endpoint = Config.DYNAMODB_ENDPOINT_URL or f"AWS DynamoDB ({Config.AWS_REGION})"
    print(f"[INFO] Connecting to {endpoint}...")
    try:
        dynamodb = get_dynamodb_resource()
        ensure_table(dynamodb, Config.USERS_TABLE, "email")
        products_table = ensure_table(dynamodb, Config.PRODUCTS_TABLE, "product_id")
        ensure_table(dynamodb, Config.ORDERS_TABLE, "order_id")
        seed_products(products_table)
    except (ClientError, BotoCoreError) as exc:
        print(f"[ERROR] DynamoDB operation failed: {exc}")
        if Config.DYNAMODB_ENDPOINT_URL:
            print(
                f"Make sure DynamoDB Local is running at '{Config.DYNAMODB_ENDPOINT_URL}' "
                "(e.g. Docker: docker run -p 8000:8000 amazon/dynamodb-local)."
            )
        else:
            print(
                "Ensure your EC2 IAM Role or local AWS credentials "
                f"and AWS_REGION='{Config.AWS_REGION}' are configured."
            )
        sys.exit(1)


if __name__ == "__main__":
    main()
