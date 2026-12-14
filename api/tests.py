from datetime import date

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from rest_framework.test import APIClient

from admin_demo_app.models import (
    Actividad, Cargo, CatalogoTipo, Compromiso, Delegacion, Evidencia, ItemMedicion,
    Periodo, PersonaUsuaria, Rol, Usuario, Validacion,
)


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

    def _create_user(self, identifier, email, role_name, delegation=None):
        role, _ = Rol.objects.get_or_create(nombre=role_name)
        user = Usuario.objects.create(
            identificador_inst=identifier,
            nombres='Usuario',
            apellidos=role_name,
            email=email,
            password_hash=make_password('ClaveSegura123!'),
            cargo=self.cargo,
            delegacion=delegation,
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

    def test_mobile_profile_and_current_period(self):
        self._authenticate(self.funcionario)

        profile = self.client.get('/api/me/')
        period = self.client.get('/api/periodo-actual/')

        self.assertEqual(profile.status_code, 200)
        self.assertEqual(profile.data['roles'], ['Funcionario'])
        self.assertEqual(period.status_code, 200)
        self.assertEqual(period.data['periodo']['id'], self.periodo.pk)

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

    def test_user_cannot_create_commitment_for_another_delegation(self):
        delegation = Delegacion.objects.create(nombre='Delegación ajena API', codigo='API-AJENA')
        self._authenticate(self.funcionario)

        response = self.client.post('/api/compromisos/', {
            'delegacion': delegation.pk,
            'solicitante': 'Persona de prueba',
            'fecha_comprometida': '2026-03-15',
            'territorio': delegation.nombre,
            'observacion': 'Compromiso no autorizado',
        }, format='json')

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Compromiso.objects.filter(delegacion=delegation).exists())

    def test_commitment_api_can_be_scoped_to_a_single_period(self):
        delegation = Delegacion.objects.create(nombre='Delegación filtro periodo', codigo='PER-FILTRO')
        current = Compromiso.objects.create(
            periodo=self.periodo,
            delegacion=delegation,
            solicitante='Solicitante actual',
            responsable=self.funcionario,
            fecha_comprometida=date(2026, 3, 10),
            observacion='Del periodo abierto',
        )
        previous_period = Periodo.objects.create(
            fecha_inicio=date(2025, 10, 1), fecha_termino=date(2025, 12, 31),
            dias_computables=65, estado='cerrado',
        )
        previous_period.estado = 'cerrado'
        previous_period.save(update_fields=['estado'])
        previous = Compromiso.objects.create(
            periodo=previous_period,
            delegacion=delegation,
            solicitante='Solicitante antiguo',
            responsable=self.funcionario,
            fecha_comprometida=date(2025, 12, 10),
            observacion='De un periodo cerrado',
        )
        self._authenticate(self.funcionario)

        response = self.client.get('/api/compromisos/', {'periodo': self.periodo.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.data], [current.pk])
        self.assertNotIn(previous.pk, [item['id'] for item in response.data])

    def test_mobile_person_search_requires_auth_and_returns_matching_people(self):
        delegation = Delegacion.objects.create(nombre='Delegación personas móvil', codigo='PERS-MOV')
        self.funcionario.delegacion = delegation
        self.funcionario.save(update_fields=['delegacion'])
        person = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-MOV-01', rut='19864005-0', nombre='María Soto',
        )

        unauthenticated = self.client.get('/api/movil/personas/', {'q': 'María'})
        self.assertEqual(unauthenticated.status_code, 401)
        self._authenticate(self.funcionario)
        response = self.client.get('/api/movil/personas/', {'q': 'María'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['id'], person.pk)
        self.assertEqual(response.data[0]['nombre'], 'María Soto')
        self.assertEqual(response.data[0]['rut'], '19864005-0')

    def test_commitment_reuses_existing_person_and_creates_new_person_with_valid_rut(self):
        delegation = Delegacion.objects.create(nombre='Delegación compromiso móvil', codigo='COMP-MOV')
        self.funcionario.delegacion = delegation
        self.funcionario.save(update_fields=['delegacion'])
        person = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-COMP-01', rut='12345678-5', nombre='Ana Pérez',
        )
        self._authenticate(self.funcionario)

        existing_response = self.client.post('/api/compromisos/', {
            'delegacion': delegation.pk,
            'persona': person.pk,
            'solicitante': person.nombre,
            'fecha_comprometida': '2026-03-15',
            'territorio': 'Las Compañías',
            'observacion': 'Orientación vecinal',
        }, format='json')
        new_response = self.client.post('/api/compromisos/', {
            'delegacion': delegation.pk,
            'solicitante': 'Luis Rojas',
            'nuevo_rut': '19864005-0',
            'nuevo_nombre': 'Luis Rojas',
            'nuevo_telefono': '+56912345678',
            'fecha_comprometida': '2026-03-20',
            'territorio': 'La Antena',
            'observacion': 'Visita de seguimiento',
        }, format='json')
        invalid_rut_response = self.client.post('/api/compromisos/', {
            'delegacion': delegation.pk,
            'solicitante': 'Persona inválida',
            'nuevo_rut': '12345678-0',
            'nuevo_nombre': 'Persona inválida',
            'nuevo_telefono': '+56912345678',
            'fecha_comprometida': '2026-03-21',
            'territorio': 'Centro',
        }, format='json')

        self.assertEqual(existing_response.status_code, 201, existing_response.data)
        self.assertEqual(new_response.status_code, 201, new_response.data)
        self.assertEqual(existing_response.data['periodo'], self.periodo.pk)
        self.assertEqual(new_response.data['periodo'], self.periodo.pk)
        self.assertEqual(invalid_rut_response.status_code, 400)
        self.assertEqual(Compromiso.objects.get(pk=existing_response.data['id']).persona, person)
        created = Compromiso.objects.get(pk=new_response.data['id'])
        self.assertEqual(created.persona.nombre, 'Luis Rojas')
        self.assertEqual(created.persona.telefono, '+56912345678')

    def test_delegate_can_list_and_reject_pending_evidence_in_own_delegation(self):
        delegation = Delegacion.objects.create(nombre='Delegación API móvil', codigo='API-MOVIL')
        self.funcionario.delegacion = delegation
        self.funcionario.save(update_fields=['delegacion'])
        delegate = self._create_user(
            'DELEG-API-1', 'delegado@muni.test', 'Delegado', delegation=delegation,
        )
        activity = Actividad.objects.create(
            codigo_evidencia='EVDMOB00001', funcionario=self.funcionario, periodo=self.periodo,
            fecha_actividad=date(2026, 2, 10), descripcion='Actividad a revisar',
            accion='Visita', item=self.item,
        )
        evidence = Evidencia.objects.create(
            actividad=activity, archivo='evidencias/test.jpg', formato='jpg',
            tamanio_bytes=128, autor=self.funcionario,
        )
        self._authenticate(delegate)

        tube = self.client.get('/api/movil/tubo/')
        pending = self.client.get('/api/movil/verificaciones/')
        invalid_decision = self.client.post(
            f'/api/movil/verificaciones/{evidence.pk}/',
            {'decision': 'rechazada'}, format='json',
        )
        decision = self.client.post(
            f'/api/movil/verificaciones/{evidence.pk}/',
            {'decision': 'rechazada', 'observacion': 'Adjuntar respaldo legible.'}, format='json',
        )

        self.assertEqual(tube.status_code, 200)
        self.assertEqual(tube.data['delegacion']['id'], delegation.pk)
        self.assertEqual(tube.data['conteos']['pendiente'], 1)
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.data[0]['id'], evidence.pk)
        self.assertTrue(pending.data[0]['archivo_url'].endswith(f'/api/movil/verificaciones/{evidence.pk}/archivo/'))
        self.assertEqual(invalid_decision.status_code, 400)
        self.assertEqual(decision.status_code, 200, decision.data)
        self.assertEqual(decision.data['estado_evidencia'], 'en_correccion')
        self.assertEqual(decision.data['estado_actividad'], 'en_correccion')
        self.assertTrue(Validacion.objects.filter(evidencia=evidence, verificador=delegate).exists())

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