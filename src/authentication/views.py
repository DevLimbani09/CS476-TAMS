"""Authentication, first-login password change and token-based recovery."""
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash, get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes
from django.views.decorators.http import require_POST
from .factories import UserFactory

User = get_user_model()

# Login logic
#   if the requested user is already authenticated
#       if this is because this is their first time login return first time login password change
#       else return to the dashboard for that session
#   if the user has not been authenticated yet
#       retrive email form the submitted form
#       retrive password form the submitted form
#       use django to authenticate the user via email and password
#       if no user is found or the account status is deactive
#           return an error message
#       if this is the first time login redirect to the first time login password change page
#       else redirect to dashboard
#   any other case just return to the same login page
def login_view(request):
    if request.user.is_authenticated:
        return redirect(
            'first_login_password_change'
            if request.user.must_change_password
            else 'dashboard'
        )

    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')

        user = authenticate(request, username=email, password=password)

        if user is None or not user.account_status:
            return render(
                request,
                'login.html',
                {'error': 'Invalid email or password.', 'email': email},
                status=200
            )

        login(request, user)

        return redirect(
            'first_login_password_change'
            if user.must_change_password
            else 'dashboard'
        )

    return render(request, 'login.html')

@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')

# dashboard redirect login
#   if the users account status is not active
#       redirect them to the login page
#   if the user must change password
#       redirect them to the password change page
#   else redirect them to their dashboard
@login_required
def dashboard_redirect(request):
    if not request.user.account_status:
        logout(request)
        return redirect('login')
    if request.user.must_change_password:
        return redirect('first_login_password_change')
    return redirect(UserFactory.create_user(request.user).dashboard)

# password error logic
#   if the 

def _password_error(user, password, confirmation):
    if not password or password != confirmation:
        return 'Passwords must match and cannot be blank.'
    try:
        validate_password(password,user=user)
    except ValidationError as exc:
        return ' '.join(exc.messages)
    if user.check_password(password):
        return 'New password must differ from the current password.'
    return None


@login_required
def first_login_password_change_view(request):
    if not request.user.must_change_password:
        return redirect('dashboard')
    if request.method == 'POST':
        password = request.POST.get('new_password','')
        error = _password_error(request.user,password,request.POST.get('confirm_password',''))
        if not error:
            request.user.set_password(password)
            request.user.must_change_password = False
            request.user.save(update_fields=['password','must_change_password'])
            update_session_auth_hash(request,request.user)
            return redirect('dashboard')
        return render(request,'first_login_password_change.html',{'error':error})
    return render(request,'first_login_password_change.html')


@login_required
def change_password_view(request):
    if request.user.must_change_password:
        return redirect('first_login_password_change')
    if request.method == 'POST':
        if not request.user.check_password(request.POST.get('current_password','')):
            error = 'Current password is incorrect.'
        else:
            password = request.POST.get('new_password','')
            error = _password_error(request.user,password,request.POST.get('confirm_password',''))
        if error:
            return render(request,'change_password.html',{'error':error})
        request.user.set_password(password)
        request.user.save(update_fields=['password'])
        update_session_auth_hash(request,request.user)
        return redirect('shared:settings')
    return render(request,'change_password.html')


# Forgot Password Logic
# if the form request method is POSt
#   retrieve the email from the form
#   retrieving the ip of the user to rate limit and prevent abuse
#   hash the key
#   store the count in cache
#   if the count is < 5
#       update the count by 1
#       if the users status is still active and he has a usable password
#           generate a reset link redirecting the user to the change password page.
#   return success email
# return the forget password page
def forgot_password_view(request):
    if request.method == 'POST':
        email = request.POST.get('email','').strip().lower()
        # Generic response prevents account enumeration. Throttle even unknown emails.
        ip = request.META.get('REMOTE_ADDR','unknown')
        import hashlib
        key = 'reset:' + hashlib.sha256((ip + ':' + email).encode()).hexdigest()
        count = cache.get(key,0)
        if count < 5:
            cache.set(key,count+1,3600)
            user = User.objects.filter(email__iexact=email,account_status=True).first()
            if user and user.has_usable_password():
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                token = default_token_generator.make_token(user)
                url = request.build_absolute_uri(reverse('reset_password',kwargs={'uidb64':uid,'token':token}))
                send_mail('TAMS password reset',f'To reset your password, open this link:\n{url}\n\nIf you did not request this, ignore this email.',settings.DEFAULT_FROM_EMAIL,[user.email],fail_silently=False)
        return render(request,'forgot_password.html',{'success':'If the address is registered, a reset link has been sent.'})
    return render(request,'forgot_password.html')


def reset_password_view(request,uidb64=None,token=None):
    user = None
    try:
        if uidb64 and token:
            user = User.objects.filter(pk=force_str(urlsafe_base64_decode(uidb64))).first()
    except (ValueError,OverflowError,TypeError):
        pass
    valid = bool(user and default_token_generator.check_token(user,token))
    if request.method == 'POST':
        if not valid:
            return render(request,'reset_password.html',{'error':'Invalid or expired reset link.'})
        password = request.POST.get('new_password','')
        error = _password_error(user,password,request.POST.get('confirm_password',''))
        if error:
            return render(request,'reset_password.html',{'error':error,'token_valid':True})
        user.set_password(password)
        user.must_change_password = False
        user.save(update_fields=['password','must_change_password'])
        return redirect('login')
    return render(request,'reset_password.html',{'token_valid':valid, 'error':None if valid else 'Invalid or expired reset link. Request a new link.'})


def session_expired_view(request):
    return render(request,'session_expired.html')

def session_login_required_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    return redirect('session_expired')

from django.http import JsonResponse

def session_debug_view(request):
    return JsonResponse({
        "authenticated": request.user.is_authenticated,
        "session_key_exists": bool(request.session.session_key),
        "expiry_age": request.session.get_expiry_age(),
    })