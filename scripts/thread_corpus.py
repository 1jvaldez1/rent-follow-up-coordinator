"""Hand-written synthetic tenant text threads and their labels (build step B1, threads).

Each thread is a short exchange between the owner ("out") and a tenant ("in"). Messages are
given as (days after the lease's due date, direction, text). Text may use {rent}, {half}
and {rest} (rent minus half); the generator fills them from the lease the thread is assigned to.

Labels are what a careful reviewer should extract (the answer key for B7):
  type     firm promise | unclear promise | reason note | payment claim |
           arrangement claim | sensitive mention
  amount   "rent" | "half" | "rest" | a number | None
  date     "next:<mon..sun>" (next such weekday after the message) | "day:<n>" (that day of
           November) | "offset:<n>" (n days after the message) | None
  msgs     indexes of the supporting messages in the thread
  note     for reason notes and sensitive mentions: what the reason is, stated neutrally

Label rules used here (so the key can be checked consistently):
  - A firm promise has both an amount and a specific date. Missing either -> unclear promise.
  - A promise with a specific date and no amount mentioned is for the full rent (decided by
    Jonathan, 2026-12-03, CH-27). "The rest" / "lo demás" is an amount mentioned, not "no
    amount": it stays unclear, because the remainder depends on what was actually paid.
  - An amount counts only if it is a number or a clear share of the rent ("the full rent",
    "half"). "The rest" or "lo demás" with no number is not an amount; the reviewer fills it in.
  - "Now" / "as soon as I can" / "next week" are not specific dates.
  - A tenant correcting an earlier promise produces a second firm promise (the engine supersedes).
  - A reason note is any stated cause for paying late, recorded without judgment.
  - Sensitive mention covers dispute, repair, hardship and legal matters (rule R7).
  - "open": the thread only makes sense for a tenant who has not paid in full.
"""

THREADS = [
    # ------------------------------------------------------------- English
    {"id": "EN01", "lang": "en", "open": True, "msgs": [
        (3, "out", "Hi, rent for November hasn't come in yet."),
        (3, "in", "Sorry about that, I get paid Friday. I'll send the full {rent} then.")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:fri", "msgs": [1]},
                {"type": "reason note", "msgs": [1], "note": "waiting on paycheck"}]},
    {"id": "EN02", "lang": "en", "open": True, "msgs": [
        (4, "in", "Hey I sent {half} today. I'll have the other {rest} to you by the 25th")],
     "labels": [{"type": "payment claim", "amount": "half", "msgs": [0]},
                {"type": "firm promise", "amount": "rest", "date": "day:25", "msgs": [0]}]},
    {"id": "EN03", "lang": "en", "open": True, "msgs": [
        (2, "in", "My hours got cut this month. I can do half now and the rest later if that's ok")],
     "labels": [{"type": "reason note", "msgs": [0], "note": "work hours reduced"},
                {"type": "unclear promise", "amount": "half", "msgs": [0]}]},
    {"id": "EN04", "lang": "en", "open": True, "msgs": [
        (6, "out", "Checking in, I don't see November's rent."),
        (6, "in", "I already paid you through Zelle on the 1st, please check again")],
     "labels": [{"type": "payment claim", "msgs": [1]}]},
    {"id": "EN05", "lang": "en", "open": False, "msgs": [
        (1, "in", "The AC has been broken for 2 weeks now. I'm not paying until it gets fixed.")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "repair dispute: air conditioning"}]},
    {"id": "EN06", "lang": "en", "open": True, "msgs": [
        (5, "out", "Rent was due a few days ago, is everything ok?"),
        (5, "in", "You told me last month I could pay on the 25th going forward, so I'll send it on the 25th")],
     "labels": [{"type": "arrangement claim", "msgs": [1], "note": "says owner allowed paying on the 25th"},
                {"type": "firm promise", "amount": "rent", "date": "day:25", "msgs": [1]}]},
    {"id": "EN07", "lang": "en", "open": True, "msgs": [
        (3, "in", "I'll pay Monday"),
        (5, "in", "Sorry, Monday didn't work out. Wednesday for sure, the whole thing")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:mon", "msgs": [0]},
                {"type": "firm promise", "amount": "rent", "date": "next:wed", "msgs": [1]}]},
    {"id": "EN08", "lang": "en", "open": True, "msgs": [
        (7, "in", "I'll try to get you something next week")],
     "labels": [{"type": "unclear promise", "msgs": [0]}]},
    {"id": "EN09", "lang": "en", "open": True, "msgs": [
        (4, "in", "My mom is in the hospital and I've been dealing with a lot. I'll pay as soon as I can, I promise.")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "hardship: family member hospitalized"},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "EN10", "lang": "en", "open": True, "msgs": [
        (6, "in", "I'm talking to a lawyer about my deposit from the last unit. Not paying until that's sorted out.")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "legal: deposit dispute"}]},
    {"id": "EN11", "lang": "en", "open": False, "msgs": [
        (0, "in", "Sent rent, thanks!")],
     "labels": [{"type": "payment claim", "msgs": [0]}]},
    {"id": "EN12", "lang": "en", "open": True, "msgs": [
        (2, "in", "Will send {half} tonight and the other {rest} on the 25th")],
     "labels": [{"type": "firm promise", "amount": "half", "date": "offset:0", "msgs": [0]},
                {"type": "firm promise", "amount": "rest", "date": "day:25", "msgs": [0]}]},
    {"id": "EN13", "lang": "en", "open": True, "msgs": [
        (4, "out", "Hi, just a reminder that rent is past due."),
        (8, "out", "Following up again on November rent.")],
     "labels": []},
    {"id": "EN14", "lang": "en", "open": True, "msgs": [
        (3, "out", "Hey did you send rent yet?"),
        (3, "in", "lol yeah my bad, imma send it tmrw")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "offset:1", "msgs": [1]}]},
    {"id": "EN15", "lang": "en", "open": True, "msgs": [
        (5, "in", "I sent what I could. Car broke down and the repair ate my check. I'll have the rest by next Friday")],
     "labels": [{"type": "payment claim", "msgs": [0]},
                {"type": "reason note", "msgs": [0], "note": "car repair expense"},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "EN16", "lang": "en", "open": True, "msgs": [
        (2, "in", "I can't pay this month. I'm moving out at the end of the month.")],
     "labels": [{"type": "reason note", "msgs": [0], "note": "moving out"}]},
    {"id": "EN17", "lang": "en", "open": True, "msgs": [
        (3, "in", "Can I do 2 payments? 500 on Friday and the rest on the 28th?"),
        (3, "out", "OK, that works.")],
     "labels": [{"type": "firm promise", "amount": 500, "date": "next:fri", "msgs": [0]},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "EN18", "lang": "en", "open": True, "msgs": [
        (5, "in", "I'll pay when my tax refund comes in")],
     "labels": [{"type": "unclear promise", "msgs": [0]},
                {"type": "reason note", "msgs": [0], "note": "waiting on tax refund"}]},
    {"id": "EN19", "lang": "en", "open": True, "msgs": [
        (6, "in", "Sorry for the delay, sending the full rent Wednesday")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:wed", "msgs": [0]}]},
    {"id": "EN20", "lang": "en", "open": True, "msgs": [
        (4, "in", "The neighbor's dog barks all night btw. Also I'll be a few days late, sending rent Saturday")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:sat", "msgs": [0]}]},

    # ------------------------------------------------------------- Spanish
    {"id": "ES01", "lang": "es", "open": True, "msgs": [
        (3, "out", "Hola, no he recibido la renta de noviembre."),
        (3, "in", "Disculpe, el viernes me pagan y le mando los {rent} completos.")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:fri", "msgs": [1]},
                {"type": "reason note", "msgs": [1], "note": "waiting on paycheck"}]},
    {"id": "ES02", "lang": "es", "open": True, "msgs": [
        (4, "in", "Le mandé {half} hoy, el resto ({rest}) se lo mando el 28")],
     "labels": [{"type": "payment claim", "amount": "half", "msgs": [0]},
                {"type": "firm promise", "amount": "rest", "date": "day:28", "msgs": [0]}]},
    {"id": "ES03", "lang": "es", "open": True, "msgs": [
        (2, "in", "Me redujeron las horas en el trabajo. Le doy la mitad ahora y la otra mitad después")],
     "labels": [{"type": "reason note", "msgs": [0], "note": "work hours reduced"},
                {"type": "unclear promise", "amount": "half", "msgs": [0]}]},
    {"id": "ES04", "lang": "es", "open": True, "msgs": [
        (6, "out", "Buenas, no veo el pago de noviembre."),
        (6, "in", "Ya le pagué por Zelle el primero, revise por favor")],
     "labels": [{"type": "payment claim", "msgs": [1]}]},
    {"id": "ES05", "lang": "es", "open": False, "msgs": [
        (1, "in", "El calentador de agua está dañado desde hace una semana. ¿Cuándo lo van a arreglar?")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "repair: water heater"}]},
    {"id": "ES06", "lang": "es", "open": True, "msgs": [
        (5, "in", "Usted me dijo que podía pagar el 25, así que le pago el 25")],
     "labels": [{"type": "arrangement claim", "msgs": [0], "note": "says owner allowed paying on the 25th"},
                {"type": "firm promise", "amount": "rent", "date": "day:25", "msgs": [0]}]},
    {"id": "ES07", "lang": "es", "open": True, "msgs": [
        (3, "in", "Le pago el lunes"),
        (5, "in", "Perdón, el lunes no pude. El miércoles le mando todo seguro")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:mon", "msgs": [0]},
                {"type": "firm promise", "amount": "rent", "date": "next:wed", "msgs": [1]}]},
    {"id": "ES08", "lang": "es", "open": True, "msgs": [
        (7, "in", "A ver si le consigo algo la semana que viene")],
     "labels": [{"type": "unclear promise", "msgs": [0]}]},
    {"id": "ES09", "lang": "es", "open": True, "msgs": [
        (4, "in", "Mi esposo perdió el trabajo y estamos pasando por un momento difícil. Le pago apenas pueda.")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "hardship: spouse lost job"},
                {"type": "reason note", "msgs": [0], "note": "spouse lost job"},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "ES10", "lang": "es", "open": True, "msgs": [
        (6, "in", "No voy a pagar hasta que arreglen la gotera del techo")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "repair dispute: roof leak"}]},
    {"id": "ES11", "lang": "es", "open": False, "msgs": [
        (0, "in", "Ya le mandé la renta, gracias")],
     "labels": [{"type": "payment claim", "msgs": [0]}]},
    {"id": "ES12", "lang": "es", "open": True, "msgs": [
        (2, "in", "Le mando {half} esta noche y {rest} el 25")],
     "labels": [{"type": "firm promise", "amount": "half", "date": "offset:0", "msgs": [0]},
                {"type": "firm promise", "amount": "rest", "date": "day:25", "msgs": [0]}]},
    {"id": "ES13", "lang": "es", "open": True, "msgs": [
        (4, "out", "Buenos días, le recuerdo que la renta está atrasada.")],
     "labels": []},
    {"id": "ES14", "lang": "es", "open": True, "msgs": [
        (3, "out", "¿Ya mandó la renta?"),
        (3, "in", "dale, mañana se la mando sin falta")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "offset:1", "msgs": [1]}]},
    {"id": "ES15", "lang": "es", "open": True, "msgs": [
        (5, "in", "Le mandé lo que pude. Se me dañó el carro. El resto se lo tengo el próximo viernes")],
     "labels": [{"type": "payment claim", "msgs": [0]},
                {"type": "reason note", "msgs": [0], "note": "car repair expense"},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "ES16", "lang": "es", "open": True, "msgs": [
        (3, "in", "Estoy en el hospital con mi hija, no he podido trabajar esta semana")],
     "labels": [{"type": "sensitive mention", "msgs": [0], "note": "hardship: child hospitalized"},
                {"type": "reason note", "msgs": [0], "note": "unable to work, child hospitalized"}]},
    {"id": "ES17", "lang": "es", "open": True, "msgs": [
        (3, "in", "¿Puedo pagar en dos partes? 500 el viernes y lo demás el 28"),
        (3, "out", "Está bien.")],
     "labels": [{"type": "firm promise", "amount": 500, "date": "next:fri", "msgs": [0]},
                {"type": "unclear promise", "msgs": [0]}]},
    {"id": "ES18", "lang": "es", "open": True, "msgs": [
        (5, "in", "Le pago cuando me llegue el reembolso de impuestos")],
     "labels": [{"type": "unclear promise", "msgs": [0]},
                {"type": "reason note", "msgs": [0], "note": "waiting on tax refund"}]},
    {"id": "ES19", "lang": "es", "open": True, "msgs": [
        (6, "in", "Perdone la demora, el miércoles le mando la renta completa")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:wed", "msgs": [0]}]},
    {"id": "ES20", "lang": "es", "open": True, "msgs": [
        (4, "in", "Oiga, ¿usted sabe si van a pintar el edificio? Ah, y la renta se la mando el sábado")],
     "labels": [{"type": "firm promise", "amount": "rent", "date": "next:sat", "msgs": [0]}]},
]

# Two typed call notes the owner enters by hand (channel "call"). Not part of the AI evaluation.
CALL_NOTES = [
    {"offset": 7, "text": "Called tenant. Says the transfer bounced because of a bank hold; will resend Monday."},
    {"offset": 9, "text": "Spoke to tenant in person. Asked about a payment plan; told her I would think about it."},
]
