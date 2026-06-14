"""
Настройки Django-проекта «Корпоративный портал заявок».

Все специфичные для лабораторной работы настройки (middleware, лимиты
частоты запросов, рабочее время, список "опасных" операций) собраны
в конце файла и подробно прокомментированы.
"""

import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


# ВНИМАНИЕ: для учебного проекта ключ оставлен "как есть".
# Для реального использования обязательно замените на свой секрет
# и переопределите через переменную окружения.
SECRET_KEY = 'django-insecure-corp-portal-lab-secret-key'

DEBUG = True

ALLOWED_HOSTS = ['*']


# =============================================================================
# Приложения
# =============================================================================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',

    'tickets',
]


# =============================================================================
# Middleware
#
# ПОРЯДОК ВАЖЕН.
#
# 1. RequestIDMiddleware              — сразу после стандартных middleware
#                                        безопасности/сессий, чтобы request_id
#                                        был доступен максимально рано (в т.ч.
#                                        для логов CommonMiddleware и т.п.).
# 2. AutoUserMiddleware                — должна идти ПОСЛЕ
#                                        AuthenticationMiddleware, так как
#                                        читает/уточняет request.user.
# 3. WorkingHoursRestrictionMiddleware — зависит от request.user_role,
#                                        который выставляет AutoUserMiddleware.
# 4. RateLimitMiddleware               — может идти независимо, но логически
#                                        проверяется до выполнения "тяжёлой"
#                                        бизнес-логики.
# 5. AuditLogMiddleware                — последняя, чтобы видеть финальный
#                                        код ответа (в т.ч. после блокировок
#                                        предыдущими middleware).
# =============================================================================

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',

    # --- Кастомные middleware проекта ---
    'tickets.middleware.RequestIDMiddleware',
    'tickets.middleware.AutoUserMiddleware',
    'tickets.middleware.WorkingHoursRestrictionMiddleware',
    'tickets.middleware.RateLimitMiddleware',
    'tickets.middleware.AuditLogMiddleware',
]

ROOT_URLCONF = 'corp_portal.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'corp_portal.wsgi.application'


# =============================================================================
# База данных — для лабораторной работы используется SQLite
# =============================================================================

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# =============================================================================
# Локализация
# =============================================================================

LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Asia/Vladivostok'
USE_I18N = True
USE_TZ = True


# =============================================================================
# Статика и медиа (вложения заявок)
# =============================================================================

STATIC_URL = 'static/'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# =============================================================================
# Аутентификация
# =============================================================================

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'ticket_list'
LOGOUT_REDIRECT_URL = 'login'


# =============================================================================
# Django REST Framework
# =============================================================================

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
}


# =============================================================================
# Кэш — используется RateLimitMiddleware для подсчёта запросов
# =============================================================================

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'corp-portal-cache',
    }
}


# =============================================================================
# Настройки RateLimitMiddleware (4)
#
# Каждое правило применяется к запросам, у которых:
#   - метод входит в methods;
#   - путь начинается с path_prefix;
#   - (опционально) путь заканчивается на path_suffix.
#
# limit  — сколько запросов разрешено за период;
# period — длина периода в секундах (скользящее окно реализовано упрощённо:
#          счётчик сбрасывается через period секунд после первого запроса).
# =============================================================================

RATE_LIMIT_RULES = [
    # Не более 5 новых заявок в минуту от одного пользователя
    {
        'path_prefix': '/tickets/create/',
        'methods': ['POST'],
        'limit': 5,
        'period': 60,
    },
    # Не более 10 комментариев в минуту к заявкам
    {
        'path_prefix': '/tickets/',
        'path_suffix': '/comment/',
        'methods': ['POST'],
        'limit': 10,
        'period': 60,
    },
    # Не более 5 попыток входа за 5 минут с одного IP
    {
        'path_prefix': '/accounts/login/',
        'methods': ['POST'],
        'limit': 5,
        'period': 300,
    },
    # Не более 5 созданий заявок через API в минуту
    {
        'path_prefix': '/api/tickets/',
        'methods': ['POST'],
        'limit': 5,
        'period': 60,
    },
]


# =============================================================================
# Настройки WorkingHoursRestrictionMiddleware (5)
#
# Рабочее время, в которое "опасные" операции (см. DANGEROUS_OPERATIONS)
# разрешены НЕ-администраторам.
# WORKING_DAYS — дни недели по правилу Python (date.weekday()):
#   0 = понедельник, ..., 6 = воскресенье.
# =============================================================================

WORKING_HOURS_START = 9   # включительно
WORKING_HOURS_END = 18    # исключительно
WORKING_DAYS = [0, 1, 2, 3, 4]  # пн-пт


# =============================================================================
# Список "опасных" операций.
#
# Каждая запись:
#   methods  — список HTTP-методов;
#   pattern  — скомпилированное регулярное выражение для request.path;
#   statuses — (опционально) список значений POST-параметра "status",
#              которые делают операцию опасной (используется для смены
#              статуса заявки на "закрыта"/"отклонена").
#
# Для не-администраторов такие операции вне рабочего времени блокируются
# middleware WorkingHoursRestrictionMiddleware с кодом 403.
# =============================================================================

DANGEROUS_OPERATIONS = [
    # Удаление заявки (веб-интерфейс)
    {
        'methods': ['POST'],
        'pattern': re.compile(r'^/tickets/\d+/delete/$'),
    },
    # Перевод заявки в финальный статус "закрыта" или "отклонена"
    {
        'methods': ['POST'],
        'pattern': re.compile(r'^/tickets/\d+/status/$'),
        'statuses': ['closed', 'rejected'],
    },
    # Удаление комментария
    {
        'methods': ['POST'],
        'pattern': re.compile(r'^/tickets/\d+/comment/\d+/delete/$'),
    },
    # Удаление заявки через REST API
    {
        'methods': ['DELETE'],
        'pattern': re.compile(r'^/api/tickets/\d+/?$'),
    },
]


# =============================================================================
# Логирование.
#
# RequestIDLogFilter добавляет в каждую запись лога текущий request_id,
# сформированный RequestIDMiddleware (через contextvar), поэтому в консоли
# все строки, относящиеся к одному запросу, можно найти по одному ID.
# =============================================================================

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'request_id': {
            '()': 'tickets.logging_filters.RequestIDLogFilter',
        },
    },
    'formatters': {
        'verbose': {
            'format': '%(asctime)s %(levelname)s [req:%(request_id)s] %(name)s: %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['request_id'],
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'tickets': {
            'handlers': ['console'],
            'level': 'DEBUG',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
