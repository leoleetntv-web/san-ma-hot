# Bot báo mã giảm giá Shopee / TikTok Shop

Cần Python 3.12 trở lên. Không cần cài thêm thư viện.

## Chạy lần đầu

1. Tạo bot bằng @BotFather trên Telegram, lấy token.
2. Sao chép `.env.example` thành `.env`, điền `TELEGRAM_TOKEN`.
3. Chạy `python bot.py`, nhắn bot một tin, bot trả về Chat ID.
4. Điền `OWNER_CHAT_ID`, dừng bot (Ctrl+C) rồi chạy lại.
5. Muốn có kênh: tạo kênh, thêm bot làm quản trị viên, điền `CHANNEL_ID`.
6. Có access key AccessTrade: điền `ACCESSTRADE_KEY`, chạy `python bot.py thu` trước.

## Dùng

Thêm mã trong chat riêng với bot:

    /them san=shopee | ma=ABC123 | giam=50% | toida=100k | het=12/12 23:59 | link=https://...

`/ds` xem các mã còn hạn. Bấm ✅ để đăng lên kênh, ❌ để bỏ.

## Trang web

Bot trên máy tạo bản xem thử `web/index.html` mỗi 15 phút (hoặc chạy `python web.py`). Trang liệt kê mọi
mã còn hạn, trừ mã đã bấm ❌. Muốn người khác xem phải đưa lên
dịch vụ lưu trữ. Bản công khai do GitHub tạo (mục dưới). Muốn ngừng công khai: tắt Pages hoặc xoá kho trên GitHub.

Trang chia theo ngành hàng (đoán từ tên shop, sửa trong `categories.py`) và các khu:
hot nhất, giảm nhiều nhất, sắp hết hạn, sắp diễn ra. Khung giờ chương trình ghi tay
trong `events.txt` vì AccessTrade chỉ cho biết ngày.

Dòng "Shop bán" là mô tả ghi tay trong `shop_info.py` (dữ liệu mã không có thông tin này).
Dữ liệu cũng không cho biết mã áp dụng cho tất cả hay một số sản phẩm, nên thẻ chỉ dẫn
sang danh sách trên Shopee.

## Mã giao đồ ăn

**Đang tạm ẩn trên web** (`SHOW_FOOD = False` trong `web.py`). Bot vẫn nhận lệnh và lưu mã.

AccessTrade không có mã ShopeeFood, GrabFood, beFood (thử ngày 09/12/2026) nên chỉ nhập tay:

    /them san=grabfood | ma=ABC | giam=30k | toithieu=60k | het=15/12

Bắt buộc có `het`. Bot cập nhật web ngay sau khi thêm.

- `/xoa ABC123` (hoặc tên quán) gỡ mục đã đăng.
- `ten=` tên quán. Ưu đãi dạng chữ dùng `uudai=Mua 1 tặng 1` thay cho `giam`.
- Ảnh quán: gửi ảnh và ghi lệnh `/them` vào chú thích. Ảnh được đăng công khai trên web
  (`web/anh/`), nên chỉ dùng ảnh bạn có quyền đăng.

## Web chạy trên GitHub

Nhánh `app` chứa mã nguồn. GitHub Actions (`.github/workflows/web.yml`) chạy `cloud.py`
và đăng lên GitHub Pages, không cần máy bật.

- Lượt **full** (toàn bộ khuyến mãi, nhiều phút): mỗi 2 giờ, do Cron Trigger của Cloudflare
  gọi (`0 */2 * * *`), lịch GitHub làm dự phòng.
- Lượt **quick** (1.000 bản ghi, gộp vào kho full): nút "Cập nhật" trên web.

- Secret `ACCESSTRADE_KEY`: key AccessTrade.
- Variable `AFFILIATE_LINKS=1`: bật link hoa hồng trên web (sau khi được duyệt).
- Variable `UPDATE_URL`: địa chỉ Cloudflare Worker (`worker.js`) cho nút "Cập nhật".
- Sửa giao diện, `events.txt`, ... xong phải commit và push thì web mới đổi.

Mã nhập tay và mã bấm ❌ chỉ có tác dụng trên bot ở máy, không lên web.

## Link hoa hồng

Mặc định bot gửi link Shopee trực tiếp. Sau khi AccessTrade duyệt chiến dịch
"Shopee Việt Nam Smartlink", thêm `AFFILIATE_LINKS=1` vào `.env` rồi khởi động lại.

## Lọc mã tự động

    /loc toithieu=0
    /loc toithieu=99k | giam=20k | phantram=10 | shop=sunhouse
    /loc            xem bộ lọc đang dùng
    /loc tat        tắt lọc

Bộ lọc này áp dụng thêm trên các mã đã qua ngưỡng giữ mã ở dưới.

## Chấm điểm (thang 100)

| Phần | Điểm | Cách tính |
|---|---|---|
| Tỷ lệ tiết kiệm | 50 | tiền giảm ÷ đơn tối thiểu (không có thì giả định 100k); từ 50% là tối đa |
| Trần giảm | 20 | từ 100k là tối đa |
| Độ gấp | 20 | mở trong 2 giờ hoặc hết trong 6 giờ; hết trong 24 giờ được 10 |
| Phạm vi | 10 | toàn sàn 10, riêng shop 3 |

## Mã nào được giữ (web và chat riêng)

| Mức giảm | Điều kiện |
|---|---|
| dưới 20k | bỏ |
| 20k đến 50k | chỉ giữ mã đơn từ 0đ |
| trên 50k | đơn từ 0đ, hoặc tiền giảm ÷ đơn tối thiểu trên 15% |

Mã %: "tiền giảm" là mức trần, tỷ lệ tính tại đơn tối thiểu. Mã nhập tay luôn được giữ.
Sửa ngưỡng ở `core.py` (`MIN_VALUE`, `SMALL_VALUE`, `MIN_RATIO`).

Chat riêng: tối đa 5 mã mỗi 15 phút và 20 mã tự động mỗi ngày (`OWNER_DAILY_LIMIT`),
điểm cao trước. AccessTrade được tải mỗi giờ. Mã từ 70 điểm (và mọi mã nhập tay) có nút đăng kênh.

## Chưa có trong bản này

Lọc theo ngành hàng, nhắc trước giờ săn, nút báo "hết lượt", thống kê hoa hồng.

Bot chỉ chạy khi máy bật và cửa sổ lệnh còn mở. Link nhập tay phải là link tiếp thị
liên kết của bạn thì mới có hoa hồng (tin trên kênh luôn kèm dòng ghi chú).

## Kiểm thử

    python -m unittest
