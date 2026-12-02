from urllib.parse import urlsplit

from playwright.async_api import Error

OPENING = "Đang mở"
OPEN = "Đã mở"
SIGNED_IN = "Đã đăng nhập"
VERIFY = "Cần xác minh"
CLOSED = "Đã đóng"
ERROR = "Lỗi"


async def session_status(page, indicator):
    try:
        if urlsplit(page.url).hostname == "accounts.google.com":
            return VERIFY
        if indicator:
            locator = page.get_by_text(indicator[5:], exact=False) if indicator.startswith("text:") else page.locator(indicator)
            if await locator.first.is_visible():
                return SIGNED_IN
        return OPEN
    except (ValueError, Error):
        return OPEN
