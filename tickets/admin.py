from django.contrib import admin

from .models import AuditLog, Comment, Profile, Ticket, TicketHistory


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'items_per_page', 'email_notifications')
    list_filter = ('role',)
    search_fields = ('user__username',)


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0
    readonly_fields = ('author', 'created_at')


class TicketHistoryInline(admin.TabularInline):
    model = TicketHistory
    extra = 0
    readonly_fields = ('changed_by', 'field_name', 'old_value', 'new_value', 'changed_at')

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'status', 'priority', 'service', 'created_by', 'assigned_to', 'created_at')
    list_filter = ('status', 'priority', 'service')
    search_fields = ('title', 'description')
    inlines = [CommentInline, TicketHistoryInline]


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('id', 'ticket', 'author', 'created_at')
    search_fields = ('text',)


@admin.register(TicketHistory)
class TicketHistoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'ticket', 'field_name', 'old_value', 'new_value', 'changed_by', 'changed_at')
    list_filter = ('field_name',)
    readonly_fields = [f.name for f in TicketHistory._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'request_id', 'user', 'method', 'path', 'status_code', 'result', 'ip_address', 'created_at')
    list_filter = ('method', 'result')
    search_fields = ('request_id', 'path', 'user__username', 'ip_address')
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
