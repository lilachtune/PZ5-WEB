"""
ViewSet'ы REST API «Корпоративного портала заявок».

Права доступа реализованы через те же методы моделей, что и для
веб-интерфейса (Ticket.can_view/can_edit/can_delete/can_change_status,
Comment.can_delete) — см. tickets/permissions.py.
"""

from django.contrib.auth.models import User
from rest_framework import permissions, viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import AuditLog, Comment, Profile, Ticket, TicketHistory
from .permissions import CommentPermission, IsPortalAdmin, TicketPermission
from .serializers import (
    AuditLogSerializer,
    CommentSerializer,
    ProfileSerializer,
    TicketHistorySerializer,
    TicketSerializer,
)


class TicketViewSet(viewsets.ModelViewSet):
    """
    CRUD по заявкам.

    Фильтры через query-параметры: ?status=, ?service=, ?priority=.
    Обычные пользователи видят только свои заявки, модераторы и
    администраторы — все.
    """

    serializer_class = TicketSerializer
    permission_classes = [TicketPermission]

    def get_queryset(self):
        user = self.request.user
        qs = Ticket.objects.select_related('created_by', 'assigned_to')

        if not user.profile.is_moderator:
            qs = qs.filter(created_by=user)

        for field in ('status', 'service', 'priority'):
            value = self.request.query_params.get(field)
            if value:
                qs = qs.filter(**{field: value})

        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        ticket = self.get_object()
        if not ticket.can_edit(self.request.user):
            raise PermissionDenied('Редактирование этой заявки недоступно для вашей роли/статуса/времени.')
        serializer.save()

    def perform_destroy(self, instance):
        if not instance.can_delete(self.request.user):
            raise PermissionDenied('Удаление заявки доступно только администратору.')
        instance.delete()


class CommentViewSet(viewsets.ModelViewSet):
    """CRUD по комментариям. Создание/просмотр — в рамках доступных заявок."""

    serializer_class = CommentSerializer
    permission_classes = [CommentPermission]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        qs = Comment.objects.select_related('author', 'ticket')

        if not user.profile.is_moderator:
            qs = qs.filter(ticket__created_by=user)

        ticket_id = self.request.query_params.get('ticket')
        if ticket_id:
            qs = qs.filter(ticket_id=ticket_id)

        return qs

    def perform_create(self, serializer):
        ticket = serializer.validated_data.get('ticket')
        if ticket is None:
            raise ValidationError({'ticket': 'Необходимо указать заявку.'})
        if not ticket.can_view(self.request.user):
            raise PermissionDenied('Нет доступа к этой заявке.')
        serializer.save(author=self.request.user)

    def perform_destroy(self, instance):
        if not instance.can_delete(self.request.user):
            raise PermissionDenied('Удалить комментарий может только его автор или администратор.')
        instance.delete()


class TicketHistoryViewSet(viewsets.ReadOnlyModelViewSet):
    """История изменений заявок (только просмотр)."""

    serializer_class = TicketHistorySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = TicketHistory.objects.select_related('changed_by', 'ticket')

        if not user.profile.is_moderator:
            qs = qs.filter(ticket__created_by=user)

        ticket_id = self.request.query_params.get('ticket')
        if ticket_id:
            qs = qs.filter(ticket_id=ticket_id)

        return qs


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Журнал аудита (только просмотр), доступен только администраторам."""

    serializer_class = AuditLogSerializer
    permission_classes = [IsPortalAdmin]
    queryset = AuditLog.objects.select_related('user').all()


class ProfileViewSet(viewsets.ReadOnlyModelViewSet):
    """Профили пользователей. Администратор видит все, остальные — только свой."""

    serializer_class = ProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.profile.is_admin:
            return Profile.objects.select_related('user').all()
        return Profile.objects.filter(user=user)
