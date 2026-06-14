"""
Представления веб-интерфейса «Корпоративного портала заявок».

Доступ к действиям проверяется через методы моделей (Ticket.can_view,
can_edit, can_delete, can_change_status, Comment.can_delete) и через
Profile.is_moderator / Profile.is_admin — единообразно с REST API
(см. tickets/permissions.py).
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from .forms import CommentForm, TicketAssignForm, TicketForm, TicketStatusForm
from .models import Comment, Ticket, TicketHistory


@login_required
def ticket_list(request):
    """
    Список заявок с фильтрами по статусу, сервису и приоритету.

    - Обычный пользователь видит только свои заявки.
    - Модератор и администратор видят все заявки и могут дополнительно
      включить фильтр "только мои заявки" (заявки, где он автор).
    """
    profile = request.user.profile

    qs = Ticket.objects.select_related('created_by', 'assigned_to')
    if not profile.is_moderator:
        qs = qs.filter(created_by=request.user)
    elif request.GET.get('mine'):
        qs = qs.filter(created_by=request.user)

    status = request.GET.get('status')
    service = request.GET.get('service')
    priority = request.GET.get('priority')

    if status:
        qs = qs.filter(status=status)
    if service:
        qs = qs.filter(service=service)
    if priority:
        qs = qs.filter(priority=priority)

    paginator = Paginator(qs, profile.items_per_page or 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    # Параметры фильтра без "page" — чтобы сохранять фильтр при переключении страниц
    query_without_page = request.GET.copy()
    query_without_page.pop('page', None)

    return render(request, 'tickets/ticket_list.html', {
        'page_obj': page_obj,
        'status_choices': Ticket.STATUS_CHOICES,
        'service_choices': Ticket.SERVICE_CHOICES,
        'priority_choices': Ticket.PRIORITY_CHOICES,
        'current_filters': request.GET,
        'extra_query': query_without_page,
    })


@login_required
def ticket_detail(request, pk):
    """Карточка заявки: данные, история изменений, комментарии."""
    ticket = get_object_or_404(Ticket.objects.select_related('created_by', 'assigned_to'), pk=pk)

    if not ticket.can_view(request.user):
        raise PermissionDenied('У вас нет доступа к этой заявке.')

    comment_form = CommentForm()

    if request.method == 'POST' and 'add_comment' in request.POST:
        comment_form = CommentForm(request.POST)
        if comment_form.is_valid():
            comment = comment_form.save(commit=False)
            comment.ticket = ticket
            comment.author = request.user
            comment.save()
            messages.success(request, 'Комментарий добавлен.')
            return redirect('ticket_detail', pk=pk)

    profile = request.user.profile
    moderators = User.objects.filter(profile__role__in=['moderator', 'admin']).order_by('username')

    return render(request, 'tickets/ticket_detail.html', {
        'ticket': ticket,
        'comments': ticket.comments.select_related('author'),
        'history': ticket.history.select_related('changed_by'),
        'comment_form': comment_form,
        'can_edit': ticket.can_edit(request.user),
        'can_delete': ticket.can_delete(request.user),
        'is_moderator': profile.is_moderator,
        'available_statuses': ticket.allowed_status_transitions(request.user),
        'status_form': TicketStatusForm(),
        'assign_form': TicketAssignForm(moderators_qs=moderators, initial={'assigned_to': ticket.assigned_to_id}),
    })


@login_required
def ticket_create(request):
    """Создание новой заявки. Автор — текущий пользователь."""
    if request.method == 'POST':
        form = TicketForm(request.POST, request.FILES)
        if form.is_valid():
            ticket = form.save(commit=False)
            ticket.created_by = request.user
            ticket.save()

            TicketHistory.objects.create(
                ticket=ticket, changed_by=request.user,
                field_name='status', old_value='', new_value=ticket.get_status_display(),
            )

            messages.success(request, f'Заявка #{ticket.pk} создана.')
            return redirect('ticket_detail', pk=ticket.pk)
    else:
        form = TicketForm()

    return render(request, 'tickets/ticket_form.html', {'form': form, 'is_create': True})


@login_required
def ticket_edit(request, pk):
    """
    Редактирование заявки.

    Доступно автору заявки в статусе "Новая" в течение
    Ticket.EDIT_WINDOW_MINUTES минут с момента создания, либо
    администратору — без ограничений.
    """
    ticket = get_object_or_404(Ticket, pk=pk)

    if not ticket.can_edit(request.user):
        raise PermissionDenied(
            'Редактирование запрещено: либо вы не автор заявки, либо заявка уже '
            'находится в обработке, либо истекло время редактирования '
            f'({Ticket.EDIT_WINDOW_MINUTES} минут с момента создания).'
        )

    if request.method == 'POST':
        form = TicketForm(request.POST, request.FILES, instance=ticket)
        if form.is_valid():
            tracked_fields = ('title', 'description', 'service', 'priority')
            old_values = {field: getattr(ticket, field) for field in tracked_fields}

            ticket = form.save()

            for field in tracked_fields:
                old_value = old_values[field]
                new_value = getattr(ticket, field)
                if str(old_value) != str(new_value):
                    TicketHistory.objects.create(
                        ticket=ticket, changed_by=request.user,
                        field_name=field, old_value=str(old_value), new_value=str(new_value),
                    )

            messages.success(request, 'Заявка обновлена.')
            return redirect('ticket_detail', pk=ticket.pk)
    else:
        form = TicketForm(instance=ticket)

    return render(request, 'tickets/ticket_form.html', {'form': form, 'is_create': False, 'ticket': ticket})


@login_required
def ticket_delete(request, pk):
    """Удаление заявки. Доступно только администратору (Ticket.can_delete)."""
    ticket = get_object_or_404(Ticket, pk=pk)

    if not ticket.can_delete(request.user):
        raise PermissionDenied('Удаление заявок доступно только администратору.')

    if request.method == 'POST':
        ticket_id = ticket.pk
        ticket.delete()
        messages.success(request, f'Заявка #{ticket_id} удалена.')
        return redirect('ticket_list')

    return render(request, 'tickets/ticket_confirm_delete.html', {'ticket': ticket})


@login_required
def ticket_change_status(request, pk):
    """
    Смена статуса заявки.

    Допустимые переходы зависят от роли и текущего статуса
    (Ticket.can_change_status). Если новый статус — "Закрыта" или
    "Отклонена", операция считается "опасной" и для не-администраторов
    может быть заблокирована middleware WorkingHoursRestrictionMiddleware
    вне рабочего времени.
    """
    ticket = get_object_or_404(Ticket, pk=pk)

    if request.method == 'POST':
        form = TicketStatusForm(request.POST)
        if form.is_valid():
            new_status = form.cleaned_data['status']

            if not ticket.can_change_status(request.user, new_status):
                raise PermissionDenied('Такой переход статуса недоступен для вашей роли или текущего статуса заявки.')

            old_status = ticket.get_status_display()
            ticket.status = new_status
            ticket.save(update_fields=['status', 'updated_at'])

            TicketHistory.objects.create(
                ticket=ticket, changed_by=request.user,
                field_name='status', old_value=old_status, new_value=ticket.get_status_display(),
            )

            messages.success(request, f'Статус заявки изменён: «{old_status}» → «{ticket.get_status_display()}».')

    return redirect('ticket_detail', pk=pk)


@login_required
def ticket_assign(request, pk):
    """Назначение исполнителя заявки. Доступно модераторам и администраторам."""
    ticket = get_object_or_404(Ticket, pk=pk)
    profile = request.user.profile

    if not profile.is_moderator:
        raise PermissionDenied('Назначать исполнителей могут только модераторы и администраторы.')

    if request.method == 'POST':
        moderators = User.objects.filter(profile__role__in=['moderator', 'admin'])
        form = TicketAssignForm(request.POST, moderators_qs=moderators)
        if form.is_valid():
            old_assignee = ticket.assigned_to
            new_assignee = form.cleaned_data['assigned_to']

            if old_assignee != new_assignee:
                ticket.assigned_to = new_assignee
                ticket.save(update_fields=['assigned_to', 'updated_at'])

                TicketHistory.objects.create(
                    ticket=ticket, changed_by=request.user,
                    field_name='assigned_to',
                    old_value=old_assignee.username if old_assignee else '',
                    new_value=new_assignee.username if new_assignee else '',
                )
                messages.success(request, 'Исполнитель заявки обновлён.')

    return redirect('ticket_detail', pk=pk)


@login_required
def comment_delete(request, pk, comment_pk):
    """
    Удаление комментария.

    Доступно автору комментария или администратору (Comment.can_delete).
    Эта операция входит в список "опасных" и для не-администраторов может
    быть заблокирована вне рабочего времени.
    """
    ticket = get_object_or_404(Ticket, pk=pk)
    comment = get_object_or_404(Comment, pk=comment_pk, ticket=ticket)

    if not comment.can_delete(request.user):
        raise PermissionDenied('Удалить комментарий может только его автор или администратор.')

    if request.method == 'POST':
        comment.delete()
        messages.success(request, 'Комментарий удалён.')

    return redirect('ticket_detail', pk=pk)


@login_required
def moderator_panel(request):
    """
    Панель модератора: нераспределённые заявки и заявки, назначенные
    текущему модератору/администратору.
    """
    profile = request.user.profile
    if not profile.is_moderator:
        raise PermissionDenied('Панель модератора доступна только модераторам и администраторам.')

    active_qs = (
        Ticket.objects
        .exclude(status__in=[Ticket.STATUS_CLOSED, Ticket.STATUS_REJECTED])
        .select_related('created_by', 'assigned_to')
    )

    unassigned = active_qs.filter(assigned_to__isnull=True)
    mine = active_qs.filter(assigned_to=request.user)

    moderators = User.objects.filter(profile__role__in=['moderator', 'admin']).order_by('username')

    return render(request, 'tickets/moderator_panel.html', {
        'unassigned': unassigned,
        'mine': mine,
        'moderators': moderators,
        'status_form': TicketStatusForm(),
    })
