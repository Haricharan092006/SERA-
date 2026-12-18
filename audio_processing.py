"""SERA's audio processing: microphone loudness, speech-to-text results, text-to-speech with the Windows voice,
and understanding short spoken answers such as "yes, send it".

sera_assistant.py records the microphone and calls these functions. Telugu, Kannada and Hindi voices are in sera_language.py.
"""
import array
import math
import queue
import re
import threading
import time

# Google speech recognition language codes
GOOGLE_LANGUAGES = {"en": "en-IN", "hi": "hi-IN", "te": "te-IN", "kn": "kn-IN"}

# Short answers in Hindi, Telugu and Kannada
YES_WORDS = {"हाँ", "हां", "हा", "जी", "जी हाँ", "जी हां", "ठीक है", "भेजो", "भेज दो", "हाँ भेजो", "అవును", "సరే", "పంపు", "పంపించు", "అవును పంపించు", "ಹೌದು", "ಸರಿ", "ಕಳುಹಿಸು", "ಕಳಿಸು", "ಹೌದು ಕಳುಹಿಸು"}
NO_WORDS = {"नहीं", "नही", "ना", "मत भेजो", "रद्द करो", "రద్దు", "వద్దు", "కాదు", "లేదు", "ಬೇಡ", "ಇಲ್ಲ", "ರದ್ದು"}

# Whisper writes such sentences when there was only noise.
WHISPER_NOISE = {"", "you", "thank you", "thanks", "thank you very much", "thanks for watching", "thank you for watching", "bye", "bye bye", "the", "so", "hmm", "uh", "um"}
WHISPER_HINT = "A user answers a question of a voice assistant that writes emails."


# ------------------------------------------------------------------ microphone
def loudness(chunk):
    """Root-mean-square loudness of 16-bit audio bytes."""
    samples = array.array("h", chunk[:len(chunk) // 2 * 2])
    return math.sqrt(sum(x * x for x in samples) / len(samples)) if samples else 0.0


def escape_pressed():
    """True while Esc is held down (Windows). Used to stop SERA in the middle of a sentence."""
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    except Exception:
        return False


# ------------------------------------------------------------------ speech to text
def whisper_result(result, strength):
    """(text, confidence) from a Whisper answer; ("", 0.0) when it heard only noise.

    strength: loudness of the voice compared with the room (from the recording).
    """
    text = re.sub(r"\s+", " ", (getattr(result, "text", "") or "")).strip(" .,!?").lower()
    parts = [p if isinstance(p, dict) else vars(p) for p in (getattr(result, "segments", None) or [])]
    silence = max([float(p.get("no_speech_prob") or 0) for p in parts], default=0.0)
    sure = math.exp(min([float(p.get("avg_logprob") or 0) for p in parts], default=0.0))
    if silence < 0.2 and strength >= 4:
        sure = max(sure, 0.65)          # a clear voice; single words always get a low number
    if text in WHISPER_NOISE or text in WHISPER_HINT.lower() and len(text.split()) > 2 or silence > 0.6 or not re.search(r"\w", text):
        print(f"[Whisper]: no clear words ('{text}', silence {silence:.0%})")
        return "", 0.0
    print(f"[Whisper Recognition]: {text}  ({sure:.0%} sure)")
    return text, sure


# ------------------------------------------------------------------ understanding answers
_YES = (r"(?:(?:that is|that's|thats|it is|its) (?:right|correct)|right|yes|yeah|yep|yup|yah|haan|sure|ok|okay|correct|confirm|continue|go ahead(?: and)?|do it|please|sir|"
        r"(?:send|start|call|attach)(?: (?:it|that|this|the (?:message|email|mail|call|file)|call|now|them|him|her))*)")


def said_yes(answer):
    """True only when the answer consists of nothing but approval, such as "okay, send it". Anything else counts as no."""
    words = " ".join(re.sub(r"[^a-z ]", " ", re.sub("['’]", "", (answer or "").lower())).split())
    return bool(re.fullmatch(rf"{_YES}(?: {_YES})*", words)) and words not in ("please", "sir", "call", "right")


# ------------------------------------------------------------------ text to speech
def clean_for_voice(text):
    """Text that sounds right when read aloud: no code, links or markdown symbols."""
    clean_text = re.sub(r"(?s)```.*?```", " The code is on the screen. ", text)
    clean_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean_text)
    clean_text = re.sub(r"https?://(?:www\.)?([^/\s]+)\S*", r"\1", clean_text)
    clean_text = re.sub(r"(?m)^\s*[=\-_*~]{3,}\s*$", " ", clean_text)
    clean_text = re.sub(r"[=*_#|~`]+", " ", clean_text)
    return re.sub(r"\s+", " ", clean_text).strip()


class WindowsVoice:
    """The Windows voice (SAPI). One thread owns it, which is stable over long sessions; Esc stops a sentence.

    default_voice: a function that returns the chosen voice name (from the settings), e.g. "zira".
    """

    def __init__(self, default_voice, rate=1):
        self.default_voice, self.rate = default_voice, rate
        self._queue = queue.Queue()
        self._thread = None

    def reset(self):
        """The voice was changed in the settings: make a new one for the next sentence."""
        self._queue.put(("", threading.Event()))

    def close(self):
        """Ends the voice thread when SERA stops."""
        self._queue.put((None, threading.Event()))

    def say(self, clean_text, voice=""):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._worker, name="SeraVoice", daemon=True)
            self._thread.start()
        finished = threading.Event()
        self._queue.put((clean_text, finished, voice) if voice else (clean_text, finished))
        if not finished.wait(timeout=20 + len(clean_text) / 8):
            print("[Sera Voice Error]: Speech timed out.")
        time.sleep(0.25)        # let the speakers go quiet before the microphone opens
        return True

    def _worker(self):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        voice = None
        used = ""
        while True:
            text, finished, *other_voice = self._queue.get()
            named = other_voice[0] if other_voice else ""
            try:
                if text is None:
                    return
                if not text:                                # the voice was changed in the settings
                    voice = None
                    continue
                if voice is None or named != used:
                    used = named
                    voice = win32com.client.Dispatch("SAPI.SpVoice")
                    installed = voice.GetVoices()
                    wanted = (named or self.default_voice() or "zira").lower()
                    for index in range(installed.Count):
                        if wanted in installed.Item(index).GetDescription().lower():
                            voice.Voice = installed.Item(index)
                            break
                    voice.Rate, voice.Volume = self.rate, 100
                voice.Speak(text, 1 | 16)               # in the background, plain text
                while not voice.WaitUntilDone(60):
                    if escape_pressed():
                        voice.Speak("", 1 | 2)          # stop at once
                        print("[Sera] Speech stopped with Esc.")
                        break
            except Exception as error:
                print("[Sera Voice Error]:", repr(error))
                voice = None                            # make a new voice next time
            finally:
                finished.set()
