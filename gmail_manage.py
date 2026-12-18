"""Read and unread, stars, archive, spam, Trash and labels. Every change is checked in Gmail."""
import difflib
import re

from .gmail_utils import GmailError, log

# action: (labels to add, labels to remove, what Sera says)
ACTIONS = {
    "read": ((), ("UNREAD",), "marked as read"), "unread": (("UNREAD",), (), "marked as unread"),
    "star": (("STARRED",), (), "starred"), "unstar": ((), ("STARRED",), "no longer starred"),
    "archive": ((), ("INBOX",), "archived"), "inbox": (("INBOX",), ("SPAM",), "moved to the inbox"),
    "important": (("IMPORTANT",), (), "marked as important"), "unimportant": ((), ("IMPORTANT",), "no longer marked as important"),
    "spam": (("SPAM",), ("INBOX",), "reported as spam"), "not spam": (("INBOX",), ("SPAM",), "moved out of spam"),
}


class GmailManager:
    def __init__(self, client):
        self.client = client
        self.last = None            # for "undo": (ids, labels to add, labels to remove)

    def _check(self, ids, has=(), lacks=()):
        for message_id in ids if len(ids) <= 5 else (ids[0], ids[len(ids) // 2], ids[-1]):
            labels = set(self.client.message(message_id, full=False).get("labelIds", []))
            if not set(has) <= labels or labels & set(lacks):
                raise GmailError("Gmail accepted the request, but the email did not change.", "api")

    def change(self, ids, add=(), remove=(), remember=True):
        self.client.change_labels(ids, add, remove)
        self._check(ids, add, remove)
        if remember:
            self.last = (list(ids), tuple(remove), tuple(add))
        log.info("changed %d emails: +%s -%s", len(ids), list(add), list(remove))

    def do(self, action, ids):
        if action == "trash":
            for i in ids:
                self.client.trash(i)
            self._check(ids, has=("TRASH",))
            self.last = (list(ids), "untrash", None)
            return "in the Trash. Gmail keeps it for 30 days" if len(ids) == 1 else "in the Trash. Gmail keeps them for 30 days"
        if action == "restore":
            for i in ids:
                self.client.untrash(i)
            self._check(ids, lacks=("TRASH",))
            self.change(ids, add=("INBOX",), remember=False)
            return "back in the inbox"
        add, remove, said = ACTIONS[action]
        self.change(ids, add, remove)
        return said

    def delete_for_ever(self, message_id):
        self.client.delete_for_ever(message_id)
        try:
            self.client.message(message_id, full=False)
        except GmailError as problem:
            if problem.kind == "missing":
                return
            raise
        raise GmailError("The email is still there.", "api")

    def undo(self):
        if not self.last:
            raise GmailError("There is nothing to undo.", "missing")
        ids, add, remove = self.last
        self.last = None
        if add == "untrash":
            self.do("restore", ids)
        else:
            self.change(ids, add, remove, remember=False)
        return len(ids)

    # ---- labels
    def own_labels(self):
        return [x for x in self.client.labels() if x.get("type") == "user"]

    def find_label(self, spoken):
        name = label_name(spoken).lower()
        mine = {x["name"].lower(): x for x in self.own_labels()}
        if name in mine:
            return mine[name]
        close = difflib.get_close_matches(name, mine, 2, 0.8)
        return mine[close[0]] if len(close) == 1 else None

    def need_label(self, spoken):
        found = self.find_label(spoken)
        if not found:
            names = ", ".join(x["name"] for x in self.own_labels()[:8])
            raise GmailError(f"You have no label called {label_name(spoken)}." + (f" Your labels are {names}." if names else ""), "missing")
        return found

    def create_label(self, spoken):
        name = label_name(spoken)
        if not name:
            raise GmailError("What should the label be called?", "input")
        if name.lower() in {x["name"].lower() for x in self.client.labels(refresh=True)}:
            raise GmailError(f"There is already a label called {name}.", "input")
        self.client.create_label(name)
        if name.lower() not in {x["name"].lower() for x in self.client.labels(refresh=True)}:
            raise GmailError("Gmail did not create the label.", "api")
        return name

    def rename_label(self, spoken, new):
        label, new = self.need_label(spoken), label_name(new)
        self.client.rename_label(label["id"], new)
        if new not in [x["name"] for x in self.client.labels(refresh=True)]:
            raise GmailError("Gmail did not rename the label.", "api")
        return label["name"], new

    def delete_label(self, label):
        self.client.delete_label(label["id"])
        if label["id"] in [x["id"] for x in self.client.labels(refresh=True)]:
            raise GmailError("Gmail did not delete the label.", "api")


def label_name(spoken):
    name = re.sub(r"^(?:the |a |my )?(?:label )?(?:called |named )?|\s+label$", "", spoken.strip(), flags=re.I).strip(" .\"'")
    return name[:1].upper() + name[1:]
