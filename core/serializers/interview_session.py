from rest_framework import serializers

from core.models import InterviewSession


class InterviewSessionSerializer(serializers.ModelSerializer):
    total_questions = serializers.IntegerField(read_only=True)

    class Meta:
        model = InterviewSession
        fields = (
            "id",
            "candidate",
            "job_position",
            "question_set",
            "screening_result",
            "questions",
            "current_index",
            "total_questions",
            "status",
            "candidate_number",
            "hr_number",
            "created_at",
            "started_at",
            "completed_at",
        )
        read_only_fields = fields