"""Bot Telegram báo mã giảm giá.

    python bot.py        chạy bot
    python bot.py thu    gọi thử AccessTrade, xem có mã Shopee/TikTok không
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import sources
import web
from publish import publish
from core import PLATFORMS, Store, matches, now_vn, parse_filter, score, worth
from links import direct_link

HERE = Path(__file__).parent
HELP = """Thêm mã:
/them san=shopee | ma=ABC123 | giam=50% | toida=100k | toithieu=0 | mo=12/12 00:00 | het=12/12 23:59 | link=https://...

Bắt buộc: san, giam, và ma hoặc link. Mã của riêng một shop thì thêm phamvi=shop.
Sản phẩm áp dụng (nếu biết): apdung=tatca hoặc apdung=chon

Mã giao đồ ăn (bắt buộc có het):
/them san=grabfood | ten=Tên quán | ma=ABC | giam=30k | toithieu=60k | het=15/12
san nhận: shopeefood, grabfood, befood
Ưu đãi dạng chữ: thay giam bằng uudai=Mua 1 tặng 1
Ảnh quán: gửi ảnh, ghi nguyên lệnh /them vào phần chú thích ảnh
/ds : xem 10 mã còn hạn điểm cao nhất (theo bộ lọc nếu đang bật)
/capnhat : tải mã mới ngay (web do GitHub tự cập nhật)
/xoa ABC123 : gỡ mã khỏi web (ghi mã hoặc tên quán)

Lọc mã tự động:
/loc toithieu=0 : chỉ mã đơn tối thiểu 0đ
/loc toithieu=99k | giam=20k : đơn tối thiểu đến 99k, giảm từ 20k
Điều kiện khác: phantram=10, shop=sunhouse
/loc : xem bộ lọc  ·  /loc tat : tắt lọc"""


def load_env(path=HERE / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and not line.lstrip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip())


def fmt_money(value):
    return f"{value // 1000:,}k".replace(",", ".") if value >= 1000 else f"{value}đ"


def fmt_deal(deal):
    platform = PLATFORMS[deal.platform].upper()
    if deal.percent:
        head = f"Giảm {deal.percent:g}%"
        if deal.max_discount:
            head += f" tối đa {fmt_money(deal.max_discount)}"
    elif deal.amount:
        head = f"Giảm {fmt_money(deal.amount)}"
    else:
        head = deal.promo or deal.title or "Khuyến mãi"
    lines = [f"🔥 {platform} – {head}"]
    if deal.title and (deal.has_value or deal.promo):
        lines.append(deal.title)
    if deal.promo and deal.has_value:
        lines.append(deal.promo)
    if deal.min_order and not deal.has_value:
        lines.append(f"Đơn từ {fmt_money(deal.min_order)}")
    if deal.has_value:
        minimum = f"Đơn từ {fmt_money(deal.min_order)}" if deal.min_order else "Đơn từ 0đ"
        if deal.source != "tay" and not deal.min_order and "tối thiểu 0" not in deal.title.lower():
            minimum = "Đơn tối thiểu: xem chi tiết"
        lines.append(f"{minimum} · {'Toàn sàn' if deal.scope == 'san' else 'Riêng shop'}")
    for label, value in (("⏰ Mở", deal.start), ("⌛ Hết", deal.end)):
        if value and not (label == "⏰ Mở" and datetime.fromisoformat(value) <= now_vn()):
            lines.append(f"{label}: {datetime.fromisoformat(value):%H:%M %d/%m}")
    if deal.code:
        lines.append(f"🎟 Mã: {deal.code}")
    if deal.link:
        lines.append(f"👉 {deal.link}")
    return "\n".join(lines)


def save_photo(data, folder):
    """Lưu ảnh quán vào web/anh/, tên theo nội dung. Trả về đường dẫn tương đối cho web."""
    name = hashlib.sha1(data).hexdigest()[:16] + ".jpg"
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / name).write_bytes(data)
    return f"anh/{name}"


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"

    def call(self, method, **params):
        request = urllib.request.Request(
            self.base + method, data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["result"]
        except urllib.error.HTTPError as error:
            # Không in URL vì URL chứa token.
            raise RuntimeError(f"Telegram {method}: {error.code} {error.read().decode(errors='replace')}")


    def download(self, file_id):
        path = self.call("getFile", file_id=file_id)["file_path"]
        url = self.base.replace("/bot", "/file/bot", 1) + path
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except urllib.error.URLError:
            raise RuntimeError("Không tải được ảnh từ Telegram")  # không in URL vì chứa token


class Bot:
    def __init__(self, store, telegram, owner, channel="", daily_limit=6,
                 channel_min=70, owner_daily=20, affiliate=False, clock=now_vn, photos=HERE / "web" / "anh"):
        self.store, self.tg, self.clock = store, telegram, clock
        self.owner, self.channel = str(owner), channel
        self.owner_daily, self.affiliate = owner_daily, affiliate
        self.dirty = False  # vừa có mã nhập tay: cập nhật web ngay
        self.fetch_requested = self.reporting = False  # lệnh /capnhat
        self.last_request = None
        self.photos = photos
        self.daily_limit, self.channel_min = daily_limit, channel_min

    def text_of(self, deal):
        if not self.affiliate:  # chưa được duyệt chiến dịch thì link hoa hồng bị lỗi
            deal = replace(deal, link=direct_link(deal.link))
        return fmt_deal(deal)

    def say(self, chat, text, **extra):
        return self.tg.call("sendMessage", chat_id=chat, text=text, **extra)

    def notify(self, row, force=False):
        """Gửi cho chủ bot. Có nút duyệt nếu đủ điểm lên kênh (hoặc mã nhập tay)."""
        deal = self.store.to_deal(row)
        points = score(deal, self.clock())
        text = f"{self.text_of(deal)}\n\nĐiểm: {points}/100"
        if not deal.has_value and not deal.promo:
            text += " · chưa đọc được mức giảm, cần xem tay"
        extra = {}
        if self.channel and (force or points >= self.channel_min):
            extra["reply_markup"] = {"inline_keyboard": [[
                {"text": "✅ Đăng kênh", "callback_data": f"dang:{row['id']}"},
                {"text": "❌ Bỏ", "callback_data": f"bo:{row['id']}"},
            ]]}
        self.say(self.owner, text, **extra)
        self.store.update(row["id"], notified=int(f"{self.clock():%Y%m%d}"))  # ngày đã báo

    def collect(self, records):
        added = 0
        for record in records:
            deal = sources.to_deal(record)
            if deal and not deal.is_expired(self.clock()):
                added += self.store.add(deal, self.clock()) is not None
        return added

    def rules(self):
        saved = self.store.setting("loc")
        return parse_filter(saved) if saved else {}

    def set_filter(self, chat, text):
        if not text:
            self.say(chat, f"Đang lọc: {self.store.setting('loc') or 'không lọc'}")
            return
        if text.lower() == "tat":
            self.store.set_setting("loc", "")
            self.say(chat, "Đã tắt lọc riêng. Bot vẫn bỏ các mã giá trị thấp.")
            return
        try:
            rules = parse_filter(text)
        except ValueError as error:
            self.say(chat, f"Lỗi: {error}\n\n{HELP}")
            return
        self.store.set_setting("loc", text)
        now = self.clock()
        deals = (self.store.to_deal(r) for r in self.store.rows())
        count = sum(not d.is_expired(now) and worth(d) and matches(d, rules) for d in deals)
        self.say(chat, f"Đã lọc: {text}\nCó {count} mã còn hạn khớp. Gửi /ds để xem.")
        self.notify_pending()

    def request_fetch(self, chat):
        now = self.clock()
        if self.fetch_requested or self.reporting:
            self.say(chat, "Đang cập nhật rồi, chờ chút nhé.")
        elif self.last_request and (now - self.last_request).total_seconds() < 600:
            self.say(chat, "Vừa cập nhật xong. Đợi 10 phút để AccessTrade không chặn.")
        else:
            self.fetch_requested, self.last_request = True, now
            self.say(chat, "Đang tải mã mới, mất vài phút. Xong mình báo.")

    def finish_report(self, text):
        if self.reporting:
            self.reporting = False
            self.say(self.owner, text)

    def remove(self, chat, text):
        """Gỡ mã khỏi web và /ds theo mã hoặc tên quán (đánh dấu bỏ, không xoá hẳn)."""
        if not text:
            self.say(chat, "Ghi mã hoặc tên quán cần gỡ, ví dụ: /xoa ABC123")
            return
        wanted = text.lower()
        rows = [r for r in self.store.rows("status!='bo'")
                if wanted in (r["code"].lower(), r["title"].lower())]
        for row in rows:
            self.store.update(row["id"], status="bo")
        self.dirty = bool(rows)
        self.say(chat, f"Đã gỡ {len(rows)} mục." if rows else "Không tìm thấy mã hoặc tên quán đó.")

    def notify_pending(self, limit=5):
        """Báo mã tự động: tối đa `limit` tin mỗi lượt và `owner_daily` tin mỗi ngày."""
        now = self.clock()
        sent = self.store.rows("notified=? AND source!='tay'", (int(f"{now:%Y%m%d}"),))
        limit = max(0, min(limit, self.owner_daily - len(sent)))
        rules = self.rules()
        ready = []
        for row in self.store.rows("notified=0"):
            deal = self.store.to_deal(row)
            points = score(deal, now)
            if worth(deal) and matches(deal, rules) and not deal.is_expired(now):
                ready.append((points, row))
        ready.sort(key=lambda item: item[0], reverse=True)
        for _, row in ready[:limit]:
            self.notify(row)

    def publish(self, deal_id):
        row = self.store.get(deal_id)
        now = self.clock()
        if not row:
            return "Không tìm thấy mã"
        if row["status"] != "moi":
            return "Mã này đã được xử lý"
        deal = self.store.to_deal(row)
        if deal.is_expired(now):
            return "Mã đã hết hạn, không đăng"
        if self.store.posted_today(now) >= self.daily_limit:
            return f"Đã đủ {self.daily_limit} tin hôm nay"
        note = "\n\nℹ️ Link tiếp thị liên kết: kênh có thể nhận hoa hồng." if deal.link and (self.affiliate or deal.source == "tay") else ""
        message = self.say(self.channel, self.text_of(deal) + note)
        self.store.update(deal_id, status="dang", channel_msg=message["message_id"],
                          posted_at=now.isoformat())
        return "Đã đăng"

    def mark_expired(self):
        for row in self.store.rows("status='dang'"):
            deal = self.store.to_deal(row)
            if not deal.is_expired(self.clock()):
                continue
            try:
                self.tg.call("editMessageText", chat_id=self.channel, message_id=row["channel_msg"],
                             text=f"⛔ ĐÃ HẾT HẠN\n\n{self.text_of(deal)}")
            except RuntimeError as error:  # tin đã bị xoá tay: bỏ qua
                print(error)
            self.store.update(row["id"], status="het")

    def handle(self, update):
        if "callback_query" in update:
            query = update["callback_query"]
            if str(query["from"]["id"]) != self.owner:
                return
            action, _, deal_id = query["data"].partition(":")
            if action == "dang":
                result = self.publish(int(deal_id))
            else:
                row = self.store.get(int(deal_id))
                if row and row["status"] == "moi":
                    self.store.update(row["id"], status="bo")
                    result = "Đã bỏ"
                else:
                    result = "Mã này đã được xử lý"
            self.tg.call("answerCallbackQuery", callback_query_id=query["id"], text=result)
            return

        message = update.get("message") or {}
        text = (message.get("text") or message.get("caption") or "").strip()  # caption: tin kèm ảnh
        chat = str((message.get("chat") or {}).get("id", ""))
        if not text:
            return
        if not self.owner:
            self.say(chat, f"Chat ID của bạn: {chat}\nGhi vào OWNER_CHAT_ID trong .env rồi chạy lại bot.")
            return
        if chat != self.owner:
            return

        command, _, rest = text.partition(" ")
        if command == "/them":
            try:
                deal = sources.parse_manual(rest, self.clock())
            except ValueError as error:
                self.say(chat, f"Lỗi: {error}\n\n{HELP}")
                return
            if message.get("photo"):
                sizes = sorted(message["photo"], key=lambda p: p.get("width", 0))
                chosen = next((p for p in sizes if p.get("width", 0) >= 200), sizes[-1])
                try:
                    deal.image = save_photo(self.tg.download(chosen["file_id"]), self.photos)
                except (RuntimeError, OSError) as error:
                    self.say(chat, f"Lưu mã không kèm ảnh. {error}")
            deal_id = self.store.add(deal, self.clock())
            if deal_id is None:
                self.say(chat, "Mã này đã có rồi.")
                self.dirty = bool(deal.image)  # ảnh mới được bổ sung cho mã cũ
            else:
                self.notify(self.store.get(deal_id), force=True)
                self.dirty = True
        elif command == "/capnhat":
            self.request_fetch(chat)
        elif command == "/xoa":
            self.remove(chat, rest.strip())
        elif command == "/loc":
            self.set_filter(chat, rest.strip())
        elif command == "/ds":
            now = self.clock()
            live = [self.store.to_deal(r) for r in self.store.rows("status!='bo'")]
            rules = self.rules()
            live = sorted((d for d in live if not d.is_expired(now) and worth(d) and matches(d, rules)),
                          key=lambda d: score(d, now), reverse=True)[:10]
            body = ""
            for d in live:  # chỉ ghép trọn từng mã, không cắt ngang link
                entry = f"[{score(d, now)}] {self.text_of(d)}\n\n"
                if len(body) + len(entry) > 4000:
                    break
                body += entry
            self.say(chat, body.strip() or "Chưa có mã nào còn hạn.")
        else:
            self.say(chat, HELP)


def probe(key):
    records = sources.fetch_accesstrade(key)
    counts = Counter(sources.platform_of(r) or "khác" for r in records)
    print(f"Nhận {len(records)} khuyến mãi đang chạy: {dict(counts)}")
    sample = next((r for r in records if sources.platform_of(r)), None)
    if sample:
        print("Một bản ghi mẫu:")
        print(json.dumps(sample, ensure_ascii=False, indent=2)[:3000])


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    load_env()
    key = os.environ.get("ACCESSTRADE_KEY", "")
    if sys.argv[1:] == ["thu"]:
        if not key:
            sys.exit("Chưa có ACCESSTRADE_KEY trong .env")
        probe(key)
        return

    token = os.environ.get("TELEGRAM_TOKEN", "")
    if not token:
        sys.exit("Chưa có TELEGRAM_TOKEN trong .env (xem .env.example)")
    bot = Bot(
        Store(HERE / "deals.db"), Telegram(token),
        owner=os.environ.get("OWNER_CHAT_ID", ""),
        channel=os.environ.get("CHANNEL_ID", ""),
        daily_limit=int(os.environ.get("CHANNEL_DAILY_LIMIT") or 6),
        owner_daily=int(os.environ.get("OWNER_DAILY_LIMIT") or 20),
        affiliate=os.environ.get("AFFILIATE_LINKS") == "1",
    )
    print("Bot đang chạy. Ctrl+C để dừng.")
    offset, next_cycle, next_fetch, next_publish = 0, 0.0, 0.0, 0.0
    added = None  # số mã mới chờ báo cho lệnh /capnhat
    worker, job = ThreadPoolExecutor(max_workers=1), None  # tải mã mất vài phút, chạy nền
    while True:
        try:
            if bot.fetch_requested:
                bot.fetch_requested, bot.reporting = False, True
                next_fetch = 0.0  # đang tải sẵn thì dùng luôn lượt đó
                if not key:
                    bot.finish_report("Chưa có ACCESSTRADE_KEY trong .env.")
            if key and bot.owner and job is None and time.monotonic() >= next_fetch:
                next_fetch = time.monotonic() + 60 * 60
                added = None
                job = worker.submit(sources.fetch_accesstrade, key, pages=20, pause=6)
                print("Đang tải mã từ AccessTrade...")
            if job and job.done():
                finished, job = job, None
                try:
                    added = bot.collect(finished.result())
                    print("Mã mới:", added)
                    next_cycle = 0.0
                    if bot.reporting:
                        next_publish = 0.0
                except (OSError, ValueError) as error:
                    print("Lỗi AccessTrade:", error)
                    bot.finish_report("Không tải được từ AccessTrade, thử lại sau.")
            if bot.dirty:
                bot.dirty = False
                next_cycle = next_publish = 0.0
            if bot.owner and time.monotonic() >= next_cycle:
                next_cycle = time.monotonic() + 15 * 60
                bot.mark_expired()
                web.build(bot.store, affiliate=bot.affiliate)
                bot.notify_pending()
                # Đẩy lên mạng mỗi giờ; đợi tải mã xong để không đẩy dữ liệu cũ.
                if job is None and time.monotonic() >= next_publish:
                    next_publish = time.monotonic() + 55 * 60
                    try:
                        if publish():
                            print("Đã cập nhật trang web trên GitHub.")
                        if added is not None:
                            bot.finish_report(f"Xong: {added} mã mới trên máy. Web do GitHub tự cập nhật (hoặc bấm nút Cập nhật trên web).")
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                        print("Lỗi đẩy trang web:", error)
                        bot.finish_report("Tải mã xong nhưng chưa đẩy được lên web.")
            for update in bot.tg.call("getUpdates", offset=offset, timeout=30):
                offset = update["update_id"] + 1
                bot.handle(update)
        except KeyboardInterrupt:
            break
        except Exception as error:  # bot chạy lâu dài: ghi lỗi rồi thử lại
            print("Lỗi:", error)
            time.sleep(5)


if __name__ == "__main__":
    main()
