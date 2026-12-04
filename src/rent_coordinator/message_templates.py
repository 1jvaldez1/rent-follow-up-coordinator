"""The message templates drafts are filled from (control C9).

Every tenant gets the same wording for the same situation (NFR-11), in English or Spanish.
The Spanish text is a reviewed equivalent of the English, not a translation made at run time.
No template mentions late fees, notices, courts, lawyers or eviction (NFR-12): anything of that
kind is the owner's to write, by editing a draft himself (the edit is recorded).

Drafts are filled by code, not by the GenAI service (CH-28): the only things that change from
tenant to tenant are the amounts and dates, which come from the case record.

Changing any wording means a new TEMPLATE_VERSION and a new review. Each draft records the
version it was filled from.
"""

from __future__ import annotations

TEMPLATE_VERSION = "templates-v1"

# Who reviewed the wording, and whether the owner has approved it. Filled in by hand, not by code.
REVIEW = {
    "spanish_reviewed_by": None,     # Jonathan: check the Spanish reads naturally for the tenants
    "owner_approved_by": None,       # John: approve at the B9 walkthrough
    "owner_approved_on": None,
}

KINDS = ("late_reminder", "promise_reminder", "clarifying_question")

TEMPLATES = {
    "late_reminder": {
        "en": "Hi, this is a reminder that {balance} is still due for {month} rent. "
              "Please let me know when you can pay. Thank you.",
        "es": "Hola, le recuerdo que todavía quedan {balance} pendientes de la renta de {month}. "
              "Por favor, avíseme cuándo puede pagar. Gracias.",
    },
    "promise_reminder": {
        "en": "Hi, following up on the {amount} you said you would send on {date}. "
              "Please let me know once it is sent. Thank you.",
        "es": "Hola, le escribo por los {amount} que me dijo que mandaría el {date}. "
              "Por favor, avíseme cuando lo mande. Gracias.",
    },
    "clarifying_question": {
        "en": "Hi, thanks for your message. Could you tell me the date and the amount you plan "
              "to pay toward the {balance} balance? Thank you.",
        "es": "Hola, gracias por su mensaje. ¿Me puede decir la fecha y la cantidad que piensa "
              "pagar del saldo de {balance}? Gracias.",
    },
}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
           "septiembre", "octubre", "noviembre", "diciembre"],
}
WEEKDAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
}

# Words no template may contain (NFR-12). Checked by a test, in both languages.
LEGAL_WORDS = ("evict", "notice", "court", "lawyer", "attorney", "legal", "lawsuit", "late fee", "penalty",
               "desalojo", "desaloj", "aviso", "corte", "tribunal", "abogado", "demanda", "multa", "recargo")

MAX_LENGTH = 320          # NFR-07: drafts are plain language and 320 characters or fewer
