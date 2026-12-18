"""Try the email conversation by typing instead of speaking. It uses your REAL Gmail and your REAL Groq key.

Run in the project folder:   python test_email_chat.py
An email goes out only after you type yes. Use your own address for the first try. Type quit to stop.
"""
import sera_assistant as sera
from sera_gmail import GmailAssistant, GmailError


def say(text):
    print(f"\nSERA: {text}\n")


def main():
    if sera.groq_ready():
        try:
            sera.ask_gmail_ai("Answer with one word.", "Say ready.")
            print("Groq: OK")
        except RuntimeError as problem:
            print("Groq: PROBLEM -", problem, "SERA can only use simple built-in texts.")
    else:
        print("Groq: PROBLEM -", sera.GROQ_KEY_PROBLEM)
    gmail = GmailAssistant(speak=say, listen=lambda: input("YOU:  "), said_yes=sera.said_yes, ask_ai=sera.ask_gmail_ai,
                           my_name=lambda: sera.load_memory().get("name", ""))
    print("Gmail:", gmail.client.me())
    print("Type, for example:  send an email to YOUR_ADDRESS inviting them to a wedding function")
    while True:
        command = input("YOU:  ").strip()
        if command.lower() in ("quit", "exit"):
            break
        if command and not gmail.handle(command):
            print("(not a Gmail command)")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
    except GmailError as problem:
        print("Gmail: PROBLEM -", problem)
