from django.db import models


class InterviewSession(models.Model):

    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        EVALUATED = "evaluated", "Evaluated"
        CANCELLED = "cancelled", "Cancelled"

    candidate = models.ForeignKey(
        "core.Candidate",
        on_delete=models.CASCADE,
        related_name="interview_sessions",
    )

    job_position = models.ForeignKey(
        "core.JobPosition",
        on_delete=models.CASCADE,
    )

    question_set = models.ForeignKey(
        "core.InterviewQuestionSet",
        on_delete=models.CASCADE,
    )

    screening_result = models.ForeignKey(
        "core.ScreeningResult",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    questions = models.JSONField(default=list)

    current_index = models.PositiveIntegerField(default=0)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INVITED,
    )

    candidate_number = models.CharField(max_length=30)
    hr_number = models.CharField(max_length=30, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    @property
    def total_questions(self):
        return len(self.questions)

    class Meta:
        db_table = "interview_sessions"

    def __str__(self):
        return (
            f"{self.candidate.full_name} - "
            f"{self.job_position.title} - {self.status}"
        )