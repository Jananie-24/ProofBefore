"""Explainable English-language rules for discovery interviews."""
import re
from collections import Counter

CATEGORIES = {
    "problem": ("Problem existence", "Tell me about the last time you ran into this problem. What happened?"),
    "frequency": ("Frequency", "How many times did this happen in the last week or month?"),
    "severity": ("Severity", "What did that incident cost you in time, money, or missed commitments?"),
    "alternatives": ("Current alternatives", "What did you use the last time this happened?"),
    "behaviour": ("Customer behaviour", "Walk me through exactly what you did the last time."),
    "payment": ("Willingness to pay", "When did you last pay to solve this problem, and how much did you spend?"),
    "authority": ("Purchasing authority", "Who approved the last purchase like this, and what was the process?"),
}

EVIDENCE = {
    "problem": (r"\b(?:happened|ran into|experienced|missed|was late|got stranded|had this problem)\b",
                r"\b(?:never (?:happened|had this problem|missed)|hasn.t happened|didn.t have this problem)\b"),
    "frequency": (r"\b(?:every (?:day|week|month)|daily|weekly|(?:\d+|once|twice|three|four|five|six) times?|twice|once)\b",
                  r"\b(?:only once|rarely happens|never happens)\b"),
    "severity": (r"\b(?:missed (?:class|my|an?|work)|lost (?:\d+|an hour|half an hour)|was late|waited (?:for )?\d+|cost me)\b",
                 r"\b(?:no impact|didn.t affect me|didn.t matter|no disruption)\b"),
    "alternatives": (r"\b(?:used|use|checked|check|switched to|relied on|called|texted|asked|booked|took)\b",
                     r"\b(?:never used|didn.t try anything|don.t use anything|had no workaround)\b"),
    "behaviour": (r"\b(?:used|checked|set up|tracked|made|walked|texted|called|booked|took|switched)\b",
                  r"\b(?:did nothing|took no action|didn.t change anything)\b"),
    "payment": (r"\b(?:paid|spent|bought|purchased|subscribed)\b.*(?:[$£€₹]|\b\d+\b)",
                r"\b(?:never paid|didn.t pay|haven.t paid|wouldn.t pay|won.t pay|refused to pay)\b"),
    "authority": (r"\b(?:approved (?:the|our|my|it)|signed off|had final say|made the purchase decision)\b",
                  r"\b(?:couldn.t approve|didn.t have authority|wasn.t allowed to buy)\b"),
}
HYPOTHETICAL = r"\b(?:would|could imagine|might|if (?:you|i|we|it|there))\b"
PAST_CONTEXT = r"\b(?:last|yesterday|ago|previously|paid|spent|bought|happened|waited|missed|used)\b"
LEADING = r"(?:\b(?:don.t you (?:think|agree)|wouldn.t you|isn.t it true|surely|you.d (?:love|agree)|you agree)\b|\bright\s*\?)"
VAGUE = r"\b(?:sometimes|maybe|kind of|i guess|probably|pretty often|occasionally|sounds good|i think so)\b"
NEGATIVE = r"\b(?:never|didn.t|don.t|wouldn.t|won.t|no impact|rarely|refused|not useful)\b"
FOLLOWUP = r"\b(?:when|why|what|how|example|tell me|walk me)\b"
QUESTION = r"^(?:what|how|why|when|who|where|which|did|do|does|is|are|have|has|would|could|can|was|were)\b"


def matches(pattern, value):
    return re.search(pattern, value, re.IGNORECASE) is not None


def hypothetical_question(value):
    polite_prompt = r"^(?:would you (?:tell|describe|share|walk)|would you mind (?:telling|describing|sharing))\b"
    return matches(HYPOTHETICAL, value) and not matches(polite_prompt, value)


def suggest(project):
    customer = project["customer"]
    problem = project["problem"]
    statements = {
        "problem": f"{customer} have experienced this problem: {problem}",
        "frequency": f"{customer} encounter this problem repeatedly.",
        "severity": f"This problem has meaningful consequences for {customer}.",
        "alternatives": f"{customer} already use alternatives or workarounds.",
        "behaviour": f"{customer} take concrete action when the problem occurs.",
        "payment": f"{customer} have spent money to address this problem.",
        "authority": f"{customer} participate in real purchase decisions for solutions to this problem.",
    }
    return [{"category": key, "statement": statement} for key, statement in statements.items()]


def turns(transcript):
    result = []
    speaker = None
    for line in transcript.splitlines():
        match = re.match(r"\s*(Founder|Customer)\s*:\s*(.*)", line, re.I)
        if match:
            speaker, line = match[1].lower(), match[2]
        if line.strip():
            result.append((speaker, line.strip()))
    return result


def evidence_direction(category, value):
    positive, negative = EVIDENCE[category]
    if matches(HYPOTHETICAL, value):
        return None
    if matches(negative, value):
        return "contradict"
    if matches(r"\b(?:maybe|probably|might|never|didn.t|haven.t|don.t)\b", value):
        return None
    return "support" if matches(positive, value) else None


def analyse(transcript, assumptions):
    findings = []
    evidence = {assumption["id"]: [] for assumption in assumptions}
    seen = {assumption["id"]: set() for assumption in assumptions}
    conversation = turns(transcript)
    following_questions = {}
    next_founder = ""
    for index in range(len(conversation) - 1, -1, -1):
        speaker, line = conversation[index]
        if speaker == "founder":
            next_founder = line
        else:
            following_questions[index] = next_founder

    def finding(category, excerpt, explanation, assumption=None, kind="Reasonable inference", followup=None):
        default = CATEGORIES[assumption["category"]][1] if assumption else "Can you walk me through a specific recent example?"
        findings.append(dict(category=category, excerpt=excerpt, explanation=explanation,
                             assumption=assumption["statement"] if assumption else None,
                             kind=kind, followup=followup or default))

    def related(value, default="problem"):
        for key, pattern in (
            ("payment", r"\b(?:pay|paid|cost|spend|price)\b"),
            ("authority", r"\b(?:approv\w*|sign off|decision)\b"),
            ("frequency", r"\b(?:often|times|every|weekly)\b"),
            ("alternatives", r"\b(?:use[ds]?|alternatives?|workaround)\b"),
            ("severity", r"\b(?:impact|late|severity|missed)\b"),
        ):
            if matches(pattern, value):
                default = key
                break
        return next((a for a in assumptions if a["category"] == default), None)

    previous_question = ""
    for index, (speaker, value) in enumerate(conversation):
        if speaker == "founder":
            previous_question = value
            if "?" in value or matches(QUESTION, value):
                if matches(LEADING, value):
                    finding("Leading question", value, "The wording invites agreement and can hide disagreement.", related(value))
                if hypothetical_question(value):
                    finding("Hypothetical question", value, "A prediction about future behaviour does not establish what happened.", related(value))
        if speaker != "customer":
            continue
        next_founder = following_questions[index]
        opened_followup = matches(FOLLOWUP, next_founder) and not matches(LEADING, next_founder) and not hypothetical_question(next_founder)
        sentences = re.split(r"(?<=[.!?])\s+", value)
        if hypothetical_question(previous_question):
            sentences = [sentence for sentence in sentences if matches(PAST_CONTEXT, sentence)]
        signals = [(sentence, {key: direction for key in EVIDENCE
                               if (direction := evidence_direction(key, sentence))})
                   for sentence in sentences]
        if (matches(VAGUE, value) or matches(NEGATIVE, value) or any(signal for _, signal in signals)) and not opened_followup:
            finding("Missed follow-up opportunity", value, "The next founder turn does not clearly ask for an example or more detail.", related(value + " " + previous_question))
        if matches(NEGATIVE, value) and not opened_followup:
            finding("Potential confirmation bias", value, "This negative detail may warrant a closer look before moving on.", related(value + " " + previous_question))
        for assumption in assumptions:
            key = assumption["category"]
            for sentence, signal in signals:
                direction = signal.get(key)
                if direction and sentence not in seen[assumption["id"]]:
                    seen[assumption["id"]].add(sentence)
                    evidence[assumption["id"]].append(dict(direction=direction, excerpt=sentence))
                    explanation = (
                        "The customer describes a specific action, event, outcome or decision."
                        if direction == "support" else
                        "The customer reports an exception or gives a concrete reason to question this assumption."
                    )
                    finding("Behavioural evidence" if direction == "support" else "Counterevidence",
                            sentence, explanation, assumption, "Observed self-report")
    for assumption in assumptions:
        items = evidence[assumption["id"]]
        key = assumption["category"]
        if {item["direction"] for item in items} == {"support", "contradict"}:
            finding("Potential contradiction", next(i["excerpt"] for i in items if i["direction"] == "contradict"),
                    "Compare this with the supporting excerpt and clarify whether time period, situation or meaning changed.",
                    assumption)
        if not items:
            preceding = ""
            candidate = ""
            for role, line in conversation:
                if role == "founder":
                    preceding = line
                if role == "customer" and (
                    related(line) == assumption and key != "problem"
                    or preceding and related(preceding) == assumption
                ):
                    candidate = line
                    break
            finding("Insufficient evidence", candidate,
                    f"The transcript does not establish {CATEGORIES[key][0].lower()} through a concrete customer account.",
                    assumption, "Missing information")
    return dict(findings=findings, evidence=evidence)


def board(assumptions, interviews):
    analyses = [(interview, analyse(interview["transcript"], assumptions)) for interview in interviews]
    cards = []
    for assumption in assumptions:
        excerpts = []
        for interview, result in analyses:
            for item in result["evidence"][assumption["id"]]:
                excerpts.append({**item, "interview_id": interview["id"], "title": interview["title"]})
        directions = {item["direction"] for item in excerpts}
        status = {
            frozenset({"support"}): "Supported",
            frozenset({"contradict"}): "Contradicted",
            frozenset({"support", "contradict"}): "Mixed evidence",
        }.get(frozenset(directions), "Insufficient evidence" if interviews else "Untested")
        cards.append({**assumption, "status": status, "excerpts": excerpts,
                      "interview_count": len({item["interview_id"] for item in excerpts}),
                      "next_action": CATEGORIES[assumption["category"]][1]})
    covered = sum(bool(card["interview_count"]) for card in cards)
    return dict(cards=cards, covered=covered, total=len(cards),
                coverage=round(100 * covered / len(cards)) if cards else 0,
                statuses=dict(Counter(card["status"] for card in cards)))


def coach(question, assumptions, interviews, selected):
    dashboard = board(assumptions, interviews)
    cards = dashboard["cards"]
    if matches(r"\b(?:changed|compare|difference|first and second)\b", question):
        if len(interviews) < 2:
            return "Save two interviews before comparing how evidence coverage changed."
        first = board(assumptions, interviews[:1])
        second = board(assumptions, interviews[:2])
        changed = [f'{CATEGORIES[new["category"]][0]} moved from {old["status"].lower()} to {new["status"].lower()}.'
                   for old, new in zip(first["cards"], second["cards"]) if old["status"] != new["status"]]
        return (f'From “{interviews[0]["title"]}” to “{interviews[1]["title"]}”, cumulative coverage went from '
                f'{first["covered"]} to {second["covered"]} of {len(cards)} assumptions. '
                + (" ".join(changed) or "The evidence statuses stayed the same."))
    if matches(r"\b(?:pay|paid|purchase|spending|willingness)\b", question):
        payment = [item for card in cards if card["category"] == "payment" for item in card["excerpts"]
                   if not selected or item["interview_id"] == selected["id"]]
        if not payment:
            return "There is insufficient evidence of actual payment in this scope. Ask when they last paid and how much."
        return " ".join(f'“{item["excerpt"]}” ({item["title"]}, {item["direction"]}).' for item in payment[:4])
    if matches(r"\b(?:leading|miss(?:ed)?|next|follow.up)\b", question):
        if not selected:
            return "Save an interview to review leading questions and follow-ups."
        findings = analyse(selected["transcript"], assumptions)["findings"]
        wanted = ["Leading question"] if matches(r"\bleading\b", question) else [
            "Missed follow-up opportunity", "Insufficient evidence"]
        results = [item for item in findings if item["category"] in wanted]
        if not results:
            return f'In “{selected["title"]}”, the rules did not flag a matching finding.'
        return f'In “{selected["title"]}”: ' + " ".join(
            (f'“{item["excerpt"]}” — ' if item["excerpt"] else "")
            + f'{item["explanation"]} Try asking: {item["followup"]}' for item in results[:3])
    if matches(r"\b(?:untested|validate[ds]?|coverage|assumptions|insufficient)\b", question):
        gaps = [card["statement"] for card in cards if not card["interview_count"]]
        return (f'{dashboard["covered"]} of {dashboard["total"]} assumptions have relevant evidence. '
                "Coverage measures evidence gathered. "
                + ("Still lacking evidence: " + " ".join(gaps[:5]) if gaps else "Review each status for support and counterevidence."))
    return "I can review missed follow-ups, leading questions, actual payments, untested assumptions, and changes between the first two interviews."
