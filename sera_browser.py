import os
import re
import time
from urllib.parse import quote_plus, urlparse

from playwright.sync_api import (
    sync_playwright,
    TimeoutError as PlaywrightTimeoutError
)


class SeraBrowser:

    def __init__(self):
        self.playwright = None
        self.context = None
        self.page = None

        self.profile = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "sera_chrome_profile"
        )

    def start(self):
        try:
            if self.page and not self.page.is_closed():
                return True

            # The tab was closed by hand, but the window is still open.
            if self.context:
                try:
                    self.page = self.context.new_page()
                    return True
                except Exception:
                    pass
            self.stop()         # the window was closed: start again cleanly

            self.playwright = sync_playwright().start()

            self.context = self.playwright.chromium.launch_persistent_context(
            user_data_dir=self.profile,
            channel="chrome",
            headless=False,
            no_viewport=True,
            args=["--start-maximized"],
            )

            # Only WhatsApp may use the microphone and camera, for calls. Other websites must ask.
            self.context.grant_permissions(
                ["microphone", "camera"], origin="https://web.whatsapp.com"
            )

            pages = self.context.pages
            self.page = pages[0] if pages else self.context.new_page()

            self.page.bring_to_front()
            print("[Sera Browser] Chrome automation ready.")
            return True

        except Exception as error:
            print("[Sera Browser Error]:", repr(error))
            self.stop()
            return False

    def valid_page(self):
        return (
            self.page is not None
            and not self.page.is_closed()
        )

    def open(self, address):
        if not self.start():
            return False

        try:
            address = address.strip()

            if not address.startswith(("http://", "https://")):
                address = "https://" + address

            parsed = urlparse(address)
            if not parsed.hostname or " " in parsed.hostname:
                return False

            self.page.goto(
                address,
                wait_until="domcontentloaded",
                timeout=30000
            )

            self.page.bring_to_front()
            print("[Sera Browser] Opened:", self.page.url)
            return True

        except Exception as error:
            print("[Browser Navigation Error]:", repr(error))
            return False

    def search_google(self, query):
        if not query.strip():
            return False

        return self.open(
            "https://www.google.com/search?q=" +
            quote_plus(query)
        )

    def search_youtube(self, query):
        if not query.strip():
            return False

        return self.open(
            "https://www.youtube.com/results?search_query=" +
            quote_plus(query)
        )

    def play_youtube(self, query):
        if not self.search_youtube(query):
            return False

        try:
            video = self.page.locator(
                "ytd-video-renderer a#video-title"
            ).first

            video.wait_for(state="visible", timeout=15000)
            video.click()
            return True

        except Exception as error:
            print("[YouTube Playback Error]:", repr(error))
            return False

    def new_tab(self):
        if not self.start():
            return False

        self.page = self.context.new_page()
        self.page.bring_to_front()
        return True

    def close_tab(self):
        if not self.valid_page():
            return False

        if len(self.context.pages) <= 1:
            self.page.goto("about:blank")
            return True

        old_page = self.page
        old_page.close()

        pages = self.context.pages
        self.page = pages[-1]
        self.page.bring_to_front()
        return True

    def next_tab(self):
        if not self.start():
            return False

        pages = self.context.pages
        if len(pages) < 2:
            return True

        index = pages.index(self.page)
        self.page = pages[(index + 1) % len(pages)]
        self.page.bring_to_front()
        return True

    def previous_tab(self):
        if not self.start():
            return False

        pages = self.context.pages
        if len(pages) < 2:
            return True

        index = pages.index(self.page)
        self.page = pages[(index - 1) % len(pages)]
        self.page.bring_to_front()
        return True

    def scroll(self, direction):
        if not self.valid_page():
            return False

        amount = 650 if direction == "down" else -650
        self.page.evaluate(
            "(amount) => window.scrollBy(0, amount)",
            amount
        )
        return True

    def back(self):
        if not self.valid_page():
            return False

        self.page.go_back()
        return True

    def forward(self):
        if not self.valid_page():
            return False

        self.page.go_forward()
        return True

    def refresh(self):
        if not self.valid_page():
            return False

        self.page.reload(wait_until="domcontentloaded")
        return True

    def read_page(self):
        if not self.valid_page():
            return "Chrome is not open."

        try:
            title = self.page.title()
            content = self.page.locator("body").inner_text(
                timeout=10000
            )

            content = re.sub(r"\n{3,}", "\n\n", content)
            return (title + ". " + content)[:5000]

        except Exception as error:
            print("[Page Reading Error]:", repr(error))
            return "I could not read this webpage."

    def stop(self):
        try:
            if self.context:
                self.context.close()
        except Exception:
            pass

        try:
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass

        self.context = None
        self.playwright = None
        self.page = None


browser = SeraBrowser()
