"""Google sign-in (OAuth 2.0). Kept apart from the browser automation.

credentials.json  the app identity that you download from Google Cloud Console
token.json        your sign-in, created by Google's own page in the browser
Both files stay on this computer and must never be shared.
"""
import json
import os

from .gmail_utils import PROJECT_DIR, GmailError, log

CREDENTIALS_FILE = os.getenv("SERA_GMAIL_CREDENTIALS") or os.path.join(PROJECT_DIR, "credentials.json")
TOKEN_FILE = os.getenv("SERA_GMAIL_TOKEN") or os.path.join(PROJECT_DIR, "token.json")

# Read, write, send, label and move to Trash. It cannot delete anything for ever.
MODIFY = "https://www.googleapis.com/auth/gmail.modify"
# Needed only for "delete for ever". Off by default, because it is the strongest permission Gmail has.
FULL = "https://mail.google.com/"
# Find "Rahul" in your contacts. Sera also works when you do not allow these two.
CONTACTS = ["https://www.googleapis.com/auth/contacts.readonly", "https://www.googleapis.com/auth/contacts.other.readonly"]


def permanent_delete_allowed():
    """Put SERA_GMAIL_PERMANENT_DELETE=yes in .env to allow it."""
    return os.getenv("SERA_GMAIL_PERMANENT_DELETE", "").strip().lower() in ("yes", "true", "1")


def scopes():
    return [FULL if permanent_delete_allowed() else MODIFY] + CONTACTS


def granted(token_data):
    given = token_data.get("scopes") or token_data.get("scope") or []
    return set(given.split() if isinstance(given, str) else given)


class GmailAuth:
    def __init__(self, notify=lambda text: None):
        self.notify = notify                # tells the user that the browser needs attention
        self._creds = None
        self._services = {}

    def forget(self):
        """Sign in again at the next request."""
        self._creds, self._services = None, {}

    def service(self, name="gmail", version="v1"):
        if name not in self._services:
            try:
                from googleapiclient.discovery import build
            except ImportError:
                raise GmailError("The Google packages are not installed. Run the pip install command from the Gmail guide.", "setup")
            self._services[name] = build(name, version, credentials=self.credentials(), cache_discovery=False)
        return self._services[name]

    def contacts_allowed(self):
        return bool(set(CONTACTS) & self._granted)

    def credentials(self, force_login=False):
        try:
            from google.auth.exceptions import RefreshError, TransportError
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
        except ImportError:
            raise GmailError("The Google packages are not installed. Run the pip install command from the Gmail guide.", "setup")
        creds = None if force_login else self._creds
        if creds is None and not force_login and os.path.isfile(TOKEN_FILE):
            try:
                with open(TOKEN_FILE, encoding="utf-8") as file:
                    data = json.load(file)
                self._granted = granted(data)
                if self._granted & {FULL if permanent_delete_allowed() else MODIFY, FULL}:
                    creds = Credentials.from_authorized_user_info(data)     # keeps the permissions it was given
                else:
                    log.info("the saved login has too few permissions; a new sign-in is needed")
            except (ValueError, OSError, KeyError):
                log.warning("token.json is damaged; a new sign-in is needed")
        if creds is not None and not creds.valid:
            if creds.refresh_token:
                try:
                    creds.refresh(Request())
                    self._save(creds)
                except RefreshError:
                    log.info("the saved login expired or was withdrawn")
                    creds = None
                except TransportError:
                    raise GmailError("I could not reach Google. Please check your internet connection.", "network")
            else:
                creds = None
        self._creds = creds or self._login()
        return self._creds

    def _login(self):
        if not os.path.isfile(CREDENTIALS_FILE):
            raise GmailError("Gmail is not set up yet. The file credentials.json is missing from the Sera project folder. "
                             "The Gmail guide explains how to get it.", "setup")
        try:
            with open(CREDENTIALS_FILE, encoding="utf-8") as file:
                kind = json.load(file)
        except (ValueError, OSError):
            raise GmailError("The file credentials.json is damaged. Please download it again.", "setup")
        if "installed" not in kind:
            raise GmailError("The file credentials.json is not for a Desktop app. Please create a client of the type Desktop app.", "setup")
        from google_auth_oauthlib.flow import InstalledAppFlow
        os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"      # you may leave the contacts boxes empty
        self.notify("Please sign in to Google in the browser window that opens now.")
        try:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, scopes())
            creds = flow.run_local_server(port=0, timeout_seconds=240, prompt="consent",
                                          success_message="Sera is connected to Gmail. You can close this tab.")
        except Exception as error:
            log.warning("sign-in failed: %s", type(error).__name__)
            raise GmailError("The Google sign-in was not completed.", "login")
        data = json.loads(creds.to_json())
        self._granted = set(getattr(creds, "granted_scopes", None) or granted(data))
        if not self._granted & {MODIFY, FULL}:
            raise GmailError("You did not tick the Gmail permission, so I cannot use your mail. Please try again and tick all boxes.", "permission")
        data["scopes"] = sorted(self._granted)
        self._write(data)
        log.info("signed in")
        return creds

    _granted = frozenset()

    def _save(self, creds):
        data = json.loads(creds.to_json())
        data["scopes"] = sorted(self._granted or granted(data))
        self._write(data)

    @staticmethod
    def _write(data):
        temporary = TOKEN_FILE + ".new"
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(data, file)
        os.replace(temporary, TOKEN_FILE)
