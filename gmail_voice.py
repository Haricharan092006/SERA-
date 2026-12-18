"""Voice and text commands for Gmail. This is the only module that talks to the user.

Order for every command: understand, check what is missing, ask if needed, act, verify, report.
"""
import os
import re
import time

from . import gmail_attachments as files
from .gmail_ai import GmailAI, is_urgent
from .gmail_client import GmailClient
from .gmail_contacts import Contacts, Person, plain, spoken_address
from .gmail_auth import permanent_delete_allowed
from .gmail_manage import GmailManager
from .gmail_read import GmailReader, speak_email
from .gmail_reply import forward, reply
from .gmail_search import quoted, to_query, valid_query
from .gmail_send import Draft, GmailSender
from .gmail_session import EmailSession, State, handle_email_confirmation, plain_answer
from .gmail_utils import Cancelled, GmailError, for_speech, log, plural, polish, say_address, say_date, set_up_logging
from .gmail_writer import TONES, EmailWriter, add_sentence, identify_email_tone, remove_part

MANY = 500          # the most emails that one command may change
LOW_CONFIDENCE = 0.6
CONTEXT = 600       # seconds in which "reply", "star it" or "next one" still mean Gmail

EXAMPLES = [
    "check my email", "read my latest email", "read my first unread email", "read all unread emails", "read the email from rahul",
    "read the email about the project", "summarize this email", "translate this email to hindi", "find emails from rahul last week",
    "find emails with pdf attachments", "send an email to rahul about the meeting", "send an email to rahul saying i will attend",
    "reply saying i will attend", "reply to rahul saying thank you", "reply all saying thank you", "forward this email to priya",
    "mark this email as read", "star this email", "archive this email", "delete this email", "archive all read promotional emails",
    "create a label called college", "apply the label college to this email", "download the attachments", "summarize my inbox",
    "show urgent emails", "find unanswered emails", "what are my email deadlines", "open gmail"]
HELP = ("In Gmail I can read, search and summarize your emails, write, reply and forward after you say yes, handle attachments, "
        "and star, archive, label or delete. For example: read my latest email, or reply saying I will attend.")
_PLACES = {"inbox": "#inbox", "sent": "#sent", "drafts": "#drafts", "draft": "#drafts", "starred": "#starred", "spam": "#spam", "junk": "#spam",
           "trash": "#trash", "bin": "#trash", "important": "#imp", "all mail": "#all", "all email": "#all", "all emails": "#all"}
_ORDER = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split())}
_THIS = r"(?:this|that|the|it|current|the current|the open)(?: (?:email|message|one|conversation))?"
_ACTS = r"(?:inviting|informing|thanking|congratulating|reminding|wishing|telling|apologi[sz]ing)"
_EDITS = (r"(?:(?:change|set|make|keep) (?:it|the (?:subject|message|text|body|tone|style|greeting|email|mail|draft|sign|closing|ending|name|language))\b.*|"
          r"(?:add|mention|include) (?:that|the|my|our|more|some|a) (?!star\b|label\b).*|(?:remove|delete) (?:the|that) (?:\w+ )?(?:paragraph|sentence|line|greeting|closing|part|word|signature|attachments?)\b.*|"
          r"(?:rewrite|rephrase|shorten|improve)\b.*|use an? .+ tone|(?:more|less) (?:formal|friendly|professional|funny|casual|emotional|detailed)|shorter|longer|undo(?: (?:that|it|the change))?|"
          r"read (?:it|the (?:email|mail|draft|message)|my (?:email|draft))(?: again| once more)?)$")
_FILEWORD = r"(?:report|resume|cv|assignment|file|document|pdf|photo|picture|presentation|ppt|notes|project|spreadsheet|certificate|letter|screenshot|image|syllabus)"


def normal(command):
    """One spelling for everything that speech recognition makes of 'email'."""
    c = " " + command.lower().strip(" .,?!") + " "
    c = re.sub(r"\b(?:g[ -]?mail|jee?mail|geemail|g male)\b", "gmail", c)
    c = re.sub(r"\be[ -]?(?:mail|male|mill)(s?)\b", r"email\1", c)
    c = re.sub(r"\b(unread|latest|last|new|my|the|this|send|read|check|an?) (?:mail|male)(s?)\b", r"\1 email\2", c)
    c = re.sub(r"(?<!all )(?<![@.])\bmails?\b", lambda m: "emails" if m.group().endswith("s") else "email", c)
    c = re.sub(r"\bin box\b", "inbox", c)
    c = re.sub(r"\b(?:summarise|summary of|sum up)\b", "summarize", c)
    c = re.sub(r"\brepl(?:ay|ied|ie)\b(?= (?:to|all|saying|that))", "reply", c)
    c = re.sub(r"^\s*(?:(?:(?:hey )?sera|please|can you|could you|will you|would you|i want (?:you )?to|i need (?:you )?to|now|okay|ok)\b[ ,]*)+", "", c)
    c = re.sub(r"\s+(?:please|for me|now)\s*$", "", c)
    return re.sub(r"\s+", " ", c).strip()


class GmailAssistant:
    def __init__(self, speak, listen, said_yes, ask_ai, open_url=None, my_name=lambda: "", client=None,
                 listen_long=None, confidence=lambda: 1.0):
        set_up_logging()
        self.speak, self._listen, self.said_yes = speak, listen, said_yes
        self._listen_long, self.confidence = listen_long or listen, confidence     # more time for long answers; how sure the speech recognition was
        self.open_url, self.my_name = open_url, my_name
        self.client = client or GmailClient(notify=speak)
        self.reader, self.contacts = GmailReader(self.client), Contacts(self.client)
        self.sender, self.manager, self.ai = GmailSender(self.client), GmailManager(self.client), GmailAI(ask_ai)
        self.writer, self.session, self._signature = EmailWriter(self.ai), EmailSession(), ""
        self.results, self.position = [], 0         # emails of the last search, and the one we talk about
        self.email = None
        self.draft = None
        self.rest = ""                              # the part of a long email that was not read yet
        self.saved = []                             # files that were downloaded last
        self._used = 0.0
        self._rules = [(re.compile(p), f) for p, f in self._commands()]

    # ------------------------------------------------------------ is this for Gmail?
    @property
    def active(self):
        return time.monotonic() - self._used < CONTEXT and (self.email is not None or self.draft is not None or bool(self.results))

    def wants(self, command):
        c = normal(command)
        if self.draft is not None and self.session.state is not State.CANCELLED and "whatsapp" not in c:
            if self.session.waiting_for(self.draft) and handle_email_confirmation(command) != "other":
                return True
            if time.monotonic() - self._used < CONTEXT and (re.match(_EDITS, c) or re.match(r"(?:try|send)(?: it)? again$|retry$", c)):
                return True
        if "whatsapp" in c or re.match(r"(?:send (?:a )?message to|message|tell|call|calculate|play|search (?:google|youtube|the web)|google|youtube)\b", c) \
                and not re.match(r"tell (?:me .*\bemails?\b|.+ (?:through|via|by|on|using|over|with|in) (?:an? |my )?(?:gmail|email)$)", c):
            return False
        if self.active and bool(re.match(
            r"(?:next|previous)(?: one| conversation| message)?$|(?:read|open|show|reply|star|unstar|archive|delete|trash|summarize|translate|undo|restore|"
            r"unarchive|respond)(?: (?:it|this|that|the (?:\w+ )?(?:one|message|conversation)|number \w+|full(?: one)?|to (?:it|this|that)|more|again|all|"
            r"professionally))?(?: (?:to|in|into) \w+)?$|(?:continue|read more|go on|keep reading)$|mark (?:it|this|that) (?:as )?\w+|"
            r"(?:remove|add) (?:the )?star|move (?:it|this|that) to .+|report (?:it|this|that)|what does (?:it|this|that) say|who sent (?:it|this|that)|"
            r"(?:send|discard|cancel|save|read) (?:it|this|that|the draft|draft|my draft)$|(?:add|put) .+ (?:in|to|as|on) (?:the )?(?:cc|bcc|c c|b c c|copy)\b|"
            r"attach .+|(?:change|set|make) (?:the |it )?(?:subject|message|text|body|more|shorter|longer|less)\b.*|"
            r"(?:list|show|download|save|open|what are)(?: me)? (?:the |all |its )?(?:attachments?|downloaded files?|files?)\b.*|"
            r"(?:apply|remove|add) (?:the )?label .+|what (?:is|are) (?:the )?(?:deadlines?|dates?|important (?:points|information)).*|"
            r"(?:extract|find) (?:the )?(?:tasks|deadlines|dates).*|(?:suggest|write|generate)(?: me)? (?:a )?(?:\w+ )?(?:reply|response)\b.*|"
            r"mark (?:as )?(?:read|unread|important|starred|spam)$|save (?:it|this|that|the draft)(?: as a draft| in drafts| to drafts)?$|(?:read|list|show|what are)(?: me)? (?:the )?attachment names$|what are (?:the |my )?(?:upcoming )?deadlines$|"
            r"(?:go to|go back to|open|show)(?: my| the)* (?:sent|drafts|starred|spam|trash|important)(?: folder)?$", c)):
            return True
        if re.match(r"(?:what (?:is|are)|explain|how (?:do|does|to|can)|who invented|write (?:a )?(?:code|program|script))\b", c) and not re.search(
                r"\bmy (?:\w+ )?(?:emails?|gmail|inbox)\b|\b(?:this|that|the|latest|last) (?:\w+ )?email\b|\bemail (?:deadlines|address)|'s email", c):
            return False
        if re.search(r"\b(?:emails?|gmail|inbox)\b", c):
            return True
        if re.match(r"find (?:my |the )?pending replies$|(?:go to|show|open) (?:my )?starred$|(?:show|find|list)(?: me)?(?: my| the)? meeting requests$", c):
            return True
        if re.match(r"(?:create|make|rename|delete|apply|remove) (?:a |the |my |new )*(?:\w+ )?label\b|(?:open|go to|show)(?: me)? all mail$", c):
            return True
        if re.match(r"(?:any|do i have(?: any)?|are there(?: any)?|check(?: for)?|check my) (?:new|unread) (?:messages?|ones?)$", c):
            return True
        if re.match(r"(?:reply|respond) (?:to (?!this whatsapp).+? )?(?:saying|that|with|professionally)\b|reply(?: to)? all\b|forward (?:this|that|it)\b", c):
            return True
        if re.match(rf"(?:send|mail) (?:my|the|a) (?:[\w' ]+ )?{_FILEWORD}s? to .+", c) or re.match(
                r"download (?:the |my |all )?(?:latest |last |newest )?(?:[\w ]+ )?(?:assignment|attachment)s?\b", c):
            return True
        return False

    # ------------------------------------------------------------ entry
    def handle(self, command):
        """Returns True when the command was for Gmail."""
        if not self.wants(command):
            self.session.interrupted = True         # a later "yes" no longer belongs to the email
            return False
        c = normal(command)
        self._used = time.monotonic()
        try:
            if not self._pending(command, c) and not self._run(c):
                self._unusual(c)
        except Cancelled:
            self.speak("Okay, cancelled." + (" The draft is still here if you want to continue." if self.draft else ""))
        except GmailError as problem:
            log.info("told the user: %s (%s)", type(problem).__name__, problem.kind)
            self.speak(str(problem))
        except Exception:
            log.exception("command failed")
            self.speak("Something went wrong with Gmail. The details are in sera_gmail.log.")
        self._used = time.monotonic()
        return True

    def _pending(self, command, c):
        """Answers that belong to the email that is waiting."""
        if self.draft is None or self.session.state is State.CANCELLED:
            return False
        action = handle_email_confirmation(command) if self.session.waiting_for(self.draft) else "other"
        if action != "other" or re.match(r"(?:try|send)(?: it)? again$|retry$", c):
            {"cancel": self.discard, "save": self.save_draft}.get(action, self.send_draft)()
            return True
        if re.match(_EDITS, c):
            self.revise(c)
            return True
        self.session.interrupted = True
        return False

    def _run(self, c):
        for pattern, function in self._rules:
            m = pattern.match(c)
            if m and function(**{k: (v or "").strip() for k, v in m.groupdict().items()}) is not False:
                return True
        return False

    def _unusual(self, c):
        """Ask the AI to put the request into a command that the rules know. It cannot do anything by itself."""
        try:
            simple = normal(self.ai.command(c, EXAMPLES))
        except GmailError:
            simple = ""
        if simple and simple != c:
            log.info("reworded an unusual command")
            if self._run(simple):
                return
        self.speak("I did not understand that Gmail request. " + HELP)

    # ------------------------------------------------------------ questions
    def ask(self, question, long=False, then="", silent=False):
        """Ask once, and once more after silence. 'Cancel' ends the command."""
        self.speak(question + then)
        listen = self._listen_long if long else self._listen
        answer = (listen() or "").strip()
        if not answer and silent:
            self.speak("I did not hear you. " + (then or question))
            answer = (listen() or "").strip()
        if re.fullmatch(r"(?:cancel|stop|never ?mind|forget it|leave it|cancel it|no cancel|don'?t)(?: (?:it|that|the email))?", answer.lower().strip(" .!")):
            raise Cancelled()
        return answer

    def approves(self, answer):
        return self.said_yes(answer) or handle_email_confirmation(answer) == "send"

    def confirm(self, question):
        """Asks again once when nothing was heard. Silence or anything unclear counts as no."""
        self.speak(question)
        answer = self._listen()
        if not answer:
            self.speak("I did not hear you. Please say: yes, that's right. Or say: no, cancel.")
            answer = self._listen()
            if not answer:
                raise GmailError("I still heard no answer, so I stopped. Nothing was changed. You can also type the answer in the dashboard.", "input")
        if not self.approves(answer):
            raise Cancelled()

    def need_email(self):
        if self.email is None:
            raise GmailError("Which email do you mean? Say, for example: read my latest email.", "input")
        return self.email

    def show(self, emails, position=0):
        self.results, self.position = emails, position
        self.email = emails[position] if emails else None
        self.rest = ""

    def fresh(self, email):
        """The full message. Lists hold only the headers."""
        if not email.body:
            email = self.reader.get(email.id)
            if self.results and self.position < len(self.results):
                self.results[self.position] = email
            self.email = email
        return email

    # ------------------------------------------------------------ the command table
    def _commands(self):
        E, L = r"(?:emails?|messages?|one|conversation)", r"(?:latest|last|newest|most recent|recent)"
        this = rf"(?: {_THIS})?"
        many = r"(?P<which>(?:all|every|my)\b.*?emails?\b.*?)"
        return [
            (r"(?:gmail help|what can you do (?:in|with) (?:my )?(?:gmail|emails?)|help (?:me )?with (?:my )?(?:gmail|emails?))$", lambda: self.speak(HELP)),
            (r"(?:sign|log) ?in(?:to)?(?: to)?(?: my)? (?:gmail|email)|(?:connect|reconnect)(?: to)?(?: my)? (?:gmail|email)", self.connect),
            # ---- the draft we are working on
            (r"send (?:it|this(?: email)?|that(?: email)?|the (?:email|draft|reply)|my draft|draft)(?: now)?$", self.send_draft),
            (r"(?:discard|delete|cancel) (?:the |my |this )?(?:draft|email draft)$|cancel (?:the |this )?email$", self.discard),
            (r"save (?:it|this|the (?:email|draft)|my draft|draft)(?: as (?:a )?draft)?$", self.save_draft),
            (r"read (?:the |my )?draft$", lambda: self.review()),
            (r"(?:add|put) (?P<who>.+?) (?:in|to|as|on)(?: a)? (?:the )?(?P<field>b ?c ?c|c ?c|copy)(?: of (?:the|this) email)?$", self.add_person),
            (r"(?:add )?(?P<field>b ?c ?c|c ?c) (?P<who>(?!to\b).+)$", self.add_person),
            (r"add (?P<who>.+?)(?: as (?:a |another )?recipient| to (?:the |this )?email)$", lambda who: self.add_person(who, "to")),
            (r"attach (?P<file>.+?)(?: to (?:the |this )?(?:email|draft))?$", self.attach),
            (r"(?:change|set|make) the subject (?:to|as|of the email to)? ?(?P<text>.+)$", self.set_subject),
            (r"(?:change|set) the (?:message|text|body) to (?P<text>.+)$", self.set_body),
            (r"make (?:it|the (?:email|message|draft)) (?P<wish>(?:more|less|shorter|longer|very|sound)\b.*|formal|friendly|professional|polite)$", self.rewrite),
            # ---- smart overviews
            (r"(?:summarize|give me a summary of|daily summary of|what is in|what's in) (?:my |the |today's )*(?:inbox|gmail|emails|daily emails?|unread emails|emails? (?:for )?today)(?: (?:today|for today))?$"
             r"|(?:give me |read )?(?:my |the |a )?(?:daily |today's )?(?:email|gmail|inbox) (?:summary|digest|briefing|activity)$", self.digest),
            (r"(?:show|find|read|list|identify|any|do i have(?: any)?|what are)(?: me)?(?: my| the| all)* (?:urgent|priority) emails?$|urgent emails?$", self.urgent),
            (r"(?:categorize|sort|group|classify) (?:my |the |all )*(?:emails|inbox|gmail|unread emails)$", self.categorize),
            (r"(?:show|find|list|identify|which|what)(?: me)?(?: are| my| the| all)* (?:unanswered|pending)(?: emails?)?(?: repl(?:y|ies))?(?: emails?)?$|"
             r"which emails (?:need|require|are waiting for) (?:a |my )?reply$|(?:who is|emails?) waiting for my reply$|emails? i (?:have not|haven't|did not|didn't) (?:answered|answer|reply to|replied to)$", self.unanswered),
            (r"(?:who|which emails?) (?:has not|have not|hasn't|haven't|did not|didn't) (?:replied|answered|reply|answer)(?: to (?:me|my emails?))?$", self.waiting),
            (r"(?:find|show|list|extract|get|what (?:tasks|work) (?:are|is|do i have) in)(?: me)?(?: the| my| all)* ?(?:tasks|to ?dos?|action items)?(?: from| in)?(?: my| the)? (?:emails|inbox)(?: tasks)?$", self.tasks_inbox),
            (r"(?:show|find|list|detect|what are|any)(?: me)?(?: my| the| upcoming| all| email)* deadlines?(?: in| from)?(?: my| the)?(?: emails| inbox| gmail)?$", self.deadlines),
            (r"(?:show|find|list|any)(?: me)?(?: my| the| all)* (?:meeting requests?|meeting emails?|meetings)(?: in| from)?(?: my| the)?(?: emails| inbox| gmail)?$", self.meetings),
            # ---- checking
            (r"(?:check|any|open and read|look at|see|do i have(?: any)?|are there(?: any)?|what are)(?: for| my| the| new| unread| any)* (?:gmail|emails?|inbox|messages?|ones?)(?: today)?$|"
             r"how many (?:unread |new )?emails?(?: do i have| are there)?$|(?:unread|new) emails?$", self.check),
            (r"(?:read|tell me|show(?: me)?|list|summarize)(?: all| my| the| of)* (?:unread|new) emails(?: summaries| summary)?$", self.read_unread),
            # ---- navigation in Chrome
            (r"(?:refresh|reload|update) (?:my )?(?:gmail|inbox|emails)$", self.refresh),
            (r"(?:open|launch|start) (?:my )?(?:gmail|email|emails)$", lambda: self.go("inbox")),
            (r"(?:open|go to|show(?: me)?|navigate to|return to|back to|go back to)(?: my| the)* (?P<place>inbox|sent|drafts?|starred|spam|junk|trash|bin|important|all (?:mail|emails?))"
             r"(?: (?:emails?|folder|gmail|box|items))?(?: in gmail)?$", self.go),
            (r"(?:open|show) " + _THIS + r" (?:in|on) (?:chrome|the browser|gmail|the screen|screen)$", self.open_in_browser),
            # ---- labels (before searching, because label names may contain anything)
            (r"(?:create|make|add) (?:a |an )?(?:new )?label (?:called |named |for )?(?P<name>.+?)(?: in gmail)?$", self.create_label),
            (r"rename (?:the |my )?(?:label )?(?P<name>.+?) (?:label )?to (?P<new>.+?)$", self.rename_label),
            (r"delete (?:the |my )?(?:label (?P<name>.+?)|(?P<name2>.+?) label)(?: in gmail)?$", self.delete_label),
            (r"(?:show|list|read|what are)(?: me)?(?: all)?(?: my| the)? (?:gmail |email )?labels$", self.list_labels),
            (r"(?:apply|add|put) (?:the )?(?:label (?P<name>.+?)|(?P<name2>.+?) label) (?:to|on) (?P<which>.+)$", lambda which, name, name2: self.label(name or name2, which, True)),
            (r"(?:apply|add) (?:the )?label (?P<name>.+)$", lambda name: self.label(name, "this", True)),
            (r"remove (?:the )?(?:label (?P<name>.+?)|(?P<name2>.+?) label)(?: from (?P<which>.+))?$", lambda name, name2, which: self.label(name or name2, which or "this", False)),
            # ---- many emails at once
            (rf"(?P<verb>archive|delete|trash|star|unstar|restore) {many}$", self.bulk),
            (rf"mark {many} (?:as )?(?P<verb>read|unread|spam|important|not important)$", self.bulk),
            (rf"move {many} to (?:the )?(?P<verb>trash|bin|spam|archive|inbox)$", self.bulk),
            (rf"move {many} to (?:the )?(?:label )?(?P<name>.+?)(?: label| folder)?$", lambda which, name: self.label(name, which, True, move=True)),
            # ---- one email
            (rf"(?:permanently delete|delete){this} (?:permanently|for ?ever)$|permanently delete{this}$", self.delete_for_ever),
            (rf"(?:mark|set){this} (?:as )?(?P<verb>read|unread|spam|not spam|important|not important|starred|unstarred)$", self.one),
            (rf"(?P<verb>star|unstar|archive|delete|trash|restore|unarchive)(?: (?P<which>(?:{_THIS}|the (?:{L} )?email.*|my {L} email.*)))?$", self.one),
            (rf"(?:add|put) (?:a |the )?star (?:to|on){this}$", lambda: self.one("star")),
            (rf"remove (?:the )?star(?: from{this})?$", lambda: self.one("unstar")),
            (rf"(?:report|move){this} (?:as |to )(?:the )?(?P<verb>spam|trash|bin|inbox|archive)(?: folder)?$|report{this}$", self.one),
            (rf"(?:restore|recover|take|move){this} (?:back )?(?:from|out of) (?:the )?(?:trash|bin)(?: to (?:the )?inbox)?$", lambda: self.one("restore")),
            (rf"move{this} to (?:the )?(?:label )?(?P<name>.+?)(?: label| folder)?$", lambda name: self.label(name, "this", True, move=True)),
            (r"undo(?: (?:that|it|this|the last (?:change|action)))?(?: in gmail)?$", self.undo),
            # ---- reply and forward
            (rf"(?:reply|respond)(?: to)? (?:all|everyone|everybody)(?: (?:on|to|in){this})?(?:,? (?:(?:saying|that|with|and say)(?: that)? (?P<text>.+)|(?P<tone>professionally|politely|formally)))?$", self.reply_all),
            (rf"(?:suggest|write|generate|draft|prepare)(?: me)? (?:a |an )?(?:(?P<tone>\w+) )?(?:reply|response|answer)(?: to (?P<which>.+))?$", self.suggest),
            (r"(?:reply|respond)(?: (?P<tone>professionally|politely|formally))?(?: to (?P<which>.+?))?(?: (?P<tone2>professionally|politely|formally))?(?:,? (?:saying|that|with|and say|telling \w+)(?: that)? (?P<text>.+))?$", self.reply),
            (rf"forward (?P<which>{_THIS}|.*?emails?(?: (?:from|about) .+?)?) to (?P<who>.+?)(?:,? (?:saying|with the message|and say)(?: that)? (?P<note>.+))?$", self.forward),
            (rf"forward (?P<which>{_THIS})$", lambda which: self.forward(which, "")),
            # ---- contacts
            (r"(?:save|remember|add) (?P<name>.+?)(?:'s)? email(?: address)? (?:as|is) (?P<address>.+)$|(?P<name2>.+?)(?:'s)? email (?:address )?is (?P<address2>\S+(?:@| at ).+)$", self.save_contact),
            (r"(?:what is|what's|find|tell me|search(?: for)?) (?P<name>.+?)(?:'s)? email address$|(?:find|search(?: for)?) (?:the )?(?:gmail |email )?contact (?P<name2>.+)$", self.find_contact),
            # ---- attachments
            (r"(?:list|show|what are|read|tell me)(?: me)?(?: the)?(?: names? of)?(?: the)? (?:attachments?|attached files?)(?: names?)?(?: (?:of|in|from|on) (?P<which>.+))?$|"
             r"(?:does|has) (?:this|the) email (?:have|got) (?:any )?attachments?$", self.list_attachments),
            (r"(?:download|save|get) (?P<what>.+?)(?: (?:to|in|into) (?:my |the )?(?P<folder>(?:downloads?|documents?|desktop|pictures?)|[\w ]+ folder)(?: folder)?)?$", self.download),
            (r"open (?:the |my )?(?:downloaded (?:files?|attachments?)|attachments?)$", self.open_downloaded),
            # ---- sending
            (r"(?:send|write|compose|draft|create|prepare|make|start|type|shoot)(?: me)?(?: a| an| the| another| new)*(?: (?P<tone>professional|formal|polite|friendly|funny|emotional|short|casual|official|quick))?(?: new)? (?:email|gmail)(?: message)?\b(?P<rest>.*)$", self.compose),
            (r"(?:send|write|compose|draft|create|prepare)(?: me)? (?:an?|the|my) (?:(?P<tone>professional|formal|friendly|funny|emotional|casual) )?(?P<kind>(?:[\w']+ ){1,3}?)(?:email|gmail)(?P<rest> .*|)$",
             lambda kind, rest, tone: self.compose(rest, tone, kind=kind.strip())),
            (r"(?:send|write|prepare) (?:an? |the |my )?(?:(?P<tone>professional|formal|friendly|funny|emotional|casual) )?(?P<kind>(?:[\w']+ ){0,3}(?:invitation|invite|request|reminder|greetings?|wishes|apology|congratulations|thanks|thank you(?: note)?|letter|application))(?P<rest> to .+?) (?:through|via|by|on|using|over|in) (?:my )?(?:gmail|email)$",
             lambda kind, rest, tone: self.compose(rest, tone, kind=kind)),
            (r"(?P<act>invite|thank|congratulate|remind|inform|ask|wish|tell|apologi[sz]e to) (?P<who>.+?) (?P<topic>(?:to|for|about|on|that|of|a|happy)\b.+?) (?:through|via|by|on|using|over|with|in) (?:an? |my )?(?:gmail|email)$", self.act),
            (rf"(?:send|email) (?P<file>(?:my|the|a) (?:[\w' ]+ )?{_FILEWORD}s?) to (?P<rest>.+?)(?: (?:by|via|through|on|in) (?:email|gmail))?$",
             lambda file, rest: self.compose(" to " + rest, "", file)),
            (r"email (?P<rest>(?!from\b|about\b|with\b).+)$", lambda rest: self.compose(" to " + rest, "")),
            # ---- reading
            (r"(?:go to (?:the )?)?(?P<way>next|previous|last one)(?: (?:email|message|one|conversation))?$|(?:read|open|show)(?: me)? the (?P<way2>next|previous) (?:email|message|one|conversation)$", self.step),
            (r"(?:continue|read more|go on|keep reading|continue reading)(?: (?:the|this) email)?$", self.more),
            (r"(?:read|open|show)(?: me)? (?:the )?(?:(?P<nth>" + "|".join(_ORDER) + r")(?: " + E + r")?|(?:email |message )?number (?P<number>\w+))$", self.pick),
            (rf"(?:summarize|what is)(?P<which> (?:{_THIS}|the (?:{L} )?email.*|my {L} email.*|the email.*))?(?: about)?$", self.summarize),
            (rf"translate(?P<which>{this}|(?: the| my)? {L} email.*?) (?:to|into|in) (?P<language>[a-z]+)$", self.translate),
            (rf"(?:what (?:is|are)|find|tell me|extract|identify|show)(?: me)? (?:the )?(?:important (?:information|points|things|details)|deadlines?|dates?|meeting (?:date|time)s?|key points|main points)(?: (?:in|of|from){this})?$", self.key_points),
            (rf"(?:find|extract|list|what are)(?: me)? (?:the )?(?:tasks|to ?dos|action items)(?: (?:in|of|from){this})?$", lambda: self.speak(self.ai.tasks([self.fresh(self.need_email())]))),
            (rf"who (?:sent|wrote|is){this}(?: from)?$|when (?:was|did){this}(?: (?:sent|received|arrive|come))?$|(?:read|tell me) the (?:sender|subject|date|recipients?|details)(?: (?:of|and).*)?$", self.details),
            (rf"(?:read|tell me)(?: me)? (?:the )?(?:full|complete|entire|whole) (?:email|body|message|text|one|content)(?: (?:body|text))?(?: (?:of|from|about) (?P<which>.+))?$|read (?:the )?(?:body|it all|all of it)$", self.read_full),
            (rf"(?:read|open|show(?: me)?|what does|what did|tell me what|check)(?P<which>{this}|(?: the| my| me| a| an)*(?: {L})?(?: first| oldest)?(?: unread| new| important| starred)? (?:email|message)\b.*?)(?: says?| say| about)?$", self.read),
            # ---- searching
            (r"(?:find|search|show|list|get|look for|look up|look)(?: me)?(?: for| in| through)?(?P<what>.*\b(?:emails?|gmail|inbox)\b.*)$", self.search),
            (r"(?:any|do i have(?: any)?|are there(?: any)?|is there(?: any)?|did i get(?: any)?|have i got(?: any)?|check(?: for)?)(?P<what> (?:an? |new |my )*emails? (?:from|about|with|containing|regarding|today|yesterday)\b.*)$", self.search),
            (r"(?P<what>(?:unread|starred|important)? ?emails? (?:from|about|with|containing|received|to|that) .+)$", self.search),
            (r"(?:read|show|list)(?: me)?(?P<what> (?:my |the |all )*(?:\w+ )?emails\b.*)$", self.search),
        ]

    # ------------------------------------------------------------ account and browser
    def connect(self):
        self.client.auth.forget()
        self.speak(f"Gmail is connected as {say_address(self.client.me())}.")

    def go(self, place="inbox"):
        place = place or "inbox"
        if self.open_url is None:
            raise GmailError("I cannot open a browser here.", "setup")
        account = ""
        try:
            account = f"?authuser={self.client.me()}"       # the right account when you use several
        except GmailError as problem:
            log.info("opening Gmail without the API (%s)", problem.kind)
        self.open_url(f"https://mail.google.com/mail/{account}{_PLACES.get(place, '#inbox')}", "Gmail " + place)

    def open_in_browser(self):
        e = self.need_email()
        self.open_url(f"https://mail.google.com/mail/?authuser={self.client.me()}#all/{e.thread_id}", "the email from " + e.who)

    def refresh(self):
        self.client.labels(refresh=True)
        self.check()

    # ------------------------------------------------------------ reading
    def check(self):
        unread = self.reader.unread_count()
        if not unread:
            latest = self.reader.find("in:inbox", 5, full=False)
            self.show(latest)
            self.speak("You have no unread emails." + (f" The latest is {latest[0].line()}." if latest else ""))
            return
        emails = self.reader.find("in:inbox is:unread", 5, full=False)
        self.show(emails)
        self.speak(f"You have {plural(unread, 'unread email')}. " + " ".join(f"{i}. {e.line()}." for i, e in enumerate(emails[:3], 1))
                   + (" Say read the first one, or summarize my inbox." if len(emails) > 1 else " Say read it."))

    def read_unread(self):
        emails = self.reader.find("in:inbox is:unread", 10)
        if not emails:
            self.speak("You have no unread emails.")
            return
        self.show(emails)
        self.speak(f"Here are {plural(len(emails), 'unread email')}. " + " ".join(
            f"{i}. {e.line()}. {for_speech(e.snippet)[:110]}." for i, e in enumerate(emails, 1)))

    def target(self, which):
        """Find the email that the words describe. Asks when several senders fit."""
        which = (which or "").strip()
        if not which or re.fullmatch(_THIS, which):
            return self.fresh(self.need_email())
        if re.search(r"\b(?:first|oldest) (?:unread|new)\b", which) or re.search(r"\bunread\b", which) and not re.search(r"\bfrom|about|with\b", which):
            found = self.reader.find("in:inbox is:unread", 25 if "first" in which or "oldest" in which else 1, full=False)
            if not found:
                raise GmailError("You have no unread emails.", "missing")
            # "latest unread" is the newest, "first unread" the one that waits longest
            pick = found[-1] if "oldest" in which else found[0]
            self.show([pick])
            return self.fresh(pick)
        query, _ = to_query(re.sub(r"\b(?:latest|last|newest|most recent|recent)\b(?! (?:week|month|\d))", " ", which))
        found = self.reader.find(query or "in:inbox", 8, full=False)
        if not found and "from:" in query:
            found = self.sounds_like(query)
        if not found:
            raise GmailError(f"I found no email {self.describe(which)}.", "missing")
        self.show(found)
        return self.fresh(found[0])

    def sounds_like(self, query):
        """No email from 'rahool'? Look for a contact whose name sounds the same."""
        name = re.search(r'from:("[^"]+"|\S+)', query)
        people = self.contacts.search(name.group(1).strip('"')) if name else []
        for p in people[:1]:
            found = self.reader.find(query.replace(name.group(), f"from:{p.address}"), 8, full=False)
            if found:
                self.speak(f"I think you mean {p.name}.")
                return found
        return []

    @staticmethod
    def describe(which):
        m = re.search(r"\b(?:from|about|with|regarding|containing|to)\b.*", which)
        return m.group() if m else "like that"

    def read(self, which=""):
        which = re.sub(r"\bagain\b", "", which).strip()
        if re.search(r"\bemails\b", which):
            return False                    # several: that is a search
        self.say_email(self.target(re.sub(r"\b(?:says?|about)$", "", which).strip()))

    def say_email(self, email, full=False):
        said, self.rest = speak_email(email, full)
        mine = email.labels & {"SENT", "DRAFT"}
        self.speak(said + (" There is more. Say continue, or summarize it." if self.rest else ""))
        if email.unread and not mine:
            self.manager.change([email.id], remove=("UNREAD",), remember=False)
            email.labels.discard("UNREAD")

    def read_full(self, which=""):
        self.say_email(self.target(("from " + which) if which and not re.match(r"the|my|this|that", which) else which), full=True)

    def more(self):
        if not self.rest:
            self.speak("That was the whole email.")
            return
        text, self.rest = self.rest[:900], self.rest[900:]
        cut = text.rfind(". ")
        if self.rest and cut > 300:
            text, self.rest = text[:cut + 1], text[cut + 1:] + self.rest
        self.speak(text + (" Say continue for more." if self.rest else ""))

    def step(self, way="", way2=""):
        if not self.results:
            raise GmailError("There is no list of emails. Say: check my email.", "input")
        position = self.position + (1 if (way or way2) == "next" else -1)
        if not 0 <= position < len(self.results):
            self.speak("That was the last one in the list." if position > 0 else "This is the first one in the list.")
            return
        self.position, self.email = position, self.results[position]
        self.say_email(self.fresh(self.email))

    def pick(self, nth="", number=""):
        words = dict(zip("one two three four five six seven eight nine ten".split(), range(10)))
        index = _ORDER.get(nth, words.get(number, int(number) - 1 if number.isdigit() else -1))
        if not 0 <= index < len(self.results):
            raise GmailError(f"The last list has {plural(len(self.results), 'email')}." if self.results else "There is no list of emails. Say: check my email.", "input")
        self.position, self.email = index, self.results[index]
        self.say_email(self.fresh(self.email))

    def details(self):
        e = self.need_email()
        to = ", ".join(n or a for n, a in e.to[:4]) or "nobody that I can see"
        self.speak(f"From {e.who}, {say_address(e.sender)}, to {to}, {say_date(e.date)}. Subject: {e.subject}.")

    def summarize(self, which=""):
        if re.search(r"\bemails\b", which):
            return False
        email = self.target(which)
        self.speak(f"Email from {email.who}. {self.ai.summarize(email)}")

    def translate(self, which="", language=""):
        self.speak(self.ai.translate(self.target(which), language.capitalize()))

    def key_points(self):
        self.speak(self.ai.key_points(self.fresh(self.need_email())))

    # ------------------------------------------------------------ searching
    def search(self, what=""):
        query, left = to_query(what)
        if len(left) > 3:
            # A long request: let the AI try, but use its query only if it passes the check.
            try:
                better = str(self.ai.json("Turn the request into one Gmail search query with Gmail operators such as from: to: subject: newer_than:7d "
                                          "has:attachment filename:pdf is:unread. Format: {\"query\": \"...\"}. Request: " + quoted(what)).get("query", ""))
                query = better if valid_query(better) else query
            except (GmailError, AttributeError):
                pass
        if not query:
            return self.check()
        ids = self.client.find_ids(query, 100, spam_trash=bool(re.search(r"in:(?:spam|trash)", query)))
        if not ids:
            found = self.sounds_like(query) if "from:" in query else []
            if not found and re.fullmatch(r"from:\w+", query):
                found = self.reader.find(query[5:], 8, full=False)       # "from my college": the word may be in the text instead
            if not found:
                self.speak(f"I found no emails {self.describe(what)}.")
                self.show([])
                return True
            self.show(found)
            count = len(found)
        else:
            self.show([self.reader_light(i) for i in ids[:8]])
            count = len(ids)
        more = "at least 100 emails" if count >= 100 else plural(count, "email")
        self.speak(f"I found {more}. " + " ".join(f"{i}. {e.line()}." for i, e in enumerate(self.results[:4], 1))
                   + (" Say read the first one, or next." if count > 1 else " Say read it."))

    def reader_light(self, message_id):
        from .gmail_read import parse
        return parse(self.client.message(message_id, full=False))

    # ------------------------------------------------------------ overviews
    def recent(self, query="in:inbox newer_than:2d", limit=20):
        return self.reader.find(query, limit)

    def digest(self):
        emails = self.recent("in:inbox newer_than:3d") or self.recent()
        self.show(emails)
        self.speak(self.ai.digest(emails))

    def urgent(self):
        emails = self.recent("in:inbox newer_than:7d -category:promotions -category:social", 25)
        found = [e for e in emails if is_urgent(e)]
        if not found and emails:
            found = self.ai.sort(emails)["urgent"]
        self.show(found)
        self.speak(f"{plural(len(found), 'email')} may be urgent. " + " ".join(f"{i}. {e.line()}." for i, e in enumerate(found[:5], 1)) if found else
                   "None of your emails from the last seven days looks urgent.")

    def categorize(self):
        emails = self.recent("in:inbox newer_than:7d", 25)
        if not emails:
            self.speak("There are no emails from the last seven days.")
            return
        groups = {k: v for k, v in self.ai.sort(emails).items() if v}
        self.show([e for group in groups.values() for e in group])
        self.speak(f"I sorted {plural(len(emails), 'email')}. " + " ".join(
            f"{name.capitalize()}: {len(group)}, such as {group[0].subject} from {group[0].who}." for name, group in groups.items()) + " I did not move anything.")

    def threads(self, query, limit=15):
        """The last message of each conversation."""
        from .gmail_read import parse
        seen, out = set(), []
        for message_id in self.client.find_ids(query, limit * 2):
            thread_id = self.client.message(message_id, full=False).get("threadId")
            if thread_id in seen or len(seen) >= limit:
                continue
            seen.add(thread_id)
            messages = [m for m in self.client.thread(thread_id) if "DRAFT" not in m.get("labelIds", [])]
            if messages:
                out.append(parse(messages[-1]))
        return out

    def unanswered(self):
        me = self.client.me()
        found = [e for e in self.threads("in:inbox newer_than:14d -category:promotions -category:social -category:updates -category:forums")
                 if e.sender != me and not e.bulk and not re.search(r"no-?reply|do-?not-?reply|notification|mailer-daemon", e.sender)]
        self.show(found)
        self.speak(f"{plural(len(found), 'conversation')} may wait for your reply. " + " ".join(f"{i}. {e.line()}." for i, e in enumerate(found[:5], 1)) if found else
                   "I found no unanswered emails from the last two weeks.")

    def waiting(self):
        me = self.client.me()
        found = [e for e in self.threads("in:sent newer_than:21d older_than:2d") if e.sender == me and e.to and e.to[0][1] != me]
        self.show(found)
        self.speak("No answer yet from " + "; ".join(f"{e.to[0][0] or e.to[0][1]} about {e.subject}, {say_date(e.date)}" for e in found[:5]) + "." if found else
                   "Everyone has answered your emails from the last three weeks.")

    def tasks_inbox(self):
        self.speak(self.ai.tasks([e for e in self.recent("in:inbox newer_than:7d -category:promotions -category:social", 15)]))

    def deadlines(self):
        from .gmail_ai import DEADLINE
        emails = [e for e in self.recent("in:inbox newer_than:21d -category:promotions -category:social", 25) if DEADLINE.search(f"{e.subject}\n{e.body}")]
        if not emails:
            self.speak("I found no deadlines in your recent emails.")
            return
        self.show(emails)
        try:
            text = "\n\n---\n\n".join(self.ai.show(e, 1500) for e in emails[:10])
            self.speak(self.ai.ask("List the upcoming deadlines as short spoken sentences, the earliest first, with the sender. Leave out dates that have passed. "
                                   f"Today is {time.strftime('%A, %d %B %Y')}.", text, 16000))
        except GmailError:
            self.speak("These emails mention dates. " + " ".join(
                f"{e.who}: {for_speech(DEADLINE.search(e.subject + chr(10) + e.body).group())[:160]}." for e in emails[:4]))

    def meetings(self):
        found = self.reader.find("newer_than:21d (filename:ics OR subject:meeting OR subject:invitation OR subject:interview) in:inbox", 8)
        self.show(found)
        self.speak(f"I found {plural(len(found), 'meeting email')}. " + " ".join(f"{i}. {e.line()}." for i, e in enumerate(found[:5], 1)) if found else
                   "I found no meeting requests in your recent emails.")

    # ------------------------------------------------------------ people
    def person(self, spoken):
        """Find one person, or ask. Never guesses between two."""
        for _ in range(3):
            address = spoken_address(spoken)
            if address:
                if "@" not in spoken:       # a dictated address is easy to mishear
                    self.confirm(f"The address is {say_address(address)}. Is that right?")
                return Person(address, address)
            if not plain(spoken):
                spoken = self.ask("Who should get the email? Say a name or an address.")
                continue
            found = self.contacts.search(spoken)
            if len(found) == 1:
                p = found[0]
                if not p.sure:
                    self.confirm(f"Do you mean {p.name + ', ' if p.name != p.address else ''}{say_address(p.address)}?")
                return Person(p.name, p.address)
            if found:
                found = found[:5]
                answer = self.ask(f"I found {len(found)} people for {plain(spoken)}. " + " ".join(
                    f"{i}. {p.name if p.name != p.address else 'no name'}, {say_address(p.address)}." for i, p in enumerate(found, 1)) + " Which number?").lower()
                m = re.search(r"\b(\d|one|two|three|four|five|first|second|third|fourth|fifth)\b", answer)
                if m:
                    words = {w: i for i, w in enumerate("one two three four five".split())}
                    index = int(m.group()) - 1 if m.group().isdigit() else words.get(m.group(), _ORDER.get(m.group(), 9))
                    if 0 <= index < len(found):
                        return Person(found[index].name, found[index].address)
                spoken = answer
                continue
            spoken = self.ask(f"I do not know an email address for {plain(spoken)}. Please say the address, for example: name at gmail dot com.")
        raise GmailError("I could not find out who should get the email, so I stopped.", "input")

    def people(self, spoken):
        spoken = re.sub(r"\s+", " ", spoken).strip(" ,.")
        if re.search(r"\b(?:group|team|everyone in)\b", spoken):
            members = self.contacts.group(spoken)
            if members:
                self.confirm(f"That group has {plural(len(members), 'member')}: {', '.join(p.name or p.address for p in members[:8])}. Use all of them?")
                return members
        if len(re.split(r",| and ", spoken)) > 1 and len(self.contacts.search(spoken)) == 1 and " and " not in spoken:
            return [self.person(spoken)]
        out = []
        for part in re.split(r",\s*(?:and )?| and (?:also )?(?:to )?", spoken):
            if part.strip():
                p = self.person(part.strip())
                if p.address not in [x.address for x in out]:
                    out.append(p)
        return out or [self.person("")]

    def save_contact(self, name="", address="", name2="", address2=""):
        spoken = address or address2
        found = spoken_address(spoken)
        if not found:
            raise GmailError("I did not understand the address. Say it like this: save Rahul's email as rahul at gmail dot com.", "input")
        self.confirm(f"Save {say_address(found)} for {plain(name or name2)}?")
        self.contacts.save_alias(name or name2, found)
        self.speak("Saved.")

    def find_contact(self, name="", name2=""):
        found = self.contacts.search(name or name2)
        if not found:
            self.speak(f"I found no contact called {plain(name or name2)}.")
            return
        self.speak(" ".join(f"{p.name}: {say_address(p.address)}." for p in found[:4]))

    # ------------------------------------------------------------ writing
    def need_draft(self):
        if self.draft is None:
            raise GmailError("There is no email waiting to be sent. Say, for example: send an email to Rahul about the meeting.", "input")
        return self.draft

    def signature(self):
        """Your name for the end of an email. Asked once when it is not known."""
        if not self._signature:
            self._signature = (self.my_name() or "").strip()
        if not self._signature:
            answer = plain_answer(self.ask("What name should I put at the end of the email?"))
            answer = re.sub(r"^(?:my name is|it is|it's|i am|i'm|use|put)\s+", "", answer)
            if 0 < len(answer.split()) <= 4:
                self._signature = answer.title()
        return self._signature

    def extract_email_details(self, rest):
        """Split 'to rahul about the meeting with the subject ...' into its parts. No AI, so nothing is invented."""
        rest = " " + re.sub(r"\s*\b(?:through|via|by|using|on) (?:my )?(?:gmail|email)\s*$", "", rest.strip()) + " "
        d = {"to": "", "subject": "", "topic": "", "text": "", "files": [], "exact": False}
        # "... subject: X. message: Y", with or without the punctuation
        m = re.search(r"[.,;]?\s*\b(?:and )?(?:the )?(?:message|body|content)(?:\s*[:=]| is)\s*(?P<t>.+)$", rest) or (
            re.search(r"[.,;]?\s*\b(?:and )?(?:the )?(?:message|body|content)\s+(?P<t>.+)$", rest) if re.search(r"\bsubject\b.* (?:message|body|content) ", rest) else None)
        if m and not re.search(r"\b(?:with|in) (?:the |a )?$", rest[:m.start()] + " "):
            d["text"], rest = m.group("t").strip(" ."), rest[:m.start()] + " "
        m = re.search(r"[.,;]?\s*\bsubject(?: line)?\s*[:=]\s*(?P<s>.+?)[.,;]?\s*$", rest)
        if m:
            d["subject"], rest = m.group("s").strip(" ."), rest[:m.start()] + " "
        m = re.search(r" (?:saying|that says|and say|telling \w+|with the message|with the text)(?P<x> exactly| word for word)?(?: that)? (?P<t>.+)$", rest)
        if m and not d["text"]:
            d["text"], d["exact"], rest = m.group("t").strip(), bool(m.group("x")), rest[:m.start()] + " "
        m = re.search(r"[,.]? (?:and )?(?:word for word|in (?:exactly )?(?:these|my) (?:exact )?words|exactly like this)$", " " + d["text"])
        if m:
            d["text"], d["exact"] = (" " + d["text"])[:m.start()].strip(), True
        if not d["subject"]:
            m = re.search(r"[.,;]? (?:and )?(?:with )?(?:the |a )?subject(?: line)?(?: is| as| of)? (?P<s>.+?)(?= (?:to|and attach|about) | $)", rest)
            if m:
                d["subject"], rest = m.group("s").strip(" ."), rest[:m.start()] + rest[m.end():] + " "
        m = re.search(r" (?:and )?(?:with|attach|attaching) (?:my |the )?(?P<f>(?!subject).+?)(?: attached| as (?:an )?attachment)?(?= (?:to|about) | $)", rest)
        if m and (re.search(r"attach", m.group()) or re.search(_FILEWORD, m.group("f"))):
            d["files"].append(m.group("f"))
            rest = rest[:m.start()] + " " + rest[m.end():]
        m = re.search(rf" (?P<p>(?:about|regarding|requesting|asking|for|{_ACTS}|to (?:ask|request|inform|invite|thank|tell|remind|congratulate|wish|apologi[sz]e))\b.+)$", rest)
        if m:
            d["topic"], rest = m.group("p").strip(), rest[:m.start()] + " "
        m = re.search(r" to (?P<w>.+)$", rest)
        if m:
            d["to"] = m.group("w").strip(" .,")
        elif d["topic"]:                    # "send an email inviting rahul to my wedding"
            m = re.match(rf"(?:{_ACTS}|to (?:invite|thank|inform|remind|congratulate|wish|tell|ask)) (?P<w>[\w@.+-]+(?: [a-z]+)?) (?:to|for|about|on|that|of)\b", d["topic"])
            if m and not re.match(r"(?:someone|somebody|him|her|them|you|everyone|people|my|the|an?)\b", m.group("w")):
                d["to"] = m.group("w")
        return d

    def compose(self, rest="", tone="", file="", kind=""):
        raw = rest
        d = self.extract_email_details(rest)
        if kind:                            # "send a wedding invitation to rahul"
            d["topic"] = (kind + " " + d["topic"]).strip()
        if self.confidence() < LOW_CONFIDENCE:
            self.confirm(f"I am not sure that I heard you well. Did you say: an email{raw}?")
        if self.draft is not None and self.session.state is State.ERROR:
            self.confirm("There is still an email that could not be sent. Should I forget it and start a new one?")
        self.session, self.draft = EmailSession(), None
        s = self.session
        draft = Draft(written=True)
        s.to(State.COLLECTING_RECIPIENT)
        draft.to = self.people(d["to"] or self.ask("Who should get the email? Say a name or an address."))
        self.draft = draft
        for f in ([file] if file else []) + d["files"]:
            self.attach(f, quiet=True)
        tone, length = identify_email_tone(tone) if tone else ("", "")
        # A tone inside the request: "... in a friendly tone"
        m = re.search(r",? (?:and )?(?:in|with|using|make it|keep it)(?: an?)? (?P<t>(?:very |short |and |more )*(?:" + "|".join(TONES) + r"|short|polite|warm|humorous)(?: and \w+)?)(?: (?:tone|way|style|manner))?$", d["topic"] or d["text"])
        if m and not d["exact"]:
            said, more = identify_email_tone(m.group("t"))
            tone, length = said or tone, more or length
            for key in ("topic", "text"):
                if d[key].endswith(m.group()):
                    d[key] = d[key][:-len(m.group())].strip()
        topic, subject = d["text"] or d["topic"], d["subject"]
        if d["text"] and d["topic"]:
            topic = f"{d['topic']}: {d['text']}"
        if not topic and subject:
            topic = "about " + subject
        s.to(State.COLLECTING_CONTENT)
        if not topic:
            topic = self.ask("What should the email be about? Tell me in your own words.", long=True)
            if not topic:
                raise GmailError("I did not hear what the email is about. Please say it again, for example: send an email to Rahul about the meeting.", "input")
            m = re.match(r"(?:exactly|word for word)[ :,]+(.+)$", topic, re.I)
            if m:
                d["exact"], topic = True, m.group(1)
        if re.fullmatch(rf"(?:{_ACTS}|to (?:invite|inform|remind|tell|ask|thank|congratulate)) (?:him|her|them|someone)", topic):
            more = self.ask(f"{self.capital(topic)}, about what? For example: a wedding function.", long=True)
            if more:                        # "inviting him" is only half of the request
                topic += " " + (more if re.match(r"(?:to|for|about|on|that|of)\b", more.lower()) else ("to " if "invit" in topic else "about ") + more)
        if d["exact"]:                      # your own words, only with capitals and a full stop
            draft.body = polish(topic)
            draft.subject = self.capital(subject) or self.writer.generate_email_subject(draft.body, topic)
            return self.review()
        if subject and plain(subject) == plain(topic):
            subject = ""                    # the same words twice are a topic, not a finished subject

        # ---- understand, and correct misheard words only after asking
        intent = self.writer.understand_email_intent(topic)
        if intent["question"]:
            answer = self.ask(f"Did you mean: {intent['question']}?")
            if self.approves(answer):
                intent["topic"] = intent["question"]
            elif len(plain_answer(answer).split()) > 1 and handle_email_confirmation(answer) == "other":
                intent["topic"] = re.sub(r"^(?:no|i mean|i meant|i said|it is|it's)[ ,]+", "", plain_answer(answer))
        s.topic, s.kind, s.missing = intent["topic"], intent["kind"], intent["missing"]

        # ---- tone
        if not tone:
            tone, more = self.choose_tone()
            length = length or more
        s.tone = tone

        # ---- write
        name = self.signature()
        s.to(State.GENERATING_EMAIL)
        self.speak("One moment, I am writing it.")
        first = draft.to[0]
        greeting = first.name if len(draft.to) == 1 and first.name != first.address else ""
        try:
            made, body = self.writer.generate_email_body(s.topic, tone, length, greeting, name, s.kind, s.missing)
        except GmailError as problem:
            if problem.kind != "ai":
                raise
            answer = self.ask(f"{self.writer.problem} I cannot write the email myself right now. Please say the message word by word, and I add the greeting and your name.", long=True)
            if not answer:
                raise GmailError("I did not hear the message. Please try again.", "input")
            made = self.writer.generate_email_subject("", s.topic)
            body = f"{'Dear ' + greeting if greeting else 'Hello'},\n\n{polish(answer)}\n\nRegards,\n{name or '[your name]'}"
        draft.body = body
        draft.subject = self.capital(subject) or made or self.writer.generate_email_subject(body, s.topic)
        note = f" {self.writer.problem or 'My AI is not available.'} So I used a simple text." if self.writer.used_template else ""
        later = [x for x in s.missing if not re.search(r"\bname\b", x)]
        if later:
            note += f" You did not tell me the {' or the '.join(re.sub(r'^the ', '', x) for x in later)}. To include it, say for example: add the {later[0]}."
        self.review(note)

    def act(self, act="", who="", topic=""):
        """'invite rahul to my wedding through gmail'"""
        doing = {"invite": "inviting", "thank": "thanking", "congratulate": "congratulating", "remind": "reminding", "inform": "informing", "ask": "asking",
                 "wish": "wishing", "tell": "telling"}.get(act, "apologizing to")
        self.compose(f" to {who} {doing} them {topic}")

    def choose_tone(self):
        self.session.to(State.SELECTING_TONE)
        kind = self.session.kind
        answer = self.ask(f"Sure! I can prepare {'a' if not re.match('[aeiou]', kind) else 'an'} {kind} email. " if kind else "Sure, I can write that email. ", silent=True,
                          then="Which tone would you like: professional, friendly, funny, formal, emotional or casual?")
        tone, length = identify_email_tone(answer)
        if not tone:
            again = self.ask("Please say one of these: professional, friendly, funny, formal, emotional or casual." if not length else "And which tone: professional, friendly, or formal?")
            tone, more = identify_email_tone(again)
            length = length or more
        if not tone:
            tone = "friendly"
            self.speak("I will use a friendly tone. You can change it afterwards.")
        return tone, length

    @staticmethod
    def capital(text):
        return text[:1].upper() + text[1:]

    def read_email_draft(self, note=""):
        self.speak(self.need_draft().preview() + note)

    def review(self, note="", read=True):
        """Read the draft aloud and send it only after a clear approval. Every change leads to a new reading."""
        s, silent, unclear, doubted = self.session, 0, 0, False
        for _ in range(25):
            d = self.need_draft()
            s.to(State.REVIEWING_DRAFT)
            blank = re.search(r"\[[A-Za-z][^\]\n]{1,40}\]", d.body)
            if blank:
                answer = self.ask(f"The text needs one more detail: {blank.group().strip('[]')}. What should I put there? You can also say: leave it out.")
                if not answer:
                    return self.keep()
                new = "" if re.search(r"leave it out|nothing|skip", answer.lower()) else answer
                d.body = d.body.replace(blank.group(), new.title() if "name" in blank.group().lower() else new).rstrip()
                continue
            if read:
                again = " You sent the same email a few minutes ago." if self.sender.sent_recently(d) else ""
                self.read_email_draft(note + again)
                note = ""
                self.speak({"reply": "Your reply", "forward": "The email"}.get(d.kind, "Your email") + " is ready. Should I send it, edit it or save it as a draft?")
            s.question_asked(d)
            heard = self._listen() or ""
            action = handle_email_confirmation(heard)
            log.info("answer to the send question: %s", action)
            if action == "send" and (self.confidence() >= LOW_CONFIDENCE or doubted):
                return self.deliver()
            if action == "send":
                doubted, read = True, False
                self.speak("I am not sure that I heard you. Did you say yes, send it?")
                continue
            if action == "cancel":
                s.to(State.CANCELLED)           # the text stays for ten minutes, in case "no" was misheard
                self.speak("Okay, cancelled. Nothing was sent. If you change your mind, say: read the draft.")
                return None
            if action == "save":
                return self.save_draft()
            if action == "silent":
                silent += 1
                if silent > 1:
                    return self.keep()
                read = False
                self.speak("I did not hear you. Say: send it, edit it, save it, or cancel.")
                continue
            silent, read = 0, False
            try:
                changed = self.change_draft(heard)
            except Cancelled:
                self.speak("Okay, I left the email as it was. Should I send it?")
                continue
            except GmailError as problem:           # the draft is unchanged, so the conversation goes on
                self.speak(f"{problem} Should I send the email as it is, or change something else?")
                continue
            if changed:
                read, unclear = True, 0
                continue
            unclear += 1
            if unclear > 3:
                return self.keep()
            self.speak("I did not understand that, so I did not send anything. Did you want me to send it? Say yes, cancel, or tell me what to change.")
        return self.keep()

    def keep(self):
        """No clear answer: nothing is sent, and the email stays ready."""
        self.session.question_asked(self.need_draft())
        self.speak("I did not send it. Your email is still here. Say: send it, or: cancel the email.")

    def change_draft(self, answer):
        """One change during the review. Returns False when it was not a change."""
        c = plain_answer(answer)
        c = re.sub(r"^(?:(?:no|yes|yeah|ok|okay|please|but|and|also|wait|can you|could you|i want (?:you )?to|i want|just|first)[ ,]+)+", "", c)
        d = self.need_draft()
        if re.fullmatch(r"(?:edit|change|modify|correct|update)(?: (?:it|this|that|something|the (?:email|draft|message|text)))?", c):
            c = plain_answer(self.ask("What should I change?", long=True))
            if not c:
                return True
        before = (d.subject, d.body)
        rules = [(r"(?:add|put) (?P<who>.+?) (?:in|to|as|on)(?: a)? (?:the )?(?P<field>b ?c ?c|c ?c|copy)$", lambda who, field: self.add_person(who, field, True)),
                 (r"(?:add )?(?P<field>b ?c ?c|c ?c) (?P<who>.+)$", lambda who, field: self.add_person(who, field, True)),
                 (r"(?:add (?P<who>.+?) (?:as (?:a |another )?recipient|to the recipients)|send it (?:also )?to (?P<who2>.+?)(?: also| too| as well)?)$",
                  lambda who, who2: self.add_person(who or who2, "to", True)),
                 (r"attach (?P<file>.+)$", lambda file: self.attach(file, quiet=True)),
                 (r"(?:remove|delete) (?:the |all )*attachments?$", self.no_files),
                 (r"(?:change |edit |set |give (?:it )?)?(?:the |a )?(?:new |different |better |another )?subject(?: line)?$", self.new_subject),
                 (r"(?:change |set |make )?(?:the )?subject(?: line)? (?:to |is |should be |as )?(?P<text>.+)$", lambda text: self.set_subject(text, True)),
                 (r"(?:change |set )(?:the )?(?:message|text|body) to (?P<text>.+)$|(?:change it to|it should say|the message should be) (?P<text2>.+)$",
                  lambda text, text2: self.set_body(text or text2, True)),
                 (r"(?:remove|delete) (?:the |that )?(?P<which>first|last) (?P<unit>paragraph|sentence|line)$", self.remove_part),
                 (r"(?:undo|go back|undo (?:that|it|the (?:last )?change))$", self.undo_edit),
                 (r"(?:repeat|read)(?: (?:it|that|the (?:email|mail|draft|message)|my email|email))?(?: again| once more)?(?: please)?$", lambda: None),
                 (r"(?:(?:change|set|make|use|switch)(?: the| a| it| to| an)* (?:tone|style)(?: to| as)? (?P<tone>.+)|(?:use|in|make it|with|rewrite it in)(?: an?| the)* (?P<tone2>[\w ]+?) (?:tone|style|way))$",
                  lambda tone, tone2: self.new_tone(tone or tone2)),
                 (r"(?:make it |make the (?:email|message) |more |less |keep it )?(?P<tone>(?:(?:more|very|a bit|little|short|and) )*(?:professional|friendly|funny|formal|emotional|casual)(?: and short)?)$", self.new_tone),
                 (r"(?:add|mention|include|put)(?: in)? (?P<what>(?:the |a |my |our )?(?:\w+ ){0,2}(?:date|time|venue|place|address|location|details|name|number|reason|day))$", self.ask_detail),
                 (r"(?:rewrite|rephrase|redo|write)(?: (?:it|this|the (?:entire |whole )?(?:email|message|text|draft)|everything))?(?: again| completely| from scratch)?$", self.write_again)]
        for pattern, function in rules:
            m = re.match(pattern, c)
            if m:
                done = function(**m.groupdict())
                if done is False:
                    return False
                break
        else:
            m = re.fullmatch(r"(?:also )?add (?P<who>[\w.@+-]+(?: \w+)?)(?: also| too| as well)?", c)
            if m and (spoken_address(m.group("who")) or any(p.sure for p in self.contacts.search(m.group("who")))):
                self.add_person(m.group("who"), "to", True)
            elif not self.edit_text(c):
                return False
        if before != (d.subject, d.body):
            if not re.match(r"undo|go back", c):
                self.session.versions.append(before)
        return True

    def edit_text(self, wish):
        """Any other wish goes to the AI, which changes the text only."""
        d = self.need_draft()
        try:
            result = self.writer.edit_email_draft(d.subject, d.body, wish, self.session.tone)
            if result is None:
                return False
            subject, body, question = result
            if question:
                detail = self.ask(question, long=True)
                if not detail:
                    return True
                result = self.writer.edit_email_draft(d.subject, d.body, f"{wish}: {detail}", self.session.tone)
                if result is None:
                    return False
                subject, body, question = result
                if question:
                    raise GmailError("I still need more details for that change. Please say it in one sentence.", "input")
            d.subject, d.body = subject, body
        except GmailError as problem:
            if problem.kind != "ai":
                raise
            m = re.match(r"(?:add|mention|include|say|write|tell (?:him|her|them))(?: that| in it)? (?P<text>\w+ \w+ .+)$", wish)
            if not m or "left out" in str(problem):
                if re.match(r"(?:make|change|rewrite|rephrase|remove|delete|add|shorten|include|mention)\b", wish):
                    raise GmailError(str(problem) if "unchanged" in str(problem) or "left out" in str(problem) else "My AI is not available, so I cannot make that change.", "input")
                return False
            d.body = add_sentence(d.body, m.group("text"))
        return True

    def new_tone(self, tone=""):
        name, length = identify_email_tone(tone)
        if not name:
            return self.edit_text(f"change the style: {tone}")
        self.session.tone = name
        return self.edit_text(f"rewrite it in a {name} tone, which means {TONES[name]}" + (f", and make it {length}" if length else ""))

    def write_again(self):
        s, d = self.session, self.need_draft()
        if not s.topic or d.kind != "email":
            return self.edit_text("rewrite the whole text in other words")
        first = d.to[0]
        extra = "" if not s.versions else " Facts that must stay: " + d.body
        _, d.body = self.writer.generate_email_body(s.topic + extra, s.tone or "friendly", "", first.name if len(d.to) == 1 and first.name != first.address else "", self.signature(), s.kind)
        return True

    def ask_detail(self, what=""):
        what = re.sub(r"^(?:the|a|my|our) ", "", what)
        value = self.ask(f"What is the {what}?", long=True)
        if not value:
            return True
        return self.edit_text(f"add the {what}: {plain_answer(value)}") if self.ai_works() else self.edit_text(f"add that the {what} is {plain_answer(value)}")

    def ai_works(self):
        return not self.writer.used_template

    def new_subject(self):
        d = self.need_draft()
        answer = self.ask("What should the new subject be? You can also say: suggest one.")
        if not answer:
            return
        if re.search(r"\b(?:suggest|you (?:choose|decide|write)|generate|any)\b", answer.lower()):
            self.session.to(State.COLLECTING_SUBJECT)
            d.subject = self.writer.generate_email_subject(d.body, self.session.topic)
        else:
            self.set_subject(re.sub(r"^(?:change it to|make it|it should be|to)\s+", "", answer, flags=re.I), True)

    def remove_part(self, which="last", unit="paragraph"):
        d = self.need_draft()
        body = remove_part(d.body, which, "sentence" if unit == "line" else unit)
        if body is None:
            raise GmailError("The email would be empty without that part, so I left it.", "input")
        d.body = body

    def undo_edit(self):
        if not self.session.versions:
            raise GmailError("There is no change to undo.", "input")
        d = self.need_draft()
        d.subject, d.body = self.session.versions.pop()

    def deliver(self):
        """The only place that sends. Success is reported only after Gmail shows the message in Sent."""
        d, s = self.need_draft(), self.session
        s.to(State.SENDING_EMAIL)
        self.speak("Sending it now.")
        try:
            message_id = self.sender.send_gmail_message(d)
            s.to(State.VERIFYING_SEND)
            self.sender.verify_gmail_delivery(d, message_id)
        except GmailError as problem:
            s.question_asked(d)
            s.to(State.ERROR)
            raise GmailError(f"{problem} Your email is not lost. Say: try again, or: cancel the email." if problem.kind != "uncertain" else str(problem), problem.kind)
        self.draft = None
        s.finish(State.COMPLETED)
        names = ", ".join(p.name if p.name != p.address else say_address(p.address) for p in d.to[:3])
        what = {"reply": "reply", "forward": "forwarded email"}.get(d.kind, f"{s.kind} email" if s.kind else "email")
        self.speak(f"Your {what} has been sent successfully to {names}. I can see it in your Sent folder.")

    def send_draft(self):
        """'Send it' after the question is an approval. Otherwise the email is read again first."""
        if self.session.waiting_for(self.need_draft()) and self.confidence() >= LOW_CONFIDENCE:
            return self.deliver()
        self.review()

    def discard(self):
        self.need_draft()
        self.draft = None
        self.session.finish(State.CANCELLED)
        self.speak("Okay, the email is cancelled. Nothing was sent.")

    def save_draft(self):
        self.sender.save(self.need_draft())
        self.draft = None
        self.session.finish(State.COMPLETED)
        self.speak("I saved it in your Gmail drafts. Nothing was sent.")

    def revise(self, c):
        """A change that is said later, when the review is already over."""
        if self.change_draft(c):
            self.review()
        else:
            self.speak("I did not understand that change. " + "Your email is still here. Say: send it, or tell me what to change.")

    def add_person(self, who="", field="", quiet=False):
        d, field = self.need_draft(), field.replace(" ", "").replace("copy", "cc") or "to"
        if re.fullmatch(r"(?:this|that) (?:person|contact)|him|her|them|the sender", who):
            e = self.need_email()
            people = [Person(e.who, e.sender)]
        else:
            people = self.people(re.sub(r"^another (?:recipient|person)$", "", who))
        for p in people:
            if p.address not in [x.address for x in d.people()]:
                getattr(d, field).append(p)
        if not quiet:
            self.speak(f"Added {', '.join(p.name for p in people)}. Say send it when you are ready.")

    def attach(self, file="", quiet=False):
        d = self.need_draft()
        found = files.find_files(file)
        if not found:
            raise GmailError(f"I could not find a file called {file} in Desktop, Documents, Downloads or Pictures.", "missing")

        def label(path):
            return f"{os.path.basename(path)} from {os.path.basename(os.path.dirname(path))}"
        if len(found) == 1:
            self.confirm(f"I found {label(found[0])}. Attach this file?")
            choice = found[0]
        else:
            found = found[:4]
            answer = self.ask("I found these files. " + " ".join(f"{i}. {label(f)}." for i, f in enumerate(found, 1)) + " Which number?").lower()
            m = re.search(r"\b(\d|one|two|three|four|first|second|third|fourth)\b", answer)
            words = {"one": 0, "two": 1, "three": 2, "four": 3}
            index = (int(m.group()) - 1 if m.group().isdigit() else words.get(m.group(), _ORDER.get(m.group(), 9))) if m else 9
            if not 0 <= index < len(found):
                raise GmailError("I did not understand which file, so I attached nothing.", "input")
            choice = found[index]
        if choice not in d.files:
            d.files.append(choice)
        if not quiet:
            self.speak(f"Attached {os.path.basename(choice)}. Say send it when you are ready.")

    def no_files(self):
        self.need_draft().files, self.need_draft().carried = [], []

    def set_subject(self, text="", quiet=False):
        self.need_draft().subject = text[:1].upper() + text[1:]
        if not quiet:
            self.speak("The subject is changed.")

    def set_body(self, text="", quiet=False):
        self.need_draft().body = polish(text)
        if not quiet:
            self.speak("The message is changed.")

    def rewrite(self, wish="", quiet=False):
        d = self.need_draft()
        d.body = self.ai.rewrite(d.body, wish)
        if not quiet:
            self.speak(d.preview())

    # ------------------------------------------------------------ reply and forward
    def reply(self, which="", text="", tone="", tone2="", everyone=False):
        which = re.sub(r"^(?:the |my )?(?:latest |last )?(?:email|message) (?:from|of|by) ", "from ", which)
        if which and not re.match(r"from |the |my |this|that|it\b", which):
            which = "from " + which             # "reply to rahul"
        if which.startswith("from "):
            which = "email " + which
        email = self.target(which)
        body = self.reply_text(email, text, tone or tone2)
        self.draft = reply(email, body, self.client.me(), everyone)
        if everyone and len(self.draft.people()) > 1:
            self.speak(f"This goes to {len(self.draft.people())} people.")
        self.review()

    def reply_all(self, text="", tone=""):
        self.reply("", text, tone, everyone=True)

    def reply_text(self, email, text, tone):
        if not text and not tone:
            text = self.ask(f"What should I answer to {email.who}? Say the message, or say: suggest a reply.")
            if re.search(r"\b(?:suggest|you write|write (?:it|one)|generate)\b", text.lower()):
                text, tone = "", "polite and professional"
            elif not text:
                raise Cancelled()
        if text:
            return polish(text) if not tone else self.ai.rewrite(polish(text), tone)
        return self.ai.write("answer this email in a suitable way, without promising anything that the sender of the reply did not say", email.sender_name,
                             self.my_name(), {"professionally": "professional", "politely": "polite", "formally": "formal"}.get(tone, tone), about=email)[1]

    def suggest(self, which="", tone=""):
        self.reply(which, "", tone if tone not in ("", "good", "suitable") else "polite and professional")

    def forward(self, which="", who="", note=""):
        which = which.strip()
        email = self.target(which)
        self.need_email()
        people = self.people(who or self.ask("Who should get it?"))
        self.draft = forward(self.client, email, people, polish(note) if note else "")
        self.speak(f"You are about to pass on the email from {email.who} about {email.subject}.")
        self.review()

    # ------------------------------------------------------------ managing
    def one(self, verb="", which=""):
        verb = {"delete": "trash", "bin": "trash", "unarchive": "inbox", "starred": "star", "unstarred": "unstar", "not important": "unimportant", "": "spam"}.get(verb, verb)
        if verb == "restore" and self.email is None:
            raise GmailError("Which email? Say: find emails in trash. Then read one and say restore it.", "input")
        email = self.target(which) if which and not re.fullmatch(_THIS, which) else self.need_email()
        if verb == "spam":
            self.confirm(f"Report the email from {email.who} about {email.subject} as spam?")
        said = self.manager.do(verb, [email.id])
        self.speak(f"The email from {email.who} is {said}.")

    def delete_for_ever(self):
        email = self.need_email()
        if not permanent_delete_allowed():
            self.speak("Deleting for ever is turned off for your safety. I can move it to the Trash, and Gmail removes it after 30 days. "
                       "The Gmail guide explains how to allow it.")
            return
        self.confirm(f"This deletes the email from {email.who} about {email.subject} for ever. It cannot be restored. Are you sure?")
        answer = self.ask("To be safe, please say: delete for ever.")
        if not re.search(r"\bdelete (?:it )?for ?ever\b", answer.lower()):
            raise Cancelled()
        self.manager.delete_for_ever(email.id)
        self.show([])
        self.speak("The email is deleted for ever.")

    def many(self, which, verb):
        """Ids of all emails that the words describe, after a question with the number."""
        query, _ = to_query(which)
        if not query and not re.search(r"\b(?:all|every)\b.*\binbox\b|\ball (?:my |the )?emails in", which):
            raise GmailError("That would change every email you have. Please say which ones, for example: all promotional emails older than a month.", "input")
        if verb == "archive" and "in:" not in query:
            query = f"in:inbox {query}"
        ids = self.client.find_ids(query or "in:inbox", MANY + 1, spam_trash=bool(re.search(r"in:(?:spam|trash)", query)))
        if not ids:
            raise GmailError("I found no emails like that.", "missing")
        rest = ""
        if len(ids) > MANY:
            ids, rest = ids[:MANY], f" There are more; I do {MANY} at a time."
        first = self.reader_light(ids[0])
        words = {"trash": "move {} to the Trash", "archive": "archive {}", "spam": "report {} as spam", "star": "star {}", "unstar": "remove the star from {}",
                 "read": "mark {} as read", "unread": "mark {} as unread", "restore": "restore {}", "inbox": "move {} to the inbox"}.get(verb, "change {}")
        self.confirm(f"I found {plural(len(ids), 'email')}. The newest is {first.line()}.{rest} Should I {words.format('it' if len(ids) == 1 else 'all of them')}?")
        return ids

    def bulk(self, verb="", which=""):
        if not re.search(r"\bemails\b|\bevery\b|\ball\b", which):
            return False
        verb = {"delete": "trash", "bin": "trash", "not important": "unimportant"}.get(verb, verb)
        ids = self.many(which, verb)
        said = self.manager.do(verb, ids)
        self.speak(f"Done. {plural(len(ids), 'email')} {'is' if len(ids) == 1 else 'are'} {said}. Say undo if that was wrong.")

    def undo(self):
        self.speak(f"Undone for {plural(self.manager.undo(), 'email')}.")

    def label(self, name="", which="this", add=True, move=False):
        place = name.lower().strip()
        if place in ("trash", "bin", "spam", "inbox", "archive"):
            return self.one(place)
        label = self.manager.find_label(name)
        if label is None and add:
            self.confirm(f"You have no label called {name}. Should I create it?")
            self.manager.create_label(name)
        label = label or self.manager.need_label(name)
        several = bool(re.search(r"\bemails\b|\ball\b", which))
        if several:
            ids = self.many(which, "label")
        else:
            ids = [(self.target(which) if not re.fullmatch(_THIS, which or "this") else self.need_email()).id]
        if add:
            self.manager.change(ids, add=(label["id"],), remove=("INBOX",) if move else ())
        else:
            self.manager.change(ids, remove=(label["id"],))
        what = plural(len(ids), "email")
        self.speak(f"{what} {'moved to' if move else 'now with' if add else 'without'} the label {label['name']}.")

    def create_label(self, name=""):
        self.speak(f"The label {self.manager.create_label(name)} is ready.")

    def rename_label(self, name="", new=""):
        old, new = self.manager.rename_label(name, new)
        self.speak(f"The label {old} is now called {new}.")

    def delete_label(self, name="", name2=""):
        label = self.manager.need_label(name or name2)
        self.confirm(f"Delete the label {label['name']}? The emails stay.")
        self.manager.delete_label(label)
        self.speak(f"The label {label['name']} is deleted. Your emails are still there.")

    def list_labels(self):
        names = [x["name"] for x in self.manager.own_labels()]
        self.speak("Your labels are " + ", ".join(names[:15]) + "." if names else "You have no labels of your own yet.")

    # ------------------------------------------------------------ attachments
    def list_attachments(self, which=""):
        e = self.target(which)
        self.speak(f"The email from {e.who} has {plural(len(e.attachments), 'attachment')}: " + ", ".join(
            f"{a.name}, {max(1, round(a.size / 1024))} kilobytes" for a in e.attachments[:8]) + "." if e.attachments else f"The email from {e.who} has no attachments.")

    def download(self, what="", folder=""):
        if re.fullmatch(r"(?:it|this|that|the draft|draft|this email)", what) and self.draft:
            return False
        about_this = re.fullmatch(r"(?:it|them|this|that|these|all|all of them|(?:the |all |all the |this |these )?(?:\w+ )?(?:attachments?|attached files?|files?))(?: (?:of|from|in) (?:this|the|that) email)?", what)
        if about_this and self.email is not None and not re.search(r"\b(?:latest|last|newest)\b", what):
            email = self.fresh(self.email)
        else:
            source = re.search(r"\b(?:from|of|by) .+$", what)
            words = re.sub(r"\b(?:from|of|by) .+$", " ", what)
            words = re.sub(r"\b(?:latest|last|newest|attachments?|files?|the|my|all)\b", " ", words).strip()
            query, _ = to_query(f"emails {words} {source.group() if source else ''}".strip())
            found = self.reader.find((query + " has:attachment").strip(), 1)
            if not found:
                raise GmailError(f"I found no email with an attachment like {what}.", "missing")
            self.show(found)
            email = found[0]
        if not email.attachments:
            raise GmailError(f"The email from {email.who} has no attachments.", "missing")
        target = files.find_folder(folder) if folder else files.known_folder("downloads")
        chosen = files.choose(email, what)
        self.saved, refused = files.download(self.client, email, chosen, target)
        said = ""
        if self.saved:
            names = ", ".join(os.path.basename(p) for p in self.saved)
            said = f"I saved {names} from {email.who} in {os.path.basename(target)}. Say open the attachment to see it."
        if refused:
            said += f" I did not save {', '.join(refused)}, because programs from emails are dangerous."
        self.speak(said.strip())

    def open_downloaded(self):
        if not self.saved:
            if self.email is None or not self.fresh(self.email).attachments:
                raise GmailError("I have not downloaded anything yet.", "missing")
            self.download("attachments")
        if not self.saved:
            return
        self.confirm(f"Open {os.path.basename(self.saved[0])}?")
        files.open_file(self.saved[0])
        self.speak("I opened it.")
