from .roles import is_warehouse_admin


def roles(request):
    return {"is_warehouse_admin": is_warehouse_admin(request.user)}
