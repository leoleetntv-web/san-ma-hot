import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timedelta

import cloud
import sources
import web
from categories import category_of
from bot import Bot, fmt_deal
from core import VN, Deal, Store, parse_money, parse_offer_text, score, worth

NOW = datetime(2026, 12, 11, 23, 0, tzinfo=VN)
MANUAL = "san=shopee | ma=ABC123 | giam=50% | toida=100k | mo=12/12 00:00 | het=12/12 23:59 | link=https://x.test/a?b=1"


class FakeTelegram:
    def __init__(self):
        self.calls = []

    def download(self, file_id):
        return b"jpg-" + file_id.encode()

    def call(self, method, **params):
        self.calls.append((method, params))
        return {"message_id": len(self.calls)}


class Tests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.tg = FakeTelegram()
        self.bot = Bot(Store(":memory:"), self.tg, owner=1, channel="@kenh",
                       daily_limit=1, clock=lambda: self.now)

    def send(self, text, chat=1):
        self.bot.handle({"message": {"text": text, "chat": {"id": chat}}})

    def press(self, data, user=1):
        self.bot.handle({"callback_query": {"id": "q", "data": data, "from": {"id": user}}})

    def channel_posts(self):
        return [p for m, p in self.tg.calls if m == "sendMessage" and p["chat_id"] == "@kenh"]

    def test_money(self):
        for text, value in {"100k": 100_000, "1,5tr": 1_500_000, "100.000đ": 100_000,
                            "0": 0, "1.000.000": 1_000_000}.items():
            self.assertEqual(parse_money(text), value, text)

    def test_offer_text(self):
        self.assertEqual(parse_offer_text("Giảm 15% tối đa 50k cho đơn từ 200k"),
                         {"percent": 15, "amount": 0, "max_discount": 50_000, "min_order": 200_000})
        self.assertEqual(parse_offer_text("Giảm 30.000đ đơn từ 99k")["amount"], 30_000)
        self.assertEqual(parse_offer_text("Siêu sale 12.12")["amount"], 0)

    def test_score(self):
        self.assertEqual(score(sources.parse_manual(MANUAL, NOW), NOW), 100)
        weak = Deal(platform="shopee", amount=10_000, min_order=500_000, scope="shop")
        self.assertLess(score(weak, NOW), 40)

    def test_manual_errors(self):
        for text in ("giam=5%", "san=shopee | giam=5%", "san=shopee | ma=A | giam=abc",
                     "san=shopee | ma=A | giam=5% | het=01/12 10:00", "san=shopee | ma=A | giam=5% | x=1"):
            with self.assertRaises(ValueError, msg=text):
                sources.parse_manual(text, NOW)

    def test_year_rollover(self):
        deal = sources.parse_manual("san=tiktok | ma=A | giam=5k | het=01/01", NOW)
        self.assertTrue(deal.end.startswith("2027-01-01T23:59"))

    def test_approve_publish_then_expire(self):
        self.send("/them " + MANUAL)
        self.assertIn("reply_markup", self.tg.calls[-1][1])
        self.assertEqual(self.channel_posts(), [])  # chưa duyệt thì không đăng
        self.press("dang:1")
        self.press("dang:1")
        self.assertEqual(len(self.channel_posts()), 1)
        self.assertIn("hoa hồng", self.channel_posts()[0]["text"])
        self.now += timedelta(days=2)
        self.bot.mark_expired()
        method, params = self.tg.calls[-1]
        self.assertEqual(method, "editMessageText")
        self.assertIn("ĐÃ HẾT HẠN", params["text"])

    def test_daily_limit_duplicate_and_reject(self):
        self.send("/them " + MANUAL)
        self.send("/them " + MANUAL)
        self.assertIn("đã có", self.tg.calls[-1][1]["text"])
        self.send("/them " + MANUAL.replace("ABC123", "XYZ"))
        self.press("dang:1")
        self.press("dang:2")
        self.assertEqual(len(self.channel_posts()), 1)
        self.press("bo:2")
        self.assertEqual(self.bot.store.get(2)["status"], "bo")

    def test_strangers_ignored(self):
        self.send("/them " + MANUAL, chat=2)
        self.send("/them " + MANUAL)
        before = len(self.tg.calls)
        self.press("dang:1", user=2)
        self.assertEqual(len(self.tg.calls), before)

    def test_accesstrade_records(self):
        records = [
            {"id": "1", "domain": "shopee.vn", "name": "Giảm 50% tối đa 100k",
             "aff_link": "https://x.test/1", "end_time": "2026-12-12"},
            {"id": "2", "merchant": "tiktokshop", "name": "Ưu đãi cuối năm", "end_time": "2026-12-31"},
            {"id": "3", "domain": "lazada.vn", "name": "Giảm 90%"},
            {"id": "4", "domain": "shopee.vn", "name": "Giảm 50%", "end_time": "2026-01-01"},
        ]
        self.assertEqual(self.bot.collect(records), 2)
        self.assertEqual(self.bot.collect(records), 0)
        self.bot.notify_pending()
        self.bot.notify_pending()
        self.assertEqual(len(self.tg.calls), 0)  # thiếu đơn tối thiểu hoặc không đọc được: bỏ

    def test_shop_voucher_and_daily_cap(self):
        records = [{"id": str(i), "merchant": "shopee", "end_time": "2026-12-12",
                    "name": "[Shop A]-Giảm 100,000 VNĐ cho đơn tối thiểu 0 VNĐ",
                    "coupons": [{"coupon_code": f"C{i}"}]} for i in range(8)]
        self.bot.collect(records)
        deal = self.bot.store.to_deal(self.bot.store.get(1))
        self.assertEqual((deal.scope, deal.code, deal.amount), ("shop", "C0", 100_000))
        self.assertIn("Đơn từ 0đ", fmt_deal(deal))
        self.bot.owner_daily = 6
        for _ in range(3):
            self.bot.notify_pending()
        self.assertEqual(len(self.tg.calls), 6)

    def test_filter(self):
        def record(i, minimum):
            return {"id": str(i), "merchant": "shopee", "end_time": "2026-12-31",
                    "name": f"[S]-Giảm 60,000 VNĐ cho đơn tối thiểu {minimum} VNĐ",
                    "coupons": [{"coupon_code": f"F{i}"}]}
        self.bot.collect([record(1, "0"), record(2, "99,000")])
        self.send("/loc toithieu=0")
        sent = [p["text"] for _, p in self.tg.calls]
        self.assertIn("Có 1 mã", sent[0])
        self.assertEqual(len(sent), 2)  # chỉ mã khớp được gửi
        self.assertIn("F1", sent[1])
        self.send("/ds")
        self.assertNotIn("F2", self.tg.calls[-1][1]["text"])
        self.send("/loc xyz=1")
        self.assertIn("Lỗi", self.tg.calls[-1][1]["text"])
        self.send("/loc tat")
        self.assertEqual(self.bot.rules(), {})

    def test_direct_link_until_approved(self):
        aff = "https://go.isclix.com/deep_link/1?url=https%3A%2F%2Fshopee.vn%2Fsearch%3FvoucherCode%3DA"
        self.bot.collect([{"id": "1", "merchant": "shopee", "end_time": "2026-12-31",
                           "name": "Giảm 100,000 VNĐ", "aff_link": aff}])
        deal = self.bot.store.to_deal(self.bot.store.get(1))
        self.assertIn("👉 https://shopee.vn/search?voucherCode=A", self.bot.text_of(deal))
        self.bot.publish(1)
        self.assertNotIn("hoa hồng", self.channel_posts()[0]["text"])
        self.bot.affiliate = True
        self.assertIn(aff, self.bot.text_of(deal))

    def test_web_page(self):
        def record(i, name, end="2026-12-31"):
            return {"id": str(i), "merchant": "shopee", "end_time": end, "name": name,
                    "coupons": [{"coupon_code": f"W{i}"}]}
        self.bot.collect([
            record(1, "[</script><b>x]-Giảm 30,000 VNĐ cho đơn tối thiểu 0 VNĐ"),
            record(2, "[B]-Giảm 100,000 VNĐ cho đơn tối thiểu 200,000 VNĐ"),
            record(3, "[C]-Giảm 30,000 VNĐ cho đơn tối thiểu 0 VNĐ"),
        ])
        self.bot.store.update(3, status="bo")
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "index.html"
            self.assertEqual(web.build(self.bot.store, out, now=NOW), 2)
            page = out.read_text(encoding="utf-8")
        self.assertEqual(page.count("</script>"), 1)
        data = json.loads(page.split("const DATA = ")[1].split(";\nconst $")[0])
        self.assertEqual([d["min"] for d in data["deals"]], [0, 200_000])

    def test_categories(self):
        cases = {"Panasonic Official Store": "Điện tử", "CANIFA Official Store": "Thời trang",
                 "La Roche-Posay Chính Hãng": "Mỹ phẩm", "Luxry Baby Wear": "Mẹ & Bé",
                 "Nhà sách Fahasa": "Sách", "Cửa Hàng Nệm": "Nhà cửa", "Xenon XYZ": "Khác"}
        for shop, expected in cases.items():
            self.assertEqual(category_of(shop), expected, shop)

    def test_events_and_logo(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.txt"
            path.write_text("# ghi chú\n12/12 00:00 | 02:00 | Shopee | Giờ vàng\n"
                            "sai | | x | y\n01/12 00:00 | | Cũ | Đã qua\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as warnings:
                events = web.load_events(path, NOW)
        self.assertIn("3", warnings.getvalue())
        self.assertEqual([e["title"] for e in events], ["Giờ vàng"])
        self.assertTrue(events[0]["end"].startswith("2026-12-12T02:00"))
        record = {"id": "1", "merchant": "shopee", "name": "[A]-Giảm 5,000 VNĐ", "end_time": "2026-12-31"}
        self.bot.collect([record])
        self.bot.collect([{**record, "image": "https://x.test/logo.jpg"}])  # bổ sung logo cho mã cũ
        self.assertEqual(self.bot.store.to_deal(self.bot.store.get(1)).image, "https://x.test/logo.jpg")

    def test_worth(self):
        def auto(minimum, **values):
            return Deal(platform="shopee", source="accesstrade", min_order=minimum,
                        title="đơn tối thiểu 0 VNĐ" if not minimum else "x", **values)
        keep = [auto(0, amount=20_000), auto(0, amount=50_000), auto(300_000, amount=60_000),
                auto(500_000, percent=20, max_discount=100_000), auto(0, percent=10, max_discount=30_000)]
        drop = [auto(0, amount=19_000), auto(100_000, amount=50_000), auto(400_000, amount=60_000),
                auto(1_000_000, percent=20, max_discount=100_000), auto(100_000, percent=30, max_discount=40_000),
                auto(0)]
        for deal in keep:
            self.assertTrue(worth(deal), deal)
        for deal in drop:
            self.assertFalse(worth(deal), deal)
        self.assertTrue(worth(Deal(platform="shopee", amount=1_000, min_order=500_000)))  # nhập tay

    def test_shop_sells(self):
        deal = Deal(platform="shopee", source="accesstrade", title="[DJI OFFICIAL STORE]-Giảm 1", amount=1)
        self.assertIn("flycam", web.entry(deal, NOW, False)["sells"])
        deal.title = "[Shop lạ]-Giảm 1"
        self.assertEqual(web.entry(deal, NOW, False)["sells"], "")

    def test_applies(self):
        deal = sources.parse_manual(MANUAL + " | apdung=chon", NOW)
        self.assertEqual(web.entry(deal, NOW, False)["applies"], "chon")
        with self.assertRaises(ValueError):
            sources.parse_manual(MANUAL + " | apdung=x", NOW)

    def test_food_delivery(self):
        with self.assertRaises(ValueError):
            sources.parse_manual("san=grabfood | ma=A | giam=30k", NOW)
        self.send("/them san=grabfood | ma=ANGON | giam=30k | het=15/12")
        self.assertIn("GRABFOOD", self.tg.calls[-1][1]["text"])
        self.assertTrue(self.bot.dirty)
        item = web.entry(self.bot.store.to_deal(self.bot.store.get(1)), NOW, False)
        self.assertEqual((item["cat"], item["shop"]), ("Giao đồ ăn", "GrabFood"))

    def test_text_promo_and_photo(self):
        with tempfile.TemporaryDirectory() as folder:
            self.bot.photos = Path(folder)
            self.bot.handle({"message": {"chat": {"id": 1}, "photo": [{"file_id": "a", "width": 90},
                             {"file_id": "b", "width": 320}],
                             "caption": "/them san=befood | ten=Quán A | uudai=Mua 1 tặng 1 | link=https://x.test | het=15/12"}})
            deal = self.bot.store.to_deal(self.bot.store.get(1))
            self.assertTrue(deal.image.startswith("anh/"))
            self.assertEqual((Path(folder) / deal.image[4:]).read_bytes(), b"jpg-b")
        item = web.entry(deal, NOW, False)
        self.assertEqual((item["head"], item["shop"], item["cat"]), ("Mua 1 tặng 1", "Quán A", "Giao đồ ăn"))
        text = self.tg.calls[-1][1]["text"]
        self.assertIn("Quán A", text)
        self.assertNotIn("cần xem tay", text)
        self.send("/them san=befood | ten=Quán A | uudai=Freeship | link=https://x.test | het=15/12")
        self.assertEqual(len(self.bot.store.rows()), 2)  # hai ưu đãi của cùng quán

    def test_remove(self):
        self.send("/them san=befood | ten=Quán A | uudai=Freeship | link=https://x.test | het=15/12")
        self.bot.dirty = False
        self.send("/xoa quán a")
        self.assertIn("Đã gỡ 1", self.tg.calls[-1][1]["text"])
        self.assertTrue(self.bot.dirty)
        self.send("/ds")
        self.assertNotIn("Quán A", self.tg.calls[-1][1]["text"])

    def test_food_offer_without_code(self):
        for amount in ("21k", "24k"):
            self.send(f"/them san=grabfood | ten=Quán B | giam={amount} | toithieu=80k | het=15/12")
        self.assertEqual(len(self.bot.store.rows()), 2)
        with self.assertRaises(ValueError):
            sources.parse_manual("san=shopee | ten=Shop | giam=21k", NOW)

    def test_food_hidden_on_web(self):
        self.send("/them san=grabfood | ten=Quán C | giam=21k | het=15/12")
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(web.build(self.bot.store, Path(folder) / "index.html", now=NOW), 0)

    def test_update_command(self):
        self.send("/capnhat")
        self.assertTrue(self.bot.fetch_requested)
        self.send("/capnhat")
        self.assertIn("Đang cập nhật rồi", self.tg.calls[-1][1]["text"])
        self.bot.fetch_requested, self.bot.reporting = False, True
        self.bot.finish_report("Xong")
        self.assertEqual(self.tg.calls[-1][1]["text"], "Xong")
        self.send("/capnhat")
        self.assertIn("Đợi 10 phút", self.tg.calls[-1][1]["text"])

    def test_cloud_build(self):
        records = [{"id": "1", "merchant": "shopee", "end_time": "2099-01-01",
                    "name": "[A]-Giảm 30,000 VNĐ cho đơn tối thiểu 0 VNĐ", "coupons": [{"coupon_code": "C"}]}]
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(cloud.build(records, Path(folder) / "site" / "index.html"), 1)

    def test_cloud_merge(self):
        old = [{"id": 1, "v": "cũ"}, {"id": 2, "end_time": "2026-12-01"}, {"id": 3}]
        new = [{"id": 1, "v": "mới"}]
        merged = cloud.merge(old, new, complete=False, today="2026-12-09")
        self.assertEqual({r["id"]: r.get("v") for r in merged}, {1: "mới", 3: None})
        self.assertEqual(cloud.merge(old, new, complete=True, today="2026-12-09"), new)

    def test_format(self):
        text = fmt_deal(sources.parse_manual(MANUAL, NOW))
        self.assertIn("SHOPEE – Giảm 50% tối đa 100k", text)
        self.assertIn("ABC123", text)


if __name__ == "__main__":
    unittest.main()
