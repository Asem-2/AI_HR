from rest_framework import serializers

from core.models import InterviewAnswer


class InterviewAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewAnswer
        fields = (
            "id",
            "session",
            "order",
            "category",
            "question_text",
            "answer_text",
            "answered_at",
        )
        read_only_fields = fields