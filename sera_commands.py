"""From a spoken sentence to one of the fixed commands of Sera, and then to the Calculator or Chrome.

English, Telugu, Kannada, Hindi and mixtures of them all end in the same commands, such as OPEN_NEW_TAB.
Only the commands in COMMANDS can run. The AI may choose one of them, but it can never write code or keys.

  parse("open a new tab and search for python")   -> [OPEN_NEW_TAB, SEARCH_GOOGLE query=python]
  native_to_english("క్రొత్త ట్యాబ్ తెరువు")            -> "open a new tab"
"""
import json
import re
import unicodedata
from dataclasses import dataclass, field

import sera_calculator as calc
from sera_calculator import CalculatorError, words_to_digits
from sera_chrome import SITES, ChromeError

COMMANDS = {
    # command: the information that it needs
    "OPEN_CALCULATOR": (), "CLOSE_CALCULATOR": (), "CALCULATE_EXPRESSION": ("text",), "CONTINUE_CALCULATION": ("sign", "number"), "CLEAR_CALCULATOR": (), "DELETE_LAST_DIGIT": (),
    "GET_CALCULATOR_RESULT": (), "CALCULATOR_MEMORY": ("what",),
    "OPEN_CHROME": (), "CLOSE_CHROME": (), "MINIMIZE_CHROME": (), "MAXIMIZE_CHROME": (), "RESTORE_CHROME": (),
    "OPEN_NEW_TAB": (), "CLOSE_CURRENT_TAB": (), "CLOSE_TAB": ("which",), "SWITCH_NEXT_TAB": (), "SWITCH_PREVIOUS_TAB": (), "SWITCH_BACK": (), "SWITCH_TO_TAB": ("which",),
    "REOPEN_CLOSED_TAB": (), "DUPLICATE_TAB": (), "LIST_TABS": (), "GET_CURRENT_TAB": (),
    "REFRESH_CURRENT_TAB": (), "REFRESH_TAB": ("which",), "REFRESH_ALL_TABS": (), "STOP_LOADING": (), "WAIT_FOR_PAGE": (),
    "NAVIGATE_TO_WEBSITE": ("site", "tab"), "SEARCH_GOOGLE": ("query", "tab"), "SEARCH_YOUTUBE": ("query", "tab"), "GO_BACK": (), "GO_FORWARD": (), "GO_HOME": (),
    "SCROLL_UP": ("slow",), "SCROLL_DOWN": ("slow",), "SCROLL_TOP": (), "SCROLL_BOTTOM": (), "CLICK": ("name",), "CLICK_RESULT": ("number",), "ENTER_TEXT": ("text", "enter"),
    "SELECT_ALL": (), "COPY": (), "PASTE": (), "ZOOM_IN": (), "ZOOM_OUT": (), "ZOOM_RESET": (), "FIND_ON_PAGE": ("text",), "READ_PAGE": (),
    "CHANGE_LANGUAGE": ("language",),
    "OTHER": ("text",),             # another command of Sera after "and", such as "play ..."
}
_CALCULATOR = {"OPEN_CALCULATOR", "CLOSE_CALCULATOR", "CALCULATE_EXPRESSION", "CONTINUE_CALCULATION", "CLEAR_CALCULATOR", "DELETE_LAST_DIGIT", "GET_CALCULATOR_RESULT", "CALCULATOR_MEMORY"}
# Words that also belong to WhatsApp, Gmail or other programs. Those are asked first.
_SHARED = {"SEARCH_GOOGLE", "SEARCH_YOUTUBE", "NAVIGATE_TO_WEBSITE", "GO_BACK", "GO_FORWARD", "SCROLL_UP", "SCROLL_DOWN", "SCROLL_TOP", "SCROLL_BOTTOM", "CLICK", "CLICK_RESULT", "ENTER_TEXT", "SELECT_ALL", "COPY",
           "PASTE", "GET_CALCULATOR_RESULT", "CALCULATE_EXPRESSION", "CONTINUE_CALCULATION", "CALCULATOR_MEMORY", "SWITCH_BACK", "OTHER"}


@dataclass(frozen=True)
class Command:
    name: str
    args: dict = field(default_factory=dict, hash=False)

    def __str__(self):
        inner = ", ".join(f"{k}={v}" for k, v in self.args.items() if v not in (None, False, "auto"))
        return self.name + (f" ({inner})" if inner else "")


# ============================================================ languages by voice
LANGUAGE_NAMES = {
    "en": "english angrezi ఇంగ్లీష్ ఇంగ్లీషు ఆంగ్లం ಇಂಗ್ಲಿಷ್ ಇಂಗ್ಲೀಷ್ ಆಂಗ್ಲ अंग्रेजी अंग्रेज़ी इंग्लिश".split(),
    "te": "telugu telegu telugo తెలుగు ತೆಲುಗು तेलुगु तेलुगू".split(),
    "kn": "kannada kannad canada kannadam కన్నడ కన్నడం ಕನ್ನಡ कन्नड़ कन्नड कनाडा".split(),
    "hi": "hindi हिंदी हिन्दी హిందీ హిందీలో ಹಿಂದಿ".split(),
}


def wanted_language(text):
    """'te' for "switch to Telugu", "తెలుగులో మాట్లాడు" or "तेलुगु में बदलो", else None."""
    t = _plain(text)
    words = t.split()
    if len(words) > 8:
        return None
    if re.search(r"\b(?:translate|meaning|word|song|movie|film|news|search|learn)\b", t):
        return None
    asks = re.search(r"\b(?:switch|change|speak|talk|use|set|reply|answer|respond|language|select|choose)\b|మార|మాట్లాడ|భాష|ಬದಲ|ಮಾತನಾಡ|ಮಾತಾಡ|ಭಾಷೆ|बदल|बात|बोल|भाषा|स्विच|స్విచ్|ಸ್ವಿಚ್", t)
    if not asks:
        return None
    found = {code for code, names in LANGUAGE_NAMES.items() for n in names for w in words if (w == n if n.isascii() else w.startswith(_plain(n)))}
    if len(found) > 1:                              # "change the language from English to Telugu"
        match = re.search(r"\b(?:to|in|into)\s+(\w+)$", t)
        found = {c for c, names in LANGUAGE_NAMES.items() if match and match.group(1) in names}
    return found.pop() if len(found) == 1 else None


# ============================================================ English sentences
_ORDINALS = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}
_NUM = r"(\d+(?:st|nd|rd|th)?|" + "|".join(_ORDINALS) + r"|last)"
_THIS = r"(?:(?:this|the|that|my|current|active|open|same|whole|entire|it|chrome|web) ?)*"
_OPEN = r"(?:open|go to|visit|launch|start|show me|show|take me to|navigate to|browse to|load|bring up)"
_SWITCH = r"(?:(?:please )?(?:switch|go|move|change|jump|come|take me|return|shift)(?: back)?(?: over)?(?: to)?|open|show|select|activate)"
_NEW = r"(?:a |an |the |one |some )?(?:new|another|separate|different|extra|fresh|blank|empty|one more|second)(?: (?:chrome|browser|google|blank|empty|new))?"
_INTO_NEW = rf"(?:in|on|into|using) {_NEW} tab"


def _which(text):
    text = text.strip()
    if text == "last":
        return -1
    number = _ORDINALS.get(text) or (int(re.match(r"\d+", text).group()) if re.match(r"\d", text) else None)
    return number if number else text


def _clean(text):
    """Small repairs of the recognition, and words that mean nothing."""
    t = re.sub(r"\s+", " ", text.lower().strip(" .,!?"))
    t = t.replace("you tube", "youtube").replace("u tube", "youtube").replace("chat gpt", "chatgpt").replace("g mail", "gmail").replace("’", "'")
    t = re.sub(r"\bgoogle chrome\b|\bgoogle crome\b|\b(?:crome|krome|chrom|grome)\b", "chrome", t)
    t = re.sub(r"\b(new|next|previous|this|current|close|another|last|first|second|third|the|youtube|closed|all|all open) (?:tap|tabb|tub|taab|tabe)(s?)\b", r"\1 tab\2", t)
    t = re.sub(r"\bre-?(fresh|load|open)\b|\bre (fresh|load|open)\b", lambda m: "re" + (m.group(1) or m.group(2)), t)
    t = re.sub(r"\bcalculators?\b|\bcalculater\b|\bcalci\b", "calculator", t)
    t = re.sub(r"^(?:(?:hey |hi )?(?:sera|sara|sarah|siri|shera|sira|cera|zara|sierra)[ ,]+|please |kindly |now |then |so |okay |ok |and |can you |could you |will you |would you |i want you to |i want to |just |also |let's |quickly )+", "", t)
    t = re.sub(r"(?: please| for me| now| right now| quickly| sera| also| once| again)+$", "", t)
    return t.strip(" ,")


def _site(name):
    name = re.sub(r"^(?:the |my )|(?: (?:website|site|web ?page|page|app))$", "", name.strip())
    if name in SITES:
        return name
    if re.fullmatch(r"(?:www\.|https?://)?[a-z0-9-]+(?:(?:\.| dot )[a-z0-9-]+)+(?:/\S*)?", name):
        return name
    return None


def _rules():
    """(pattern, function that makes the command). The first rule that fits the whole sentence wins."""
    c = Command

    def site(tab):
        return lambda m: (lambda s: c("NAVIGATE_TO_WEBSITE", {"site": s, "tab": tab}) if s else None)(_site(m.group("x")))

    def any_site(tab):
        return lambda m: unknown(next(m.group(g) for g in ("x", "y") if g in m.re.groupindex and m.group(g)), tab)

    def unknown(name, tab):
        """ "zomato" becomes zomato.com; several unknown words become a search, because an address cannot be guessed."""
        name = re.sub(r"^(?:the |my )", "", name.strip())
        if re.search(r"\b(?:it|this|that|e?mails?|links?|messages?|files?|results?|videos?|pages?|chats?|photos?)\b", name):
            return None
        if _site(name) or re.fullmatch(r"[a-z0-9-]+", name):
            return c("NAVIGATE_TO_WEBSITE", {"site": _site(name) or name, "tab": tab})
        return c("SEARCH_GOOGLE", {"query": name, "tab": "new" if tab == "new" else "current"})

    def search(name, tab="current"):
        return lambda m: c(name, {"query": m.group("x").strip(), "tab": tab}) if m.group("x").strip() not in ("this", "it", "that", "") else None

    def simple(name, **args):
        return lambda m: c(name, dict(args))
    x = r"(?P<x>.+?)"
    return [(re.compile(p), f) for p, f in (
        # ---- Calculator
        (r"(?:open|start|launch|run|show|bring up|start up)(?: (?:the|my|a|windows|desktop))* calculator(?: (?:app|application|window))?|calculator(?: open)?|open up (?:the )?calculator", simple("OPEN_CALCULATOR")),
        (r"(?:close|shut|exit|quit|stop|end)(?: down)?(?: (?:the|my|windows))* calculator(?: (?:app|application|window))?|calculator close", simple("CLOSE_CALCULATOR")),
        (r"(?:clear|reset|erase|empty)(?: (?:the|my|windows|everything in the|all in the))* calculator(?: (?:display|screen))?|(?:clear|erase) (?:everything|all|the display)|all clear|clear all", simple("CLEAR_CALCULATOR")),
        (r"(?:delete|remove|erase|clear|backspace)(?: (?:the|my|one|a|last|single))+ (?:digit|number|character|entry)|backspace", simple("DELETE_LAST_DIGIT")),
        (r"(?:(?:show|read|tell|give|say|speak)(?: me)?|what is|what's|whats)(?: out)?(?: (?:the|my|calculator|final|calculator's))* (?:result|answer)(?: (?:of the calculation|in the calculator|on the calculator|of the calculator|aloud))?"
         r"|what does the calculator (?:show|say|display)|read the calculator", simple("GET_CALCULATOR_RESULT")),
        (r"(?:(?:store|save|keep|put|add)(?: (?:it|this|that|the|result|answer|number))* (?:in|into) (?:the )?calculator memory|(?:calculator )?memory (?:store|save)|m s)", simple("CALCULATOR_MEMORY", what="store")),
        (r"(?:add(?: (?:it|this|that|the|result|answer|number))* to (?:the )?(?:calculator )?memory|(?:calculator )?memory (?:plus|add)|m plus)", simple("CALCULATOR_MEMORY", what="add")),
        (r"(?:subtract(?: (?:it|this|that|the|result|answer|number))* from (?:the )?(?:calculator )?memory|(?:calculator )?memory (?:minus|subtract)|m minus)", simple("CALCULATOR_MEMORY", what="subtract")),
        (r"(?:(?:recall|show|read) (?:the )?calculator memory|(?:calculator )?memory recall|recall (?:the )?memory|m r)", simple("CALCULATOR_MEMORY", what="recall")),
        (r"(?:(?:clear|delete|empty) (?:the )?calculator memory|calculator memory clear|memory clear|m c)", simple("CALCULATOR_MEMORY", what="clear")),
        # ---- Chrome window
        (r"(?:open|launch|start|run|show|open up|switch to|go to)(?: (?:the|my|a))* (?:chrome|browser)(?: (?:browser|app|window))?|chrome open", simple("OPEN_CHROME")),
        (r"(?:close|exit|quit|shut|shut down)(?: (?:the|my))* (?:chrome|browser)(?: (?:browser|app|window|completely))*|close all(?: the)?(?: open)? tabs|chrome close", simple("CLOSE_CHROME")),
        (r"(?:minimi[sz]e|hide)(?: (?:the|my))* (?:chrome|browser)(?: window)?|chrome minimi[sz]e", simple("MINIMIZE_CHROME")),
        (r"(?:maximi[sz]e|enlarge)(?: (?:the|my))* (?:chrome|browser)(?: window)?|chrome maximi[sz]e", simple("MAXIMIZE_CHROME")),
        (r"(?:restore|bring back|unminimi[sz]e)(?: (?:the|my))* (?:chrome|browser)(?: window)?|chrome restore", simple("RESTORE_CHROME")),
        # ---- new tabs
        (rf"(?:(?:open|create|make|start|add|give me|launch|get)(?: up)? )?{_NEW}(?: chrome)? tab(?: (?:in|on) (?:the )?(?:chrome|browser))?|(?:chrome|browser) new tab|open (?:a )?tab|new tab open", simple("OPEN_NEW_TAB")),
        (rf"(?:search|look up|find|google)(?: (?:for|google for|on google for))? {x} {_INTO_NEW}", search("SEARCH_GOOGLE", "new")),
        (rf"{_INTO_NEW},? (?:search|look up)(?: (?:for|google for))? {x}", search("SEARCH_GOOGLE", "new")),
        (rf"(?:open|launch|start|load|show|go to|visit) {x} {_INTO_NEW}", any_site("new")),
        (rf"(?:in|on) {_NEW} tab,? (?:open|launch|go to|visit) {x}|(?:open )?{_NEW} tab (?:with|for|and go to|of) (?P<y>.+)", any_site("new")),
        (rf"{_OPEN} {x},? (?:but |and )?(?:do not|don't|dont|without|never)(?: (?:close|closing|leave|leaving|lose|losing)) .*(?:tab|page|this|it)", any_site("new")),
        # ---- reopen before "open ... tab"
        (r"(?:reopen|restore|undo|bring back|open again|recover|open)(?: (?:the|my|that|a|last|recently|previously|just|i))*(?: closed)(?: (?:the|last))*(?: tabs?)?(?: again| back)?|reopen(?: (?:the|my|last|previous|that))* tab|undo close(?: tab)?"
         r"|(?:open|reopen|bring back) (?:the )?(?:last )?tab (?:that )?(?:i|which i) (?:just )?closed", simple("REOPEN_CLOSED_TAB")),
        # ---- closing
        (rf"(?:close|shut|remove|exit|delete) {_THIS}(?:tab|page|website)|(?:tab|this tab|chrome) close tab|close tab", simple("CLOSE_CURRENT_TAB")),
        (rf"(?:close|shut|remove) (?:the )?(?:tab (?:number )?{_NUM}|{_NUM} tab)", lambda m: c("CLOSE_TAB", {"which": _which(m.group(1) or m.group(2))})),
        (rf"(?:close|shut|remove) (?:the |my )?(?:tab|page) (?:that is |which is |that's |that |which )?(?:(?:currently|now) )?(?:showing|with|called|named|playing|having|of|for|shows|has) {x}(?: (?:in it|open|on it))?", lambda m: c("CLOSE_TAB", {"which": m.group("x")})),
        (rf"(?:close|shut|remove) (?:the |my )?{x} tab", lambda m: c("CLOSE_TAB", {"which": m.group("x")})),
        # ---- switching
        (rf"(?:{_SWITCH} )?(?:the )?(?:next|right)(?: chrome)? tab|(?:chrome )?next tab", simple("SWITCH_NEXT_TAB")),
        (r"(?:switch|go|come|return|take me|jump) back(?: to)?(?: (?:the|my))*(?: (?:previous|last|earlier|old|other|first))? (?:tab|page i was on)|switch back|(?:switch|go|return) (?:back )?to (?:the )?(?:tab|page) (?:that )?i (?:was|used|had)(?: on| in| open)?(?: (?:before|earlier|previously|last))?", simple("SWITCH_BACK")),
        (rf"(?:{_SWITCH} )?(?:the )?(?:previous|left|prior)(?: chrome)? tab|last tab", simple("SWITCH_PREVIOUS_TAB")),
        (rf"(?:{_SWITCH} )?(?:the )?(?:tab (?:number )?{_NUM}|{_NUM}(?: number)? tab)", lambda m: c("SWITCH_TO_TAB", {"which": _which(m.group(1) or m.group(2))})),
        (r"(?:duplicate|clone|copy)(?: (?:this|the|current|my|that|active))* tab|duplicate(?: (?:it|this|that))?|open this tab again", simple("DUPLICATE_TAB")),
        # ---- questions about tabs
        (r"(?:list|show|tell|read|name|say|give)(?: me| out)?(?: (?:all|the|my|of|open|chrome|names of|names))* tabs(?: (?:that are |which are )?(?:open|opened))?(?: in chrome)?|(?:what|which|how many) (?:chrome )?tabs (?:are|do i have)(?: (?:open|opened|there))*(?: in chrome)?|what are the open tabs", simple("LIST_TABS")),
        (r"(?:tell me|say|show|show me|what is|what's|which is)(?: (?:the|my|name of|name|title of|title))* (?:current|active|this|open) (?:tab|page)(?: (?:name|title))?|(?:which|what) (?:tab|page|website|site) (?:am i on|is this|is open|is active|is it)(?: now)?|current tab", simple("GET_CURRENT_TAB")),
        # ---- refresh
        (r"(?:refresh|reload)(?: (?:all|every|each|the|of|my|open|chrome|these))* tabs|(?:refresh|reload) (?:every|each) (?:open )?tab|(?:refresh|reload) (?:everything|all)", simple("REFRESH_ALL_TABS")),
        (r"(?:refresh|reload) (?:the |that )?(?:page|tab|website|one) (?:that |which )?i (?:have )?(?:opened|used|visited|had|was on|saw|had open)(?: (?:earlier|before|previously|last|first))*|(?:refresh|reload) (?:the )?(?:previous|earlier|last) (?:page|tab)", simple("REFRESH_TAB", which="opened earlier")),
        (rf"(?:refresh|reload) (?:the )?(?:tab (?:number )?{_NUM}|{_NUM} tab)", lambda m: c("REFRESH_TAB", {"which": _which(m.group(1) or m.group(2))})),
        (rf"(?:(?:refresh|reload|update)(?: {_THIS}(?:page|tab|website|site|browser|screen|window)?)?|(?:chrome|page|tab) (?:refresh|reload)|do a refresh|(?:page|tab|it) refresh)", simple("REFRESH_CURRENT_TAB")),
        (rf"(?:refresh|reload) (?:the |my )?{x}(?: (?:tab|page|website|site))", lambda m: c("REFRESH_TAB", {"which": m.group("x")})),
        (rf"(?:refresh|reload) (?:the |my )?{x}", lambda m: c("REFRESH_TAB", {"which": m.group("x")}) if _site(m.group("x")) else None),
        (r"(?:stop|cancel)(?: (?:the|this|page|tab))* loading(?: (?:the|this|page|tab|of))*", simple("STOP_LOADING")),
        (r"wait(?: (?:until|till|for|while))?(?: (?:the|this|it))*(?: page| tab| website| site)?(?: (?:to|is|has|gets|finishes|loads|loading|load|loaded|finish|completely|fully|done|ready|finished))+", simple("WAIT_FOR_PAGE")),
        # ---- moving
        (r"(?:chrome |browser )?(?:go |move |take me )?back(?: (?:to|one|a|the|in|previous|last|chrome|page|browser))*|previous page|last page", simple("GO_BACK")),
        (r"(?:chrome |browser )?(?:go |move |take me )?forward(?: (?:to|one|a|the|in|next|chrome|page|browser))*|next page", simple("GO_FORWARD")),
        (r"(?:(?:go to|open|show|take me to|go back to) )?(?:the |my |chrome |browser )*home ?page", simple("GO_HOME")),
        # ---- searching
        (rf"(?:search|look|find)(?: up)? (?:on |in )?youtube (?:for |about )?{x}|youtube search (?:for )?{x.replace('x>', 'z>')}", lambda m: c("SEARCH_YOUTUBE", {"query": (m.group("x") or m.group("z")).strip(), "tab": "current"})),
        (rf"(?:search|look|find)(?: up)?(?: for)? {x} (?:on|in|from) youtube", search("SEARCH_YOUTUBE")),
        (rf"find(?: for)?(?: the (?:word|words|text))? {x} (?:on|in|from) (?:this|the|that|current)(?: current| web)* ?(?:page|tab|website|article)", lambda m: c("FIND_ON_PAGE", {"text": m.group("x")})),
        (rf"(?:find|search)(?: for)? (?:on|in) (?:this|the) page(?: for)? {x}|search (?:this|the) page for (?P<y>.+)", lambda m: c("FIND_ON_PAGE", {"text": m.group("x") or m.group("y")})),
        (rf"(?:google|chrome) search (?:for )?{x}|(?:search|look)(?: up)? (?:(?:on |in )?(?:google|chrome|the web|the internet|internet|web|online) )(?:for |about )?(?P<y>.+)", lambda m: c("SEARCH_GOOGLE", {"query": m.group("x") or m.group("y"), "tab": "current"})),
        (rf"(?:search|look)(?: up)? (?:for |about )?{x} (?:on|in) (?:google|chrome|the web|the internet|internet)", search("SEARCH_GOOGLE")),
        (rf"(?:search for|search about|search|look up|google) {x}", search("SEARCH_GOOGLE")),
        # ---- the page
        (r"(?:scroll|go|move|jump)(?: all the way)?(?: up)? to (?:the )?(?:very )?(?:top|start|beginning)(?: of (?:the |this )?page)?|scroll (?:all the way|completely|fully) up|top of (?:the )?page", simple("SCROLL_TOP")),
        (r"(?:scroll|go|move|jump)(?: all the way)?(?: down)? to (?:the )?(?:very )?(?:bottom|end)(?: of (?:the |this )?page)?|scroll (?:all the way|completely|fully) down|bottom of (?:the )?page", simple("SCROLL_BOTTOM")),
        (r"scroll(?: the page| this page| it)? slowly(?: down(?:wards?)?)?|scroll(?: the page| this page| it)? down(?:wards?)?(?: (?:the|this) page)? slowly|slowly scroll(?: down)?|slow scroll", simple("SCROLL_DOWN", slow=True)),
        (r"scroll(?: the page| this page| it)? (?:up(?:wards?)? slowly|slowly up(?:wards?)?)|slowly scroll up", simple("SCROLL_UP", slow=True)),
        (r"(?:scroll|page|move)(?: the page| this page| it)? down(?:wards?)?(?: (?:a|the|this|little|bit|more|page|further|some))*|scroll(?: more| the page| this page| it)?", simple("SCROLL_DOWN")),
        (r"(?:scroll|page|move)(?: the page| this page| it)? up(?:wards?)?(?: (?:a|the|this|little|bit|more|page|further|some))*", simple("SCROLL_UP")),
        (rf"(?:click|click on|open|select|tap|press|play|choose)(?: on)? (?:the )?(?:{_NUM}(?: search| google| youtube)? (?:result|link|video|website|one)|(?:search )?(?:result|link|video) (?:number )?{_NUM})", lambda m: c("CLICK_RESULT", {"number": _which(m.group(1) or m.group(2))})),
        (rf"(?:click|tap)(?: on)? (?:the )?{x}(?: (?:button|link|option|tab|icon|menu))?", lambda m: c("CLICK", {"name": m.group("x")}) if m.group("x") not in ("it", "this", "that", "here") else None),
        (rf"(?:press|select|choose|open) (?:the )?{x} (?:button|link)", lambda m: c("CLICK", {"name": m.group("x")})),
        (rf"(?:type|enter|write|put) {x} (?:in|into|on) (?:the |this )?(?:active |current )?(?:search |text |input )?(?:box|bar|field)(?P<e>(?:,? and)? (?:press enter|search|hit enter|enter))?", lambda m: c("ENTER_TEXT", {"text": m.group("x"), "enter": bool(m.group("e"))})),
        (r"select (?:all|everything)(?: (?:the|text|on|this|page|of|it))*", simple("SELECT_ALL")),
        (r"copy(?: (?:the|this|that|it|selected|text|selection))*", simple("COPY")),
        (r"paste(?: (?:the|this|that|it|copied|text|here|clipboard))*", simple("PASTE")),
        (r"(?:chrome )?zoom in(?: (?:the|this|page|on|a|little|bit|more|it))*|(?:make|increase) (?:the |this )?(?:page|text|it|letters|zoom)(?: size)?(?: (?:bigger|larger))?|zoom", simple("ZOOM_IN")),
        (r"(?:chrome )?zoom out(?: (?:the|this|page|on|a|little|bit|more|it))*|(?:make|decrease|reduce) (?:the |this )?(?:page|text|it|letters|zoom)(?: size)?(?: smaller)?", simple("ZOOM_OUT")),
        (r"(?:reset|restore|normal|default|original)(?: (?:the|page|chrome))*(?: zoom| size)(?: level)?|zoom (?:reset|normal|to normal|to 100(?: percent)?)|actual size", simple("ZOOM_RESET")),
        (r"read(?: out)?(?: (?:this|the|current|that|web|whole|visible))* ?(?:page|web ?page|article|website)(?: (?:text|content|aloud|out loud|to me))*|read (?:the )?(?:text|content) (?:on|of) (?:this|the) page", simple("READ_PAGE")),
        # ---- websites, at the end because they are the widest
        (rf"{_SWITCH} (?:the |my )?{x} tab|{_SWITCH} (?:the )?tab (?:with|called|named|showing|of|for|that shows|that has) (?P<y>.+)", lambda m: c("SWITCH_TO_TAB", {"which": m.group("x") or m.group("y")})),
        (rf"(?:open|launch|start|show me|bring up) (?:the )?{x}(?: (?:in|on|with) (?:the )?(?:chrome|browser|google))?", site("auto")),
        (rf"(?:go to|visit|take me to|navigate to|browse to|load) (?:the )?{x}(?: (?:in|on|with) (?:the )?(?:chrome|browser|google|this tab|the current tab|the same tab))?", site("current")),
        (rf"(?:open|launch|show) (?:the )?{x} (?:in|on) (?:this|the current|the same) tab", any_site("current")),
        (rf"(?:open|go to|visit) (?:the )?(?:website|site)(?: of| called| named)? {x}|(?:open|go to|visit) (?:the )?(?P<y>.+?) (?:website|site|web ?page)", any_site("auto")),
    )]


_RULES = _rules()
_CONTINUE = re.compile(r"(?:(?P<a>plus|add|minus|subtract|less|times|multiply(?: it| that| this| the result)?(?: by| with)?|multiplied by|into|divide(?: it| that| this| the result)?(?: by)?|divided by|\+|-|\*|x|×|/|÷) ?(?P<n>-?\d+(?:\.\d+)?)"
                       r"(?: (?:to|from|with) (?:it|that|this|the (?:result|answer)))?)")
_SEARCHES = {"SEARCH_GOOGLE", "SEARCH_YOUTUBE", "FIND_ON_PAGE", "ENTER_TEXT", "CLICK"}


def _one(text):
    t = _clean(text)
    if not t or len(t) > 300:
        return None
    language = wanted_language(t)
    if language:
        return Command("CHANGE_LANGUAGE", {"language": language})
    digits = words_to_digits(t) if re.search(r"tab|result|link|video", t) and not re.search(r"\b(?:search|find|type|enter|first|second)\b", t) else t
    for pattern, make in _RULES:
        match = pattern.fullmatch(t) or (pattern.fullmatch(digits) if digits != t else None)
        if match:
            command = make(match)
            if command:
                return command
    plain = re.sub(r"(?<=\d),(?=\d)", "", words_to_digits(t))
    match = _CONTINUE.fullmatch(plain)
    if match:
        word = match.group("a")
        sign = "+" if re.match(r"plus|add|\+", word) else "-" if re.match(r"minus|subtract|less|-", word) else "/" if re.match(r"divi|/|÷", word) else "*"
        return Command("CONTINUE_CALCULATION", {"sign": sign, "number": float(match.group("n"))})
    if calc.looks_like_math(t) and calc.expression(t)[0]:
        return Command("CALCULATE_EXPRESSION", {"text": t})
    return None


def parse(text):
    """The commands in a sentence, in their order. An empty list when it is something else."""
    t = _clean(text)
    for joint in re.finditer(r",? (?:and then|and after that|after that|then|and also|and)\b ?|, ", t):
        left, right = parse(t[:joint.start()]) if joint.start() else [], t[joint.end():]
        if not left:
            continue
        after = parse(right)
        if left[-1].name in _SEARCHES and (not after or after[0].name in ("CLOSE_CHROME", "CLOSE_CURRENT_TAB", "CLOSE_CALCULATOR", "CLOSE_TAB", "OTHER")):
            continue                                # "search for how to open and close a file" is one search
        if not after and re.match(r"(?:open|close|play|launch|start) \w|take a screenshot", right):
            after = [Command("OTHER", {"text": right})]
        if after:
            return left + after
    one = _one(t)
    return [one] if one else []


def is_shared(commands):
    """True when WhatsApp or Gmail should be asked first."""
    return all(c.name in _SHARED and c.args.get("tab") != "new" for c in commands)


# ============================================================ Telugu, Kannada, Hindi and mixtures
_WORDS = {
    "OPEN": "open launch start|తెరువ తెరవ తెరువు తెరు ఓపెన్ స్టార్ట్ ప్రారంభించ లాంచ్ తెరచ|ತೆರೆ ತೆರಿ ತೆಗೆ ಓಪನ್ ಸ್ಟಾರ್ಟ್ ಪ್ರಾರಂಭಿಸ ಲಾಂಚ್|खोल ओपन स्टार्ट शुरू चालू लॉन्च",
    "OPENED": "|తెరిచి|ತೆರೆದು|खोलकर",
    "CLOSE": "close|మూసివే మూసే మూసి మూయ క్లోజ్ మూసెయ్|ಮುಚ್ಚ ಕ್ಲೋಸ್ ಕ್ಲೋಜ್ ಮುಚ್ಚಿ|बंद बन्द क्लोज क्लोज़",
    "NEW": "new another|కొత్త క్రొత్త న్యూ మరో ఇంకో మరొక|ಹೊಸ ನ್ಯೂ ಇನ್ನೊಂದು ಮತ್ತೊಂದು|नया नयी नई नए न्यू दूसरा एक और",
    "TAB": "tab tabs|ట్యాబ్ టాబ్ ట్యాబు టాబు ట్యాబ్ల|ಟ್ಯಾಬ್ ಟಾಬ್ ಟ್ಯಾಬ|टैब टॅब टेब",
    "CHROME": "chrome browser|క్రోమ్ బ్రౌజర్|ಕ್ರೋಮ್ ಬ್ರೌಸರ್ ಕ್ರೋಂ|क्रोम ब्राउज़र ब्राउजर",
    "CALC": "calculator|కాలిక్యులేటర్ క్యాలిక్యులేటర్ క్యాలికులేటర్ కాలిక్యులేటర్ క్యాలుక్యులేటర్ కాల్క్యులేటర్ క్యాల్క్యులేటర్|ಕ್ಯಾಲ್ಕುಲೇಟರ್ ಕ್ಯಾಲ್ಕ್ಯುಲೇಟರ್ ಕ್ಯಾಲ್ಕುಲೇಟರ ಕಾಲ್ಕುಲೇಟರ್|कैलकुलेटर कैल्कुलेटर केलकुलेटर कैलक्यूलेटर",
    "REFRESH": "refresh reload|రిఫ్రెష్ రీలోడ్ రీఫ్రెష్ రిఫ్రెస్|ರಿಫ್ರೆಶ್ ರೀಲೋಡ್ ರಿಫ್ರೆಷ್ ರೀಫ್ರೆಶ್|रिफ्रेश रीफ्रेश रिफ़्रेश रीलोड ताज़ा",
    "PAGE": "page website|పేజీ పేజి వెబ్సైట్|ಪುಟ ಪೇಜ್ ವೆಬ್ಸೈಟ್|पेज पृष्ठ पन्ना वेबसाइट",
    "ALL": "all|అన్ని అన్నీ మొత్తం|ಎಲ್ಲ ಎಲ್ಲಾ|सभी सारे सब सारी",
    "NEXT": "next|తదుపరి తర్వాతి తరువాతి నెక్స్ట్|ಮುಂದಿನ ನೆಕ್ಸ್ಟ್|अगला अगले अगली नेक्स्ट",
    "PREV": "previous|మునుపటి గత ముందటి ప్రీవియస్|ಹಿಂದಿನ ಪ್ರೀವಿಯಸ್|पिछला पिछले पिछली प्रीवियस",
    "GO": "go switch|వెళ్ళ వెళ్ల వెళ్ళు మారు మార్చ|ಹೋಗ ಬದಲಿಸ ಬದಲಾಯಿಸ|जाओ जाए जाइए जाना चलो स्विच",
    "BACK": "back|వెనక్కి వెనుకకు వెనక్కు బ్యాక్|ಹಿಂದಕ್ಕೆ ಹಿಂದೆ ಬ್ಯಾಕ್|वापस पीछे बैक",
    "FORWARD": "forward|ముందుకు ఫార్వర్డ్|ಮುಂದಕ್ಕೆ ಮುಂದೆ ಫಾರ್ವರ್ಡ್|आगे फॉरवर्ड",
    "SCROLL": "scroll|స్క్రోల్ స్క్రోలు|ಸ್ಕ್ರೋಲ್ ಸ್ಕ್ರಾಲ್|स्क्रॉल स्क्रोल",
    "UP": "up|పైకి పైన అప్|ಮೇಲೆ ಮೇಲಕ್ಕೆ ಅಪ್|ऊपर अप",
    "DOWN": "down|కిందికి కిందకు క్రిందికి కిందకి కింద డౌన్ కిందికు|ಕೆಳಗೆ ಕೆಳಕ್ಕೆ ಡೌನ್|नीचे डाउन",
    "ZOOM": "zoom|జూమ్|ಜೂಮ್|ज़ूम जूम",
    "IN": "in|ఇన్|ಇನ್|इन", "OUT": "out|అవుట్ ఔట్|ಔಟ್|आउट",
    "READ": "read|చదువ చదివి రీడ్|ಓದ ಓದಿ ರೀಡ್|पढ़ पढो पढ़ो रीड",
    "REOPEN": "reopen|మళ్ళీ మళ్లీ తిరిగి|ಮತ್ತೆ ಪುನಃ|फिर फिरसे दोबारा",
    "LAST": "last|చివరి లాస్ట్|ಕೊನೆಯ ಲಾಸ್ಟ್|आखिरी आख़िरी अंतिम लास्ट",
    "LIST": "list show|జాబితా చూపించ చూపు లిస్ట్ చెప్ప|ಪಟ್ಟಿ ತೋರಿಸ ಲಿಸ್ಟ್ ಹೇಳ|सूची दिखा लिस्ट बता",
    "CLEAR": "clear|క్లియర్|ಕ್ಲಿಯರ್ ಕ್ಲೀಯರ್|क्लियर साफ साफ़",
    "DELETE": "delete remove|తొలగించ తీసేయ డిలీట్|ಅಳಿಸ ತೆಗೆದುಹಾಕ ಡಿಲೀಟ್|हटा मिटा डिलीट",
    "DIGIT": "digit|అంకె అంకెను|ಅಂಕಿ ಅಂಕೆ|अंक",
    "RESULT": "result answer|ఫలితం ఫలితాన్ని సమాధానం జవాబు రిజల్ట్|ಫಲಿತಾಂಶ ಉತ್ತರ ರಿಸಲ್ಟ್|नतीजा परिणाम उत्तर जवाब रिजल्ट",
    "MINIMIZE": "minimize|మినిమైజ్|ಮಿನಿಮೈಸ್|मिनिमाइज़ मिनिमाइज",
    "MAXIMIZE": "maximize|మాక్సిమైజ్ మ్యాక్సిమైజ్|ಮ್ಯಾಕ್ಸಿಮೈಸ್ ಮ್ಯಾಕ್ಸಿಮೈಜ್|मैक्सिमाइज़ मैक्सिमाइज",
    "STOP": "stop|ఆపు ఆపండి స్టాప్|ನಿಲ್ಲಿಸ ಸ್ಟಾಪ್|रुको रोको स्टॉप",
    "CURRENT": "current|ప్రస్తుత|ಪ್ರಸ್ತುತ|मौजूदा वर्तमान",
    "AND": "and|మరియు అండ్|ಮತ್ತು ನಂತರ ಆಂಡ್|और एंड",
    # sums
    "PLUS": "plus +|ప్లస్|ಪ್ಲಸ್|प्लस जमा", "MINUS": "minus -|మైనస్|ಮೈನಸ್|माइनस",
    "TIMES": "times into x * ×|ఇంటూ ఇంటు|ಇಂಟು ಇಂಟೂ|इंटू गुना", "BY": "divided / ÷|బై|ಬೈ|बटा",
    "ADD": "add|కలుపు కలప కలిపి కూడు కూడండి కలుప|ಸೇರಿಸ ಕೂಡಿಸ ಕೂಡು ಕೂಡಿ|जोड़ जोड",
    "SUBTRACT": "subtract|తీసివే తీసి|ಕಳೆ ಕಳೆಯಿರಿ|घटा",
    "MULTIPLY": "multiply|గుణించ గుణించు గుణి|ಗುಣಿಸ|गुणा",
    "DIVIDE": "divide|భాగించ భాగహార|ಭಾಗಿಸ ಭಾಗಾಕಾರ|भाग विभाजित",
    "PERCENT": "percent %|శాతం శాతము పర్సెంట్|ಶೇಕಡಾ ಪ್ರತಿಶತ ಪರ್ಸೆಂಟ್ ಶೇಕಡ|प्रतिशत परसेंट फीसदी",
    "ROOT": "root|వర్గమూల|ವರ್ಗಮೂಲ|वर्गमूल",
    "CALCULATE": "calculate|లెక్కించ లెక్క క్యాలిక్యులేట్ కాలిక్యులేట్|ಲೆಕ್ಕ ಕ್ಯಾಲ್ಕುಲೇಟ್|गणना हिसाब कैलकुलेट",
}
_FILLERS = {  # words that mean nothing for these commands; compared as whole words
    *"please the a an sera to this that my it on me do is".split(),
    *"లో లోని ని ను కి కు ఈ ఆ దయచేసి సేరా సెరా చేయి చేయండి చెయ్యి చెయ్యండి చెయ్ చేయ్ చేసి చేయు ఒక ఎంత నాకు అని కొంచెం అవ్వు".split(),
    *"ನಲ್ಲಿ ಲ್ಲಿ ಅಲ್ಲಿ ಅನ್ನು ವನ್ನು ನ್ನು ಗೆ ಕ್ಕೆ ಈ ಆ ದಯವಿಟ್ಟು ಸೆರಾ ಸೇರಾ ಮಾಡು ಮಾಡಿ ಮಾಡಿರಿ ಒಂದು ಎಷ್ಟು ನನಗೆ ಅಂತ ಸ್ವಲ್ಪ ರ ಯ".split(),
    *"में को का की के इस इसे यह ये उस वह सेरा कृपया प्लीज प्लीज़ करो करें कर करिए कीजिए कीजिये दो दें दीजिए देना दे मुझे कितना है हैं क्या होगा होता जी एक लो लिए मेरा मेरे मेरी पर वाला वाले ज़रा जरा हो".split(),
}
_FROM = {"నుండి", "నుంచి", "ರಿಂದ", "ಇಂದ", "दर", "से", "from"}
_WITH = {"తో", "చేత", "ರಿಂದ", "ಇಂದ", "से", "by", "with"}
_NATIVE_SITES = {
    "youtube": "youtube యూట్యూబ్ యూట్యూబు యుట్యూబ్ ಯೂಟ್ಯೂಬ್ ಯುಟ್ಯೂಬ್ यूट्यूब युट्यूब", "google": "google గూగుల్ ಗೂಗಲ್ गूगल",
    "gmail": "gmail జీమెయిల్ జిమెయిల్ ಜಿಮೇಲ್ ಜೀಮೇಲ್ ಜಿಮೈಲ್ जीमेल", "instagram": "instagram ఇన్స్టాగ్రామ్ ಇನ್ಸ್ಟಾಗ್ರಾಮ್ ಇನ್‍ಸ್ಟಾಗ್ರಾಮ್ इंस्टाग्राम इन्स्टाग्राम",
    "facebook": "facebook ఫేస్బుక్ ಫೇಸ್ಬುಕ್ फेसबुक", "amazon": "amazon అమెజాన్ ಅಮೆಜಾನ್ अमेजन अमेज़न", "flipkart": "flipkart ఫ్లిప్కార్ట్ ಫ್ಲಿಪ್ಕಾರ್ಟ್ फ्लिपकार्ट",
    "wikipedia": "wikipedia వికీపీడియా ವಿಕಿಪೀಡಿಯ विकिपीडिया", "chatgpt": "chatgpt చాట్జిపిటి ಚಾಟ್ಜಿಪಿಟಿ चैटजीपीटी",
}
_NATIVE_ORDINALS = {
    1: "first మొదటి ಮೊದಲ ಮೊದಲನೆಯ ಮೊದಲನೇ पहला पहले पहली", 2: "second రెండవ రెండో ఎರಡನೇ ಎರಡನೆಯ ಎರಡನೇ दूसरे दूसरी", 3: "third మూడవ మూడో ಮೂರನೇ ಮೂರನೆಯ तीसरा तीसरे तीसरी",
    4: "fourth నాలుగవ నాలుగో ನಾಲ್ಕನೇ ನಾಲ್ಕನೆಯ चौथा चौथे चौथी", 5: "fifth ఐదవ ఐదో ಐದನೇ ಐದನೆಯ पांचवां पाँचवाँ पांचवें पाँचवें पांचवे",
}


def _plain(text):
    """Lower case, normal digits, no joiners and no punctuation. The same word then always has the same letters."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFD", text.lower()).replace("\u093c", "")).replace("\u200c", "").replace("\u200d", "")
    text = "".join(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)", " ", text)
    text = re.sub(r"(?<=\d)\s*([+*/×÷%-])\s*", r" \1 ", text)
    return re.sub(r"\s+", " ", re.sub(r"[.](?!\d)|[,!?।॥\"'“”‘’]", " ", text)).strip()


def _build():
    whole, stems = {}, []
    for concept, text in _WORDS.items():
        english, *native = text.split("|")
        whole.update({w: concept for w in english.split()})
        stems += [(_plain(w), concept) for part in native for w in part.split()]
    sites = [(_plain(w), name) for name, words in _NATIVE_SITES.items() for w in words.split()]
    ordinals = {_plain(w): n for n, words in _NATIVE_ORDINALS.items() for w in words.split()}
    return whole, sorted(stems, key=lambda x: -len(x[0])), sorted(sites, key=lambda x: -len(x[0])), ordinals, {_plain(w) for w in _FILLERS}


_WHOLE, _STEMS, _SITE_STEMS, _ORDINAL_WORDS, _FILL = _build()
_NATIVE_CALL = re.compile(r"^(?:హే|హాయ్|ఓకే|ಹೇ|ಹಾಯ್|ಓಕೆ|हे|हाय|ओके|hey|hi|ok)?\s*(?:సేరా|సెరా|సీరా|సారా|సిరా|ಸೇರಾ|ಸೆರಾ|ಸೀರಾ|ಸಾರಾ|ಸಿರಾ|सेरा|सीरा|सारा|सिरी|सैरा|sera|sara|siri)(?=\s|$)\s*")


def without_name(text):
    """(text without "Sera," at the start, was the name there?)"""
    plain = unicodedata.normalize("NFC", text).strip(" ,.!?")
    match = _NATIVE_CALL.match(plain)
    return (plain[match.end():].strip(" ,.!?"), True) if match else (text, False)


def _concepts(text):
    """[(concept, value)] of a sentence, or None when it has a word that is not known here."""
    out = []
    for word in _plain(text).split():
        if re.fullmatch(r"-?\d+(?:\.\d+)?", word):
            out.append(("NUMBER", word))
        elif word in _ORDINAL_WORDS:
            out.append(("ORDINAL", _ORDINAL_WORDS[word]))
        elif word in _WHOLE:
            out.append((_WHOLE[word], word))
        elif word in _FROM or word in _WITH:
            out.append(("CASE", word))
        elif word in _FILL:
            continue
        else:
            site = next((name for stem, name in _SITE_STEMS if word.startswith(stem)), None)
            stem = next((c for s, c in _STEMS if len(s) > 1 and word.startswith(s)), None)
            if site:
                out.append(("SITE", site))
            elif stem:
                out.append((stem, word))
                if stem in ("OPENED",):
                    out.append(("AND", ""))
            else:
                return None
    return out


def _sum(items):
    """ "500 కి 250 కలుపు" -> "calculate 500 plus 250". None when it is not clear which number is which."""
    kinds = [k for k, _ in items]
    numbers = [v for k, v in items if k == "NUMBER"]
    core = [(k, v) for k, v in items if k in ("NUMBER", "PLUS", "MINUS", "TIMES", "BY", "PERCENT")]
    signs = {"PLUS": "plus", "MINUS": "minus", "TIMES": "times", "BY": "divided by"}
    # 250 plus 350 minus 20: a sign stands between the numbers
    if len(core) >= 3 and all(k == ("NUMBER" if i % 2 == 0 else k) and (i % 2 == 0 or k in signs) for i, (k, _) in enumerate(core)) and len(core) % 2:
        if not {"ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "ROOT"} & set(kinds):
            return "calculate " + " ".join(v if k == "NUMBER" else signs[k] for k, v in core)
    if len(numbers) == 1 and "ROOT" in kinds and not {"ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"} & set(kinds):
        return f"calculate the square root of {numbers[0]}"
    if len(numbers) != 2:
        return None
    a, b = numbers
    verbs = {"ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "PERCENT"} & set(kinds)
    if len(verbs) != 1:
        return None
    verb = verbs.pop()
    after_first = items[kinds.index("NUMBER") + 1] if kinds.index("NUMBER") + 1 < len(items) else ("", "")
    second = len(kinds) - 1 - kinds[::-1].index("NUMBER")
    after_second = items[second + 1] if second + 1 < len(items) else ("", "")
    if verb == "ADD":
        return f"calculate {a} plus {b}"
    if verb == "MULTIPLY":
        return f"calculate {a} times {b}"
    if verb == "SUBTRACT":                          # "500 में से 250 घटाओ", "250 को 500 से घटाओ"
        if after_first[0] == "CASE" and after_second[0] != "CASE":
            return f"calculate {a} minus {b}"
        if after_second[0] == "CASE" and after_first[0] != "CASE":
            return f"calculate {b} minus {a}"
        return None
    if verb == "DIVIDE":                            # "1000 ను 25 తో భాగించు"
        if after_second[0] == "CASE" and after_first[0] != "CASE":
            return f"calculate {a} divided by {b}"
        return None
    place = kinds.index("PERCENT")                  # "800 का 25 प्रतिशत", in Kannada also "ಶೇಕಡಾ 25"
    if items[place][1].startswith(("ಶೇಕಡ",)) and place + 1 < len(items) and kinds[place + 1] == "NUMBER":
        part = items[place + 1][1]
    elif place and kinds[place - 1] == "NUMBER":
        part = items[place - 1][1]
    else:
        return None
    whole = b if part == a else a
    return f"calculate {part} percent of {whole}"


def _english(items):
    """The English command for one group of concepts, or None."""
    if not items:
        return None
    items = [("OPEN" if k == "OPENED" else k, v) for k, v in items]
    kinds = [k for k, _ in items]
    s = set(kinds) - {"CASE"}
    if "NUMBER" in s and s & {"PLUS", "MINUS", "TIMES", "BY", "ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "PERCENT", "ROOT"}:
        return _sum(items)
    site = next((v for k, v in items if k == "SITE"), None)
    number = next((v for k, v in items if k in ("ORDINAL", "NUMBER")), None)
    s -= {"NUMBER", "ORDINAL", "SITE", "CALCULATE" if "CALC" in s else ""}
    chrome = s - {"CHROME", "PAGE", "CURRENT"}
    if len([k for k in kinds if k == "SITE"]) > 1:
        return None
    if s == {"CALC"} and site is None and number is None:
        return "open calculator"
    if "CALC" in s:
        return {frozenset({"OPEN"}): "open calculator", frozenset({"CLOSE"}): "close calculator", frozenset({"CLEAR"}): "clear the calculator", frozenset({"RESULT"}): "show the result"}.get(frozenset(s - {"CALC", "LIST"} or {"RESULT"})) if number is None and not site else None
    if s <= {"DELETE", "DIGIT", "LAST"} and {"DELETE", "DIGIT"} <= s:
        return "delete the last digit"
    if s <= {"RESULT", "LIST", "READ"} and "RESULT" in s:
        return "show the result"
    if s == {"STOP"} and not site:
        return "stop"
    if "TAB" in s:
        rest = chrome - {"TAB"}
        if site:
            if "NEW" in rest and rest <= {"NEW", "OPEN"}:
                return f"open {site} in a new tab"
            return {frozenset({"REFRESH"}): f"refresh the {site} tab", frozenset({"CLOSE"}): f"close the {site} tab", frozenset({"GO"}): f"switch to the {site} tab", frozenset({"OPEN"}): f"switch to the {site} tab"}.get(frozenset(rest))
        if number is not None:
            return {frozenset({"REFRESH"}): f"refresh tab {number}", frozenset({"CLOSE"}): f"close tab {number}", frozenset({"GO"}): f"switch to tab {number}", frozenset({"OPEN"}): f"switch to tab {number}"}.get(frozenset(rest))
        if rest == {"NEW", "OPEN"} or rest == {"NEW"}:
            return "open a new tab"
        if "REFRESH" in rest:
            return "refresh all tabs" if rest == {"REFRESH", "ALL"} else "refresh this page" if rest == {"REFRESH"} else None
        if rest in ({"NEXT"}, {"NEXT", "GO"}, {"NEXT", "OPEN"}):
            return "next tab"
        if rest in ({"PREV"}, {"PREV", "GO"}, {"PREV", "OPEN"}, {"PREV", "GO", "BACK"}):
            return "previous tab"
        if rest == {"CLOSE"}:
            return "close this tab"
        if "REOPEN" in rest and rest <= {"REOPEN", "OPEN", "LAST", "CLOSE"} and "OPEN" in rest:
            return "reopen the last closed tab"
        if "LIST" in rest and rest <= {"LIST", "ALL", "OPEN"}:
            return "tell me the current tab" if "CURRENT" in s else "list all open tabs"
        return None
    if number is not None and "SCROLL" not in s:
        return None
    if site:
        rest = chrome
        if rest == {"REFRESH"}:
            return f"refresh the {site} tab"
        if rest == {"CLOSE"}:
            return f"close the {site} tab"
        return f"open {site}" if rest in ({"OPEN"}, {"GO"}) else None
    if "REFRESH" in s:
        return "refresh this page" if chrome == {"REFRESH"} else None
    if "SCROLL" in s:
        return {frozenset({"UP"}): "scroll up", frozenset({"DOWN"}): "scroll down", frozenset(): "scroll down"}.get(frozenset(chrome - {"SCROLL"}))
    if "ZOOM" in s:
        return {frozenset({"IN"}): "zoom in", frozenset({"OUT"}): "zoom out", frozenset(): "zoom in"}.get(frozenset(chrome - {"ZOOM"}))
    if "PAGE" in s and "READ" in s and chrome == {"READ"}:
        return "read this page"
    if "PAGE" in s and "PREV" in s and chrome <= {"PREV", "GO"} or chrome == {"BACK", "GO"} or chrome == {"BACK"}:
        return "go back"
    if "PAGE" in s and "NEXT" in s and chrome <= {"NEXT", "GO"} or chrome == {"FORWARD", "GO"}:
        return "go forward"
    if "CHROME" in s:
        return {frozenset({"OPEN"}): "open chrome", frozenset({"CLOSE"}): "close chrome", frozenset({"MINIMIZE"}): "minimize chrome", frozenset({"MAXIMIZE"}): "maximize chrome"}.get(frozenset(chrome))
    return None


def native_to_english(text):
    """A short command in Telugu, Kannada, Hindi or a mixture, as an English command. None: the AI has to translate it."""
    items = _concepts(text)
    if not items:
        return None
    groups = [[]]
    for item in items:
        if item[0] == "AND":
            groups.append([])
        else:
            groups[-1].append(item)
    parts = [_english(g) for g in groups if g]
    return " and ".join(parts) if parts and all(parts) else None


TRANSLATE = (
    "You translate a command that a user in India spoke to the voice assistant Sera on a Windows laptop. It is Telugu, Kannada, Hindi or a mixture with English, and the speech recognition may have made small mistakes. "
    "Give ONE short English command and nothing else. Examples of commands: open notepad; open calculator; calculate 500 plus 250; clear the calculator; show the result; open a new tab; open youtube in a new tab; "
    "close this tab; close the youtube tab; switch to the next tab; switch to tab 3; refresh this page; refresh all tabs; go back; search for python tutorials; search youtube for old songs; scroll down; "
    "find machine learning on this page; click the first search result; read this page; analyse reliance; analyse tcs on the 5 minute timeframe; show the nifty trend; predict the next candle of bank nifty; is infosys bullish or bearish; support and resistance for hdfc bank; analyse usd inr; show my portfolio; read my unread messages; send a message to Rahul saying ...; what is the weather. "
    "Two actions are joined with 'and'. Write names of people and websites in Latin letters. Text that shall be sent to somebody stays in its own language and script. A question stays a question, in English. "
    "Never change, add or leave out a number, a mathematical sign, a name, a date or an amount. If you cannot tell what was meant, write UNCLEAR. Never answer the command.")

CHOOSE = (
    "You choose the command for the voice assistant Sera. The user talks about the Chrome browser or the Windows Calculator. Answer only with JSON: {\"commands\": [{\"name\": ..., ...}]}. "
    "Allowed names with their fields: " + "; ".join(f"{n}({', '.join(a)})" for n, a in COMMANDS.items() if n not in ("OTHER", "CHANGE_LANGUAGE", "CONTINUE_CALCULATION")) + ". "
    "which: a tab number, or words from its title, or 'opened earlier'. tab: 'new' or 'current'. slow and enter: true or false. Take every number, name and search word exactly from the sentence. "
    "Use {\"commands\": []} when the sentence is a question, when no command fits or when you are not sure.")


def choose_with_ai(text, ask):
    """Let the AI pick from the list for an unusual sentence. Everything that it returns is checked."""
    t = _clean(text)
    if not re.search(r"\b(?:tabs?|page|chrome|browser|website|scroll|zoom|calculator|refresh|reload|search results?)\b", t) or len(t.split()) > 30:
        return []
    if re.match(r"(?:what (?:is|are) (?:a|an|the (?:use|difference|meaning))|how (?:do|does|to|can)|why|who|explain|tell me about|define|when|send|write|email|message|remember)\b", t):
        return []
    try:
        answer = ask(CHOOSE, t)
        data = json.loads(re.search(r"\{.*\}", answer, re.S).group())["commands"]
    except (RuntimeError, AttributeError, ValueError, KeyError, TypeError):
        return []
    out = []
    for item in data[:4] if isinstance(data, list) else []:
        command = _checked(item, t)
        if command is None:
            return []
        out.append(command)
    return out


def _checked(item, text):
    """A command from the AI, or None. Numbers and words must come from the sentence of the user."""
    if not isinstance(item, dict) or item.get("name") not in COMMANDS or item["name"] in ("OTHER", "CHANGE_LANGUAGE", "CONTINUE_CALCULATION"):
        return None
    said, numbers = set(re.findall(r"\w+", text.lower())), calc.numbers_in(text)
    args = {}
    for key in COMMANDS[item["name"]]:
        value = item.get(key)
        if key == "tab":
            args[key] = value if value in ("new", "current") else "auto"
        elif key in ("slow", "enter"):
            args[key] = value is True
        elif key == "what":
            if value not in calc.MEMORY:
                return None
            args[key] = value
        elif key in ("which", "number") and (isinstance(value, int) or str(value).isdigit()):
            ordinals = {_ORDINALS[w] for w in said & set(_ORDINALS)}
            if not (float(value) in numbers or int(value) in ordinals or int(value) == 1 and key == "number"):
                return None
            args[key] = int(value)
        elif isinstance(value, str) and value.strip() and len(value) < 300:
            words = re.findall(r"\w+", value.lower())
            if value != "opened earlier" and not (words and all(w in said or w in text.lower() for w in words)):
                return None
            args[key] = value.strip()
        else:
            return None
    return Command(item["name"], args)


# ============================================================ carrying the commands out
class Runner:
    """Runs the commands one after the other, stops at the first problem, and says what really happened."""
    def __init__(self, calculator, chrome, speak, ask=lambda question: "", said_yes=lambda answer: False, interpret=None, set_language=None, other=None):
        self.calculator, self.chrome, self.speak, self.ask, self.said_yes = calculator, chrome, speak, ask, said_yes
        self.interpret, self.set_language, self.other = interpret or calc.expression, set_language, other
        self.last_app = ""                          # "calculator" or "chrome": what "it" means
        self.report = []                            # (command, ok, words) of the last sentence, for the test report

    def fits(self, commands):
        """Some words make sense only right after Chrome or the Calculator was used."""
        first = commands[0].name
        if first in ("CONTINUE_CALCULATION", "GET_CALCULATOR_RESULT", "CALCULATOR_MEMORY", "DELETE_LAST_DIGIT"):
            return self.last_app == "calculator" or self.calculator.is_open()
        if first in ("COPY", "PASTE", "SELECT_ALL", "CLICK", "ENTER_TEXT", "GO_BACK", "GO_FORWARD", "SCROLL_UP", "SCROLL_DOWN", "SCROLL_TOP", "SCROLL_BOTTOM"):
            return self.last_app == "chrome" or self.chrome.is_open()
        return True

    def run(self, commands, uncertain=False):
        self.report = []
        if len(commands) > 1 and commands[0].name == "OPEN_CALCULATOR" and commands[1].name == "CALCULATE_EXPRESSION":
            commands = commands[1:]                 # calculating opens it anyway
        for i, command in enumerate(commands):
            print("[Command]", command)
            try:
                words = self._do(command, uncertain)
                ok = True
            except (ChromeError, CalculatorError) as problem:
                words, ok = str(problem), False
            except Exception as error:
                print(f"[{command.name} Error]:", repr(error))
                words, ok = "That did not work. The details are in the log.", False
            self.report.append((command, ok, words))
            if command.name != "OTHER" and command.name != "CHANGE_LANGUAGE":
                self.last_app = "calculator" if command.name in _CALCULATOR else "chrome"
            if words:
                self.speak(words)
            if not ok:
                if i + 1 < len(commands):
                    self.speak("So I did not do the rest.")
                return False
        return True

    def _do(self, command, uncertain):
        c, k, a, n = self.chrome, self.calculator, command.args, command.name
        if n == "CHANGE_LANGUAGE":
            return self.set_language(a["language"])
        if n == "OTHER":
            if not self.other(a["text"]):
                raise ChromeError(f"I could not do this part: {a['text']}.")
            return ""
        if n in _CALCULATOR:
            return self._calculate(command, uncertain)
        simple = {
            "OPEN_CHROME": c.open, "CLOSE_CHROME": c.close, "OPEN_NEW_TAB": c.new_tab, "CLOSE_CURRENT_TAB": c.close_tab, "SWITCH_BACK": c.switch_back, "REOPEN_CLOSED_TAB": c.reopen_tab, "DUPLICATE_TAB": c.duplicate_tab,
            "LIST_TABS": c.list_tabs, "GET_CURRENT_TAB": c.current_tab, "REFRESH_CURRENT_TAB": c.refresh, "REFRESH_ALL_TABS": c.refresh_all, "STOP_LOADING": c.stop, "WAIT_FOR_PAGE": c.wait, "GO_HOME": c.home}
        if n in simple:
            return simple[n]()
        if n in ("MINIMIZE_CHROME", "MAXIMIZE_CHROME", "RESTORE_CHROME"):
            return c.window(n.split("_")[0].lower())
        if n in ("SWITCH_NEXT_TAB", "SWITCH_PREVIOUS_TAB"):
            return c.step(1 if "NEXT" in n else -1)
        if n in ("SWITCH_TO_TAB", "CLOSE_TAB", "REFRESH_TAB"):
            return {"SWITCH_TO_TAB": c.switch_to, "CLOSE_TAB": c.close_tab, "REFRESH_TAB": c.refresh}[n](a["which"])
        if n == "NAVIGATE_TO_WEBSITE":
            return c.open_site(a["site"], a.get("tab") or "auto")
        if n in ("SEARCH_GOOGLE", "SEARCH_YOUTUBE"):
            return c.search(a["query"], "youtube" if n.endswith("YOUTUBE") else "google", "new" if a.get("tab") == "new" else "current")
        if n in ("GO_BACK", "GO_FORWARD"):
            return c.move("back" if n == "GO_BACK" else "forward")
        if n.startswith("SCROLL_"):
            return c.scroll(n[7:].lower(), bool(a.get("slow")))
        if n == "CLICK":
            return c.click(a["name"])
        if n == "CLICK_RESULT":
            return c.click_result(a["number"])
        if n == "ENTER_TEXT":
            return c.type_text(a["text"], bool(a.get("enter")))
        if n in ("SELECT_ALL", "COPY", "PASTE"):
            return c.edit({"SELECT_ALL": "select"}.get(n, n.lower()))
        if n.startswith("ZOOM_"):
            return c.zoom(n[5:].lower())
        if n == "FIND_ON_PAGE":
            return c.find(a["text"])
        if n == "READ_PAGE":
            return self._read()
        raise ChromeError("I do not know this command.")

    def _read(self):
        text = self.chrome.read()
        parts = [p.strip() for p in re.findall(r".{1,600}(?:[.!?।](?= |$)|\s|$)", text) if p.strip()]
        for i, part in enumerate(parts[:8]):
            self.speak(part)
            if i + 1 < len(parts[:8]) and not self.said_yes(self.ask("Shall I read on?")):
                return "Okay."
        return ""

    def _calculate(self, command, uncertain):
        k, a, n = self.calculator, command.args, command.name
        if n == "OPEN_CALCULATOR":
            k.open()
            return "Opening Calculator."
        if n == "CLOSE_CALCULATOR":
            k.close()
            return "Calculator is closed."
        if n == "CLEAR_CALCULATOR":
            k.clear()
            return "Calculator is cleared."
        if n == "DELETE_LAST_DIGIT":
            return f"I deleted the last digit. Calculator shows {self._say(k.backspace())}."
        if n == "GET_CALCULATOR_RESULT":
            return f"Calculator shows {self._say(k.result())}."
        if n == "CALCULATOR_MEMORY":
            shown = k.memory(a["what"])
            return {"store": "The number is in the memory.", "add": "I added it to the memory.", "subtract": "I subtracted it from the memory.", "clear": "The memory is empty."}.get(a["what"], f"Calculator shows {self._say(shown)}.")
        if n == "CONTINUE_CALCULATION":
            words = {"+": "plus", "-": "minus", "*": "times", "/": "divided by"}[a["sign"]]
            before, shown = k.go_on(a["sign"], int(a["number"]) if float(a["number"]).is_integer() else a["number"])
            return self._answer(f"{before} {words} {calc._plain(a['number'])}", shown)
        sum_, words = self.interpret(a["text"])
        if not sum_:
            raise CalculatorError("I am not sure about the numbers or the sign. Please say the calculation again.")
        if uncertain and not self.said_yes(self.ask(f"Did you say {words}?")):
            return "Okay, please say the calculation again."
        try:
            expected = calc.safe_calculate(sum_)
        except ZeroDivisionError:
            expected = None                         # the Calculator shall say it
        except (ValueError, OverflowError, SyntaxError):
            raise CalculatorError("I cannot do this calculation. Please check the numbers.")
        return self._answer(words, k.calculate(sum_, expected))

    def _say(self, text):
        return text if calc.WindowsCalculator.number(text) is None else calc.WindowsCalculator.spoken(text)

    def _answer(self, words, shown):
        if calc.WindowsCalculator.number(shown) is None:
            return f"Calculator says: {shown}."
        return f"{words} is {self._say(shown)}."
