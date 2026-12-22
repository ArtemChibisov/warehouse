from .models import Discrepancy, ReconcileRun


def sync_banner(request):
    """For admins: the latest reconcile failed, or the latest good one left open discrepancies."""
    user = getattr(request, "user", None)
    if user is None or not user.has_perm("sync.resolve_discrepancy"):
        return {}
    latest = ReconcileRun.objects.first()
    if latest is None:
        return {}
    last_ok = (
        latest
        if latest.status == ReconcileRun.Status.OK
        else (ReconcileRun.objects.filter(status=ReconcileRun.Status.OK).first())
    )
    open_count = (
        last_ok.discrepancies.filter(resolution=Discrepancy.Resolution.OPEN).count()
        if last_ok
        else 0
    )
    return {
        "sync_failed": latest.status == ReconcileRun.Status.FAILED,
        "sync_open_count": open_count,
    }
