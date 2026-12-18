"""WhatsApp Desktop for SERA AI: the visible Windows app, controlled by voice.

wa_window   finds the window, reads its controls, clicks and types
wa_screen   understands what is on the screen (repair LABELS here when WhatsApp changes)
wa_desktop  actions, each with a check of the result
wa_ai       replies, corrections, summaries
wa_voice    commands and questions
"""
from .wa_screen import WhatsAppError
from .wa_voice import WhatsAppAssistant

__all__ = ["WhatsAppAssistant", "WhatsAppError"]
