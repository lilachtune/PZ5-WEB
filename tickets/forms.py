from django import forms
from django.contrib.auth.models import User

from .models import Comment, Ticket


class TicketForm(forms.ModelForm):
    """Форма создания и редактирования заявки."""

    class Meta:
        model = Ticket
        fields = ['title', 'description', 'service', 'priority', 'attachment']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 5}),
            'service': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'attachment': forms.ClearableFileInput(attrs={'class': 'form-control'}),
        }


class CommentForm(forms.ModelForm):
    """Форма добавления комментария к заявке."""

    class Meta:
        model = Comment
        fields = ['text']
        widgets = {
            'text': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 2, 'placeholder': 'Ваш комментарий...',
            }),
        }


class TicketStatusForm(forms.Form):
    """Форма смены статуса заявки (доступные варианты ограничиваются во view)."""

    status = forms.ChoiceField(choices=Ticket.STATUS_CHOICES, label='Новый статус',
                                widget=forms.Select(attrs={'class': 'form-select'}))


class TicketAssignForm(forms.Form):
    """Форма назначения исполнителя заявки (для панели модератора)."""

    assigned_to = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        label='Исполнитель',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, moderators_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_to'].queryset = moderators_qs if moderators_qs is not None else User.objects.none()
