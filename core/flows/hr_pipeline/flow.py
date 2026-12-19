import json

from crewai.flow import Flow, start, listen
from core.crews import ResumeScreeningCrew, InterviewQuestionCrew
from core.models import Candidate, JobPosition, Resume, ScreeningResult, InterviewQuestionSet
from core.utils import parse_json_output
from core.services import ResumeParser
from .schema import HrPipelineState

VALID_RECOMMENDATIONS ={"proceed", "hold", "reject"}

class HrPipelineFlow(Flow[HrPipelineState]):

    @start()
    async def screen_resume(self):
        result = await(
            ResumeScreeningCrew().crew().kickoff_async(
                inputs={
                    "candidate_resume": self.state.candidate_resume,
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "required_skills": self.state.required_skills
                }
            )
        )
        try:
            self.state.screening_output = parse_json_output(result.raw)
        except json.JSONDecodeError as exc:
            self.state.screening_output = {"error": "Invalid JSON returned by screen resume agent"}
        return self.state.screening_output

    @listen(screen_resume)
    async def generate_questions(self):
        result = await(
            InterviewQuestionCrew().crew().kickoff_async(
                inputs={
                    "candidate_resume": self.state.candidate_resume,
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "screening_report": json.dumps(self.state.screening_output),
                }
            )
        )
        try:
            self.state.interview_output = parse_json_output(result.raw)
        except json.JSONDecodeError as exc:
            self.state.interview_output = {"error": "Invalid JSON returned by interview agent"}
        return self.state.interview_output

    @listen(generate_questions)
    def combine_results(self):
        self.state.final_output = {
            "screening_report": self.state.screening_output,
            "interview_questions": self.state.interview_output
        }
        return self.state.final_output

    @staticmethod
    def _load_inputs_from_db(candidate_id, job_position_id):

        candidate = Candidate.objects.get(pk=candidate_id)
        job_position = JobPosition.objects.get(pk=job_position_id)
        resume = (
            Resume.objects.filter(candidate=candidate)
            .order_by("-updated_at")
            .first()
        )
        if resume is None:
            raise ValueError(f"Candidate {candidate.full_name} has no uploaded resume")

        resume_text = ResumeParser.extract_text(resume.file)

        if not resume_text:
            raise ValueError(f"Uploaded resume of {candidate.full_name} appears to be empty")

        return candidate, resume_text, job_position

    def _persist_results(self, candidate, job_position):

        report = self.state.screening_output or {}
        recommendation = str(report.get("recommendation", "hold")).lower().strip()
        if recommendation not in VALID_RECOMMENDATIONS:
            recommendation = "hold"

        screening = ScreeningResult.objects.create(
            candidate=candidate,
            job_position=job_position,
            score=float(report.get("score", 0)),
            strengths=report.get("strengths", []),
            missing_skills=report.get("missing_skills", []),
            recommendation=recommendation,
            summary=report.get("summary", ""),
            raw_report=report
        )

        questions = self.state.interview_output or {}
        question_set = InterviewQuestionSet.objects.create(
            candidate=candidate,
            job_position=job_position,
            screening_result=screening,
            technical_questions=questions.get("technical_questions", []),
            behavioral_questions=questions.get("behavioral_questions", []),
            follow_up_questions=questions.get("follow_up_questions", []),
        )
        return screening, question_set

    def kickoff(
            self,
            candidate_id=None,
            job_position_id=None,
            candidate_resume="",
            job_title="",
            job_description="",
            required_skills="",
            persist=None):

        candidate = job_position = None

        if candidate_id is not None and job_position_id is not None:
            candidate, resume_text, job_position = self._load_inputs_from_db(candidate_id, job_position_id)
            self.state.candidate_id = candidate.id
            self.state.job_position_id = job_position.id
            self.state.candidate_resume = resume_text
            self.state.job_title = job_position.title
            self.state.job_description = job_position.description
            self.state.required_skills = ", ".join(job_position.required_skills or [])

            if persist is None:
                persist = True
        else:
            self.state.candidate_resume = candidate_resume
            self.state.job_title = job_title
            self.state.job_description = job_description
            self.state.required_skills = required_skills
            persist = False

        super().kickoff()

        if persist and candidate is not None and job_position is not None:
            self._persist_results(candidate, job_position)

        return self.state.final_output