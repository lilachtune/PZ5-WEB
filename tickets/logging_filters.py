import logging

from .request_context import get_request_id


class RequestIDLogFilter(logging.Filter):
    """
    Добавляет атрибут request_id в каждую запись лога.

    Подключается ко всем хендлерам в LOGGING (settings.py), благодаря
    чему в консоли видно, какие строки лога относятся к одному и тому
    же HTTP-запросу.
    """

    def filter(self, record):
        record.request_id = get_request_id()
        return True
