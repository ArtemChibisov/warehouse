from django.conf import settings
from django.db import models


class ReconcileRun(models.Model):
    class Trigger(models.TextChoices):
        SCHEDULE = "schedule", "по расписанию"
        MANUAL = "manual", "вручную"

    class Status(models.TextChoices):
        RUNNING = "running", "идёт"
        OK = "ok", "готово"
        FAILED = "failed", "ошибка"

    started_at = models.DateTimeField("начата", auto_now_add=True)
    finished_at = models.DateTimeField("закончена", null=True, blank=True)
    trigger = models.CharField("запуск", max_length=10, choices=Trigger.choices)
    status = models.CharField(
        "статус", max_length=10, choices=Status.choices, default=Status.RUNNING
    )
    error = models.TextField("ошибка", blank=True)
    # Items changed in the app whose push has not landed yet: not discrepancies.
    pending = models.PositiveIntegerField("ждут отправки", default=0)
    rows_read = models.PositiveIntegerField("строк прочитано", default=0)

    class Meta:
        ordering = ["-started_at", "-pk"]
        verbose_name = "сверка"
        verbose_name_plural = "сверки"

    def __str__(self) -> str:
        return f"{self.started_at:%Y-%m-%d %H:%M} {self.get_status_display()}"


class Discrepancy(models.Model):
    class Kind(models.TextChoices):
        CHANGED = "changed", "изменено в таблице"
        SHEET_ONLY = "sheet_only", "есть только в таблице"
        DB_ONLY = "db_only", "нет в таблице"
        INVALID = "invalid", "ошибка в строке"

    class Resolution(models.TextChoices):
        OPEN = "open", "не разобрано"
        TOOK_SHEET = "took_sheet", "взято из таблицы"
        PUSHED_DB = "pushed_db", "отправлено из базы"
        DISMISSED = "dismissed", "отклонено"
        SUPERSEDED = "superseded", "заменено новой сверкой"

    run = models.ForeignKey(ReconcileRun, on_delete=models.CASCADE, related_name="discrepancies")
    item = models.ForeignKey(
        "inventory.Item", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    sheet_row = models.PositiveIntegerField("строка таблицы", null=True, blank=True)
    kind = models.CharField("вид", max_length=12, choices=Kind.choices)
    # {field: [db value, sheet value]} for CHANGED.
    field_diffs = models.JSONField("различия", default=dict, blank=True)
    # The sheet row as read, by column name; empty for DB_ONLY.
    sheet_values = models.JSONField("строка из таблицы", default=dict, blank=True)
    reason = models.CharField("причина", max_length=300, blank=True)
    resolution = models.CharField(
        "решение", max_length=12, choices=Resolution.choices, default=Resolution.OPEN
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    resolved_at = models.DateTimeField("разобрано", null=True, blank=True)

    class Meta:
        ordering = ["run", "kind", "sheet_row", "pk"]
        verbose_name = "расхождение"
        verbose_name_plural = "расхождения"
        permissions = [("resolve_discrepancy", "Can resolve sheet discrepancies")]

    def __str__(self) -> str:
        return (
            f"{self.get_kind_display()}: {self.item or self.sheet_values.get('inventory_code', '')}"
        )
