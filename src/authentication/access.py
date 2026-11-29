from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

DEFAULT_PERMISSION_POLICY = {
    'employee': {'view'},
    'manager': {'view','approve','delegations'},
    'admin': {'view','accounts'},
}
def permission_allowed(user, permission):
    return permission in DEFAULT_PERMISSION_POLICY.get(str(getattr(user,'role','')).lower(),set())

def role_required(*allowed_roles):
    def decorator(view):
        @login_required
        @wraps(view)
        def protected(request,*args,**kwargs):
            if not request.user.account_status: raise PermissionDenied('Inactive account')
            if request.user.must_change_password: return redirect('first_login_password_change')
            if request.user.role not in allowed_roles: raise PermissionDenied('Role not authorized')
            return view(request,*args,**kwargs)
        return protected
    return decorator

def account_required(view):
    @login_required
    @wraps(view)
    def protected(request,*args,**kwargs):
        if not request.user.account_status: raise PermissionDenied('Inactive account')
        if request.user.must_change_password: return redirect('first_login_password_change')
        return view(request,*args,**kwargs)
    return protected
