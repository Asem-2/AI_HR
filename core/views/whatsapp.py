import logging
import threading

from django.db import close_old_connections
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from core.models import InterviewSession
from core.services.whatsapp import WhatsAppService, split_message
from core.services.interview_session_service import InterviewSessionService

logger = logging.getLogger(__name__)


def build_twiml_reply(text: str) -> HttpResponse:
    from twilio.twiml.messaging_response import MessagingResponse

    response = MessagingResponse()

    for piece in split_message(text):
        response.message(piece)

    return HttpResponse(
        str(response),
        content_type="application/xml",
    )


def run_pipeline_in_background(to_number: str, parsed) -> None:
    close_old_connections()

    try:
        reply_text = WhatsAppService.handle(
            parsed,
            from_number=to_number,
        )
        WhatsAppService.send(to_number, reply_text)

    except Exception:
        logger.exception("Background WhatsApp job failed")

        if WhatsAppService.can_send():
            WhatsAppService.send(
                to_number,
                "Sorry, the screening job failed. Please try again.",
            )

    finally:
        close_old_connections()


def evaluate_interview_in_background(session_id: int) -> None:
    close_old_connections()

    try:
        session = InterviewSession.objects.select_related(
            "candidate",
            "job_position",
        ).get(pk=session_id)

        evaluation = InterviewSessionService.evaluate(session)

        if session.hr_number and WhatsAppService.can_send():
            result_text = (
                InterviewSessionService.format_evaluation_for_hr(
                    session,
                    evaluation,
                )
            )

            WhatsAppService.send(session.hr_number, result_text)

    except Exception:
        logger.exception(
            "Background interview evaluation failed for session %s",
            session_id,
        )

        try:
            session = InterviewSession.objects.get(pk=session_id)

            if session.hr_number and WhatsAppService.can_send():
                WhatsAppService.send(
                    session.hr_number,
                    "Interview evaluation failed. "
                    "Please check the session from the HRMS dashboard.",
                )

        except Exception:
            logger.exception(
                "Could not notify HR about evaluation failure"
            )

    finally:
        close_old_connections()


@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):

    def get(self, request, *args, **kwargs):
        return HttpResponse(
            "WhatsApp webhook is live. Set this URL in Twilio."
        )

    def post(self, request, *args, **kwargs):
        message_text = request.POST.get("Body", "")
        from_number = request.POST.get("From", "")

        can_reply_later = WhatsAppService.can_send() and from_number

        # Candidate replies are handled before HR commands.
        try:
            session = InterviewSessionService.find_active_session(
                from_number
            )

        except Exception:
            logger.exception(
                "Could not find active interview session"
            )
            return build_twiml_reply(
                "Could not process your interview message. "
                "Please try again."
            )

        if session is not None:
            try:
                reply_text = InterviewSessionService.record_reply(
                    session,
                    message_text,
                )

                # Refresh the session because record_reply updates
                # the database using a separately loaded instance.
                session.refresh_from_db()

                if session.status == InterviewSession.Status.COMPLETED:
                    threading.Thread(
                        target=evaluate_interview_in_background,
                        args=(session.pk,),
                        daemon=True,
                    ).start()

                return build_twiml_reply(reply_text)

            except Exception:
                logger.exception(
                    "Failed to record interview reply"
                )

                return build_twiml_reply(
                    "Could not process your answer. "
                    "Please try again."
                )

        # No active candidate session: process HR commands.
        parsed = WhatsAppService.parse(message_text)

        if WhatsAppService.is_slow(parsed) and can_reply_later:
            threading.Thread(
                target=run_pipeline_in_background,
                args=(from_number, parsed),
                daemon=True,
            ).start()

            return build_twiml_reply(
                "Your request has started. "
                "I'll send the result here in a moment."
            )

        reply_text = WhatsAppService.handle(
            parsed,
            from_number=from_number,
        )

        return build_twiml_reply(reply_text)