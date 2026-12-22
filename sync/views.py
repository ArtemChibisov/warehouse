from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .models import Discrepancy, ReconcileRun
from .resolve import ACTIONS, ResolveError

PERM = "sync.resolve_discrepancy"
REQUESTED = "reconcile_requested_at"


def latest_runs():
    """(latest run of any status, latest successful run) — either may be None."""
    return ReconcileRun.objects.first(), ReconcileRun.objects.filter(status="ok").first()


def _waiting(request, latest) -> bool:
    """A reconcile the admin asked for has not finished yet."""
    if latest is not None and latest.status == ReconcileRun.Status.RUNNING:
        return True
    requested = parse_datetime(request.session.get(REQUESTED, "") or "")
    return requested is not None and (latest is None or latest.started_at < requested)


@permission_required(PERM, raise_exception=True)
def discrepancies(request):
    latest, last_ok = latest_runs()
    rows = (
        last_ok.discrepancies.filter(resolution=Discrepancy.Resolution.OPEN).select_related("item")
        if last_ok
        else Discrepancy.objects.none()
    )
    context = {
        "latest": latest,
        "last_ok": last_ok,
        "rows": rows,
        "waiting": _waiting(request, latest),
        "sync_enabled": settings.SHEET_SYNC_ENABLED,
    }
    return render(request, "sync/discrepancies.html", context)


@permission_required(PERM, raise_exception=True)
def run_status(request):
    """HTMX poll while a requested reconcile runs; reloads the page when it is done."""
    latest, _ = latest_runs()
    if _waiting(request, latest):
        return render(request, "sync/_status.html", {"latest": latest, "waiting": True})
    request.session.pop(REQUESTED, None)
    response = HttpResponse(status=204)
    response["HX-Refresh"] = "true"
    return response


@require_POST
@permission_required(PERM, raise_exception=True)
def run_now(request):
    from .tasks import run_reconcile

    if not settings.SHEET_SYNC_ENABLED:
        messages.error(request, "Синхронизация с таблицей выключена.")
        return redirect("sync:discrepancies")
    request.session[REQUESTED] = timezone.now().isoformat()
    run_reconcile.delay("manual")
    messages.success(request, "Сверка запущена.")
    return redirect("sync:discrepancies")


@require_POST
@permission_required(PERM, raise_exception=True)
def resolve(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    discrepancy = get_object_or_404(Discrepancy.objects.select_related("item"), pk=pk)
    try:
        ACTIONS[action](discrepancy, request.user)
    except ResolveError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Готово.")
    return redirect("sync:discrepancies")
