
import json

from crewai.flow import Flow, listen, start

from core.crews import AnswerEvaluationCrew
from core.models import (
    AnswerEvaluation,
    InterviewSession,
)
from core.utils import parse_json_output

from .schema import InterviewEvaluationState


class InterviewEvaluationFlow(Flow[InterviewEvaluationState]):

    @start()
    async def evaluate_answers(self):
        result = await AnswerEvaluationCrew().crew().kickoff_async(
            inputs={
                "job_title": self.state.job_title,
                "job_description": self.state.job_description,
                "required_skills": self.state.required_skills,
                "screening_report": self.state.screening_report,
                "qa_pairs": json.dumps(self.state.qa_pairs),
            }
        )

        self.state.evaluation_output = parse_json_output(result.raw)

        return self.state.evaluation_output

    @listen(evaluate_answers)
    def prepare_final_output(self, evaluation_output):
        self.state.final_output = evaluation_output
        return self.state.final_output

    @staticmethod
    def _load_inputs_from_db(session_id):

        session = (
            InterviewSession.objects
            .select_related(
                "candidate",
                "job_position",
                "screening_result",
            )
            .prefetch_related("answers")
            .get(pk=session_id)
        )

        qa_pairs = [
            {
                "order": answer.order,
                "category": answer.category,
                "question": answer.question_text,
                "answer": answer.answer_text,
            }
            for answer in session.answers.all()
        ]

        screening_report = {}

        if session.screening_result:
            screening_report = (
                session.screening_result.raw_report
                or {
                    "score": session.screening_result.score,
                    "strengths": session.screening_result.strengths,
                    "missing_skills": session.screening_result.missing_skills,
                    "recommendation": session.screening_result.recommendation,
                    "summary": session.screening_result.summary,
                }
            )

        return session, qa_pairs, screening_report

    def _persist_evaluation(self, session):

        report = self.state.evaluation_output

        interview_score = float(report["interview_score"])
        interview_score = max(0.0, min(100.0, interview_score))

        if session.screening_result:
            screening_score = float(session.screening_result.score)

            final_score = round(
                0.4 * screening_score + 0.6 * interview_score,
                1,
            )
        else:
            final_score = round(interview_score, 1)

        final_score = max(0.0, min(100.0, final_score))

        recommendation = report.get("recommendation", "hold")

        if recommendation not in ["hire", "hold", "reject"]:
            recommendation = "hold"

        evaluation = AnswerEvaluation.objects.create(
            session=session,
            per_answer=report.get("answers", []),
            interview_score=interview_score,
            final_score=final_score,
            strengths=report.get("strengths", []),
            concerns=report.get("concerns", []),
            final_recommendation=recommendation,
            summary=report.get("summary", ""),
            raw_report=report,
        )

        session.status = InterviewSession.Status.EVALUATED
        session.save(update_fields=["status"])

        return evaluation

    def kickoff(self, inputs=None, **kwargs):

        session_id = kwargs.pop("session_id", None)

        if inputs is not None and session_id is None:
            session_id = inputs

        if session_id is None:
            raise ValueError("session_id is required")

        session, qa_pairs, screening_report = (
            self._load_inputs_from_db(session_id)
        )

        if not qa_pairs:
            raise ValueError(
                f"Interview session {session_id} has no recorded answers"
            )

        self.state.session_id = session.pk
        self.state.job_title = session.job_position.title
        self.state.job_description = session.job_position.description
        self.state.required_skills = ", ".join(
            session.job_position.required_skills or []
        )
        self.state.screening_report = json.dumps(screening_report)
        self.state.qa_pairs = qa_pairs

        super().kickoff()

        return self._persist_evaluation(session)
