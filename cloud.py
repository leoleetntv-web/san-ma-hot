"""Tạo trang web trên GitHub Actions: tải mã mới rồi xuất site/index.html.

Hai chế độ (biến FETCH_MODE):
  full   lấy toàn bộ khuyến mãi, chậm (nhiều phút), chạy theo lịch
  quick  lấy 1.000 bản ghi đầu rồi gộp vào kho của lượt full gần nhất, cho nút "Cập nhật"

Kho nằm ở data/records.json (GitHub cache). Mã nhập tay và mã bấm ❌ trên máy không có ở đây.
"""
import json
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


FULL_PAGES = 150  # trần an toàn: 15.000 bản ghi


def merge(old, new, complete, today):
    """Lượt full đi hết nguồn thì thay kho; còn lại gộp theo id, bản mới đè bản cũ."""
    records = {} if complete else {r.get("id"): r for r in old}
    records.update({r.get("id"): r for r in new})
    return [r for r in records.values() if not r.get("end_time") or str(r["end_time"])[:10] >= today]


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def main():
    key = os.environ.get("ACCESSTRADE_KEY", "")
    if not key:
        sys.exit("Chưa có secret ACCESSTRADE_KEY.")
    full = os.environ.get("FETCH_MODE") == "full"
    pages = FULL_PAGES if full else 10
    fetched = sources.fetch_accesstrade(key, pages=pages)
    complete = full and len(fetched) % 100 != 0  # trang cuối thiếu: đã hết nguồn
    cache = HERE / "data" / "records.json"
    records = merge(load(cache), fetched, complete, now_vn().date().isoformat())
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    print(f"Chế độ {'full' if full else 'quick'}: tải {len(fetched)}, kho {len(records)}, đi hết nguồn: {complete}")
    site = HERE / "site"
    count = build(records, site / "index.html", os.environ.get("AFFILIATE_LINKS") == "1")
    print(f"Trang có {count} mã.")
    if not count:
        shutil.rmtree(site, ignore_errors=True)
        sys.exit("Không có mã nào: giữ trang cũ.")


if __name__ == "__main__":
    main()
