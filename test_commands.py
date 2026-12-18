"""Checks the Calculator, Chrome and the four languages on your own computer, and writes a report.

  python test_commands.py              runs everything by itself (about 5 minutes). Please do not touch the mouse or the keyboard.
  python test_commands.py calculator   only this part. Also: chrome, language, voices
  python test_commands.py mic          you speak the sentences; this shows what the speech recognition understood
  python test_commands.py mic te       the same in Telugu. Also: en, kn, hi

The report is sera_test_report.csv (opens in Excel). Nothing is sent to anybody. Chrome opens a second window for the test and closes it at the end.
"""
import csv
import sys
import time
from datetime import datetime

LANG = {"en": "English", "te": "Telugu", "kn": "Kannada", "hi": "Hindi"}
# feature, {language: sentence}, words that the answer must have
CALCULATOR = [
    ("Open Calculator", {"en": "open calculator", "te": "కాలిక్యులేటర్ తెరువు", "kn": "ಕ್ಯಾಲ್ಕುಲೇಟರ್ ತೆರೆಯಿರಿ", "hi": "कैलकुलेटर खोलो"}, "Opening"),
    ("Addition", {"en": "calculate 500 plus 250", "te": "500 కి 250 కలుపు", "kn": "500ಕ್ಕೆ 250 ಸೇರಿಸಿ", "hi": "500 में 250 जोड़ो"}, "is 750."),
    ("Subtraction", {"en": "subtract 250 from 1000", "te": "1000 నుండి 250 తీసివేయి", "kn": "1000 ರಿಂದ 250 ಕಳೆಯಿರಿ", "hi": "1000 में से 250 घटाओ"}, "is 750."),
    ("Multiplication", {"en": "multiply 45 by 12", "te": "45 ని 12 తో గుణించు", "kn": "45 ಅನ್ನು 12 ರಿಂದ ಗುಣಿಸಿ", "hi": "45 को 12 से गुणा करो"}, "is 540."),
    ("Division", {"en": "divide 1000 by 25", "te": "1000 ని 25 తో భాగించు", "kn": "1000 ಅನ್ನು 25 ರಿಂದ ಭಾಗಿಸಿ", "hi": "1000 को 25 से भाग दो"}, "is 40."),
    ("Percent", {"en": "calculate 25 percent of 800", "te": "800 లో 25 శాతం ఎంత", "kn": "800 ರ ಶೇಕಡಾ 25", "hi": "800 का 25 प्रतिशत कितना है"}, "is 200."),
    ("Square root", {"en": "calculate the square root of 144", "te": "144 వర్గమూలం ఎంత", "kn": "144 ರ ವರ್ಗಮೂಲ", "hi": "144 का वर्गमूल"}, "is 12."),
    ("Decimals", {"en": "calculate 2.5 plus 3.75"}, "is 6.25."),
    ("Negative numbers", {"en": "calculate minus 5 plus 3"}, "is -2."),
    ("Power", {"en": "what is 2 power 10"}, "is 1024."),
    ("Brackets", {"en": "calculate open bracket 5 plus 3 close bracket times 2"}, "is 16."),
    ("Several signs", {"en": "calculate 45 times 23 plus 100"}, "is 1135."),
    ("Discount", {"en": "calculate 15 percent discount on 2000"}, "is 1700."),
    ("Go on with the result", {"en": "plus 100"}, "is 1800."),
    ("Read the display", {"en": "show the result", "te": "ఫలితం చూపించు", "kn": "ಫಲಿತಾಂಶ ತೋರಿಸು", "hi": "जवाब दिखाओ"}, "shows 1800"),
    ("Division by zero", {"en": "divide 10 by 0"}, "zero"),
    ("Clear", {"en": "clear the calculator"}, "cleared"),
    ("Unclear sum is refused", {"en": "calculate 15 5"}, "again"),
    ("Close Calculator", {"en": "close calculator", "te": "క్యాలిక్యులేటర్ మూసివేయి", "kn": "ಕ್ಯಾಲ್ಕುಲೇಟರ್ ಮುಚ್ಚಿ", "hi": "कैलकुलेटर बंद करो"}, "closed"),
]
CHROME = [
    ("Open Chrome", {"en": "open chrome", "te": "క్రోమ్ తెరువు", "kn": "ಕ್ರೋಮ್ ತೆರೆಯಿರಿ", "hi": "क्रोम खोलो"}, "open"),
    ("New tab", {"en": "open a new tab", "te": "క్రొత్త ట్యాబ్ తెరువు", "kn": "ಹೊಸ ಟ್ಯಾಬ್ ತೆರೆಯಿರಿ", "hi": "नया टैब खोलो"}, "new tab is open"),
    ("Website", {"en": "go to wikipedia"}, "Wikipedia is open"),
    ("Website in a new tab", {"en": "open youtube in a new tab", "te": "యూట్యూబ్ ని కొత్త ట్యాబ్ లో తెరువు", "kn": "ಯೂಟ್ಯೂಬ್ ಹೊಸ ಟ್ಯಾಬ್ ನಲ್ಲಿ ತೆರೆಯಿರಿ", "hi": "यूट्यूब नए टैब में खोलो"}, "open in a new tab"),
    ("Current tab", {"en": "tell me the current tab"}, "You are on"),
    ("List tabs", {"en": "list all open tabs"}, "tabs are open"),
    ("Refresh this tab", {"en": "refresh this page", "te": "ఈ పేజీని రిఫ్రెష్ చేయి", "kn": "ಈ ಪುಟವನ್ನು ರಿಫ್ರೆಶ್ ಮಾಡಿ", "hi": "इस पेज को रिफ्रेश करो"}, "I refreshed"),
    ("Next tab", {"en": "switch to the next tab", "te": "తదుపరి ట్యాబ్ కి వెళ్ళు", "kn": "ಮುಂದಿನ ಟ್ಯಾಬ್‌ಗೆ ಹೋಗಿ", "hi": "अगले टैब पर जाओ"}, "This is tab"),
    ("Previous tab", {"en": "switch to the previous tab", "te": "మునుపటి ట్యాబ్", "kn": "ಹಿಂದಿನ ಟ್ಯಾಬ್‌ಗೆ ಹೋಗು", "hi": "पिछला टैब"}, "This is tab"),
    ("Numbered tab", {"en": "go to tab number 1"}, "This is tab 1"),
    ("Tab by name", {"en": "switch to wikipedia tab"}, "Wikipedia"),
    ("Refresh a named tab", {"en": "refresh the wikipedia tab"}, "I refreshed"),
    ("Google search", {"en": "search for artificial intelligence"}, "Google results"),
    ("Refresh does not search again", {"en": "refresh it"}, "I refreshed"),
    ("Scroll down", {"en": "scroll down", "te": "కిందికి స్క్రోల్ చేయి", "kn": "ಕೆಳಗೆ ಸ್ಕ್ರೋಲ್ ಮಾಡಿ", "hi": "नीचे स्क्रॉल करो"}, "down"),
    ("Scroll to the top", {"en": "scroll to the top"}, "top"),
    ("Find on the page", {"en": "find intelligence on this page"}, "found"),
    ("Zoom", {"en": "zoom in"}, "Zooming in"), ("Reset zoom", {"en": "reset zoom"}, "normal"),
    ("First result", {"en": "click the first search result"}, "I opened"),
    ("Back", {"en": "go back", "te": "వెనక్కి వెళ్ళు", "kn": "ಹಿಂದಕ್ಕೆ ಹೋಗು", "hi": "वापस जाओ"}, "went back"),
    ("Forward", {"en": "go forward"}, "went forward"),
    ("Read the page", {"en": "read this page"}, ""),
    ("YouTube search", {"en": "search youtube for python tutorials"}, "YouTube results"),
    ("Duplicate", {"en": "duplicate this tab"}, "duplicated"),
    ("Close a tab", {"en": "close this tab", "te": "ఈ ట్యాబ్ మూసివేయి", "kn": "ಈ ಟ್ಯಾಬ್ ಮುಚ್ಚಿ", "hi": "यह टैब बंद करो"}, "closed"),
    ("Reopen", {"en": "reopen the last closed tab"}, "open again"),
    ("Refresh all tabs", {"en": "refresh all open tabs"}, "I refreshed all"),
]
MIXED = [("Mixed Kannada", "Chrome ನಲ್ಲಿ new tab open ಮಾಡು", "OPEN_NEW_TAB"), ("Mixed Kannada, two steps", "calculator ತೆರೆದು 500 plus 200 calculate ಮಾಡು", "CALCULATE_EXPRESSION"),
         ("Mixed Hindi, two steps", "नया tab खोलो and search for Python", "SEARCH_GOOGLE"), ("Mixed Kannada, two steps", "YouTube ತೆರೆಯಿರಿ and refresh ಮಾಡಿ", "REFRESH_CURRENT_TAB"),
         ("Natural sentence", "go to youtube, but don't close my current tab", "NAVIGATE_TO_WEBSITE"), ("Natural sentence", "close the tab that is currently showing youtube", "CLOSE_TAB")]
COLUMNS = ["Feature", "Language", "Spoken command", "Recognized text", "Interpreted intent", "Actual action", "Verification result", "Failure reason"]
rows = []


def add(feature, language, spoken, heard="", intent="", action="", ok=True, reason=""):
    rows.append([feature, language, spoken, heard, intent, action, "PASS" if ok else "FAIL", "" if ok else reason or action])
    print(f"[{'PASS' if ok else 'FAIL'}] {feature} ({language}): {action or intent or reason}", flush=True)


def say(sera, sentence):
    """Give a sentence to Sera as if it was recognized. Returns (English, commands, answers)."""
    answers = []
    old = sera.speak, sera.listen_for_answer
    sera.speak, sera.listen_for_answer = (lambda text: answers.append(str(text))), (lambda dictation=False: "no")
    sera.listen.typed, sera.listen.confidence = True, 1.0
    try:
        english = sera.clean_command(sera.to_english(sentence, strict=True))
        sera.runner.report = []
        sera.handle_computer_command(english)
    except sera.Unclear:
        english = "(unclear)"
    finally:
        sera.speak, sera.listen_for_answer = old
    return english, sera.runner.report, answers


def run(sera, cases):
    for language in LANG:
        print(f"\n=== {LANG[language]}")
        for feature, sentences, wanted in cases:
            if language not in sentences:
                continue
            if language != "en" and feature == "Read the display":
                say(sera, "calculate 1700 plus 100")
            english, report, answers = say(sera, sentences[language])
            words = " ".join(answers)
            ok = bool(report) and all(r[1] for r in report) and wanted.lower() in words.lower()
            if wanted == "again":
                ok = "again" in words               # refusing is right here
            how = f" [{sera.calculator.how}]" if cases is CALCULATOR and sera.calculator.how and " is " in words else ""
            add(feature, LANG[language], sentences[language], english, " + ".join(str(r[0]) for r in report), words[:200] + how, ok, words[:200] or "no command was recognized")
            if not ok and cases is CHROME:
                describe(sera, feature, words)
            time.sleep(0.4)


reports = []


def describe(sera, feature, words):
    """What Windows tells about the Chrome window of this test, for a repair. Names of bookmarks and add-ons are left out."""
    if len(reports) >= 6:
        return
    lines = [f"===== {feature}: {words}"]
    try:
        screen = sera.chrome.screen
        hwnd = screen.windows()[0]
        view = screen.look(hwnd)
        lines.append(f"title={view.title!r} address={view.address!r} loading={view.loading} page={view.page is not None} found={view.found!r} back={view.can_back} forward={view.can_forward} reload={view.reload is not None}")
        if view.reload is not None:
            r, e = view.reload.rectangle(), view.reload.element_info.element
            lines.append(f"reload button {r.width()}x{r.height()} help={e.GetCurrentPropertyValue(30013)!r} description={e.GetCurrentPropertyValue(30159)!r}")
        import win32gui
        for h in screen._windows_below(hwnd)[:20]:
            lines.append(f"window {win32gui.GetClassName(h)} {win32gui.GetWindowRect(h)}")
        page = screen.find_page(hwnd)
        lines.append(f"find_page={page is not None and page.element_info.control_type}")
        if page is not None:
            lines.append("on the page: " + str({k: len(page.descendants(control_type=k)) for k in ("Hyperlink", "Text", "Button", "Edit")}))
            lines.append(f"scrolled={screen.position(page)}")
            lines += [f"   link heading={heading} {address[:60]!r} {name[:90]!r}" for name, address, heading, _ in screen.links(page)[:40]]
        from pywinauto import Desktop
        known = {"Back", "Forward", "Reload", "Stop", "New Tab", "Close", "Minimize", "Restore", "Maximize", "Chrome", "Search tabs", "Previous", "Next"}
        level = [(0, Desktop(backend="uia").window(handle=hwnd).wrapper_object())]
        while level and len(lines) < 220:
            depth, control = level.pop(0)
            for child in control.children():
                i = child.element_info
                name = i.name if i.name in known or i.control_type not in ("Button", "MenuItem", "SplitButton") else "(button)"
                lines.append(f"{'  ' * depth}{i.control_type} class={i.class_name} id={i.automation_id} {(name or '')[:90]!r}")
                if i.control_type not in ("Document", "TabItem") and depth < 12:
                    level.append((depth + 1, child))
    except Exception as error:
        lines.append(f"stopped: {type(error).__name__}: {str(error)[:150]}")
    reports.append("\n".join(lines))


def calculator(sera):
    run(sera, CALCULATOR)


def chrome(sera):
    """In a Chrome window of its own, so that your tabs stay as they are."""
    screen = sera.chrome.screen
    before = screen.windows()
    screen.start("--new-window")
    mine = sera.chrome._wait(lambda: [w for w in screen.windows() if w not in before], 15, 0.3)
    if not mine:
        raise RuntimeError("no new Chrome window opened")
    time.sleep(2)
    try:
        run(sera, CHROME)
    finally:
        if mine[0] in screen.windows():
            screen.close(mine[0])


def language(sera):
    print("\n=== Mixed and natural sentences (only understanding, nothing is opened)")
    for feature, sentence, wanted in MIXED:
        try:
            english = sera.clean_command(sera.to_english(sentence, strict=True))
            commands = [str(c) for c in sera.sera_commands.parse(english)]
        except sera.Unclear:
            english, commands = "(unclear)", []
        add(feature, "Mixed", sentence, english, " + ".join(commands), "understood" if commands else "", any(wanted in c for c in commands), "the sentence was not understood")


def voices(sera):
    print("\n=== Voices: please listen, each language says one sentence")
    speaker = sera.native_speaker
    for code in ("te", "kn", "hi"):
        sentence = sera.sera_language.CHANGED[code]
        good = speaker.say(sentence, code)
        add("Voice", LANG[code], sentence, action=f"played with: {speaker.engine}" if good else "", ok=good, reason="No voice. Run: python -m pip install edge-tts gTTS")


def mic(sera, code):
    """You speak, Sera shows what she understood. Nothing is carried out."""
    sera.SETTINGS["language"] = code
    sera.listen.awake = True
    sentences = [s[code] for _, s, _ in CALCULATOR[:7] + CHROME if code in s]
    print(f"\nSpeak each sentence in {LANG[code]} when you see SPEAK NOW. {len(sentences)} sentences. Stop with Ctrl + C.")
    good = 0
    for number, sentence in enumerate(sentences, 1):
        wanted = [str(c) for c in sera.sera_commands.parse(sera.clean_command(sera.to_english(sentence)))]
        print(f"\n{number}. Please say:   {sentence}")
        heard, commands = "", []
        try:
            with sera.microphone() as source:
                sera.recognizer.adjust_for_ambient_noise(source, duration=0.5)
                print("   SPEAK NOW")
                audio = sera.recognizer.listen(source, timeout=8, phrase_time_limit=10)
            heard, _ = sera.recognise(audio)
            commands = [str(c) for c in sera.sera_commands.parse(sera.clean_command(sera.to_english(heard, strict=True)))] if heard else []
        except sera.Unclear:
            pass
        except sera.sr.WaitTimeoutError:
            heard = ""
        ok = bool(commands) and [c.lower() for c in commands] == [w.lower() for w in wanted]
        good += ok
        add("Microphone", LANG[code], sentence, heard or "(nothing heard)", " + ".join(commands), "not carried out", ok, f"wanted {' + '.join(wanted)}")
    print(f"\n{good} of {len(sentences)} understood in {LANG[code]}.")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    what = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    parts = {"calculator": calculator, "chrome": chrome, "language": language, "voices": voices}
    if what not in ("all", "mic", *parts) or what == "mic" and len(sys.argv) > 2 and sys.argv[2] not in LANG:
        print(__doc__)
        return 1
    print("Please switch Sera off in her window first. Loading...")
    import sera_assistant as sera
    sera.update_dashboard = lambda **_: None
    sera.SETTINGS["language"] = "en"
    sera.sera_settings.save = lambda changes: {**sera.sera_settings.load(), **changes}      # the test does not change your settings
    try:
        if what == "mic":
            mic(sera, sys.argv[2] if len(sys.argv) > 2 else "en")
        else:
            for name, part in parts.items():
                if what in ("all", name):
                    try:
                        part(sera)
                    except Exception as error:
                        add(name, "", "", ok=False, reason=f"the test stopped: {type(error).__name__}: {str(error)[:150]}")
    except KeyboardInterrupt:
        print("\nStopped.")
    with open("sera_test_report.csv", "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    if reports:
        with open("chrome_report.txt", "w", encoding="utf-8") as file:
            file.write("\n\n".join(reports))
    failed = sum(r[6] == "FAIL" for r in rows)
    print(f"\nRESULT: {len(rows) - failed} passed, {failed} failed  ({datetime.now():%d %b %Y, %H:%M})\nReport: sera_test_report.csv" + ("\nFor a repair: chrome_report.txt" if reports else ""))
    sera.windows_voice.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
