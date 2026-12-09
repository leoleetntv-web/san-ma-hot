"""Lõi: dữ liệu mã giảm giá, đọc số tiền, chấm điểm, lưu SQLite."""
import re
import sqlite3
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
REFERENCE_BASKET = 100_000  # giỏ hàng giả định khi mã không yêu cầu đơn tối thiểu


FOOD_PLATFORMS = ("shopeefood", "grabfood", "befood")  # không có nguồn tự động, chỉ nhập tay
PLATFORMS = {"shopee": "Shopee", "tiktok": "TikTok Shop", "shopeefood": "ShopeeFood",
             "grabfood": "GrabFood", "befood": "beFood"}


def now_vn():
    return datetime.now(VN)


@dataclass
class Deal:
    platform: str                 # một khoá của PLATFORMS
    title: str = ""
    code: str = ""
    percent: float = 0            # giảm theo %
    amount: int = 0               # giảm số tiền cố định
    max_discount: int = 0         # trần giảm của mã %
    min_order: int = 0
    scope: str = "san"            # "san" (toàn sàn) | "shop"
    start: str = ""               # ISO 8601, giờ VN
    end: str = ""
    link: str = ""
    source: str = "tay"
    source_id: str = ""
    image: str = ""               # logo shop
    applies: str = ""             # "tatca" | "chon" | "" (không biết)
    promo: str = ""               # ưu đãi dạng chữ: "Mua 1 tặng 1", "Freeship"

    @property
    def key(self):
        if self.code:
            return f"{self.platform}:{self.code.upper()}"
        base = f"{self.platform}:{self.source}:{self.source_id or self.link or self.title}"
        if self.source == "tay":  # một quán có thể có nhiều ưu đãi cùng lúc
            base += f":{self.amount}:{self.percent:g}:{self.min_order}"
        return f"{base}:{self.promo.lower()}" if self.promo else base

    @property
    def has_value(self):
        return self.percent > 0 or self.amount > 0

    def is_expired(self, now):
        return bool(self.end) and datetime.fromisoformat(self.end) <= now


_MONEY = r"(\d+(?:[.,]\d+)*)\s*(triệu|tr|nghìn|ngàn|k|vnđ|vnd|đ)?"
_UNITS = {"triệu": 1_000_000, "tr": 1_000_000, "nghìn": 1000, "ngàn": 1000, "k": 1000}


def parse_money(text):
    """'100k' -> 100000, '1,5tr' -> 1500000, '100.000đ' -> 100000."""
    m = re.fullmatch(_MONEY, text.strip().lower())
    if not m:
        raise ValueError(f"Không đọc được số tiền: {text!r}")
    number, unit = m.groups()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", number):  # dấu phân cách hàng nghìn
        value = float(re.sub(r"[.,]", "", number))
    else:
        value = float(number.replace(",", "."))
    return int(round(value * _UNITS.get(unit, 1)))


def parse_offer_text(text):
    """Tách mức giảm từ mô tả tự do. Không chắc thì để 0."""
    t = (text or "").lower()
    out = {"percent": 0, "amount": 0, "max_discount": 0, "min_order": 0}
    money = r"(\d+(?:[.,]\d+)*\s*(?:triệu|tr|nghìn|ngàn|k|vnđ|vnd|đ))(?![a-zà-ỹ])"

    m = re.search(r"(?:giảm|hoàn|sale)[^\d%]{0,15}(\d{1,2})\s*%", t)
    if m:
        out["percent"] = float(m.group(1))
    else:
        m = re.search(r"giảm(?!\s*tối đa)[^\d]{0,12}" + money, t)
        if m:
            out["amount"] = parse_money(m.group(1))
    m = re.search(r"tối đa[^\d]{0,12}" + money, t)
    if m:
        out["max_discount"] = parse_money(m.group(1))
    m = re.search(r"(?:đơn(?: hàng)?(?: tối thiểu)?(?: từ)?|cho đơn)[^\d]{0,8}" + money, t)
    if m:
        out["min_order"] = parse_money(m.group(1))
    return out


def best_saving(deal):
    """(tiền tiết kiệm, giỏ hàng) tại đơn tối thiểu hoặc giỏ giả định."""
    basket = deal.min_order or REFERENCE_BASKET
    if deal.percent:
        saving = basket * deal.percent / 100
        if deal.max_discount:
            saving = min(saving, deal.max_discount)
    else:
        saving = min(deal.amount, basket)
    return saving, basket


def score(deal, now):
    """Thang 100: tỷ lệ tiết kiệm 50, trần giảm 20, độ gấp 20, phạm vi 10."""
    total = 0.0
    if deal.has_value:
        saving, basket = best_saving(deal)
        total += min(saving / basket / 0.5, 1) * 50
        cap = deal.max_discount or deal.amount  # mã % không ghi trần: không cộng
        total += min(cap / 100_000, 1) * 20

    start = datetime.fromisoformat(deal.start) if deal.start else None
    end = datetime.fromisoformat(deal.end) if deal.end else None
    if start and timedelta(0) <= start - now <= timedelta(hours=2):
        total += 20
    elif end and timedelta(0) < end - now <= timedelta(hours=6):
        total += 20
    elif end and timedelta(0) < end - now <= timedelta(hours=24):
        total += 10

    total += 10 if deal.scope == "san" else 3
    return round(total)


# Ngưỡng giữ mã tự động. Mã bạn nhập tay luôn được giữ.
MIN_VALUE = 20_000       # giảm dưới mức này: bỏ
SMALL_VALUE = 50_000     # đến mức này: chỉ giữ mã đơn từ 0đ
MIN_RATIO = 0.15         # lớn hơn: tiền giảm / đơn tối thiểu phải trên mức này


def min_order_known(deal):
    """Mã tự động chỉ coi là 0đ khi mô tả ghi rõ, tránh nhầm với "không đọc được"."""
    return bool(deal.source == "tay" or deal.min_order or "tối thiểu 0 " in deal.title.lower())


def worth(deal):
    if deal.source == "tay":
        return True
    if not deal.has_value or not min_order_known(deal):
        return False
    if deal.percent:
        # "Số tiền giảm" của mã %: mức trần; tỷ lệ tính tại đơn tối thiểu.
        value = deal.max_discount or deal.min_order * deal.percent / 100
        at_minimum = deal.min_order * deal.percent / 100
        if deal.max_discount:
            at_minimum = min(at_minimum, deal.max_discount)
    else:
        value = at_minimum = deal.amount
    if value < MIN_VALUE:
        return False
    if not deal.min_order:
        return True
    return value > SMALL_VALUE and at_minimum / deal.min_order > MIN_RATIO


def parse_filter(text):
    """'toithieu=0 | giam=20k | phantram=10 | shop=sunhouse' -> dict điều kiện."""
    rules = {}
    for part in text.split("|"):
        if not part.strip():
            continue
        name, sep, value = part.partition("=")
        name, value = name.strip().lower(), value.strip()
        if not sep or not value:
            raise ValueError(f"Điều kiện phải dạng ten=giatri, nhận được {part.strip()!r}")
        if name in ("toithieu", "giam"):
            rules[name] = parse_money(value)
        elif name == "phantram":
            rules[name] = float(value.rstrip("%").replace(",", "."))
        elif name == "shop":
            rules[name] = value.lower()
        else:
            raise ValueError(f"Không hiểu điều kiện: {name}")
    if not rules:
        raise ValueError("Chưa có điều kiện nào")
    return rules


def matches(deal, rules):
    if "toithieu" in rules:
        if not min_order_known(deal) or deal.min_order > rules["toithieu"]:
            return False
    if "giam" in rules and (not deal.has_value or best_saving(deal)[0] < rules["giam"]):
        return False
    if "phantram" in rules and deal.percent < rules["phantram"]:
        return False
    return rules.get("shop", "") in deal.title.lower()


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        cols = ", ".join(f.name for f in fields(Deal))
        self.db.execute(
            f"CREATE TABLE IF NOT EXISTS deals (id INTEGER PRIMARY KEY, key TEXT UNIQUE, {cols},"
            " notified INTEGER DEFAULT 0, status TEXT DEFAULT 'moi',"
            " channel_msg INTEGER, posted_at TEXT)"
        )
        known = {row["name"] for row in self.db.execute("PRAGMA table_info(deals)")}
        for column in ("image", "applies", "promo"):  # dữ liệu tạo từ bản cũ
            if column not in known:
                self.db.execute(f"ALTER TABLE deals ADD COLUMN {column} TEXT DEFAULT ''")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
        self.db.commit()

    def setting(self, name):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return row["value"] if row else ""

    def set_setting(self, name, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, value))
        self.db.commit()

    def add(self, deal, now):
        """Trả về id nếu là mã mới (hoặc mã cũ đã hết hạn được dùng lại), ngược lại None."""
        old = self.db.execute("SELECT * FROM deals WHERE key=?", (deal.key,)).fetchone()
        if old:
            if deal.image and not old["image"]:
                self.update(old["id"], image=deal.image)
            if not self.to_deal(old).is_expired(now) or deal.is_expired(now):
                return None
            self.db.execute("DELETE FROM deals WHERE id=?", (old["id"],))
        data = {"key": deal.key, **asdict(deal)}
        cur = self.db.execute(
            f"INSERT INTO deals ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})",
            list(data.values()),
        )
        self.db.commit()
        return cur.lastrowid

    @staticmethod
    def to_deal(row):
        return Deal(**{f.name: row[f.name] or f.default if f.name in ("image", "applies", "promo") else row[f.name] for f in fields(Deal)})

    def get(self, deal_id):
        return self.db.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()

    def rows(self, where="1", args=()):
        return self.db.execute(f"SELECT * FROM deals WHERE {where}", args).fetchall()

    def update(self, deal_id, **values):
        sets = ", ".join(f"{k}=?" for k in values)
        self.db.execute(f"UPDATE deals SET {sets} WHERE id=?", [*values.values(), deal_id])
        self.db.commit()

    def posted_today(self, now):
        return len(self.rows("posted_at LIKE ?", (now.date().isoformat() + "%",)))
