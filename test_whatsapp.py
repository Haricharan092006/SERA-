"""Checks WhatsApp Desktop on YOUR computer, step by step.

Run in the project folder:   python test_whatsapp.py
It asks before it sends anything, and it uses only your own chat ("Message yourself") unless you choose another one.
Everything is written to whatsapp_report.txt. Names, messages and numbers are replaced by xxx there, so you can share that file.
"""
import os
import sys
import tempfile
import time

from sera_whatsapp_desktop.wa_desktop import SeveralChats, WhatsAppDesktop
from sera_whatsapp_desktop.wa_screen import WhatsAppError, masked
from sera_whatsapp_desktop.wa_window import device_problem

REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whatsapp_report.txt")


class Skip(Exception):
    pass


class Check:
    def __init__(self, desk=None, ask=input, show=print):
        self.desk, self.ask, self.show = desk or WhatsAppDesktop(), ask, show
        self.results, self.trees, self.chat, self.person = [], [], "", ""

    def yes(self, question):
        return self.ask(f"      {question} (yes/no) ").strip().lower() in ("y", "yes")

    def picture(self, title):
        """The structure of the screen without anybody's text."""
        try:
            start = time.monotonic()
            screen = self.desk.look()
            lines = [f"--- {title}: {len(screen.nodes)} controls, read in {time.monotonic() - start:.1f} s, size {screen.scale:.2f}"]
            stack = [(r, 0) for r in reversed(screen.roots)]
            while stack and len(lines) < 700:
                n, depth = stack.pop()
                if n.hidden and n.kind == "DataItem" and n.rect[0] < 300 * screen.scale:
                    continue                    # chats far below in the list
                if n.name or n.value or n.kind not in ("Group", "Pane", "Custom", "Other"):
                    lines.append(f"{'.' * depth}{n.kind} '{masked(n.name)}'" + (f" value '{masked(n.value)}'" if n.value else "") + f" {n.rect}" + (" hidden" if n.hidden else ""))
                stack += [(c, depth + 1) for c in reversed(n.children)]
            self.trees += lines
        except Exception as problem:
            self.trees.append(f"--- {title}: {type(problem).__name__}: {problem}")

    # ---- the checks
    def installed(self):
        app = self.desk.window.app_id() if hasattr(self.desk.window, "app_id") else "test"
        if not app:
            raise WhatsAppError("WhatsApp Desktop is not installed. Get it from the Microsoft Store.", "setup")
        self.show(f"      Found, version {self.desk.window.version() if hasattr(self.desk.window, 'version') else '?'}")

    def opened(self):
        state = self.desk.open(big=True)
        self.show(f"      WhatsApp shows: {state}")
        if state == "login":
            self.show("      Please scan the code with your phone. I wait three minutes.")
            if not self.desk.wait_for_login():
                raise WhatsAppError("Not logged in.", "login")
        elif state != "ready":
            self.picture("unknown screen")
            raise WhatsAppError("WhatsApp is open, but Sera does not recognize the screen.", "ui")

    def chat_list(self):
        self.desk.search("")
        self.picture("chat list")
        chats = self.desk.look().chats
        self.show(f"      {len(chats)} chats on the screen. The first is: {chats[0].title if chats else 'none'}")
        if not chats or not self.yes("Is that the name of your first chat?"):
            raise WhatsAppError("The list of chats was not understood.", "ui")

    def unread(self):
        found = self.desk.unread()
        self.show(f"      Unread: {', '.join(f'{c.title} ({c.unread})' for c in found) or 'none'}")
        if not self.yes("Is that correct?"):
            self.picture("unread")
            raise WhatsAppError("The unread messages were not understood.", "ui")

    def own_chat(self):
        own = next((c.title for c in self.desk.look().chats if c.title.lower().endswith("(you)")), "")
        self.chat = own or self.ask("      Type the name of a chat for test messages. Best is your own chat, 'Message yourself': ").strip()
        if not self.chat:
            raise Skip("no chat chosen")
        try:
            self.chat = self.desk.open_chat(self.chat)
        except SeveralChats as several:
            names = [c.title for c in several.chats]
            wanted, self.chat = self.chat, ""
            raise WhatsAppError(f"{wanted} fits {len(names)} chats. Please start again and type the full name.", "input")
        finally:
            self.picture("open chat")
        self.show(f"      Open: {self.chat}")

    def read(self):
        if not self.chat:
            raise Skip("needs an open chat")
        messages = self.desk.messages()
        last = messages[-1] if messages else None
        self.show(f"      {len(messages)} messages on the screen." + (f" The last one, from {'you' if last.mine else 'the other person'} at {last.time}: {last.text[:60] or last.kind}" if last else ""))
        if messages and not self.yes("Is that correct?"):
            raise WhatsAppError("The messages were not understood.", "ui")

    def send(self):
        if not self.chat or not self.yes(f"May I send one test message to {self.chat}?"):
            raise Skip("not allowed")
        try:
            self.show(f"      Status: {self.desk.send_text(self.chat, time.strftime('Test of SERA AI at %H:%M:%S')) or 'in the chat'}")
        finally:
            self.picture("after sending")

    def file(self):
        if not self.chat or not self.yes(f"May I send one small text file to {self.chat}?"):
            raise Skip("not allowed")
        path = os.path.join(tempfile.mkdtemp(prefix="sera_"), "sera test file.txt")
        with open(path, "w", encoding="utf-8") as file:
            file.write("Test file of SERA AI\n")
        self.desk.attach(self.chat, [path])
        self.picture("file preview")
        self.desk.send_attachment(self.chat)

    def person_chat(self):
        name = self.ask("      Type the name of a friend who may get a test call, or press Enter to skip: ").strip()
        if not name:
            raise Skip("no name")
        try:
            self.person = self.desk.open_chat(name)
        except SeveralChats:
            raise WhatsAppError("That name fits several chats. Please type the full name.", "input")
        self.picture("chat with a person")
        screen = self.desk.look()
        if not (screen.one("voice") or screen.one("call menu")):
            raise WhatsAppError("The call button was not found.", "ui")

    def _call(self, video):
        if not self.person or not self.yes(f"May I start a {'VIDEO' if video else 'VOICE'} call to {self.person}?"):
            raise Skip("not allowed")
        problem = device_problem(camera=video)
        if problem:
            raise WhatsAppError(problem, "setup")
        started = False
        try:
            self.show(f"      WhatsApp shows: {self.desk.start_call(self.person, video)}")
            started = True
            time.sleep(4)
            self.show(f"      After 4 seconds: {self.desk.call_state()}")
        finally:
            self.picture("video call" if video else "voice call")
            if not started:                     # never leave a call running that was not recognized
                try:
                    self.desk.end_call()
                except WhatsAppError:
                    self.show("      PLEASE CHECK: a call may still be running. End it by hand.")
        self.desk.end_call()
        self.show("      The call is ended.")

    def voice_call(self):
        self._call(False)

    def video_call(self):
        self._call(True)

    def run(self):
        steps = [("WhatsApp Desktop is installed", self.installed), ("It opens visibly and is logged in", self.opened), ("The list of chats", self.chat_list), ("Unread messages", self.unread),
                 ("Open a chat and check it", self.own_chat), ("Read messages", self.read), ("Send a message and verify it", self.send), ("Send a file", self.file),
                 ("Find the call buttons", self.person_chat), ("Voice call and end it", self.voice_call), ("Video call and end it", self.video_call)]
        for number, (name, step) in enumerate(steps, 1):
            self.show(f"{number:2}. {name} ...")
            try:
                step()
                result, why = "PASS", ""
            except Skip as reason:
                result, why = "SKIP", str(reason)
            except Exception as error:
                result, why = "FAIL", str(error) if isinstance(error, WhatsAppError) else f"{type(error).__name__}: {error}"
            self.results.append((number, name, result, why))
            self.show(f"      {result}  {why}")
            if result == "FAIL" and number <= 2:
                self.picture("after the failure")
                break
        return self.results


def main():
    print("Please do not use the mouse or keyboard while Sera works, except to answer here.\n")
    check = Check()
    results = check.run()
    print("\nWriting the report. This can take a minute ...")
    try:
        details = check.desk.window.diagnose()
    except Exception as problem:
        details = [f"diagnose: {type(problem).__name__}: {problem}"]
    lines = [f"SERA WhatsApp test, {time.strftime('%d %B %Y %H:%M')}"] + [f"{n:2}. {r}  {name}  {masked(why) if 'chat' in why else why}".rstrip() for n, name, r, why in results]
    with open(REPORT, "w", encoding="utf-8") as file:
        file.write("\n".join(lines + ["", f"Python {sys.version.split()[0]}"] + details + [""] + check.trees) + "\n")
    print("\n" + "\n".join(f"{n:2}. {r}  {name}  {why}".rstrip() for n, name, r, why in results))
    print(f"\n{sum(r[2] == 'PASS' for r in results)} passed, {sum(r[2] == 'FAIL' for r in results)} failed, {sum(r[2] == 'SKIP' for r in results)} skipped. Details: whatsapp_report.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
