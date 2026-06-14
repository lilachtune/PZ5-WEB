from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """
    При создании нового пользователя автоматически создаёт связанный
    объект Profile с ролью "Пользователь" (роль по умолчанию).

    Для существующих пользователей, у которых профиль ещё не был создан
    (например, суперпользователь, созданный командой createsuperuser до
    появления сигнала), профиль будет создан middleware AutoUserMiddleware
    при первом запросе.
    """
    if created:
        Profile.objects.get_or_create(user=instance)
