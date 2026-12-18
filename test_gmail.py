"""Checks Gmail on YOUR account, step by step, without the microphone.

Run in the project folder:   python test_gmail.py
It asks before it sends anything. The test emails go only to your own address, and are moved to Trash at the end.
Your other emails are only read, never changed. The result is also saved in gmail_test_report.txt.
"""
import os
import sys
import tempfile
import time
import webbrowser
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True, encoding="utf-8-sig")
except ImportError:
    pass

from sera_gmail import gmail_attachments as files
from sera_gmail.gmail_client import GmailClient
from sera_gmail.gmail_contacts import Person
from sera_gmail.gmail_manage import GmailManager
from sera_gmail.gmail_read import GmailReader
from sera_gmail.gmail_reply import forward, reply
from sera_gmail.gmail_search import to_query
from sera_gmail.gmail_send import Draft, GmailSender
from sera_gmail.gmail_utils import GmailError

REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gmail_test_report.txt")


class Skip(Exception):
    pass


class Check:
    def __init__(self, client=None, ask=input, show=print, browser=webbrowser.open):
        self.client = client or GmailClient(notify=show)
        self.ask, self.show, self.browser = ask, show, browser
        self.reader, self.sender, self.manager = GmailReader(self.client), GmailSender(self.client), GmailManager(self.client)
        self.stamp = datetime.now().strftime("%d%m%H%M%S")
        self.subject, self.label = f"SERA test {self.stamp}", f"SERA test {self.stamp}"
        self.sent, self.mail, self.may_send, self.results = [], None, False, []
        self.folder = tempfile.mkdtemp(prefix="sera_gmail_test_")

    # ---- helpers
    def need_mail(self):
        if self.mail is None:
            raise Skip("needs the test email from step 8")
        return self.mail

    def send(self, draft):
        if not self.may_send:
            raise Skip("you did not allow test emails")
        if {p.address.lower() for p in draft.people()} != {self.client.me()}:
            raise GmailError("Stopped: this test would have gone to another person.")
        key = self.sender.send(draft)
        self.sent.append(key)
        return key

    def labels(self):
        return set(self.client.message(self.need_mail().id, full=False).get("labelIds", []))

    # ---- the 20 checks
    def authentication(self):
        me = self.client.me()
        self.show(f"      Signed in as {me}")

    def open_gmail(self):
        self.browser(f"https://mail.google.com/mail/?authuser={self.client.me()}#inbox")
        if self.ask("      Did your Gmail inbox open in the browser? (yes/no) ").strip().lower() not in ("y", "yes"):
            raise GmailError("the inbox did not open")

    def read_latest(self):
        mail = self.reader.latest()
        if mail is None:
            raise Skip("your inbox is empty")
        self.show(f"      Latest: {mail.line()}  ({len(mail.body)} characters of text)")
        self.latest = mail

    def read_unread(self):
        found = self.reader.find("is:unread in:inbox", 1)
        self.show(f"      {self.reader.unread_count()} unread in the inbox" + (f"; the first is {found[0].line()}" if found else ""))
        if found and "UNREAD" not in self.client.message(found[0].id, full=False)["labelIds"]:
            raise GmailError("the unread state was changed")

    def search(self):
        query, _ = to_query("emails with attachments from the last 30 days")
        self.show(f"      Search language: {query}; {len(self.client.find_ids(query, 5))} found (at most 5 shown)")

    def particular_sender(self):
        mail = getattr(self, "latest", None)
        if mail is None:
            raise Skip("your inbox is empty")
        found = self.reader.find(f"from:{mail.sender}", 3)
        if not found or any(m.sender != mail.sender for m in found):
            raise GmailError("the search returned a different sender")

    def create_draft(self):
        me = self.client.me()
        key = self.sender.save(Draft(to=[Person(me, me)], subject=self.subject + " draft", body="This is a draft."))
        self.client.delete_draft(key)
        if self.client.draft_exists(key):
            raise GmailError("the draft was not removed again")

    def send_test(self):
        self.may_send = self.ask(f"      May I send 4 test emails to your own address, {self.client.me()}? (yes/no) ").strip().lower() in ("y", "yes")
        path = os.path.join(self.folder, "sera_test.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("Test attachment of SERA AI\n")
        me = self.client.me()
        key = self.send(Draft(to=[Person(me, me)], subject=self.subject, body="Hello from SERA.", files=[path]))
        self.mail = self.reader.get(key)

    def upload_attachment(self):
        if [a.name for a in self.need_mail().attachments] != ["sera_test.txt"]:
            raise GmailError("the sent email has no attachment")

    def reply(self, everyone=False):
        mail = self.need_mail()
        key = self.send(reply(mail, "Reply to all." if everyone else "Reply.", self.client.me(), everyone))
        answer = self.reader.get(key)
        if answer.thread_id != mail.thread_id:
            raise GmailError("the reply is not in the same conversation")

    def reply_all(self):
        self.reply(everyone=True)

    def forward(self):
        me = self.client.me()
        sent = self.reader.get(self.send(forward(self.client, self.need_mail(), [Person(me, me)], "Forward.")))
        if not sent.attachments:
            raise GmailError("the attachment was not passed on")

    def read_and_unread(self):
        for action in ("unread", "read"):
            self.manager.do(action, [self.need_mail().id])          # each change is read back from Gmail

    def star(self):
        for action in ("star", "unstar"):
            self.manager.do(action, [self.need_mail().id])

    def archive(self):
        self.manager.do("archive", [self.need_mail().id])
        self.manager.undo()

    def create_label(self):
        self.client.create_label(self.label)
        if not any(x["name"] == self.label for x in self.client.labels(refresh=True)):
            raise GmailError("the label was not created")

    def apply_label(self):
        label = next((x for x in self.client.labels(refresh=True) if x["name"] == self.label), None)
        if label is None:
            raise Skip("needs the label from step 16")
        self.manager.change([self.need_mail().id], add=(label["id"],))

    def download_attachment(self):
        mail, folder = self.need_mail(), os.path.join(self.folder, "download")
        saved, _ = files.download(self.client, mail, mail.attachments, folder)
        with open(saved[0], encoding="utf-8") as file:
            if file.read().strip() != "Test attachment of SERA AI":
                raise GmailError("the downloaded file is different")

    def expired_login(self):
        creds = getattr(self.client.auth, "_creds", None)
        if creds is not None:
            creds.token = "expired"                                 # only in memory; token.json stays as it is
        self.client._me = None
        self.client.me()

    def network_failure(self):
        count = []

        class Broken:
            def __init__(self, request):
                self.request = request

            def execute(self):
                count.append(1)
                if len(count) == 1:
                    raise ConnectionError("pretend that the network failed once")
                return self.request.execute()
        self.client.call(lambda s: Broken(s.users().getProfile(userId="me")))
        if len(count) != 2:
            raise GmailError("the request was not repeated")

    def clean_up(self):
        for key in self.sent:
            self.client.trash(key)
        for label in self.client.labels(refresh=True):
            if label["name"] == self.label:
                self.client.delete_label(label["id"])
        if self.sent:
            self.show("The test emails are in Trash, and the test label is removed.")

    def run(self):
        steps = [("Authentication", self.authentication), ("Open Gmail", self.open_gmail), ("Read the latest email", self.read_latest),
                 ("Read unread emails", self.read_unread), ("Search", self.search), ("Read emails of one sender", self.particular_sender),
                 ("Create a draft", self.create_draft), ("Send a test email", self.send_test), ("Reply", self.reply), ("Reply all", self.reply_all),
                 ("Forward", self.forward), ("Mark unread and read", self.read_and_unread), ("Star and unstar", self.star), ("Archive and undo", self.archive),
                 ("Upload an attachment", self.upload_attachment), ("Create a label", self.create_label), ("Apply a label", self.apply_label),
                 ("Download an attachment", self.download_attachment), ("Recover from an expired login", self.expired_login),
                 ("Recover from a network failure", self.network_failure)]
        for number, (name, step) in enumerate(steps, 1):
            self.show(f"{number:2}. {name} ...")
            start = time.monotonic()
            try:
                step()
                result, why = "PASS", ""
            except Skip as reason:
                result, why = "SKIP", str(reason)
            except Exception as error:                  # one failed check must not stop the others
                result, why = "FAIL", str(error) if isinstance(error, GmailError) else f"{type(error).__name__}: {error}"
            self.results.append((number, name, result, why))
            self.show(f"      {result}  {why}  ({time.monotonic() - start:.1f} s)")
            if number == 1 and result == "FAIL":
                break
        try:
            if self.results[0][2] == "PASS":
                self.clean_up()
        except Exception as error:
            self.show(f"Please move the emails called '{self.subject}' to Trash yourself: {error}")
        return self.results


def main():
    results = Check().run()
    count = {k: sum(r[2] == k for r in results) for k in ("PASS", "FAIL", "SKIP")}
    lines = [f"SERA Gmail test, {datetime.now():%d %B %Y %H:%M}"] + [f"{n:2}. {r:4}  {name}  {why}".rstrip() for n, name, r, why in results]
    lines.append(f"{count['PASS']} passed, {count['FAIL']} failed, {count['SKIP']} skipped, {20 - len(results)} not started")
    with open(REPORT, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    return 1 if count["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
