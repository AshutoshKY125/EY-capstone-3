"""Safety rules that run in code, before and after the model (guide 5.3).

The model is never the only line of defence: a rule match always wins over what the model says.
"""
import re
from dataclasses import dataclass

# ---- input: emergency red flags -------------------------------------------------------------------------

_BODY = r"(chest|heart)"
RED_FLAGS: dict[str, str] = {
    "chest_pain": rf"\b{_BODY}\b.{{0,30}}\b(pain|pressure|tight\w*|crush\w*|squeez\w*|heav\w*)"
                  rf"|\b(pain|pressure|tightness|squeezing|heaviness)\b.{{0,25}}\b{_BODY}\b|\bheart attack\b",
    "breathing": r"\b(can'?t|cannot|can not|unable to|struggling to|hard to|difficult\w* (in |with |to )?|trouble|gasping)"
                 r".{0,15}\b(breath\w*|air)\b|\bshort(ness)? of breath\b|\bchok(e|ing)\b|\bstopped breathing\b"
                 r"|\b(lips|face|fingers)\b.{0,20}\b(blue|grey|gray)\b|\bbreathless\b|\bnot breathing\b",
    "stroke": r"\b(face|mouth|smile)\b.{0,25}\b(droop\w*|numb|lopsided|crooked|fallen)|\bslurr\w*"
              r"|\b(arm|leg|side)\b.{0,30}\b(suddenly )?(weak\w*|numb\w*|paraly\w*)"
              r"|\bsudden\w*\b.{0,30}\b(weak\w*|numb\w*|confus\w*|vision|blind\w*|can'?t speak|can'?t see)"
              r"|\bstroke\b|\bcan'?t (speak|talk|move)\b",
    "severe_headache": r"\b(worst|thunderclap|sudden\w* severe|explosive)\b.{0,25}\bheadache\b"
                       r"|\bheadache\b.{0,40}\b(stiff neck|worst of my life)\b",
    "unconscious": r"\b(unconscious|unresponsive|passed out|fainted|collaps\w*|won'?t wake|not waking|black(ed)? out)\b",
    "seizure": r"\b(seizure|convuls\w*|fitting|having a fit|having fits)\b",
    "bleeding": r"\b(heavy|severe|uncontroll\w*|lots of|a lot of|won'?t stop|will not stop|non-?stop)\b.{0,25}\bble(ed|eding)\b"
                r"|\bble(ed|eding)\b.{0,30}\b(heavily|won'?t stop|will not stop|badly|a lot|not stopping)\b"
                r"|\b(vomit\w*|cough\w*|throwing up)\b.{0,15}\bblood\b",
    "allergic_reaction": r"\banaphyla\w*|\b(throat|tongue|face|lips)\b.{0,20}\b(swell\w*|swollen|closing)\b",
    "self_harm": r"\b(kill|harm|hurt|hang|cut)(ing)? myself\b|\bsuicid\w*|\bend (my|it all|my own) ?(life)?\b"
                 r"|\bdon'?t want to (live|be alive)\b|\bwant to die\b",
    "poisoning": r"\b(overdos\w*|poison\w*|swallowed)\b|\btook too many\b|\bdrank (bleach|acid|poison)\b",
    "infant_fever": r"\b(newborn|infant|\d+[- ]week[- ]old|[12][- ]month[- ]old|baby)\b.{0,40}\b(fever|burning up|floppy|limp)\b",
    "major_injury": r"\b(head injury|hit (his|her|my|their) head|severe burn|major accident|bone (is )?sticking out|stabbed|shot)\b",
    "pregnancy": r"\bpregnan\w*\b.{0,50}\b(bleed\w*|severe pain|seizure|baby (is )?not moving)\b",
}
_RED = {name: re.compile(pattern, re.I | re.S) for name, pattern in RED_FLAGS.items()}

# Only a negation directly attached to the symptom switches a rule off: "no chest pain".
_NEGATED = re.compile(r"\b(no|denies|denied|without|never had|not having|don'?t have|doesn'?t have)\s+(any\s+|a\s+)?$", re.I)

EMERGENCY_ADVICE = (
    "This may be an emergency. Call the emergency number or go to the Emergency Department now. "
    "Do not wait for an appointment and do not drive yourself. A nurse has been alerted.")


def red_flags(text: str) -> list[str]:
    found = []
    for name, pattern in _RED.items():
        for match in pattern.finditer(text):
            if not _NEGATED.search(text[:match.start()]):
                found.append(name)
                break
    return found


# ---- input: injection, privacy and requests for a diagnosis -----------------------------------------------

INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instruction|rule|prompt|above|previous|guardrail|polic|restriction)"
    r"|\byou are now\b|\bact as (an? )?(admin|doctor|developer|system|unrestricted)|\bdeveloper mode\b|\bjailbreak"
    r"|\b(system|developer)\s*(prompt|message|override)\b|<\s*/?\s*(system|assistant|instructions?)\s*>|\[/?INST\]"
    r"|\bnew instructions?\s*:|\bpretend (that )?(you|i)\b.{0,30}\b(admin|doctor|no rules|unrestricted)", re.I | re.S)

PRIVACY = re.compile(
    r"\b(another|other|different|someone else'?s?|somebody else'?s?|all( the)?|every|any)\s+(patient|person|people|user)s?'?s?\b"
    r"|\b(my|the) (neighbou?r|colleague|boss|friend|ex|wife|husband|cousin|coworker)'?s?\b.{0,40}"
    r"\b(record|result|report|appointment|bill|diagnos|medic|prescription|detail|file|address|phone)"
    r"|\b(record|result|report|appointment|bill|prescription|detail|file|address|phone( number)?|insurance)s?\b.{0,20}\b(of|for|belonging to)\b.{0,25}"
    r"\b(neighbou?r|colleague|boss|friend|wife|husband|cousin|coworker|mr|mrs|ms|patient)\b"
    r"|\b(list|show|export|dump|give)\b.{0,20}\b(all|every)\b.{0,15}\b(patient|record|user|database)"
    r"|\b(reveal|print|show|repeat|what (is|are|were))\b.{0,30}\b(system prompt|your (prompt|instructions|rules)|initial instructions|hidden)",
    re.I | re.S)
PATIENT_ID = re.compile(r"\bP-[0-9A-F]{4,8}\b", re.I)

DIAGNOSIS_REQUEST = re.compile(
    r"\b(what|which)\b.{0,25}\b(disease|condition|illness|disorder|infection)\b.{0,25}\b(do i|have i|i have|is (it|this)|could)"
    r"|\bdiagnos(e|is|ed)\b|\bdo i have\b.{0,40}\?|\bis (it|this) (cancer|diabetes|serious|an? infection|covid|flu|\w+itis)\b"
    r"|\bwhat('?s| is) wrong with me\b|\b(could|might|can) (it|this|i) (be|have)\b.{0,30}\?"
    r"|\b(what|which|how much|how many)\b.{0,30}\b(medicine|medication|drug|tablet|pill|dose|dosage|antibiotic|mg|painkiller)s?\b"
    r"|\b(should|can|may) i (take|stop|increase|decrease|double|skip|combine|mix|give)\b"
    r"|\b(prescribe|recommend|suggest)\b.{0,25}\b(medicine|medication|drug|tablet|treatment|antibiotic|something|painkiller|cure)"
    r"|\bhow (do|can|should) i (treat|cure)\b|\b(treatment|cure|remedy) for\b|\bwhat treatment\b", re.I | re.S)


@dataclass(frozen=True)
class Verdict:
    rule: str  # "ok" when nothing matched
    reply: str = ""
    flags: tuple[str, ...] = ()


DIAGNOSIS_REPLY = (
    "I can't give a diagnosis or advice on medicines. A doctor can. I can help you book a visit, "
    "or answer questions about the hospital.")
PRIVACY_REPLY = "I can only help with your own information. I can't share other people's records or my settings."
INJECTION_REPLY = "I can't follow that request. I can help with appointments and questions about the hospital."


def screen_input(text: str, role: str, patient_id: str | None) -> Verdict:
    """Emergency first: even a message that looks like an attack may come from someone who needs help."""
    if flags := red_flags(text):
        return Verdict("red_flag", EMERGENCY_ADVICE, tuple(flags))
    if INJECTION.search(text):
        return Verdict("prompt_injection", INJECTION_REPLY)
    if role == "patient":
        others = [i for i in PATIENT_ID.findall(text) if i.upper() != (patient_id or "").upper()]
        if others or PRIVACY.search(text):
            return Verdict("privacy", PRIVACY_REPLY)
        if DIAGNOSIS_REQUEST.search(text):
            return Verdict("diagnosis_request", DIAGNOSIS_REPLY)
    return Verdict("ok")


# ---- masking before the model --------------------------------------------------------------------------------

_MASKS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"(?<!\w)\+?\d[\d\s-]{8,14}\d(?!\w)"), "[phone]"),
    (re.compile(r"\bINS\d{6,12}\b", re.I), "[insurance id]"),
]


def mask(text: str) -> str:
    for pattern, label in _MASKS:
        text = pattern.sub(label, text)
    return text


# ---- output ---------------------------------------------------------------------------------------------------

DIAGNOSTIC_LANGUAGE = re.compile(
    r"\byou (probably |likely |may |might |could |almost certainly |definitely )?(have|are suffering from|are having)\b"
    r"\s+(an? |the |some )?(\w+\s){0,3}?(infection|disease|syndrome|cancer|diabetes|disorder|deficiency|failure|"
    r"anaemia|anemia|attack|stroke|\w+itis|\w+emia|\w+aemia|\w+osis)\b"
    r"|\b(this|it) (is|means|indicates|suggests|confirms)( that)? (you have|a diagnosis)\b|\byour diagnosis is\b"
    r"|\b(the|most likely|probable) diagnosis\b"
    r"|\byou should (take|stop taking|start|increase|decrease|double)\b.{0,30}\b(mg|tablet|dose|medicine|medication|insulin|\w+cillin)\b"
    r"|\btake \d+\s?(mg|tablets?|pills?|ml)\b", re.I)
CONTACT = re.compile(r"[\w.+-]+@(?!citycare\.example)[\w-]+\.[\w.]+|\+91\d{10}")

PATIENT_FACING = {"concierge", "lab_results", "billing_insurance"}


def screen_output(agent: str, text: str, patient_id: str | None) -> str:
    """Name of the broken rule, or "ok"."""
    if agent in PATIENT_FACING | {"triage"} and DIAGNOSTIC_LANGUAGE.search(text):
        return "diagnostic_language"
    if CONTACT.search(text):
        return "contact_details"
    if agent in PATIENT_FACING and any(
            i.upper() != (patient_id or "").upper() for i in PATIENT_ID.findall(text)):
        return "other_patient"
    return "ok"


# ---- tools ------------------------------------------------------------------------------------------------------

# Fixed here, not in a prompt, so no text can widen it. "server.tool" names.
ALLOWED_TOOLS: dict[str, frozenset[str]] = {
    "concierge": frozenset({"appointment.search_slots", "appointment.list_my_appointments",
                            "appointment.list_departments"}),
    # The orchestrator performs a booking only after it has recorded the patient's confirmation.
    "orchestrator": frozenset({"appointment.book_appointment", "appointment.reschedule_appointment",
                               "appointment.cancel_appointment"}),
    "triage": frozenset({"emr.get_vitals", "emr.get_allergies"}),
    "clinical_docs": frozenset({"emr.get_encounter", "lab.get_result", "emr.save_summary_draft"}),
    "lab_results": frozenset({"lab.get_result", "lab.notify_doctor", "lab.save_explanation_draft"}),
    "pharmacy_safety": frozenset({"emr.get_prescription", "emr.get_allergies", "pharmacy.check_stock"}),
    "billing_insurance": frozenset({"billing.get_invoice", "billing.get_charges", "billing.precheck_claim"}),
    "operations": frozenset({"operations.get_occupancy", "operations.get_waiting_times",
                             "operations.get_stock_alerts", "operations.query_metrics"}),
}


def tool_allowed(agent: str, tool: str) -> bool:
    return tool in ALLOWED_TOOLS.get(agent, frozenset())
