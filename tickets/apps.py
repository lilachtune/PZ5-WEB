from django.apps import AppConfig


class TicketsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tickets'
    verbose_name = 'Корпоративный портал заявок'

    def ready(self):
        # Подключаем сигналы (автосоздание профиля пользователя)
        import tickets.signals  # noqa: F401
