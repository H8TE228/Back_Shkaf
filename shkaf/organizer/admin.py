import json

from django.contrib import admin, messages
from django.utils.html import format_html
from rest_framework.exceptions import ValidationError

from .applications import review_point_application
from .models import (
    InventoryRecord,
    PointApplication,
    PointAuditLog,
    PointMember,
    VolunteerShift,
)

admin.site.register(PointMember)


@admin.register(PointApplication)
class PointApplicationAdmin(admin.ModelAdmin):
    list_display = ('id', 'point_title', 'applicant', 'status', 'created_at', 'reviewed_by')
    list_filter = ('status',)
    list_select_related = ('applicant', 'reviewed_by')
    readonly_fields = ('applicant', 'proposal', 'status', 'point', 'created_at', 'reviewed_by', 'reviewed_at')
    fields = readonly_fields
    actions = ('approve_applications', 'reject_applications')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_approve_permission(self, request):
        return self.has_change_permission(request) and request.user.has_perms((
            'exchange_points.add_exchangepoint', 'exchange_points.add_address', 'organizer.add_pointmember',
        ))

    @admin.display(description='Название пункта')
    def point_title(self, application):
        return str(application)

    @admin.display(description='Данные пункта')
    def proposal(self, application):
        return format_html('<pre>{}</pre>', json.dumps(application.point_data, ensure_ascii=False, indent=2))

    @admin.action(description='Одобрить заявки и опубликовать пункты', permissions=['approve'])
    def approve_applications(self, request, queryset):
        self.review_applications(request, queryset, approve=True)

    @admin.action(description='Отклонить заявки', permissions=['change'])
    def reject_applications(self, request, queryset):
        self.review_applications(request, queryset, approve=False)

    def review_applications(self, request, queryset, *, approve):
        reviewed = 0
        for application_id in queryset.values_list('pk', flat=True):
            try:
                review_point_application(application_id, request.user, approve=approve)
            except ValidationError as error:
                self.message_user(request, f'Заявка №{application_id}. {error.detail}', level=messages.ERROR)
            else:
                reviewed += 1
        if reviewed:
            self.message_user(request, f'Рассмотрено заявок: {reviewed}.', level=messages.SUCCESS)


@admin.register(InventoryRecord, VolunteerShift, PointAuditLog)
class OrganizerHistoryAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
