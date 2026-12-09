"""Nguồn mã: AccessTrade và lệnh nhập tay /them."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from core import FOOD_PLATFORMS, PLATFORMS, VN, Deal, parse_money, parse_offer_text

API = "https://api.accesstrade.vn/v1/offers_informations"


def fetch_accesstrade(key, pages=10, filters=None, pause=4):
    """Bộ lọc coupon=1 của API trả về rỗng (thử ngày 08/12/2026) nên chỉ lọc status=1.

    Mỗi trang 100 bản ghi (mức tối đa). Gọi dồn dập sẽ bị 429: nghỉ giữa các trang,
    bị chặn giữa chừng thì giữ phần đã có.
    """
    filters = {"status": 1} if filters is None else filters
    records, page, retries = [], 1, 0
    while page <= pages:
        query = urllib.parse.urlencode({**filters, "limit": 100, "page": page})
        request = urllib.request.Request(
            f"{API}?{query}",
            headers={"Authorization": f"Token {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                batch = json.load(response).get("data") or []
        except urllib.error.HTTPError as error:
            if error.code == 429 and retries < 3:
                retries += 1
                time.sleep(30)
                continue
            if error.code == 429 and records:
                break
            raise
        records += batch
        if len(batch) < 100:
            break
        if page < pages:
            time.sleep(pause)
        page, retries = page + 1, 0
    return records


def platform_of(record):
    text = f"{record.get('domain', '')} {record.get('merchant', '')}".lower()
    for platform in ("shopee", "tiktok"):
        if platform in text:
            return platform
    return None


def _iso(value, end_of_day):
    """'2026-12-12' hoặc '2026-12-12 10:00:00' -> ISO giờ VN; không đọc được thì ''."""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return ""
    if len(str(value)) <= 10 and end_of_day:
        parsed = parsed.replace(hour=23, minute=59)
    return (parsed.replace(tzinfo=VN) if parsed.tzinfo is None else parsed.astimezone(VN)).isoformat()


def to_deal(record):
    platform = platform_of(record)
    if not platform:
        return None
    title = (record.get("name") or "").strip()
    content = re.sub(r"<[^>]+>", " ", record.get("content") or "")
    values = parse_offer_text(title)
    if not (values["percent"] or values["amount"]):
        values = parse_offer_text(content)

    # Mã nằm trong mảng "coupons" (tài liệu không mô tả, xác nhận bằng dữ liệu thật).
    code = ""
    for coupon in record.get("coupons") or []:
        if isinstance(coupon, dict):
            code = coupon.get("coupon_code") or coupon.get("code") or ""
            if code:
                break

    return Deal(
        platform=platform,
        title=title,
        code=str(code).strip(),
        start=_iso(record.get("start_time"), end_of_day=False),
        end=_iso(record.get("end_time"), end_of_day=True),
        link=record.get("aff_link") or record.get("link") or "",
        source="accesstrade",
        image=record.get("image") or "",
        source_id=str(record.get("id") or ""),
        scope="shop" if title.startswith("[") else "san",  # "[Tên shop]-Giảm ..."
        **values,
    )


def _when(text, now):
    """'12/12 23:59' hoặc '12/12' (cuối ngày)."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", text.strip())
    if not m:
        raise ValueError(f"Ngày giờ phải dạng 12/12 23:59, nhận được {text!r}")
    day, month, hour, minute = m.groups()
    value = datetime(now.year, int(month), int(day),
                     int(hour) if hour else 23, int(minute) if minute else 59, tzinfo=VN)
    if (now - value).days > 180:  # '01/01' gõ vào tháng 12 là năm sau
        value = value.replace(year=now.year + 1)
    return value.isoformat()


def parse_manual(text, now):
    """san=shopee | ma=ABC | giam=50% | toida=100k | toithieu=0 | het=12/12 23:59 | link=..."""
    data = {}
    for part in text.split("|"):
        if not part.strip():
            continue
        name, sep, value = part.partition("=")
        if not sep:
            raise ValueError(f"Thiếu dấu '=' ở đoạn {part.strip()!r}")
        data[name.strip().lower()] = value.strip()

    unknown = set(data) - {"san", "ma", "giam", "toida", "toithieu", "mo", "het", "link", "phamvi", "ten", "apdung", "uudai"}
    if unknown:
        raise ValueError(f"Không hiểu mục: {', '.join(sorted(unknown))}")
    platform = data.get("san", "").lower()
    if platform not in PLATFORMS:
        raise ValueError("Cần san= một trong: " + ", ".join(PLATFORMS))
    if platform in FOOD_PLATFORMS and not data.get("het"):
        raise ValueError("Mã giao đồ ăn cần het= (ví dụ het=15/12) để tự gỡ khi hết hạn")
    discount = data.get("giam", "")
    promo = " ".join(data.get("uudai", "").split())
    if not discount and not promo:
        raise ValueError("Cần giam=50%, giam=30k hoặc uudai=Mua 1 tặng 1")
    if len(promo) > 40:
        raise ValueError("uudai tối đa 40 ký tự")
    scope = data.get("phamvi", "san").lower()
    if scope not in ("san", "shop"):
        raise ValueError("phamvi chỉ nhận san hoặc shop")

    applies = data.get("apdung", "").lower()
    if applies not in ("", "tatca", "chon"):
        raise ValueError("apdung chỉ nhận tatca hoặc chon")

    deal = Deal(promo=promo, applies=applies, platform=platform, code=data.get("ma", ""), title=data.get("ten", ""),
                link=data.get("link", ""), scope=scope)
    if not discount:
        pass
    elif discount.endswith("%"):
        deal.percent = float(discount[:-1].replace(",", "."))
        if not 0 < deal.percent <= 100:
            raise ValueError("Phần trăm giảm phải từ 1 đến 100")
    else:
        deal.amount = parse_money(discount)
    if data.get("toida"):
        deal.max_discount = parse_money(data["toida"])
    if data.get("toithieu"):
        deal.min_order = parse_money(data["toithieu"])
    if data.get("mo"):
        deal.start = _when(data["mo"], now)
    if data.get("het"):
        deal.end = _when(data["het"], now)
    food_shop = platform in FOOD_PLATFORMS and deal.title  # ưu đãi tự áp dụng tại quán
    if not (deal.code or deal.link or food_shop):
        raise ValueError("Cần ít nhất ma= hoặc link= (mã giao đồ ăn: ten= cũng được)")
    if deal.is_expired(now):
        raise ValueError("Mã này đã hết hạn")
    return deal
