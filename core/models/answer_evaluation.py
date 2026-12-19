from django.db import models


class AnswerEvaluation(models.Model):

    class Recommendation(models.TextChoices):
        HIRE = "hire", "Hire"
        HOLD = "hold", "Hold"
        REJECT = "reject", "Reject"

    session = models.OneToOneField(
        "core.InterviewSession",
        on_delete=models.CASCADE,
        related_name="evaluation",
    )

    per_answer = models.JSONField(default=list)

    interview_score = models.FloatField()

    final_score = models.FloatField()

    strengths = models.JSONField(default=list)

    concerns = models.JSONField(default=list)

    final_recommendation = models.CharField(
        max_length=10,
        choices=Recommendation.choices,
    )

    summary = models.TextField(blank=True)

    raw_report = models.JSONField(default=dict)

    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "answer_evaluations"

    def __str__(self):
        return (
            f"{self.session.candidate.full_name} - "
            f"{self.final_recommendation}"
        )