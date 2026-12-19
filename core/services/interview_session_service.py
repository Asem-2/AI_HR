
from django.db import transaction
from django.utils import timezone

from core.models import (
    AnswerEvaluation,
    InterviewAnswer,
    InterviewQuestionSet,
    InterviewSession,
    ScreeningResult,
)


class InterviewSessionService:

    @staticmethod
    def normalize_phone(phone: str) -> str:
        phone = (phone or "").strip()

        if phone.lower().startswith("whatsapp:"):
            phone = phone.split(":", 1)[1]

        phone = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")

        if phone.startswith("+"):
            return "+" + "".join(filter(str.isdigit, phone))

        digits = "".join(filter(str.isdigit, phone))
        return "+" + digits if digits else ""

    @staticmethod
    def send_invite(candidate, job_position, hr_number=""):

        candidate_number = InterviewSessionService.normalize_phone(
            candidate.phone
        )

        if not candidate_number:
            raise ValueError(
                f"Candidate {candidate.full_name} has no valid phone number"
            )

        with transaction.atomic():

            active_session = InterviewSession.objects.filter(
                candidate_number=candidate_number,
                status__in=[
                    InterviewSession.Status.INVITED,
                    InterviewSession.Status.IN_PROGRESS,
                ],
            ).exists()

            if active_session:
                raise ValueError(
                    "This candidate already has an active interview"
                )

            question_set = (
                InterviewQuestionSet.objects
                .filter(
                    candidate=candidate,
                    job_position=job_position,
                )
                .order_by("-generated_at")
                .first()
            )

            if question_set is None:
                raise ValueError(
                    "No interview question set found for this candidate and job"
                )

            screening_result = question_set.screening_result

            if screening_result.recommendation == ScreeningResult.Recommendation.REJECT:
                raise ValueError(
                    "Rejected candidates cannot be invited to an interview"
                )

            questions = []

            question_groups = [
                ("technical", question_set.technical_questions),
                ("behavioral", question_set.behavioral_questions),
                ("follow_up", question_set.follow_up_questions),
            ]

            for category, items in question_groups:
                for question in items or []:
                    questions.append({
                        "category": category,
                        "question": str(question),
                    })

            if not questions:
                raise ValueError("The interview question set is empty")

            InterviewSession.objects.create(
                candidate=candidate,
                job_position=job_position,
                question_set=question_set,
                screening_result=screening_result,
                questions=questions,
                current_index=0,
                status=InterviewSession.Status.INVITED,
                candidate_number=candidate_number,
                hr_number=InterviewSessionService.normalize_phone(
                    hr_number
                ),
            )

        return (
            f"Hello {candidate.full_name},\n\n"
            f"You have been invited to an interview for "
            f"{job_position.title}.\n\n"
            f"When you are ready, reply START to begin your interview."
        )

    @staticmethod
    def find_active_session(phone_number):

        normalized_number = (
            InterviewSessionService.normalize_phone(phone_number)
        )

        if not normalized_number:
            return None

        return (
            InterviewSession.objects
            .filter(
                candidate_number=normalized_number,
                status__in=[
                    InterviewSession.Status.INVITED,
                    InterviewSession.Status.IN_PROGRESS,
                ],
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def format_question(session):

        index = session.current_index
        questions = session.questions or []

        if index >= len(questions):
            return "Your interview has been completed."

        item = questions[index]

        return (
            f"Interview question {index + 1}/{len(questions)}\n\n"
            f"{item['question']}"
        )

    @staticmethod
    @transaction.atomic
    def record_reply(session, message):

        session = (
            InterviewSession.objects
            .select_for_update()
            .get(pk=session.pk)
        )

        message = (message or "").strip()

        if session.status == InterviewSession.Status.INVITED:

            if message.upper() != "START":
                return (
                    "Your interview invitation is ready.\n"
                    "Reply START when you are ready to begin."
                )

            if not session.questions:
                raise ValueError("The interview has no questions")

            session.status = InterviewSession.Status.IN_PROGRESS
            session.started_at = timezone.now()
            session.current_index = 0

            session.save(
                update_fields=[
                    "status",
                    "started_at",
                    "current_index",
                ]
            )

            return InterviewSessionService.format_question(session)

        if session.status != InterviewSession.Status.IN_PROGRESS:
            return "There is no active interview waiting for an answer."

        if not message:
            return InterviewSessionService.format_question(session)

        index = session.current_index
        questions = session.questions or []

        if index >= len(questions):
            raise ValueError("No unanswered interview questions remain")

        current_question = questions[index]

        InterviewAnswer.objects.create(
            session=session,
            order=index + 1,
            category=current_question["category"],
            question_text=current_question["question"],
            answer_text=message,
        )

        session.current_index += 1

        if session.current_index >= len(questions):
            session.status = InterviewSession.Status.COMPLETED
            session.completed_at = timezone.now()

            session.save(
                update_fields=[
                    "current_index",
                    "status",
                    "completed_at",
                ]
            )

            return (
                "Thank you. You have completed all interview questions.\n"
                "Your answers have been submitted for evaluation."
            )

        session.save(update_fields=["current_index"])

        return InterviewSessionService.format_question(session)

    @staticmethod
    def evaluate(session):

        session.refresh_from_db()

        if session.status == InterviewSession.Status.EVALUATED:
            return session.evaluation

        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError(
                "The interview must be completed before evaluation"
            )

        from core.flows.interview_evaluation.flow import (
            InterviewEvaluationFlow,
        )

        return InterviewEvaluationFlow().kickoff(
            session_id=session.pk
        )

    @staticmethod
    def format_evaluation_for_hr(session, evaluation):

        recommendation = (
            evaluation.get_final_recommendation_display()
        )

        strengths = (
            "\n".join(
                f"- {item}"
                for item in evaluation.strengths
            )
            if evaluation.strengths
            else "None reported"
        )

        concerns = (
            "\n".join(
                f"- {item}"
                for item in evaluation.concerns
            )
            if evaluation.concerns
            else "None reported"
        )

        return (
            f"*Interview Evaluation*\n\n"
            f"Candidate: {session.candidate.full_name}\n"
            f"Position: {session.job_position.title}\n\n"
            f"Interview Score: {evaluation.interview_score}/100\n"
            f"Final Score: {evaluation.final_score}/100\n"
            f"Recommendation: {recommendation}\n\n"
            f"Strengths:\n{strengths}\n\n"
            f"Concerns:\n{concerns}\n\n"
            f"Summary:\n{evaluation.summary or 'No summary available'}"
        )
