"""Tests for the email conversation: tone, writing, corrections, changes, confirmation and sending.

They use a pretend Gmail and a pretend AI. Run:  python -m pytest test_email_writing.py -q
"""
import json
import re
import time

import pytest

from sera_gmail.gmail_contacts import spoken_address
from sera_gmail.gmail_session import State, handle_email_confirmation
from sera_gmail.gmail_writer import EmailWriter, add_sentence, facts, identify_email_tone, invented, meaning_changed, remove_part
from test_gmail_offline import HttpError, fill, sera, text  # noqa: F401  (sera is the fixture)

ADDRESS = "haricharandb7@gmail.com"
OPENING = {"professional": "I trust this message finds you well.", "friendly": "I hope you're doing great!", "funny": "Clear your calendar and iron your dancing shoes!",
           "formal": "It is with great pleasure that I write to you.", "emotional": "My heart is full as I write these words.", "casual": "Quick note from me."}


class FakeAI:
    """Answers like a language model. 'wrong' holds answers that it gives first, to test the checks."""
    def __init__(self):
        self.wrong, self.prompts, self.down = [], [], False
        self.kind, self.corrected, self.missing = "wedding invitation", None, ["wedding date", "venue"]

    def __call__(self, system, user):
        self.prompts.append(system)
        if self.down:
            raise RuntimeError("offline")
        if "asked a voice assistant to write an email" in system:
            return json.dumps({"corrected": self.corrected or "", "kind": self.kind, "missing": self.missing})
        if self.wrong:
            return self.wrong.pop(0)
        body = re.sub(r"</?email>", "", user).strip()
        if "Write a complete email" in system:
            tone = re.search(r"Tone: (\w+)", system).group(1)
            to = re.search(r"Greeting for: (.+?)\. Sign-off with the name: (.+?)\. ", system)
            who = "Friend" if "unknown" in to.group(1) else to.group(1)
            return "Here you go: " + json.dumps({"subject": "You're Invited to Our Wedding Celebration!", "body": f"Dear {who},\n\n{OPENING[tone]}\n\nI'm delighted to invite you to our wedding "
                               f"celebration. It would mean so much to have you there with us.\n\nI'll share the details with you soon.\n\nWarm regards,\n{to.group(2)}"})
        if "Write one specific subject" in system:
            return '{"subject": "Join Us For Our Wedding"}'
        if "user's own email draft" in system:
            wish = json.loads(re.search(r'The wish, spoken: ("(?:[^"\\]|\\.)*")', system).group(1))
            if "youtube" in wish:
                return '{"change": false}'
            if wish == "add the gift list":
                return json.dumps({"change": True, "body": body, "question": "Which gifts should I mention?"})
            if re.search(r"short", wish):
                body = "Dear Friend,\n\nPlease join our wedding celebration. It would mean a lot to us.\n\nWarm regards,\nArchana"
            elif re.match("add|mention", wish):
                new = re.sub(r"^\w+ (?:that )?", "", wish).capitalize() + "."
                body = body.replace("I'll share the details with you soon.", new) if "I'll share" in body else body.replace("\n\nWarm", f"\n\n{new}\n\nWarm")
            elif "tone" in wish:
                body = body.replace("\n\nI'm delighted", "\n\n" + OPENING[identify_email_tone(wish)[0]] + " I'm delighted")
            else:
                body = body.replace("Dear Friend", "Hello there")
            return json.dumps({"change": True, "subject": "", "body": body, "question": ""})
        raise RuntimeError("unexpected question")


@pytest.fixture
def mail(sera):                                                                     # noqa: F811
    fill(sera.box)
    sera.brain = FakeAI()
    sera.a.ai._ask = sera.brain
    return sera


WEDDING = f"send an email to {ADDRESS} inviting them to a wedding function"


# ------------------------------------------------------------ the workflow from the specification
def test_complete_conversation(mail):
    said = mail.do(WEDDING, "Friendly.", "Yes, send it.")
    steps = ["I can prepare a wedding invitation email", "Which tone", "You're Invited to Our Wedding Celebration", "I'm delighted to invite you", "Your email is ready. Should I send it",
             "Sending it now", "Your wedding invitation email has been sent successfully to haricharandb7 at gmail dot com"]
    assert [said.index(x) for x in steps] == sorted(said.index(x) for x in steps)
    e = mail.box.sent[0]
    assert e["To"] == ADDRESS and text(mail).startswith("Dear Friend,\n\nI hope you're doing great!") and text(mail).endswith("Warm regards,\nArchana")
    assert "<p>Dear Friend,</p>" in e.get_body(("html",)).get_content() and mail.a.session.state is State.COMPLETED and mail.a.draft is None


def test_the_sentence_that_failed(mail):
    said = mail.do(f"Send an email to {ADDRESS}. Subject: Inviting to wedding function. Message: Inviting to wedding function.", "friendly", "yes")
    assert mail.box.sent[0]["To"] == ADDRESS and mail.box.sent[0]["Subject"] == "You're Invited to Our Wedding Celebration!"
    assert len(text(mail).split()) > 35 and "Inviting to wedding function" not in text(mail) and "Which tone" in said


def test_own_subject_is_kept(mail):
    mail.do(f"send an email to {ADDRESS} subject our big day message inviting to wedding function", "friendly", "yes")
    assert mail.box.sent[0]["Subject"] == "Our big day"


@pytest.mark.parametrize("command", ["invite rahul to my wedding through gmail", "sera, invite rahul to my wedding via gmail", "send a wedding invitation to rahul through gmail",
                                     "send a wedding invitation email to rahul", "send an email inviting rahul to my wedding", "write an email to rahul about inviting someone to a wedding function",
                                     "send an email to rahul to invite him to my wedding", "email rahul about my wedding"])
def test_ways_to_ask(mail, command):
    mail.do(command, "friendly", "yes")
    assert mail.box.sent[0]["To"].startswith("Rahul Sharma") and "Dear Rahul Sharma" in text(mail)


@pytest.mark.parametrize("answer, tone", [("make it friendly", "friendly"), ("use a professional tone", "professional"), ("make it funny", "funny"), ("formal", "formal"),
                                          ("number five", "emotional"), ("casual please", "casual")])
def test_every_tone(mail, answer, tone):
    mail.do(WEDDING, answer, "yes")
    assert OPENING[tone] in text(mail)


def test_tone_with_length_and_tone_in_the_request(mail):
    mail.do(WEDDING, "keep it short and formal", "yes")
    assert "40 to 60 words" in mail.brain.prompts[-1] and OPENING["formal"] in text(mail)
    for command in (WEDDING + " in a funny tone", f"send a funny email to {ADDRESS} inviting them to a wedding function"):
        assert "Which tone" not in mail.do(command, "yes") and OPENING["funny"] in mail.box.sent[-1].get_body(("plain",)).get_content()


def test_unclear_tone_is_asked_again(mail):
    said = mail.do(WEDDING, "banana", "funny", "yes")
    assert said.count("funny, formal") == 2 and OPENING["funny"] in text(mail)


@pytest.mark.parametrize("said, tone", [("Make it friendly.", ("friendly", "")), ("not formal, casual", ("casual", "")), ("something informal", ("casual", "")), ("hmm", ("", "")),
                                        ("the second one", ("friendly", "")), ("short", ("", "short")), ("you decide", ("friendly", ""))])
def test_tone_words(said, tone):
    assert identify_email_tone(said) == tone


# ------------------------------------------------------------ yes and no
@pytest.mark.parametrize("answer", ["Yes.", "Yeah.", "Send it.", "Go ahead.", "Confirm.", "Okay, send.", "Do it.", "okay", "ok", "yes yes", "yeah send it", "go ahead and send it", "yes send the email",
                                    "Sera, yes", "yes sir", "yes please send it now", "send the mail", "sure"])
def test_yes_really_sends(mail, answer):
    mail.do(WEDDING, "friendly", answer)
    assert len(mail.box.sent) == 1


@pytest.mark.parametrize("answer", ["No.", "Cancel.", "Don't send.", "Stop.", "do not send it", "cancel the email", "no thanks", "not now"])
def test_no_really_cancels(mail, answer):
    assert "cancelled" in mail.do(WEDDING, "friendly", answer)
    assert not mail.box.sent and mail.a.session.state is State.CANCELLED and not mail.a.wants("yes") and not mail.a.wants("make it louder")


@pytest.mark.parametrize("answer", ["yes but make it shorter", "yes send it tomorrow", "yes sandeep", "i don't think so", "send it to rahul", "what", "now", "please", "yesterday", "note", "is the weather nice",
                                    "don't cancel it but change the date", "no change the subject"])
def test_mixed_answers_never_count_as_yes(answer):
    assert handle_email_confirmation(answer) == "other"


def test_a_missed_answer_does_not_lose_the_email(mail):
    said = mail.do(WEDDING, "friendly", "", "")
    assert "I did not hear you" in said and "Your email is still here" in said and not mail.box.sent
    body = mail.a.draft.body
    said = mail.do("yes")                               # now through the main loop of Sera
    assert len(mail.box.sent) == 1 and text(mail) == body.strip() and "sent successfully" in said and "Which tone" not in said


def test_send_it_does_not_repeat_the_question(mail):
    mail.do(WEDDING, "friendly", "", "")
    assert "Should I send it" not in mail.do("okay send it") and len(mail.box.sent) == 1


def test_yes_after_another_command_is_not_for_the_email(mail):
    mail.do(WEDDING, "friendly", "", "")
    assert not mail.a.handle("open notepad") and not mail.a.handle("yes") and not mail.box.sent
    assert "Should I send it" in mail.do("send it", "yes") and len(mail.box.sent) == 1           # read again first


def test_an_unsure_yes_is_asked_once_more(mail):
    levels = [1.0, 0.4, 0.4]
    mail.a.confidence = lambda: levels.pop(0) if levels else 1.0
    assert "Did you say yes" in mail.do(WEDDING, "friendly", "yes", "yes") and len(mail.box.sent) == 1
    levels[:] = [1.0, 0.4]
    mail.do(WEDDING, "friendly", "yes", "no")
    assert len(mail.box.sent) == 1


def test_yes_is_not_for_an_old_question(mail):
    mail.do(WEDDING, "friendly", "", "")
    mail.a.session.asked_at -= 400
    assert not mail.a.wants("yes")


@pytest.mark.parametrize("command", ["yes", "okay", "go ahead", "no"])
def test_yes_without_a_draft_does_nothing(mail, command):
    assert not mail.a.handle(command) and not mail.box.sent


def test_send_without_a_draft(mail):
    mail.do("read my latest email")
    assert "no email waiting" in mail.do("send it") and not mail.box.sent


# ------------------------------------------------------------ changes
def test_changes_keep_recipient_and_subject(mail):
    said = mail.do(WEDDING, "friendly", "make it shorter", "change the subject to wedding invitation", "add that the wedding is on january 15", "change the tone to professional",
                   "make it sound natural", "yes")
    e = mail.box.sent[0]
    assert len(mail.box.sent) == 1 and e["To"] == ADDRESS and e["Subject"] == "Wedding invitation" and said.count("Your email is ready") == 6


@pytest.mark.parametrize("wish, expected", [("add that the wedding is on january 15", "The wedding is on january 15."), ("make the message shorter", "Please join our wedding celebration"),
                                            ("rewrite it in a more professional way", OPENING["professional"]), ("change the greeting", "Hello there"),
                                            ("yes but make it shorter", "Please join"), ("no, make it shorter", "Please join"), ("add my family members also", "My family members also")])
def test_changes(mail, wish, expected):
    mail.do(WEDDING, "friendly", wish, "yes")
    assert expected in text(mail) and mail.box.sent[0]["To"] == ADDRESS


def test_remove_paragraph_undo_and_read_again(mail):
    said = mail.do(WEDDING, "friendly", "remove the last paragraph", "read the email again", "yes")
    assert "share the details" not in text(mail) and said.count("Your email is ready") == 3
    mail.do(WEDDING, "friendly", "remove the last paragraph", "undo", "yes")
    assert "share the details" in mail.box.sent[1].get_body(("plain",)).get_content()


def test_detail_without_a_value_is_asked(mail):
    said = mail.do(WEDDING, "friendly", "add the wedding date", "january 15", "yes")
    assert "You did not tell me the wedding date or the venue" in said and "What is the wedding date?" in said and "january 15" in text(mail).lower()


def test_the_ai_may_ask_for_a_detail(mail):
    said = mail.do(WEDDING, "friendly", "add the gift list", "books please", "yes")
    assert "Which gifts" in said and "books please" in text(mail)


def test_change_the_subject_without_a_text(mail):
    mail.do(WEDDING, "friendly", "change the subject", "our wedding day", "yes")
    mail.do(WEDDING, "friendly", "change the subject", "suggest one", "yes")
    assert [e["Subject"] for e in mail.box.sent] == ["Our wedding day", "Join Us For Our Wedding"]


def test_edit_it(mail):
    assert "What should I change?" in mail.do(WEDDING, "friendly", "edit it", "make it shorter", "yes") and "Please join" in text(mail)


def test_later_change_uses_the_same_draft(mail):
    mail.do(WEDDING, "friendly", "", "")
    mail.do("change the tone to professional", "yes")
    assert OPENING["professional"] in text(mail) and len(mail.box.sent) == 1


def test_another_command_is_not_put_into_the_email(mail):
    said = mail.do(WEDDING, "friendly", "open youtube", "yes")
    assert "did not understand" in said and "youtube" not in text(mail).lower()


def test_save_as_draft(mail):
    mail.do(WEDDING, "friendly", "save it as a draft")
    assert not mail.box.sent and len(mail.box.draft_box) == 1 and mail.a.draft is None


def test_cancel_at_the_tone_question(mail):
    assert "cancelled" in mail.do(WEDDING, "cancel") and not mail.box.sent


# ------------------------------------------------------------ misheard words
def test_misheard_meaning_is_asked(mail):
    said = mail.do(f"send an email to {ADDRESS} inviting him for waiting function", "yes", "friendly", "yes")
    assert "Did you mean: inviting him for wedding function?" in said and len(mail.box.sent) == 1


def test_the_user_may_refuse_the_correction(mail):
    mail.do(f"send an email to {ADDRESS} inviting him for waiting function", "no", "friendly", "cancel")
    assert "waiting function" in mail.a.session.topic


def test_ai_correction(mail):
    mail.brain.corrected = "asking for the project funding"
    said = mail.do(f"send an email to {ADDRESS} asking for the project finding", "yes", "formal", "cancel")
    assert "Did you mean: asking for the project funding?" in said and mail.a.session.topic.endswith("funding")


def test_ai_cannot_change_facts_silently(mail):
    mail.brain.corrected = "regarding the payment of 5000 on 12 january"
    said = mail.do(f"send an email to {ADDRESS} regarding the payment of 500 on 20 january", "formal", "cancel")
    assert "Did you mean" not in said and mail.a.session.topic == "regarding the payment of 500 on 20 january"


def test_grammar_is_repaired_silently(mail):
    said = mail.do("send a mail to rahul regarding tomorrow meeting", "formal", "cancel")
    assert "Did you mean" not in said and mail.a.session.topic == "regarding tomorrow's meeting"


def test_unsure_recognition_is_confirmed(mail):
    mail.a.confidence = lambda: 0.4
    assert "Did you say" in mail.do(WEDDING, "no") and mail.a.draft is None


@pytest.mark.parametrize("said, address", [("Hari charan d b seven at Gmail dot com", ADDRESS), ("haricharan db7 at gmail.com", ADDRESS), ("haricharandb7 at the rate gmail dot com", ADDRESS),
                                           ("hari underscore charan dash b one one at gmail dot com", "hari_charan-b11@gmail.com")])
def test_spoken_addresses(said, address):
    assert spoken_address(said) == address


def test_spoken_address_is_confirmed(mail):
    said = mail.do("send an email to hari charan d b seven at gmail dot com inviting him to my wedding", "yes", "friendly", "yes")
    assert "The address is haricharandb7 at gmail dot com. Is that right?" in said and mail.box.sent[0]["To"] == ADDRESS


def test_missing_recipient(mail):
    assert "Who should get the email?" in mail.do("send an email about my wedding", "rahul", "friendly", "yes") and "rahul" in mail.box.sent[0]["To"]


def test_pavan(mail):
    """The conversation from 17 December: an address without a name, and only half of the request."""
    mail.box.people_list.append(("", "pavanpk0806@gmail.com"))
    said = mail.do("send an email to pavan inviting him", "", "yes, that's right", "a wedding function", "friendly", "yes")
    assert "Do you mean pavanpk0806 at gmail dot com?" in said and "I did not hear you" in said and "Inviting him, about what?" in said
    assert mail.box.sent[0]["To"] == "pavanpk0806@gmail.com" and mail.a.session.topic == "inviting him to a wedding function"


def test_no_answer_is_explained(mail):
    mail.box.people_list.append(("", "pavanpk0806@gmail.com"))
    assert "still heard no answer" in mail.do("send an email to pavan inviting him", "", "") and not mail.box.sent


def test_missing_topic(mail):
    assert "What should the email be about?" in mail.do("send an email to rahul", "inviting him to my wedding", "friendly", "yes")


# ------------------------------------------------------------ the AI makes mistakes
def answer(body, subject="Wedding"):
    return json.dumps({"subject": subject, "body": body})


def test_invented_facts_are_refused(mail):
    bad = answer("Dear Friend,\n\nWe invite you to our lovely wedding celebration on 25 December at 6 pm in Hyderabad.\n\nWe would be happy to see you there with your whole family.\n\nRegards,\nArchana")
    mail.brain.wrong = [bad]
    mail.do(WEDDING, "friendly", "yes")
    assert "December" not in text(mail) and "refused" in mail.brain.prompts[-1]
    mail.brain.wrong = [bad, bad]
    mail.do(WEDDING, "formal", "yes")
    assert not facts(mail.box.sent[1].get_body(("plain",)).get_content())


def test_a_repeated_instruction_is_refused(mail):
    mail.brain.wrong = [answer("Inviting to wedding function.")]
    mail.do(WEDDING, "friendly", "yes")
    assert "I'm delighted" in text(mail)


def test_broken_json_is_asked_again(mail):
    mail.brain.wrong = ["Sure! Here is the email"]
    mail.do(WEDDING, "friendly", "yes")
    assert "I'm delighted" in text(mail)


def test_without_ai_a_simple_text_is_used(mail):
    mail.brain.down = True
    said = mail.do(WEDDING, "friendly", "add that the wedding is on january 15", "remove the last paragraph", "undo", "yes")
    assert "My AI is not available" in said and "So I used a simple text" in said and "I am very happy to invite you to the wedding function" in text(mail) and "January 15" in text(mail).replace("january", "January")


def test_without_ai_other_topics_are_dictated(mail):
    mail.brain.down = True
    said = mail.do("send an email to rahul about the project budget", "formal", "please send me the numbers", "yes")
    assert "I cannot write the email myself" in said and text(mail) == "Dear Rahul Sharma,\n\nPlease send me the numbers.\n\nRegards,\nArchana"


def test_exact_words(mail):
    assert "Which tone" not in mail.do("send an email to rahul saying exactly i will be late", "yes") and text(mail) == "I will be late."


def test_unknown_name_is_asked_once(mail):
    mail.a.my_name = lambda: ""
    mail.do(WEDDING, "friendly", "my name is hari", "yes")
    assert text(mail).endswith("Hari") and "What name" not in mail.do(WEDDING, "formal", "yes")


# ------------------------------------------------------------ sending problems
def test_network_failure_then_try_again(mail):
    real, down = mail.box.perform, [True]

    def perform(path, a):
        if down and (path.startswith("drafts.send") or path == "drafts.get" and len(down) > 1):
            down.append(1)
            raise ConnectionError()
        return real(path, a)
    mail.box.perform = perform
    said = mail.do(WEDDING, "friendly", "yes")
    assert "could not confirm" in said and "sent successfully" not in said and mail.a.session.state is State.ERROR and mail.a.draft is not None
    down.clear()
    assert "sent successfully" in mail.do("try again") and len(mail.box.sent) == 1 and not mail.box.draft_box


def test_try_again_never_sends_twice(mail):
    real, down = mail.box.perform, [True]

    def perform(path, a):
        if down and path == "drafts.send":
            real(path, a)                               # Gmail sent it ...
            down.append(1)
            raise ConnectionError()                     # ... and then the connection broke
        if len(down) > 1:
            raise ConnectionError()
        return real(path, a)
    mail.box.perform = perform
    assert "could not confirm" in mail.do(WEDDING, "friendly", "yes")
    down.clear()
    assert "sent successfully" in mail.do("try again") and len(mail.box.sent) == 1


def test_gmail_refuses(mail):
    mail.box.fail = [("drafts.send", HttpError(403, "insufficientPermissions"), False)]
    said = mail.do(WEDDING, "friendly", "yes")
    assert "not sent" in said and "permission" in said and "sent successfully" not in said and mail.a.draft.body


def test_success_needs_the_sent_label(mail):
    real = mail.box.perform

    def perform(path, a):
        out = real(path, a)
        return {**out, "labelIds": ["INBOX"]} if path == "messages.get" and a["id"] not in ("m1", "m2", "m3", "m4") else out
    mail.box.perform = perform
    assert "sent successfully" not in mail.do(WEDDING, "friendly", "yes")


def test_same_email_twice_is_announced(mail):
    mail.do(WEDDING, "friendly", "yes")
    assert "same email a few minutes ago" in mail.do(WEDDING, "friendly", "no") and len(mail.box.sent) == 1


def test_expired_login_while_sending(mail):
    mail.box.fail = [("drafts.send", HttpError(401), False)]
    assert "sent successfully" in mail.do(WEDDING, "friendly", "yes") and len(mail.box.sent) == 1 and mail.auth.logins == 1


# ------------------------------------------------------------ small tools
def test_fact_checks():
    assert facts("on 15 January at 5 pm") == facts("on fifteen january at five pm") and not facts("you may come, and we march on") - {"march"}
    assert invented("See you on Monday", "a meeting") == {"monday"} and not invented("Two of us are the first", "x")
    assert meaning_changed("for waiting function", "for wedding function") and not meaning_changed("tomorrow meeting", "tomorrow's meeting")


def test_parts():
    body = "Dear A,\n\nOne. Two.\n\nThree.\n\nRegards,\nB"
    assert remove_part(body, "last", "paragraph") == "Dear A,\n\nOne. Two.\n\nRegards,\nB" and remove_part(body, "first", "sentence").startswith("Dear A,\n\nTwo.")
    assert remove_part("Dear A,\n\nOne.\n\nRegards,\nB", "last", "paragraph") is None and "Four words are here.\n\nRegards" in add_sentence("Dear A,\n\nOne.\n\nRegards,\nB", "four words are here")


def test_templates_do_not_lose_details():
    assert EmailWriter.template("inviting to my wedding on 15 january", "friendly") is None and EmailWriter.template("about the project", "formal") is None


def test_reply_gets_the_same_conversation(mail):
    mail.do("read my latest email")
    said = mail.do("reply saying i will attend", "okay send it")
    assert "Your reply is ready" in said and len(mail.box.sent) == 1 and time.monotonic()
