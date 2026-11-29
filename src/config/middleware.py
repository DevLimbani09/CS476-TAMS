"""Server-side bridge for the pre-existing TAMS HTML forms.

This changes no HTML, CSS, JavaScript, or directory paths on disk.
Original forms frequently have action="" and omit {% csrf_token %}; this
middleware supplies the current URL and a CSRF input to the rendered response.
It does not change field names or disable Django's CSRF protection.
"""
import re
from html import escape
from django.middleware.csrf import get_token

_FORM = re.compile(r'(<form\b[^>]*>)(.*?)(</form\s*>)', re.IGNORECASE | re.DOTALL)
_ACTION = re.compile(r'\baction\s*=\s*([\"\'])\s*\1', re.IGNORECASE)
_METHOD_POST = re.compile(r'\bmethod\s*=\s*([\"\'])post\1', re.IGNORECASE)
_TOKEN = re.compile(r'\bname\s*=\s*([\"\'])csrfmiddlewaretoken\1', re.IGNORECASE)


class ExistingFormBridgeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            request.method != 'GET'
            or response.status_code != 200
            or response.streaming
            or 'text/html' not in response.get('Content-Type', '')
            or response.get('Content-Encoding')
        ):
            return response

        try:
            html = response.content.decode(response.charset or 'utf-8')
        except (UnicodeError, LookupError):
            return response

        if '<form' not in html.lower():
            return response

        current_action = escape(request.path, quote=True)

        def adapt(match):
            opening, inner, closing = match.groups()
            if _ACTION.search(opening):
                opening = _ACTION.sub(f'action="{current_action}"', opening)
            elif not re.search(r'\baction\s*=', opening, re.IGNORECASE):
                opening = opening[:-1] + f' action="{current_action}">'

            if _METHOD_POST.search(opening) and not _TOKEN.search(inner):
                token = get_token(request)
                inner = (
                    f'<input type="hidden" name="csrfmiddlewaretoken" '
                    f'value="{escape(token, quote=True)}">' + inner
                )
            return opening + inner + closing

        new_html = _FORM.sub(adapt, html)
        if new_html != html:
            response.content = new_html.encode(response.charset or 'utf-8')
            if response.has_header('Content-Length'):
                response['Content-Length'] = str(len(response.content))
        return response
