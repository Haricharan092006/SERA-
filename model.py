"""SERA's AI models: the Groq API key, the language model for conversation, and SERA's memory.

Models used (all through the Groq API):
  CHAT_MODEL     openai/gpt-oss-120b        answers, translation, email and message writing
  SPEECH_MODEL   whisper-large-v3-turbo     speech to text (used in sera_assistant.py and audio_processing.py)
Offline speech recognition (Vosk) and the stock-market prediction models are stored in ../models.

sera_assistant.py uses these functions; they never start an action on the computer.
"""
import json
import os
import re

from groq import Groq

CHAT_MODEL = "openai/gpt-oss-120b"
SPEECH_MODEL = "whisper-large-v3-turbo"
KEY_REFUSED = "Groq did not accept my API key. Please put a new key in the .env file."
AI_PROBLEM = "I could not reach Groq right now. Please check your internet connection and Groq API key."
NO_KEY = "I cannot find my Groq API key. The terminal shows what is wrong with the .env file."
HISTORY_TURNS = 10            # messages of the conversation that SERA remembers


# ------------------------------------------------------------------ API key
def find_groq_key(folder):
    """Returns (key, problem). Finds the key even when the .env file was saved with a small mistake."""
    for name in (".env", ".env.txt", "env", "env.txt"):     # Notepad likes to add .txt
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        raw = open(path, "rb").read()
        encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        text = raw.decode(encoding, errors="ignore")
        match = re.search(r"gsk_[A-Za-z0-9]{20,}", text)
        if match:
            return match.group(), ""
        if "GROQ_API_KEY" in text:
            return None, f"The file {name} has GROQ_API_KEY, but no key that starts with gsk_ after it. Did you save the file?"
        return None, f"The file {name} does not contain GROQ_API_KEY."
    key = (os.getenv("GROQ_API_KEY") or "").strip()
    if key:
        return key, ""
    return None, f"There is no .env file in {folder}"


def make_client(key):
    return Groq(api_key=key, timeout=25, max_retries=1)


def key_was_refused(error):
    return "401" in str(error) or "invalid_api_key" in str(error).lower()


# ------------------------------------------------------------------ conversation
def system_prompt(language_name, memory):
    """SERA's personality and rules. language_name: None for English, else e.g. "Telugu"."""
    return (
        "Your name is Sera. You are a friendly, intelligent personal AI "
        "assistant. Your answers are spoken aloud, so use one to three short "
        "sentences in plain words, without markdown, lists or emojis, unless "
        "the user asks for details. Use remembered information only "
        "when relevant. Never invent personal information.\n"
        + (f"Answer in simple spoken {language_name} in its own script.\n" if language_name else "Answer in English.\n") +
        "You run on a Windows laptop, where another part of you opens apps, "
        "searches, calculates and sends WhatsApp messages. If a request for "
        "such an action reaches you, it was not understood: ask the user to "
        "say it again, for example 'open Notepad'. Never claim that you did it, "
        "and never explain how to do it by hand.\n\n"
        "Remembered information:\n" + json.dumps(memory, ensure_ascii=False)
    )


def chat(client, messages, max_tokens=800):
    """One answer from the language model ("" when it returned nothing). Errors are raised to the caller."""
    result = client.chat.completions.create(model=CHAT_MODEL, messages=messages, max_completion_tokens=max_tokens, reasoning_effort="low")
    return (result.choices[0].message.content or "").strip()


# ------------------------------------------------------------------ memory and history (JSON files)
def load_json_file(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json_file(path, data, label="File"):
    try:
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4, ensure_ascii=False)
    except Exception as error:
        print(f"[{label} Save Error]:", repr(error))


_REFUSAL = re.compile(r"\bI (?:can.?t|cannot|wish I could).{0,25}(?:launch|open|control|send)", re.I)


def clean_history(history):
    """Remove old answers such as 'I can't launch apps', because the AI repeats them."""
    cleaned = []
    for item in history:
        if not isinstance(item, dict) or "role" not in item or "content" not in item:
            continue
        if item["role"] == "assistant" and _REFUSAL.search(str(item["content"])):
            if cleaned and cleaned[-1]["role"] == "user":
                cleaned.pop()
            continue
        cleaned.append(item)
    return cleaned


def load_history(path):
    history = load_json_file(path, [])
    return clean_history(history if isinstance(history, list) else [])


def load_memory(path):
    data = load_json_file(path, {})
    return data if isinstance(data, dict) else {}


def remember_user_info(message, memory_file):
    """Answers questions about the user's name, likes and favourites, and stores new ones. None: not such a sentence."""
    memory = load_memory(memory_file)
    text = message.strip().lower()

    def save():
        save_json_file(memory_file, memory, "Memory")

    match = re.search(r"\bmy name is\s+([a-z]+(?:\s+[a-z]+)?)", text)
    if match:
        name = match.group(1).title()
        memory["name"] = name
        save()
        return f"Nice to meet you, {name}. I'll remember your name."

    if any(x in text for x in ("what is my name", "what's my name", "tell me my name", "do you know my name")):
        return f"Your name is {memory['name']}." if memory.get("name") else "I don't know your name yet."

    match = re.search(r"\bi like\s+(.+)", text)
    if match:
        preference = match.group(1).strip().rstrip(".!?")
        preferences = memory.setdefault("preferences", [])
        if preference and preference not in preferences:
            preferences.append(preference)
            save()
        return f"I'll remember that you like {preference}."

    match = re.search(r"\bmy favourite\s+(.+?)\s+is\s+(.+)", text)
    if match:
        category = match.group(1).strip().lower()
        value = match.group(2).strip().rstrip(".!?")
        memory.setdefault("favourites", {})[category] = value.title()
        save()
        return f"I'll remember that your favourite {category} is {value}."

    if "what do i like" in text or "what are my interests" in text:
        preferences = memory.get("preferences", [])
        return "You told me that you like " + ", ".join(preferences) if preferences else "You haven't told me your interests yet."

    if "what is my favourite" in text or "what's my favourite" in text:
        for category, value in memory.get("favourites", {}).items():
            if category in text:
                return f"Your favourite {category} is {value}."
        return "I don't have that favourite saved yet."

    return None
