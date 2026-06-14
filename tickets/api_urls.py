from rest_framework.routers import DefaultRouter

from .api import AuditLogViewSet, CommentViewSet, ProfileViewSet, TicketHistoryViewSet, TicketViewSet

router = DefaultRouter()
router.register('tickets', TicketViewSet, basename='ticket')
router.register('comments', CommentViewSet, basename='comment')
router.register('history', TicketHistoryViewSet, basename='tickethistory')
router.register('audit-log', AuditLogViewSet, basename='auditlog')
router.register('profiles', ProfileViewSet, basename='profile')

urlpatterns = router.urls
