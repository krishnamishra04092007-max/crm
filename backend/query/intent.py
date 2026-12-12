"""Conversational intent router and role-capability help responses."""
from __future__ import annotations

import re


def detect_chat_intent(question: str) -> str:
    q = question.strip().lower()

    if re.match(
        r"^(hi+|hii+|hello+|hey+|heyy+|yo|sup|hola|namaste|good\s+(morning|afternoon|evening|night)"
        r"|hi there|hello there|hey there|howdy|how\s+are\s+you(\s+doing)?|how'?s\s+it\s+going|what'?s\s+up|wassup)([!.,?\s]*)$",
        q,
    ) or re.match(r"^(hi|hello|hey)[,!\s]+(copilot|assistant|ai|bot|there)[!.,?\s]*$", q):
        return "greeting"

    if re.match(r"^(thanks?(\s+a\s+lot|\s+very\s+much)?|thank\s+you(\s+so\s+much)?|thx|ty|appreciate\s+it)[!.,?\s]*$", q):
        return "thanks"

    if re.match(r"^(bye|goodbye|see\s+ya|see\s+you(\s+later)?|cya|take\s+care|good\s*night)[!.,?\s]*$", q):
        return "farewell"

    if re.match(r"^(ok|okay|k|cool|nice|great|awesome|got\s+it|sounds\s+good|makes\s+sense|sure)[!.,?\s]*$", q):
        return "ack"

    if re.match(
        r"^(help|what\s+can\s+you\s+do|who\s+are\s+you|who\s+am\s+i|what('?s|\s+is)\s+my\s+role"
        r"|my\s+role|my\s+permissions|what\s+access\s+do\s+i\s+have|what\s+can\s+i\s+ask)[?!.,\s]*$",
        q,
    ) or re.search(r"\b(what can you do|your capabilities|what access do i have|my permissions|which tables can i)\b", q):
        return "help"

    return "domain"


def build_conversational_reply(intent: str, role: str, question: str) -> str:
    q = question.lower()
    capabilities_by_role = {
        "intern": (
            "You're signed in as Intern, so I can help you explore the public product catalog, "
            "promotional campaigns, verified product ratings, monthly revenue trends, and masked CRM deals/leads."
        ),
        "analyst": (
            "You're signed in as Analyst, so I can answer questions on sales analytics, unit costs and gross margins, "
            "price history, multi-warehouse inventory levels, order trends, promotions, and CRM deals/leads."
        ),
        "manager": (
            "You're signed in as Manager with full access across all e-commerce tables, revenue & margin analytics, "
            "customer PII, payment settlements, warehouse stock, CRM pipelines, and RBAC audit logs."
        ),
    }

    if intent == "greeting":
        if re.search(r"how\s+are\s+you|how'?s\s+it\s+going|what'?s\s+up|wassup", q):
            return f"Doing great, thanks for asking! {capabilities_by_role[role]}\n\nWhat would you like to check today?"
        return (
            f"Hi! I'm Commerce & CRM AI. {capabilities_by_role[role]}\n\n"
            "Ask me anything about our products, revenue trends, promotions, or CRM pipeline—or click one of the prompts below."
        )

    if intent == "thanks":
        return "You're welcome! Let me know if there's anything else you'd like to look up."

    if intent == "farewell":
        return "Goodbye! Feel free to reach out whenever you need e-commerce metrics or CRM pipeline insights."

    if intent == "ack":
        return "Sounds good! Let me know whenever you want to dig into another product, metric, or CRM deal."

    if role == "intern":
        examples = [
            "What's our monthly revenue trend?",
            "Show top products in Home & Kitchen",
            "Which promotions are running?",
            "How is the CRM deals pipeline looking?",
        ]
    elif role == "analyst":
        examples = [
            "Which warehouses have low stock alerts?",
            "Show products with the highest gross margin",
            "Summarize recent price revisions",
            "Which CRM deals are open or rotting?",
        ]
    else:
        examples = [
            "Show monthly revenue trend and MoM growth",
            "List recent payment settlements",
            "Look up top VIP customer accounts",
            "Show recent RBAC denied audit events",
        ]

    joined = "\n• ".join(examples)
    return f"{capabilities_by_role[role]}\n\nYou can ask naturally, for example:\n• {joined}"
