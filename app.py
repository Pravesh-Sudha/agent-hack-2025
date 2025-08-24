# main.py
from dotenv import load_dotenv
import os

from portia import (
    Config,
    DefaultToolRegistry,
    Portia,
    LLMProvider,
    ActionClarification,
    InputClarification,
    MultipleChoiceClarification,
    PlanRunState,
)

load_dotenv(override=True)

# ---- Inputs & sensible defaults ----
job_doc_title = os.getenv("JOB_DOC_TITLE", "Job").strip()
portfolio_doc_title = os.getenv("PORTFOLIO_DOC_TITLE", "Portfolio").strip()
output_doc_title = os.getenv("OUTPUT_DOC_TITLE", "Cover-letter").strip()

self_email = os.getenv("SELF_EMAIL", "").strip()
if not self_email:
    self_email = input("Enter your fallback email (SELF_EMAIL):\n").strip()

# Socials can be either a single SOCIALS block or individual links
socials_block = os.getenv("SOCIALS", "").strip()
if not socials_block:
    parts = []
    for key, label in [
        ("LINKEDIN_URL", "LinkedIn"),
        ("TWITTER_URL", "X/Twitter"),
        ("YOUTUBE_URL", "YouTube"),
        ("WEBSITE_URL", "Website"),
    ]:
        v = os.getenv(key, "").strip()
        if v:
            parts.append(f"{label}: {v}")
    socials_block = "\n".join(parts) if parts else "(Add your socials here)"

constraints: list[str] = []


def task_text() -> str:
    """
    We describe *what* to do. Portia will pick the right tools:
    - Google Drive: search files
    - Google Docs: read contents
    - Gmail: draft/send email
    - (Attempt) create a new Google Doc for the cover letter
    """
    return f"""
You are an expert career coach and outreach copywriter. Use available Google tools to complete the flow below.

Inputs:
- Job doc title: "{job_doc_title}"
- Portfolio doc title: "{portfolio_doc_title}"
- Output Google Doc title: "{output_doc_title}"
- Fallback recipient email (if none in Job doc): "{self_email}"
- Socials block (append after sign-off):
{socials_block}

Here’s what I need you to do:  

1. Locate the Google Doc that matches the job title and the one that matches my portfolio. If either is missing or there are multiple, stop and ask me.

2. Read both docs carefully. From the job doc, identify the role, company, and (if available) the recipient email.
    - If no recipient email is found, use the fallback.

3. Write a tailored cover letter (200–350 words).
    - Inputs: ONLY the job doc content, portfolio content
    - Begin with a strong opening.
    - Highlight 2–3 achievements that connect my skills with the job requirements.
    - Keep it professional, concise, and specific.
    - After the closing and my name, add the socials block.

4. Send the cover letter via Gmail.
    - Inputs: the cover letter text + the recipient email.
    - Subject: “Cover letter – Pravesh Sudha – AWS Community Builder”
    - Body: Use the same cover letter text, then include the Google Doc link at the end if available. 

Rules:  
- When using tools (Drive, Docs, Gmail), respond only with the correct tool call JSON (no explanations, no markdown).  
- If you need my input (e.g., choosing between multiple docs, missing info), pause and ask.  
- If a Google Doc cannot be created, fallback to emailing me a draft with the letter.  
"""


print("\n📋 Generating a plan with Portia ...\n")

# Prefer Gemini via Google provider (uses GOOGLE_API_KEY)
config = Config.from_default(
    llm_provider=LLMProvider.GOOGLE,
    default_model="google/gemini-2.0-flash",  # fast + capable for writing
    enforce_schema=True,
)

tool_registry = DefaultToolRegistry(config)
portia = Portia(config=config, tools=tool_registry)

plan = portia.plan(task_text())
print("Here are the steps in the generated plan:\n")
print(plan.pretty_print())

# ---- Optional: iterate on the plan with your guidance ----
while True:
    yn = input("\nAre you happy with the plan? (y/n):\n").strip().lower()
    if yn == "y":
        break
    extra = input("Any additional guidance for the planner?:\n").strip()
    if extra:
        constraints.append(extra)
    plan = portia.plan(task_text())
    print("\nUpdated plan:\n")
    print(plan.pretty_print())

# ---- Execute the plan and handle clarifications (OAuth, choices, inputs) ----
print("\n🚀 Executing the plan ...\n")
plan_run = portia.run_plan(plan)

while plan_run.state == PlanRunState.NEED_CLARIFICATION:
    for clarification in plan_run.get_outstanding_clarifications():
        if isinstance(clarification, (InputClarification, MultipleChoiceClarification)):
            prompt = clarification.user_guidance or "Please provide a value"
            # Some multiple-choice clarifications expose options
            options = getattr(clarification, "options", None)
            if options:
                prompt += "\n" + "\n".join(str(o) for o in options)
            user_input = input(prompt + "\n")
            plan_run = portia.resolve_clarification(clarification, user_input, plan_run)

        elif isinstance(clarification, ActionClarification):
            # Typically OAuth. You’ll get a link to click.
            print("\n🔐 Authorization required. Open this link to continue:")
            print(clarification.action_url)
            print("Waiting for authorization to complete...\n")
            plan_run = portia.wait_for_ready(plan_run)

    # After resolving, resume execution
    plan_run = portia.resume(plan_run)

# ---- Final output ----
print("\n✅ Plan run complete. Raw output below:\n")
print(plan_run.model_dump_json(indent=2))
