import logging
from dataclasses import dataclass
from typing import Optional

from django.conf import settings

from core.services.pipeline_service import PipelineService, ResolutionError
from litellm import default_internal_user_params

import config

logger = logging.getLogger(__name__)

MAX_WHATSAPP_CHARS = 1500

HELP_TEXT = (
    "AI-HRMS bot\n\n"
    "Send one of these:\n"
    "  run <candidate> ; <job>  -> screen + interview questions\n"
    "  get <candidate> ; <job>  -> fetch the latest stored results\n\n"
    "Candidate and job can be an id or a name.\n"
    "Examples:\n"
    "  run Jane Doe ; Backend Engineer\n"
    "  get 1 ; 2"
)


@dataclass
class ParsedCommand:
    action: Optional[str] = None   # "run" | "get" | "help" | None (invalid)
    candidate_ref: str = ""        # id or name of the candidate
    job_ref: str = ""              # id or name of the job
    error: str = ""                # a message to show if we couldn't understand


def split_message(text: str, limit: int = MAX_WHATSAPP_CHARS) -> list:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


class WhatsAppService:
    # ------------------------------------------------------------------
    # 1. PARSE — understand what the user typed
    # ------------------------------------------------------------------
    @staticmethod
    def parse(body: str) -> ParsedCommand:
        """Read the raw message text and return a ParsedCommand."""
        text = (body or "").strip()

        # Empty message or "help" -> show usage.
        if not text or text.lower() == "help":
            return ParsedCommand(action="help")

        # The first word MIGHT be a command. If it is, remove it from the text.
        first_word, _, rest = text.partition(" ")
        if first_word.lower() in ("run", "get"):
            action = first_word.lower()
            text = rest.strip()
        else:
            action = None  # No command word -> we'll guess it below.

        # We expect "candidate ; job". If there's no ";", we can't continue.
        if ";" not in text:
            return ParsedCommand(
                action=None,
                error=(
                    "Please separate the candidate and job with ';'.\n"
                    "Example: run Jane Doe ; Backend Engineer"
                ),
            )

        # Split the text into the two parts around the ";".
        candidate_ref, _, job_ref = text.partition(";")
        candidate_ref = candidate_ref.strip()
        job_ref = job_ref.strip()

        if not candidate_ref or not job_ref:
            return ParsedCommand(
                action=None,
                error="I need BOTH a candidate and a job.\nExample: run 1 ; 2",
            )

        # If the user didn't type a command, make a sensible guess:
        #   two ids  -> they probably want the stored results  ("get")
        #   a name   -> they probably want to run the pipeline ("run")
        if action is None:
            both_are_ids = candidate_ref.isdigit() and job_ref.isdigit()
            action = "get" if both_are_ids else "run"

        return ParsedCommand(
            action=action,
            candidate_ref=candidate_ref,
            job_ref=job_ref,
        )

    # ------------------------------------------------------------------
    # 2. HANDLE — do the work and return the reply text
    # ------------------------------------------------------------------
    @staticmethod
    def handle(parsed: ParsedCommand, from_number=None) -> str:
        """Run the parsed command and return a single string to send back."""
        # Easy cases first.
        if parsed.action == "help":
            return HELP_TEXT
        if parsed.error:
            return "⚠️ " + parsed.error + "\n\nSend 'help' for usage."

        # Turn the references (id or name) into real database objects.
        try:
            candidate = PipelineService.resolve_candidate(parsed.candidate_ref)
            job = PipelineService.resolve_job(parsed.job_ref)
        except ResolutionError as exc:
            return "⚠️ " + str(exc)

        # Do the actual work.
        try:
            if parsed.action == "get":
                # Just look up what's already stored.
                screening, questions = PipelineService.latest(candidate, job)
                if screening is None:
                    return (
                        f"No screening found yet for {candidate.full_name} / {job.title}.\n"
                        f"Send: run {candidate.pk} ; {job.pk}"
                    )
            else:  # action == "run"
                # This calls the AI agents and can be slow.
                screening, questions = PipelineService.run(candidate, job)
        except Exception as exc:
            logger.exception("WhatsApp pipeline failed")
            return f"⚠️ Something went wrong: {exc}"

        # Turn the results into text.
        return WhatsAppService.format_results(candidate, job, screening, questions)

    # ------------------------------------------------------------------
    # 3. FORMAT — build the reply text
    # ------------------------------------------------------------------
    @staticmethod
    def format_results(candidate, job, screening, questions) -> str:
        """Build the reply: the screening summary, then the interview questions."""
        text = _format_screening(candidate, job, screening)
        if questions is not None:
            text += "\n\n" + _format_questions(candidate, job, questions)
        return text

    # ------------------------------------------------------------------
    # Helpers used by the view to send replies via Twilio
    # ------------------------------------------------------------------
    @staticmethod
    def is_slow(parsed: ParsedCommand) -> bool:
        """
        'run' calls the AI agents and can take a while. Everything else is fast.

        The view uses this to decide whether to answer immediately or to do the
        work in the background (see core/views/whatsapp.py).
        """
        return parsed.action == "run"

    @staticmethod
    def can_send() -> bool:
        """True only if Twilio credentials are configured so we CAN send replies."""
        return bool(
            settings.TWILIO_ACCOUNT_SID
            and settings.TWILIO_AUTH_TOKEN
            and settings.TWILIO_WHATSAPP_FROM
        )

    @staticmethod
    def send(to: str, text: str) -> None:
        """Send a reply back to the user using Twilio's REST API."""
        from twilio.rest import Client

        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        # Long messages are split into several WhatsApp messages.
        for piece in split_message(text):
            client.messages.create(
                from_=settings.TWILIO_WHATSAPP_FROM,
                to=to,
                body=piece,
            )


# ---------------------------------------------------------------------------
# Small private formatting helpers (the "_" prefix means "internal use only").
# ---------------------------------------------------------------------------
def _format_screening(candidate, job, screening) -> str:
    """Turn a ScreeningResult row into a readable message."""
    strengths = ", ".join(screening.strengths) if screening.strengths else "—"
    missing = ", ".join(screening.missing_skills) if screening.missing_skills else "—"

    # Show 85 instead of 85.0 when the score has no decimals.
    score = screening.score
    if float(score).is_integer():
        score = int(score)

    return (
        f"*Screening* — {candidate.full_name} / {job.title}\n"
        f"Score: {score}/100\n"
        f"Recommendation: {screening.get_recommendation_display()}\n"
        f"Strengths: {strengths}\n"
        f"Missing skills: {missing}\n"
        f"Summary: {screening.summary or '—'}"
    )


def _format_questions(candidate, job, questions) -> str:

    def block(title, items):
        """Format one group of questions as a numbered list."""
        if not items:
            return f"{title}:\n  —"
        lines = "\n".join(f"  {number}. {q}" for number, q in enumerate(items, start=1))
        return f"{title}:\n{lines}"

    return (
        f"*Interview questions* — {candidate.full_name} / {job.title}\n"
        + block("Technical", questions.technical_questions) + "\n"
        + block("Behavioral", questions.behavioral_questions) + "\n"
        + block("Follow-up", questions.follow_up_questions)
    )

@staticmethod
def is_slow(parsed: ParsedCommand) -> bool:
    """Return True if the parsed command is likely to take a long time to run."""
    return parsed.action == "run"

@staticmethod
def can_send() -> bool:
    """Return True if the bot is allowed to send messages."""
    return bool(settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_WHATSAPP_FROM)
