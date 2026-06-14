"""
Модели приложения «Корпоративный портал заявок».

Состав:
  - Profile       — роль пользователя и его персональные настройки;
  - Ticket        — заявка на внутренний сервис;
  - Comment       — комментарий к заявке;
  - TicketHistory — история изменений заявки (кто, что и когда изменил);
  - AuditLog      — журнал аудита действий (заполняется middleware).
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class Profile(models.Model):
    """
    Профиль пользователя: роль в системе + персональные настройки.

    Роли:
      - user      — обычный пользователь, создаёт и видит только свои заявки;
      - moderator — видит и обрабатывает все заявки, меняет статусы,
                     назначает исполнителей;
      - admin     — полный доступ, включая удаление заявок/комментариев
                     и операции, ограниченные рабочим временем.
    """

    ROLE_USER = 'user'
    ROLE_MODERATOR = 'moderator'
    ROLE_ADMIN = 'admin'

    ROLE_CHOICES = [
        (ROLE_USER, 'Пользователь'),
        (ROLE_MODERATOR, 'Модератор'),
        (ROLE_ADMIN, 'Администратор'),
    ]

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='profile', verbose_name='Пользователь',
    )
    role = models.CharField('Роль', max_length=20, choices=ROLE_CHOICES, default=ROLE_USER)

    # --- Пользовательские настройки ---
    items_per_page = models.PositiveSmallIntegerField('Заявок на странице', default=10)
    email_notifications = models.BooleanField('Уведомления по e-mail', default=True)

    class Meta:
        verbose_name = 'Профиль'
        verbose_name_plural = 'Профили'

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.user.is_superuser

    @property
    def is_moderator(self) -> bool:
        return self.role in (self.ROLE_MODERATOR, self.ROLE_ADMIN) or self.user.is_superuser


class Ticket(models.Model):
    """Заявка на внутренний корпоративный сервис."""

    STATUS_NEW = 'new'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_RESOLVED = 'resolved'
    STATUS_REJECTED = 'rejected'
    STATUS_CLOSED = 'closed'

    STATUS_CHOICES = [
        (STATUS_NEW, 'Новая'),
        (STATUS_IN_PROGRESS, 'В работе'),
        (STATUS_RESOLVED, 'Решена'),
        (STATUS_REJECTED, 'Отклонена'),
        (STATUS_CLOSED, 'Закрыта'),
    ]

    # Допустимые переходы статусов для модераторов/администраторов.
    # Администратор может перевести заявку в любой статус из списка,
    # модератор — только согласно этой карте переходов.
    TRANSITIONS = {
        STATUS_NEW: [STATUS_IN_PROGRESS, STATUS_REJECTED],
        STATUS_IN_PROGRESS: [STATUS_RESOLVED, STATUS_REJECTED],
        STATUS_RESOLVED: [STATUS_CLOSED, STATUS_IN_PROGRESS],
        STATUS_REJECTED: [],
        STATUS_CLOSED: [],
    }

    PRIORITY_LOW = 'low'
    PRIORITY_MEDIUM = 'medium'
    PRIORITY_HIGH = 'high'
    PRIORITY_CRITICAL = 'critical'

    PRIORITY_CHOICES = [
        (PRIORITY_LOW, 'Низкий'),
        (PRIORITY_MEDIUM, 'Средний'),
        (PRIORITY_HIGH, 'Высокий'),
        (PRIORITY_CRITICAL, 'Критический'),
    ]

    SERVICE_IT = 'it'
    SERVICE_HR = 'hr'
    SERVICE_ADMIN_OFFICE = 'admin_office'
    SERVICE_FINANCE = 'finance'
    SERVICE_OTHER = 'other'

    SERVICE_CHOICES = [
        (SERVICE_IT, 'IT-поддержка'),
        (SERVICE_HR, 'HR'),
        (SERVICE_ADMIN_OFFICE, 'Административно-хозяйственный отдел'),
        (SERVICE_FINANCE, 'Финансы'),
        (SERVICE_OTHER, 'Другое'),
    ]

    # Сколько минут после создания заявки автор может её редактировать,
    # пока заявка находится в статусе "Новая".
    EDIT_WINDOW_MINUTES = 30

    title = models.CharField('Заголовок', max_length=200)
    description = models.TextField('Описание')
    service = models.CharField('Сервис', max_length=30, choices=SERVICE_CHOICES)
    status = models.CharField('Статус', max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW)
    priority = models.CharField('Приоритет', max_length=20, choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM)
    attachment = models.FileField('Файл', upload_to='ticket_attachments/%Y/%m/', blank=True, null=True)

    created_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='created_tickets', verbose_name='Автор',
    )
    assigned_to = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_tickets', verbose_name='Исполнитель',
    )

    created_at = models.DateTimeField('Создана', auto_now_add=True)
    updated_at = models.DateTimeField('Изменена', auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Заявка'
        verbose_name_plural = 'Заявки'

    def __str__(self):
        return f'#{self.pk} {self.title}'

    # -- Бизнес-правила доступа -------------------------------------------------

    @property
    def is_within_edit_window(self) -> bool:
        """True, если с момента создания заявки не прошло EDIT_WINDOW_MINUTES."""
        return timezone.now() <= self.created_at + timedelta(minutes=self.EDIT_WINDOW_MINUTES)

    def can_view(self, user) -> bool:
        """Просматривать заявку могут автор, модераторы и администраторы."""
        profile = getattr(user, 'profile', None)
        if profile and profile.is_moderator:
            return True
        return self.created_by_id == user.id

    def can_edit(self, user) -> bool:
        """
        Редактировать содержимое заявки (заголовок, описание, сервис,
        приоритет, файл) может:
          - администратор — всегда;
          - автор — только пока заявка в статусе "Новая" и не прошло
            EDIT_WINDOW_MINUTES минут с момента создания.
        """
        profile = getattr(user, 'profile', None)
        if profile and profile.is_admin:
            return True
        return (
            self.created_by_id == user.id
            and self.status == self.STATUS_NEW
            and self.is_within_edit_window
        )

    def can_delete(self, user) -> bool:
        """Удалять заявки может только администратор."""
        profile = getattr(user, 'profile', None)
        return bool(profile and profile.is_admin)

    def allowed_status_transitions(self, user):
        """Возвращает список статусов, в которые user может перевести заявку."""
        return [
            status for status, _ in self.STATUS_CHOICES
            if self.can_change_status(user, status)
        ]

    def can_change_status(self, user, new_status: str) -> bool:
        """
        Проверяет, может ли user перевести заявку в new_status.

          - администратор — может выполнить любой переход из TRANSITIONS
            для текущего статуса, плюс отмена своих заявок;
          - модератор — только переходы, разрешённые TRANSITIONS;
          - автор заявки — может отменить (перевести в "Отклонена")
            собственную заявку, пока она в статусе "Новая".
        """
        if new_status == self.status:
            return False
        if new_status not in dict(self.STATUS_CHOICES):
            return False

        profile = getattr(user, 'profile', None)
        allowed_for_status = self.TRANSITIONS.get(self.status, [])

        if profile and (profile.is_moderator or profile.is_admin):
            return new_status in allowed_for_status

        # Обычный пользователь может отказаться от собственной новой заявки
        if (
            self.created_by_id == user.id
            and self.status == self.STATUS_NEW
            and new_status == self.STATUS_REJECTED
        ):
            return True

        return False


class Comment(models.Model):
    """Комментарий к заявке."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name='comments', verbose_name='Заявка')
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name='comments', verbose_name='Автор')
    text = models.TextField('Текст')
    created_at = models.DateTimeField('Создан', auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Комментарий'
        verbose_name_plural = 'Комментарии'

    def __str__(self):
        return f'Комментарий #{self.pk} к заявке #{self.ticket_id}'

    def can_delete(self, user) -> bool:
        """Удалить комментарий может его автор или администратор."""
        profile = getattr(user, 'profile', None)
        return bool((profile and profile.is_admin) or self.author_id == user.id)


class TicketHistory(models.Model):
    """Запись истории изменений заявки (создаётся автоматически во views)."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name='history', verbose_name='Заявка')
    changed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='ticket_changes', verbose_name='Кто изменил',
    )
    field_name = models.CharField('Изменённое поле', max_length=50)
    old_value = models.CharField('Старое значение', max_length=255, blank=True)
    new_value = models.CharField('Новое значение', max_length=255, blank=True)
    changed_at = models.DateTimeField('Когда', auto_now_add=True)

    class Meta:
        ordering = ['-changed_at']
        verbose_name = 'Запись истории'
        verbose_name_plural = 'История изменений'

    def __str__(self):
        return f'Заявка #{self.ticket_id}: {self.field_name} "{self.old_value}" -> "{self.new_value}"'


class AuditLog(models.Model):
    """
    Запись журнала аудита.

    Создаётся middleware AuditLogMiddleware для каждого обработанного
    HTTP-запроса (кроме статики и медиа).
    """

    RESULT_SUCCESS = 'success'
    RESULT_DENIED = 'denied'
    RESULT_RATE_LIMITED = 'rate_limited'
    RESULT_ERROR = 'error'

    RESULT_CHOICES = [
        (RESULT_SUCCESS, 'Успешно'),
        (RESULT_DENIED, 'Отказано в доступе'),
        (RESULT_RATE_LIMITED, 'Превышен лимит запросов'),
        (RESULT_ERROR, 'Ошибка'),
    ]

    request_id = models.CharField('ID запроса', max_length=40, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='audit_logs', verbose_name='Пользователь',
    )
    ip_address = models.GenericIPAddressField('IP-адрес', null=True, blank=True)
    user_agent = models.CharField('User-Agent', max_length=512, blank=True)
    method = models.CharField('Метод', max_length=10)
    path = models.CharField('Путь', max_length=255)
    status_code = models.PositiveIntegerField('Код ответа', null=True, blank=True)
    result = models.CharField('Результат', max_length=20, choices=RESULT_CHOICES, blank=True)
    created_at = models.DateTimeField('Время', auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Запись аудита'
        verbose_name_plural = 'Журнал аудита'

    def __str__(self):
        return f'[{self.request_id}] {self.method} {self.path} -> {self.status_code}'
