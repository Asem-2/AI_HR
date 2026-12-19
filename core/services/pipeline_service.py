import logging
from core.models import Candidate, JobPosition, ScreeningResult, InterviewQuestionSet

logger = logging.getLogger(__name__)


class ResolutionError(ValueError):
    """Raised when a candidate or job position cannot be resolved."""


class PipelineService:
    @staticmethod
    def resolve_candidate(reference) -> Candidate:
        """Resolve a candidate by ID or name."""
        ref = str(reference).strip()
        if not ref:
            raise ResolutionError("Candidate reference is empty.")
        if ref.isdigit():
            try:
                return Candidate.objects.get(pk=int(ref))
            except Candidate.DoesNotExist:
                raise ResolutionError(f"Candidate with ID {ref} does not exist.")

        matches = list(Candidate.objects.filter(full_name__iexact=ref))
        if not matches:
            raise ResolutionError(f"No candidate found with name '{ref}'.")
        if len(matches) > 1:
            names = ", ".join(f"{c.full_name} (id {c.id})" for c in matches[:5])
            raise ResolutionError(
                f"Multiple candidates found with name '{ref}': {names}. Please use an ID."
            )
        return matches[0]

    @staticmethod
    def resolve_job(reference) -> JobPosition:
        """Resolve a job position by ID or title."""
        ref = str(reference).strip()
        if not ref:
            raise ResolutionError("Job position reference is empty.")
        if ref.isdigit():
            try:
                return JobPosition.objects.get(pk=int(ref))
            except JobPosition.DoesNotExist:
                raise ResolutionError(f"Job position with ID {ref} does not exist.")

        matches = list(JobPosition.objects.filter(title__iexact=ref))
        if not matches:
            raise ResolutionError(f"No job position found with title '{ref}'.")
        if len(matches) > 1:
            titles = ", ".join(f"{j.title} (id {j.id})" for j in matches[:5])
            raise ResolutionError(
                f"Multiple job positions found with title '{ref}': {titles}. Please use an ID."
            )
        return matches[0]

    @staticmethod
    def run(candidate: Candidate, job: JobPosition):
        from core.flows.hr_pipeline.flow import HrPipelineFlow
        HrPipelineFlow().kickoff(candidate_id=candidate.id, job_position_id=job.id, persist=True)
        return PipelineService.latest(candidate, job)

    @staticmethod
    def latest(candidate: Candidate, job: JobPosition):
        screening = ScreeningResult.objects.filter(candidate=candidate, job_position=job).order_by(
            "-generated_at").first()
        questions = InterviewQuestionSet.objects.filter(candidate=candidate, job_position=job).order_by(
            "-generated_at").first()
        return screening, questions
