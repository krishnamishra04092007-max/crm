"""Deterministic fictional source passages for the Philco load test."""

from datetime import date, timedelta
from random import Random

VERSION = "philco-workflow-corpus-v1"
AS_OF = date(2025, 12, 31)
TASK_COUNT = 24_000
KINDS = ("review_note", "checklist", "handoff", "reference")
TOPICS = (
    ("document provenance", "a revised cover sheet", "source register"),
    ("contract exception review", "an altered renewal clause", "term comparison"),
    ("hearing preparation", "an updated exhibit description", "exhibit list"),
    ("delivery evidence", "an unsigned receipt", "dispatch record"),
    ("policy review", "a duplicate policy entry", "version history"),
    ("deadline coordination", "a rescheduled checkpoint", "calendar entry"),
    ("record reconciliation", "a mismatched document date", "chronology"),
    ("form review", "a missing approval line", "working checklist"),
    ("quality review", "an unverified status change", "review log"),
    ("handoff planning", "a pending assignment", "open-item register"),
)
ACTIONS = (
    "compare the dates using the original records", "check whether the revised version supersedes the earlier copy",
    "identify who can verify the unresolved item", "record the difference in the review log",
    "check the checkpoint with the assigned reviewer", "ask the owner to confirm which copy is current",
)
OUTCOMES = (
    "Keep the item open until the assigned reviewer confirms the source.",
    "Record the discrepancy and retain both versions in the review packet.",
    "Route the corrected checklist after the coordinator signs off.",
    "Capture the completion date and verify the remaining dependencies.",
)
EXAMPLE_TERMS = {
    1: "Blue Lantern exhibit provenance",
    3: "Copper Sable supervisor handoff",
    17: "Ivory Compass onboarding checklist",
}


def passages(byte_target):
    rng = Random(74106)
    used = 0
    number = 1
    while True:
        section, offset = divmod(number - 1, TASK_COUNT)
        task = offset + 1
        topic, finding, evidence = rng.choice(TOPICS)
        if task % 17 == 0:
            topic, finding, evidence = "onboarding verification", "a pending training acknowledgement", "orientation checklist"
        operator = rng.choice(ACTIONS)
        outcome = rng.choice(OUTCOMES)
        step = rng.choice(KINDS)
        marker = EXAMPLE_TERMS.get(task) if section == 0 else None
        title = f"{(marker or topic).capitalize()} / {step.replace('_', ' ')}"
        day = date(2025, 1, 2) + timedelta(days=(task * 19 + task // 365) % 338)
        review_due = day + timedelta(days=3 + task % 17)
        packet = 1 + rng.randrange(38)
        body = (
            f"Fictional packet PK-{task:06d}-{section + 1:03d} records {marker or topic} "
            f"for task T-{task:06d}. During intake on {day}, the coordinator logged {finding} "
            f"against the {evidence}. The working packet includes source sheet {packet:02d} "
            "and the previous review note, with separate entries for confirmed facts and open questions."
            f"\n\nBefore the {review_due} checkpoint, {operator}. The assigned analyst should "
            f"compare the {evidence} with the source sheet, record the decision in the task journal, "
            "and identify any dependent work affected by the change. If the packet is incomplete, "
            "record the missing document and ask the coordinator to confirm its expected delivery."
            f"\n\n{outcome} The handoff should include the active packet reference, the accountable "
            "reviewer, and the next checkpoint. Preserve the review note with the source so another "
            "team member can verify the steps and trace the final decision."
        )
        encoded = body.encode("utf-8")
        if used + len(encoded) > byte_target:
            return
        yield number, f"T-{task:06}", section + 1, step, title, body
        used += len(encoded)
        number += 1
