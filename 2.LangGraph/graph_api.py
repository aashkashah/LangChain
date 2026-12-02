
## built using LangGrapg GraphAPI

from dataclasses import dataclass
from typing import Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt

READ_EMAIL = "read_email"
CLASSIFY_INTENT = "classify_intent"
SEARCH_DOCUMENTATION = "search_documentation"
BUG_TRACKING = "bug_tracking"
DRAFT_RESPONSE = "draft_response"
HUMAN_REVIEW = "human_review"
SEND_REPLY= "send_reply"

@dataclass
class EmailClassification:
    intent: Literal["question", "bug", "billing", "feature", "complex"]
    urgency: Literal["low", "medium", "high", "critical"]
    topic: str
    summary: str

class EmailAgentState(TypedDict):
    email_content: str
    sender_email: str
    email_id: str
    classification: EmailClassification | None
    search_results: list[str] | None  # Docs or ticket context
    draft_response: str | None



""""
Nodes - 
Each node reads a shared state, does one piece of work, and returns updates
When the next step depends on the result, return a Command with 
both update and destination

Human review is a node: it calls interrupt() inside a Function


"""
    
def read_email(state: EmailAgentState) -> dict:
    """Parse and normalize the incoming email."""
    return {}

def classify_intent(
    state: EmailAgentState
):
    """ Classify intent and urgency, then route to gather context or draft"""
    lowered = state["email_content"].lower()
    
    if "charged" in lowered or "billing" in lowered:
        classification = EmailClassification(
            intent="billing",
            urgency="high",
            topic="billing",
            summary="customer reports a billing problem",
        )
    elif "crash" in lowered or "bug" in lowered:
        classification = EmailClassification(
            intent="bug",
            urgency="medium",
            topic="product bug",
            summary="customer reports a bug"
        ) 
    else:
        classification= EmailClassification(
            intent="question",
            urgency="low",
            topic="general",
            summary="customer question"
        )
        
    if classification.intent in ("question", "feature"):
        goto = "search_documentation"
    elif classification.intent == "bug":
        goto = "bug_tracking"
    else:
        goto = "draft_response"
        
    return Command(update={"classification": classification}, goto=goto)

def search_documentation(
    state: EmailAgentState
):
    """Search knowledge base for relevant information"""
    classification = state.get("classification")

    topic = "general"
    if classification is not None:
        topic = classification.topic

    return Command(
        update={"search_results": [f"Docs related to {topic}"]},
        goto=DRAFT_RESPONSE
    )

def bug_tracking(
    state: EmailAgentState
):
    """ create or update a bug tracking ticket"""
    ticket_id = "BUG_12345"
    return Command(
        update={"search_results": [f"bug ticket {ticket_id} created"]},
        goto=DRAFT_RESPONSE
    )

def draft_response(
    state: EmailAgentState
):
    """ Draft a reply, then route to review or  send."""
    classification = state.get("classification")
    context = state.get("search_results") or []

    topic = "your request"
    if classification is not None:
        topic = classification.topic
    draft = f"Thanks for your email about {topic}."

    if context:
        draft += f" Context: {context[0]}"

    needs_review = False
    if classification is not None:
        needs_review = (
            classification.intent in ("billing", "complex")
            or classification.urgency in ("high", "critical")
        )
    
    goto = "human_review" if needs_review else "send_reply"
    return Command(update={DRAFT_RESPONSE: draft}, goto=goto)


def human_review(
    state: EmailAgentState
):
    """Pause for human review, then send or end."""
    
    classification = state.get("classification")

    urgency = None
    intent = None
    if classification is not None:
        urgency = classification.urgency
        intent = classification.intent

    human_decision = interrupt(
        {
            "email_id": state.get("email_id", ""),
            "original_email": state.get("email_content", ""),
            "draft_response": state.get("draft_response", ""),
            "urgency": urgency,
            "intent": intent,
            "action": "Please review and approve/edit this response",
        }
    )
    
    if human_decision.get("approved"):
        return Command(
            update={
                DRAFT_RESPONSE:human_decision.get(
                    "edited_response", state.get(DRAFT_RESPONSE, "")
                )
            },
            goto=SEND_REPLY
        )
    
    return Command(update={}, goto=END)
    

def send_reply(
    state: EmailAgentState
):
    """Send the email response."""
    return {}


workflow = StateGraph(EmailAgentState)

workflow.add_node(READ_EMAIL, read_email)
workflow.add_node(CLASSIFY_INTENT, classify_intent)
workflow.add_node(
    SEARCH_DOCUMENTATION,
    search_documentation,
    retry_policy=RetryPolicy(max_attempts=3)
)

workflow.add_node(
    BUG_TRACKING,
    bug_tracking,
    retry_policy=RetryPolicy(max_attempts=3)
)

workflow.add_node(DRAFT_RESPONSE, draft_response)
workflow.add_node(HUMAN_REVIEW, human_review)
workflow.add_node(SEND_REPLY, send_reply)


workflow.add_edge(START, READ_EMAIL)
workflow.add_edge(READ_EMAIL, CLASSIFY_INTENT)
workflow.add_edge(SEND_REPLY, END)

checkpoint = InMemorySaver()
app = workflow.compile(checkpointer=checkpoint)


config : RunnableConfig = {"configurable": {"thread_id": "customer_123"}}

result = app.invoke(
    {
        "email_content": "I was charged twice for my subscription! This is urgent!",
        "sender_email": "customer@example.com",
        "email_id": "email_123",
        "classification": None,
        "search_results": None,
        "draft_response": None,
    },
    config,
)
# The graph pauses at human_review when urgency is high
print("Paused for review:", result.get("__interrupt__"))

# input() ≈ Console.ReadLine(): blocks the script until the human answers
answer = input("Approve this draft? (y/n): ").strip().lower()
approved = answer == "y"
edited = ""
if approved:
    edited = input("Edited response (press Enter to keep the draft): ").strip()

resume_value: dict = {"approved": approved}
if edited:
    resume_value["edited_response"] = edited

final = app.invoke(Command(resume=resume_value), config)
print("Final draft:", final.get("draft_response"))