import urllib.parse


def direct_link(url):
    """Lấy link sàn nằm trong link hoa hồng go.isclix.com."""
    parts = urllib.parse.urlsplit(url)
    if parts.netloc == "go.isclix.com":
        return urllib.parse.parse_qs(parts.query).get("url", [url])[0]
    return url
