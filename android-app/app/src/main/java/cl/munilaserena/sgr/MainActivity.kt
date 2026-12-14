package cl.munilaserena.sgr

import android.os.Bundle
import android.app.DatePickerDialog
import android.content.Intent
import android.net.Uri
import java.io.File
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Assignment
import androidx.compose.material.icons.automirrored.filled.EventNote
import androidx.compose.material.icons.automirrored.filled.FactCheck
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import coil.compose.AsyncImage
import coil.request.ImageRequest
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody

private val Forest = Color(0xFF176B5B)
private val MunicipalRed = Color(0xFFD61600)
private val Ink = Color(0xFF1F2D2A)
private val Canvas = Color(0xFFF4F7F5)
private val Orange = Color(0xFFD87932)

private fun isValidChileanRut(value: String): Boolean {
    val normalized = value.trim().replace(".", "").uppercase()
    val match = Regex("^(\\d{7,8})-([\\dK])$").matchEntire(normalized) ?: return false
    val number = match.groupValues[1]
    val suppliedDigit = match.groupValues[2]
    val total = number.reversed().mapIndexed { index, digit ->
        digit.digitToInt() * (index % 6 + 2)
    }.sum()
    val remainder = 11 - total % 11
    val expectedDigit = when (remainder) {
        11 -> "0"
        10 -> "K"
        else -> remainder.toString()
    }
    return suppliedDigit == expectedDigit
}

private fun Commitment.belongsToPeriod(period: PeriodInfo): Boolean {
    val periodId = this.periodo
    if (periodId != null) return periodId == period.id
    val createdDate = fecha_registro.substringBefore('T')
    return createdDate.isNotBlank() && createdDate >= period.fecha_inicio && createdDate <= period.fecha_termino
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = SessionStore(this)
        val api = ApiClient.create(store)
        setContent {
            MaterialTheme(
                colorScheme = lightColorScheme(
                    primary = MunicipalRed,
                    secondary = Orange,
                    background = Canvas,
                    surface = Color.White,
                    onBackground = Ink,
                    onSurface = Ink,
                ),
            ) {
                SgrApp(api, store)
            }
        }
    }
}

private enum class UserRole { FUNCTIONARY, DELEGATE }
private enum class StaffTab(val label: String, val icon: ImageVector) {
    HOME("Inicio", Icons.Filled.Home),
    ACTIVITIES("Actividades", Icons.AutoMirrored.Filled.Assignment),
    COMMITMENTS("Compromisos", Icons.AutoMirrored.Filled.EventNote),
    PROFILE("Perfil", Icons.Filled.AccountCircle),
}
private enum class DelegateTab(val label: String, val icon: ImageVector) {
    HOME("Inicio", Icons.Filled.Home),
    VERIFY("Verificar", Icons.AutoMirrored.Filled.FactCheck),
    PROFILE("Perfil", Icons.Filled.AccountCircle),
}

@Composable
private fun SgrApp(api: SgrApi, store: SessionStore) {
    val scope = rememberCoroutineScope()
    var profile by remember { mutableStateOf<UserProfile?>(null) }
    var role by remember { mutableStateOf<UserRole?>(null) }
    var booting by remember { mutableStateOf(store.hasSession()) }
    var signingIn by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        if (store.hasSession()) {
            runCatching { api.profile() }
                .onSuccess { user -> profile = user; role = chooseRole(user.roles) }
                .onFailure { store.clear(); error = it.toReadableMessage() }
        }
        booting = false
    }

    if (booting) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        return
    }

    if (profile == null) {
        val context = LocalContext.current
        LoginScreen(error = error, busy = signingIn, onRecover = {
            val recoveryUrl = BuildConfig.API_BASE_URL.trimEnd('/') + "/recuperar-password/"
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(recoveryUrl)))
        }, onLogin = { username, password ->
            scope.launch {
                signingIn = true
                error = null
                runCatching {
                    val tokens = api.login(Credentials(username.trim(), password))
                    store.save(tokens.access, tokens.refresh)
                    api.profile()
                }.onSuccess { user ->
                    profile = user
                    role = chooseRole(user.roles)
                }.onFailure {
                    store.clear()
                    error = it.toReadableMessage()
                }
                signingIn = false
            }
        })
        return
    }

    val user = profile ?: return
    when (role) {
        UserRole.DELEGATE -> DelegateShell(api, store, user, onLogout = { profile = null; role = null; store.clear() })
        UserRole.FUNCTIONARY -> StaffShell(api, store, user, onLogout = { profile = null; role = null; store.clear() })
        null -> RoleChooser(user, onChoose = { role = it }, onLogout = { profile = null; store.clear() })
    }
}

private fun chooseRole(roles: List<String>): UserRole? {
    val names = roles.map { it.lowercase() }
    val isDelegate = names.any { "delegado" in it }
    val isStaff = names.any { "funcionario" in it || "funcionaria" in it }
    return when {
        isDelegate && !isStaff -> UserRole.DELEGATE
        isStaff && !isDelegate -> UserRole.FUNCTIONARY
        else -> null
    }
}

@Composable
private fun LoginScreen(error: String?, busy: Boolean, onRecover: () -> Unit, onLogin: (String, String) -> Unit) {
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().background(Color.White).verticalScroll(rememberScrollState())) {
        Box(
            Modifier.fillMaxWidth().height(190.dp).background(MunicipalRed).padding(horizontal = 24.dp, vertical = 22.dp),
            contentAlignment = Alignment.Center,
        ) {
            Surface(
                modifier = Modifier.fillMaxWidth(.9f).height(132.dp),
                shape = RoundedCornerShape(14.dp),
                color = Color.White,
                shadowElevation = 4.dp,
            ) {
                Box(Modifier.padding(horizontal = 24.dp, vertical = 22.dp), contentAlignment = Alignment.Center) {
                    Image(
                        painter = painterResource(R.drawable.la_serena),
                        contentDescription = "Municipalidad de La Serena",
                        modifier = Modifier.fillMaxSize(),
                        contentScale = ContentScale.Fit,
                        colorFilter = ColorFilter.tint(MunicipalRed),
                    )
                }
            }
        }
        Column(
            Modifier.fillMaxWidth().widthIn(max = 460.dp).padding(horizontal = 26.dp).align(Alignment.CenterHorizontally),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Spacer(Modifier.height(5.dp))
            Text("Bienvenido", color = Color(0xFF252525), fontSize = 27.sp, fontWeight = FontWeight.Bold)
            Text("Ingresa a tu cuenta SGR", color = Ink.copy(alpha = .65f), style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(4.dp))
            OutlinedTextField(
                username,
                { username = it },
                label = { Text("Correo institucional") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = MunicipalRed,
                    focusedLabelColor = MunicipalRed,
                    cursorColor = MunicipalRed,
                ),
            )
            OutlinedTextField(
                password,
                { password = it },
                label = { Text("Clave") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = MunicipalRed,
                    focusedLabelColor = MunicipalRed,
                    cursorColor = MunicipalRed,
                ),
            )
            TextButton(onClick = onRecover, modifier = Modifier.fillMaxWidth()) {
                Text("Recuperar contraseña", color = MunicipalRed, fontWeight = FontWeight.Medium)
            }
            if (error != null) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            Button(
                onClick = { onLogin(username, password) },
                enabled = username.isNotBlank() && password.isNotBlank() && !busy,
                modifier = Modifier.fillMaxWidth().height(54.dp),
                shape = RoundedCornerShape(8.dp),
                colors = ButtonDefaults.buttonColors(containerColor = MunicipalRed),
            ) {
                if (busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = Color.White) else Text("Iniciar sesión", fontWeight = FontWeight.SemiBold)
            }
            Spacer(Modifier.height(22.dp))
        }
    }
}

@Composable
private fun RoleChooser(user: UserProfile, onChoose: (UserRole) -> Unit, onLogout: () -> Unit) {
    PageFrame("Seleccionar perfil") {
        Text("Tu cuenta tiene más de un rol habilitado.")
        user.roles.filter { roleName ->
            "delegado" in roleName.lowercase() || "funcionario" in roleName.lowercase() || "funcionaria" in roleName.lowercase()
        }.forEach { roleName ->
            val role = if ("delegado" in roleName.lowercase()) UserRole.DELEGATE else UserRole.FUNCTIONARY
            OutlinedButton(onClick = { onChoose(role) }, modifier = Modifier.fillMaxWidth()) { Text(roleName) }
        }
        TextButton(onClick = onLogout) { Text("Cerrar sesión") }

    }
}

@Composable
private fun StaffShell(api: SgrApi, store: SessionStore, user: UserProfile, onLogout: () -> Unit) {
    var tab by remember { mutableStateOf(StaffTab.HOME) }
    var period by remember { mutableStateOf<PeriodInfo?>(null) }
    var activities by remember { mutableStateOf<List<ActivityRecord>>(emptyList()) }
    var commitments by remember { mutableStateOf<List<Commitment>>(emptyList()) }
    var notifications by remember { mutableStateOf<List<SgrNotification>>(emptyList()) }
    var selectedActivity by remember { mutableStateOf<ActivityRecord?>(null) }
    var showNotifications by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var message by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    suspend fun reload() {
        loading = true
        period = null
        activities = emptyList()
        commitments = emptyList()
        runCatching {
            val active = api.currentPeriod().periodo
            val activityList = api.activities()
            val commitmentList = if (active == null) emptyList() else api.commitments(active.id)
            Triple(active, activityList, commitmentList)
        }.onSuccess { (active, activityList, commitmentList) ->
            period = active
            activities = activityList.filter { active != null && it.periodo == active.id }
            commitments = commitmentList.filter { active != null && it.belongsToPeriod(active) }
            message = null
        }.onFailure { message = it.toReadableMessage() }
        loading = false
    }

    suspend fun reloadNotifications() {
        runCatching { api.notifications() }
            .onSuccess { notifications = it }
            .onFailure { message = it.toReadableMessage() }
    }

    LaunchedEffect(Unit) { reload(); reloadNotifications() }
    Scaffold(
        containerColor = Canvas,
        bottomBar = {
            NavigationBar(containerColor = MunicipalRed, tonalElevation = 8.dp) {
                StaffTab.entries.forEach { item ->
                    NavigationBarItem(
                        selected = tab == item,
                        onClick = { selectedActivity = null; tab = item },
                        icon = { Icon(item.icon, contentDescription = item.label) },
                        label = { Text(item.label) },
                        colors = municipalNavigationColors(),
                    )
                }
            }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            AppTopBar(
                "SGR Móvil",
                user.nombre_completo.ifBlank { user.nombres },
                loading = loading,
                unreadCount = notifications.count { !it.leida_bool },
                onRefresh = { scope.launch { reload(); reloadNotifications() } },
                onNotifications = { showNotifications = true },
            )
            val activityToShow = selectedActivity
            if (activityToShow != null) {
                ActivityEvidenceScreen(
                    activity = activityToShow,
                    api = api,
                    onBack = { selectedActivity = null },
                    onUploaded = {
                            selectedActivity = null
                            scope.launch { reload() }
                    },
                )
            } else when (tab) {
                StaffTab.HOME -> StaffHome(user, period, activities, loading, message, onRefresh = { scope.launch { reload() } }, onActivityClick = { selectedActivity = it })
                StaffTab.ACTIVITIES -> ActivityList(activities, loading, message, onActivityClick = { selectedActivity = it })
                StaffTab.COMMITMENTS -> CommitmentList(
                    commitments,
                    loading,
                    message,
                    user,
                    onCreated = { created ->
                        commitments = (listOf(created) + commitments.filterNot { it.id == created.id })
                            .filter { period != null && it.belongsToPeriod(period!!) }
                        tab = StaffTab.COMMITMENTS
                        scope.launch { reload() }
                    },
                    api = api,
                )
                StaffTab.PROFILE -> ProfileScreen(user, onLogout)
            }
        }
    }
    if (showNotifications) NotificationsDialog(
        notifications = notifications,
        onDismiss = { showNotifications = false },
        onMarkRead = {
            scope.launch {
                runCatching { api.markNotificationsRead() }
                    .onSuccess { reloadNotifications() }
                    .onFailure { message = it.toReadableMessage() }
            }
        },
    )
}

@Composable
private fun StaffHome(user: UserProfile, period: PeriodInfo?, activities: List<ActivityRecord>, loading: Boolean, message: String?, onRefresh: () -> Unit, onActivityClick: (ActivityRecord) -> Unit) {
    PageFrame("Inicio") {
        Text("Hola, ${user.nombres.ifBlank { user.nombre_completo }}", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        PeriodBanner(period)
        SectionHeading("Actividad del período", "${activities.size} registros")
        if (loading) LoadingState() else if (activities.isEmpty()) EmptyState("Aún no hay actividades para este período.") else ActivityRows(activities.take(4), onActivityClick)
        ErrorNotice(message, onRefresh)
    }
}

@Composable
private fun ActivityList(activities: List<ActivityRecord>, loading: Boolean, message: String?, onActivityClick: (ActivityRecord) -> Unit) {
    PageFrame("Actividades") {
        SectionHeading("Período actual", "${activities.size} actividades")
        when {
            loading -> LoadingState()
            activities.isEmpty() -> EmptyState("No hay actividades registradas en el período actual.")
            else -> ActivityRows(activities, onActivityClick)
        }
        ErrorNotice(message, null)
    }
}

@Composable
private fun ActivityRows(activities: List<ActivityRecord>, onActivityClick: (ActivityRecord) -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 20.dp)) {
        items(activities, key = { it.id }) { activity ->
            val canAttachEvidence = activity.estado in setOf("pendiente", "en_correccion")
            Surface(
                modifier = Modifier.clickable { onActivityClick(activity) },
                shape = RoundedCornerShape(8.dp),
                color = Color.White,
                tonalElevation = 1.dp,
            ) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                        Text(activity.fecha_actividad, style = MaterialTheme.typography.labelMedium, color = Ink.copy(alpha = .6f))
                        StatePill(activity.estado, isCommitment = false)
                    }
                    Text(activity.descripcion, fontWeight = FontWeight.SemiBold)
                    Text(activity.accion, color = Ink.copy(alpha = .7f), style = MaterialTheme.typography.bodySmall)
                    if (activity.codigo_evidencia.isNotBlank()) Text(activity.codigo_evidencia, color = Forest, style = MaterialTheme.typography.labelSmall)
                    if (canAttachEvidence) Text("Toca para adjuntar evidencia", color = MunicipalRed, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
private fun ActivityEvidenceScreen(
    activity: ActivityRecord,
    api: SgrApi,
    onBack: () -> Unit,
    onUploaded: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var uploading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val canAttachEvidence = activity.estado in setOf("pendiente", "en_correccion")

    val uploadFile: (File) -> Unit = { sourceFile ->
        scope.launch {
            uploading = true
            error = null
            var compressedFile: File? = null
            runCatching {
                compressedFile = withContext(Dispatchers.IO) {
                    compressEvidenceImage(
                        sourceFile,
                        File(context.cacheDir, "actividad-${activity.id}-${System.currentTimeMillis()}-optimizada.jpg"),
                    )
                }
                val part = MultipartBody.Part.createFormData(
                    "evidencia",
                    compressedFile!!.name,
                    compressedFile!!.asRequestBody("image/jpeg".toMediaType()),
                )
                api.uploadActivityEvidence(activity.id, part)
            }.onSuccess {
                onUploaded()
            }.onFailure {
                error = if ((it as? retrofit2.HttpException)?.code() == 413) {
                    "La imagen supera el límite del servidor. Prueba con otra foto."
                } else {
                    it.toReadableMessage()
                }
            }
            sourceFile.delete()
            compressedFile?.delete()
            uploading = false
        }
    }

    val galleryPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            scope.launch {
                val mimeType = context.contentResolver.getType(uri) ?: "image/jpeg"
                val extension = when (mimeType.lowercase()) {
                    "image/png" -> "png"
                    "image/webp" -> "webp"
                    "image/gif" -> "gif"
                    else -> "jpg"
                }
                val file = File(context.cacheDir, "actividad-${activity.id}-${System.currentTimeMillis()}.$extension")
                runCatching {
                    context.contentResolver.openInputStream(uri)?.use { input ->
                        file.outputStream().use { output -> input.copyTo(output) }
                    } ?: throw IllegalStateException("No se pudo leer la imagen seleccionada.")
                }.onSuccess { uploadFile(file) }
                    .onFailure { error = it.toReadableMessage(); file.delete() }
            }
        }
    }

    var cameraFile by remember { mutableStateOf<File?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { captured ->
        val file = cameraFile
        cameraFile = null
        if (captured && file != null) uploadFile(file) else file?.delete()
    }

    PageFrame("Detalle de actividad") {
        TextButton(onClick = onBack) { Text("‹ Volver a actividades", color = MunicipalRed) }
        Surface(shape = RoundedCornerShape(8.dp), color = Color.White, tonalElevation = 1.dp) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text(activity.fecha_actividad, color = Ink.copy(alpha = .65f), style = MaterialTheme.typography.labelMedium)
                    StatePill(activity.estado, isCommitment = false)
                }
                Text(activity.descripcion, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(activity.accion, color = Ink.copy(alpha = .7f))
                if (activity.codigo_evidencia.isNotBlank()) Text(activity.codigo_evidencia, color = Forest, style = MaterialTheme.typography.labelMedium)
            }
        }
        if (canAttachEvidence) {
            Text("Evidencia", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text("Agrega una fotografía o imagen para que el delegado pueda revisarla.", color = Ink.copy(alpha = .7f), style = MaterialTheme.typography.bodySmall)
            Button(
                onClick = {
                    val file = File(context.cacheDir, "actividad-${activity.id}-${System.currentTimeMillis()}.jpg")
                    cameraFile = file
                    val photoUri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
                    camera.launch(photoUri)
                },
                enabled = !uploading,
                modifier = Modifier.fillMaxWidth().height(50.dp),
                shape = RoundedCornerShape(8.dp),
                colors = ButtonDefaults.buttonColors(containerColor = MunicipalRed),
            ) { Text("Tomar foto") }
            OutlinedButton(
                onClick = { galleryPicker.launch("image/*") },
                enabled = !uploading,
                modifier = Modifier.fillMaxWidth().height(50.dp),
                shape = RoundedCornerShape(8.dp),
            ) { Text("Elegir imagen del celular", color = MunicipalRed) }
            if (uploading) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = MunicipalRed)
                Text("Subiendo evidencia…", style = MaterialTheme.typography.bodySmall)
            }
            if (error != null) Text(error.orEmpty(), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
        } else {
            EmptyState("Esta actividad ya no está pendiente de evidencia.")
        }
    }
}

@Composable
private fun CommitmentList(
    commitments: List<Commitment>,
    loading: Boolean,
    message: String?,
    user: UserProfile,
    onCreated: (Commitment) -> Unit,
    api: SgrApi,
) {
    var showForm by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize()) {
            PageFrame("Compromisos") {
                SectionHeading("Período actual", "${commitments.size} compromisos")
                when {
                    loading -> LoadingState()
                    commitments.isEmpty() -> EmptyState("No hay compromisos en el período actual.")
                    else -> LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 90.dp)) {
                        items(commitments, key = { it.id }) { item -> CommitmentCard(item) }
                    }
                }
                ErrorNotice(message ?: error, null)
            }
        }
        FloatingActionButton(onClick = { showForm = true }, modifier = Modifier.align(Alignment.BottomEnd).padding(20.dp), containerColor = Forest, contentColor = Color.White) { Text("＋", fontSize = 24.sp) }
    }
    if (showForm) CommitmentDialog(
        delegationId = user.delegacion_id,
        delegationName = user.delegacion_nombre,
        api = api,
        error = error,
        saving = saving,
        onDismiss = { showForm = false },
        onSave = { form ->
            scope.launch {
                saving = true
                runCatching {
                    api.createCommitment(form)
                }.onSuccess { created -> showForm = false; error = null; onCreated(created) }
                    .onFailure { error = it.toReadableMessage() }
                saving = false
            }
        },
    )
}

@Composable
private fun CommitmentDialog(
    delegationId: Int?,
    delegationName: String,
    api: SgrApi,
    error: String?,
    saving: Boolean,
    onDismiss: () -> Unit,
    onSave: (CommitmentCreate) -> Unit,
) {
    val context = LocalContext.current
    var personQuery by remember { mutableStateOf("") }
    var searchResults by remember { mutableStateOf<List<PersonSearchResult>>(emptyList()) }
    var searchMessage by remember { mutableStateOf<String?>(null) }
    var selectedPerson by remember { mutableStateOf<PersonSearchResult?>(null) }
    var newRut by remember { mutableStateOf("") }
    var newName by remember { mutableStateOf("") }
    var newPhone by remember { mutableStateOf("") }
    var newPersonDialog by remember { mutableStateOf(false) }
    var dueDate by remember { mutableStateOf("") }
    var territory by remember { mutableStateOf(delegationName) }
    var description by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    LaunchedEffect(personQuery) {
        val query = personQuery.trim()
        searchResults = emptyList()
        searchMessage = null
        if (selectedPerson != null || query.length < 2) return@LaunchedEffect
        kotlinx.coroutines.delay(300)
        runCatching { api.searchPeople(query) }
            .onSuccess { results ->
                searchResults = results
                if (results.isEmpty()) searchMessage = "No hay coincidencias. Puedes agregar una persona nueva."
            }
            .onFailure {
                searchMessage = if ((it as? retrofit2.HttpException)?.code() == 404) {
                    "La búsqueda de personas aún no está habilitada en el servidor. Hay que actualizar la API."
                } else {
                    it.toReadableMessage()
                }
            }
    }

    val hasRequester = selectedPerson != null || (newRut.isNotBlank() && newName.isNotBlank() && newPhone.isNotBlank())
    val canSave = !saving && delegationId != null && hasRequester && dueDate.isNotBlank() && description.isNotBlank()

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Nuevo compromiso", color = MunicipalRed, fontWeight = FontWeight.Bold) },
        text = {
            Column(
                Modifier.fillMaxWidth().heightIn(max = 520.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(11.dp),
            ) {
                Text("Persona solicitante", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                if (selectedPerson != null) {
                    Surface(shape = RoundedCornerShape(8.dp), color = MunicipalRed.copy(alpha = .07f)) {
                        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(selectedPerson!!.nombre, fontWeight = FontWeight.SemiBold)
                                Text(selectedPerson!!.rut.ifBlank { selectedPerson!!.referencia }, style = MaterialTheme.typography.bodySmall, color = Ink.copy(alpha = .65f))
                            }
                            TextButton(onClick = { selectedPerson = null; personQuery = "" }) { Text("Cambiar", color = MunicipalRed) }
                        }
                    }
                } else if (newRut.isNotBlank() && newName.isNotBlank() && newPhone.isNotBlank()) {
                    Surface(shape = RoundedCornerShape(8.dp), color = MunicipalRed.copy(alpha = .07f)) {
                        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(newName, fontWeight = FontWeight.SemiBold)
                                Text(newRut, style = MaterialTheme.typography.bodySmall, color = Ink.copy(alpha = .65f))
                            }
                            TextButton(onClick = { newRut = ""; newName = ""; newPhone = "" }) { Text("Cambiar", color = MunicipalRed) }
                        }
                    }
                } else {
                    OutlinedTextField(
                        value = personQuery,
                        onValueChange = { personQuery = it; selectedPerson = null },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Buscar por nombre o RUT") },
                        placeholder = { Text("Escribe al menos 2 caracteres") },
                        singleLine = true,
                        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = MunicipalRed, focusedLabelColor = MunicipalRed),
                    )
                    searchResults.forEach { person ->
                        TextButton(
                            onClick = {
                                selectedPerson = person
                                personQuery = ""
                                searchResults = emptyList()
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text("${person.nombre} · ${person.rut.ifBlank { person.referencia }}", modifier = Modifier.fillMaxWidth(), color = Ink)
                        }
                    }
                    if (searchMessage != null) Text(searchMessage.orEmpty(), style = MaterialTheme.typography.bodySmall, color = Ink.copy(alpha = .65f))
                    TextButton(onClick = { newPersonDialog = true }, modifier = Modifier.align(Alignment.Start)) {
                        Text("＋ Agregar persona nueva", color = MunicipalRed)
                    }
                }

                Surface(
                    modifier = Modifier.fillMaxWidth().clickable {
                        val today = java.time.LocalDate.now()
                        DatePickerDialog(context, { _, year, month, day ->
                            dueDate = "%04d-%02d-%02d".format(year, month + 1, day)
                        }, today.year, today.monthValue - 1, today.dayOfMonth).show()
                    },
                    shape = RoundedCornerShape(8.dp),
                    color = Color.White,
                    border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFFB8B8B8)),
                )
                {
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 13.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text("Fecha comprometida *", style = MaterialTheme.typography.labelSmall, color = Ink.copy(alpha = .65f))
                            Text(dueDate.ifBlank { "Seleccionar fecha" }, style = MaterialTheme.typography.bodyLarge, color = if (dueDate.isBlank()) Ink.copy(alpha = .5f) else Ink)
                        }
                        Text("▦", color = MunicipalRed, fontSize = 22.sp)
                    }
                }
                OutlinedTextField(
                    value = delegationName,
                    onValueChange = {},
                    readOnly = true,
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Delegación") },
                )
                OutlinedTextField(
                    value = territory,
                    onValueChange = { territory = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Territorio o sector") },
                    singleLine = true,
                )
                OutlinedTextField(
                    value = description,
                    onValueChange = { description = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Descripción del compromiso *") },
                    minLines = 3,
                    maxLines = 5,
                )
                if (delegationId == null) Text("Falta asignar una delegación a tu cuenta.", color = MaterialTheme.colorScheme.error)
                if (error != null) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val person = selectedPerson
                    val requesterName = person?.nombre ?: newName.trim()
                    onSave(
                        CommitmentCreate(
                            delegacion = delegationId!!,
                            solicitante = requesterName,
                            fecha_comprometida = dueDate,
                            territorio = territory.trim().ifBlank { delegationName },
                            observacion = description.trim(),
                            persona = person?.id,
                            nuevo_rut = if (person == null) newRut.trim() else null,
                            nuevo_nombre = if (person == null) newName.trim() else null,
                            nuevo_telefono = if (person == null) newPhone.trim() else null,
                        ),
                    )
                },
                enabled = canSave,
            ) {
                if (saving) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                else Text("Guardar en agenda colectiva", color = MunicipalRed)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )

    if (newPersonDialog) AlertDialog(
        onDismissRequest = { newPersonDialog = false },
        title = { Text("Agregar persona", color = MunicipalRed, fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Ingresa sus datos para asociarla al compromiso.", style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(
                    newRut,
                    { newRut = it },
                    label = { Text("RUT *") },
                    placeholder = { Text("12345678-9") },
                    singleLine = true,
                    isError = newRut.isNotBlank() && !isValidChileanRut(newRut),
                    supportingText = {
                        if (newRut.isNotBlank() && !isValidChileanRut(newRut)) Text("Revisa el RUT y su dígito verificador.")
                    },
                )
                OutlinedTextField(newName, { newName = it }, label = { Text("Nombre completo *") }, singleLine = true)
                OutlinedTextField(newPhone, { newPhone = it }, label = { Text("Teléfono *") }, singleLine = true)
            }
        },
        confirmButton = {
            TextButton(
                onClick = { newPersonDialog = false; personQuery = "" },
                enabled = isValidChileanRut(newRut) && newName.isNotBlank() && newPhone.isNotBlank(),
            ) { Text("Usar esta persona", color = MunicipalRed) }
        },
        dismissButton = { TextButton(onClick = { newPersonDialog = false }) { Text("Cancelar") } },
    )
}

@Composable
private fun CommitmentCard(item: Commitment) {
    Surface(shape = RoundedCornerShape(8.dp), color = Color.White, tonalElevation = 1.dp) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(item.folio.ifBlank { "Compromiso #${item.id}" }, color = Forest, fontWeight = FontWeight.SemiBold)
                StatePill(item.estado, isCommitment = true)
            }
            Text(item.solicitante_nombre.ifBlank { item.solicitante }, fontWeight = FontWeight.Bold)
            Text(item.observacion.orEmpty().ifBlank { "Sin descripción" }, color = Ink.copy(alpha = .75f))
            Text("Vence ${item.fecha_comprometida}", style = MaterialTheme.typography.labelMedium)
        }
    }
}

@Composable
private fun DelegateShell(api: SgrApi, store: SessionStore, user: UserProfile, onLogout: () -> Unit) {
    var tab by remember { mutableStateOf(DelegateTab.HOME) }
    var tube by remember { mutableStateOf<TubeSummary?>(null) }
    var reviews by remember { mutableStateOf<List<EvidenceReview>>(emptyList()) }
    var notifications by remember { mutableStateOf<List<SgrNotification>>(emptyList()) }
    var showNotifications by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    val scope = rememberCoroutineScope()

    suspend fun reload() {
        loading = true
        runCatching { api.tubeSummary() to api.pendingReviews() }
            .onSuccess { (summary, pending) -> tube = summary; reviews = pending; message = null }
            .onFailure { message = it.toReadableMessage() }
        loading = false
    }

    suspend fun reloadNotifications() {
        runCatching { api.notifications() }
            .onSuccess { notifications = it }
            .onFailure { message = it.toReadableMessage() }
    }

    LaunchedEffect(Unit) { reload(); reloadNotifications() }
    Scaffold(
        containerColor = Canvas,
        bottomBar = {
            NavigationBar(containerColor = MunicipalRed, tonalElevation = 8.dp) {
                DelegateTab.entries.forEach { item ->
                    NavigationBarItem(
                        selected = tab == item,
                        onClick = { tab = item },
                        icon = { Icon(item.icon, contentDescription = item.label) },
                        label = { Text(item.label) },
                        colors = municipalNavigationColors(),
                    )
                }
            }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            AppTopBar(
                "Delegación",
                user.delegacion_nombre.ifBlank { user.nombre_completo },
                loading = loading,
                unreadCount = notifications.count { !it.leida_bool },
                onRefresh = { scope.launch { reload(); reloadNotifications() } },
                onNotifications = { showNotifications = true },
            )
            when (tab) {
                DelegateTab.HOME -> DelegateHome(tube, loading, message, onRefresh = { scope.launch { reload() } })
                DelegateTab.VERIFY -> ReviewList(api, store, reviews, loading, message, onReviewed = { scope.launch { reload() } })
                DelegateTab.PROFILE -> ProfileScreen(user, onLogout)
            }
        }
    }
    if (showNotifications) NotificationsDialog(
        notifications = notifications,
        onDismiss = { showNotifications = false },
        onMarkRead = {
            scope.launch {
                runCatching { api.markNotificationsRead() }
                    .onSuccess { reloadNotifications() }
                    .onFailure { message = it.toReadableMessage() }
            }
        },
    )
}

@Composable
private fun DelegateHome(summary: TubeSummary?, loading: Boolean, message: String?, onRefresh: () -> Unit) {
    PageFrame("Inicio") {
        Text(summary?.delegacion?.nombre ?: "Resumen de delegación", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        PeriodBanner(summary?.periodo)
        SectionHeading("TUBO", "${summary?.total ?: 0} registros")
        val counts = summary?.conteos ?: TubeCounts()
        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            TubeRow("Ingresados", counts.ingresado, Color(0xFF56738C))
            TubeRow("Pendientes", counts.pendiente, Orange)
            TubeRow("En proceso", counts.en_proceso, Color(0xFF638B55))
            TubeRow("Realizados", counts.realizado, Forest)
        }
        Surface(shape = RoundedCornerShape(8.dp), color = Color.White) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Text("Delegación", fontWeight = FontWeight.Bold)
                Text(summary?.delegacion?.comuna?.ifBlank { "Comuna no informada" } ?: "Sin delegación asignada")
                summary?.delegacion?.codigo?.takeIf { it.isNotBlank() }?.let { Text("Código $it", style = MaterialTheme.typography.labelMedium, color = Ink.copy(alpha = .6f)) }
            }
        }
        if (loading) LoadingState()
        ErrorNotice(message, onRefresh)
    }
}

@Composable
private fun TubeRow(label: String, count: Int, accent: Color) {
    Surface(shape = RoundedCornerShape(8.dp), color = Color.White) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 13.dp), verticalAlignment = Alignment.CenterVertically) {
            Surface(Modifier.size(9.dp), shape = RoundedCornerShape(99.dp), color = accent) {}
            Text(label, Modifier.weight(1f).padding(start = 12.dp), fontWeight = FontWeight.Medium)
            Text(count.toString(), color = accent, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun ReviewList(api: SgrApi, store: SessionStore, reviews: List<EvidenceReview>, loading: Boolean, message: String?, onReviewed: () -> Unit) {
    val scope = rememberCoroutineScope()
    var selected by remember { mutableStateOf<EvidenceReview?>(null) }
    var decisionError by remember { mutableStateOf<String?>(null) }
    PageFrame("Verificar evidencias") {
        SectionHeading("Pendientes de revisión", "${reviews.size}")
        when {
            loading -> LoadingState()
            reviews.isEmpty() -> EmptyState("No hay evidencias pendientes.")
            else -> LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 20.dp)) {
                items(reviews, key = { it.id }) { evidence -> ReviewCard(evidence, onSelect = { selected = evidence }) }
            }
        }
        ErrorNotice(message ?: decisionError, null)
    }
    selected?.let { evidence ->
        ReviewDialog(evidence, accessToken = store.accessToken(), error = decisionError, onDismiss = { selected = null; decisionError = null }, onDecision = { decision, observation ->
            scope.launch {
                runCatching { api.decideEvidence(evidence.id, EvidenceDecision(decision, observation)) }
                    .onSuccess { selected = null; decisionError = null; onReviewed() }
                    .onFailure { decisionError = it.toReadableMessage() }
            }
        })
    }
}

@Composable
private fun ReviewCard(evidence: EvidenceReview, onSelect: () -> Unit) {
    Surface(shape = RoundedCornerShape(8.dp), color = Color.White, tonalElevation = 1.dp) {
        Column(Modifier.fillMaxWidth().padding(15.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(evidence.codigo_actividad, color = Forest, fontWeight = FontWeight.Bold)
            Text(evidence.descripcion, fontWeight = FontWeight.SemiBold)
            Text("${evidence.funcionario} · ${evidence.item}", style = MaterialTheme.typography.bodySmall, color = Ink.copy(alpha = .65f))
            Button(onClick = onSelect, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(7.dp)) { Text("Revisar evidencia") }
        }
    }
}

@Composable
private fun ReviewDialog(evidence: EvidenceReview, accessToken: String?, error: String?, onDismiss: () -> Unit, onDecision: (String, String) -> Unit) {
    var observation by remember { mutableStateOf("") }
    var rejectMode by remember { mutableStateOf(false) }
    val context = LocalContext.current
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Revisar ${evidence.codigo_actividad}") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(evidence.descripcion)
                Text("${evidence.funcionario} · ${evidence.accion}", style = MaterialTheme.typography.bodySmall)
                if (evidence.archivo_url.isNotBlank()) {
                    AsyncImage(
                        model = ImageRequest.Builder(context).data(evidence.archivo_url)
                            .apply { accessToken?.let { addHeader("Authorization", "Bearer $it") } }
                            .crossfade(true).build(),
                        contentDescription = "Evidencia de actividad",
                        modifier = Modifier.fillMaxWidth().heightIn(max = 260.dp),
                    )
                }
                if (rejectMode) OutlinedTextField(observation, { observation = it }, label = { Text("Qué debe corregirse") }, minLines = 3)
                if (error != null) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            if (!rejectMode) TextButton(onClick = { onDecision("aprobada", "") }) { Text("Aprobar") }
            else TextButton(onClick = { onDecision("rechazada", observation.trim()) }, enabled = observation.isNotBlank()) { Text("Enviar devolución") }
        },
        dismissButton = {
            Row {
                if (!rejectMode) TextButton(onClick = { rejectMode = true }) { Text("Devolver") }
                TextButton(onClick = onDismiss) { Text("Cerrar") }
            }
        },
    )
}

@Composable
private fun ProfileScreen(user: UserProfile, onLogout: () -> Unit) {
    PageFrame("Perfil") {
        Surface(shape = RoundedCornerShape(8.dp), color = Color.White) {
            Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(13.dp)) {
                Text(user.nombre_completo.ifBlank { "${user.nombres} ${user.apellidos}" }, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                ProfileLine("Correo", user.email)
                ProfileLine("Identificador", user.identificador_inst)
                ProfileLine("Rol", user.roles.joinToString(" · "))
                ProfileLine("Delegación", user.delegacion_nombre.ifBlank { "Sin delegación" })
            }
        }
        OutlinedButton(onClick = onLogout, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(8.dp)) { Text("Cerrar sesión") }
    }
}

@Composable
private fun ProfileLine(label: String, value: String) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = Ink.copy(alpha = .55f))
        Text(value.ifBlank { "No informado" }, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun PeriodBanner(period: PeriodInfo?) {
    Surface(shape = RoundedCornerShape(8.dp), color = Forest.copy(alpha = .08f)) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Período actual", color = Forest, fontWeight = FontWeight.Bold)
                Text(period?.let { "${it.fecha_inicio} — ${it.fecha_termino}" } ?: "No hay período abierto", style = MaterialTheme.typography.bodySmall)
            }
            Text("●", color = Forest)
        }
    }
}

@Composable
private fun municipalNavigationColors() = NavigationBarItemDefaults.colors(
    selectedIconColor = Color.White,
    selectedTextColor = Color.White,
    unselectedIconColor = Color.White.copy(alpha = .82f),
    unselectedTextColor = Color.White.copy(alpha = .90f),
    indicatorColor = Color.White.copy(alpha = .22f),
)

@Composable
private fun StatePill(rawState: String, isCommitment: Boolean = false) {
    val state = rawState.lowercase()
    val label = when (state) {
        "validada", "realizado", "aprobada" -> "Realizada"
        "en_correccion" -> "En corrección"
        "en_proceso" -> "En proceso"
        "rechazada" -> "Rechazada"
        "revision" -> "En revisión"
        "ingresado" -> "Ingresado"
        else -> "Pendiente"
    }
    val (tint, background) = when {
        state in setOf("validada", "realizado", "aprobada") -> Color(0xFF16A34A) to Color(0x1416A34A)
        state == "rechazada" -> Color(0xFFDC2626) to Color(0x14DC2626)
        state == "en_correccion" || (isCommitment && state in setOf("pendiente", "revision")) -> {
            Color(0xFFB45309) to Color(0x19F59E0B)
        }
        else -> MunicipalRed to MunicipalRed.copy(alpha = .08f)
    }
    Surface(
        shape = RoundedCornerShape(50),
        color = background,
        border = androidx.compose.foundation.BorderStroke(1.dp, tint.copy(alpha = .18f)),
    ) {
        Text(label, Modifier.padding(horizontal = 10.dp, vertical = 5.dp), color = tint, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun AppTopBar(
    title: String,
    subtitle: String,
    loading: Boolean,
    unreadCount: Int,
    onRefresh: () -> Unit,
    onNotifications: () -> Unit,
) {
    Surface(color = Color.White, shadowElevation = 2.dp) {
        Row(
            Modifier.fillMaxWidth().padding(start = 18.dp, end = 8.dp, top = 8.dp, bottom = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(title, color = MunicipalRed, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Ink.copy(alpha = .65f), maxLines = 1)
            }
            IconButton(onClick = onRefresh, enabled = !loading) {
                if (loading) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = MunicipalRed)
                else Icon(Icons.Filled.Refresh, contentDescription = "Actualizar", tint = MunicipalRed)
            }
            IconButton(onClick = onNotifications) {
                BadgedBox(badge = {
                    if (unreadCount > 0) Badge(containerColor = MunicipalRed) { Text(unreadCount.coerceAtMost(99).toString()) }
                }) {
                    Icon(Icons.Filled.Notifications, contentDescription = "Notificaciones", tint = MunicipalRed)
                }
            }
        }
    }
}

@Composable
private fun NotificationsDialog(
    notifications: List<SgrNotification>,
    onDismiss: () -> Unit,
    onMarkRead: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Notificaciones", color = MunicipalRed, fontWeight = FontWeight.Bold) },
        text = {
            if (notifications.isEmpty()) {
                Text("No tienes notificaciones.", color = Ink.copy(alpha = .65f))
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().heightIn(max = 420.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(notifications, key = { it.id }) { notification ->
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = if (notification.leida_bool) Color.White else MunicipalRed.copy(alpha = .06f),
                            border = androidx.compose.foundation.BorderStroke(1.dp, MunicipalRed.copy(alpha = .12f)),
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                Text(notification.mensaje, style = MaterialTheme.typography.bodySmall, fontWeight = if (notification.leida_bool) FontWeight.Normal else FontWeight.SemiBold)
                                Text(notification.hora, style = MaterialTheme.typography.labelSmall, color = Ink.copy(alpha = .55f))
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            if (notifications.any { !it.leida_bool }) {
                TextButton(onClick = onMarkRead) { Text("Marcar leídas", color = MunicipalRed) }
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cerrar") } },
    )
}

@Composable
private fun PageFrame(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().padding(horizontal = 18.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Surface(Modifier.width(4.dp).height(25.dp), color = MunicipalRed, shape = RoundedCornerShape(4.dp)) {}
            Text(title, Modifier.padding(start = 10.dp), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = Ink)
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(14.dp), content = content)
    }
}

@Composable
private fun SectionHeading(title: String, trailing: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
        Text(trailing, color = Ink.copy(alpha = .55f), style = MaterialTheme.typography.labelMedium)
    }
}

@Composable
private fun LoadingState() {
    Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
}

@Composable
private fun EmptyState(message: String) {
    Text(message, Modifier.fillMaxWidth().padding(vertical = 22.dp), color = Ink.copy(alpha = .6f))
}

@Composable
private fun ErrorNotice(message: String?, onRetry: (() -> Unit)?) {
    if (message == null) return
    Surface(shape = RoundedCornerShape(8.dp), color = Color(0xFFFFECE8)) {
        Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(message, Modifier.weight(1f), color = Color(0xFF9B3F31), style = MaterialTheme.typography.bodySmall)
            if (onRetry != null) TextButton(onClick = onRetry) { Text("Reintentar") }
        }
    }
}

private fun Throwable.toReadableMessage(): String = when (this) {
    is java.io.IOException -> "No se pudo conectar con el servidor. Revisa la dirección de API y tu conexión."
    else -> message?.takeIf { it.isNotBlank() } ?: "Ocurrió un error inesperado."
}
