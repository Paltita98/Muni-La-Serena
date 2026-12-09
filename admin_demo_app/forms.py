import calendar
from datetime import date, timedelta

from django import forms

from .validators import validate_chilean_rut
from .models import Cargo, CatalogoTipo, Delegacion, ItemMedicion, Meta, Periodo, PersonaUsuaria, Rol, Usuario


class PersonaUsuariaForm(forms.ModelForm):
    class Meta:
        model = PersonaUsuaria
        fields = ('nombre', 'rut', 'telefono')
        labels = {
            'nombre': 'Nombre completo',
            'rut': 'RUT',
            'telefono': 'Teléfono',
        }
        widgets = {
            'nombre': forms.TextInput(attrs={'autocomplete': 'name'}),
            'rut': forms.TextInput(attrs={'autocomplete': 'off'}),
            'telefono': forms.TextInput(attrs={'autocomplete': 'tel'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'w-full rounded border border-gray-300 bg-white px-3 py-2 text-sm '
                'focus:border-red-700 focus:outline-none focus:ring-2 focus:ring-red-100'
            )

    def clean_rut(self):
        rut = (self.cleaned_data.get('rut') or '').strip().replace('.', '').upper()
        rut_normalizado = PersonaUsuaria.normalizar_rut(rut)
        duplicados = PersonaUsuaria.objects.exclude(pk=self.instance.pk).exclude(rut__isnull=True).exclude(rut='')
        if rut_normalizado and any(
            PersonaUsuaria.normalizar_rut(persona.rut) == rut_normalizado
            for persona in duplicados
        ):
            raise forms.ValidationError('Ya existe una persona registrada con este RUT.')
        return rut or None


class MetaItemSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        item = getattr(value, 'instance', None)
        if item:
            option['attrs']['data-unidad'] = item.unidad or ''
            option['attrs']['data-cargo'] = item.cargo.nombre
            option['attrs']['data-cargo-id'] = str(item.cargo_id)
        return option


class MetaOfficialsSelect(forms.SelectMultiple):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        official = getattr(value, 'instance', None)
        if official:
            option['attrs']['data-cargo'] = str(official.cargo_id or '')
        return option


class HiddenMetaOfficialsSelect(MetaOfficialsSelect):
    input_type = 'hidden'

    def render(self, name, value, attrs=None, renderer=None):
        attrs = {**(attrs or {}), 'hidden': True, 'aria-hidden': 'true', 'tabindex': '-1'}
        return super().render(name, value, attrs, renderer)


class CatalogoTipoForm(forms.ModelForm):
    class Meta:
        model = CatalogoTipo
        fields = ('codigo', 'nombre', 'descripcion', 'categoria', 'padre', 'area', 'estado')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['categoria'].choices = (
            ('atencion', 'Tipo de Atención'),
            ('subatencion', 'Sub Atención'),
        )
        self.fields['padre'].queryset = CatalogoTipo.objects.filter(
            categoria='atencion', estado='activo',
        ).order_by('nombre')

    def clean(self):
        cleaned_data = super().clean()
        categoria = cleaned_data.get('categoria')
        padre = cleaned_data.get('padre')
        if categoria == 'subatencion' and not padre:
            self.add_error('padre', 'Selecciona el Tipo de Atención asociado.')
        if categoria == 'atencion' and padre:
            self.add_error('padre', 'Un Tipo de Atención no puede depender de otro tipo.')
        return cleaned_data


class DelegacionForm(forms.ModelForm):
    class Meta:
        model = Delegacion
        fields = ('codigo', 'nombre', 'direccion', 'comuna', 'ambito', 'responsable', 'estado')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('codigo', 'direccion', 'comuna'):
            self.fields[name].required = True
        if not self.instance.pk:
            self.fields['comuna'].initial = 'La Serena'


class RolForm(forms.ModelForm):
    permisos = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}), help_text='Un permiso por línea.')

    class Meta:
        model = Rol
        fields = ('nombre', 'descripcion', 'permisos', 'alcance_autorizado')

    def clean_permisos(self):
        return [line.strip() for line in self.cleaned_data['permisos'].splitlines() if line.strip()]


class ItemMedicionForm(forms.ModelForm):
    class Meta:
        model = ItemMedicion
        fields = ('codigo', 'nombre', 'descripcion', 'cargo', 'tipo', 'unidad', 'formula_desc', 'estado')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['codigo'].required = True
        self.fields['descripcion'].required = True


class PeriodoForm(forms.ModelForm):
    class Meta:
        model = Periodo
        fields = ('fecha_inicio', 'fecha_termino', 'dias_computables')
        widgets = {
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}),
            'fecha_termino': forms.DateInput(attrs={'type': 'date', 'readonly': True}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha_termino'].disabled = True
        self.fields['fecha_termino'].required = False
        self.fields['fecha_termino'].label = 'Fin del trimestre (calculado)'
        self.fields['fecha_termino'].help_text = 'Se calcula automáticamente y no se puede modificar.'
        self.fields['dias_computables'].disabled = True
        self.fields['dias_computables'].required = False
        self.fields['dias_computables'].label = 'Días del trimestre (calculado)'

    def clean(self):
        cleaned_data = super().clean()
        fecha_inicio = cleaned_data.get('fecha_inicio')
        if fecha_inicio:
            month_index = fecha_inicio.month - 1 + 3
            year = fecha_inicio.year + month_index // 12
            month = month_index % 12 + 1
            fecha_termino = date(year, month, min(fecha_inicio.day, calendar.monthrange(year, month)[1])) - timedelta(days=1)
            cleaned_data['fecha_termino'] = fecha_termino
            cleaned_data['dias_computables'] = (fecha_termino - fecha_inicio).days + 1
            self.instance.fecha_termino = fecha_termino
            self.instance.dias_computables = cleaned_data['dias_computables']
        return cleaned_data


class MetaForm(forms.ModelForm):
    cargo_mostrado = forms.CharField(
        label='Cargo del ítem',
        required=False,
        disabled=True,
        widget=forms.TextInput(attrs={'class': 'w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-gray-100'}),
    )
    unidad_mostrada = forms.CharField(
        label='Unidad del ítem',
        required=False,
        disabled=True,
        widget=forms.TextInput(attrs={'class': 'w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-gray-100'}),
    )
    funcionarios = forms.ModelMultipleChoiceField(
        label='Funcionarios asignados',
        queryset=Usuario.objects.none(),
        required=False,
        help_text='Arrastra funcionarios desde la lista disponible hacia Usuarios asignados para meta.',
        widget=HiddenMetaOfficialsSelect,
    )

    class Meta:
        model = Meta
        fields = (
            'item', 'cargo_mostrado', 'unidad_mostrada', 'funcionarios', 'valor_objetivo',
            'ponderador_pct', 'umbral_minimo_pct', 'maximo_computable_pct', 'vigente',
        )
        widgets = {'item': MetaItemSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['item'].queryset = ItemMedicion.objects.filter(estado='activo').select_related('cargo').order_by('nombre')
        self.fields['item'].help_text = 'El cargo y la unidad se heredan del ítem seleccionado.'
        self.fields['funcionarios'].help_text = (
            'Selecciona un funcionario para esta meta existente.'
            if self.instance.pk
            else 'Selecciona uno o varios funcionarios del cargo del ítem. Si no seleccionas a nadie, la meta se asigna al cargo completo.'
        )
        item_id = self.data.get('item') if self.is_bound else self.instance.item_id
        item = ItemMedicion.objects.filter(pk=item_id, estado='activo').first() if item_id else None
        officials = Usuario.objects.filter(estado='activo')
        if item:
            officials = officials.filter(cargo_id=item.cargo_id)
        self.fields['funcionarios'].queryset = officials.order_by('apellidos', 'nombres')
        if self.instance.pk and self.instance.funcionario_id:
            self.fields['funcionarios'].initial = [str(self.instance.funcionario_id)]
        self.fields['cargo_mostrado'].initial = self.instance.item.cargo.nombre if self.instance.pk else ''
        self.fields['unidad_mostrada'].initial = self.instance.item.unidad if self.instance.pk else ''

    def clean(self):
        cleaned_data = super().clean()
        item = cleaned_data.get('item')
        funcionarios = cleaned_data.get('funcionarios', [])
        periodo_id = self.instance.periodo_id
        if self.instance.pk and len(funcionarios) > 1:
            self.add_error('funcionarios', 'Para editar una meta existente, selecciona un solo funcionario.')
        if item and any(funcionario.cargo_id != item.cargo_id for funcionario in funcionarios) and not getattr(self, 'allow_cross_cargo', False):
            self.add_error('funcionarios', 'Todos los funcionarios deben pertenecer al cargo del ítem seleccionado.')
        if item and periodo_id:
            for funcionario in funcionarios:
                duplicada = Meta.objects.filter(
                    item=item,
                    periodo_id=periodo_id,
                    funcionario=funcionario,
                    vigente=True,
                )
                if self.instance.pk:
                    duplicada = duplicada.exclude(pk=self.instance.pk)
                if duplicada.exists():
                    self.add_error(
                        'funcionarios',
                        f'{funcionario} ya tiene una meta vigente para este ítem y período.',
                    )
        if item:
            self.instance.cargo = item.cargo
        return cleaned_data


class UsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = (
            "identificador_inst",
            "nombres",
            "apellidos",
            "email",
            "cargo",
            "delegacion",
            "roles",
            "estado",
        )
        labels = {
            "identificador_inst": "RUT / Identificador",
            "nombres": "Nombres",
            "apellidos": "Apellidos",
            "email": "Correo institucional",
            "cargo": "Cargo",
            "delegacion": "Delegación",
            "roles": "Roles",
            "estado": "Estado",
        }
        widgets = {
            "identificador_inst": forms.TextInput(attrs={
                "class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm",
                "pattern": "[0-9]{7,8}-[0-9kK]",
                "placeholder": "19864005-0",
                "title": "Ingresa el RUT sin puntos y con guion, por ejemplo 19864005-0.",
            }),
            "nombres": forms.TextInput(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "apellidos": forms.TextInput(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "email": forms.EmailInput(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "cargo": forms.Select(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "delegacion": forms.Select(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "estado": forms.Select(attrs={"class": "w-full border border-gray-300 rounded-lg px-3 py-2 text-sm"}),
            "roles": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cargo"].queryset = Cargo.objects.filter(estado="activo").order_by("nombre")
        self.fields["delegacion"].queryset = Delegacion.objects.filter(estado="activa").order_by("nombre")
        self.fields["roles"].queryset = Rol.objects.order_by("nombre")
        self.fields["cargo"].required = True
        self.fields["delegacion"].required = True
        self.fields["roles"].required = True

    def clean_identificador_inst(self):
        identificador = self.cleaned_data["identificador_inst"].strip().replace('.', '').upper()
        validate_chilean_rut(identificador)
        return identificador

