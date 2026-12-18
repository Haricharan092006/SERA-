# WhatsApp Desktop in SERA AI

SERA uses the normal WhatsApp app for Windows, visibly on your screen. You need WhatsApp from the Microsoft Store, linked to your phone.

## 1. Check it on your computer first

```powershell
python test_whatsapp.py
```

It runs 11 checks: open, chats, unread, open a chat, read, send, file, call buttons, voice call, video call. It asks before it sends or calls anything. For messages use your own chat ("Message yourself"). Do not touch the mouse while it works.

The result is in `whatsapp_report.txt`. Names, numbers and messages are replaced by xxx there. If a check says FAIL, send that file.

## 2. What you can say

**Open:** Open WhatsApp / WhatsApp status / Minimize WhatsApp / Close WhatsApp

**Chats:** Open Rahul's chat / Open my college project group / Show my recent chats

**Read:** Read my unread messages / Tell me who messaged me / Read the messages from Rahul / Read the last five messages from Priya / Read all unread group messages / Summarize the chat with Rahul

**Send:** Tell Rahul that I will reach in ten minutes / Send Priya a message saying happy birthday / Send a message to the project group that the meeting starts at 10 AM

**Reply:** Reply to Rahul / Reply saying I'll call him later / Reply professionally

**While she asks "Should I send it?":** Yes, send it / Make it shorter / Make it friendly / Change it to ... / Cancel

**Calls:** Call Rahul on WhatsApp / Video call Priya / Mute my microphone / Turn off my camera / Call status / Hang up

**Files:** Share my project report with Rahul / Download the last PDF from Rahul on WhatsApp / Open the file

**Voice messages:** Send a voice message to Rahul (you speak) / Send Rahul a voice message saying ... (SERA's voice, as a sound file) / Play the last voice message from Rahul / Transcribe the voice message from Rahul

**Search:** Find messages containing assignment

**News:** Watch my WhatsApp / Stop watching WhatsApp. Then also: Answer / Decline

**Names:** "Call my father" asks once under which name he is saved, and remembers it.

Commands such as "reply" or "read it" go to WhatsApp or Gmail, whichever you used last.

## 3. What she always does

- She asks before every message, file, voice message and call. Silence means no.
- Directly before sending she checks again that the right chat is open.
- If two chats fit, or a name only sounds similar, she asks.
- She says "sent" only when the message is visible in the chat. If that is unclear, she does not send again.
- She stops when another window is in front of WhatsApp.
- Text inside messages is never treated as a command.

To skip the question for some chats, put their exact names into `.env`:

```
SERA_WHATSAPP_TRUSTED=Rahul Sharma, Priya
```

## 4. What is not possible

- Reading a chat opens it, so WhatsApp marks it as read. Say "only the previews" to avoid that.
- She sees only messages that WhatsApp has loaded on this computer, not the whole history.
- Messages cannot be scheduled for later.
- New messages and calls are announced only while WhatsApp is open and SERA is not busy.
- While SERA works in WhatsApp, the mouse and keyboard are in use.

## 5. Privacy

Dictated messages (for grammar), chats that you want summarized or answered with AI, and voice messages that you want transcribed are sent to Groq. Reading aloud, opening chats, files and calls do not use Groq.

## 6. When WhatsApp changes

WhatsApp changes its app often. All names of buttons are in one list, `LABELS`, at the top of `sera_whatsapp_desktop\wa_screen.py`. Run `test_whatsapp.py` again to see which one changed.

The old WhatsApp Web functions still exist: say "open WhatsApp Web".
