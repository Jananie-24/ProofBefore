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

DURATION = r"(?:\d+(?:\.\d+)?|half an?|an?|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|forty[- ]five|sixty)"
TIME_SPAN = rf"\b{DURATION}\s*(?:-\s*)?(?:hours?|minutes?|hrs?|mins?)\b"
WAIT_TIME = rf"\b(?:waited|had to wait|was waiting)\b[^.!?;]{{0,60}}?{TIME_SPAN}|\bspent\s+{TIME_SPAN}\s+waiting\b"
MISSED_CLASS = r"\bmissed\s+(?:(?:my|a|the|first|morning|\d+|one|two|three|several)\s+){0,3}(?:class(?:es)?|lecture(?:s)?|lab(?:s)?)\b"
TRAVEL_DELAY = rf"\b(?:bus|shuttle|train|ride)\b[^.!?;]{{0,30}}\b(?:was (?:{TIME_SPAN}\s+)?late|never (?:came|arrived)|didn.t (?:come|arrive|show up))\b"

EVIDENCE = {
    "problem": (rf"\b(?:happened|ran into|experienced|missed|was late|got stranded|had this problem)\b|{WAIT_TIME}|{TRAVEL_DELAY}",
                r"\b(?:never (?:happened|had this problem|missed)|hasn.t happened|didn.t have this problem)\b"),
    "frequency": (r"\b(?:every (?:day|week|month)|daily|weekly|(?:\d+|once|twice|three|four|five|six) times?|twice|once)\b",
                  r"\b(?:only once|rarely happens|never happens)\b"),
    "severity": (rf"{WAIT_TIME}|{MISSED_CLASS}|\b(?:missed (?:my|an?|work)|lost (?:\d+|an hour|half an hour)|was late|cost me)\b",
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
PAST_CONTEXT = r"\b(?:last|yesterday|ago|previously|paid|spent|bought|happened|waited|had to wait|was waiting|missed|used)\b"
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
    if category == "problem" and matches(TRAVEL_DELAY, value) and not matches(r"\b(?:maybe|probably|might)\b", value):
        return "support"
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
        # Keep contrasting facts separate so a negative clause about one
        # topic does not erase a concrete account in the other clause.
        sentences = re.split(r"(?<=[.!?;])\s+|,\s+(?:but|yet)\s+|\s+(?:but|yet)\s+(?=I\b|it\b|they\b)", value, flags=re.I)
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


COACH_TOPICS = {
    "problem": ("what happened", "Can you walk me through one specific time this happened?"),
    "frequency": ("how often it happens", "How many times did this happen last week?"),
    "severity": ("how it affected them", "What did that incident cost you in time, money, or missed commitments?"),
    "alternatives": ("what they tried instead", "What did you try when it happened?"),
    "behaviour": ("what they did", "What did you do when it happened?"),
    "payment": ("whether they paid", "When did you last pay to solve this, and how much?"),
    "authority": ("who made the purchase decision", "Who approved the last purchase like this?"),
}


def topic_states(assumptions, result):
    states = {key: set() for key in COACH_TOPICS if any(a["category"] == key for a in assumptions)}
    for assumption in assumptions:
        states[assumption["category"]].update(item["direction"] for item in result["evidence"][assumption["id"]])
    return states


def short_unique_excerpts(items):
    excerpts = {}
    for item in items:
        text = item["excerpt"].strip()
        if 0 < len(text) <= 130:
            key = re.sub(r"[^\w]+", " ", text.casefold()).strip()
            excerpts.setdefault(key, text)
    return list(excerpts.values())


def coach_followup(assumptions, result):
    states = topic_states(assumptions, result)
    supported = [key for key, directions in states.items() if directions == {"support"}]
    mixed = [key for key, directions in states.items() if len(directions) > 1]
    contradicted = [key for key, directions in states.items() if directions == {"contradict"}]
    gaps = [key for key, directions in states.items() if not directions]
    excerpts = [item["excerpt"] for assumption in assumptions
                if assumption["category"] in {"problem", "severity"}
                for item in result["evidence"][assumption["id"]] if item["direction"] == "support"]
    details = []
    if any(matches(WAIT_TIME, text) for text in excerpts):
        details.append("a specific wait time")
    if any(matches(MISSED_CLASS, text) for text in excerpts):
        details.append("missing class")
    sentences = []
    if details:
        sentences.append(f'The customer described {" and ".join(details)} in their own account.')
    elif supported:
        topics = list(dict.fromkeys(COACH_TOPICS[key][0] for key in supported))
        sentences.append(f'The customer gave concrete details about {" and ".join(topics[:2])}.')
    if contradicted:
        sentences.append(f'There’s counterevidence about {COACH_TOPICS[contradicted[0]][0]}.')
    if mixed:
        topic = COACH_TOPICS[mixed[0]][0]
        question = ("What was different on the day it affected you?"
                    if mixed[0] == "severity" else "What was different between those situations?")
        sentences.append(f'The accounts differ on {topic}. Ask: {question}')
        return " ".join(sentences)

    if gaps:
        # A workaround and the action taken overlap. Ask about one at a time.
        gap = gaps[0]
        if gap == "behaviour" and "alternatives" in supported and len(gaps) > 1:
            gap = gaps[1]
        topic, question = COACH_TOPICS[gap]
        sentences.append(f'One thing is still unclear: {topic}. Ask: {question}')
    elif not states:
        sentences.append("Add an assumption to get a focused follow-up.")
    else:
        sentences.append("For a comparison, ask: What was different the next time this came up?")
    return " ".join(sentences)


def coach(question, assumptions, interviews, selected):
    if matches(r"\b(?:changed|compare|difference|first and second)\b", question):
        if len(interviews) < 2:
            return "Save two interviews before comparing how evidence coverage changed."
        first = board(assumptions, interviews[:1])
        second = board(assumptions, interviews[:2])
        changed = list(dict.fromkeys(CATEGORIES[new["category"]][0].lower()
                   for old, new in zip(first["cards"], second["cards"]) if old["status"] != new["status"]))
        return (f'From “{interviews[0]["title"]}” to “{interviews[1]["title"]}”, cumulative coverage went from '
                f'{first["covered"]} to {second["covered"]} of {len(assumptions)} assumptions. '
                + (f'Topics that changed include {" and ".join(changed[:2])}.' if changed
                   else "The evidence statuses stayed the same."))
    if matches(r"\b(?:pay|paid|purchase|spending|willingness)\b", question):
        payment = [item for card in board(assumptions, [selected] if selected else interviews)["cards"]
                   if card["category"] == "payment" for item in card["excerpts"]]
        paid = [item for item in payment if item["direction"] == "support"]
        unpaid = [item for item in payment if item["direction"] == "contradict"]
        if not payment:
            return "There is insufficient evidence of actual payment. Ask: When did you last pay to solve this, and how much?"
        if paid and unpaid:
            return "Payment evidence is mixed. The interviews include both past spending and reports of nonpayment. Ask: What made it worth paying in that case?"
        if unpaid:
            return "The customer reported no past payment or declined to pay. Ask: How did you handle it without paying?"
        sample = short_unique_excerpts(paid)
        example = f' One example was: “{sample[0]}”' if sample else ""
        return f'There is evidence of past spending.{example} Ask: What made it worth paying?'
    if matches(r"\b(?:leading|miss(?:ed)?|next|follow.up)\b", question):
        if not selected:
            return "Save an interview to review leading questions and follow-ups."
        result = analyse(selected["transcript"], assumptions)
        if matches(r"\bleading\b", question):
            leading = [item for item in result["findings"] if item["category"] == "Leading question"]
            if not leading:
                return "I didn’t spot a leading question in this interview."
            sample = short_unique_excerpts(leading)
            example = f' One example is: “{sample[0]}”' if sample else ""
            return f'I spotted wording that invited agreement.{example} Try asking: {leading[0]["followup"]}'
        return coach_followup(assumptions, result)
    if matches(r"\b(?:untested|validate[ds]?|coverage|assumptions|insufficient)\b", question):
        dashboard = board(assumptions, interviews)
        gaps = list(dict.fromkeys(COACH_TOPICS[card["category"]][0]
                                 for card in dashboard["cards"] if not card["interview_count"]))
        return (f'{dashboard["covered"]} of {dashboard["total"]} assumptions have relevant evidence. '
                + (f'Start by checking {" and ".join(gaps[:2])}.' if gaps
                   else "Review each status for support and counterevidence."))
    return "I can review missed follow-ups, leading questions, actual payments, untested assumptions, and changes between the first two interviews."
