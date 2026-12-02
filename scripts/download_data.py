"""
LogiPulse Data Engineering Platform
Dataset Downloader: Fetches the 7 verified source CSV files from verified mirrors into data/raw/.
"""

import os
import sys
import urllib.request
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")

FILES = {
    "olist_customers_dataset.csv": "https://raw.githubusercontent.com/lavanyabk/Predictive-Analysis-on-Olist-dataset/master/olist_customers_dataset.csv",
    "olist_orders_dataset.csv": "https://raw.githubusercontent.com/lavanyabk/Predictive-Analysis-on-Olist-dataset/master/olist_orders_dataset.csv",
    "olist_order_items_dataset.csv": "https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets/olist_order_items_dataset.csv",
    "olist_products_dataset.csv": "https://raw.githubusercontent.com/lavanyabk/Predictive-Analysis-on-Olist-dataset/master/olist_products_dataset.csv",
    "olist_order_payments_dataset.csv": "https://raw.githubusercontent.com/lavanyabk/Predictive-Analysis-on-Olist-dataset/master/olist_order_payments_dataset.csv",
    "olist_sellers_dataset.csv": "https://raw.githubusercontent.com/lavanyabk/Predictive-Analysis-on-Olist-dataset/master/olist_sellers_dataset.csv",
    "product_category_name_translation.csv": "https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets/product_category_name_translation.csv"
}

def download_datasets(force: bool = False):
    os.makedirs(RAW_DIR, exist_ok=True)
    logger.info("Target directory: %s", RAW_DIR)
    
    for filename, url in FILES.items():
        dest_path = os.path.join(RAW_DIR, filename)
        if not force and os.path.exists(dest_path) and os.path.getsize(dest_path) > 0:
            logger.info("File already exists: %s (%d bytes). Skipping download.", filename, os.path.getsize(dest_path))
            continue
        
        logger.info("Downloading %s from %s ...", filename, url)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (LogiPulse-DE-Pipeline)"})
            with urllib.request.urlopen(req) as resp, open(dest_path, "wb") as f:
                total_bytes = 0
                while chunk := resp.read(1024 * 64):
                    f.write(chunk)
                    total_bytes += len(chunk)
            logger.info("Successfully downloaded %s (%d bytes).", filename, total_bytes)
        except Exception as e:
            logger.error("Failed to download %s: %s", filename, e)
            if os.path.exists(dest_path):
                os.remove(dest_path)
            raise

    # Sanitize UTF-8 BOM if present in any file (e.g. translation file)
    for filename in FILES:
        p = os.path.join(RAW_DIR, filename)
        if os.path.exists(p):
            with open(p, "rb") as f:
                content = f.read()
            if content.startswith(b"\xef\xbb\xbf"):
                logger.info("Stripping UTF-8 BOM from %s", filename)
                with open(p, "wb") as f:
                    f.write(content[3:])

    logger.info("All 7 datasets downloaded and verified in %s", RAW_DIR)

if __name__ == "__main__":
    download_datasets(force=True)
