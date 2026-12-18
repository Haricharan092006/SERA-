"""From a spoken name to the right email address."""
import difflib
import json
import os
import re
import time
from dataclasses import dataclass
from email.utils import getaddresses

from .gmail_utils import PROJECT_DIR, GmailError, log

ALIASES_FILE = os.path.join(PROJECT_DIR, "sera_email_contacts.json")
ADDRESS = re.compile(r"^[a-z0-9](?:[a-z0-9._%+-]{0,62}[a-z0-9_+-])?@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())}


@dataclass(frozen=True)
class Person:
    name: str
    address: str
    sure: bool = True       # False: heard only approximately, so ask first

    def header(self):
        return (self.name, self.address)


def spoken_address(text):
    """'rahul dot sharma at gmail dot com' -> 'rahul.sharma@gmail.com'. Empty when it is not an address."""
    t = " " + text.lower().strip(" .,?!") + " "
    if "@" not in t and not re.search(r" at (?:the rate (?:of )?)?.*(?: dot |\.)", t):
        return ""
    t = re.sub(r" (?:at the rate(?: of)?|at) ", "@", t)
    for word, sign in (("dot", "."), ("period", "."), ("underscore", "_"), ("dash", "-"), ("hyphen", "-"), ("plus", "+")):
        t = re.sub(rf"\s*\b{word}\b\s*", sign, t)
    for word, digit in _NUMBERS.items():
        t = re.sub(rf"\b{word}\b", digit, t)
    t = re.sub(r"\s+", "", t)
    return t if ADDRESS.match(t) else ""


class Contacts:
    def __init__(self, client):
        self.client = client
        self._book, self._read_at = None, 0.0

    # ---- names that you taught Sera
    def aliases(self):
        try:
            with open(ALIASES_FILE, encoding="utf-8") as file:
                data = json.load(file)
            return {k.lower(): v for k, v in data.items() if ADDRESS.match(str(v))}
        except (OSError, ValueError, AttributeError):
            return {}

    def save_alias(self, name, address):
        name, address = plain(name), address.lower()
        if not name or not ADDRESS.match(address):
            raise GmailError("That is not a valid email address.", "input")
        data = self.aliases()
        data[name] = address
        with open(ALIASES_FILE, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)

    # ---- Google Contacts
    def book(self):
        """[(name, address)] from Google Contacts. Empty when you did not allow it."""
        if self._book is not None and time.monotonic() - self._read_at < 900:
            return self._book
        found = []
        for other in (False, True):
            page = None
            for _ in range(10):
                try:
                    if other:
                        answer = self.client.people(lambda s: s.otherContacts().list(
                            readMask="names,emailAddresses", pageSize=1000, **({"pageToken": page} if page else {})))
                        people = answer.get("otherContacts", [])
                    else:
                        answer = self.client.people(lambda s: s.people().connections().list(
                            resourceName="people/me", personFields="names,emailAddresses", pageSize=1000, **({"pageToken": page} if page else {})))
                        people = answer.get("connections", [])
                except GmailError as problem:
                    if problem.kind == "network":
                        raise
                    log.info("Google Contacts are not available (%s); using past emails instead", problem.kind)
                    break
                for p in people:
                    name = (p.get("names") or [{}])[0].get("displayName", "")
                    found += [(name, e["value"].lower()) for e in p.get("emailAddresses", []) if e.get("value")]
                page = answer.get("nextPageToken")
                if not page:
                    break
        self._book, self._read_at = found, time.monotonic()
        return found

    def from_mail(self, name):
        """People with that name in your recent emails."""
        words = re.sub(r"[^\w\s.-]", " ", name).strip()
        if not words:
            return []
        found, me = [], self.client.me()
        for message_id in self.client.find_ids(f'from:"{words}" OR to:"{words}"', 12):
            heads = {h["name"].lower(): h["value"] for h in self.client.message(message_id, full=False).get("payload", {}).get("headers", [])}
            found += [(n, a.lower()) for n, a in getaddresses([heads.get(k, "") for k in ("from", "to", "cc")]) if "@" in a and a.lower() != me]
        return found

    def search(self, spoken):
        """All people that fit the name, best first: exact names, then names that sound alike."""
        wanted = plain(spoken)
        if not wanted:
            return []
        if wanted in ("me", "myself", "my own address"):
            return [Person("me", self.client.me())]
        if wanted in self.aliases():
            return [Person(wanted.title(), self.aliases()[wanted])]
        exact, alike = {}, {}

        def sort(entries):
            for name, address in entries:
                title = plain(name) or re.sub(r"[._\d-]+", " ", address.split("@")[0]).strip()
                if re.search(r"no-?reply|do-?not-?reply", address):
                    continue
                if title == wanted:
                    exact.setdefault(address, (3, name))
                elif set(wanted.split()) <= set(title.split()):
                    exact.setdefault(address, (2, name))
                else:
                    likeness = max([difflib.SequenceMatcher(None, wanted, title).ratio()] + (
                        [difflib.SequenceMatcher(None, wanted, w).ratio() for w in title.split()] if " " not in wanted else []))
                    if likeness >= 0.8:
                        alike.setdefault(address, (likeness, name))
        sort(self.book())
        if not exact:
            sort(self.from_mail(spoken))
        if exact:
            best = max(score for score, _ in exact.values())
            return [Person(n or a, a) for a, (score, n) in exact.items() if score == best]
        return [Person(n or a, a, sure=False) for a, (score, n) in sorted(alike.items(), key=lambda x: -x[1][0])][:5]

    def group(self, spoken):
        """Members of a contact group (label) in Google Contacts, or an empty list."""
        wanted = re.sub(r"\b(?:group|team|everyone in|all of|the)\b", " ", spoken.lower())
        wanted = " ".join(wanted.split())
        try:
            groups = self.client.people(lambda s: s.contactGroups().list(pageSize=200)).get("contactGroups", [])
            match = next((g for g in groups if g.get("groupType") == "USER_CONTACT_GROUP" and g.get("name", "").lower() == wanted), None)
            if not match:
                return []
            names = self.client.people(lambda s: s.contactGroups().get(
                resourceName=match["resourceName"], maxMembers=100)).get("memberResourceNames", [])
            if not names:
                return []
            answer = self.client.people(lambda s: s.people().getBatchGet(resourceNames=names[:100], personFields="names,emailAddresses"))
        except GmailError as problem:
            if problem.kind == "network":
                raise
            return []
        out = []
        for r in answer.get("responses", []):
            p = r.get("person", {})
            if p.get("emailAddresses"):
                out.append(Person((p.get("names") or [{}])[0].get("displayName", ""), p["emailAddresses"][0]["value"].lower()))
        return out


def plain(name):
    name = re.sub(r"\([^)]*\)|[^\w\s]", " ", (name or "").lower())
    name = re.sub(r"^\s*(?:my|the|mr|mrs|ms|dr|sir|madam)\s+", "", name)
    return " ".join(name.split())
