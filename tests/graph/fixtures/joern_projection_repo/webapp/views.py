from django.conf import settings
from django.views import View


def index(request):
    return settings.DEBUG


class ItemView(View):
    def get(self, request, pk):
        return self.load(pk)

    def load(self, pk):
        return pk


def allowed_hosts():
    import django.conf
    return django.conf.settings.ALLOWED_HOSTS
