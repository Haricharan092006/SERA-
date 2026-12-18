
import difflib
import re
import time

from sera_browser import browser


class SeraWhatsApp:

    URL = "https://web.whatsapp.com"

    # WhatsApp changes its page from time to time. If something stops working,
    # these are the lines to repair.
    SEARCH_BOX = ('#side input[type="text"], #side [role="textbox"], '
                  '#side [contenteditable="true"]')
    CHAT_NAMES = "#pane-side span[title]"
    CHAT_HEADER = '#main header span[title], #main header span[dir="auto"]'
    INCOMING = "#main .message-in"

    def __init__(self):
        self.ready = False
        self.current_contact = None
        self.pending_message = None
        self.problem = ""       # why the last action failed, in words that Sera can say

    # -------------------------------
    # LOGIN AND CONNECTION
    # -------------------------------

    def open(self):
        # Do not load the page again when WhatsApp is already there.
        if self.check_login():
            browser.page.bring_to_front()
            return True
        if not browser.open(self.URL):
            return False

        print("[WhatsApp] Waiting for WhatsApp Web...")
        print("[WhatsApp] Scan the QR code if requested.")

        try:
            browser.page.locator("#side").wait_for(
                state="visible",
                timeout=120000
            )

            self.ready = True
            print("[WhatsApp] Login verified.")
            return True

        except Exception as error:
            print("[WhatsApp Login Error]:", repr(error))
            self.ready = False
            return False

    def check_login(self):
        if not browser.valid_page() or not browser.page.url.startswith(self.URL):
            self.ready = False
            return False

        try:
            browser.page.locator("#side").wait_for(
                state="visible",
                timeout=4000
            )
            self.ready = True
            return True

        except Exception:
            self.ready = False
            return False

    # -------------------------------
    # CONTACT SEARCH
    # -------------------------------

    def search_contact(self, name):
        self.problem = ""
        if not self.check_login() and not self.open():
            self.problem = "WhatsApp is not logged in. Scan the code in Chrome with your phone first."
            return False

        name = name.strip()
        if not name:
            return False

        try:
            search = browser.page.locator(self.SEARCH_BOX).first
            search.wait_for(state="visible", timeout=10000)
            search.click()
            browser.page.keyboard.press("Control+A")
            browser.page.keyboard.press("Backspace")
            browser.page.keyboard.insert_text(name)
            browser.page.wait_for_timeout(1800)
            print("[WhatsApp] Searching for:", name)
            return True

        except Exception as error:
            print("[WhatsApp Search Error]:", repr(error))
            self.problem = "I could not use the WhatsApp search box."
            return False

    def find_names(self, name):
        """Chats that match: the exact name alone, or else every name that contains the words."""
        wanted = " ".join(name.lower().split())
        names = []
        for item in browser.page.locator(self.CHAT_NAMES).all()[:40]:
            title = (item.get_attribute("title") or "").strip()
            if title and len(title) < 80 and title not in names:
                names.append(title)
        exact = [n for n in names if " ".join(n.lower().split()) == wanted]
        if exact:
            return exact
        return [n for n in names if re.search(r"(?<!\w)" + re.escape(wanted) + r"(?!\w)", n.lower())]

    def similar_name(self, name):
        """One name that sounds nearly the same: 'meghna svit' finds 'Meghana Svit'.

        WhatsApp itself needs the right spelling, so search for short parts of
        the name and compare the results here.
        """
        wanted = " ".join(name.lower().split())
        words = wanted.split()
        parts = list(dict.fromkeys([w for w in words if len(w) > 2] + [w[:3] for w in words if len(w) > 3]))
        names = []
        for part in parts[:5]:
            if not self.search_contact(part):
                break
            for item in browser.page.locator(self.CHAT_NAMES).all()[:40]:
                title = (item.get_attribute("title") or "").strip()
                if title and len(title) < 80 and title not in names:
                    names.append(title)

        def likeness(title):
            title = " ".join(title.lower().split())
            whole = difflib.SequenceMatcher(None, wanted, title).ratio()
            if len(words) == 1:         # only a first name was said
                whole = max([whole] + [difflib.SequenceMatcher(None, wanted, w).ratio() for w in title.split()])
            return whole
        ranked = sorted(names, key=likeness, reverse=True)
        if not ranked or likeness(ranked[0]) < 0.8:
            return []
        close = [n for n in ranked if likeness(ranked[0]) - likeness(n) < 0.08]
        if len(close) == 1:
            print("[WhatsApp] Heard:", name, "- closest contact:", close[0])
            self.search_contact(close[0])
        return close

    def header_texts(self):
        header = browser.page.locator(self.CHAT_HEADER)
        return [(h.get_attribute("title") or h.inner_text()).strip() for h in header.all()[:6]]

    def chat_title(self):
        """Name of the open chat, without status lines such as 'online'."""
        status = re.compile(r"^(?:online|typing.*|recording.*|last seen.*|click here.*|select for.*|)$", re.I)
        return next((t for t in self.header_texts() if not status.match(t)), "")

    def use_open_chat(self):
        """Work with the chat that is on the screen."""
        if not self.check_login():
            return False
        self.current_contact = self.chat_title() or None
        self.pending_message = None
        return self.current_contact is not None

    def open_chat(self, name):
        if not self.search_contact(name):
            return False

        try:
            found = self.find_names(name) or self.similar_name(name)
            if not found:
                self.problem = f"I could not find {name} in WhatsApp."
                return False
            if len(found) > 1:
                self.problem = (f"I found more than one match for {name}: " + ", ".join(found[:4])
                                + ". Please say the full name.")
                return False

            for item in browser.page.locator(self.CHAT_NAMES).all()[:40]:
                if (item.get_attribute("title") or "").strip() == found[0]:
                    item.click()
                    break

            browser.page.locator("#main footer").wait_for(state="visible", timeout=10000)
            browser.page.wait_for_timeout(700)

            if found[0] not in self.header_texts():
                self.problem = f"WhatsApp did not open the chat with {found[0]}, so I stopped."
                return False

            self.current_contact = found[0]
            self.pending_message = None
            print("[WhatsApp] Chat opened:", found[0])
            return True

        except Exception as error:
            print("[WhatsApp Open Chat Error]:", repr(error))
            self.problem = "I could not open that chat."
            return False

    # -------------------------------
    # READ MESSAGES
    # -------------------------------

    def read_messages(self):
        if not self.check_login():
            return "WhatsApp is not connected."

        try:
            chat = browser.page.locator("#main")

            chat.wait_for(
                state="visible",
                timeout=10000
            )

            messages = []
            for item in browser.page.locator(self.INCOMING).all()[-10:]:
                parts = item.locator("span.selectable-text, [data-pre-plain-text]").all_inner_texts()
                message = parts[0].strip() if parts else ""
                if message:
                    messages.append(message)

            if not messages:
                return (
                    "I could not find readable incoming text "
                    "messages in the open chat."
                )

            return "\n".join(messages[-5:])

        except Exception as error:
            print("[WhatsApp Read Error]:", repr(error))
            return "I could not read this chat."

    # -------------------------------
    # PREPARE MESSAGE
    # -------------------------------

    def send_message(self, message):
        if not self.check_login():
            return False

        if not message or not message.strip():
            return False

        try:
            chat = browser.page.locator("#main")

            message_box = chat.locator(
                'footer [contenteditable="true"]'
            ).last

            message_box.wait_for(
                state="visible",
                timeout=10000
            )

            message = message.strip()

            message_box.click()
            browser.page.keyboard.press("Control+A")
            browser.page.keyboard.press("Backspace")
            browser.page.keyboard.insert_text(message)

            self.pending_message = message

            print("[WhatsApp] Message prepared.")
            print("[WhatsApp] Waiting for your confirmation.")

            return True

        except Exception as error:
            print("[WhatsApp Prepare Error]:", repr(error))
            return False

    # -------------------------------
    # CONFIRM AND SEND MESSAGE
    # -------------------------------

    def times_visible(self, message):
        """How often the text stands in the chat, not counting the message box."""
        return browser.page.evaluate(
            """(text) => {
                const tidy = (s) => s.replace(/\\s+/g, " ");
                const main = document.querySelector("#main");
                if (!main) return 0;
                const footer = main.querySelector("footer");
                const count = (s) => tidy(s).split(tidy(text)).length - 1;
                return count(main.innerText) - (footer ? count(footer.innerText) : 0);
            }""", message.strip()[:60])

    def confirm_send(self):
        self.problem = ""
        if not self.check_login():
            return False

        if not self.pending_message:
            print("[WhatsApp] No pending message.")
            return False

        message = self.pending_message

        try:
            chat = browser.page.locator("#main")

            message_box = chat.locator(
                'footer [contenteditable="true"]'
            ).last

            if not message_box.is_visible():
                return False

            # You may have clicked another chat while Sera was asking.
            if self.current_contact not in self.header_texts():
                print("[WhatsApp] Open chat:", self.header_texts(), "expected:", self.current_contact)
                self.problem = "The open chat changed, so I sent nothing."
                return False
            if " ".join(message_box.inner_text().split()) != " ".join(message.split()):
                print("[WhatsApp] The message box was changed. Nothing was sent.")
                self.problem = "The text in the message box changed, so I sent nothing."
                return False
            before = self.times_visible(message)

            message_box.press("Enter")
            self.pending_message = None     # never send the same message twice

            # Verify that a new outgoing message with this text appears.
            for _ in range(20):
                browser.page.wait_for_timeout(500)
                if self.times_visible(message) > before:
                    break
            else:
                print("[WhatsApp] Send was attempted, but could not be verified.")
                self.problem = "I pressed send, but I cannot see the message in the chat. Please check WhatsApp."
                return False

            print("[WhatsApp] Outgoing message is visible.")
            return True

        except Exception as error:
            print("[WhatsApp Send Error]:", repr(error))
            return False

    def cancel_message(self):
        self.pending_message = None

        try:
            if self.check_login():
                message_box = browser.page.locator(
                    '#main footer [contenteditable="true"]'
                ).last

                if message_box.is_visible():
                    message_box.fill("")

            return True

        except Exception:
            return False

    # -------------------------------
    # VOICE / VIDEO CALL
    # -------------------------------

    def start_call(self, call_type="video"):
        if not self.check_login():
            return False

        call_type = call_type.lower().strip()

        if call_type not in ("video", "voice"):
            return False

        try:
            chat = browser.page.locator("#main")

            chat.wait_for(
                state="visible",
                timeout=10000
            )

            if call_type == "video":
                names = [
                    "Video call",
                    "Start video call"
                ]
            else:
                names = [
                    "Voice call",
                    "Audio call",
                    "Start voice call"
                ]

            button = None

            for name in names:
                candidate = browser.page.get_by_role(
                    "button",
                    name=re.compile(
                        re.escape(name),
                        re.I
                    )
                ).first

                if candidate.count() and candidate.is_visible():
                    button = candidate
                    break

            if button is None:
                print(
                    "[WhatsApp] Call button not found. "
                    "This WhatsApp Web session may not support "
                    "this call control."
                )
                return False

            button.click(timeout=5000)

            time.sleep(2)

            print(
                "[WhatsApp] "
                + call_type.capitalize()
                + " call button clicked."
            )

            return True

        except Exception as error:
            print("[WhatsApp Call Error]:", repr(error))
            return False

    def end_call(self):
        if not self.check_login():
            return False

        try:
            button = browser.page.get_by_role(
                "button",
                name=re.compile(
                    r"end call|hang up",
                    re.I
                )
            ).last

            if not button.count() or not button.is_visible():
                print("[WhatsApp] End-call button not found.")
                return False

            button.click(timeout=5000)
            print("[WhatsApp] End-call button clicked.")
            return True

        except Exception as error:
            print("[WhatsApp End Call Error]:", repr(error))
            return False


whatsapp = SeraWhatsApp()
