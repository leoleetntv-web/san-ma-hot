"""Xuất trang web tĩnh web/index.html từ các mã còn hạn.

    python web.py     tạo lại trang ngay (bot cũng tự làm việc này khi chạy)
"""
import json
import os
import re
from pathlib import Path

from categories import CATEGORIES, category_of
from core import FOOD_PLATFORMS, PLATFORMS, Store, best_saving, min_order_known, now_vn, score, worth
from links import direct_link
from shop_info import sells
from sources import _when

HERE = Path(__file__).parent
SHOW_FOOD = False  # mục "Giao đồ ăn": tạm ẩn đến khi có nguồn mã; đổi thành True để bật lại


def entry(deal, now, affiliate):
    shop = re.match(r"\[(.*?)\]\s*-", deal.title)
    if deal.percent:
        head = f"Giảm {deal.percent:g}%"
        if deal.max_discount:
            head += f" tối đa {deal.max_discount // 1000:,}k".replace(",", ".")
    elif deal.amount:
        head = f"Giảm {deal.amount // 1000:,}k".replace(",", ".") if deal.amount >= 1000 else f"Giảm {deal.amount}đ"
    else:
        head = deal.promo or "Khuyến mãi"
    return {
        "platform": deal.platform,
        "sells": sells(shop.group(1)) if shop else "",
        "manual": deal.source == "tay",
        "scope": deal.scope,
        "applies": deal.applies,
        "promo": deal.promo,
        "cat": "Giao đồ ăn" if deal.platform in FOOD_PLATFORMS else category_of(shop.group(1) if shop else deal.title),
        "image": deal.image,
        "head": head,
        "shop": (shop.group(1).strip() if shop else deal.title or PLATFORMS[deal.platform]),
        "min": deal.min_order if min_order_known(deal) else None,
        "save": int(best_saving(deal)[0]) if deal.has_value else 0,
        "points": score(deal, now),
        "code": deal.code,
        "link": deal.link if affiliate else direct_link(deal.link),
        "start": deal.start,
        "end": deal.end,
    }


def load_events(path, now):
    """Đọc events.txt: bắt đầu | giờ kết thúc | shop | tên | link. Dòng sai bị bỏ qua và báo ra."""
    events = []
    if not Path(path).exists():
        return events
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            start, until, shop, title, link = ([p.strip() for p in line.split("|")] + [""] * 4)[:5]
            begin = _when(start, now)
            day = start.split()[0]
            end = _when(f"{day} {until}" if until else day, now)
            if end <= begin:
                raise ValueError("giờ kết thúc phải sau giờ bắt đầu")
            if not title:
                raise ValueError("thiếu tên chương trình")
        except (ValueError, IndexError) as error:
            print(f"events.txt dòng {number}: {error}")
            continue
        if end > now.isoformat():
            events.append({"start": begin, "end": end, "until": until, "shop": shop,
                           "title": title, "link": link})
    return sorted(events, key=lambda e: e["start"])


def build(store, out=HERE / "web" / "index.html", affiliate=False, now=None,
          events=HERE / "events.txt"):
    """Mã bị bấm ❌ không lên web. Trả về số mã trên trang."""
    now = now or now_vn()
    deals = (store.to_deal(row) for row in store.rows("status!='bo'"))
    data = {
        "updated": now.isoformat(),
        "affiliate": affiliate,
        "showFood": SHOW_FOOD,
        "updateUrl": os.environ.get("UPDATE_URL", ""),   # Worker cho nút Cập nhật
        "categories": CATEGORIES,
        "events": load_events(events, now),
        "deals": [entry(d, now, affiliate) for d in deals
                  if worth(d) and not d.is_expired(now) and (SHOW_FOOD or d.platform not in FOOD_PLATFORMS)],
    }
    # "<" được mã hoá để tên shop không thể đóng thẻ <script>.
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (HERE / "web_template.html").read_text(encoding="utf-8").replace("/*DATA*/null", payload)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_suffix(".tmp")
    temp.write_text(page, encoding="utf-8")
    temp.replace(out)
    return len(data["deals"])


if __name__ == "__main__":
    import sys

    from bot import load_env

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_env()
    count = build(Store(HERE / "deals.db"), affiliate=os.environ.get("AFFILIATE_LINKS") == "1")
    print(f"Đã tạo web/index.html với {count} mã.")
