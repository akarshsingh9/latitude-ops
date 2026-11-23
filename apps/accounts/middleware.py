from . import devices


class DeviceMiddleware:
    """Sets request.tablet from the device cookie (None if this isn't a registered tablet)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tablet = None
        token = request.COOKIES.get(devices.COOKIE)
        if token:
            tablet = devices.tablet_for_token(token)
            if tablet:
                devices.touch(tablet)
                request.tablet = tablet
        return self.get_response(request)
