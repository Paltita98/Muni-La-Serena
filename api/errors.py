from django.http import JsonResponse
from django.views.defaults import server_error as django_server_error


def server_error(request):
    if request.path.startswith('/api/'):
        return JsonResponse({'message': 'Error interno del servidor.', 'status': 500}, status=500)
    return django_server_error(request)