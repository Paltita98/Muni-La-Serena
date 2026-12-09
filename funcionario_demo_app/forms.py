from django import forms
from PIL import Image, UnidentifiedImageError
from django.db.models import Q
from django.utils import timezone

from admin_demo_app.forms import MetaForm
from admin_demo_app.models import (
    Actividad,
    AtencionSocial,
    CatalogoTipo,
    CartaDelegacion,
    Compromiso,
    Delegacion,
    ItemMedicion,
    OrganizacionJJVV,
    Periodo,
    PersonaUsuaria,
    Usuario,
    Validacion,
)
from admin_demo_app.validators import validate_chilean_rut


class PersonaSolicitanteFields:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['persona'].queryset = PersonaUsuaria.objects.all()
        for field_name in ('nuevo_rut', 'nuevo_nombre', 'nuevo_telefono'):
            self.fields[field_name].widget.attrs['class'] = (
                'w-full border border-gray-300 rounded-lg px-3 py-2 text-sm '
                'focus:outline-none focus:ring-2 focus:ring-red-500'
            )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('persona'):
            return cleaned_data

        rut = cleaned_data.get('nuevo_rut', '').strip().replace('.', '').upper()
        nombre = cleaned_data.get('nuevo_nombre', '').strip()
        telefono = cleaned_data.get('nuevo_telefono', '').strip()
        if not rut:
            self.add_error('nuevo_rut', 'Ingresa el RUT o selecciona una persona existente.')
        else:
            try:
                validate_chilean_rut(rut)
            except forms.ValidationError as error:
                self.add_error('nuevo_rut', error)
            persona_existente = PersonaUsuaria.buscar_por_rut(rut)
            if persona_existente:
                cleaned_data['persona'] = persona_existente
                cleaned_data['nuevo_rut'] = ''
                cleaned_data['nuevo_nombre'] = ''
                cleaned_data['nuevo_telefono'] = ''
                return cleaned_data
        if not nombre:
            self.add_error('nuevo_nombre', 'Ingresa el nombre de la persona.')
        if not telefono:
            self.add_error('nuevo_telefono', 'Ingresa el teléfono de la persona.')
        cleaned_data['nuevo_rut'] = rut
        cleaned_data['nuevo_nombre'] = nombre
        cleaned_data['nuevo_telefono'] = telefono
        return cleaned_data

    def obtener_persona(self):
        persona = self.cleaned_data.get('persona')
        if persona:
            return persona
        return PersonaUsuaria.crear_con_referencia_incremental(
            rut=self.cleaned_data['nuevo_rut'],
            nombre=self.cleaned_data['nuevo_nombre'],
            telefono=self.cleaned_data['nuevo_telefono'],
        )


class ImageEvidenceField(forms.FileField):
    def __init__(self, *args, **kwargs):
        attrs = kwargs.pop('widget_attrs', {})
        kwargs.setdefault('widget', forms.ClearableFileInput(attrs={
            'accept': 'image/jpeg,image/png,image/gif,image/webp,image/bmp',
            **attrs,
        }))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        uploaded_file = super().clean(data, initial)
        if not uploaded_file:
            return uploaded_file
        try:
            with Image.open(uploaded_file) as image:
                if image.format not in {'JPEG', 'PNG', 'GIF', 'WEBP', 'BMP'}:
                    raise forms.ValidationError('El archivo debe ser una imagen JPG, PNG, GIF, WEBP o BMP.')
                image.verify()
        except forms.ValidationError:
            raise
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
            raise forms.ValidationError('El archivo no es una imagen válida.') from error
        finally:
            uploaded_file.seek(0)
        return uploaded_file


class EvidenciaForm(forms.Form):
    archivo = ImageEvidenceField(label="Imagen de evidencia")


class OrganizacionJJVVForm(forms.ModelForm):
    class Meta:
        model = OrganizacionJJVV
        fields = (
            'organizaciones',
            'domicilio_legal',
            'delegacion',
            'territorio_deleg',
            'socios_activos',
            'fecha_constitucion',
            'n_reg_pj',
            'fecha_inscripcion_reg',
            'reg_dir_n',
            'presidente_n',
            'tesorero_n',
            'secretario_n',
            'presidente_persona',
            'tesorero_persona',
            'secretario_persona',
        )
        labels = {
            'organizaciones': 'Nombre de la organización',
            'domicilio_legal': 'Domicilio legal',
            'delegacion': 'Delegación asignada a la organización',
            'territorio_deleg': 'Territorio o sector',
            'socios_activos': 'Socios activos',
            'fecha_constitucion': 'Fecha de constitución',
            'n_reg_pj': 'Número de registro de personalidad jurídica',
            'fecha_inscripcion_reg': 'Fecha de inscripción en el registro',
            'reg_dir_n': 'Número de registro de directorio',
            'presidente_n': 'Presidente',
            'tesorero_n': 'Tesorero',
            'secretario_n': 'Secretario',
            'presidente_persona': 'Buscar presidente',
            'tesorero_persona': 'Buscar tesorero',
            'secretario_persona': 'Buscar secretario',
        }
        widgets = {
            'organizaciones': forms.TextInput(attrs={'autocomplete': 'organization'}),
            'domicilio_legal': forms.TextInput(),
            'delegacion': forms.Select(),
            'territorio_deleg': forms.TextInput(),
            'socios_activos': forms.NumberInput(attrs={'min': 0, 'step': 1}),
            'fecha_constitucion': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'n_reg_pj': forms.TextInput(),
            'fecha_inscripcion_reg': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'reg_dir_n': forms.TextInput(),
            'presidente_n': forms.TextInput(attrs={'autocomplete': 'name'}),
            'tesorero_n': forms.TextInput(attrs={'autocomplete': 'name'}),
            'secretario_n': forms.TextInput(attrs={'autocomplete': 'name'}),
        }

    def __init__(self, *args, **kwargs):
        delegacion_usuario = kwargs.pop('delegacion_usuario', None)
        allow_all_delegations = kwargs.pop('allow_all_delegations', False)
        super().__init__(*args, **kwargs)
        self.fields['delegacion'].queryset = (
            Delegacion.objects.order_by('nombre')
            if allow_all_delegations
            else Delegacion.objects.filter(pk=delegacion_usuario.pk)
            if delegacion_usuario else Delegacion.objects.none()
        )
        if not allow_all_delegations:
            self.fields['delegacion'].initial = delegacion_usuario
        self.fields['delegacion'].disabled = not allow_all_delegations
        for field_name in ('presidente_persona', 'tesorero_persona', 'secretario_persona'):
            self.fields[field_name].queryset = PersonaUsuaria.objects.order_by('nombre')
            self.fields[field_name].required = False
            self.fields[field_name].widget = forms.HiddenInput()
            persona = getattr(self.instance, field_name, None)
            if persona:
                self.fields[field_name].widget.attrs['data-person-name'] = persona.nombre
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm '
                'focus:border-emerald-700 focus:outline-none focus:ring-2 focus:ring-emerald-100'
            )

    def clean(self):
        cleaned_data = super().clean()
        fecha_constitucion = cleaned_data.get('fecha_constitucion')
        fecha_inscripcion = cleaned_data.get('fecha_inscripcion_reg')
        if fecha_constitucion and fecha_inscripcion and fecha_inscripcion < fecha_constitucion:
            self.add_error('fecha_inscripcion_reg', 'La inscripción no puede ser anterior a la constitución.')
        for role_field, legacy_field in (
            ('presidente_persona', 'presidente_n'),
            ('tesorero_persona', 'tesorero_n'),
            ('secretario_persona', 'secretario_n'),
        ):
            persona = cleaned_data.get(role_field)
            if persona:
                cleaned_data[legacy_field] = persona.nombre
                self.instance.__dict__[legacy_field] = persona.nombre
            elif self.instance._state.adding and cleaned_data.get(legacy_field):
                self.add_error(role_field, 'Busca o agrega a esta persona para incluirla en el directorio.')
        return cleaned_data


class CartaDelegacionForm(forms.ModelForm):
    class Meta:
        model = CartaDelegacion
        fields = (
            'folio', 'fecha_emision', 'destinatario', 'institucion', 'asunto',
            'contenido', 'estado', 'fecha_envio', 'observaciones',
        )
        labels = {
            'folio': 'Folio',
            'fecha_emision': 'Fecha de emisión',
            'destinatario': 'Destinatario',
            'institucion': 'Institución',
            'asunto': 'Asunto',
            'contenido': 'Contenido de la carta',
            'estado': 'Estado',
            'fecha_envio': 'Fecha de envío',
            'observaciones': 'Observaciones',
        }
        widgets = {
            'fecha_emision': forms.DateInput(attrs={'type': 'date'}),
            'fecha_envio': forms.DateInput(attrs={'type': 'date'}),
            'contenido': forms.Textarea(attrs={'rows': 3}),
            'observaciones': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        self.delegacion = kwargs.pop('delegacion', None)
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm '
                'focus:border-red-700 focus:outline-none focus:ring-2 focus:ring-red-100'
            )

    def clean_folio(self):
        folio = self.cleaned_data['folio'].strip()
        if self.delegacion and CartaDelegacion.objects.filter(
            delegacion=self.delegacion,
            folio__iexact=folio,
        ).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe una carta con este folio en la delegación.')
        return folio

    def clean(self):
        cleaned_data = super().clean()
        fecha_emision = cleaned_data.get('fecha_emision')
        fecha_envio = cleaned_data.get('fecha_envio')
        estado = cleaned_data.get('estado')
        if fecha_emision and fecha_envio and fecha_envio < fecha_emision:
            self.add_error('fecha_envio', 'La fecha de envío no puede ser anterior a la fecha de emisión.')
        if estado in {'enviada', 'respondida'} and not fecha_envio:
            self.add_error('fecha_envio', 'Indica la fecha de envío para este estado.')
        return cleaned_data


class VerificacionEvidenciaForm(forms.Form):
    decision = forms.ChoiceField(
        label='Decisión',
        choices=(('aprobada', 'Aprobar evidencia'), ('rechazada', 'Rechazar y solicitar corrección')),
    )
    observacion = forms.CharField(
        label='Observación para el funcionario',
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('decision') == 'rechazada' and not cleaned_data.get('observacion', '').strip():
            self.add_error('observacion', 'Describe qué debe corregir el funcionario antes de devolver la evidencia.')
        return cleaned_data


class FelicitacionForm(forms.Form):
    mensaje = forms.CharField(
        label='Mensaje de felicitación',
        max_length=500,
        widget=forms.Textarea(attrs={'rows': 2, 'maxlength': 500}),
    )

    def clean_mensaje(self):
        mensaje = self.cleaned_data['mensaje'].strip()
        if not mensaje:
            raise forms.ValidationError('Escribe el motivo de la felicitación.')
        return mensaje


class ActividadForm(forms.ModelForm):
    evidencia = ImageEvidenceField(required=False, label="Adjuntar imagen de evidencia")
    nuevo_rut = forms.CharField(label='RUT', max_length=12, required=False)
    nuevo_nombre = forms.CharField(label='Nombre completo', max_length=150, required=False)
    nuevo_telefono = forms.CharField(label='Teléfono', max_length=20, required=False)

    class Meta:
        model = Actividad
        fields = (
            "fecha_actividad",
            "item",
            "accion",
            "descripcion",
            "contacto_nombre",
            "contacto_telefono",
            "contacto_persona",
            "nuevo_rut",
            "nuevo_nombre",
            "nuevo_telefono",
            "origen_tipo",
            "organizacion",
        )
        labels = {
            "fecha_actividad": "Fecha de la actividad",
            "item": "Ítem a medir",
            "accion": "Tipo de acción",
            "descripcion": "Descripción detallada",
            "contacto_nombre": "Nombre completo",
            "contacto_telefono": "Teléfono",
            "origen_tipo": "La actividad corresponde a",
            "organizacion": "Organización comunitaria",
        }
        widgets = {
            "fecha_actividad": forms.DateInput(attrs={"type": "date"}),
            "accion": forms.TextInput(),
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "contacto_nombre": forms.HiddenInput(),
            "contacto_telefono": forms.HiddenInput(),
            "contacto_persona": forms.HiddenInput(),
            "origen_tipo": forms.RadioSelect(),
        }

    def __init__(self, *args, funcionario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.funcionario = funcionario
        if not self.is_bound:
            self.initial['origen_tipo'] = None
        persona_id = self.data.get('contacto_persona') if self.is_bound else None
        persona_directiva = PersonaUsuaria.objects.filter(pk=persona_id).first() if persona_id else None
        organizaciones = OrganizacionJJVV.objects.none()
        if persona_directiva:
            organizaciones = OrganizacionJJVV.objects.filter(
                Q(presidente_persona=persona_directiva)
                | Q(tesorero_persona=persona_directiva)
                | Q(secretario_persona=persona_directiva)
            ).distinct().order_by('organizaciones')
        self.fields['organizacion'].queryset = organizaciones
        self.fields['organizacion'].required = False
        self.fields['contacto_persona'].required = False
        self.fields['nuevo_rut'].widget.attrs.update({'autocomplete': 'off', 'class': 'w-full rounded-md border border-gray-300 px-3 py-2 text-sm'})
        self.fields['nuevo_nombre'].widget.attrs.update({'autocomplete': 'name', 'class': 'w-full rounded-md border border-gray-300 px-3 py-2 text-sm'})
        self.fields['nuevo_telefono'].widget.attrs.update({'autocomplete': 'tel', 'class': 'w-full rounded-md border border-gray-300 px-3 py-2 text-sm'})
        self.fields['origen_tipo'].required = False
        if funcionario and funcionario.cargo_id:
            self.fields["item"].queryset = ItemMedicion.objects.filter(
                cargo=funcionario.cargo,
                estado="activo",
            ).order_by("nombre")
        else:
            self.fields["item"].queryset = ItemMedicion.objects.filter(estado="activo").order_by("nombre")

    def clean(self):
        cleaned_data = super().clean()
        persona = cleaned_data.get('contacto_persona')
        nuevo_rut = (cleaned_data.get('nuevo_rut') or '').strip().replace('.', '').upper()
        nuevo_nombre = (cleaned_data.get('nuevo_nombre') or '').strip()
        nuevo_telefono = (cleaned_data.get('nuevo_telefono') or '').strip()
        if not persona and nuevo_rut:
            persona = PersonaUsuaria.buscar_por_rut(nuevo_rut)
            if persona:
                cleaned_data['contacto_persona'] = persona
                nuevo_nombre = persona.nombre or nuevo_nombre
                nuevo_telefono = persona.telefono or nuevo_telefono
        if persona:
            cleaned_data['contacto_nombre'] = persona.nombre
            cleaned_data['contacto_telefono'] = persona.telefono
            cleaned_data['nuevo_rut'] = ''
            cleaned_data['nuevo_nombre'] = ''
            cleaned_data['nuevo_telefono'] = ''
        elif any((nuevo_rut, nuevo_nombre, nuevo_telefono)):
            if not nuevo_rut:
                self.add_error('nuevo_rut', 'Ingresa el RUT de la persona.')
            else:
                try:
                    validate_chilean_rut(nuevo_rut)
                except forms.ValidationError as error:
                    self.add_error('nuevo_rut', error)
                if PersonaUsuaria.objects.filter(rut__iexact=nuevo_rut).exists():
                    self.add_error('nuevo_rut', 'Este RUT ya está registrado. Búscalo y selecciónalo.')
            if not nuevo_nombre:
                self.add_error('nuevo_nombre', 'Ingresa el nombre de la persona.')
            if not nuevo_telefono:
                self.add_error('nuevo_telefono', 'Ingresa el teléfono de la persona.')
            cleaned_data['nuevo_rut'] = nuevo_rut
            cleaned_data['nuevo_nombre'] = nuevo_nombre
            cleaned_data['nuevo_telefono'] = nuevo_telefono
        origen_tipo = cleaned_data.get('origen_tipo')
        organizacion = cleaned_data.get('organizacion')
        if persona:
            cleaned_data['contacto_nombre'] = persona.nombre
            if not cleaned_data.get('contacto_telefono'):
                cleaned_data['contacto_telefono'] = persona.telefono
            organizaciones_persona = OrganizacionJJVV.objects.filter(
                Q(presidente_persona=persona)
                | Q(tesorero_persona=persona)
                | Q(secretario_persona=persona)
            )
        else:
            organizaciones_persona = OrganizacionJJVV.objects.none()
        if organizaciones_persona.exists():
            if origen_tipo not in {'personal', 'organizacion'}:
                self.add_error('origen_tipo', 'Indica si la actividad es personal o por una organización.')
            elif origen_tipo == 'organizacion':
                if organizacion is None:
                    self.add_error('organizacion', 'Selecciona la organización relacionada con esta actividad.')
                elif not organizaciones_persona.filter(pk=organizacion.pk).exists():
                    self.add_error('organizacion', 'La organización no está vinculada a la persona seleccionada.')
            else:
                cleaned_data['organizacion'] = None
        elif origen_tipo == 'organizacion' or organizacion:
            self.add_error('origen_tipo', 'Busca y selecciona una persona de directiva OROC para asociar una organización.')
        else:
            cleaned_data['origen_tipo'] = 'personal'
            cleaned_data['organizacion'] = None
        if not self.funcionario:
            self.add_error(None, "No existe un funcionario activo para registrar la actividad.")
        return cleaned_data

    def save(self, commit=True):
        actividad = super().save(commit=False)
        persona = self.cleaned_data.get('contacto_persona')
        if not persona and self.cleaned_data.get('nuevo_nombre'):
            persona = PersonaUsuaria.crear_con_referencia_incremental(
                rut=self.cleaned_data['nuevo_rut'],
                nombre=self.cleaned_data['nuevo_nombre'],
                telefono=self.cleaned_data['nuevo_telefono'],
            )
        actividad.contacto_persona = persona
        if persona:
            actividad.contacto_nombre = persona.nombre
            actividad.contacto_telefono = persona.telefono
        if commit:
            actividad.save()
            self.save_m2m()
        return actividad


class CompromisoForm(PersonaSolicitanteFields, forms.ModelForm):
    persona = forms.ModelChoiceField(
        label='Persona seleccionada', queryset=PersonaUsuaria.objects.none(),
        required=False, widget=forms.HiddenInput,
    )
    nuevo_rut = forms.CharField(label='RUT', max_length=12, required=False)
    nuevo_nombre = forms.CharField(label='Nombre completo', max_length=150, required=False)
    nuevo_telefono = forms.CharField(label='Teléfono', max_length=20, required=False)

    class Meta:
        model = Compromiso
        fields = (
            "fecha_comprometida",
            "delegacion",
            "persona",
            "territorio",
            "observacion",
        )
        labels = {
            "fecha_comprometida": "Fecha comprometida",
            "delegacion": "Delegación",
            "persona": "Persona solicitante",
            "territorio": "Territorio o sector",
            "observacion": "Descripción del compromiso",
        }
        widgets = {
            "fecha_comprometida": forms.DateInput(attrs={"type": "date"}),
            "observacion": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, funcionario=None, **kwargs):
        super().__init__(*args, **kwargs)
        delegaciones = Delegacion.objects.filter(estado="activa")
        if funcionario and funcionario.delegacion_id:
            delegaciones = delegaciones.filter(pk=funcionario.delegacion_id)
        else:
            delegaciones = Delegacion.objects.none()
        self.fields["delegacion"].queryset = delegaciones.order_by("nombre")

    def clean(self):
        return super().clean()

    def save(self, commit=True):
        compromiso = super().save(commit=False)
        persona = self.obtener_persona()
        compromiso.persona = persona
        compromiso.solicitante = persona.nombre or persona.referencia_anonima
        if commit:
            compromiso.save()
            self.save_m2m()
        return compromiso


class DelegadoCompromisoForm(forms.ModelForm):
    class Meta:
        model = Compromiso
        fields = (
            "fecha_comprometida",
            "responsable",
            "solicitante",
            "territorio",
            "observacion",
        )
        labels = {
            "fecha_comprometida": "Fecha comprometida",
            "responsable": "Funcionario responsable",
            "solicitante": "Solicitante (vecino/institución)",
            "territorio": "Territorio o sector",
            "observacion": "Descripción del compromiso",
        }
        widgets = {
            "fecha_comprometida": forms.DateInput(attrs={"type": "date"}),
            "observacion": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, delegacion=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.delegacion = delegacion
        if self.instance.pk:
            self.fields.pop("fecha_comprometida")
            self.fields.pop("solicitante")
        self.fields["responsable"].queryset = (
            Usuario.objects.filter(delegacion=delegacion, estado="activo")
            .order_by("apellidos", "nombres")
            if delegacion else Usuario.objects.none()
        )
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500",
            )


class DelegadoMetaForm(MetaForm):
    def __init__(self, *args, delegacion=None, **kwargs):
        self.allow_cross_cargo = True
        super().__init__(*args, **kwargs)
        self.instance._allow_cross_cargo = True
        officials = Usuario.objects.filter(delegacion=delegacion) if delegacion else Usuario.objects.none()
        self.fields['funcionarios'].queryset = officials.order_by('apellidos', 'nombres')
        self.fields['funcionarios'].required = not self.instance.pk
        self.fields['funcionarios'].help_text = 'Selecciona uno o varios funcionarios de tu delegación.'
        for field_name, field in self.fields.items():
            if field_name != 'funcionarios':
                field.widget.attrs.setdefault(
                    'class',
                    'w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm '
                    'focus:border-red-700 focus:outline-none focus:ring-2 focus:ring-red-100',
                )


class CompromisoEstadoForm(forms.Form):
    estado = forms.ChoiceField(label="Nuevo estado")
    observacion = forms.CharField(
        label="Comentario de seguimiento",
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, estados_permitidos=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["estado"].choices = estados_permitidos
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500",
            )

class SubatencionSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, 'instance', None)
        if instance:
            option['attrs']['data-tipo'] = str(instance.padre_id or '')
        return option


class AtencionSocialForm(PersonaSolicitanteFields, forms.Form):
    persona = forms.ModelChoiceField(
        label='Persona seleccionada', queryset=PersonaUsuaria.objects.none(),
        required=False, widget=forms.HiddenInput,
    )
    nuevo_rut = forms.CharField(label='RUT', max_length=12, required=False)
    nuevo_nombre = forms.CharField(label='Nombre completo', max_length=150, required=False)
    nuevo_telefono = forms.CharField(label='Teléfono', max_length=20, required=False)
    catalogo_tipo = forms.ModelChoiceField(label="Tipo de atención", queryset=CatalogoTipo.objects.none())
    catalogo_subtipo = forms.ModelChoiceField(
        label="Subatención", queryset=CatalogoTipo.objects.none(), required=False,
        widget=SubatencionSelect,
    )
    delegacion = forms.ModelChoiceField(label="Delegación", queryset=Delegacion.objects.none())
    descripcion = forms.CharField(label="Descripción", widget=forms.Textarea(attrs={"rows": 4}))
    orden_gestion = forms.TypedChoiceField(
        label="Número de gestión",
        choices=((1, "1. Primera gestión"), (2, "2. Segunda gestión"), (3, "3. Tercera gestión")),
        coerce=int,
    )
    fecha = forms.DateField(
        label="Fecha de atención",
        initial=timezone.localdate,
        disabled=True,
        input_formats=['%d/%m/%Y'],
        widget=forms.DateInput(
            format='%d/%m/%Y',
            attrs={"type": "text", "readonly": True, "placeholder": "dd/mm/yyyy"},
        ),
    )
    resultado = forms.CharField(
        label="Resultado o acuerdos",
        max_length=255,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    def __init__(self, *args, funcionario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.funcionario = funcionario
        for field in self.fields.values():
            field.widget.attrs.setdefault(
                "class",
                "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-500",
            )
        self.fields["catalogo_tipo"].queryset = CatalogoTipo.objects.filter(
            estado="activo", categoria="atencion", padre__isnull=True,
        ).order_by("nombre")
        tipo_id = self.data.get('catalogo_tipo') if self.is_bound else None
        subtipos = CatalogoTipo.objects.filter(estado='activo', categoria='subatencion')
        if tipo_id:
            subtipos = subtipos.filter(padre_id=tipo_id)
        self.fields['catalogo_subtipo'].queryset = subtipos.order_by('nombre')
        delegaciones = Delegacion.objects.filter(estado='activa')
        if funcionario:
            alcance = Q(pk=getattr(funcionario, 'delegacion_id', None)) if getattr(funcionario, 'delegacion_id', None) else Q()
            autorizadas = getattr(funcionario, 'delegaciones_autorizadas', None)
            if autorizadas:
                alcance |= Q(pk__in=autorizadas.values('pk'))
            delegaciones = delegaciones.filter(alcance) if alcance.children else delegaciones.none()
        self.fields['delegacion'].queryset = delegaciones.order_by('nombre')

    def clean(self):
        cleaned_data = super().clean()
        persona = cleaned_data.get('persona')
        if not persona:
            rut_ingresado = (cleaned_data.get('nuevo_rut') or '').strip()
            persona = PersonaUsuaria.buscar_por_rut(rut_ingresado)
            if persona:
                cleaned_data['persona'] = persona
                cleaned_data['nuevo_rut'] = ''
                cleaned_data['nuevo_nombre'] = ''
                cleaned_data['nuevo_telefono'] = ''
        orden = cleaned_data.get("orden_gestion")
        if persona and orden and AtencionSocial.objects.filter(persona=persona, orden_gestion=orden).exists():
            self.add_error("orden_gestion", "Esta persona ya tiene registrada esa gestión.")
        cleaned_data['fecha'] = timezone.localdate()
        tipo = cleaned_data.get('catalogo_tipo')
        subtipo = cleaned_data.get('catalogo_subtipo')
        if subtipo and tipo and subtipo.padre_id != tipo.pk:
            self.add_error('catalogo_subtipo', 'La subatención debe corresponder al tipo seleccionado.')
        return cleaned_data

    def save(self):
        persona = self.obtener_persona()
        return AtencionSocial.objects.create(
            persona=persona,
            solicitante=persona.nombre or persona.referencia_anonima,
            descripcion=self.cleaned_data['descripcion'],
            delegacion=self.cleaned_data['delegacion'],
            catalogo_tipo=self.cleaned_data["catalogo_tipo"],
            catalogo_subtipo=self.cleaned_data['catalogo_subtipo'],
            funcionario=self.funcionario,
            orden_gestion=self.cleaned_data["orden_gestion"],
            fecha=self.cleaned_data["fecha"],
            resultado=self.cleaned_data["resultado"],
        )
