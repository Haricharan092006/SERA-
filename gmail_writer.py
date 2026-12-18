"""The email writing engine: understand the request, correct misheard words, choose a tone, write and edit.

Everything the AI returns is checked here before it can reach a draft. The AI never chooses a recipient and never sends.
When the AI cannot be reached, simple built-in texts are used, and Sera says so.
"""
import difflib
import json
import re

from .gmail_utils import GmailError, log, polish

TONES = {
    "professional": "business-appropriate, clear and respectful",
    "friendly": "warm, natural and conversational",
    "funny": "lighthearted, with gentle humour that nobody could find inappropriate",
    "formal": "polite, structured and respectful",
    "emotional": "heartfelt and expressive",
    "casual": "simple, relaxed and natural",
}
_TONE_WORDS = {
    "professional": r"professional\w*|business\w*|official\w*|office",
    "friendly": r"friend\w*|warm\w*|kind\w*|nice\w*",
    "funny": r"fun+y|funn\w*|humou?r\w*|fun|joking\w*|comedy",
    "formal": r"formal\w*|polite\w*|respectful\w*|former",
    "emotional": r"emotion\w*|heartfelt|touching|sentimental|loving\w*",
    "casual": r"casual\w*|relaxed|simple|informal\w*|normal",
}
_TONE_NUMBERS = [r"1|one|first", r"2|two|second", r"3|three|third", r"4|four|fourth", r"5|five|fifth", r"6|six|sixth"]
_LENGTH = {"short": r"\b(?:short\w*|brief\w*|concise|crisp|small)\b", "long": r"\b(?:long\w*|detailed|more details?|elaborate)\b"}

# Words that speech recognition confuses. They change the meaning, so Sera asks before she uses them.
_MISHEARD = [(r"\b(?:waiting|wedding's|bedding|vetting|weighting) (function|invitation|ceremony|reception|card|celebration|party)\b", r"wedding \1"),
             (r"\bwedding (?:junction|fiction|fraction)\b", "wedding function"),
             (r"\b(?:leaf|live) (application|letter|request)\b", r"leave \1"),
             (r"\b(?:birds?day|bathday|birth they)\b", "birthday"),
             (r"\b(?:meating|mating|meaning) (at|on|tomorrow|today|with)\b", r"meeting \1")]
# Pure grammar. The meaning stays the same, so these are repaired silently.
_GRAMMAR = [(r"\b(tomorrow|today|yesterday|tonight) (meeting|class|exam|call|session|event|function|interview|presentation|lunch|dinner|party)\b", r"\1's \2"),
            (r"\b(?:inform|discuss) about\b", "inform about"), (r"\b(\w+) \1\b(?<!that that)", r"\1")]

_SMALL = set("a an the to of for in on at by and or is are was were be been am i me my we our us you your he she they them their him her his it its this that these "
             "those will would shall should can could may please also with from about regarding as so do does did have has had not mail email".split())
_NUMBER_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                                                  "eighteen nineteen twenty".split())}
_ORDINALS = {w: str(i) for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
                                             "sixteenth seventeenth eighteenth nineteenth twentieth".split(), 1)}
_MONTHS = "january february march april may june july august september october november december".split()
_DAYS = "monday tuesday wednesday thursday friday saturday sunday tomorrow tonight yesterday today".split()


def facts(text):
    """Numbers, dates, days, addresses and links in a text. These must never be invented or changed."""
    t = text.lower()
    found = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]*\w|https?://\S+|www\.\S+", t))
    for item in found:
        t = t.replace(item, " ")
    t = re.sub(r"\b(" + "|".join([*_NUMBER_WORDS, *_ORDINALS]) + r")\b", lambda m: " " + (_NUMBER_WORDS | _ORDINALS)[m.group()] + " ", t)
    found |= {str(int(n)) for n in re.findall(r"\d+", t)}
    for month in _MONTHS:
        # "may" is usually an ordinary word, so it counts only next to a number
        if re.search(rf"\b{month}\b" if month != "may" else r"\b\d+(?:st|nd|rd|th)?(?: of)? may\b|\bmay \d+", t) or month != "may" and re.search(rf"\b{month[:3]}\b(?! be)", t):
            found.add(month)
    return found | {d for d in _DAYS if re.search(rf"\b{d}\b", t)}


def invented(text, source):
    """Facts in the text that the user never said. One, two and 0 are ordinary words, so they are allowed."""
    return facts(text) - facts(source) - {"0", "1", "2"}


def without_invented(text, source):
    """Remove the sentences that contain an invented fact."""
    out = []
    for line in text.split("\n"):
        kept = [s for s in re.split(r"(?<=[.!?])\s+", line) if not invented(s, source)]
        if kept or not line.strip():
            out.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def content_words(text):
    words = re.findall(r"[\w@.+-]*\w", text.lower().replace("'s", ""))
    return [w for w in words if w not in _SMALL]


def identify_email_tone(answer):
    """(tone, length) from a natural answer such as 'keep it short and formal'. Empty strings when not said."""
    a = " " + (answer or "").lower().strip(" .,!?") + " "
    length = next((k for k, p in _LENGTH.items() if re.search(p, a)), "")
    negative = re.compile(r"\b(?:not|less|no|don'?t|too) (?:be |make it |so |too |very )?$")
    for tone, pattern in _TONE_WORDS.items():
        m = re.search(rf"\b(?:{pattern})\b", a)
        if m and not (tone == "formal" and "informal" in a) and not negative.search(a[:m.start()]):
            return tone, length
    m = re.fullmatch(r"\s*(?:the |number |option |choice )*(\w+)(?: one| option| tone)?\s*", a)
    if m:
        for tone, pattern in zip(TONES, _TONE_NUMBERS):
            if re.fullmatch(pattern, m.group(1)):
                return tone, length
    if re.search(r"\b(?:any(?:thing| tone| one)?|you (?:choose|decide)|your (?:choice|wish)|whatever|up to you|doesn't matter|default|suitable)\b", a):
        return "friendly", length
    return "", length


def correct_grammar(text):
    for pattern, good in _GRAMMAR:
        text = re.sub(pattern, good, text, flags=re.I)
    return text


def likely_mishearing(text):
    """A better reading of the text, or an empty string. The user must confirm it."""
    better = text
    for pattern, good in _MISHEARD:
        better = re.sub(pattern, good, better, flags=re.I)
    return better if better != text else ""


def meaning_changed(old, new):
    """True when the correction replaced a word that carries meaning, not only grammar."""
    a, b = content_words(old), content_words(new)
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind != "equal" and "".join(a[i1:i2]) != "".join(b[j1:j2]):
            left, right = " ".join(a[i1:i2]), " ".join(b[j1:j2])
            if not (left and right and (left.rstrip("s") == right.rstrip("s"))):
                return True
    return False


def echoes(body, instruction):
    """True when the 'email' is only the spoken instruction again."""
    inner = " ".join(x for x in body.split("\n") if not re.match(r"(?i)\s*(?:dear|hi|hello|hey|regards|best|warm|thank|sincerely|yours)\b.{0,30}$", x))
    have, said = content_words(inner), set(content_words(instruction))
    return len(have) < 8 or len([w for w in have if w not in said]) < 4


class EmailWriter:
    def __init__(self, ai):
        self.ai = ai                    # GmailAI: sends one question to the AI and reads the JSON answer
        self.used_template = False
        self.problem = ""               # why the AI could not help, in words for the user

    def _json(self, task, text=""):
        try:
            answer = self.ai.json(task, text)
        except GmailError as problem:
            if "could not use" not in str(problem):
                raise
            answer = self.ai.json(task, text)       # broken JSON: ask once more
        if not isinstance(answer, dict):
            raise GmailError("My AI gave an answer that I could not use.", "ai")
        return answer

    # ------------------------------------------------------------ understanding
    def understand_email_intent(self, topic, context=""):
        """{'topic', 'question', 'kind', 'missing'}. topic is the request without grammar mistakes.

        question is filled when a word that carries meaning was probably misheard. Nothing is changed without asking.
        """
        out = {"topic": correct_grammar(topic), "question": likely_mishearing(correct_grammar(topic)), "kind": "", "missing": []}
        try:
            d = self._json("A user asked a voice assistant to write an email. Speech recognition (Indian English) may have misheard words. Return: "
                           "\"corrected\": the request with obvious recognition and grammar mistakes repaired, otherwise word for word the same, never with new details; "
                           "\"kind\": two to four words that name the email, such as \"wedding invitation\" or \"leave request\"; "
                           "\"missing\": at most three facts the reader would need and the user did not say, such as [\"wedding date\", \"venue\"]. "
                           f"Earlier in the conversation: {json.dumps(context[:300])}. The request: {json.dumps(topic)}. "
                           "Format: {\"corrected\": \"...\", \"kind\": \"...\", \"missing\": []}")
        except GmailError:
            return out
        kind = str(d.get("kind") or "").strip(" .").lower()
        if re.fullmatch(r"[a-z' -]{3,40}", kind):
            out["kind"] = re.sub(r"\s*e-?mail$", "", kind)
        if isinstance(d.get("missing"), list):
            out["missing"] = [str(x).strip()[:40] for x in d["missing"][:3] if isinstance(x, str) and x.strip()]
        corrected = re.sub(r"\s+", " ", str(d.get("corrected") or "")).strip(" .")
        if corrected and len(corrected) < 2 * len(topic) + 30:
            if facts(corrected) != facts(topic):
                log.info("ignored a correction that touched a fact")
            elif meaning_changed(out["topic"], corrected):
                out["question"] = out["question"] or corrected
            else:
                out["topic"] = corrected
        return out

    # ------------------------------------------------------------ writing
    def generate_email_body(self, topic, tone, length="", to_name="", my_name="", kind="", missing=()):
        """(suggested subject, complete body)."""
        self.used_template, self.problem = False, ""
        size = {"short": "40 to 60 words", "long": "130 to 180 words"}.get(length, "60 to 110 words")
        task = (f"Write a complete email for the user. Tone: {tone}, meaning {TONES.get(tone, tone)}. Length of the main text: {size}. "
                f"The user's request, spoken: {json.dumps(topic)}. " + (f"Type of email: {kind}. " if kind else "") +
                f"Greeting for: {to_name or 'a person whose name is unknown, so use a greeting without a name, such as Hello'}. Sign-off with the name: {my_name or '[your name]'}. "
                "Structure: greeting, a short introduction, the main text in one to three paragraphs, a closing sentence, a sign-off and the name, separated by empty lines. "
                "The email speaks to the reader. Express what the user wants in full, natural sentences; never just repeat the request. "
                "If the request already is a full message, keep its content and wording and only repair it. "
                "Never invent dates, times, places, names, prices, reasons or promises. Say in a natural way that missing details will follow, or leave them out. "
                "No placeholders in brackets, except [your name] when the name is unknown. Plain text without markdown or emojis. Use the language of the request. "
                "The subject is specific, at most nine words. Format: {\"subject\": \"...\", \"body\": \"...\"}")
        source, again = f"{topic} {to_name} {my_name}", ""
        subject = body = ""
        try:
            for _ in range(2):
                d = self._json(task + again)
                subject, body = self._clean(d.get("subject")), self._clean(d.get("body"), lines=True)
                wrong = invented(subject + " " + body, source)
                if body and not wrong and not echoes(body, topic):
                    return subject, self._layout(body)
                again = (f" Your last answer was refused, because it contained facts that the user did not say: {', '.join(sorted(wrong))}." if wrong else
                         " Your last answer was refused, because it only repeated the request. Write a real email.")
                log.info("asked the AI to write again (%s)", "invented facts" if wrong else "too little text")
            body = without_invented(body, source)
            if body and not echoes(body, topic):
                return "" if invented(subject, source) else subject, self._layout(body)
        except GmailError as problem:
            log.info("the AI could not write (%s)", problem.kind)
            self.problem = str(problem)
        made = self.template(topic, tone, to_name, my_name)
        if made:
            self.used_template = True
            return made
        raise GmailError("My AI cannot write it right now.", "ai")

    def generate_email_subject(self, body, topic=""):
        """A new subject for an existing text."""
        try:
            d = self._json("Write one specific subject line, at most nine words, for the email text. Use only facts from it. Format: {\"subject\": \"...\"}", body)
            subject = self._clean(d.get("subject"))
            if subject and not invented(subject, f"{body} {topic}"):
                return subject
        except GmailError:
            pass
        words = re.sub(r"^(?:about|regarding|requesting|inviting|asking(?: for| about)?) (?:(?:him|her|them|someone|the|a|an) )*(?:to )?", "", topic or body.split("\n")[0])
        words = " ".join(re.sub(r"[^\w\s'-]", "", words).split()[:8])
        return words[:1].upper() + words[1:]

    def edit_email_draft(self, subject, body, wish, tone=""):
        """(subject, body, question). Returns the new text, or a question when a detail is missing."""
        d = self._json("The text is the user's own email draft. Change it as the user wishes and leave everything else as it is. "
                       f"The wish, spoken: {json.dumps(wish)}. Current subject: {json.dumps(subject)}. " + (f"Tone: {tone}. " if tone else "") +
                       "Keep the greeting, the sign-off, the name and all facts unless the wish is about them. Never invent dates, places, names or other facts. "
                       "Change the subject only if the wish needs it. Return \"change\": false when the wish has nothing to do with this email. "
                       "If the wish needs a fact that the user did not give, return a short \"question\" and the unchanged text. "
                       "Format: {\"change\": true, \"subject\": \"...\", \"body\": \"...\", \"question\": \"\"}", body)
        if d.get("change") is False:
            return None
        question = self._clean(d.get("question"))
        if question:
            return subject, body, question[:200]
        new_subject, new = self._clean(d.get("subject")) or subject, self._clean(d.get("body"), lines=True)
        if not new:
            raise GmailError("My AI did not return the changed text. The draft is unchanged.", "ai")
        wrong = invented(new, f"{subject} {body} {wish}")
        if wrong:
            new = without_invented(new, f"{subject} {body} {wish}")
            log.info("removed invented facts from an edit")
        missing = facts(wish) - facts(new) - {"0", "1", "2"}
        if re.match(r"(?:add|mention|include|say|tell|write|put)\b", wish) and missing:
            raise GmailError("My AI left out a detail that you gave, so I did not change the draft. Please say it again.", "ai")
        return (subject if invented(new_subject, f"{subject} {body} {wish}") else new_subject), self._layout(new), ""

    # ------------------------------------------------------------ help
    @staticmethod
    def _clean(text, lines=False):
        text = str(text or "").replace("\\n", "\n").replace("\r", "")
        text = re.sub(r"(?m)^\s*(?:#+|\*+|-{3,})\s*", "", text).replace("**", "").strip().strip('"')
        text = re.sub(r"(?i)^subject:\s*", "", text)
        return re.sub(r"\n{3,}", "\n\n", text)[:6000] if lines else re.sub(r"\s+", " ", text)[:150].strip()

    @staticmethod
    def _layout(body):
        """An empty line after the greeting and before the sign-off, also when the AI forgot it."""
        body = re.sub(r"(?i)^((?:dear|hi|hello|hey|respected)\b[^\n,]{0,60},)[ \n]+", r"\1\n\n", body)
        return re.sub(r"(?i)\n+((?:(?:with |kind |best |warm |many )*(?:regards|thanks|wishes)|yours \w+|sincerely|love|cheers|take care),)\s*", r"\n\n\1\n", body).strip()

    @staticmethod
    def template(topic, tone, to_name="", my_name=""):
        """A plain, honest text for the most common emails when the AI cannot be reached. None when no text fits."""
        t = topic.lower().strip(" .")
        stiff = tone in ("professional", "formal")
        event = re.search(r"\b(?:to|for)\s+(?:(?:a|an|the|my|our|his|her)\s+)?((?:[\w']+\s+){0,3}(?:wedding|function|party|ceremony|celebration|birthday|reception|event|dinner|lunch|engagement|housewarming|marriage)(?: (?:function|party|ceremony|celebration|reception))?)\b", t)
        extra = facts(topic) - {"1", "2"}
        if extra:                       # a fixed text would lose the details that the user gave
            return None
        if re.search(r"\binvit", t) and event:
            name = event.group(1).strip()
            ours = "our" if re.search(r"\b(?:my|our)\b", t) else "the"
            subject = f"Invitation to {ours if ours == 'our' else 'the'} {name}"
            text = (f"I hope you are doing well.\n\nI am {'pleased' if stiff else 'very happy'} to invite you to {ours} {name}. "
                    f"{'Your presence would be an honour for us.' if stiff else 'It would mean a lot to us to have you there and to share this special day with you.'}\n\n"
                    "I will share the date, time and venue with you shortly.\n\n" + ("We look forward to welcoming you." if stiff else "I am looking forward to celebrating together!"))
        elif re.search(r"\bleave\b", t) and re.search(r"request|appl|ask|leave", t):
            subject = "Request for leave"
            text = "I hope you are doing well.\n\nI am writing to request leave. I will make sure that my pending work is taken care of, and I can share any details that you need.\n\nThank you for considering my request."
        elif re.search(r"\b(?:thank|thanking|thanks)\b", t):
            subject = "Thank you"
            text = "I hope you are doing well.\n\nI wanted to take a moment to thank you. I truly appreciate your support and the time you took.\n\nI look forward to staying in touch."
        elif re.search(r"\b(?:apolog|sorry)", t):
            subject = "My apologies"
            text = "I hope you are doing well.\n\nI am writing to say sorry. I understand that this was not right, and I will do my best that it does not happen again.\n\nThank you for your understanding."
        else:
            return None
        hello = "Dear " + to_name if to_name else "Hello"
        return subject, f"{hello},\n\n{text}\n\n{'Kind regards' if stiff else 'Warm regards'},\n{my_name or '[your name]'}"


def remove_part(body, which, unit):
    """Remove the first or last sentence or paragraph, without touching the greeting and the sign-off. None when impossible."""
    blocks = body.split("\n\n")
    start = 1 if re.match(r"(?i)\s*(?:dear|hi|hello|hey|respected)\b.{0,60}$", blocks[0]) else 0
    end = len(blocks) - 1 if len(blocks) > 1 and len(blocks[-1].split()) <= 8 and "\n" in blocks[-1] else len(blocks)
    if unit == "paragraph":
        if end - start < 2:
            return None
        del blocks[start if which == "first" else end - 1]
        return "\n\n".join(blocks)
    index = start if which == "first" else end - 1
    sentences = re.split(r"(?<=[.!?])\s+", blocks[index])
    if end - start < 2 and len(sentences) < 2:
        return None
    del sentences[0 if which == "first" else -1]
    blocks[index:index + 1] = [" ".join(sentences)] if sentences else []
    return "\n\n".join(blocks)


def add_sentence(body, text):
    """Put a sentence before the closing. Used only when the AI cannot be reached."""
    blocks = body.split("\n\n")
    place = len(blocks) - 1 if len(blocks) > 2 else len(blocks)
    if place > 1 and len(blocks) > 3:
        place -= 1
    blocks.insert(place, polish(text))
    return "\n\n".join(blocks)
