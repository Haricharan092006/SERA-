"""All requests to the Gmail API. The other modules never talk to Google directly."""
import base64
import io

from .gmail_auth import GmailAuth, permanent_delete_allowed
from .gmail_utils import GmailError, log, run


class GmailClient:
    def __init__(self, auth=None, notify=lambda text: None):
        self.auth = auth or GmailAuth(notify)
        self._me = None
        self._labels = None

    def call(self, build, safe_to_repeat=True, service="gmail"):
        """build gets the service and returns a request. An expired login is renewed once."""
        version = "v1"
        for attempt in (1, 2):
            try:
                return run(build(self.auth.service(service, version)), safe_to_repeat)
            except GmailError as problem:
                if attempt == 1 and problem.kind == "login":
                    self.auth.forget()
                    continue
                raise

    # ---- account
    def me(self):
        if self._me is None:
            self._me = self.call(lambda s: s.users().getProfile(userId="me"))["emailAddress"].lower()
        return self._me

    # ---- messages
    def find_ids(self, query="", limit=10, labels=None, spam_trash=False):
        ids, page = [], None
        while len(ids) < limit:
            size = min(100, limit - len(ids))
            args = {"userId": "me", "q": query, "maxResults": size, "includeSpamTrash": spam_trash}
            if labels:
                args["labelIds"] = labels
            if page:
                args["pageToken"] = page
            answer = self.call(lambda s: s.users().messages().list(**args))
            ids += [m["id"] for m in answer.get("messages", [])]
            page = answer.get("nextPageToken")
            if not page:
                break
        return ids[:limit]

    def message(self, message_id, full=True):
        args = {"userId": "me", "id": message_id, "format": "full" if full else "metadata"}
        if not full:
            args["metadataHeaders"] = ["From", "To", "Cc", "Subject", "Date", "Reply-To", "Message-ID", "References", "List-Unsubscribe"]
        return self.call(lambda s: s.users().messages().get(**args))

    def thread(self, thread_id, full=False):
        args = {"userId": "me", "id": thread_id, "format": "full" if full else "metadata"}
        return self.call(lambda s: s.users().threads().get(**args)).get("messages", [])

    def attachment(self, message_id, attachment_id):
        data = self.call(lambda s: s.users().messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id)).get("data", "")
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))

    def change_labels(self, ids, add=(), remove=()):
        for start in range(0, len(ids), 1000):
            body = {"ids": ids[start:start + 1000], "addLabelIds": list(add), "removeLabelIds": list(remove)}
            self.call(lambda s: s.users().messages().batchModify(userId="me", body=body))

    def trash(self, message_id):
        return self.call(lambda s: s.users().messages().trash(userId="me", id=message_id))

    def untrash(self, message_id):
        return self.call(lambda s: s.users().messages().untrash(userId="me", id=message_id))

    def delete_for_ever(self, message_id):
        if not permanent_delete_allowed():
            raise GmailError("Deleting for ever is turned off.", "permission")
        self.call(lambda s: s.users().messages().delete(userId="me", id=message_id), safe_to_repeat=False)

    # ---- labels
    def labels(self, refresh=False):
        if self._labels is None or refresh:
            self._labels = self.call(lambda s: s.users().labels().list(userId="me")).get("labels", [])
        return self._labels

    def label_counts(self, label_id):
        return self.call(lambda s: s.users().labels().get(userId="me", id=label_id))

    def create_label(self, name):
        body = {"name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"}
        label = self.call(lambda s: s.users().labels().create(userId="me", body=body), safe_to_repeat=False)
        self._labels = None
        return label

    def rename_label(self, label_id, name):
        label = self.call(lambda s: s.users().labels().patch(userId="me", id=label_id, body={"name": name}))
        self._labels = None
        return label

    def delete_label(self, label_id):
        self.call(lambda s: s.users().labels().delete(userId="me", id=label_id), safe_to_repeat=False)
        self._labels = None

    # ---- drafts. Sending goes through a draft: Gmail removes the draft when it is sent, so Sera
    # can always find out whether a failed request was sent or not.
    def create_draft(self, raw, thread_id=None):
        message = {"threadId": thread_id} if thread_id else {}
        if len(raw) < 3_000_000:
            message["raw"] = base64.urlsafe_b64encode(raw).decode()
            args = {"userId": "me", "body": {"message": message}}
        else:
            from googleapiclient.http import MediaIoBaseUpload
            args = {"userId": "me", "body": {"message": message},
                    "media_body": MediaIoBaseUpload(io.BytesIO(raw), mimetype="message/rfc822", resumable=True)}
        return self.call(lambda s: s.users().drafts().create(**args), safe_to_repeat=False)["id"]

    def draft_exists(self, draft_id):
        try:
            self.call(lambda s: s.users().drafts().get(userId="me", id=draft_id, format="minimal"))
            return True
        except GmailError as problem:
            if problem.kind == "missing":
                return False
            raise

    def send_draft(self, draft_id):
        return self.call(lambda s: s.users().drafts().send(userId="me", body={"id": draft_id}), safe_to_repeat=False)

    def delete_draft(self, draft_id):
        self.call(lambda s: s.users().drafts().delete(userId="me", id=draft_id))
        log.info("draft removed")

    # ---- contacts (Google People API)
    def people(self, build):
        return self.call(build, service="people")
