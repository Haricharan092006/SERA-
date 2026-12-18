# Gmail in SERA AI: setup guide

## Start SERA without VS Code

1. Double-click `Start_Sera.bat` in the project folder. The dashboard opens and SERA starts.
2. The first start also puts an icon called **SERA AI** on your desktop. From then on, double-click only that icon.

- The **power button** at the top switches SERA off and on. Closing the browser page does not switch her off.
- When the dashboard shows **Speak now**, answer by voice, by typing, or with the buttons in the conversation.
- A **Setup** box appears only when the Groq key or the Gmail file is missing.
- If something fails, the messages of SERA are in `sera_run.log`, and those of the dashboard in `sera_dashboard.log`. `sera_run.log` contains your conversation, so do not submit it.
- If you move the project folder, double-click `Start_Sera.bat` once more to renew the icon.

Do the steps in order. You need about 20 minutes, once.

## Step 1. Put the files in your project

1. Close SERA (say "goodbye", or press Ctrl+C in the terminal).
2. Make a copy of your whole project folder, so that you can go back.
3. Unzip the download. Copy everything inside it into your project folder, the folder that holds `sera_assistant.py`. Choose **Replace the files**.
4. **Delete the old file `sera_gmail.py`.** The new folder `sera_gmail` replaces it.

You do not need to paste code anywhere. `sera_assistant.py` is already connected to the new Gmail folder.

Your folder then looks like this:

```
Sera_AI_UI_Wakeword_AutoStart\
    sera_assistant.py         new version, Gmail connected
    sera_browser.py           as in the last upgrade
    sera_whatsapp.py          as in the last upgrade
    app.py       as in the last upgrade
    frontend/index.html       as in the last upgrade
    sera_gmail\               NEW folder
        __init__.py
        gmail_auth.py         Google sign-in
        gmail_client.py       requests to Gmail
        gmail_read.py         reading
        gmail_search.py       spoken search to Gmail search
        gmail_contacts.py     finding people
        gmail_send.py         drafts and sending
        gmail_reply.py        reply, reply all, forward
        gmail_attachments.py  download and upload
        gmail_manage.py       star, archive, labels, Trash
        gmail_ai.py           summaries, translation, writing
        gmail_voice.py        what you can say
        gmail_writer.py       NEW: writes and changes emails
        gmail_session.py      NEW: remembers which email waits for your yes
        gmail_utils.py        errors and the log
    test_gmail.py             NEW, tests your real account
    test_gmail_offline.py     tests without any account
    test_email_writing.py     NEW, tests of the email conversation without any account
    test_email_chat.py        NEW, try the conversation by typing, with your real account
    credentials.json          you make this in step 3
    token.json                SERA makes this in step 4
    .env, sera_stocks.py, sera_logo_new.png, Vosk folder ...   keep yours
```

## Step 2. Install the packages

In VS Code open **Terminal > New Terminal** and run:

```powershell
python -m pip install --upgrade google-api-python-client google-auth-httplib2 google-auth-oauthlib
```

If you start SERA with `py`, write `py -m pip ...` instead, so that both use the same Python.

## Step 3. Get credentials.json from Google

Use the Google account whose mail SERA should read. Google sometimes renames buttons, so look for the nearest match.

1. Open https://console.cloud.google.com and sign in.
2. At the top, open the project list, choose **New project**, name it `SERA AI`, press **Create**, and select it.
3. In the search box type **Gmail API**, open it, press **Enable**.
4. Search for **Google People API**, open it, press **Enable**. SERA uses it to find contacts by name.
5. Open the menu (three lines) > **Google Auth platform** > **Branding** > **Get started**.
   - App name: `SERA AI`. User support email: your address. **Next**
   - Audience: **External**. **Next**
   - Contact information: your address. **Next**
   - Accept the policy, **Continue**, **Create**
6. Open **Audience**. Under **Test users** press **Add users**, type your own Gmail address, **Save**. Without this Google shows "access blocked".
7. Open **Clients** > **Create client**.
   - Application type: **Desktop app** (no other type works)
   - Name: `SERA laptop`. **Create**
8. Press **Download JSON**.
9. Rename the file to exactly `credentials.json` and move it into your project folder. If Windows hides file endings, turn on **View > Show > File name extensions** in File Explorer, so that it does not become `credentials.json.json`.

## Step 4. Sign in and test

```powershell
python test_gmail.py
```

1. A browser window opens. Choose your account.
2. Google says that it has not verified the app. That is normal, because the app is your own. Press **Continue**.
3. **Tick all the boxes**, then **Continue**. The browser says "Sera is connected to Gmail".
4. Go back to the terminal. The program asks two questions and runs 20 checks.

Four test emails go to your own address only, after you type `yes`. They are moved to Trash at the end, and your other emails are not changed. The result is also in `gmail_test_report.txt`.

| No. | Check | No. | Check |
|---|---|---|---|
| 1 | Authentication | 11 | Forward |
| 2 | Open Gmail | 12 | Mark unread and read |
| 3 | Read the latest email | 13 | Star and unstar |
| 4 | Read unread emails | 14 | Archive and undo |
| 5 | Search | 15 | Upload an attachment |
| 6 | Read emails of one sender | 16 | Create a label |
| 7 | Create a draft | 17 | Apply a label |
| 8 | Send a test email | 18 | Download an attachment |
| 9 | Reply | 19 | Recover from an expired login |
| 10 | Reply all | 20 | Recover from a network failure |

## Step 5. Use it

```powershell
python sera_assistant.py
```

Say "Hey Sera", then a command. You can also type the command in the dashboard.

**Read**
- Check my Gmail
- Read my latest email / Read my first unread email
- Open the mail from Rahul
- Next email / Previous email
- Who sent this email?
- Summarize this email
- Translate this email into Telugu
- What are the deadlines in this email?

**Search**
- Find emails from my college received last week
- Find unread emails about the project
- Find emails containing PDF attachments

**Write** (see "How SERA writes an email" below)
- Invite Rahul to my wedding through Gmail
- Send an email to Rahul about tomorrow's meeting
- Send a professional email to my professor requesting leave
- Send an email to Rahul saying exactly I will be late (your own words, no AI)
- Reply saying I will attend / Reply all saying thank you / Suggest a reply
- Forward this email to my professor

**Organize**
- Star this email / Mark it as unread / Archive it / Delete it / Undo
- Create a label called college in Gmail / Move this email to college
- Archive all read promotional emails (she says how many, then asks)

**Attachments**
- Download the latest assignment PDF
- Save the attachment to Documents / Open the attachment

**Overview**
- Summarize my inbox / Give me my daily email summary
- Show urgent emails / Find unanswered emails / What are my email deadlines?

**People**
- Save my professor's email as name at college dot edu

Short commands such as "star it" or "next" work for ten minutes after you used an email. At any question, say "cancel" to stop.

## How SERA writes an email

1. You say what the email is about: "Send an email to name at gmail dot com inviting them to a wedding function".
2. If a word was probably misheard, she asks: "Did you mean: wedding function?"
3. She asks for the tone: professional, friendly, funny, formal, emotional or casual. You can add a length: "Keep it short and formal".
4. She writes the complete email and reads it aloud. Dates, places and other facts that you did not say are not added. She tells you what is missing.
5. She asks: "Should I send it, edit it or save it as a draft?"

| Your answer | What happens |
|---|---|
| Yes / Okay / Yeah, send it / Go ahead / Confirm | The email is sent. She checks the Sent folder, then says it was successful. |
| Make it shorter / Make it more professional / Change the greeting / Rewrite it | She changes the text and reads it again. |
| Add that the wedding is on January 15 / Add the wedding date | She adds it. If you did not give the value, she asks. |
| Change the subject to Wedding Invitation / Remove the last paragraph | As said. |
| Undo | The last change is taken back. |
| Read the email again | She reads it again. |
| Add Priya in CC / Attach my project report | As said. |
| Save it as a draft | It goes to your Gmail drafts. |
| No / Cancel / Don't send | Nothing is sent. |
| Nothing | Nothing is sent, and the email stays ready for five minutes. Then say "yes" or "send it". |

If sending fails, say "try again". She first checks whether the email already went out, so it cannot be sent twice.

## If SERA does not hear you well

Speak after the terminal shows "Sera is listening..." or "SPEAK NOW". The terminal also shows what she understood and how sure she was.

At a yes or no question you can also press **Y** or **N** in the terminal, or type the answer in the dashboard. Longer answers are easier to hear: "yes, that's right" or "yes, send it".

Test only the microphone with `python test_voice.py`. It asks for five short words.

You can change these numbers at the top of `sera_assistant.py`, under "Easy settings":

| Setting | Now | Change it when |
|---|---|---|
| `LISTEN_PAUSE` | 0.9 | She cuts you off: use 1.3. She answers too late: use 0.7. |
| `ANSWER_TIME` | 20 | Seconds she waits for an answer to a question. |
| `DICTATION_PAUSE` | 1.6 | She cuts off long answers: use 2.2. |
| `LISTEN_START_TIMEOUT` | 4 | You need more time before you speak: use 6. |

For a demonstration, the safest way is to type the command in the dashboard.

## What SERA asks before

| Action | What happens |
|---|---|
| Send, reply, forward | She reads the address, subject, text and attachments, then waits for a clear yes. Silence means no. |
| A name that fits two people, or only sounds similar | She asks who you mean. |
| Many emails at once | She says the number and asks. |
| Spam, deleting a label | She asks. |
| Delete one email | It goes to Trash for 30 days. "Undo" brings it back. |
| Delete for ever | Turned off. See below. |

Downloaded files are never started by themselves. Programs such as `.exe` files are not saved at all. Instructions written inside an email are never carried out.

## Permissions

| Permission | Used for |
|---|---|
| `gmail.modify` | Read, send, label, archive, Trash. It cannot delete for ever. |
| `contacts.readonly`, `contacts.other.readonly` | Find "Rahul" in your contacts. You may refuse these two; SERA then uses names from earlier emails. |
| `https://mail.google.com/` | Only if you turn on deleting for ever. |

To turn on deleting for ever, add this line to `.env` and start SERA again. Google asks you to sign in once more. SERA then asks twice before each deletion.

```
SERA_GMAIL_PERMANENT_DELETE=yes
```

## Privacy

- For summaries, translations, sorting and AI writing, the text of those emails is sent to Groq, the AI service your project already uses. Reading aloud, searching and organizing do not use Groq.
- Your spoken answers to questions are sent as sound to Groq, where Whisper turns them into text, and to Google if that fails. Commands go to Google. `USE_WHISPER = False` in `sera_assistant.py` turns Whisper off.
- Do not submit or upload `credentials.json`, `token.json`, `.env`, `sera_run.log`, `voice_test` or `sera_chrome_profile` with your project. Anyone who has `token.json` can read your mail.
- To disconnect SERA, delete `token.json` and remove SERA AI at https://myaccount.google.com/connections

## If something goes wrong

| What you see or hear | What to do |
|---|---|
| "credentials.json is missing" | Step 3, points 7 to 9. Check the name and the folder. |
| "is not for a Desktop app" | Create a new client of the type Desktop app. |
| Browser: "Access blocked" | Step 3, point 6: add yourself as a test user. |
| "... API is not enabled" | Step 3, points 3 and 4. Wait five minutes, then try again. |
| "You did not tick the Gmail permission" | Run `python test_gmail.py` again and tick every box. |
| The browser asks you to sign in again every week | Normal while the Google project is in **Testing**. Sign in again. On the **Audience** page, **Publish app** removes the limit, if Google offers it to you. |
| "Google packages are not installed" | Step 2, with the same `python` or `py` that starts SERA. |
| "My AI is not available" | The reason follows, usually the Groq key in `.env`. She then uses a simple built-in text for invitations, leave, thanks and apologies, or lets you dictate. |
| Something else | Send me the text of the terminal and the file `sera_gmail.log`. The log holds no email text and no passwords. |

## Try the conversation by typing

```powershell
python test_email_chat.py
```

It first shows whether Groq and Gmail work. Then type commands and answers as if you were speaking. An email goes out only after your yes, so use your own address for the first try.

## Testing without your account

These tests use a pretend Gmail. Nothing real is read or sent.

```powershell
python -m pip install pytest
python -m pytest test_gmail_offline.py test_email_writing.py -q
```

## What has been tested, and what has not

Tested with a pretend Gmail: every feature in this guide, including lost connections, expired logins, two people with one name, dangerous attachments and emails that contain trick instructions. The WhatsApp, calculator, YouTube, browser and desktop commands were tested again with the new `sera_assistant.py`, also with stand-ins for Windows.

The writing was tested with a pretend AI that also made mistakes on purpose: invented dates, repeated instructions and broken answers.

Not tested: a real Google account, the real Groq AI, your microphone, and your Windows laptop. `test_gmail.py` and `test_email_chat.py` do that on your side.
