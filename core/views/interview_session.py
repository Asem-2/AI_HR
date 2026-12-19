
import logging

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core.models import Candidate, InterviewSession, JobPosition
from core.serializers import (
    AnswerEvaluationSerializer,
    InterviewAnswerSerializer,
    InterviewSessionSerializer,
)
from core.services.interview_session_service import InterviewSessionService
from core.services.whatsapp import WhatsAppService

logger = logging.getLogger(__name__)


class InterviewInviteSerializer(serializers.Serializer):
    candidate_id = serializers.IntegerField()
    job_position_id = serializers.IntegerField()


class InterviewAnswerSubmitSerializer(serializers.Serializer):
    answer_text = serializers.CharField(
        allow_blank=False,
        trim_whitespace=True,
    )


@api_view(["POST"])
def interview_send(request):
    serializer = InterviewInviteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    candidate = Candidate.objects.filter(
        pk=serializer.validated_data["candidate_id"]
    ).first()

    if candidate is None:
        return Response(
            {"error": "Candidate not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    job_position = JobPosition.objects.filter(
        pk=serializer.validated_data["job_position_id"]
    ).first()

    if job_position is None:
        return Response(
            {"error": "Job position not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        message = InterviewSessionService.send_invite(
            candidate=candidate,
            job_position=job_position,
        )
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    warning = None

    if WhatsAppService.can_send():
        try:
            candidate_number = InterviewSessionService.normalize_phone(
                candidate.phone
            )

            WhatsAppService.send(
                f"whatsapp:{candidate_number}",
                message,
            )

        except Exception:
            logger.exception("Failed to send interview invitation")
            warning = "Interview session created, but WhatsApp invitation could not be sent."
    else:
        warning = "Interview session created, but WhatsApp is not configured."

    response_data = {"message": message}

    if warning:
        response_data["warning"] = warning

    return Response(
        response_data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
def interview_detail(request, pk):
    session = get_object_or_404(
        InterviewSession.objects.select_related(
            "candidate",
            "job_position",
            "question_set",
            "screening_result",
        ).prefetch_related("answers"),
        pk=pk,
    )

    response_data = InterviewSessionSerializer(session).data

    response_data["answers"] = InterviewAnswerSerializer(
        session.answers.all(),
        many=True,
    ).data

    evaluation = getattr(session, "evaluation", None)

    response_data["evaluation"] = (
        AnswerEvaluationSerializer(evaluation).data
        if evaluation is not None
        else None
    )

    return Response(
        response_data,
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def interview_answer_submit(request, pk):
    serializer = InterviewAnswerSubmitSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    session = get_object_or_404(
        InterviewSession,
        pk=pk,
    )

    try:
        message = InterviewSessionService.record_reply(
            session=session,
            message=serializer.validated_data["answer_text"],
        )
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    session.refresh_from_db()

    return Response(
        {
            "message": message,
            "status": session.status,
            "current_index": session.current_index,
            "total_questions": session.total_questions,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def interview_evaluate(request, pk):
    session = get_object_or_404(
        InterviewSession,
        pk=pk,
    )

    try:
        evaluation = InterviewSessionService.evaluate(session)
    except ValueError as exc:
        return Response(
            {"error": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        AnswerEvaluationSerializer(evaluation).data,
        status=status.HTTP_200_OK,
    )
