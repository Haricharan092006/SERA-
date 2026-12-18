# Calculator, Chrome and four languages

## 1. How it works
```
microphone -> Google speech recognition in your language (en-IN, te-IN, kn-IN, hi-IN); Whisper on Groq when Google finds no words
  -> sera_commands.py    one fixed command, such as OPEN_NEW_TAB, the same for all four languages
  -> sera_calculator.py  Windows Calculator        sera_chrome.py  the Chrome window that you see
  -> check on the screen what really happened
  -> sera_language.py    answer and voice in your language
```
The AI can only choose a command from the fixed list. It cannot write code, press keys or change a number.

| File | Where |
|---|---|
| `sera_calculator.py`, `sera_chrome.py`, `sera_commands.py`, `sera_language.py`, `test_commands.py` | new, in the SERA folder |
| `sera_assistant.py`, `app.py`, `frontend/index.html` | changed, in the SERA folder |

## 2. Calculator
SERA opens Windows Calculator, presses its buttons and reads the number on its display. If a button cannot be pressed, she uses the keyboard. **If she cannot read the display, she says so and gives no answer.**

- "open calculator", "close calculator"
- "calculate 250 plus 350", "multiply 45 by 12", "divide 1000 by 25", "subtract 250 from 1000"
- "calculate 25 percent of 800", "calculate 15 percent discount on 2000" (the price after the discount)
- "square root of 144", "what is 2 power 10", "open bracket 5 plus 3 close bracket times 2"
- after a result: "plus 100", "multiply it by 2"
- "clear the calculator", "delete the last digit", "show the result"
- "memory store", "add it to memory", "memory recall", "memory clear"

She repeats the sum in her answer ("250 plus 350 is 600"), so you hear whether she understood the numbers. When she is unsure, she asks first.

## 3. Chrome
- Tabs: "open a new tab", "open YouTube in a new tab", "next tab", "previous tab", "go to tab number three", "switch to YouTube tab", "close this tab", "close the second tab", "reopen the last closed tab", "duplicate this tab", "list all open tabs", "tell me the current tab"
- Refresh: "refresh this page", "refresh the YouTube tab", "refresh all open tabs", "stop loading", "wait until the page loads"
- Websites: "open Instagram", "go to YouTube", "go back", "go forward", "go to the homepage", "search for ...", "search YouTube for ..."
- Page: "scroll down", "scroll slowly", "scroll to the top", "click the first search result", "click sign in", "find ... on this page", "zoom in", "reset zoom", "read this page", "type ... in the search box", "copy the selected text", "paste"
- Window: "open / close / minimize / maximize / restore Chrome"
- Two steps: "open another tab and search for Python"

Good to know:
- "Search for ..." and "**go to** YouTube" use the current tab. "**Open** YouTube" uses a new tab, unless the current one is empty, so your page is not lost.
- "Open Gmail" still belongs to the Gmail feature. "Open Gmail in a new tab" opens the website.
- SERA asks before she clicks words such as Buy, Pay, Delete, Send or Submit. She does not type into password boxes.
- The text of a web page is only read aloud. It is never carried out as a command.

## 4. Languages
Say "Sera, switch to Telugu" (Kannada, Hindi, English) or choose the language in ⚙ Settings. It is saved.

- "Hey Sera" always stays in English. After that, speak your language. You may mix it with English.
- Short commands are understood by built-in word lists. Long sentences are translated with Groq.
- If a number changes in the translation, SERA does not carry the command out and asks you to repeat it.

**Which engines, and why**

| Engine | Use | Reason |
|---|---|---|
| Google | first for commands, all four languages | free, has all four languages, no load on the laptop |
| Whisper on Groq | short answers in English and Hindi; when Google finds nothing | you already use it. I trust it less for Telugu and Kannada, so Google comes first there |
| Vosk | English without internet | the model in your project is English. Telugu, Kannada and Hindi need the internet |
| Whisper on the laptop | not used | big models need much memory and time without a graphics card |
| Microsoft Edge voices | answers in Telugu, Kannada, Hindi | free; has voices for all three |
| Google voice | when the Edge voice does not answer | free |

**Privacy:** for Telugu, Kannada and Hindi answers, the spoken text goes to Groq for the translation and to Microsoft or Google for the voice. This includes emails and messages that SERA reads aloud. If you do not want that, use English for private messages: the English voice works on your laptop only.

## 5. Test it on your laptop
Switch SERA off first. Do not touch the mouse or the keyboard during the test.

```powershell
python test_commands.py              # everything, about 5 minutes
python test_commands.py calculator   # only the Calculator
python test_commands.py chrome       # only Chrome, in a window of its own
python test_commands.py voices       # you hear Telugu, Kannada and Hindi
python test_commands.py mic te       # you speak Telugu. Also: en, kn, hi
```
The report `sera_test_report.csv` opens in Excel. It shows feature, language, command, recognized text, intent, action, result and reason.

## 6. What was tested so far
| Test | Result |
|---|---|
| Understanding, Calculator and Chrome commands, all four languages | passed, with a simulated Calculator and a simulated Chrome |
| Lost key presses, blocked windows, unreadable display, wrong numbers from the AI | passed (SERA reports them and does not say "done") |
| Earlier features | passed, see the message with this package |
| **Real Windows Calculator on your laptop, 18 December 2026** | 46 of 46 passed, in all four languages |
| **Real Chrome on your laptop, 18 December 2026** | 53 of 55 passed with version 18. Not passed: scroll down while the page reloads, first search result. Repaired in version 19, not tested on your laptop yet |
| **Voices on your laptop** | Telugu, Kannada and Hindi were played with the Microsoft Edge voice |
| **Speaking into the microphone, accents, background noise** | **not tested yet: run `python test_commands.py mic te`** |

When a Chrome test fails, `chrome_report.txt` is written. It describes the test window only. Names of bookmarks and add-ons are left out.

The Telugu, Kannada and Hindi sentences were written by an AI. Please tell me when one sounds wrong.

## 7. Limits
- Chrome should be in English.
- When the first "go to" or search takes long, SERA waits up to 15 seconds before she answers.
- The first "click" or "read this page" in Chrome can take a few seconds.
- Words inside pictures and some special pages cannot be read or clicked.
- The free Edge and Google voices are not official programs for developers and can stop working. Then SERA answers in English.
