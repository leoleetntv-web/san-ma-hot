"""Shop bán gì: mô tả ngắn ghi tay (tham khảo), chỉ cho thương hiệu biết khá rõ hoặc tên đã nói lên.

Thêm shop: một dòng "một phần tên shop (chữ thường)": "mô tả". Shop không có ở đây thì
thẻ trên web chỉ hiện ngành hàng.
"""

SELLS = {
    "aobongdanet": "áo bóng đá, đồ thể thao",
    "adestech": "điện máy",
    "anlene": "sữa bổ sung canxi",
    "b.o.m cosmetics": "mỹ phẩm",
    "capman": "thời trang nam",
    "cell fusion c": "kem chống nắng, chăm sóc da",
    "colorkey": "son và đồ trang điểm",
    "couple tx": "thời trang nam nữ",
    "cửa hàng nệm": "nệm",
    "david jones": "túi xách",
    "dji": "flycam, camera, gimbal",
    "essager": "cáp sạc, phụ kiện điện thoại",
    "gumac": "thời trang nữ",
    "hafele": "thiết bị bếp, khoá và phụ kiện nhà",
    "happystores": "phụ kiện công nghệ",
    "hla garment": "quần áo",
    "ibasic": "đồ lót, đồ mặc nhà",
    "icon denim": "quần jeans, thời trang nam",
    "jhm phong thủy": "đồ phong thủy",
    "k coffee": "cà phê",
    "krik": "thời trang nam",
    "la roche-posay": "dược mỹ phẩm chăm sóc da",
    "lados": "thời trang nam",
    "langsdom": "tai nghe, phụ kiện âm thanh",
    "limi bags": "túi da nữ",
    "lucas shoes": "giày",
    "lz fashion": "thời trang nam",
    "mark ryden": "balo, túi",
    "messagecoffee": "cà phê",
    "minchan loa": "loa bluetooth",
    "minna cosmetics": "mỹ phẩm",
    "moonbook": "sách luyện thi",
    "mous baby": "đồ cho bé",
    "nerman": "chăm sóc cá nhân cho nam",
    "nonglamfood": "nông sản và trái cây sấy",
    "oral-b": "bàn chải, chăm sóc răng miệng",
    "orico": "phụ kiện máy tính, hộp ổ cứng",
    "panasonic": "đồ điện gia dụng",
    "phi boutique": "thời trang nam",
    "phân thuốc vi sinh": "phân bón vi sinh",
    "saffron": "nhụy hoa nghệ tây",
    "supersports": "giày dép, đồ thể thao",
    "sắc ngọc khang": "chăm sóc da",
    "tabalo": "đồ du lịch, dã ngoại",
    "tecno": "điện thoại, phụ kiện",
    "mocotics": "tinh dầu",
    "toshiko": "ghế massage, máy tập",
    "varo helmets": "mũ bảo hiểm",
    "xtep": "giày và đồ thể thao",
}


def sells(shop):
    name = " ".join(shop.lower().split())
    return next((text for key, text in SELLS.items() if key in name), "")
