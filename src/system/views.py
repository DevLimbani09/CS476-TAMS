from django.shortcuts import render
from django.views.decorators.csrf import requires_csrf_token


# This function is responsible for showing the error when a user might not have access to a page
# function logic:
#   return the page
def access_denied_view(request, exception=None):
    return render(request, "access_denied.html", status=403)


# This function is responsible for showing the error when the page is not found on the server
# function logic:
#   return the page
def not_found_view(request, exception=None):
    return render(request, "not_found.html", status=404)


# This function is responsible for showing the error on a server side
# function logic:
#   return the page
def server_error_view(request):
    return render(request, "server_error.html", status=500)
