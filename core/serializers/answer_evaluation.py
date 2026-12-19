from rest_framework import serializers

from core.models import AnswerEvaluation


class AnswerEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnswerEvaluation
        fields = (
            "id",
            "session",
            "per_answer",
            "interview_score",
            "final_score",
            "strengths",
            "concerns",
            "final_recommendation",
            "summary",
            "raw_report",
            "generated_at",
        )
        read_only_fields = fields