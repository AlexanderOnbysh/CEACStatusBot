import html

import requests

from .handle import NotificationHandle

TIMEOUT = 30


class TelegramNotificationHandle(NotificationHandle):
    def __init__(self, bot_token: str, chat_id: str) -> None:
        super().__init__()
        self.__chat_id = chat_id
        self.__api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    def _post(self, text: str) -> None:
        try:
            response = requests.post(
                self.__api_url,
                data={"chat_id": self.__chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true"},
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            # str(e) can contain the URL, i.e. the bot token: keep only the exception type.
            raise RuntimeError(f"Telegram unreachable ({type(e).__name__})") from None
        if response.status_code != 200:
            raise RuntimeError(f"Telegram HTTP {response.status_code}: {response.text[:200]}")
        print("Telegram message sent")

    def send(self, result):
        status = result["status"]
        prefix = "🔄" if "Administrative Processing" in status else "✅"
        lines = [f"{prefix} <b>[CEACStatusBot] {html.escape(result['application_num_origin'])}: {html.escape(status)}</b>"]
        if result.get("case_last_updated"):
            lines.append(f"Last updated: {html.escape(result['case_last_updated'])}")
        if result.get("description"):
            lines.append(f"<i>{html.escape(result['description'])}</i>")
        self._post("\n".join(lines))

    def alert(self, text: str) -> None:
        self._post(f"⚠️ <b>[CEACStatusBot]</b> {html.escape(text)}")
