"""Checks the microphone with short answers. No email, no WhatsApp, and the keyboard is ignored.

Run in the project folder:   python test_voice.py
The recordings are stored in the folder voice_test, so that you can listen to them. Delete the folder afterwards.
"""
import os
import re
import shutil

import sera_assistant as sera

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_test")


def same(said, wanted):
    def words(text):
        return re.sub(r"[^a-z ]", "", text.lower()).split()
    return bool(words(said)) and (words(said) == words(wanted) or set(words(said)) == set(words(wanted)))


def main():
    shutil.rmtree(FOLDER, ignore_errors=True)
    sera.SAVE_ANSWERS_IN = FOLDER
    sera._key_answer = lambda: ""
    print("\nGroq key for Whisper:", "found" if sera.groq_ready() else "MISSING")
    print("I ask five times. After SPEAK NOW, SAY the word aloud. Do not use the keyboard.\n")
    good = 0
    for number, word in enumerate(["yes", "yes", "yes, send it", "friendly", "no"], 1):
        sera.speak(f"Number {number}. Please say: {word}")
        answer = sera.listen_for_answer()
        ok = same(answer, word)
        good += ok
        print(f"{number}. wanted '{word}', understood '{answer or 'nothing'}'   {'OK' if ok else 'DIFFERENT'}")
    print(f"\nRESULT: {good} of 5 understood. The recordings are in the folder voice_test.")


if __name__ == "__main__":
    main()
