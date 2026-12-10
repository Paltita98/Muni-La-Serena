import json
import tempfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from admin_demo_app.models import (
    Actividad,
    AtencionSocial,
    CatalogoTipo,
    CartaDelegacion,
    Cargo,
    Compromiso,
    CompromisoEstadoHistorial,
    Delegacion,
    Evidencia,
    Felicitacion,
    ItemMedicion,
    Meta,
    Notificacion,
    OrganizacionJJVV,
    PersonaUsuaria,
    Periodo,
    Usuario,
    Validacion,
)
from .forms import (
    ActividadForm,
    AtencionSocialForm,
    DelegadoMetaForm,
    EvidenciaForm,
    ImageEvidenceField,
    VerificacionEvidenciaForm,
)
from .views import (
    _calcular_metricas_funcionario,
    _es_imagen_previsualizable,
    actividades_view,
    agenda_colectiva_view,
    atenciones_sociales_view,
    buscar_personas_view,
    evidencia_previsualizacion_view,
    nueva_atencion_social_view,
    validar_evidencia_view,
    verificador_evidencias_view,
)


class MetricasFuncionarioTests(SimpleTestCase):
    def calcular_metricas(self, avance):
        funcionario = SimpleNamespace(pk=1, cargo_id=2, cargo=SimpleNamespace(pk=2))
        periodo = SimpleNamespace(
            fecha_inicio=date(2026, 1, 1),
            fecha_termino=date(2026, 1, 30),
            dias_computables=22,
        )
        item = SimpleNamespace(pk=3)
        meta = SimpleNamespace(
            item_id=item.pk,
            item=item,
            ponderador_pct=Decimal('100'),
            valor_objetivo=Decimal('10'),
            maximo_computable_pct=Decimal('150'),
            umbral_minimo_pct=Decimal('80'),
        )
        meta_query = Mock()
        meta_query.filter.return_value = meta_query
        meta_query.select_related.return_value = meta_query
        meta_query.order_by.return_value = [meta]
        actividad_query = Mock()
        actividad_query.values_list.return_value.annotate.return_value = [(item.pk, avance)]
        actividad_manager = Mock(filter=Mock(return_value=actividad_query))

        with (
            patch.object(Meta, 'objects', Mock(filter=Mock(return_value=meta_query))),
            patch.object(Actividad, 'objects', actividad_manager),
        ):
            metricas = _calcular_metricas_funcionario(
                funcionario,
                periodo,
                fecha_actual=date(2026, 1, 15),
            )
        self.assertEqual(
            actividad_manager.filter.call_args.kwargs['fecha_actividad__range'],
            (periodo.fecha_inicio, periodo.fecha_termino),
        )
        return metricas

    def test_calculates_expected_progress_and_red_semaphore(self):
        metricas = self.calcular_metricas(avance=2)

        self.assertEqual(metricas['avance_real_pct'], Decimal('20.00'))
        self.assertEqual(metricas['meta_esperada_pct'], Decimal('50.00'))
        self.assertEqual(metricas['semaforo'], 'rojo')

    def test_green_semaphore_when_progress_reaches_daily_expectation(self):
        metricas = self.calcular_metricas(avance=6)

        self.assertEqual(metricas['avance_real_pct'], Decimal('60.00'))
        self.assertEqual(metricas['semaforo'], 'verde')


class ActividadesTemplateTests(SimpleTestCase):
    def test_staff_navigation_includes_user_manual_on_main_screens(self):
        template_directory = Path(__file__).parent / 'templates' / 'funcionario_demo_app'

        for template_name in (
            'actividades.html',
            'atenciones_sociales.html',
            'agenda_colectiva.html',
            'funcionario_demo.html',
        ):
            with self.subTest(template=template_name):
                template = (template_directory / template_name).read_text(encoding='utf-8')
                self.assertIn("include 'main/_manual_usuario_control.html'", template)

    def test_evidence_page_keeps_staff_sidebar_controls(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'mis_evidencias.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('aria-current="page"', template)
        self.assertIn("include 'main/_manual_usuario_control.html'", template)
        self.assertIn("include 'main/_logout_button.html'", template)
        manual_control = (Path(__file__).parents[1] / 'main' / 'templates' / 'main' / '_manual_usuario_control.html').read_text(encoding='utf-8')
        self.assertIn('data-open-user-manual', manual_control)
        self.assertIn('sidebar-toggle.js', (Path(__file__).parents[1] / 'main' / 'templates' / 'main' / '_logout_button.html').read_text(encoding='utf-8'))

    def test_create_actions_are_outside_global_header(self):
        templates = {
            'actividades.html': 'registrar_actividad_view',
            'atenciones_sociales.html': 'nueva_atencion_social_view',
            'agenda_colectiva.html': 'nuevo_compromiso_view',
        }
        template_directory = Path(__file__).parent / 'templates' / 'funcionario_demo_app'

        for template_name, action_url in templates.items():
            with self.subTest(template=template_name):
                template = (template_directory / template_name).read_text(encoding='utf-8')
                global_header = template.split('</header>', 1)[0]

                self.assertNotIn(action_url, global_header)
                self.assertIn('section-action-button', template)
                self.assertGreater(template.index(action_url), template.index('class="section-header"'))

    def test_history_renders_validated_activities(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'actividades.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('<option value="validada">Validada</option>', template)
        self.assertIn("validada: { label: 'Validada', className: 'success' }", template)

    def test_activity_form_renders_person_picker_for_hidden_contact_name(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'registrar_actividad.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn("field.is_hidden and field.name != 'contacto_nombre'", template)
        self.assertIn('data-activity-person-picker', template)
        self.assertIn('data-activity-person-add', template)

    def test_person_search_result_shows_only_name_and_rut(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / '_persona_solicitante.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('person.nombre', template)
        self.assertIn('person.rut', template)
        self.assertNotIn('person.descripcion', template)
        self.assertNotIn('person.referencia', template)
        self.assertNotIn('person.telefono', template)

    def test_person_picker_ignores_out_of_order_search_responses(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / '_persona_solicitante.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('let latestSearchId = 0;', template)
        self.assertIn('if (searchId !== latestSearchId) return;', template)

    def test_activity_autocomplete_reads_search_url_from_picker(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'registrar_actividad.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('picker.dataset.searchUrl', template)
        self.assertNotIn('results.dataset.searchUrl', template)


class AtencionSocialFormTests(SimpleTestCase):
    def test_form_does_not_offer_related_activity(self):
        form = AtencionSocialForm()

        self.assertNotIn('actividad', form.fields)

    def test_attention_date_is_read_only(self):
        field = AtencionSocialForm.base_fields['fecha']

        self.assertTrue(field.disabled)
        self.assertTrue(field.widget.attrs['readonly'])
        rendered = field.widget.render('fecha', date(2026, 12, 8))
        self.assertIn('value="08/12/2026"', rendered)


class AgendaTemplateTests(SimpleTestCase):
    def test_history_renders_new_commitments(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'agenda_colectiva.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('<option value="ingresado">Ingresado</option>', template)
        self.assertIn("ingresado: { label: 'Ingresado', className: 'info' }", template)


class DelegadoMetaFormTests(SimpleTestCase):
    def test_staff_queryset_is_limited_to_delegation_without_status_filter(self):
        delegation = SimpleNamespace(pk=14)
        active_staff_queryset = Mock()
        delegation_staff_queryset = Mock()

        with patch(
            'funcionario_demo_app.forms.Usuario.objects.filter',
            side_effect=[active_staff_queryset, delegation_staff_queryset],
        ) as user_filter:
            form = DelegadoMetaForm(delegacion=delegation)

        user_filter.assert_called_with(delegacion=delegation)
        delegation_staff_queryset.filter.assert_not_called()
        delegation_staff_queryset.order_by.assert_called_once_with('apellidos', 'nombres')
        self.assertIs(
            form.fields['funcionarios'].queryset,
            delegation_staff_queryset.order_by.return_value.all.return_value,
        )
        self.assertTrue(form.fields['funcionarios'].required)
        self.assertEqual(form.fields['funcionarios'].widget.input_type, 'hidden')

    def test_delegate_goal_form_uses_transfer_selector_for_staff(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'delegado_meta_formulario.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertIn('data-official-transfer', template)
        self.assertIn('data-official-list="available"', template)
        self.assertIn('data-official-list="assigned"', template)
        self.assertIn('data-transfer="available"', template)
        self.assertIn('data-transfer="assigned"', template)
        self.assertNotIn('cargo_id', template)

    def test_staff_with_another_cargo_is_allowed_for_delegated_meta(self):
        item_cargo = Cargo(pk=7)
        funcionario_atencion_social = SimpleNamespace(cargo_id=12)
        form = DelegadoMetaForm()
        form.cleaned_data = {
            'item': SimpleNamespace(cargo=item_cargo, cargo_id=item_cargo.pk),
            'funcionarios': [funcionario_atencion_social],
        }
        form._errors = {}

        form.clean()

        self.assertNotIn('funcionarios', form.errors)

    def test_delegated_meta_model_validation_allows_staff_from_another_cargo(self):
        item_cargo = Cargo(pk=7, nombre='Cargo del ítem')
        staff_cargo = Cargo(pk=12, nombre='Atención Social')
        item = ItemMedicion(pk=21, cargo=item_cargo, nombre='Repartir insumos')
        funcionario = Usuario(pk=31, cargo=staff_cargo)
        meta = Meta(item=item, funcionario=funcionario)

        meta._allow_cross_cargo = True
        meta.clean()

        self.assertEqual(meta.cargo, item_cargo)

    def test_regular_meta_model_validation_still_rejects_cargo_mismatch(self):
        item = ItemMedicion(
            pk=22,
            cargo=Cargo(pk=7, nombre='Cargo del ítem'),
            nombre='Repartir insumos',
        )
        funcionario = Usuario(pk=32, cargo=Cargo(pk=12, nombre='Atención Social'))
        meta = Meta(item=item, funcionario=funcionario)

        with self.assertRaises(ValidationError):
            meta.clean()

    def test_goal_form_does_not_extend_sidebar_layout(self):
        template_path = Path(__file__).parent / 'templates' / 'funcionario_demo_app' / 'delegado_meta_formulario.html'
        template = template_path.read_text(encoding='utf-8')

        self.assertNotIn('delegado_seccion_base.html', template)
        self.assertNotIn('_delegado_sidebar.html', template)


class FlujoCompromisosTests(TestCase):
    def setUp(self):
        self.delegado = self.crear_usuario('DEL-001', 'delegado')
        self.delegacion = Delegacion.objects.create(
            nombre='Delegación Centro',
            responsable=self.delegado,
        )
        self.delegado.delegacion = self.delegacion
        self.delegado.save(update_fields=['delegacion'])
        self.funcionario = self.crear_usuario('FUN-001', 'funcionario', self.delegacion)
        self.otra_delegacion = Delegacion.objects.create(nombre='Delegación Norte')
        self.otro_funcionario = self.crear_usuario('FUN-002', 'otro', self.otra_delegacion)
        self.periodo = Periodo.objects.create(
            fecha_inicio=date(2026, 1, 1),
            fecha_termino=date(2026, 12, 31),
            dias_computables=261,
        )
        cargo = Cargo.objects.create(nombre='Gestor territorial')
        item = ItemMedicion.objects.create(cargo=cargo, nombre='Operativo territorial')
        self.actividad = Actividad.objects.create(
            codigo_evidencia='ACT-CENTRO1',
            funcionario=self.funcionario,
            periodo=self.periodo,
            fecha_actividad=date(2026, 10, 1),
            descripcion='Operativo comunitario Centro',
            accion='Atención en terreno',
            item=item,
        )
        self.actividad_ajena = Actividad.objects.create(
            codigo_evidencia='ACT-NORTE1',
            funcionario=self.otro_funcionario,
            periodo=self.periodo,
            fecha_actividad=date(2026, 10, 2),
            descripcion='Operativo comunitario Norte',
            accion='Atención en terreno',
            item=item,
        )
        tipo_atencion = CatalogoTipo.objects.create(
            categoria='atencion',
            nombre='Orientación social',
            codigo='ORI-SOCIAL',
        )
        persona_local = PersonaUsuaria.objects.create(referencia_anonima='CASO-CENTRO')
        persona_ajena = PersonaUsuaria.objects.create(referencia_anonima='CASO-NORTE')
        AtencionSocial.objects.create(
            persona=persona_local,
            actividad=self.actividad,
            catalogo_tipo=tipo_atencion,
            funcionario=self.funcionario,
            orden_gestion=1,
            fecha=date(2026, 10, 1),
            resultado='Derivación local',
        )
        AtencionSocial.objects.create(
            persona=persona_ajena,
            actividad=self.actividad_ajena,
            catalogo_tipo=tipo_atencion,
            funcionario=self.otro_funcionario,
            orden_gestion=1,
            fecha=date(2026, 10, 2),
            resultado='Derivación externa',
        )

    def crear_usuario(self, identificador, nombre, delegacion=None):
        return Usuario.objects.create(
            identificador_inst=identificador,
            nombres=nombre,
            apellidos='Prueba',
            email=f'{identificador.lower()}@muni.test',
            password_hash='hash',
            delegacion=delegacion,
        )

    def iniciar_sesion_rol(self, rol, usuario):
        session = self.client.session
        session['user_role'] = rol
        session['user_id'] = usuario.pk
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key

    def test_social_attention_always_saves_today_even_if_post_contains_another_date(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        catalog_type = CatalogoTipo.objects.create(
            categoria='atencion',
            nombre='Orientación',
            codigo='ORI-FECHA',
        )
        person = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-FECHA',
            rut='12345678-5',
            nombre='Iván Araus Bonilla',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        get_response = self.client.get(reverse('nueva_atencion_social_view'))
        self.assertContains(
            get_response,
            f'value="{timezone.localdate().strftime("%d/%m/%Y")}"',
        )

        with patch('funcionario_demo_app.views.notificar_accion_funcionario'):
            response = self.client.post(reverse('nueva_atencion_social_view'), {
                'persona': person.pk,
                'catalogo_tipo': catalog_type.pk,
                'catalogo_subtipo': '',
                'delegacion': self.delegacion.pk,
                'descripcion': 'Orientación a la persona',
                'orden_gestion': '1',
                'fecha': '2020-01-01',
                'resultado': 'Se entregó orientación',
                'nuevo_rut': '',
                'nuevo_nombre': '',
                'nuevo_telefono': '',
            })

        self.assertRedirects(response, reverse('atenciones_sociales_view'))
        atencion = AtencionSocial.objects.get(persona=person)
        self.assertEqual(atencion.fecha, timezone.localdate())

    def test_social_attention_reuses_person_with_same_rut_format_variant(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        catalog_type = CatalogoTipo.objects.create(
            categoria='atencion',
            nombre='Orientación',
            codigo='ORI-RUT',
        )
        person = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-RUT',
            rut='12345678-5',
            nombre='Iván Araus Bonilla',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        with patch('funcionario_demo_app.views.notificar_accion_funcionario'):
            response = self.client.post(reverse('nueva_atencion_social_view'), {
                'persona': '',
                'nuevo_rut': '12.345.678-5',
                'nuevo_nombre': 'Ivan Araus Bonilla',
                'nuevo_telefono': '999999999',
                'catalogo_tipo': catalog_type.pk,
                'catalogo_subtipo': '',
                'delegacion': self.delegacion.pk,
                'descripcion': 'Atención posterior a una búsqueda.',
                'orden_gestion': '1',
                'fecha': '01/01/2020',
                'resultado': 'Orientación entregada',
            })

        self.assertRedirects(response, reverse('atenciones_sociales_view'))
        self.assertEqual(PersonaUsuaria.objects.filter(rut='12345678-5').count(), 1)
        atencion = AtencionSocial.objects.get(persona=person)
        self.assertEqual(atencion.persona, person)

    def test_delegate_sends_felicitation_and_notifies_staff_member(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        team_response = self.client.get(reverse('delegado_equipo_view'))
        self.assertContains(team_response, 'Enviar felicitaciones')
        self.assertContains(team_response, '0/3')

        response = self.client.post(reverse(
            'delegado_enviar_felicitacion_view', args=[self.funcionario.pk],
        ), {'mensaje': 'Apoyaste con dedicación a una familia del sector.'})

        self.assertRedirects(response, reverse('delegado_equipo_view'))
        felicitacion = Felicitacion.objects.get(funcionario=self.funcionario, periodo=self.periodo)
        notificacion = Notificacion.objects.get(destinatario=self.funcionario)
        self.assertEqual(felicitacion.delegado, self.delegado)
        self.assertEqual(felicitacion.mensaje, 'Apoyaste con dedicación a una familia del sector.')
        self.assertIn('🎊🎊🎊', notificacion.mensaje)
        self.assertIn(felicitacion.mensaje, notificacion.mensaje)
        self.assertEqual(notificacion.actor, self.delegado)

    def test_delegate_cannot_send_more_than_three_felicitations_per_period(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        for index in range(3):
            Felicitacion.objects.create(
                funcionario=self.funcionario,
                delegado=self.delegado,
                periodo=self.periodo,
                mensaje=f'Motivo {index + 1}',
            )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse(
            'delegado_enviar_felicitacion_view', args=[self.funcionario.pk],
        ), {'mensaje': 'Cuarto motivo'})

        self.assertRedirects(response, reverse('delegado_equipo_view'))
        self.assertEqual(Felicitacion.objects.filter(funcionario=self.funcionario, periodo=self.periodo).count(), 3)
        self.assertFalse(Notificacion.objects.filter(destinatario=self.funcionario).exists())

    def test_delegate_cannot_congratulate_staff_from_another_delegation(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse(
            'delegado_enviar_felicitacion_view', args=[self.otro_funcionario.pk],
        ), {'mensaje': 'Felicitación fuera de mi delegación'})

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Felicitacion.objects.exists())

    def test_felicitations_reset_when_the_measurement_period_changes(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        periodo_anterior = Periodo.objects.create(
            fecha_inicio=date(2025, 1, 1),
            fecha_termino=date(2025, 12, 31),
            dias_computables=261,
        )
        for index in range(3):
            Felicitacion.objects.create(
                funcionario=self.funcionario,
                delegado=self.delegado,
                periodo=periodo_anterior,
                mensaje=f'Felicitación anterior {index + 1}',
            )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        team_response = self.client.get(reverse('delegado_equipo_view'))
        self.assertContains(team_response, '0/3')
        self.assertContains(team_response, 'Enviar felicitaciones')
        response = self.client.post(reverse(
            'delegado_enviar_felicitacion_view', args=[self.funcionario.pk],
        ), {'mensaje': 'Nueva felicitación de este período'})

        self.assertRedirects(response, reverse('delegado_equipo_view'))
        self.assertEqual(Felicitacion.objects.filter(
            funcionario=self.funcionario,
            periodo=self.periodo,
        ).count(), 1)

        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)
        dashboard_response = self.client.get(reverse('funcionario_demo_view'))
        self.assertContains(dashboard_response, 'Nueva felicitación de este período')
        self.assertNotContains(dashboard_response, 'Felicitación anterior')

    def test_staff_dashboard_displays_received_felicitation_message(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        Felicitacion.objects.create(
            funcionario=self.funcionario,
            delegado=self.delegado,
            periodo=self.periodo,
            mensaje='Gracias por tu compromiso con la comunidad.',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        response = self.client.get(reverse('funcionario_demo_view'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mis felicitaciones')
        self.assertContains(response, 'Gracias por tu compromiso con la comunidad.')
        self.assertContains(response, 'delegado Prueba')

    def test_delegate_assigns_staff_tracks_and_approves_commitment(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        response = self.client.post(reverse('delegado_compromiso_nuevo_view'), {
            'accion': 'guardar',
            'fecha_comprometida': '2026-12-15',
            'responsable': self.funcionario.pk,
            'solicitante': 'Junta vecinal',
            'territorio': 'Centro',
            'observacion': 'Coordinar operativo comunitario',
        })

        compromiso = Compromiso.objects.get(solicitante='Junta vecinal')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(compromiso.delegacion, self.delegacion)
        self.assertEqual(compromiso.responsable, self.funcionario)
        self.assertEqual(compromiso.estado, 'ingresado')
        self.assertEqual(CompromisoEstadoHistorial.objects.filter(compromiso=compromiso).count(), 1)

        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)
        update_url = reverse('funcionario_compromiso_view', args=[compromiso.pk])
        response = self.client.post(update_url, {'estado': 'revision', 'observacion': 'No puede omitir el avance'})
        self.assertEqual(response.status_code, 200)
        compromiso.refresh_from_db()
        self.assertEqual(compromiso.estado, 'ingresado')

        response = self.client.post(update_url, {'estado': 'en_proceso', 'observacion': 'Gestión iniciada'})
        self.assertEqual(response.status_code, 302)
        compromiso.refresh_from_db()
        self.assertEqual(compromiso.estado, 'en_proceso')

        response = self.client.post(update_url, {'estado': 'revision', 'observacion': 'Trabajo terminado'})
        self.assertEqual(response.status_code, 302)
        compromiso.refresh_from_db()
        self.assertEqual(compromiso.estado, 'revision')

        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        response = self.client.post(
            reverse('delegado_compromiso_view', args=[compromiso.pk]),
            {'accion': 'estado', 'estado': 'realizado', 'observacion': 'Cumplimiento validado'},
        )
        compromiso.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(compromiso.estado, 'realizado')
        self.assertEqual(CompromisoEstadoHistorial.objects.filter(compromiso=compromiso).count(), 4)

    def test_delegate_verification_queue_only_shows_own_delegation(self):
        local_evidence = Evidencia.objects.create(
            actividad=self.actividad,
            archivo=SimpleUploadedFile('local.pdf', b'local evidence'),
            formato='pdf',
            tamanio_bytes=14,
            autor=self.funcionario,
        )
        Evidencia.objects.create(
            actividad=self.actividad_ajena,
            archivo=SimpleUploadedFile('other.pdf', b'other evidence'),
            formato='pdf',
            tamanio_bytes=14,
            autor=self.otro_funcionario,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_verificar_view'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, local_evidence.actividad.codigo_evidencia)
        self.assertNotContains(response, self.actividad_ajena.codigo_evidencia)

    def test_delegate_cannot_validate_evidence_from_another_delegation(self):
        other_evidence = Evidencia.objects.create(
            actividad=self.actividad_ajena,
            archivo=SimpleUploadedFile('other.pdf', b'other evidence'),
            formato='pdf',
            tamanio_bytes=14,
            autor=self.otro_funcionario,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse(
            'delegado_validar_evidencia_view', args=[other_evidence.pk],
        ), {'decision': 'aprobada', 'observacion': ''})

        self.assertEqual(response.status_code, 404)
        other_evidence.refresh_from_db()
        self.assertEqual(other_evidence.estado, 'pendiente')

    def test_delegate_can_approve_evidence_from_own_delegation(self):
        evidence = Evidencia.objects.create(
            actividad=self.actividad,
            archivo=SimpleUploadedFile('local.pdf', b'local evidence'),
            formato='pdf',
            tamanio_bytes=14,
            autor=self.funcionario,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse(
            'delegado_validar_evidencia_view', args=[evidence.pk],
        ), {'decision': 'aprobada', 'observacion': ''})

        evidence.refresh_from_db()
        self.actividad.refresh_from_db()
        self.assertRedirects(response, reverse('delegado_verificar_view'), fetch_redirect_response=False)
        self.assertEqual(evidence.estado, 'aprobada')
        self.assertEqual(self.actividad.estado, 'validada')
        self.assertTrue(Validacion.objects.filter(
            evidencia=evidence,
            verificador=self.delegado,
            decision='aprobada',
        ).exists())

    def test_delegate_cannot_assign_commitment_to_staff_from_another_delegation(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        response = self.client.post(reverse('delegado_compromiso_nuevo_view'), {
            'accion': 'guardar',
            'fecha_comprometida': '2026-12-15',
            'responsable': self.otro_funcionario.pk,
            'solicitante': 'Junta vecinal',
            'territorio': 'Centro',
            'observacion': 'Compromiso fuera del territorio',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Compromiso.objects.filter(solicitante='Junta vecinal').exists())

    def test_editing_commitment_keeps_original_solicitant_unchanged(self):
        compromiso = Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            solicitante='Junta Vecinal Centro',
            territorio='Centro',
            observacion='Reparar luminaria',
            fecha_comprometida=date(2026, 12, 15),
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        url = reverse('delegado_compromiso_view', args=[compromiso.pk])

        response = self.client.get(url)
        self.assertContains(response, 'Junta Vecinal Centro')
        self.assertNotContains(response, 'name="solicitante"')

        response = self.client.post(url, {
            'accion': 'guardar',
            'solicitante': 'Solicitante alterado',
            'responsable': self.funcionario.pk,
            'territorio': 'Centro',
            'observacion': 'Reparación actualizada',
        })

        self.assertEqual(response.status_code, 302)
        compromiso.refresh_from_db()
        self.assertEqual(compromiso.solicitante, 'Junta Vecinal Centro')

    def test_linked_solicitant_is_visible_in_agenda_and_update_screen(self):
        persona = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-SOL-001',
            nombre='María González',
        )
        compromiso = Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            persona=persona,
            solicitante='',
            territorio='Centro',
            observacion='Reparar luminaria',
            fecha_comprometida=date(2026, 12, 15),
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        agenda_response = self.client.get(reverse('agenda_colectiva_view'))
        update_response = self.client.get(
            reverse('funcionario_compromiso_view', args=[compromiso.pk]),
        )

        self.assertEqual(agenda_response.context['compromisos_json'][0]['solicitante'], 'María González')
        self.assertContains(update_response, 'María González')
        self.assertNotContains(update_response, 'name="solicitante"')

        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        delegate_response = self.client.get(
            reverse('delegado_compromiso_view', args=[compromiso.pk]),
        )
        self.assertContains(delegate_response, 'María González')
        self.assertNotContains(delegate_response, 'name="solicitante"')

    def test_delegate_and_staff_cannot_access_another_delegations_commitment(self):
        compromiso = Compromiso.objects.create(
            delegacion=self.otra_delegacion,
            responsable=self.otro_funcionario,
            solicitante='Organización vecinal',
            fecha_comprometida=date(2026, 12, 15),
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_compromiso_view', args=[compromiso.pk]))
        self.assertEqual(response.status_code, 404)

        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)
        response = self.client.get(reverse('funcionario_compromiso_view', args=[compromiso.pk]))
        self.assertEqual(response.status_code, 404)

    def test_delegate_sees_only_own_delegation_activity_and_social_attention(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_demo_view'))
        self.assertContains(response, 'Operativo comunitario Centro')
        self.assertContains(response, 'CASO-CENTRO')
        self.assertNotContains(response, 'Operativo comunitario Norte')
        self.assertNotContains(response, 'CASO-NORTE')

        response = self.client.get(reverse('delegado_actividades_view'))
        self.assertContains(response, 'Operativo comunitario Centro')
        self.assertNotContains(response, 'Operativo comunitario Norte')

        response = self.client.get(reverse('delegado_atenciones_view'))
        self.assertContains(response, 'CASO-CENTRO')
        self.assertNotContains(response, 'CASO-NORTE')

        response = self.client.get(reverse('delegado_equipo_view'))
        self.assertContains(response, 'funcionario Prueba')
        self.assertNotContains(response, 'otro Prueba')
        self.assertContains(response, reverse('delegado_actividades_view'))
        self.assertContains(response, reverse('delegado_atenciones_view'))
        self.assertContains(response, reverse('delegado_compromisos_view'))
        self.assertContains(response, reverse('delegado_equipo_view'))

    def test_delegate_dashboard_renders_mobile_header_structure(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_demo_view'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'delegate-page-header')
        self.assertContains(response, 'delegate-header-account')
        self.assertContains(response, self.delegacion.nombre)
        self.assertContains(response, 'Período actual')

    def test_delegate_tube_and_filters_are_limited_to_own_delegation(self):
        Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            solicitante='Junta local',
            territorio='Centro',
            observacion='Solicitud local del TUBO',
            fecha_comprometida=date(2026, 12, 15),
        )
        Compromiso.objects.create(
            delegacion=self.otra_delegacion,
            responsable=self.otro_funcionario,
            solicitante='Junta del Norte',
            territorio='Norte',
            observacion='Solicitud externa del TUBO',
            fecha_comprometida=date(2026, 12, 15),
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_demo_view'), {'panel': 'tubo'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Solicitud local del TUBO')
        self.assertContains(response, 'Operativo comunitario Centro')
        self.assertContains(response, 'CASO-CENTRO')
        self.assertNotContains(response, 'Solicitud externa del TUBO')
        self.assertNotContains(response, 'Operativo comunitario Norte')
        self.assertNotContains(response, 'CASO-NORTE')
        self.assertEqual(response.context['backlog_summary']['total'], 3)

        filtered_response = self.client.get(reverse('delegado_demo_view'), {
            'panel': 'tubo',
            'q': 'Norte',
        })
        self.assertEqual(filtered_response.context['backlog_total'], 0)
        self.assertNotContains(filtered_response, 'Solicitud externa del TUBO')

    def test_delegate_tube_keeps_table_view_after_filtering(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_demo_view'), {
            'panel': 'tubo',
            'vista': 'tabla',
            'q': 'Centro',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['backlog_view'], 'tabla')
        self.assertContains(response, 'data-tube-layout="table" style=""')
        self.assertContains(response, 'data-tube-view="table" aria-pressed="true"')

    def test_delegate_can_register_and_filter_only_own_letters(self):
        CartaDelegacion.objects.create(
            delegacion=self.otra_delegacion,
            folio='NORTE-001',
            fecha_emision=date(2026, 11, 10),
            destinatario='Destinatario Norte',
            asunto='Carta externa',
        )
        CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.funcionario,
            folio='CENTRO-FUNC-001',
            fecha_emision=date(2026, 11, 10),
            destinatario='Destinatario del funcionario',
            asunto='Carta de otro usuario',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        summary_response = self.client.get(reverse('delegado_demo_view'))
        self.assertContains(summary_response, 'data-open-carta-dialog')
        self.assertContains(summary_response, 'id="delegado-carta-dialog"')

        create_response = self.client.post(reverse('delegado_demo_view'), {
            'accion': 'crear_carta',
            'folio': 'CENTRO-001',
            'fecha_emision': '2026-11-12',
            'destinatario': 'Junta vecinal Centro',
            'institucion': 'Municipalidad',
            'asunto': 'Coordinación comunitaria',
            'contenido': 'Invitación a reunión',
            'estado': 'pendiente',
            'fecha_envio': '',
            'observaciones': 'Enviar copia a la directiva',
        })

        self.assertRedirects(create_response, reverse('delegado_cartas_view'))
        carta = CartaDelegacion.objects.get(folio='CENTRO-001')
        self.assertEqual(carta.delegacion, self.delegacion)
        self.assertEqual(carta.registrada_por, self.delegado)

        response = self.client.get(reverse('delegado_cartas_view'))
        self.assertContains(response, 'CENTRO-001')
        self.assertNotContains(response, 'NORTE-001')
        self.assertNotContains(response, 'CENTRO-FUNC-001')
        self.assertNotContains(response, 'name="folio"')
        self.assertContains(response, 'TUBO Cartas')

        filtered_response = self.client.get(reverse('delegado_cartas_view'), {'q': 'CENTRO-001'})
        self.assertContains(filtered_response, 'CENTRO-001')
        self.assertNotContains(filtered_response, 'CENTRO-FUNC-001')

    def test_delegate_letters_support_board_and_table_views_with_form_states(self):
        CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.delegado,
            folio='CENTRO-TAB-001',
            destinatario='Destinatario de prueba',
            asunto='Seguimiento de prueba',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        board_response = self.client.get(reverse('delegado_cartas_view'))
        self.assertEqual(board_response.status_code, 200)
        self.assertEqual(board_response.context['cartas_view'], 'tablero')
        self.assertEqual(
            [column['key'] for column in board_response.context['carta_columns']],
            ['pendiente', 'enviada', 'respondida', 'anulada'],
        )
        self.assertContains(board_response, 'data-carta-card')
        self.assertContains(board_response, 'data-cartas-view="board"')

        table_response = self.client.get(reverse('delegado_cartas_view'), {'vista': 'tabla'})
        self.assertEqual(table_response.context['cartas_view'], 'tabla')
        self.assertContains(table_response, 'data-cartas-layout="table" style=""')

    def test_delegate_can_move_owned_letter_and_sent_state_sets_date(self):
        carta = CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.delegado,
            folio='CENTRO-MOVE-001',
            destinatario='Destinatario de prueba',
            asunto='Carta para enviar',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse('delegado_actualizar_estado_carta_view'), {
            'id': carta.pk,
            'estado': 'enviada',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['estado'], 'enviada')
        carta.refresh_from_db()
        self.assertEqual(carta.estado, 'enviada')
        self.assertEqual(carta.fecha_envio, timezone.localdate())

    def test_delegate_cannot_move_letter_registered_by_another_user(self):
        carta = CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.funcionario,
            folio='CENTRO-OTHER-001',
            destinatario='Destinatario de prueba',
            asunto='Carta de otro usuario',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse('delegado_actualizar_estado_carta_view'), {
            'id': carta.pk,
            'estado': 'anulada',
        })

        self.assertEqual(response.status_code, 404)
        carta.refresh_from_db()
        self.assertEqual(carta.estado, 'pendiente')

    def test_delegate_cannot_mark_future_letter_as_sent(self):
        carta = CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.delegado,
            folio='CENTRO-FUTURE-001',
            fecha_emision=date(2027, 1, 1),
            destinatario='Destinatario de prueba',
            asunto='Carta futura',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse('delegado_actualizar_estado_carta_view'), {
            'id': carta.pk,
            'estado': 'enviada',
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn('fecha de emisión', response.json()['error'])
        carta.refresh_from_db()
        self.assertEqual(carta.estado, 'pendiente')

    def test_non_delegate_cannot_move_letter(self):
        carta = CartaDelegacion.objects.create(
            delegacion=self.delegacion,
            registrada_por=self.delegado,
            folio='CENTRO-ROLE-001',
            destinatario='Destinatario de prueba',
            asunto='Carta protegida',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        response = self.client.post(reverse('delegado_actualizar_estado_carta_view'), {
            'id': carta.pk,
            'estado': 'anulada',
        })

        self.assertEqual(response.status_code, 403)

    def test_delegate_tube_includes_records_from_selected_local_date(self):
        registration_time = timezone.make_aware(datetime(2026, 10, 1, 0, 30))
        Actividad.objects.filter(pk=self.actividad.pk).update(fecha_registro=registration_time)
        AtencionSocial.objects.filter(actividad=self.actividad).update(fecha_registro=registration_time)
        compromiso = Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            solicitante='Junta local',
            territorio='Centro',
            observacion='Compromiso del TUBO por fecha',
            fecha_comprometida=date(2026, 12, 15),
        )
        Compromiso.objects.filter(pk=compromiso.pk).update(fecha_registro=registration_time)
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_demo_view'), {
            'panel': 'tubo',
            'desde': '2026-10-01',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Operativo comunitario Centro')
        self.assertContains(response, 'CASO-CENTRO')
        self.assertContains(response, 'Compromiso del TUBO por fecha')

    def test_delegate_can_read_own_activity_but_cannot_upload_evidence_as_staff(self):
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        url = reverse('actividad_detalle_view', args=[self.actividad.pk])

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Operativo comunitario Centro')
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, 'Actividades')
        self.assertNotContains(response, 'Agregar evidencia')

        response = self.client.get(reverse('actividad_detalle_view', args=[self.actividad_ajena.pk]))
        self.assertEqual(response.status_code, 404)

        response = self.client.post(url, {})
        self.assertEqual(response.status_code, 403)

    def test_staff_upload_saves_image_and_queues_evidence_for_review(self):
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), 'red').save(image_buffer, format='PNG')
        upload = SimpleUploadedFile(
            'evidencia.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        with tempfile.TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            with patch(
                'funcionario_demo_app.views.notificar_accion_funcionario',
                side_effect=RuntimeError('notification unavailable'),
            ):
                response = self.client.post(
                    reverse('actividad_detalle_view', args=[self.actividad.pk]),
                    {'archivo': upload},
                )

            self.assertRedirects(
                response,
                reverse('actividad_detalle_view', args=[self.actividad.pk]),
                fetch_redirect_response=False,
            )
            evidencia = Evidencia.objects.get(actividad=self.actividad)
            self.assertEqual(evidencia.estado, 'pendiente')
            self.assertTrue(evidencia.archivo.storage.exists(evidencia.archivo.name))

    def test_staff_upload_reports_storage_error_without_server_error(self):
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), 'red').save(image_buffer, format='PNG')
        upload = SimpleUploadedFile(
            'evidencia.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        with patch.object(Evidencia.objects, 'create', side_effect=PermissionError('media directory is read-only')):
            response = self.client.post(
                reverse('actividad_detalle_view', args=[self.actividad.pk]),
                {'archivo': upload},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No se pudo guardar la imagen')
        self.assertFalse(Evidencia.objects.filter(actividad=self.actividad).exists())

    def test_new_activity_rolls_back_if_attached_image_cannot_be_saved(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), 'red').save(image_buffer, format='PNG')
        upload = SimpleUploadedFile(
            'evidencia.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )
        self.iniciar_sesion_rol('FUNCIONARIO', self.funcionario)

        with patch.object(Evidencia.objects, 'create', side_effect=PermissionError('media directory is read-only')):
            response = self.client.post(reverse('registrar_actividad_view'), {
                'fecha_actividad': '2026-12-10',
                'item': self.actividad.item.pk,
                'accion': 'Visita domiciliaria',
                'descripcion': 'Actividad con evidencia',
                'origen_tipo': 'personal',
                'evidencia': upload,
            })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No se pudo guardar la imagen')
        self.assertFalse(Actividad.objects.filter(descripcion='Actividad con evidencia').exists())

    def test_delegate_agenda_is_scoped_and_links_to_commitment_review(self):
        local_commitment = Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            solicitante='Junta de Centro',
            fecha_comprometida=date(2026, 12, 15),
        )
        Compromiso.objects.create(
            delegacion=self.otra_delegacion,
            responsable=self.otro_funcionario,
            solicitante='Junta del Norte',
            fecha_comprometida=date(2026, 12, 15),
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('agenda_colectiva_view'))
        self.assertContains(response, 'Junta de Centro')
        self.assertNotContains(response, 'Junta del Norte')
        self.assertContains(response, reverse('delegado_compromiso_view', args=[local_commitment.pk]))

    def test_delegate_compromise_date_is_read_only_in_list_and_edit(self):
        compromiso = Compromiso.objects.create(
            delegacion=self.delegacion,
            responsable=self.funcionario,
            solicitante='Junta de Centro',
            territorio='Centro',
            fecha_comprometida=date(2026, 12, 15),
            observacion='Mantener fecha comprometida',
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        list_url = reverse('delegado_compromisos_view')
        detail_url = reverse('delegado_compromiso_view', args=[compromiso.pk])

        list_response = self.client.get(list_url)
        self.assertEqual(list_response.status_code, 200)
        self.assertContains(list_response, '15/12/2026')
        self.assertNotContains(list_response, 'name="fecha_comprometida"')

        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, '15/12/2026')
        self.assertNotContains(detail_response, 'name="fecha_comprometida"')

        response = self.client.post(detail_url, {
            'accion': 'guardar',
            'fecha_comprometida': '2027-01-20',
            'responsable': self.funcionario.pk,
            'solicitante': compromiso.solicitante,
            'territorio': compromiso.territorio,
            'observacion': compromiso.observacion,
        })
        compromiso.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(compromiso.fecha_comprometida, date(2026, 12, 15))

    def test_delegate_meta_list_only_shows_current_period_staff_from_own_delegation(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        cargo = self.actividad.item.cargo
        Meta.objects.create(
            item=self.actividad.item,
            cargo=cargo,
            funcionario=self.funcionario,
            periodo=self.periodo,
            valor_objetivo=10,
            ponderador_pct=100,
            autor=self.delegado,
        )
        Meta.objects.create(
            item=self.actividad.item,
            cargo=cargo,
            funcionario=self.otro_funcionario,
            periodo=self.periodo,
            valor_objetivo=20,
            ponderador_pct=100,
            autor=self.delegado,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('delegado_metas_view'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'funcionario Prueba')
        self.assertNotContains(response, 'otro Prueba')

    def test_delegate_can_create_meta_for_own_staff_and_period(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        self.funcionario.cargo = self.actividad.item.cargo
        self.funcionario.save(update_fields=['cargo'])
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.post(reverse('delegado_meta_nueva_view'), {
            'item': self.actividad.item.pk,
            'funcionarios': [self.funcionario.pk],
            'valor_objetivo': '10',
            'ponderador_pct': '100',
            'umbral_minimo_pct': '80',
            'maximo_computable_pct': '150',
            'vigente': 'on',
        })

        self.assertRedirects(response, reverse('delegado_metas_view'))
        meta = Meta.objects.get(funcionario=self.funcionario, periodo=self.periodo)
        self.assertEqual(meta.autor, self.delegado)
        self.assertEqual(meta.item, self.actividad.item)

    def test_editing_meta_keeps_assigned_staff_without_posted_selector(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        meta = Meta.objects.create(
            item=self.actividad.item,
            cargo=self.actividad.item.cargo,
            funcionario=self.funcionario,
            periodo=self.periodo,
            valor_objetivo=10,
            ponderador_pct=100,
            autor=self.delegado,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)
        edit_url = reverse('delegado_meta_editar_view', args=[meta.pk])

        response = self.client.get(edit_url)
        assigned_list = response.content.decode().split('data-official-list="assigned"', 1)[1].split('</ul>', 1)[0]
        self.assertIn(f'data-official-id="{self.funcionario.pk}"', assigned_list)
        self.assertIn('funcionario Prueba', assigned_list)

        response = self.client.post(edit_url, {
            'item': self.actividad.item.pk,
            'valor_objetivo': '12',
            'ponderador_pct': '100',
            'umbral_minimo_pct': '80',
            'maximo_computable_pct': '150',
            'vigente': 'on',
        })

        self.assertRedirects(response, reverse('delegado_metas_view'))
        meta.refresh_from_db()
        self.assertEqual(meta.funcionario, self.funcionario)
        self.assertEqual(meta.valor_objetivo, 12)

    def test_delegate_cannot_create_or_manage_meta_for_another_delegation(self):
        Periodo.objects.filter(pk=self.periodo.pk).update(estado='abierto')
        cargo = self.actividad.item.cargo
        self.otro_funcionario.cargo = cargo
        self.otro_funcionario.save(update_fields=['cargo'])
        meta_ajena = Meta.objects.create(
            item=self.actividad.item,
            cargo=cargo,
            funcionario=self.otro_funcionario,
            periodo=self.periodo,
            valor_objetivo=10,
            ponderador_pct=100,
            autor=self.delegado,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        create_response = self.client.post(reverse('delegado_meta_nueva_view'), {
            'item': self.actividad.item.pk,
            'funcionarios': [self.otro_funcionario.pk],
            'valor_objetivo': '10',
            'ponderador_pct': '100',
            'umbral_minimo_pct': '80',
            'maximo_computable_pct': '150',
            'vigente': 'on',
        })
        edit_response = self.client.get(reverse('delegado_meta_editar_view', args=[meta_ajena.pk]))
        delete_response = self.client.post(reverse('delegado_meta_eliminar_view', args=[meta_ajena.pk]))

        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(Meta.objects.filter(pk=meta_ajena.pk).exists())

    def test_delegate_evidence_endpoint_returns_only_delegation_files(self):
        Evidencia.objects.create(
            actividad=self.actividad,
            archivo='evidencias/centro.jpg',
            formato='jpg',
            tamanio_bytes=100,
            autor=self.funcionario,
        )
        Evidencia.objects.create(
            actividad=self.actividad_ajena,
            archivo='evidencias/norte.jpg',
            formato='jpg',
            tamanio_bytes=100,
            autor=self.otro_funcionario,
        )
        self.iniciar_sesion_rol('DELEGADO', self.delegado)

        response = self.client.get(reverse('evidencias_json_view'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['codigo'] for item in response.json()], ['ACT-CENTRO1'])
class ImageEvidenceFieldTests(SimpleTestCase):
    def png_upload(self, filename='evidence.png'):
        content = BytesIO()
        Image.new('RGB', (1, 1), 'red').save(content, format='PNG')
        return SimpleUploadedFile(filename, content.getvalue(), content_type='image/png')

    def jpeg_upload(self, filename='evidence.jpg'):
        content = BytesIO()
        Image.new('RGB', (1, 1), 'red').save(content, format='JPEG')
        return SimpleUploadedFile(filename, content.getvalue(), content_type='image/jpeg')

    def test_accepts_valid_image_and_limits_browser_picker(self):
        form = EvidenciaForm()

        self.assertEqual(form.fields['archivo'].clean(self.png_upload()).name, 'evidence.png')
        self.assertEqual(
            form.fields['archivo'].widget.attrs['accept'],
            'image/jpeg,image/png,image/gif,image/webp,image/bmp',
        )

    def test_accepts_valid_jpeg_evidence(self):
        form = EvidenciaForm()

        self.assertEqual(form.fields['archivo'].clean(self.jpeg_upload()).name, 'evidence.jpg')

    def test_rejects_pdf_and_word_even_when_renamed_as_image(self):
        field = ImageEvidenceField()
        uploads = (
            SimpleUploadedFile('document.pdf', b'%PDF-1.4 fake', content_type='application/pdf'),
            SimpleUploadedFile('document.docx', b'PK\x03\x04fake', content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
            SimpleUploadedFile('renamed.jpg', b'%PDF-1.4 fake', content_type='image/jpeg'),
        )

        for upload in uploads:
            with self.subTest(filename=upload.name), self.assertRaises(ValidationError):
                field.clean(upload)

    def test_optional_activity_evidence_uses_same_image_validation(self):
        field = ActividadForm.base_fields['evidencia']

        with self.assertRaises(ValidationError):
            field.clean(SimpleUploadedFile('document.pdf', b'%PDF-1.4 fake'))


class FuncionarioListadoTests(SimpleTestCase):
    def test_activities_are_scoped_to_the_active_staff_member(self):
        funcionario = SimpleNamespace(pk=4)
        periodo = SimpleNamespace(pk=12)
        actividad_query = Mock()
        actividad_query.select_related.return_value.order_by.return_value = []
        actividad_manager = Mock(filter=Mock(return_value=actividad_query))
        request = RequestFactory().get('/funcionario/actividades/')
        request.session = {'user_role': 'FUNCIONARIO'}

        with (
            patch('funcionario_demo_app.views._funcionario_actual', return_value=funcionario),
            patch('funcionario_demo_app.views._periodo_actual', return_value=periodo),
            patch.object(Actividad, 'objects', actividad_manager),
            patch('funcionario_demo_app.views.render', return_value=object()),
        ):
            response = actividades_view(request)

        self.assertIsNotNone(response)
        actividad_manager.filter.assert_called_once_with(funcionario=funcionario, periodo=periodo)

    def test_activities_are_empty_when_there_is_no_current_period(self):
        funcionario = SimpleNamespace(pk=4)
        actividad_manager = Mock()
        none_query = actividad_manager.none.return_value
        none_query.select_related.return_value.order_by.return_value = []
        request = RequestFactory().get('/funcionario/actividades/')
        request.session = {'user_role': 'FUNCIONARIO'}

        with (
            patch('funcionario_demo_app.views._funcionario_actual', return_value=funcionario),
            patch('funcionario_demo_app.views._periodo_actual', return_value=None),
            patch.object(Actividad, 'objects', actividad_manager),
            patch('funcionario_demo_app.views.render', return_value=object()),
        ):
            response = actividades_view(request)

        self.assertIsNotNone(response)
        actividad_manager.none.assert_called_once_with()
        actividad_manager.filter.assert_not_called()

    def test_collective_agenda_is_scoped_to_the_active_staff_member(self):
        funcionario = SimpleNamespace(pk=4)
        compromiso_query = Mock()
        compromiso_query.select_related.return_value.order_by.return_value = []
        compromiso_manager = Mock(filter=Mock(return_value=compromiso_query))
        request = RequestFactory().get('/funcionario/agenda-colectiva/')
        request.session = {'user_role': 'FUNCIONARIO'}

        with (
            patch('funcionario_demo_app.views._funcionario_actual', return_value=funcionario),
            patch('funcionario_demo_app.views.Compromiso.objects', compromiso_manager),
            patch('funcionario_demo_app.views.render', return_value=object()),
        ):
            response = agenda_colectiva_view(request)

        self.assertIsNotNone(response)
        compromiso_manager.filter.assert_called_once_with(responsable=funcionario)


class AtencionesSocialesViewTests(SimpleTestCase):
    def test_view_lists_social_attention_for_active_staff_member(self):
        funcionario = SimpleNamespace(pk=4)
        catalogo_tipo = SimpleNamespace(
            nombre='Orientación familiar',
            categoria='atencion',
            get_categoria_display=lambda: 'Atención',
        )
        catalogo_subtipo = SimpleNamespace(nombre='Orientación jurídica')
        delegacion = SimpleNamespace(nombre='Delegación Norte')
        actividad = SimpleNamespace(pk=12, descripcion='Acompañamiento social')
        atencion = SimpleNamespace(
            persona=SimpleNamespace(referencia_anonima='CASO-001'),
            solicitante='María Pérez',
            descripcion='Consulta por apoyo familiar',
            delegacion=delegacion,
            catalogo_tipo=catalogo_tipo,
            catalogo_subtipo=catalogo_subtipo,
            catalogo_subtipo_id=5,
            delegacion_id=8,
            orden_gestion=1,
            fecha=date(2026, 9, 25),
            resultado='Derivación realizada',
            actividad=actividad,
            actividad_id=actividad.pk,
        )
        request = RequestFactory().get('/atencion-social/')
        request.session = {'user_role': 'FUNCIONARIO', 'user_id': 4}
        usuario_manager = Mock()
        usuario_manager.select_related.return_value.filter.return_value.first.return_value = funcionario
        atencion_query = Mock()
        atencion_query.select_related.return_value.order_by.return_value = [atencion]

        with (
            patch.object(Usuario, 'objects', usuario_manager),
            patch.object(AtencionSocial, 'objects', Mock(filter=Mock(return_value=atencion_query))),
            patch('funcionario_demo_app.views.render', return_value=object()) as render,
        ):
            response = atenciones_sociales_view(request)

        self.assertIsNotNone(response)
        self.assertEqual(render.call_args.args[1], 'funcionario_demo_app/atenciones_sociales.html')
        self.assertEqual(render.call_args.args[2]['atenciones_json'][0]['persona'], 'CASO-001')
        self.assertEqual(render.call_args.args[2]['atenciones_json'][0]['tipo'], 'Orientación familiar')
        self.assertEqual(render.call_args.args[2]['atenciones_json'][0]['subatencion'], 'Orientación jurídica')
        self.assertEqual(reverse('atenciones_sociales_view'), '/funcionario/atencion-social/')

    def test_new_attention_post_saves_and_redirects_to_history(self):
        funcionario = SimpleNamespace(pk=4)
        atencion = SimpleNamespace(persona=SimpleNamespace(referencia_anonima='CASO-001'))
        request = RequestFactory().post('/atencion-social/nueva/')
        request.session = {'user_role': 'FUNCIONARIO', 'user_id': 4}
        usuario_manager = Mock()
        usuario_manager.select_related.return_value.filter.return_value.first.return_value = funcionario
        form = Mock()
        form.is_valid.return_value = True
        form.save.return_value = atencion

        with (
            patch.object(Usuario, 'objects', usuario_manager),
            patch('funcionario_demo_app.views.AtencionSocialForm', return_value=form) as form_class,
            patch('funcionario_demo_app.views.transaction.atomic'),
            patch('funcionario_demo_app.views.messages.success'),
            patch('funcionario_demo_app.views.notificar_accion_funcionario') as notify,
            patch('funcionario_demo_app.views.redirect', return_value='redirect') as redirect,
        ):
            response = nueva_atencion_social_view(request)

        self.assertEqual(response, 'redirect')
        form_class.assert_called_once_with({}, funcionario=funcionario)
        form.save.assert_called_once_with()
        notify.assert_called_once()
        redirect.assert_called_once_with('atenciones_sociales_view')

    def test_form_save_reuses_selected_person_and_creates_attention(self):
        persona = SimpleNamespace(pk=9, nombre='María Pérez', referencia_anonima='CASO-001')
        funcionario = SimpleNamespace(pk=4)
        tipo = SimpleNamespace(pk=3)
        catalog_query = Mock()
        catalog_query.all.return_value = catalog_query
        catalog_query.order_by.return_value = catalog_query
        with (
            patch.object(CatalogoTipo, 'objects', Mock(filter=Mock(return_value=catalog_query))),
        ):
            form = AtencionSocialForm(funcionario=funcionario)
        form.cleaned_data = {
            'solicitante': 'María Pérez',
            'persona': persona,
            'nuevo_rut': '',
            'nuevo_nombre': '',
            'nuevo_telefono': '',
            'catalogo_tipo': tipo,
            'catalogo_subtipo': None,
            'delegacion': SimpleNamespace(pk=8),
            'descripcion': 'Consulta de apoyo',
            'orden_gestion': 2,
            'fecha': date(2026, 9, 25),
            'resultado': 'Derivación realizada',
        }
        person_manager = Mock()
        person_manager.get_or_create.return_value = (persona, False)
        attention_manager = Mock()
        attention_manager.create.return_value = 'saved-attention'

        with (
            patch.object(PersonaUsuaria, 'objects', person_manager),
            patch.object(AtencionSocial, 'objects', attention_manager),
        ):
            saved = form.save()

        self.assertEqual(saved, 'saved-attention')
        person_manager.create.assert_not_called()
        attention_manager.create.assert_called_once_with(
            persona=persona,
            solicitante='María Pérez',
            descripcion='Consulta de apoyo',
            delegacion=form.cleaned_data['delegacion'],
            catalogo_tipo=tipo,
            catalogo_subtipo=None,
            funcionario=funcionario,
            orden_gestion=2,
            fecha=date(2026, 9, 25),
            resultado='Derivación realizada',
        )

    def test_form_save_generates_code_for_new_person(self):
        persona = SimpleNamespace(pk=9, nombre='María Pérez', referencia_anonima='CASO-004')
        funcionario = SimpleNamespace(pk=4)
        tipo = SimpleNamespace(pk=3)
        with (
            patch.object(CatalogoTipo, 'objects', Mock()),
        ):
            form = AtencionSocialForm(funcionario=funcionario)
        form.cleaned_data = {
            'solicitante': 'María Pérez',
            'persona': None,
            'nuevo_rut': '19864005-0',
            'nuevo_nombre': 'María Pérez',
            'nuevo_telefono': '+56912345678',
            'catalogo_tipo': tipo,
            'catalogo_subtipo': None,
            'delegacion': SimpleNamespace(pk=8),
            'descripcion': 'Primera consulta',
            'orden_gestion': 1,
            'fecha': date(2026, 9, 25),
            'resultado': '',
        }
        person_manager = Mock()
        person_manager.create.return_value = persona
        attention_manager = Mock()
        attention_manager.create.return_value = 'saved-attention'

        with (
            patch.object(PersonaUsuaria, 'crear_con_referencia_incremental', return_value=persona) as create_person,
            patch.object(PersonaUsuaria, 'objects', person_manager),
            patch.object(AtencionSocial, 'objects', attention_manager),
        ):
            saved = form.save()

        self.assertEqual(saved, 'saved-attention')
        create_person.assert_called_once_with(
            rut='19864005-0', nombre='María Pérez', telefono='+56912345678',
        )
        person_manager.create.assert_not_called()

    def test_persona_creation_increments_after_highest_existing_case(self):
        manager = Mock()
        manager.select_for_update.return_value.values_list.return_value = [
            'CASO-001', 'CASO-008', 'LEGADO-42', 'CASO-X',
        ]
        persona = SimpleNamespace(pk=11)
        manager.create.return_value = persona

        with (
            patch('admin_demo_app.models.transaction.atomic'),
            patch.object(PersonaUsuaria, 'objects', manager),
        ):
            created = PersonaUsuaria.crear_con_referencia_incremental()

        self.assertIs(created, persona)
        manager.create.assert_called_once_with(
            referencia_anonima='CASO-009', rut=None, nombre='', telefono='',
        )

class PersonaUsuariaDeduplicationTests(TestCase):
    def test_creation_reuses_existing_rut_even_when_punctuation_differs(self):
        person = PersonaUsuaria.crear_con_referencia_incremental(
            rut='12.345.678-5',
            nombre='Iván Araus Bonilla',
        )

        reused = PersonaUsuaria.crear_con_referencia_incremental(
            rut='12345678-5',
            nombre='Ivan Araus Bonilla',
            telefono='999999999',
        )

        self.assertEqual(reused.pk, person.pk)
        self.assertEqual(PersonaUsuaria.objects.filter(rut='12345678-5').count(), 1)
        self.assertEqual(reused.telefono, '999999999')


class EvidenciasJsonTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create(
            identificador_inst='FUN-EVI',
            nombres='Elena',
            apellidos='Evidencia',
            email='evidencia@muni.test',
            password_hash='hash',
        )
        self.delegacion = Delegacion.objects.create(nombre='Delegación Evidencias')
        self.usuario.delegacion = self.delegacion
        self.usuario.save(update_fields=['delegacion'])
        periodo = Periodo.objects.create(
            fecha_inicio=date(2026, 1, 1),
            fecha_termino=date(2026, 12, 31),
            dias_computables=261,
        )
        cargo = Cargo.objects.create(nombre='Gestor de evidencias')
        item = ItemMedicion.objects.create(cargo=cargo, nombre='Registro de atenciones')
        actividad = Actividad.objects.create(
            codigo_evidencia='ACT-EVID001',
            funcionario=self.usuario,
            periodo=periodo,
            fecha_actividad=date(2026, 10, 1),
            descripcion='Atención territorial',
            accion='Atención',
            item=item,
        )
        Evidencia.objects.create(
            actividad=actividad,
            archivo='evidencias/atencion.jpg',
            formato='jpg',
            tamanio_bytes=100,
            autor=self.usuario,
        )

    def test_evidencias_json_endpoint_returns_data(self):
        session = self.client.session
        session['user_role'] = 'FUNCIONARIO'
        session['user_id'] = self.usuario.pk
        session.save()

        response = self.client.get(reverse('evidencias_json_view'))

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.json(), list)
        self.assertEqual([item['codigo'] for item in response.json()], ['ACT-EVID001'])


class BuscarPersonasTests(SimpleTestCase):
    def test_search_requires_an_active_staff_member(self):
        request = RequestFactory().get('/funcionario/personas/buscar/?q=Maria')
        with patch('funcionario_demo_app.views._funcionario_actual', return_value=None):
            response = buscar_personas_view(request)

        self.assertEqual(response.status_code, 403)

    def test_search_returns_only_name_and_rut(self):
        request = RequestFactory().get('/funcionario/personas/buscar/?q=Maria')
        persona = SimpleNamespace(
            pk=7,
            nombre='María Pérez',
            rut='19864005-0',
            telefono='+56912345678',
            referencia_anonima='CASO-007',
        )
        people_query = Mock()
        people_query.order_by.return_value = [persona]
        manager = Mock(filter=Mock(return_value=people_query))
        with (
            patch('funcionario_demo_app.views._funcionario_actual', return_value=SimpleNamespace(pk=4)),
            patch.object(PersonaUsuaria, 'objects', manager),
        ):
            response = buscar_personas_view(request)

        self.assertEqual(response.status_code, 200)
        results = json.loads(response.content)['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['nombre'], 'María Pérez')
        self.assertEqual(results[0]['rut'], '19864005-0')
        self.assertEqual(set(results[0]), {'id', 'nombre', 'rut'})

    def test_search_deduplicates_people_with_rut_format_variants(self):
        request = RequestFactory().get('/funcionario/personas/buscar/?q=Ivan')
        people_query = Mock()
        people_query.order_by.return_value = [
            SimpleNamespace(pk=7, nombre='Ivan Araus Bonilla', rut='12.345.678-5'),
            SimpleNamespace(pk=8, nombre='Ivan Araus Bonilla', rut='12345678-5'),
        ]
        manager = Mock(filter=Mock(return_value=people_query))

        with (
            patch('funcionario_demo_app.views._funcionario_actual', return_value=SimpleNamespace(pk=4)),
            patch.object(PersonaUsuaria, 'objects', manager),
        ):
            response = buscar_personas_view(request)

        self.assertEqual(response.status_code, 200)
        results = json.loads(response.content)['results']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['nombre'], 'Ivan Araus Bonilla')


class AdminDemoTests(SimpleTestCase):
    def test_admin_demo_page_loads(self):
        response = self.client.get('/admin-demo/', HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Centro de Administración SGR')

    def test_admin_new_user_page_loads(self):
        response = self.client.get('/admin-demo/nuevo-usuario/', HTTP_HOST='localhost')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Registrar Nuevo Usuario')


class VerificacionEvidenciaTests(SimpleTestCase):
    def test_rejection_requires_a_correction_description(self):
        form = VerificacionEvidenciaForm({'decision': 'rechazada', 'observacion': '   '})

        self.assertFalse(form.is_valid())
        self.assertIn('observacion', form.errors)

    def test_approval_records_validation_and_updates_evidence_and_activity(self):
        verifier = SimpleNamespace(pk=9, nombres='Víctor', apellidos='Validador')
        activity = SimpleNamespace(
            codigo_evidencia='ACT-TEST',
            funcionario_id=21,
            estado='pendiente',
            evidencias=Mock(),
            save=Mock(),
        )
        activity.evidencias.exclude.return_value.filter.return_value.exists.return_value = False
        evidence = SimpleNamespace(pk=4, estado='pendiente', actividad=activity, save=Mock())
        user_manager = Mock()
        user_manager.prefetch_related.return_value.filter.return_value.first.return_value = verifier
        request = RequestFactory().post('/verificador/evidencias/4/validar/', {
            'decision': 'aprobada',
            'observacion': '',
        })
        request.session = {'user_role': 'VERIFICADOR', 'user_id': 9}

        with (
            patch.object(Usuario, 'objects', user_manager),
            patch.object(Evidencia, 'objects') as evidence_manager,
            patch.object(Validacion, 'objects') as validation_manager,
            patch('funcionario_demo_app.views.transaction.atomic'),
            patch('funcionario_demo_app.views.get_object_or_404', return_value=evidence),
            patch('funcionario_demo_app.views.messages.success'),
            patch('funcionario_demo_app.views.notificar') as notify_user,
            patch('funcionario_demo_app.views.notificar_administradores'),
        ):
            response = validar_evidencia_view(request, 4)

        self.assertEqual(response.url, reverse('verificador_evidencias_view'))
        self.assertEqual(evidence.estado, 'aprobada')
        self.assertEqual(activity.estado, 'validada')
        evidence_manager.select_for_update.assert_called_once()
        validation_manager.create.assert_called_once_with(
            evidencia=evidence,
            verificador=verifier,
            decision='aprobada',
            observacion=None,
        )
        self.assertIn('aprobada por', notify_user.call_args.args[1])

    def test_non_verifier_cannot_open_review_queue(self):
        request = RequestFactory().get('/verificador/evidencias/')
        request.session = {'user_role': 'FUNCIONARIO', 'user_id': 9}

        response = verificador_evidencias_view(request)

        self.assertEqual(response.url, '/login/')

    def test_rejection_records_feedback_and_returns_activity_for_correction(self):
        verifier = SimpleNamespace(pk=9, nombres='Víctor', apellidos='Validador')
        activity = SimpleNamespace(
            codigo_evidencia='ACT-TEST',
            funcionario_id=21,
            estado='pendiente',
            evidencias=Mock(),
            save=Mock(),
        )
        evidence = SimpleNamespace(pk=4, estado='pendiente', actividad=activity, save=Mock())
        user_manager = Mock()
        user_manager.prefetch_related.return_value.filter.return_value.first.return_value = verifier
        request = RequestFactory().post('/verificador/evidencias/4/validar/', {
            'decision': 'rechazada',
            'observacion': 'Adjunta el respaldo firmado.',
        })
        request.session = {'user_role': 'VERIFICADOR', 'user_id': 9}

        with (
            patch.object(Usuario, 'objects', user_manager),
            patch.object(Evidencia, 'objects'),
            patch.object(Validacion, 'objects') as validation_manager,
            patch('funcionario_demo_app.views.transaction.atomic'),
            patch('funcionario_demo_app.views.get_object_or_404', return_value=evidence),
            patch('funcionario_demo_app.views.messages.success'),
            patch('funcionario_demo_app.views.notificar') as notify_user,
            patch('funcionario_demo_app.views.notificar_administradores'),
        ):
            response = validar_evidencia_view(request, 4)

        self.assertEqual(response.url, reverse('verificador_evidencias_view'))
        self.assertEqual(evidence.estado, 'en_correccion')
        self.assertEqual(activity.estado, 'en_correccion')
        validation_manager.create.assert_called_once_with(
            evidencia=evidence,
            verificador=verifier,
            decision='rechazada',
            observacion='Adjunta el respaldo firmado.',
        )
        self.assertIn('Víctor Validador', notify_user.call_args.args[1])
        self.assertIn('Adjunta el respaldo firmado.', notify_user.call_args.args[1])


class EvidenceImagePreviewTests(SimpleTestCase):
    def test_preview_accepts_only_raster_image_extensions(self):
        for filename in ('foto.jpg', 'foto.JPEG', 'foto.png', 'foto.webp', 'foto.gif', 'foto.bmp'):
            with self.subTest(filename=filename):
                self.assertTrue(_es_imagen_previsualizable(filename))

        for filename in ('documento.pdf', 'script.svg', 'foto.exe'):
            with self.subTest(filename=filename):
                self.assertFalse(_es_imagen_previsualizable(filename))

    def test_owner_receives_inline_preview_with_safe_content_type(self):
        evidence_file = SimpleNamespace(name='uploads/foto.JPG', open=lambda mode: BytesIO(b'image-data'))
        evidence = SimpleNamespace(
            archivo=evidence_file,
            actividad=SimpleNamespace(funcionario_id=12),
        )
        request = RequestFactory().get('/funcionario/evidencias/5/preview/')
        request.session = {'user_role': 'FUNCIONARIO', 'user_id': 12}

        with patch('funcionario_demo_app.views.get_object_or_404', return_value=evidence):
            response = evidencia_previsualizacion_view(request, 5)

        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertIn('inline', response['Content-Disposition'])

    def test_non_owner_without_verifier_role_cannot_preview(self):
        evidence = SimpleNamespace(
            archivo=SimpleNamespace(name='foto.png'),
            actividad=SimpleNamespace(funcionario_id=12),
        )
        request = RequestFactory().get('/funcionario/evidencias/5/preview/')
        request.session = {'user_role': 'ADMIN', 'user_id': 3}

        with (
            patch('funcionario_demo_app.views.get_object_or_404', return_value=evidence),
            self.assertRaises(Http404),
        ):
            evidencia_previsualizacion_view(request, 5)


class OrganizacionesJJVVCrudTests(TestCase):
    def iniciar_sesion_organizaciones(self):
        delegacion = Delegacion.objects.create(nombre='Delegación OROC Centro')
        Usuario.objects.create(
            pk=1,
            identificador_inst='OROC-001',
            nombres='Ana',
            apellidos='Pérez',
            email='oroc@muni.test',
            password_hash='hash',
            delegacion=delegacion,
        )
        session = self.client.session
        session['user_role'] = 'ORGANIZACIONES_COMUNITARIAS'
        session['user_id'] = 1
        session['user_name'] = 'Ana Pérez'
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key
        return delegacion

    def test_directiva_person_is_created_without_creating_user(self):
        self.iniciar_sesion_organizaciones()
        response = self.client.post(reverse('main:crear_usuario_directiva_view'), {
            'rut': 'OROC-002',
            'nombre': 'María Soto',
            'telefono': '+56912345678',
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Usuario.objects.filter(identificador_inst='OROC-002').exists())
        persona = PersonaUsuaria.objects.get(rut='OROC-002')
        self.assertEqual(persona.nombre, 'María Soto')
        self.assertEqual(persona.telefono, '+56912345678')

    def test_activity_form_saves_selected_organization_for_oroc_contact(self):
        delegacion = Delegacion.objects.create(nombre='Delegación actividad OROC')
        directiva = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-ORG-1', rut='OROC-ORG-1', nombre='María Soto',
        )
        organizacion = OrganizacionJJVV.objects.create(
            organizaciones='Junta de Vecinos El Faro',
            delegacion=delegacion,
            presidente_persona=directiva,
        )
        cargo = Cargo.objects.create(nombre='Gestor actividad OROC')
        funcionario = Usuario.objects.create(
            identificador_inst='FUNC-ORG-1', nombres='Juan', apellidos='Pérez',
            email='juan.org@muni.test', password_hash='hash', delegacion=delegacion,
            cargo=cargo,
        )
        item = ItemMedicion.objects.create(cargo=cargo, nombre='Actividad territorial')
        form = ActividadForm(data={
            'fecha_actividad': '2026-11-23',
            'item': item.pk,
            'accion': 'Reunión',
            'descripcion': 'Reunión de la organización',
            'contacto_nombre': 'María Soto',
            'contacto_persona': directiva.pk,
            'origen_tipo': 'organizacion',
            'organizacion': organizacion.pk,
        }, funcionario=funcionario)

        self.assertTrue(form.is_valid(), form.errors)
        actividad = form.save(commit=False)
        self.assertEqual(actividad.origen_tipo, 'organizacion')
        self.assertEqual(actividad.organizacion, organizacion)

    def test_activity_form_creates_and_links_new_person(self):
        delegacion = Delegacion.objects.create(nombre='Delegación actividad persona nueva')
        cargo = Cargo.objects.create(nombre='Gestor actividad persona nueva')
        funcionario = Usuario.objects.create(
            identificador_inst='FUNC-PERSONA-NUEVA', nombres='Juan', apellidos='Pérez',
            email='juan.persona.nueva@muni.test', password_hash='hash', delegacion=delegacion,
            cargo=cargo,
        )
        item = ItemMedicion.objects.create(cargo=cargo, nombre='Actividad con persona nueva')
        form = ActividadForm(data={
            'fecha_actividad': '2026-11-23',
            'item': item.pk,
            'accion': 'Reunión',
            'descripcion': 'Atención a una persona nueva',
            'nuevo_rut': '19864005-0',
            'nuevo_nombre': 'Ana Pérez',
            'nuevo_telefono': '+56912345678',
        }, funcionario=funcionario)

        self.assertTrue(form.is_valid(), form.errors)
        actividad = form.save(commit=False)

        self.assertEqual(actividad.contacto_persona.nombre, 'Ana Pérez')
        self.assertEqual(actividad.contacto_persona.rut, '19864005-0')
        self.assertEqual(actividad.contacto_nombre, 'Ana Pérez')
        self.assertEqual(actividad.contacto_telefono, '+56912345678')

    def test_activity_form_rejects_unlinked_organization(self):
        delegacion = Delegacion.objects.create(nombre='Delegación actividad validación')
        directiva = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-ORG-2', rut='OROC-ORG-2', nombre='Ana Díaz',
        )
        OrganizacionJJVV.objects.create(
            organizaciones='Organización vinculada', delegacion=delegacion,
            presidente_persona=directiva,
        )
        organizacion_ajena = OrganizacionJJVV.objects.create(
            organizaciones='Organización ajena', delegacion=delegacion,
        )
        cargo = Cargo.objects.create(nombre='Gestor actividad validación')
        funcionario = Usuario.objects.create(
            identificador_inst='FUNC-ORG-2', nombres='Luis', apellidos='Soto',
            email='luis.org@muni.test', password_hash='hash', delegacion=delegacion,
            cargo=cargo,
        )
        item = ItemMedicion.objects.create(cargo=cargo, nombre='Actividad validación')
        form = ActividadForm(data={
            'fecha_actividad': '2026-11-23',
            'item': item.pk,
            'accion': 'Reunión',
            'descripcion': 'Actividad de prueba',
            'contacto_nombre': 'Ana Díaz',
            'contacto_persona': directiva.pk,
            'origen_tipo': 'organizacion',
            'organizacion': organizacion_ajena.pk,
        }, funcionario=funcionario)

        self.assertFalse(form.is_valid())
        self.assertIn('organizacion', form.errors)

    def test_person_search_returns_oroc_organizations_for_directiva(self):
        delegacion = Delegacion.objects.create(nombre='Delegación buscador OROC')
        funcionario = Usuario.objects.create(
            identificador_inst='FUNC-BUSQ-1', nombres='Pedro', apellidos='Rojas',
            email='pedro.busq@muni.test', password_hash='hash', delegacion=delegacion,
        )
        directiva = PersonaUsuaria.objects.create(
            referencia_anonima='CASO-OROC-1', rut='OROC-BUSQ-1', nombre='María Soto',
        )
        OrganizacionJJVV.objects.create(
            organizaciones='Junta de Vecinos El Faro', delegacion=delegacion,
            presidente_persona=directiva,
        )
        session = self.client.session
        session['user_role'] = 'FUNCIONARIO'
        session['user_id'] = funcionario.pk
        session.save()

        response = self.client.get(reverse('buscar_personas_view'), {'q': 'María'})

        self.assertEqual(response.status_code, 200)
        result = response.json()['results'][0]
        self.assertEqual(result['id'], directiva.pk)
        self.assertTrue(result['es_directiva'])
        self.assertEqual(result['organizaciones'][0]['nombre'], 'Junta de Vecinos El Faro')
        self.assertEqual(result['descripcion'], 'Presidente de Junta de Vecinos El Faro')
        self.assertNotIn('telefono', result)

    def test_create_search_update_and_delete_organization(self):
        delegacion_usuario = self.iniciar_sesion_organizaciones()
        form_response = self.client.get(reverse('main:nueva_organizacion_jjvv_view'))
        self.assertContains(form_response, 'name="delegacion"')
        self.assertContains(form_response, 'name="territorio_deleg"')
        self.assertContains(form_response, 'Delegación OROC Centro')
        self.assertContains(form_response, 'Territorio o sector')
        presidente = PersonaUsuaria.objects.create(referencia_anonima='CASO-OROC-P', nombre='María Soto')
        tesorero = PersonaUsuaria.objects.create(referencia_anonima='CASO-OROC-T', nombre='Luis Pérez')
        secretario = PersonaUsuaria.objects.create(referencia_anonima='CASO-OROC-S', nombre='Ana Díaz')
        datos = {
            'organizaciones': 'Junta de Vecinos El Faro',
            'domicilio_legal': 'Av. del Mar 100',
            'delegacion': '99999',
            'territorio_deleg': 'Las Compañías',
            'socios_activos': '35',
            'fecha_constitucion': '2020-05-10',
            'n_reg_pj': 'PJ-104',
            'fecha_inscripcion_reg': '2020-05-20',
            'reg_dir_n': 'DIR-31',
            'presidente_persona': presidente.pk,
            'tesorero_persona': tesorero.pk,
            'secretario_persona': secretario.pk,
        }

        response = self.client.post(reverse('main:nueva_organizacion_jjvv_view'), datos)
        self.assertRedirects(response, reverse('main:organizaciones_jjvv_list_view'))
        organizacion = OrganizacionJJVV.objects.get(organizaciones='Junta de Vecinos El Faro')
        self.assertEqual(organizacion.presidente_n, 'María Soto')
        self.assertEqual(organizacion.tesorero_n, 'Luis Pérez')
        self.assertEqual(organizacion.secretario_n, 'Ana Díaz')
        self.assertEqual(organizacion.presidente_persona, presidente)
        self.assertEqual(organizacion.tesorero_persona, tesorero)
        self.assertEqual(organizacion.secretario_persona, secretario)
        self.assertEqual(organizacion.delegacion, delegacion_usuario)
        self.assertEqual(organizacion.territorio_deleg, 'Las Compañías')
        self.assertEqual(organizacion.fecha_constitucion, date(2020, 5, 10))
        self.assertEqual(organizacion.fecha_inscripcion_reg, date(2020, 5, 20))

        edit_response = self.client.get(
            reverse('main:editar_organizacion_jjvv_view', args=[organizacion.pk]),
        )
        self.assertNotContains(edit_response, 'Navegación de organizaciones comunitarias')
        self.assertContains(edit_response, 'type="date" name="fecha_constitucion" value="2020-05-10"')
        self.assertContains(edit_response, 'type="date" name="fecha_inscripcion_reg" value="2020-05-20"')

        response = self.client.get(reverse('main:organizaciones_jjvv_list_view'), {'q': 'Las Compañías'})
        self.assertContains(response, 'Junta de Vecinos El Faro')
        self.assertContains(response, 'María Soto')
        self.assertEqual(len(response.context['organizaciones']), 1)

        datos['organizaciones'] = 'Junta de Vecinos El Faro Norte'
        datos.pop('fecha_constitucion')
        datos.pop('fecha_inscripcion_reg')
        response = self.client.post(
            reverse('main:editar_organizacion_jjvv_view', args=[organizacion.pk]),
            datos,
        )
        self.assertRedirects(response, reverse('main:organizaciones_jjvv_list_view'))
        organizacion.refresh_from_db()
        self.assertEqual(organizacion.organizaciones, 'Junta de Vecinos El Faro Norte')
        self.assertEqual(organizacion.fecha_constitucion, date(2020, 5, 10))
        self.assertEqual(organizacion.fecha_inscripcion_reg, date(2020, 5, 20))

        delete_url = reverse('main:eliminar_organizacion_jjvv_view', args=[organizacion.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 405)
        response = self.client.post(delete_url)
        self.assertRedirects(response, reverse('main:organizaciones_jjvv_list_view'))
        self.assertFalse(OrganizacionJJVV.objects.filter(pk=organizacion.pk).exists())

    def test_registration_date_cannot_precede_constitution(self):
        self.iniciar_sesion_organizaciones()
        response = self.client.post(reverse('main:nueva_organizacion_jjvv_view'), {
            'organizaciones': 'Agrupación Costera',
            'fecha_constitucion': '2022-05-10',
            'fecha_inscripcion_reg': '2022-05-01',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'La inscripción no puede ser anterior a la constitución.')
        self.assertFalse(OrganizacionJJVV.objects.exists())

    def test_officer_names_are_optional(self):
        self.iniciar_sesion_organizaciones()

        response = self.client.post(reverse('main:nueva_organizacion_jjvv_view'), {
            'organizaciones': 'Agrupación Comunitaria Norte',
        })

        self.assertRedirects(response, reverse('main:organizaciones_jjvv_list_view'))
        organizacion = OrganizacionJJVV.objects.get(organizaciones='Agrupación Comunitaria Norte')
        self.assertIsNone(organizacion.presidente_n)
        self.assertIsNone(organizacion.tesorero_n)
        self.assertIsNone(organizacion.secretario_n)

    def test_registration_requires_account_delegation(self):
        self.iniciar_sesion_organizaciones()
        Usuario.objects.filter(pk=1).update(delegacion=None)

        response = self.client.post(reverse('main:nueva_organizacion_jjvv_view'), {
            'organizaciones': 'Agrupación sin delegación',
            'territorio_deleg': 'Sector independiente',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Tu cuenta no tiene una delegación asignada')
        self.assertFalse(OrganizacionJJVV.objects.filter(organizaciones='Agrupación sin delegación').exists())

    def test_oroc_sidebar_is_only_shown_on_list(self):
        self.iniciar_sesion_organizaciones()

        new_response = self.client.get(reverse('main:nueva_organizacion_jjvv_view'))
        self.assertNotContains(new_response, 'Navegación de organizaciones comunitarias')

        organizacion = OrganizacionJJVV.objects.create(organizaciones='Junta de Vecinos El Faro')
        list_response = self.client.get(reverse('main:organizaciones_jjvv_list_view'))
        edit_response = self.client.get(
            reverse('main:editar_organizacion_jjvv_view', args=[organizacion.pk]),
        )

        self.assertContains(list_response, 'Asesoría y formación')
        self.assertNotContains(edit_response, 'Navegación de organizaciones comunitarias')

    def test_dashboard_uses_registered_organization_data(self):
        self.iniciar_sesion_organizaciones()
        OrganizacionJJVV.objects.create(
            organizaciones='Junta Vecinal Costanera',
            territorio_deleg='Coquimbo',
            socios_activos=42,
        )

        response = self.client.get(reverse('main:organizaciones_comunitarias_dashboard_view'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['organizaciones_total'], 1)
        self.assertEqual(response.context['socios_activos_total'], 42)
        self.assertEqual(response.context['territorios_total'], 1)

    def test_crud_redirects_when_role_is_not_authorized(self):
        response = self.client.get(reverse('main:organizaciones_jjvv_list_view'))

        self.assertRedirects(response, reverse('main:login_view'))
