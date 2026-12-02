"""
LogiPulse Data Engineering Platform
Dataset Profiler: Exhaustive data profiling across all 7 source CSV files.
Computes row counts, column metrics, null distribution, duplicates,
primary key candidate uniqueness, and foreign key referential integrity.
"""

import os
import json
import pandas as pd

RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")

FILES = [
    "olist_customers_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_products_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv"
]

def profile_all():
    summary = {}
    dfs = {}

    print("=" * 80)
    print("LOGIPULSE DATASET PROFILING ENGINE")
    print("=" * 80)

    for fname in FILES:
        fpath = os.path.join(RAW_DIR, fname)
        if not os.path.exists(fpath):
            print(f"ERROR: Missing file {fname}")
            return
        
        file_size_mb = round(os.path.getsize(fpath) / (1024 * 1024), 2)
        df = pd.read_csv(fpath)
        dfs[fname] = df
        
        row_count = len(df)
        col_count = len(df.columns)
        dup_rows = int(df.duplicated().sum())

        col_profiles = {}
        for col in df.columns:
            null_count = int(df[col].isna().sum())
            null_pct = round((null_count / row_count) * 100, 2)
            n_unique = int(df[col].nunique())
            col_profiles[col] = {
                "dtype": str(df[col].dtype),
                "null_count": null_count,
                "null_pct": null_pct,
                "unique_values": n_unique,
                "sample_val": str(df[col].dropna().iloc[0]) if not df[col].dropna().empty else None
            }

        summary[fname] = {
            "size_mb": file_size_mb,
            "row_count": row_count,
            "col_count": col_count,
            "duplicate_rows": dup_rows,
            "columns": col_profiles
        }

        print(f"\n[FILE] {fname}")
        print(f"  Rows: {row_count:,} | Cols: {col_count} | Size: {file_size_mb} MB | Complete Duplicates: {dup_rows}")
        for c, p in col_profiles.items():
            null_info = f"Nulls: {p['null_count']:,} ({p['null_pct']}%)" if p['null_count'] > 0 else "No Nulls"
            print(f"    - {c} ({p['dtype']}): Unique={p['unique_values']:,} | {null_info} | Sample: {p['sample_val']}")

    # Key candidate profiling
    print("\n" + "=" * 80)
    print("PRIMARY KEY CANDIDATE UNIQUENESS PROFILING")
    print("=" * 80)

    # 1. Customers
    cust_df = dfs["olist_customers_dataset.csv"]
    c_pk_unique = cust_df["customer_id"].is_unique
    c_uniq_count = cust_df["customer_unique_id"].nunique()
    print(f"Customers -> 'customer_id' is UNIQUE: {c_pk_unique} (Count: {len(cust_df):,})")
    print(f"Customers -> 'customer_unique_id' distinct: {c_uniq_count:,} (Repeat buyers: {len(cust_df) - c_uniq_count:,})")

    # 2. Orders
    ord_df = dfs["olist_orders_dataset.csv"]
    o_pk_unique = ord_df["order_id"].is_unique
    print(f"Orders -> 'order_id' is UNIQUE: {o_pk_unique} (Count: {len(ord_df):,})")

    # 3. Order Items
    items_df = dfs["olist_order_items_dataset.csv"]
    item_pk_unique = not items_df.duplicated(subset=["order_id", "order_item_id"]).any()
    print(f"Order Items -> ('order_id', 'order_item_id') composite is UNIQUE: {item_pk_unique} (Count: {len(items_df):,})")

    # 4. Products
    prod_df = dfs["olist_products_dataset.csv"]
    p_pk_unique = prod_df["product_id"].is_unique
    print(f"Products -> 'product_id' is UNIQUE: {p_pk_unique} (Count: {len(prod_df):,})")

    # 5. Payments
    pay_df = dfs["olist_order_payments_dataset.csv"]
    pay_pk_unique = not pay_df.duplicated(subset=["order_id", "payment_sequential"]).any()
    print(f"Payments -> ('order_id', 'payment_sequential') composite is UNIQUE: {pay_pk_unique} (Count: {len(pay_df):,})")

    # 6. Sellers
    sel_df = dfs["olist_sellers_dataset.csv"]
    s_pk_unique = sel_df["seller_id"].is_unique
    print(f"Sellers -> 'seller_id' is UNIQUE: {s_pk_unique} (Count: {len(sel_df):,})")

    # 7. Category Translation
    cat_df = dfs["product_category_name_translation.csv"]
    cat_pk_unique = cat_df["product_category_name"].is_unique
    print(f"Translations -> 'product_category_name' is UNIQUE: {cat_pk_unique} (Count: {len(cat_df):,})")

    # Referential Integrity Checks
    print("\n" + "=" * 80)
    print("REFERENTIAL INTEGRITY CHECKS")
    print("=" * 80)

    # Orders -> Customers
    missing_ord_cust = set(ord_df["customer_id"]) - set(cust_df["customer_id"])
    print(f"Orders -> Customers (customer_id missing in customers): {len(missing_ord_cust):,}")

    # Order Items -> Orders
    missing_items_ord = set(items_df["order_id"]) - set(ord_df["order_id"])
    print(f"Order Items -> Orders (order_id missing in orders): {len(missing_items_ord):,}")

    # Order Items -> Products
    missing_items_prod = set(items_df["product_id"]) - set(prod_df["product_id"])
    print(f"Order Items -> Products (product_id missing in products): {len(missing_items_prod):,}")

    # Order Items -> Sellers
    missing_items_sel = set(items_df["seller_id"]) - set(sel_df["seller_id"])
    print(f"Order Items -> Sellers (seller_id missing in sellers): {len(missing_items_sel):,}")

    # Payments -> Orders
    missing_pay_ord = set(pay_df["order_id"]) - set(ord_df["order_id"])
    print(f"Payments -> Orders (order_id missing in orders): {len(missing_pay_ord):,}")

    # Products -> Translations
    prod_cats = set(prod_df["product_category_name"].dropna())
    trans_cats = set(cat_df["product_category_name"])
    untranslated = prod_cats - trans_cats
    print(f"Products -> Category Translations (categories in products without translation): {len(untranslated)} ({untranslated})")

    # Numeric Range Checks
    print("\n" + "=" * 80)
    print("NUMERIC RANGE & INTEGRITY CHECKS")
    print("=" * 80)
    print(f"Order Items price: min={items_df['price'].min()}, max={items_df['price'].max()}, neg={(items_df['price'] < 0).sum()}")
    print(f"Order Items freight: min={items_df['freight_value'].min()}, max={items_df['freight_value'].max()}, neg={(items_df['freight_value'] < 0).sum()}")
    print(f"Payments value: min={pay_df['payment_value'].min()}, max={pay_df['payment_value'].max()}, neg={(pay_df['payment_value'] < 0).sum()}")
    zero_payments = (pay_df['payment_value'] == 0).sum()
    print(f"Payments value == 0 count: {zero_payments}")

    # Export summary to JSON
    out_json = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "profiling_summary.json")
    with open(out_json, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nProfiling metrics saved to {out_json}")

if __name__ == "__main__":
    profile_all()

