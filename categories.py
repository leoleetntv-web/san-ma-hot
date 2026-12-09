"""Đoán ngành hàng từ tên shop (dữ liệu AccessTrade chỉ ghi "Other").

Quy tắc xét từ trên xuống, khớp cái đầu tiên. Shop bị xếp sai: thêm tên (chữ thường)
vào đúng nhóm. Từ thường phải đứng đầu một từ; từ có dấu * khớp ở bất kỳ đâu.
"""
import re

RULES = [
    ("Mẹ & Bé", "mẹ cá heo|baby*|kids*|enfa|anlene|bé!|bỉm|sơ sinh|pediasure|hipp|molfix|moony|bobby"),
    ("Sách", "sách|book*|fahasa|newshop"),
    ("Trang sức", "trang sức|jewel*|kim cương|bạc!|amethyst|pnj|vòng|rayban|veithdia|oakley|kính|đồng hồ|watch!"),
    ("Thể thao & Xe", "sport*|thể thao|aobongda|mũ bảo hiểm|helmet*|phượt|ô tô|howdi|therabody|găng tay|"
                      "xe!|motor*|motul|auto*|phụ tùng|xemay*|camel crown|camelcrown|kamito|xtep|tabalo"),
    ("Mỹ phẩm", "beauty*|cosmetic*|mỹ phẩm|skin*|l'oreal|garnier|la roche|nuxe|ohui|black rouge|colorkey|"
                "carslan|cocoon|cocolux|sắc ngọc|vrose|paula|bindi|beplain|sur.medic|make up|evoluderm|kao!|"
                "mocotics|tinh dầu|moody|akuma|meiyanqiong|hân korea|kenvue|chăm sóc|laneige|etude|"
                "theface*|nivea|lanbena|caryophy|cnp|d'alba|su:m37|flower knows|pixie|watsons|usolab|lamer"),
    ("Sức khỏe", "dược|health*|supplement*|nature's way|herb*|thảo mộc|centrum|sensodyne|dhc|goodseed|"
                 "reckitt|y tế|maxcare|codeage|enzyco|oral-b|dettol|opella|livespo|skyn|saffron|"
                 "bông bạch tuyết|stretcheal|abcare"),
    ("Thực phẩm", "food*|farm*|mart!|coffee*|cà phê|thực phẩm|hải sản|haisan|vifon|th true|trà!|chè!|"
                  "bánh|nông sản|onfod|hạt|nuts|đặc sản|nước mắm|gia vị|dừa|trung nguyên|sữa|lafooco"),
    ("Điện tử", "panasonic|toshiko|gntek|tech*|công nghệ|công nghê|máy tính|audio|loa!|dji|huawei|ugreen|"
                "orico|tenda|ezviz|western digital|battery*|hoco*|langsdom|dreame|bear!|kemei|wolf|zolele|"
                "dwin|điện|camera|jbl|edifier|tp-link|tecno|tronsmart|essager|robot|usb|enchen"),
    ("Thời trang", "fashion*|thời trang|boutique|closet|shoes|giày|canifa|lados|denim|jeans|underwear|"
                   "nội y|bra!|wear*|clothing|garment|couple|men!|ceffylo|capman|club!|lug!|túi|balo|bag*|"
                   "polido|annakiki|jamlos|somehow|monster|jursue|zee!|tihon|trendy|lucas|hla|361|lyd|"
                   "midori|vascara|david jones|mark ryden|krik|onoff|tất!|áo!|citymen|menspe"),
    ("Nhà cửa", "home*|house*|nệm|bedding|ghế|decor|nội thất|gỗ|kệ|nhà tắm|hafele|phân bón|phân thuốc|nông nghiệp"),
    ("Đồ dùng", "deli!|sunhouse|wika|lock&lock|văn phòng|vanphong|hồng hà|tiện ích|gia dụng|đồ dùng|bếp|"
                "bep!|cook!|corèle|kangaroo|gaabor|hộp giấy|pentel|in ấn|vinprint|finish|ecoclean|magic|gift*"),
]
# Thứ tự hiển thị trên web (khác thứ tự ưu tiên khi xét ở trên).
CATEGORIES = ["Giao đồ ăn", "Thời trang", "Trang sức", "Đồ dùng", "Nhà cửa", "Mỹ phẩm", "Điện tử",
              "Mẹ & Bé", "Sức khỏe", "Thực phẩm", "Thể thao & Xe", "Sách", "Khác"]


def _pattern(words):
    parts = []
    for word in words.split("|"):
        if word.endswith("*"):
            parts.append(re.escape(word[:-1]))
        elif word.endswith("!"):  # phải là một từ trọn vẹn
            parts.append(rf"(?<![^\W_]){re.escape(word[:-1])}(?![^\W_])")
        else:
            parts.append(rf"(?<![^\W_]){re.escape(word)}")
    return re.compile("|".join(parts))


_COMPILED = [(name, _pattern(words)) for name, words in RULES]


def category_of(shop):
    text = shop.lower()
    return next((name for name, pattern in _COMPILED if pattern.search(text)), "Khác")
