import logging

from django.http import JsonResponse


logger = logging.getLogger(__name__)


class ApiJsonErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            return self.get_response(request)
        except Exception:
            if request.path.startswith('/api/'):
                logger.exception('Error no controlado en endpoint API')
                return JsonResponse(
                    {'message': 'Error interno del servidor.', 'status': 500},
                    status=500,
                )
            raise