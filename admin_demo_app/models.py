from django.db import models, transaction
from django.utils import timezone

# =============================================================================
# 1. SEGURIDAD Y ORGANIZACIÓN
# =============================================================================

class Rol(models.Model):
    nombre = models.CharField(max_length=60, unique=True, verbose_name="Nombre del Rol")
    descripcion = models.CharField(max_length=255, blank=True, null=True)
    permisos = models.JSONField(default=list, blank=True)
    alcance_autorizado = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "Rol"
        verbose_name_plural = "Roles"

    def __str__(self):
        return self.nombre


class Cargo(models.Model):
    ESTADO_CHOICES = [('activo', 'Activo'), ('inactivo', 'Inactivo')]
    
    nombre = models.CharField(max_length=100, unique=True)
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='activo')
    vigencia_desde = models.DateField(blank=True, null=True)
    vigencia_hasta = models.DateField(blank=True, null=True)

    class Meta:
        verbose_name = "Cargo"
        verbose_name_plural = "Cargos"

    def __str__(self):
        return self.nombre


class Delegacion(models.Model):
    ESTADO_CHOICES = [('activa', 'Activa'), ('inactiva', 'Inactiva')]
    
    nombre = models.CharField(max_length=120, unique=True)
    codigo = models.CharField(max_length=30, unique=True, null=True, blank=True)
    direccion = models.CharField(max_length=255, blank=True)
    comuna = models.CharField(max_length=100, blank=True, default='La Serena')
    ambito = models.CharField(max_length=120, blank=True, null=True)
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='activa')
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    # Relación diferida con Usuario usando cadena de texto para evitar errores circulares
    responsable = models.ForeignKey('Usuario', on_delete=models.SET_NULL, null=True, blank=True, related_name='delegaciones_a_cargo')

    class Meta:
        verbose_name = "Delegación"
        verbose_name_plural = "Delegaciones"

    def __str__(self):
        return self.nombre


class Usuario(models.Model):
    ESTADO_CHOICES = [('activo', 'Activo'), ('inactivo', 'Inactivo')]
    
    identificador_inst = models.CharField(max_length=20, unique=True, verbose_name="Identificador (RUT/ID)")
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    email = models.EmailField(max_length=150, unique=True)
    password_hash = models.CharField(max_length=255) # En un entorno real se usa la auth nativa de Django
    debe_cambiar_password = models.BooleanField(default=False)
    cargo = models.ForeignKey(Cargo, on_delete=models.SET_NULL, null=True, blank=True)
    delegacion = models.ForeignKey(Delegacion, on_delete=models.PROTECT, null=True, blank=True)
    delegaciones_autorizadas = models.ManyToManyField(
        Delegacion, related_name='usuarios_autorizados', blank=True,
    )
    roles = models.ManyToManyField(Rol, related_name='usuarios') # Reemplaza la tabla intermedia usuario_rol
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='activo')
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Usuario Funcionario"
        verbose_name_plural = "Usuarios Funcionarios"

    def __str__(self):
        return f"{self.nombres} {self.apellidos} ({self.identificador_inst})"

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return self.estado == 'activo'


class RevokedRefreshToken(models.Model):
    jti = models.CharField(max_length=255, unique=True)
    usuario = models.ForeignKey(
        Usuario, on_delete=models.CASCADE, related_name='refresh_tokens_revocados',
    )
    expira = models.DateTimeField(db_index=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Refresh token revocado'
        verbose_name_plural = 'Refresh tokens revocados'


class CodigoRecuperacion(models.Model):
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='codigos_recuperacion')
    codigo_hash = models.CharField(max_length=128)
    creado = models.DateTimeField(auto_now_add=True)
    expira = models.DateTimeField()
    intentos = models.PositiveSmallIntegerField(default=0)
    reenvios = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = 'Código de recuperación'
        verbose_name_plural = 'Códigos de recuperación'


# =============================================================================
# 2. CATÁLOGOS Y CONFIGURACIÓN
# =============================================================================

class Periodo(models.Model):
    ESTADO_CHOICES = [('abierto', 'Abierto'), ('cerrado', 'Cerrado')]
    
    fecha_inicio = models.DateField()
    fecha_termino = models.DateField()
    dias_computables = models.PositiveSmallIntegerField()
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='cerrado')
    version_parametros = models.PositiveIntegerField(default=1)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Período de Medición"
        verbose_name_plural = "Períodos de Medición"

    def __str__(self):
        return f"Período {self.fecha_inicio} al {self.fecha_termino}"

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.estado = 'cerrado'
        super().save(*args, **kwargs)


class ItemMedicion(models.Model):
    TIPO_CHOICES = [('cuantitativo', 'Cuantitativo'), ('porcentual', 'Porcentual')]
    ESTADO_CHOICES = [('activo', 'Activo'), ('inactivo', 'Inactivo')]

    cargo = models.ForeignKey(Cargo, on_delete=models.RESTRICT)
    codigo = models.CharField(max_length=30, unique=True, null=True, blank=True)
    nombre = models.CharField(max_length=120)
    descripcion = models.TextField(blank=True)
    tipo = models.CharField(max_length=15, choices=TIPO_CHOICES, default='cuantitativo')
    unidad = models.CharField(max_length=30, blank=True, null=True)
    formula_desc = models.CharField(max_length=255, blank=True, null=True)
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='activo')

    class Meta:
        verbose_name = "Ítem de Medición"
        verbose_name_plural = "Ítems de Medición"

    def __str__(self):
        return f"{self.nombre} ({self.cargo.nombre})"


# =============================================================================
# 3. REGISTRO DE ACTIVIDADES Y EVIDENCIAS
# =============================================================================

class Actividad(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'), 
        ('validada', 'Validada'), 
        ('rechazada', 'Rechazada'), 
        ('en_correccion', 'En Corrección')
    ]
    
    codigo_evidencia = models.CharField(max_length=12, unique=True)
    funcionario = models.ForeignKey(Usuario, on_delete=models.RESTRICT)
    periodo = models.ForeignKey(Periodo, on_delete=models.RESTRICT)
    fecha_actividad = models.DateField()
    descripcion = models.CharField(max_length=500)
    accion = models.CharField(max_length=255)
    contacto_nombre = models.CharField(max_length=150, blank=True, null=True)
    contacto_telefono = models.CharField(max_length=20, blank=True, null=True)
    contacto_persona = models.ForeignKey(
        'PersonaUsuaria', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actividades',
    )
    ORIGEN_CHOICES = [('personal', 'Personal'), ('organizacion', 'Por organización')]
    origen_tipo = models.CharField(max_length=15, choices=ORIGEN_CHOICES, default='personal')
    organizacion = models.ForeignKey(
        'OrganizacionJJVV', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actividades',
    )
    item = models.ForeignKey(ItemMedicion, on_delete=models.RESTRICT)
    catalogo_tipo = models.ForeignKey(
        'CatalogoTipo', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='actividades',
    )
    ingreso_agenda = models.BooleanField(default=False)
    estado = models.CharField(max_length=15, choices=ESTADO_CHOICES, default='pendiente')
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Actividad Registrada"
        verbose_name_plural = "Actividades Registradas"

    def __str__(self):
        return f"ACT {self.codigo_evidencia} - {self.funcionario.apellidos}"

class Evidencia(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'), 
        ('aprobada', 'Aprobada'), 
        ('rechazada', 'Rechazada'), 
        ('en_correccion', 'En Corrección')
    ]

    actividad = models.ForeignKey(Actividad, on_delete=models.CASCADE, related_name='evidencias')
    archivo = models.FileField(upload_to='evidencias/%Y/%m/') # Django maneja la ruta y el archivo físico
    formato = models.CharField(max_length=10)
    tamanio_bytes = models.PositiveIntegerField()
    autor = models.ForeignKey(Usuario, on_delete=models.RESTRICT)
    fecha_carga = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=15, choices=ESTADO_CHOICES, default='pendiente')

    class Meta:
        verbose_name = "Evidencia Adjunta"
        verbose_name_plural = "Evidencias Adjuntas"

    def __str__(self):
        return f"Evidencia de {self.actividad.codigo_evidencia}"


class CatalogoTipo(models.Model):
    CATEGORIA_CHOICES = [
        ('actividad', 'Actividad'),
        ('servicio', 'Servicio'),
        ('atencion', 'Atención'),
        ('subatencion', 'Subatención'),
    ]
    ESTADO_CHOICES = [('activo', 'Activo'), ('inactivo', 'Inactivo')]

    categoria = models.CharField(max_length=15, choices=CATEGORIA_CHOICES)
    nombre = models.CharField(max_length=120)
    codigo = models.CharField(max_length=30, unique=True)
    descripcion = models.TextField(blank=True)
    area = models.CharField(max_length=80, blank=True, null=True)
    padre = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='hijos',
    )
    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default='activo')

    class Meta:
        verbose_name = 'Tipo de Catálogo'
        verbose_name_plural = 'Tipos de Catálogo'

    def __str__(self):
        return f'{self.codigo} - {self.nombre}'


class Meta(models.Model):
    item = models.ForeignKey(ItemMedicion, on_delete=models.RESTRICT)
    cargo = models.ForeignKey(Cargo, on_delete=models.RESTRICT, null=True, blank=True)
    funcionario = models.ForeignKey(
        Usuario, on_delete=models.RESTRICT, null=True, blank=True,
        related_name='metas_asignadas',
    )
    periodo = models.ForeignKey(Periodo, on_delete=models.RESTRICT)
    valor_objetivo = models.DecimalField(max_digits=12, decimal_places=2)
    ponderador_pct = models.DecimalField(max_digits=5, decimal_places=2)
    umbral_minimo_pct = models.DecimalField(max_digits=5, decimal_places=2, default=80.00)
    maximo_computable_pct = models.DecimalField(max_digits=5, decimal_places=2, default=150.00)
    autor = models.ForeignKey(
        Usuario, on_delete=models.RESTRICT, related_name='metas_creadas',
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)
    vigente = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Meta'
        verbose_name_plural = 'Metas'
        constraints = [
            models.CheckConstraint(
                check=models.Q(valor_objetivo__gt=0),
                name='meta_valor_objetivo_positivo',
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.item_id:
            self.cargo = self.item.cargo
        if (
            self.funcionario_id
            and self.funcionario.cargo_id != self.item.cargo_id
            and not getattr(self, '_allow_cross_cargo', False)
        ):
            raise ValidationError({'funcionario': 'El funcionario debe pertenecer al cargo del ítem seleccionado.'})

    def __str__(self):
        return f'Meta de {self.item}'


class Validacion(models.Model):
    DECISION_CHOICES = [
        ('aprobada', 'Aprobada'),
        ('rechazada', 'Rechazada'),
        ('correccion', 'En corrección'),
    ]

    evidencia = models.ForeignKey(Evidencia, on_delete=models.CASCADE, related_name='validaciones')
    verificador = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='validaciones_realizadas')
    decision = models.CharField(max_length=10, choices=DECISION_CHOICES)
    observacion = models.CharField(max_length=500, blank=True, null=True)
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Validación'
        verbose_name_plural = 'Validaciones'

    def __str__(self):
        return f'{self.evidencia} - {self.get_decision_display()}'


class PersonaUsuaria(models.Model):
    referencia_anonima = models.CharField(max_length=40, unique=True)
    rut = models.CharField(max_length=12, unique=True, null=True, blank=True)
    nombre = models.CharField(max_length=150, blank=True)
    telefono = models.CharField(max_length=20, blank=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def normalizar_rut(rut):
        return ''.join(caracter for caracter in (rut or '').strip().upper() if caracter.isalnum())

    @classmethod
    def buscar_por_rut(cls, rut, *, bloquear=False):
        rut_normalizado = cls.normalizar_rut(rut)
        if not rut_normalizado:
            return None
        personas = cls.objects.exclude(rut__isnull=True).exclude(rut='')
        if bloquear:
            personas = personas.select_for_update()
        return next(
            (persona for persona in personas if cls.normalizar_rut(persona.rut) == rut_normalizado),
            None,
        )

    @classmethod
    def crear_con_referencia_incremental(cls, *, rut=None, nombre='', telefono=''):
        with transaction.atomic():
            rut = (rut or '').strip().replace('.', '').replace(' ', '').upper() or None
            persona_existente = cls.buscar_por_rut(rut, bloquear=True)
            if persona_existente:
                campos_actualizados = []
                if not persona_existente.nombre and nombre:
                    persona_existente.nombre = nombre.strip()
                    campos_actualizados.append('nombre')
                if not persona_existente.telefono and telefono:
                    persona_existente.telefono = telefono.strip()
                    campos_actualizados.append('telefono')
                if campos_actualizados:
                    persona_existente.save(update_fields=campos_actualizados)
                return persona_existente
            mayor_correlativo = 0
            referencias = cls.objects.select_for_update().values_list('referencia_anonima', flat=True)
            for referencia in referencias:
                if referencia.startswith('CASO-') and referencia[5:].isdigit():
                    mayor_correlativo = max(mayor_correlativo, int(referencia[5:]))
            return cls.objects.create(
                referencia_anonima=f'CASO-{mayor_correlativo + 1:03d}',
                rut=rut,
                nombre=nombre,
                telefono=telefono,
            )

    class Meta:
        verbose_name = 'Persona Usuaria'
        verbose_name_plural = 'Personas Usuarias'

    def __str__(self):
        return self.referencia_anonima


class AtencionSocial(models.Model):
    persona = models.ForeignKey(PersonaUsuaria, on_delete=models.RESTRICT, related_name='atenciones')
    solicitante = models.CharField(max_length=150, blank=True)
    descripcion = models.TextField(blank=True)
    delegacion = models.ForeignKey(
        Delegacion, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='atenciones_sociales',
    )
    actividad = models.ForeignKey(Actividad, on_delete=models.SET_NULL, null=True, blank=True)
    periodo = models.ForeignKey(Periodo, on_delete=models.RESTRICT, null=True, blank=True, related_name='atenciones_sociales')
    catalogo_tipo = models.ForeignKey(CatalogoTipo, on_delete=models.RESTRICT)
    catalogo_subtipo = models.ForeignKey(
        CatalogoTipo, on_delete=models.RESTRICT, null=True, blank=True,
        related_name='atenciones_subtipo',
    )
    funcionario = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='atenciones_sociales')
    orden_gestion = models.PositiveSmallIntegerField()
    fecha = models.DateField()
    resultado = models.CharField(max_length=255, blank=True, null=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Atención Social'
        verbose_name_plural = 'Atenciones Sociales'
        constraints = [
            models.UniqueConstraint(fields=('persona', 'orden_gestion'), name='atencion_persona_orden_unico'),
            models.CheckConstraint(check=models.Q(orden_gestion__gte=1, orden_gestion__lte=3), name='atencion_orden_valido'),
        ]

    def __str__(self):
        return f'{self.persona} - Gestión {self.orden_gestion}'


class Compromiso(models.Model):
    ESTADO_CHOICES = [
        ('ingresado', 'Ingresado'), ('pendiente', 'Pendiente'),
        ('en_proceso', 'En proceso'), ('revision', 'En revisión'),
        ('realizado', 'Realizado'),
    ]

    actividad_origen = models.ForeignKey(Actividad, on_delete=models.SET_NULL, null=True, blank=True)
    periodo = models.ForeignKey(Periodo, on_delete=models.RESTRICT, null=True, blank=True, related_name='compromisos')
    delegacion = models.ForeignKey(Delegacion, on_delete=models.RESTRICT, related_name='compromisos')
    persona = models.ForeignKey(
        PersonaUsuaria, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='compromisos',
    )
    solicitante = models.CharField(max_length=150)
    territorio = models.CharField(max_length=120, blank=True, null=True)
    responsable = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='compromisos_responsable')
    area_apoyo = models.CharField(max_length=120, blank=True, null=True)
    fecha_comprometida = models.DateField()
    estado = models.CharField(max_length=12, choices=ESTADO_CHOICES, default='ingresado')
    observacion = models.CharField(max_length=500, blank=True, null=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Compromiso'
        verbose_name_plural = 'Compromisos'

    def __str__(self):
        return f'{self.solicitante} - {self.fecha_comprometida}'

    @property
    def solicitante_display(self):
        if self.persona_id:
            return self.persona.nombre.strip() or self.persona.referencia_anonima or self.solicitante
        return self.solicitante


class CartaDelegacion(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('enviada', 'Enviada'),
        ('respondida', 'Respondida'),
        ('anulada', 'Anulada'),
    ]

    id = models.BigAutoField(primary_key=True, db_column='id_carta')
    delegacion = models.ForeignKey(
        Delegacion, on_delete=models.RESTRICT, related_name='cartas', db_column='id_delegacion',
    )
    registrada_por = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='cartas_registradas', db_column='id_usuario',
    )
    folio = models.CharField(max_length=50)
    fecha_emision = models.DateField(default=timezone.localdate)
    destinatario = models.CharField(max_length=150)
    institucion = models.CharField(max_length=150, blank=True)
    asunto = models.CharField(max_length=255)
    contenido = models.TextField(blank=True)
    estado = models.CharField(max_length=12, choices=ESTADO_CHOICES, default='pendiente')
    fecha_envio = models.DateField(null=True, blank=True)
    observaciones = models.TextField(blank=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'carta_delegacion'
        verbose_name = 'Carta de delegación'
        verbose_name_plural = 'Cartas de delegación'
        ordering = ('-fecha_emision', '-id')
        constraints = [
            models.UniqueConstraint(fields=('delegacion', 'folio'), name='carta_delegacion_folio_unico'),
        ]

    def __str__(self):
        return f'{self.folio} - {self.destinatario}'


class CompromisoEstadoHistorial(models.Model):
    ESTADO_CHOICES = Compromiso.ESTADO_CHOICES

    compromiso = models.ForeignKey(Compromiso, on_delete=models.CASCADE, related_name='historial_estados')
    estado_anterior = models.CharField(max_length=12, choices=ESTADO_CHOICES, null=True, blank=True)
    estado_nuevo = models.CharField(max_length=12, choices=ESTADO_CHOICES)
    autor = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='cambios_compromisos')
    fecha = models.DateTimeField(auto_now_add=True)
    observacion = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name = 'Historial de Estado de Compromiso'
        verbose_name_plural = 'Historial de Estados de Compromisos'


class Indicador(models.Model):
    SEMAFORO_CHOICES = [('verde', 'Verde'), ('ambar', 'Ámbar'), ('rojo', 'Rojo')]

    funcionario = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='indicadores')
    meta = models.ForeignKey(Meta, on_delete=models.RESTRICT, related_name='indicadores')
    avance_actual = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cumplimiento_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    meta_esperada_dia_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    cumplimiento_ponderado = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    semaforo = models.CharField(max_length=5, choices=SEMAFORO_CHOICES, default='rojo')
    fecha_calculo = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Indicador'
        verbose_name_plural = 'Indicadores'
        constraints = [models.UniqueConstraint(fields=('funcionario', 'meta'), name='indicador_funcionario_meta_unico')]


class AjusteIncentivo(models.Model):
    TIPO_CHOICES = [('incentivo', 'Incentivo'), ('penalizacion', 'Penalización')]

    funcionario = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='ajustes_recibidos')
    periodo = models.ForeignKey(Periodo, on_delete=models.RESTRICT)
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES)
    motivo = models.CharField(max_length=255)
    valor_pct = models.DecimalField(max_digits=6, decimal_places=2)
    responsable = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='ajustes_autorizados')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ajuste de Incentivo'
        verbose_name_plural = 'Ajustes de Incentivos'


class AlertaRegla(models.Model):
    TIPO_CHOICES = [
        ('vencimiento_compromiso', 'Vencimiento de compromiso'),
        ('evidencia_pendiente', 'Evidencia pendiente'),
        ('avance_bajo_umbral', 'Avance bajo umbral'),
    ]

    tipo = models.CharField(max_length=25, choices=TIPO_CHOICES)
    umbral = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    rol_destino = models.ForeignKey(Rol, on_delete=models.SET_NULL, null=True, blank=True)
    activo = models.BooleanField(default=True)
    autor = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='reglas_alerta_creadas')
    fecha_actualiza = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Regla de Alerta'
        verbose_name_plural = 'Reglas de Alertas'


class Alerta(models.Model):
    ESTADO_CHOICES = [('pendiente', 'Pendiente'), ('revisada', 'Revisada')]

    regla = models.ForeignKey(AlertaRegla, on_delete=models.RESTRICT, related_name='alertas')
    entidad_ref = models.CharField(max_length=60)
    id_entidad_ref = models.PositiveIntegerField()
    motivo = models.CharField(max_length=255)
    responsable = models.ForeignKey(Usuario, on_delete=models.RESTRICT, related_name='alertas_recibidas')
    fecha_generada = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=9, choices=ESTADO_CHOICES, default='pendiente')
    fecha_revision = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Alerta'
        verbose_name_plural = 'Alertas'


class Notificacion(models.Model):
    TIPO_CHOICES = [
        ('sistema', 'Sistema'),
        ('evidencia', 'Evidencia'),
        ('actividad', 'Actividad'),
        ('compromiso', 'Compromiso'),
        ('administracion', 'Administración'),
    ]

    destinatario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='notificaciones')
    actor = models.ForeignKey(
        Usuario, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='notificaciones_generadas',
    )
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='sistema')
    mensaje = models.CharField(max_length=500)
    url = models.CharField(max_length=255, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    leida = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Notificación'
        verbose_name_plural = 'Notificaciones'
        ordering = ('-creada',)
        indexes = [models.Index(fields=('destinatario', 'leida', 'creada'))]


class Felicitacion(models.Model):
    funcionario = models.ForeignKey(
        Usuario, on_delete=models.CASCADE, related_name='felicitaciones_recibidas',
    )
    delegado = models.ForeignKey(
        Usuario, on_delete=models.RESTRICT, related_name='felicitaciones_enviadas',
    )
    periodo = models.ForeignKey(Periodo, on_delete=models.CASCADE, related_name='felicitaciones')
    mensaje = models.CharField(max_length=500)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Felicitación'
        verbose_name_plural = 'Felicitaciones'
        ordering = ('creada', 'pk')


class Auditoria(models.Model):
    ACCION_CHOICES = [
        ('crear', 'Crear'), ('modificar', 'Modificar'), ('eliminar', 'Eliminar'),
        ('validar', 'Validar'), ('cambiar_estado', 'Cambiar estado'),
        ('acceso_denegado', 'Acceso denegado'),
    ]

    usuario = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True, related_name='auditorias')
    fecha = models.DateTimeField(auto_now_add=True)
    accion = models.CharField(max_length=16, choices=ACCION_CHOICES)
    entidad = models.CharField(max_length=60)
    id_entidad = models.PositiveIntegerField(null=True, blank=True)
    valor_anterior = models.JSONField(null=True, blank=True)
    valor_nuevo = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = 'Auditoría'
        verbose_name_plural = 'Auditorías'
        indexes = [models.Index(fields=('entidad', 'id_entidad'))]


class OrganizacionJJVV(models.Model):
    organizaciones = models.CharField(max_length=255, verbose_name='Nombre de la organización')
    domicilio_legal = models.CharField(max_length=255, null=True, blank=True)
    delegacion = models.ForeignKey(
        Delegacion,
        db_column='id_delegacion',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='organizaciones_comunitarias',
    )
    territorio_deleg = models.CharField(max_length=100, null=True, blank=True)
    socios_activos = models.PositiveIntegerField(null=True, blank=True)
    fecha_constitucion = models.DateField(null=True, blank=True)
    n_reg_pj = models.CharField(max_length=50, null=True, blank=True)
    fecha_inscripcion_reg = models.DateField(null=True, blank=True)
    reg_dir_n = models.CharField(max_length=50, null=True, blank=True)
    presidente_n = models.CharField(max_length=100, null=True, blank=True)
    tesorero_n = models.CharField(max_length=100, null=True, blank=True)
    secretario_n = models.CharField(max_length=100, null=True, blank=True)
    presidente_persona = models.ForeignKey(
        'PersonaUsuaria', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_presididas_como_persona',
    )
    tesorero_persona = models.ForeignKey(
        'PersonaUsuaria', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_tesoreria_como_persona',
    )
    secretario_persona = models.ForeignKey(
        'PersonaUsuaria', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_secretaria_como_persona',
    )
    presidente_usuario = models.ForeignKey(
        'Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_presididas',
    )
    tesorero_usuario = models.ForeignKey(
        'Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_tesoreria',
    )
    secretario_usuario = models.ForeignKey(
        'Usuario', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='organizaciones_secretaria',
    )

    class Meta:
        db_table = 'organizaciones_jjvv'
        verbose_name = 'Organización comunitaria'
        verbose_name_plural = 'Organizaciones comunitarias'
        ordering = ('organizaciones',)

    def __str__(self):
        return self.organizaciones


class CompromisoEvidencia(models.Model):
    ESTADO_CHOICES = [
        ('pendiente', 'Pendiente'),
        ('aprobada', 'Aprobada'),
        ('rechazada', 'Rechazada'),
        ('en_correccion', 'En Corrección'),
    ]

    compromiso = models.ForeignKey(
        Compromiso, on_delete=models.CASCADE, related_name='evidencias',
    )
    archivo = models.FileField(upload_to='evidencias/compromisos/%Y/%m/')
    formato = models.CharField(max_length=10)
    tamanio_bytes = models.PositiveIntegerField()
    comentario = models.CharField(max_length=500, blank=True, default='')
    ubicacion = models.CharField(max_length=150, blank=True, default='')
    autor = models.ForeignKey(
        Usuario, on_delete=models.RESTRICT, related_name='evidencias_compromisos',
    )
    fecha_carga = models.DateTimeField(auto_now_add=True)
    estado = models.CharField(max_length=15, choices=ESTADO_CHOICES, default='pendiente')

    class Meta:
        verbose_name = 'Evidencia de Compromiso'
        verbose_name_plural = 'Evidencias de Compromisos'
        ordering = ('-fecha_carga',)

    def __str__(self):
        return f'Evidencia #{self.pk} - Compromiso {self.compromiso_id}'
