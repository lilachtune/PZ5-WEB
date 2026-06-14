"""
Классы прав доступа для REST API.

Бизнес-логика (кто может смотреть/редактировать/удалять) реализована
в методах моделей Ticket и Comment (can_view, can_edit, can_delete,
can_change_status) — здесь эти методы вызываются, чтобы не дублировать
правила между веб-интерфейсом и API.
"""

from rest_framework import permissions


class IsPortalAdmin(permissions.BasePermission):
    """Доступ только пользователям с ролью "Администратор"."""

    def has_permission(self, request, view):
        user = request.user
        profile = getattr(user, 'profile', None)
        return bool(user and user.is_authenticated and profile and profile.is_admin)


class TicketPermission(permissions.BasePermission):
    """
    Права доступа к заявкам через API.

    - Любой авторизованный пользователь может создавать заявки и видеть
      список (queryset уже отфильтрован в TicketViewSet.get_queryset).
    - На уровне объекта используются методы модели Ticket:
      can_view / can_edit / can_delete.
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return obj.can_view(request.user)
        if request.method == 'DELETE':
            return obj.can_delete(request.user)
        # PUT/PATCH — редактирование содержимого заявки
        return obj.can_edit(request.user)


class CommentPermission(permissions.BasePermission):
    """
    Права доступа к комментариям через API.

    - Создавать комментарий может любой пользователь, имеющий доступ
      к соответствующей заявке (проверяется во view при создании).
    - Удалять комментарий может его автор или администратор
      (Comment.can_delete).
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return obj.ticket.can_view(request.user)
        if request.method == 'DELETE':
            return obj.can_delete(request.user)
        return obj.author_id == request.user.id
