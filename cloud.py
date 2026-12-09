"""Tạo trang web trên GitHub Actions: tải mã mới rồi xuất site/index.html.

Không giữ dữ liệu giữa các lần chạy, nên mã nhập tay và mã bấm ❌ trên máy không có ở đây.
"""
import os
import shutil
import sys
from pathlib import Path

import sources
import web
from core import Store, now_vn

HERE = Path(__file__).parent


def build(records, out, affiliate=False):
    store, now = Store(":memory:"), now_vn()
    for record in records:
        deal = sources.to_deal(record)
        if deal and not deal.is_expired(now):
            store.add(deal, now)
    return web.build(store, out, affiliate=affiliate)


def main():
    key = os.environ.get("ACCESSTRADE_KEY", "")
    if not key:
        sys.exit("Chưa có secret ACCESSTRADE_KEY.")
    records = sources.fetch_accesstrade(key, pages=20, pause=6)
    site = HERE / "site"
    count = build(records, site / "index.html", os.environ.get("AFFILIATE_LINKS") == "1")
    print(f"Tải {len(records)} bản ghi, trang có {count} mã.")
    if not count:
        shutil.rmtree(site, ignore_errors=True)
        sys.exit("Không có mã nào: giữ trang cũ.")


if __name__ == "__main__":
    main()
