from datetime import date

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from admin_demo_app.models import Actividad, Cargo, CatalogoTipo, ItemMedicion, Periodo, Rol, Usuario


class ApiSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.cargo = Cargo.objects.create(nombre='Gestor API')
        self.item = ItemMedicion.objects.create(cargo=self.cargo, nombre='Atención vecinal')
        self.periodo = Periodo.objects.create(
            fecha_inicio=date(2026, 1, 1), fecha_termino=date(2026, 3, 31),
            dias_computables=90, estado='abierto',
        )
        self.periodo.estado = 'abierto'
        self.periodo.save(update_fields=['estado'])
        self.funcionario = self._create_user('FUNC-API-1', 'funcionario@muni.test', 'Funcionario')
        self.administrador = self._create_user('ADMIN-API-1', 'admin@muni.test', 'Administrador')

    def _create_user(self, identifier, email, role_name):
        role, _ = Rol.objects.get_or_create(nombre=role_name)
        user = Usuario.objects.create(
            identificador_inst=identifier,
            nombres='Usuario',
            apellidos=role_name,
            email=email,
            password_hash=make_password('ClaveSegura123!'),
            cargo=self.cargo,
        )
        user.roles.add(role)
        return user

    def _authenticate(self, user):
        response = self.client.post('/api/token/', {
            'username': user.email,
            'password': 'ClaveSegura123!',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return response.data

    def test_api_requires_token_and_token_can_access_catalogs(self):
        response = self.client.get('/api/items-medicion/')
        self.assertEqual(response.status_code, 401)

        tokens = self._authenticate(self.funcionario)
        response = self.client.get('/api/items-medicion/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['nombre'], 'Atención vecinal')

        refreshed = self.client.post('/api/token/refresh/', {'refresh': tokens['refresh']}, format='json')
        self.assertEqual(refreshed.status_code, 200, refreshed.data)
        self.assertIn('access', refreshed.data)
        self.assertIn('refresh', refreshed.data)
        reused_refresh = self.client.post(
            '/api/token/refresh/', {'refresh': tokens['refresh']}, format='json',
        )
        self.assertEqual(reused_refresh.status_code, 401)

    def test_activity_creation_uses_existing_form_rules_and_hides_contact_data(self):
        self._authenticate(self.funcionario)
        response = self.client.post('/api/actividades/', {
            'fecha_actividad': '2026-02-10',
            'item': self.item.pk,
            'accion': 'Orientación',
            'descripcion': 'Orientación a una persona usuaria',
            'nuevo_rut': '19864005-0',
            'nuevo_nombre': 'Persona Reservada',
            'nuevo_telefono': '+56912345678',
            'origen_tipo': 'personal',
        }, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn('nuevo_rut', response.data)
        self.assertNotIn('contacto_nombre', response.data)
        self.assertNotIn('contacto_telefono', response.data)
        actividad = Actividad.objects.get(pk=response.data['id'])
        self.assertEqual(actividad.funcionario, self.funcionario)
        self.assertEqual(actividad.periodo, self.periodo)
        self.assertEqual(actividad.contacto_persona.nombre, 'Persona Reservada')

    def test_user_cannot_read_another_users_activity_or_write_catalog(self):
        other_user = self._create_user('FUNC-API-2', 'otro@muni.test', 'Funcionario')
        activity = Actividad.objects.create(
            codigo_evidencia='API000000001', funcionario=other_user, periodo=self.periodo,
            fecha_actividad=date(2026, 2, 10), descripcion='Privada', accion='Visita', item=self.item,
        )
        self._authenticate(self.funcionario)

        response = self.client.get(f'/api/actividades/{activity.pk}/')
        self.assertEqual(response.status_code, 404)
        response = self.client.post('/api/catalogos-atencion/', {
            'codigo': 'API-CAT-1', 'nombre': 'Tipo', 'categoria': 'atencion', 'estado': 'activo',
        }, format='json')
        self.assertEqual(response.status_code, 403)

    def test_admin_can_read_sensitive_activity_fields(self):
        activity = Actividad.objects.create(
            codigo_evidencia='API000000002', funcionario=self.funcionario, periodo=self.periodo,
            fecha_actividad=date(2026, 2, 10), descripcion='Atención reservada', accion='Visita',
            item=self.item, contacto_nombre='Contacto Reservado', contacto_telefono='+56998765432',
        )
        self._authenticate(self.administrador)

        response = self.client.get(f'/api/actividades/{activity.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['contacto_telefono'], '+56998765432')

    def test_staff_cannot_modify_a_validated_activity(self):
        activity = Actividad.objects.create(
            codigo_evidencia='API000000003', funcionario=self.funcionario, periodo=self.periodo,
            fecha_actividad=date(2026, 2, 10), descripcion='Validada', accion='Visita',
            item=self.item, estado='validada',
        )
        self._authenticate(self.funcionario)

        response = self.client.delete(f'/api/actividades/{activity.pk}/')
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Actividad.objects.filter(pk=activity.pk).exists())

    def test_admin_can_create_both_maintainers(self):
        self._authenticate(self.administrador)
        catalog_response = self.client.post('/api/catalogos-atencion/', {
            'codigo': 'API-CAT-1', 'nombre': 'Atención general',
            'categoria': 'atencion', 'estado': 'activo',
        }, format='json')
        self.assertEqual(catalog_response.status_code, 201, catalog_response.data)

        item_response = self.client.post('/api/items-medicion/', {
            'codigo': 'API-ITEM-1', 'nombre': 'Atención territorial',
            'descripcion': 'Registro de atención territorial', 'cargo': self.cargo.pk,
            'tipo': 'cuantitativo', 'unidad': 'atenciones', 'estado': 'activo',
        }, format='json')
        self.assertEqual(item_response.status_code, 201, item_response.data)