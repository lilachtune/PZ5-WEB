from django.contrib.auth.models import User
from rest_framework import serializers

from .models import AuditLog, Comment, Profile, Ticket, TicketHistory


class UserShortSerializer(serializers.ModelSerializer):
    """Краткая информация о пользователе (для вложенных полей)."""

    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name']


class CommentSerializer(serializers.ModelSerializer):
    author = UserShortSerializer(read_only=True)

    class Meta:
        model = Comment
        fields = ['id', 'ticket', 'author', 'text', 'created_at']
        read_only_fields = ['author', 'created_at']


class TicketHistorySerializer(serializers.ModelSerializer):
    changed_by = UserShortSerializer(read_only=True)

    class Meta:
        model = TicketHistory
        fields = ['id', 'ticket', 'changed_by', 'field_name', 'old_value', 'new_value', 'changed_at']


class TicketSerializer(serializers.ModelSerializer):
    created_by = UserShortSerializer(read_only=True)
    assigned_to = UserShortSerializer(read_only=True)

    # Дополнительные поля для клиента — что разрешено делать с заявкой
    # текущему пользователю (используются, например, для отображения
    # кнопок "Редактировать"/"Удалить" в SPA-клиентах).
    can_edit = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()
    available_statuses = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = [
            'id', 'title', 'description', 'service', 'status', 'priority', 'attachment',
            'created_by', 'assigned_to', 'created_at', 'updated_at',
            'can_edit', 'can_delete', 'available_statuses',
        ]
        read_only_fields = ['status', 'created_by', 'assigned_to', 'created_at', 'updated_at']

    def get_can_edit(self, obj):
        request = self.context.get('request')
        return obj.can_edit(request.user) if request else False

    def get_can_delete(self, obj):
        request = self.context.get('request')
        return obj.can_delete(request.user) if request else False

    def get_available_statuses(self, obj):
        request = self.context.get('request')
        return obj.allowed_status_transitions(request.user) if request else []


class AuditLogSerializer(serializers.ModelSerializer):
    user = UserShortSerializer(read_only=True)

    class Meta:
        model = AuditLog
        fields = '__all__'


class ProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)

    class Meta:
        model = Profile
        fields = ['id', 'username', 'role', 'items_per_page', 'email_notifications']
        read_only_fields = ['role']
