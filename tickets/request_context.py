"""
Контекстная переменная для хранения текущего request_id.

RequestIDMiddleware записывает сюда идентификатор запроса при входе
и очищает при выходе. RequestIDLogFilter читает значение отсюда,
чтобы подставить request_id в каждую строку лога, независимо от того,
в каком модуле она формируется.
"""

import contextvars

request_id_ctx_var = contextvars.ContextVar('request_id', default='-')


def get_request_id() -> str:
    """Возвращает request_id текущего запроса или '-', если он не установлен."""
    return request_id_ctx_var.get()
