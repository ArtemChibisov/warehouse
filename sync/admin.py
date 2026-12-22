from django.contrib import admin

from .models import Discrepancy, ReconcileRun


class DiscrepancyInline(admin.TabularInline):
    model = Discrepancy
    extra = 0
    can_delete = False
    fields = ["kind", "item", "sheet_row", "reason", "field_diffs", "resolution", "resolved_by"]
    readonly_fields = fields


@admin.register(ReconcileRun)
class ReconcileRunAdmin(admin.ModelAdmin):
    list_display = ["started_at", "trigger", "status", "rows_read", "pending"]
    list_filter = ["status", "trigger"]
    readonly_fields = [
        "started_at",
        "finished_at",
        "trigger",
        "status",
        "error",
        "pending",
        "rows_read",
    ]
    inlines = [DiscrepancyInline]

    def has_add_permission(self, request):
        return False
