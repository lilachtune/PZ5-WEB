"""
Кастомные middleware «Корпоративного портала заявок».

В проекте реализовано пять middleware (см. settings.MIDDLEWARE для порядка
их подключения):

  1. RequestIDMiddleware              — генерирует request_id, прокидывает
                                         его в логи (через contextvar) и
                                         возвращает в заголовке ответа.
  2. AutoUserMiddleware                — автоматически определяет
                                         пользователя и его роль, гарантирует
                                         наличие Profile.
  3. WorkingHoursRestrictionMiddleware — запрещает "опасные" операции
                                         не-администраторам вне рабочего
                                         времени.
  4. RateLimitMiddleware               — ограничивает частоту запросов
                                         к отдельным endpoint'ам.
  5. AuditLogMiddleware                — пишет в AuditLog информацию о
                                         каждом запросе (IP, User-Agent,
                                         метод, путь, результат).
"""

import logging
import uuid

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponseForbidden, JsonResponse
from django.utils import timezone

from .models import AuditLog, Profile
from .request_context import request_id_ctx_var

logger = logging.getLogger('tickets')


def get_client_ip(request) -> str:
    """
    Возвращает IP-адрес клиента.

    Если запрос прошёл через обратный проксирующий сервер (заголовок
    X-Forwarded-For), берётся первый адрес из этого заголовка — иначе
    используется REMOTE_ADDR.
    """
    forwarded = request.headers.get('X-Forwarded-For')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


# =============================================================================
# 1. RequestIDMiddleware
# =============================================================================

class RequestIDMiddleware:
    """
    Генерирует уникальный идентификатор запроса (request id).

    - Если клиент передал заголовок X-Request-ID, используется он
      (удобно для сквозной трассировки между сервисами).
    - Иначе генерируется новый uuid4.

    Идентификатор:
      - сохраняется в request.request_id для использования другими
        middleware и view;
      - помещается в contextvar request_id_ctx_var, откуда его подхватывает
        RequestIDLogFilter и добавляет во все строки лога, созданные при
        обработке этого запроса;
      - возвращается клиенту в заголовке ответа X-Request-ID.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get('X-Request-ID') or uuid.uuid4().hex
        request.request_id = request_id

        token = request_id_ctx_var.set(request_id)
        try:
            response = self.get_response(request)
        finally:
            # Обязательно очищаем contextvar, чтобы request_id одного запроса
            # не "просочился" в логи другого (важно при использовании async).
            request_id_ctx_var.reset(token)

        response['X-Request-ID'] = request_id
        return response


# =============================================================================
# 2. AutoUserMiddleware
# =============================================================================

class AutoUserMiddleware:
    """
    Автоматическое определение пользователя и его роли.

    Должна выполняться ПОСЛЕ django.contrib.auth.middleware.
    AuthenticationMiddleware, так как использует уже установленный
    request.user.

    Что делает:
      1. Если пользователь не авторизован через сессию (например, запрос
         к API от внешнего скрипта), пытается определить его по заголовку
         "X-Api-User" (имя пользователя). Это упрощённый механизм
         автоопределения пользователя, доступный ТОЛЬКО при DEBUG=True,
         чтобы не превращать его в "бэкдор" в продакшене.
      2. Для авторизованного пользователя гарантирует наличие связанного
         объекта Profile — создаёт его, если он отсутствует (например,
         для суперпользователя, созданного через createsuperuser до того,
         как сработал сигнал создания профиля).
      3. Записывает в request.user_role "человекочитаемую" роль текущего
         пользователя: 'anonymous' / 'user' / 'moderator' / 'admin'.
         Этим значением пользуются WorkingHoursRestrictionMiddleware и
         шаблоны, чтобы не выполнять лишние запросы к БД.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user

        # Резервный способ автоопределения пользователя для API-клиентов,
        # которые не используют сессионную авторизацию.
        if settings.DEBUG and (not user or not user.is_authenticated):
            api_username = request.headers.get('X-Api-User')
            if api_username:
                from django.contrib.auth.models import User
                try:
                    request.user = User.objects.get(username=api_username)
                    user = request.user
                except User.DoesNotExist:
                    logger.debug('Заголовок X-Api-User указывает на неизвестного пользователя: %s', api_username)

        if user and user.is_authenticated:
            profile, created = Profile.objects.get_or_create(user=user)
            if created:
                logger.info('Создан профиль для пользователя %s с ролью по умолчанию', user.username)
            request.user_role = profile.role
        else:
            request.user_role = 'anonymous'

        return self.get_response(request)


# =============================================================================
# 3. WorkingHoursRestrictionMiddleware
# =============================================================================

class WorkingHoursRestrictionMiddleware:
    """
    Запрещает "опасные" операции для не-администраторов вне рабочего
    времени.

    Список опасных операций берётся из settings.DANGEROUS_OPERATIONS:
    каждая запись описывает HTTP-метод(ы) и регулярное выражение пути,
    а также (опционально) список значений параметра "status", при которых
    операция считается опасной (например, закрытие/отклонение заявки).

    Рабочее время задаётся в settings:
      WORKING_DAYS        — список рабочих дней недели (0 = понедельник);
      WORKING_HOURS_START — час начала рабочего дня (включительно);
      WORKING_HOURS_END   — час окончания рабочего дня (исключительно).

    Если операция признана опасной, текущий пользователь — не
    администратор (request.user_role != 'admin') и текущее время вне
    рабочего окна — запрос блокируется с кодом 403.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _matches_dangerous_rule(self, request) -> bool:
        for rule in getattr(settings, 'DANGEROUS_OPERATIONS', []):
            if request.method not in rule.get('methods', []):
                continue
            if not rule['pattern'].match(request.path):
                continue

            statuses = rule.get('statuses')
            if statuses is not None and request.POST.get('status') not in statuses:
                continue

            return True
        return False

    def _is_working_time(self, now) -> bool:
        if now.weekday() not in settings.WORKING_DAYS:
            return False
        return settings.WORKING_HOURS_START <= now.hour < settings.WORKING_HOURS_END

    def __call__(self, request):
        is_admin = getattr(request, 'user_role', 'anonymous') == 'admin'

        if not is_admin and self._matches_dangerous_rule(request):
            now = timezone.localtime()
            if not self._is_working_time(now):
                logger.warning(
                    'Опасная операция %s %s отклонена вне рабочего времени (пользователь: %s)',
                    request.method, request.path,
                    request.user if request.user.is_authenticated else 'anonymous',
                )
                return HttpResponseForbidden(
                    'Данная операция считается опасной и доступна не-администраторам '
                    f'только в рабочее время ({settings.WORKING_HOURS_START}:00–'
                    f'{settings.WORKING_HOURS_END}:00, будни). '
                    'Обратитесь к администратору портала.'
                )

        return self.get_response(request)


# =============================================================================
# 4. RateLimitMiddleware
# =============================================================================

class RateLimitMiddleware:
    """
    Ограничивает частоту запросов к отдельным endpoint'ам.

    Правила берутся из settings.RATE_LIMIT_RULES. Каждое правило:
      path_prefix — начало пути запроса;
      path_suffix — (опционально) конец пути запроса;
      methods     — список HTTP-методов, к которым применяется правило;
      limit       — максимум запросов за период;
      period      — длина периода в секундах.

    Клиент определяется как:
      - "user:<id>" для авторизованных пользователей;
      - "ip:<адрес>" для анонимных запросов.

    Счётчик хранится в кэше Django: при первом запросе создаётся запись
    со значением 0 и временем жизни period, далее счётчик увеличивается
    на 1 при каждом запросе. Когда счётчик достигает limit, запрос
    отклоняется с кодом 429, и до истечения period новые запросы по
    этому правилу также блокируются.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _client_id(self, request) -> str:
        if request.user and request.user.is_authenticated:
            return f'user:{request.user.id}'
        return f'ip:{get_client_ip(request)}'

    def __call__(self, request):
        for index, rule in enumerate(getattr(settings, 'RATE_LIMIT_RULES', [])):
            if request.method not in rule.get('methods', []):
                continue
            if not request.path.startswith(rule['path_prefix']):
                continue
            if rule.get('path_suffix') and not request.path.endswith(rule['path_suffix']):
                continue

            cache_key = f'ratelimit:{index}:{self._client_id(request)}'
            count = cache.get(cache_key)

            if count is None:
                # Первый запрос в новом окне — заводим счётчик с TTL = period
                cache.set(cache_key, 1, timeout=rule['period'])
                count = 1
            else:
                count = cache.incr(cache_key)

            if count > rule['limit']:
                logger.warning(
                    'Превышен лимит запросов (%s/%s за %s сек) для %s по пути %s',
                    count, rule['limit'], rule['period'], self._client_id(request), request.path,
                )
                return JsonResponse(
                    {'detail': 'Превышен лимит частоты запросов. Попробуйте позже.'},
                    status=429,
                )

        return self.get_response(request)


# =============================================================================
# 5. AuditLogMiddleware
# =============================================================================

class AuditLogMiddleware:
    """
    Записывает в AuditLog информацию о каждом обработанном запросе:
    request_id, пользователь, IP-адрес, User-Agent, метод, путь, код
    ответа и итоговый результат.

    Результат (поле result) определяется по коду ответа:
      - < 400               -> success
      - 401 или 403         -> denied
      - 429                 -> rate_limited
      - остальные >= 400    -> error

    Запросы к статике и медиа (/static/, /media/) не логируются, чтобы
    не засорять журнал аудита.

    Эта middleware выполняется последней в цепочке, поэтому видит
    финальный код ответа — в том числе если запрос был заблокирован
    предыдущими middleware (403 от WorkingHoursRestrictionMiddleware,
    429 от RateLimitMiddleware и т.п.).
    """

    SKIP_PREFIXES = ('/static/', '/media/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if request.path.startswith(self.SKIP_PREFIXES):
            return response

        status_code = response.status_code
        if status_code < 400:
            result = AuditLog.RESULT_SUCCESS
        elif status_code in (401, 403):
            result = AuditLog.RESULT_DENIED
        elif status_code == 429:
            result = AuditLog.RESULT_RATE_LIMITED
        else:
            result = AuditLog.RESULT_ERROR

        try:
            AuditLog.objects.create(
                request_id=getattr(request, 'request_id', ''),
                user=request.user if request.user.is_authenticated else None,
                ip_address=get_client_ip(request) or None,
                user_agent=request.headers.get('User-Agent', '')[:512],
                method=request.method,
                path=request.path,
                status_code=status_code,
                result=result,
            )
        except Exception:  # noqa: BLE001 — аудит не должен "ронять" ответ
            logger.exception('Не удалось записать запись в журнал аудита')

        logger.info('%s %s -> %s (%s)', request.method, request.path, status_code, result)
        return response
