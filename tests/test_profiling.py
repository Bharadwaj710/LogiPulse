"""
LogiPulse Pytest Suite: Dataset Profiling, Keys, & Referential Integrity
Validates primary-key uniqueness, composite keys, duplicate counts, and referential links.
"""

import os
import pandas as pd
import pytest

RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")

@pytest.fixture(scope="module")
def datasets():
    files = {
        "customers": "olist_customers_dataset.csv",
        "orders": "olist_orders_dataset.csv",
        "order_items": "olist_order_items_dataset.csv",
        "products": "olist_products_dataset.csv",
        "payments": "olist_order_payments_dataset.csv",
        "sellers": "olist_sellers_dataset.csv",
        "translations": "product_category_name_translation.csv"
    }
    dfs = {}
    for key, fname in files.items():
        p = os.path.join(RAW_DIR, fname)
        assert os.path.exists(p), f"Missing source dataset: {fname}"
        dfs[key] = pd.read_csv(p)
    return dfs

def test_zero_complete_row_duplicates(datasets):
    """Verify that none of the 7 source datasets contain complete duplicate rows."""
    for name, df in datasets.items():
        dup_count = df.duplicated().sum()
        assert dup_count == 0, f"Found {dup_count} duplicate rows in {name} dataset!"

def test_customer_id_unique_and_recurring_customers(datasets):
    """
    Verify customer_id is strictly unique (grain of dim_customer)
    and customer_unique_id identifies repeat buyers.
    """
    df = datasets["customers"]
    assert df["customer_id"].is_unique, "customer_id is not unique in customers dataset!"
    distinct_unique_customers = df["customer_unique_id"].nunique()
    total_customers = len(df)
    assert total_customers > distinct_unique_customers, "No recurring customers found!"
    assert total_customers - distinct_unique_customers == 3345, "Repeat buyer count mismatch!"

def test_orders_primary_key_uniqueness(datasets):
    """Verify order_id is strictly unique in orders dataset."""
    df = datasets["orders"]
    assert df["order_id"].is_unique, "order_id is not unique in orders dataset!"
    assert len(df) == 99441, f"Expected 99,441 orders, got {len(df)}"

def test_order_items_composite_primary_key(datasets):
    """Verify (order_id, order_item_id) composite key is strictly unique."""
    df = datasets["order_items"]
    dups = df.duplicated(subset=["order_id", "order_item_id"]).sum()
    assert dups == 0, f"Found {dups} duplicate (order_id, order_item_id) pairs!"
    assert len(df) == 112650, f"Expected 112,650 order items, got {len(df)}"

def test_payments_composite_primary_key(datasets):
    """Verify (order_id, payment_sequential) composite key is strictly unique."""
    df = datasets["payments"]
    dups = df.duplicated(subset=["order_id", "payment_sequential"]).sum()
    assert dups == 0, f"Found {dups} duplicate (order_id, payment_sequential) pairs!"
    assert len(df) == 103886, f"Expected 103,886 payments, got {len(df)}"

def test_products_primary_key_uniqueness(datasets):
    """Verify product_id is strictly unique in products dataset."""
    df = datasets["products"]
    assert df["product_id"].is_unique, "product_id is not unique in products dataset!"
    assert len(df) == 32951, f"Expected 32,951 products, got {len(df)}"

def test_sellers_primary_key_uniqueness(datasets):
    """Verify seller_id is strictly unique in sellers dataset."""
    df = datasets["sellers"]
    assert df["seller_id"].is_unique, "seller_id is not unique in sellers dataset!"
    assert len(df) == 3095, f"Expected 3,095 sellers, got {len(df)}"

def test_translations_primary_key_uniqueness(datasets):
    """Verify product_category_name is strictly unique in translations dataset."""
    df = datasets["translations"]
    assert df["product_category_name"].is_unique, "product_category_name is not unique in translations!"
    assert len(df) == 71, f"Expected 71 category translations, got {len(df)}"

def test_referential_integrity_orders_to_customers(datasets):
    """Verify all customer_id values in orders exist in customers dataset."""
    orders = datasets["orders"]
    customers = datasets["customers"]
    orphans = set(orders["customer_id"]) - set(customers["customer_id"])
    assert len(orphans) == 0, f"Found {len(orphans)} orphan customer_ids in orders!"

def test_referential_integrity_order_items_to_parents(datasets):
    """Verify foreign keys in order_items resolve to orders, products, and sellers."""
    items = datasets["order_items"]
    orders = datasets["orders"]
    products = datasets["products"]
    sellers = datasets["sellers"]

    orphan_orders = set(items["order_id"]) - set(orders["order_id"])
    assert len(orphan_orders) == 0, f"Found {len(orphan_orders)} orphan orders in order_items!"

    orphan_prods = set(items["product_id"]) - set(products["product_id"])
    assert len(orphan_prods) == 0, f"Found {len(orphan_prods)} orphan products in order_items!"

    orphan_sellers = set(items["seller_id"]) - set(sellers["seller_id"])
    assert len(orphan_sellers) == 0, f"Found {len(orphan_sellers)} orphan sellers in order_items!"

def test_referential_integrity_payments_to_orders(datasets):
    """Verify all order_ids in payments exist in orders dataset."""
    payments = datasets["payments"]
    orders = datasets["orders"]
    orphans = set(payments["order_id"]) - set(orders["order_id"])
    assert len(orphans) == 0, f"Found {len(orphans)} orphan orders in payments!"

def test_mandatory_fields_have_no_nulls(datasets):
    """Verify mandatory primary and foreign key columns contain 0 null values."""
    assert datasets["customers"]["customer_id"].isna().sum() == 0
    assert datasets["orders"]["order_id"].isna().sum() == 0
    assert datasets["order_items"]["order_id"].isna().sum() == 0
    assert datasets["order_items"]["order_item_id"].isna().sum() == 0
    assert datasets["products"]["product_id"].isna().sum() == 0
    assert datasets["payments"]["order_id"].isna().sum() == 0
    assert datasets["sellers"]["seller_id"].isna().sum() == 0

