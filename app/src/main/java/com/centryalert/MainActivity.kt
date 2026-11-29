package com.centryalert

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.viewinterop.AndroidView
import androidx.activity.compose.BackHandler
import android.annotation.SuppressLint
import android.media.PlaybackParams
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.VideoView
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date

// ---------- Colores y letra: los mismos que el panel del servidor (screen.css: --t-*) ----------

private val Red = Color(0xFFE82127)      // --t-red
private val Green = Color(0xFF30C55A)    // --t-green
private val Blue = Color(0xFF3E6AE1)     // --t-blue
private val Yellow = Color(0xFFF5C518)
private val Poppins = FontFamily(Font(R.font.poppins_light, FontWeight.Light), Font(R.font.poppins_regular, FontWeight.Normal),
    Font(R.font.poppins_medium, FontWeight.Medium), Font(R.font.poppins_bold, FontWeight.SemiBold), Font(R.font.poppins_bold, FontWeight.Bold))

data class Palette(
    val bg: Color, val panel: Color, val chip: Color, val text: Color, val muted: Color,
    val divider: Color, val nav: Color, val dark: Boolean,
)

// el mismo fondo, tarjetas, líneas y textos que el panel del servidor
private val DarkPalette = Palette(
    bg = Color(0xFF161718), panel = Color(0xFF232427), chip = Color(0xFF2C2D30), text = Color(0xFFF4F4F5),
    muted = Color(0xFF9B9EA4), divider = Color(0xFF3A3B3E), nav = Color(0xFF1E1F21), dark = true,
)
private val LightPalette = Palette(
    bg = Color(0xFFF2F3F5), panel = Color.White, chip = Color(0xFFE4E5E8), text = Color(0xFF111214),
    muted = Color(0xFF63666C), divider = Color(0xFFE1E2E5), nav = Color.White, dark = false,
)
private val LocalPal = staticCompositionLocalOf { DarkPalette }

private val PoppinsType = Typography().let { t ->
    Typography(
        displayLarge = t.displayLarge.copy(fontFamily = Poppins), displayMedium = t.displayMedium.copy(fontFamily = Poppins),
        displaySmall = t.displaySmall.copy(fontFamily = Poppins), headlineLarge = t.headlineLarge.copy(fontFamily = Poppins),
        headlineMedium = t.headlineMedium.copy(fontFamily = Poppins), headlineSmall = t.headlineSmall.copy(fontFamily = Poppins),
        titleLarge = t.titleLarge.copy(fontFamily = Poppins), titleMedium = t.titleMedium.copy(fontFamily = Poppins),
        titleSmall = t.titleSmall.copy(fontFamily = Poppins), bodyLarge = t.bodyLarge.copy(fontFamily = Poppins),
        bodyMedium = t.bodyMedium.copy(fontFamily = Poppins), bodySmall = t.bodySmall.copy(fontFamily = Poppins),
        labelLarge = t.labelLarge.copy(fontFamily = Poppins), labelMedium = t.labelMedium.copy(fontFamily = Poppins),
        labelSmall = t.labelSmall.copy(fontFamily = Poppins),
    )
}

private val Tabs = listOf("Inicio", "Alertas", "Historial", "Ajustes")

class MainActivity : ComponentActivity() {
    private var oauthResult by mutableStateOf<Uri?>(null)
    private var requestedTab by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        Notifier.createChannel(this)
        handle(intent)
        setContent {
            CentryAlertApp(
                oauthResult = oauthResult, onOAuthHandled = { oauthResult = null },
                requestedTab = requestedTab, onTabHandled = { requestedTab = null },
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handle(intent)
    }

    private fun handle(intent: Intent?) {
        if (intent?.data?.scheme in setOf("sentryeye", "sentryalert")) oauthResult = intent?.data
        intent?.getStringExtra("open_tab")?.let { requestedTab = it }
    }
}

// ---------- App state ----------

@Composable
fun CentryAlertApp(oauthResult: Uri?, onOAuthHandled: () -> Unit, requestedTab: String?, onTabHandled: () -> Unit) {
    val context = LocalContext.current
    val store = remember { Store(context) }
    val scope = rememberCoroutineScope()

    var linked by remember { mutableStateOf(store.linked && DeviceAuth.isPaired(context)) }
    var pairDialog by remember { mutableStateOf(false) }
    var server by remember { mutableStateOf(store.serverSettings) }
    var car by remember { mutableStateOf(CarStyle.cached(context)?.asImageBitmap()) }
    var carColor by remember { mutableStateOf(CarStyle.color(context)) }
    var carModel by remember { mutableStateOf(CarStyle.modelName(context)) }
    // el servidor avisa al momento cuando cambian el coche en el panel (modelo, foto o color)
    val carVersion by CarStyle.version.collectAsState()
    LaunchedEffect(carVersion) {
        if (carVersion > 0) {
            car = withContext(Dispatchers.IO) { CarStyle.cached(context)?.asImageBitmap() }
            carColor = CarStyle.color(context)
            carModel = CarStyle.modelName(context)
        }
    }
    var permTick by remember { mutableIntStateOf(0) }
    var permDialog by remember { mutableStateOf(false) }
    var callAlerts by remember { mutableStateOf(store.callAlerts) }
    val perms = remember(permTick) { Permissions.items(context) }
    // al volver de los ajustes del móvil se vuelven a comprobar los permisos
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) permTick++ }
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs) }
    }
    var pairUrl by remember { mutableStateOf(DeviceAuth.serverUrl(context) ?: "") }
    var pairToken by remember { mutableStateOf("") }
    var pairFp by remember { mutableStateOf("") }
    var summary by remember { mutableStateOf(store.snapshot) }
    var events by remember { mutableStateOf(store.events) }
    var lastSync by remember { mutableLongStateOf(store.lastSync) }
    var error by remember { mutableStateOf<String?>(null) }
    var needsRelink by remember { mutableStateOf(false) }
    var refreshing by remember { mutableStateOf(false) }
    var linking by remember { mutableStateOf(false) }
    var tab by remember { mutableStateOf("Inicio") }
    var paint by remember { mutableStateOf(store.paint) }
    var theme by remember { mutableStateOf(store.theme) }
    var model by remember { mutableStateOf(store.model) }
    var lowBattery by remember { mutableIntStateOf(store.lowBattery) }
    var alertToggles by remember { mutableStateOf(EventCategory.entries.associateWith { store.alertEnabled(it) }) }
    var showInfo by remember { mutableStateOf(false) }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }

    val notificationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    fun askNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33) notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    fun refresh(force: Boolean) {
        if (refreshing) return
        scope.launch {
            refreshing = true
            try {
                val s = VehicleSync.run(context, force, foreground = true)
                summary = s
                server = store.serverSettings
                if (VehicleSync.carChanged) {
                    VehicleSync.carChanged = false
                    car = withContext(Dispatchers.IO) { CarStyle.cached(context)?.asImageBitmap() }
                    carColor = CarStyle.color(context)
                }
                if (store.modelFromCar) { model = s.model; store.model = s.model }
                events = store.events
                lastSync = store.lastSync
                linked = true
                error = null
                needsRelink = false
            } catch (e: Exception) {
                val code = (e as? DeviceAuth.ApiException)?.code
                when (code) {
                    "tesla_not_linked" -> { linked = false; store.linked = false; SyncWorker.cancel(context) }
                    "bad_token" -> needsRelink = true
                }
                error = DeviceAuth.describeError(e)
            } finally {
                refreshing = false
            }
        }
    }

    fun startLink() { pairDialog = true }

    fun connect() {
        if (linking) return
        scope.launch {
            linking = true
            try {
                val pinned = withContext(Dispatchers.IO) { DeviceAuth.pair(context, pairUrl, pairToken, pairFp) }
                pairFp = ""
                store.clearVehicleData()
                store.linked = true
                linked = true; needsRelink = false; pairDialog = false; pairToken = ""; tab = "Inicio"
                SyncWorker.schedule(context)
                AlertService.start(context)
                askNotificationPermission()
                permDialog = true          // lo que hace falta para que las alertas salgan siempre
                Toast.makeText(context, if (pinned != null) "Conectada con tu servidor SentryEye. Certificado propio fijado: " +
                    Net.pretty(pinned).take(23) + "…" else "Conectada con tu servidor SentryEye", Toast.LENGTH_LONG).show()
                refresh(force = true)
            } catch (e: Exception) {
                Toast.makeText(context, DeviceAuth.describeError(e), Toast.LENGTH_LONG).show()
            } finally {
                linking = false
            }
        }
    }

    fun unlink() {
        scope.launch {
            AlertService.stop(context)
            runCatching { withContext(Dispatchers.IO) { DeviceAuth.unlinkTesla(context) } }
            SyncWorker.cancel(context)
            store.linked = false
            store.clearVehicleData()
            linked = false; summary = null; events = emptyList(); lastSync = 0; error = null; tab = "Inicio"
        }
    }

    // Auto-connect as soon as Tesla redirects back after the owner authorizes.
    /** Color del coche: se guarda en el servidor (Pantalla → Personalizar el coche) y se ve en los dos sitios. */
    fun setCarColor(hex: String) {
        val before = carColor
        carColor = hex
        scope.launch {
            try {
                val (url, token) = DeviceAuth.credentials(context) ?: return@launch
                val bmp = withContext(Dispatchers.IO) { CarStyle.setColor(context, url, token, hex) }
                if (bmp != null) car = bmp.asImageBitmap()
            } catch (e: Exception) {
                carColor = before
                Toast.makeText(context, DeviceAuth.describeError(e), Toast.LENGTH_LONG).show()
            }
        }
    }

    /** Borrar en la app = borrar en el servidor (y al revés: lo que se borra allí desaparece aquí). */
    fun deleteOnServer(id: Long?) {
        scope.launch {
            try {
                withContext(Dispatchers.IO) { DeviceAuth.deleteEvents(context, id) }
                store.events = if (id == null) emptyList() else store.events.filter { it.id != id }
                events = store.events
            } catch (e: Exception) {
                Toast.makeText(context, DeviceAuth.describeError(e), Toast.LENGTH_LONG).show()
            }
        }
    }

    /** Cambia un ajuste compartido: se ve al momento y se guarda en el servidor (Ajustes del panel web). */
    fun saveServer(body: org.json.JSONObject, optimistic: ServerSettings?) {
        if (optimistic != null) server = optimistic
        scope.launch {
            try {
                val j = withContext(Dispatchers.IO) { DeviceAuth.saveSettings(context, body) }
                store.serverSettingsRaw = j.toString(); server = store.serverSettings
                if (body.has("range_mode")) refresh(force = true)
            } catch (e: Exception) {
                server = store.serverSettings
                Toast.makeText(context, DeviceAuth.describeError(e), Toast.LENGTH_LONG).show()
            }
        }
    }

    // Enlace de SentryEye (Servidor → «Vincular la app»): sentryeye://pair?url=…&token=…&fp=… (fp: huella del certificado)
    LaunchedEffect(oauthResult) {
        val uri = oauthResult ?: return@LaunchedEffect
        if (uri.host == "pair") {
            uri.getQueryParameter("url")?.let { pairUrl = it }
            uri.getQueryParameter("token")?.let { pairToken = it }
            pairFp = uri.getQueryParameter("fp") ?: ""
            if (pairUrl.isNotBlank() && pairToken.isNotBlank()) connect() else pairDialog = true
        }
        onOAuthHandled()
    }
    LaunchedEffect(requestedTab) { requestedTab?.let { if (it in Tabs) tab = it; onTabHandled() } }
    LaunchedEffect(Unit) {
        if (linked) { SyncWorker.schedule(context); AlertService.start(context); refresh(force = false) }
        var n = 0
        while (true) {
            delay(30_000); now = System.currentTimeMillis()
            if (linked && ++n % 2 == 0) refresh(force = false)   // con la app abierta, cada minuto
        }
    }

    val pal = when (theme) { "light" -> LightPalette; "auto" -> if (isSystemInDarkTheme()) DarkPalette else LightPalette; else -> DarkPalette }
    CompositionLocalProvider(LocalPal provides pal) {
        MaterialTheme(
            colorScheme = if (pal.dark) darkColorScheme(primary = Red, background = pal.bg, surface = pal.panel, surfaceContainerHigh = pal.panel)
                          else lightColorScheme(primary = Red),
            typography = PoppinsType,
        ) {
            Box(Modifier.fillMaxSize().background(pal.bg)) {
                if (!linked) {
                    WelcomeScreen(linking = linking, onLink = ::startLink, onInfo = { showInfo = true })
                } else {
                    Column(Modifier.fillMaxSize().systemBarsPadding()) {
                        Box(Modifier.weight(1f)) {
                            when (tab) {
                                "Inicio" -> HomeScreen(
                                    summary, model, car, DeviceAuth.serverUrl(context), lastSync, now, error, needsRelink, refreshing, lowBattery,
                                    permsMissing = perms.any { it.required && !it.ok }, onPerms = { permDialog = true },
                                    onActivate = {
                                        scope.launch {
                                            try {
                                                withContext(Dispatchers.IO) { DeviceAuth.activateTelemetry(context) }
                                                Toast.makeText(context, "Telemetría activada: el coche enviará datos cuando esté despierto", Toast.LENGTH_LONG).show()
                                                refresh(force = true)
                                            } catch (e: Exception) {
                                                Toast.makeText(context, DeviceAuth.describeError(e), Toast.LENGTH_LONG).show()
                                            }
                                        }
                                    },
                                    onRefresh = { refresh(force = true) }, onRelink = ::startLink,
                                    onInfo = { showInfo = true }, onUnlink = ::unlink,
                                )
                                "Alertas" -> AlertsScreen(events, now, car,
                                    onClear = { deleteOnServer(null) },
                                    onDelete = { e -> deleteOnServer(e.id) })
                                "Historial" -> HistoryScreen(events, now)
                                else -> SettingsScreen(
                                    car = car, carColor = carColor, carModel = carModel, onColor = ::setCarColor,
                                    callAlerts = callAlerts, onCallAlerts = { callAlerts = it; store.callAlerts = it },
                                    permsOk = perms.none { it.required && !it.ok }, onPerms = { permDialog = true },
                                    theme = theme, onTheme = { theme = it; store.theme = it },
                                    connected = !needsRelink, onRelink = ::startLink, onUnlink = ::unlink,
                                    server = server,
                                    onRange = { m -> saveServer(org.json.JSONObject().put("range_mode", m), server?.copy(rangeMode = m)) },
                                    onRoute = { key, ch, v ->
                                        if (v && ch == "app") askNotificationPermission()
                                        val cur = server?.alerts?.firstOrNull { it.key == key } ?: return@SettingsScreen
                                        val chans = cur.channels + (ch to v)
                                        val body = org.json.JSONObject().put("alerts", org.json.JSONObject().put(key, org.json.JSONObject(chans)))
                                        saveServer(body, server?.copy(alerts = server!!.alerts.map { if (it.key == key) it.copy(channels = chans) else it }))
                                    },
                                )
                            }
                        }
                        BottomNav(tab) { tab = it }
                    }
                }
                if (permDialog) PermsDialog(perms, onOpen = { k -> Permissions.open(context, k) }) { permDialog = false }
                if (pairDialog) PairDialog(pairUrl, { pairUrl = it }, pairToken, { pairToken = it }, linking, ::connect) { pairDialog = false }
                if (showInfo) InfoDialog { showInfo = false }
            }
        }
    }
}

// ---------- Shared pieces ----------

@Composable
private fun Brand(size: Int, modifier: Modifier = Modifier) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        Text("Sentry", color = LocalPal.current.text, fontSize = size.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp)
        Text("Eye", color = Red, fontSize = size.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp)
    }
}

@Composable
private fun EyeLogo(size: Dp, modifier: Modifier = Modifier) {
    Canvas(modifier.size(size)) {
        val c = Offset(this.size.width / 2f, this.size.height * 0.58f)
        val r = this.size.minDimension * 0.26f
        drawCircle(Brush.radialGradient(listOf(Red.copy(alpha = .55f), Color.Transparent), c, r * 2.2f), r * 2.2f, c)
        drawArc(
            Brush.horizontalGradient(listOf(Red.copy(alpha = .2f), Color.White, Red.copy(alpha = .2f))),
            startAngle = 200f, sweepAngle = 140f, useCenter = false,
            topLeft = Offset(c.x - r * 2.05f, c.y - r * 1.75f), size = Size(r * 4.1f, r * 3.2f),
            style = Stroke(width = r * 0.13f),
        )
        drawCircle(Color(0xFF3A0003), r * 1.08f, c)
        drawCircle(Brush.radialGradient(listOf(Color(0xFFFF6A6E), Red, Color(0xFF6E0006)), Offset(c.x - r * .25f, c.y - r * .3f), r * 1.2f), r, c)
        drawCircle(Color(0xFF8E0008), r * 0.42f, c)
        drawCircle(Color.White.copy(alpha = .85f), r * 0.14f, Offset(c.x - r * .33f, c.y - r * .38f))
    }
}

/** Icono del panel del servidor (los mismos dibujos de screen.js), coloreado. */
@Composable
private fun SeIcon(res: Int, tint: Color, size: Dp = 24.dp, modifier: Modifier = Modifier) {
    Icon(painterResource(res), null, tint = tint, modifier = modifier.size(size))
}

@Composable
private fun Panel(modifier: Modifier = Modifier, padding: Dp = 14.dp, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalPal.current.panel).padding(padding), content = content)
}

@Composable
private fun ScreenHeader(icon: Int, title: String, action: (@Composable () -> Unit)? = null) {
    val pal = LocalPal.current
    Row(Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        SeIcon(icon, pal.text)
        Spacer(Modifier.width(12.dp))
        Text(title, color = pal.text, fontSize = 21.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        action?.invoke()
    }
}

@Composable
private fun BatteryGlyph(level: Int?, color: Color, modifier: Modifier = Modifier.size(width = 26.dp, height = 14.dp)) {
    Canvas(modifier) {
        val stroke = size.height * 0.11f
        val body = Size(size.width * 0.9f, size.height)
        drawRoundRect(color, Offset.Zero, body, CornerRadius(size.height * .22f), style = Stroke(stroke))
        drawRoundRect(color, Offset(body.width, size.height * .3f), Size(size.width * .1f, size.height * .4f), CornerRadius(2f))
        val fraction = ((level ?: 0).coerceIn(0, 100)) / 100f
        val pad = stroke * 1.8f
        drawRoundRect(color, Offset(pad, pad), Size((body.width - pad * 2) * fraction, size.height - pad * 2), CornerRadius(size.height * .1f))
    }
}

@Composable
private fun EventIcon(kind: EventKind, size: Dp = 26.dp) {
    when (kind) {
        EventKind.LOW_BATTERY -> BatteryGlyph(15, Yellow, Modifier.size(width = size, height = size * 0.55f))
        else -> {
            // los mismos iconos que el panel del servidor
            val (icon, tint) = when (kind) {
                EventKind.CHARGE_STARTED, EventKind.CHARGE_COMPLETE, EventKind.CHARGE_STOPPED -> R.drawable.se_bolt to Green
                EventKind.CLIMATE_ON, EventKind.CLIMATE_OFF -> R.drawable.se_keep to Color(0xFF56CCF2)
                EventKind.LOCKED -> R.drawable.se_lock to Blue
                EventKind.UNLOCKED -> R.drawable.se_unlock to Yellow
                EventKind.DOOR_OPEN, EventKind.TRUNK_OPEN -> R.drawable.se_carfront to Yellow
                EventKind.SENTRY_ON, EventKind.ALARM -> R.drawable.se_sentry to Red
                EventKind.SENTRY_OFF -> R.drawable.se_sentry to Color(0xFF9B9EA4)
                EventKind.LOCATION -> R.drawable.se_navarrow to Color(0xFFB0B3B8)
                EventKind.CAMERA -> R.drawable.se_camera to Red
                EventKind.CONNECTION, EventKind.SYSTEM_MSG -> R.drawable.se_server to Color(0xFF9B9EA4)
                EventKind.USE -> R.drawable.se_plug to Blue
                else -> R.drawable.se_carside to Red
            }
            SeIcon(icon, tint, size)
        }
    }
}

@Composable
private fun BottomNav(selected: String, onSelect: (String) -> Unit) {
    val pal = LocalPal.current
    Column(Modifier.fillMaxWidth().background(pal.nav)) {
        HorizontalDivider(color = pal.divider, thickness = 0.5.dp)
        Row(Modifier.fillMaxWidth().height(62.dp)) {
            Tabs.forEach { name ->
                val active = name == selected
                // los iconos del menú del servidor: Pantalla, Seguridad (avisos), Diario y Ajustes
                val icon = when (name) {
                    "Inicio" -> R.drawable.se_carside
                    "Alertas" -> R.drawable.se_shield
                    "Historial" -> R.drawable.se_chart
                    else -> R.drawable.se_gear
                }
                Column(
                    Modifier.weight(1f).fillMaxHeight().clickable { onSelect(name) },
                    horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                ) {
                    SeIcon(icon, if (active) Red else pal.muted)
                    Spacer(Modifier.height(3.dp))
                    Text(name, color = if (active) Red else pal.muted, fontSize = 11.sp)
                }
            }
        }
    }
}

// ---------- 1. Bienvenida / vincular ----------

@Composable
private fun WelcomeScreen(linking: Boolean, onLink: () -> Unit, onInfo: () -> Unit) {
    val pal = LocalPal.current
    Box(
        Modifier.fillMaxSize()
            .background(Color(0xFF050506))
            .background(Brush.radialGradient(listOf(Red.copy(alpha = .38f), Color.Transparent), Offset(540f, 330f), 900f))
    ) {
        Column(
            Modifier.fillMaxSize().systemBarsPadding().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(Modifier.height(28.dp))
            EyeLogo(120.dp)
            Brand(40)
            Spacer(Modifier.height(10.dp))
            Box(Modifier.fillMaxWidth().aspectRatio(1.9f)) {
                Image(painterResource(R.drawable.se_car_s), "Vehículo", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                Box(Modifier.fillMaxSize().background(Brush.verticalGradient(0f to Color(0xFF050506), .15f to Color.Transparent, .8f to Color.Transparent, 1f to Color(0xFF050506))))
                Box(Modifier.fillMaxSize().background(Brush.horizontalGradient(0f to Color(0xFF050506), .1f to Color.Transparent, .9f to Color.Transparent, 1f to Color(0xFF050506))))
            }
            Text(
                "Monitoriza tu Tesla y recibe\nalertas en tiempo real", color = Color.White, fontSize = 18.sp,
                textAlign = TextAlign.Center, lineHeight = 24.sp,
            )
            Spacer(Modifier.height(22.dp))
            Feature(R.drawable.se_bell, "Alertas de tu servidor", "Las mismas que configuras en SentryEye")
            Feature(R.drawable.se_bolt, "Carga y energía", "Inicio, fin y progreso de carga")
            Feature(R.drawable.se_stats, "Estado del coche", "Batería, autonomía, temperaturas y neumáticos")
            Spacer(Modifier.height(22.dp))
            Button(
                onClick = onLink, enabled = !linking,
                colors = ButtonDefaults.buttonColors(containerColor = Red, contentColor = Color.White, disabledContainerColor = Red.copy(alpha = .5f)),
                shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth().height(54.dp),
            ) {
                if (linking) CircularProgressIndicator(Modifier.size(22.dp), color = Color.White, strokeWidth = 2.dp)
                else Text("Conectar con SentryEye", fontSize = 17.sp, fontWeight = FontWeight.Medium)
            }
            Spacer(Modifier.height(14.dp))
            Row(Modifier.clip(RoundedCornerShape(8.dp)).clickable(onClick = onInfo).padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Info, null, tint = Color(0xFF9A9CA2), modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                Text("Más información", color = Color(0xFF9A9CA2), fontSize = 14.sp)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Feature(icon: Int, title: String, subtitle: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(42.dp).background(Red.copy(alpha = .14f), CircleShape), contentAlignment = Alignment.Center) {
            SeIcon(icon, Red)
        }
        Spacer(Modifier.width(14.dp))
        Column {
            Text(title, color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Medium)
            Text(subtitle, color = Color(0xFF9A9CA2), fontSize = 13.sp)
        }
    }
}

// ---------- 2. Inicio ----------

@Composable
private fun HomeScreen(
    s: VehicleSummary?, model: String, car: ImageBitmap?, serverUrl: String?, lastSync: Long, now: Long, error: String?, needsRelink: Boolean,
    refreshing: Boolean, lowBattery: Int, permsMissing: Boolean, onPerms: () -> Unit, onActivate: () -> Unit, onRefresh: () -> Unit, onRelink: () -> Unit, onInfo: () -> Unit, onUnlink: () -> Unit,
) {
    val pal = LocalPal.current
    var menu by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 4.dp)) {
            Box(Modifier.align(Alignment.CenterStart)) {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.Menu, "Menú", tint = pal.text) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Actualizar ahora") }, onClick = { menu = false; onRefresh() })
                    DropdownMenuItem(text = { Text("Más información") }, onClick = { menu = false; onInfo() })
                    DropdownMenuItem(text = { Text("Desconectar de SentryEye") }, onClick = { menu = false; onUnlink() })
                }
            }
            Brand(26, Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).size(48.dp), contentAlignment = Alignment.Center) {
                if (refreshing) CircularProgressIndicator(Modifier.size(20.dp), color = pal.text, strokeWidth = 2.dp)
                else IconButton(onClick = onRefresh) { Icon(Icons.Filled.Refresh, "Actualizar", tint = pal.text) }
            }
        }
        val driving = s != null && (s.state == "driving" || s.shiftState in setOf("D", "R", "N"))
        // se adapta a cualquier pantalla: en móviles una columna; en tablets y plegables abiertos, dos
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val wide = maxWidth >= 600.dp
            // el coche, integrado con la cabecera (sin recuadro), como en SentryAlert
            val car3d: @Composable () -> Unit = {
                // centrado, entero (sin recortar) y fundido con el fondo por los cuatro lados
                Box(Modifier.fillMaxWidth().padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
                    Box(Modifier.fillMaxWidth().aspectRatio(if (driving) 1.71f else 2.08f), contentAlignment = Alignment.Center) {
                        if (driving && serverUrl != null) DriveVideo(serverUrl, s?.speedKmh ?: 0.0, Modifier.fillMaxSize())
                        else CarPicture(car, Modifier.fillMaxSize())
                        Box(Modifier.fillMaxSize().background(Brush.verticalGradient(0f to pal.bg, .12f to Color.Transparent, .8f to Color.Transparent, 1f to pal.bg)))
                        Box(Modifier.fillMaxSize().background(Brush.horizontalGradient(0f to pal.bg, .08f to Color.Transparent, .92f to Color.Transparent, 1f to pal.bg)))
                    }
                }
            }
            val hero: @Composable () -> Unit = {
                if (permsMissing) {
                    Panel(Modifier.border(1.dp, Red, RoundedCornerShape(14.dp)).clickable(onClick = onPerms)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            SeIcon(R.drawable.se_bell, Red, 26.dp)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text("Faltan permisos para las alertas", color = pal.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                                Text("Toca para que salgan siempre, con la app cerrada y el móvil bloqueado", color = pal.muted, fontSize = 13.sp)
                            }
                            Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                }
                if (s?.telemetry == "deleted") {
                    // telemetría borrada para que el coche duerma: solo se activa si tú lo pides
                    Panel {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            SeIcon(R.drawable.se_clock, pal.muted)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Text("Telemetría en reposo", color = pal.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                                Text("El coche duerme y no envía datos. Actívala antes de conducir o de poner el Centinela.",
                                    color = pal.muted, fontSize = 13.sp)
                            }
                        }
                        Spacer(Modifier.height(10.dp))
                        Button(onClick = onActivate, colors = ButtonDefaults.buttonColors(containerColor = Red, contentColor = Color.White),
                            shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) { Text("Activar telemetría") }
                    }
                    Spacer(Modifier.height(10.dp))
                }
                if (error != null) {
                    Panel(Modifier.border(1.dp, Red.copy(alpha = .6f), RoundedCornerShape(14.dp))) {
                        Text(error, color = pal.text, fontSize = 14.sp)
                        if (needsRelink) TextButton(onClick = onRelink, contentPadding = PaddingValues(0.dp)) { Text("Vincular de nuevo", color = Red) }
                    }
                    Spacer(Modifier.height(10.dp))
                }
                Panel(padding = 20.dp) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(s?.name?.takeIf { it.isNotBlank() } ?: model, color = pal.text, fontSize = 26.sp, fontWeight = FontWeight.SemiBold,
                            maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                    }
                    val (status, color) = when {
                        s == null && refreshing -> "Conectando…" to pal.muted
                        s == null -> "Sin datos todavía" to pal.muted
                        driving -> ("En marcha" + (s.speedKmh?.let { " · ${it.toInt()} km/h" } ?: "")) to Green
                        s.state == "charging" -> "Cargando" to Green
                        s.state == "online" -> "Conectado" to Green
                        s.state == "asleep" -> "En reposo" to Yellow
                        s.state == "offline" -> "Sin conexión" to Red
                        else -> s.state to pal.muted
                    }
                    val ref = s?.let { if (!it.live && it.dataTimestamp != null) it.dataTimestamp else null } ?: lastSync
                    Text(status + (if (s != null && ref > 0 && !driving) " · ${relative(ref, now)}" else ""), color = color, fontSize = 15.sp)
                    Spacer(Modifier.height(18.dp))
                    // batería a la izquierda y los km a la derecha del todo
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom) {
                        BatteryGlyph(s?.batteryLevel, pal.text, Modifier.padding(bottom = 8.dp).size(width = 28.dp, height = 15.dp))
                        Spacer(Modifier.width(12.dp))
                        Text(s?.batteryLevel?.let { "$it %" } ?: "-- %", color = pal.text, fontSize = 30.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Column(horizontalAlignment = Alignment.End) {
                            Text(s?.rangeKm?.let { "$it km" } ?: "-- km", color = pal.text, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                            Text("de autonomía", color = pal.muted, fontSize = 13.sp)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    val level = (s?.batteryLevel ?: 0) / 100f
                    val barColor = if ((s?.batteryLevel ?: 100) < lowBattery) Yellow else Green
                    Box(Modifier.fillMaxWidth().height(7.dp).clip(RoundedCornerShape(4.dp)).background(pal.chip)) {
                        Box(Modifier.fillMaxWidth(level).fillMaxHeight().clip(RoundedCornerShape(4.dp)).background(barColor))
                    }
                }
            }
            val tiles: @Composable () -> Unit = {
                Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    val (cTitle, cSub) = chargeText(s)
                    Tile(Modifier.weight(1f).fillMaxHeight(), {
                        SeIcon(R.drawable.se_bolt, if (s?.isCharging == true) Green else pal.muted, 30.dp)
                    }, cTitle, cSub)
                    val lockTitle = when (s?.locked) { true -> "Bloqueado"; false -> "Desbloqueado"; null -> "--" }
                    val lockSub = when (s?.doorsOpen) { true -> "Puertas abiertas"; false -> "Puertas cerradas"; null -> "Sin datos" }
                    Tile(Modifier.weight(1f).fillMaxHeight(), {
                        SeIcon(if (s?.locked == false) R.drawable.se_unlock else R.drawable.se_lock, if (s?.locked == false) Yellow else pal.muted, 28.dp)
                    }, lockTitle, lockSub)
                }
                Spacer(Modifier.height(10.dp))
                Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    // interior y exterior en el mismo recuadro
                    Column(Modifier.weight(1f).fillMaxHeight().clip(RoundedCornerShape(14.dp)).background(pal.panel).padding(16.dp)) {
                        SeIcon(R.drawable.se_keep, pal.text, 28.dp)
                        Spacer(Modifier.height(12.dp))
                        Row {
                            Column(Modifier.weight(1f)) {
                                Text(s?.insideTemp?.let { String.format(ES_LOCALE, "%.1f °C", it) } ?: "-- °C", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, maxLines = 1)
                                Text("Interior", color = pal.muted, fontSize = 13.sp)
                            }
                            Column(Modifier.weight(1f), horizontalAlignment = Alignment.End) {
                                Text(s?.outsideTemp?.let { String.format(ES_LOCALE, "%.1f °C", it) } ?: "-- °C", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, maxLines = 1)
                                Text("Exterior", color = pal.muted, fontSize = 13.sp)
                            }
                        }
                    }
                    Tile(Modifier.weight(1f).fillMaxHeight(), { SentryIcon(s?.sentryMode == true, 30.dp) },
                        s?.sentryLabel ?: when (s?.sentryMode) { true -> "Activado"; false -> "Desactivado"; null -> "--" }, "Centinela")
                }
                Spacer(Modifier.height(10.dp))
                // presión: los valores en las cuatro esquinas y el coche en el centro
                Panel(padding = 20.dp) {
                    Text("Presión de neumáticos", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                    Spacer(Modifier.height(14.dp))
                    val t = s?.tpms ?: emptyList()
                    fun p(i: Int) = t.getOrNull(i)?.let { String.format(ES_LOCALE, "%.1f bar", it) } ?: "-- bar"
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            TyreCell(Modifier, "Delantera izq.", p(0), Alignment.Start)
                            Spacer(Modifier.height(22.dp))
                            TyreCell(Modifier, "Trasera izq.", p(2), Alignment.Start)
                        }
                        Image(painterResource(R.drawable.ic_car_front), null, Modifier.padding(horizontal = 8.dp).width(76.dp).aspectRatio(1.46f),
                            colorFilter = ColorFilter.tint(Color(0xFF6E7076)))
                        Column(Modifier.weight(1f), horizontalAlignment = Alignment.End) {
                            TyreCell(Modifier, "Delantera dcha.", p(1), Alignment.End)
                            Spacer(Modifier.height(22.dp))
                            TyreCell(Modifier, "Trasera dcha.", p(3), Alignment.End)
                        }
                    }
                }
            }
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 14.dp)) {
                if (wide) {
                    Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        Column(Modifier.weight(1.1f)) { car3d(); hero() }
                        Column(Modifier.weight(1f).padding(top = 12.dp)) { tiles() }
                    }
                } else {
                    car3d()
                    hero()
                    Spacer(Modifier.height(10.dp))
                    tiles()
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }
}

/** El coche de «Pantalla» del panel (modelo, imagen y color del servidor). */
@Composable
private fun CarPicture(car: ImageBitmap?, modifier: Modifier) {
    if (car != null) Image(car, "Tu coche", modifier, contentScale = ContentScale.Fit)
    else Image(painterResource(R.drawable.se_car_s), "Tu coche", modifier, contentScale = ContentScale.Fit)
}

/** En marcha: el mismo vídeo del coche moviéndose que la pantalla simple (/static/drive.mp4); más rápido con más velocidad. */
@Composable
private fun DriveVideo(serverUrl: String, speedKmh: Double, modifier: Modifier) {
    val rate = (speedKmh / 50.0).coerceIn(.35, 2.5).toFloat()
    AndroidView(
        factory = { ctx ->
            VideoView(ctx).apply {
                setVideoURI(Uri.parse("$serverUrl/static/drive.mp4?v=1"))
                setOnPreparedListener { mp ->
                    mp.isLooping = true
                    mp.setVolume(0f, 0f)
                    runCatching { mp.playbackParams = PlaybackParams().setSpeed(rate) }
                    tag = mp
                    start()
                }
                setOnErrorListener { _, _, _ -> true }
            }
        },
        update = { v -> (v.tag as? android.media.MediaPlayer)?.let { mp -> runCatching { if (mp.isPlaying) mp.playbackParams = PlaybackParams().setSpeed(rate) } } },
        modifier = modifier.clip(RoundedCornerShape(10.dp)),
    )
}

/** El mismo icono de Centinela que Controles en el panel web (anillo y punto rojo si está activo). */
@Composable
private fun SentryIcon(on: Boolean, size: Dp) {
    val pal = LocalPal.current
    Box(Modifier.size(size)) {
        Image(painterResource(R.drawable.ic_sentry_ring), "Centinela", Modifier.fillMaxSize(), colorFilter = ColorFilter.tint(if (on) Color(0xFFF0414B) else pal.text))
        Image(painterResource(R.drawable.ic_sentry_dot), null, Modifier.fillMaxSize(), colorFilter = ColorFilter.tint(if (on) Color(0xFFF0414B) else pal.text))
    }
}

private fun chargeText(s: VehicleSummary?): Pair<String, String> = when (s?.chargingState) {
    null -> (if (s == null) "--" else "Sin carga") to (if (s == null) "Sin datos" else "En reposo")
    "Charging", "Starting" -> "Cargando" + (s.chargePowerKw?.takeIf { it > 0 }?.let { String.format(ES_LOCALE, " · %.0f kW", it) } ?: "") to (s.minutesToFull?.takeIf { it > 0 }?.let { m -> if (m >= 60) "${m / 60} h ${m % 60} min restantes" else "$m min restantes" } ?: "Hasta ${s.chargeLimit ?: 100} %")
    "Complete" -> "Carga completa" to "Límite ${s.chargeLimit ?: 100} %"
    "Stopped" -> "Carga detenida" to "Cable conectado"
    else -> "Sin carga" to "En reposo"
}

private fun issueOf(s: VehicleSummary?, lowBattery: Int): String? = when {
    s == null -> null
    s.doorsOpen == true -> "Puerta abierta"
    s.trunkOpen == true || s.frunkOpen == true -> "Maletero abierto"
    s.windowsOpen == true -> "Ventanilla abierta"
    s.locked == false && (s.shiftState == null || s.shiftState == "P") -> "Sin bloquear"
    (s.batteryLevel ?: 100) < lowBattery -> "Batería baja"
    else -> null
}

@Composable
private fun TyreCell(modifier: Modifier, label: String, value: String, align: Alignment.Horizontal = Alignment.Start) {
    val pal = LocalPal.current
    Column(modifier, horizontalAlignment = align) {
        Text(value, color = pal.text, fontSize = 20.sp, fontWeight = FontWeight.Medium)
        Text(label, color = pal.muted, fontSize = 13.sp)
    }
}

@Composable
private fun Tile(modifier: Modifier, icon: @Composable () -> Unit, title: String, subtitle: String) {
    val pal = LocalPal.current
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(pal.panel).padding(16.dp)) {
        icon()
        Spacer(Modifier.height(14.dp))
        Text(title, color = pal.text, fontSize = 20.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(2.dp))
        Text(subtitle, color = pal.muted, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

// ---------- 3. Alertas ----------

@Composable
private fun AlertsScreen(events: List<VehicleEvent>, now: Long, car: ImageBitmap?, onClear: () -> Unit, onDelete: (VehicleEvent) -> Unit) {
    var confirmAll by remember { mutableStateOf(false) }
    if (confirmAll) AlertDialog(
        onDismissRequest = { confirmAll = false },
        title = { Text("Borrar todas las alertas") },
        text = { Text("Se borrarán en la app y también en tu servidor SentryEye (panel web y otros móviles).") },
        confirmButton = { TextButton(onClick = { confirmAll = false; onClear() }) { Text("Borrar", color = Red) } },
        dismissButton = { TextButton(onClick = { confirmAll = false }) { Text("Cancelar") } },
    )
    val pal = LocalPal.current
    var filter by remember { mutableStateOf<EventCategory?>(null) }
    var menu by remember { mutableStateOf(false) }
    var detail by remember { mutableStateOf<VehicleEvent?>(null) }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(R.drawable.se_shield, "Alertas") {
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "Más", tint = pal.text) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Borrar alertas") }, onClick = { menu = false; confirmAll = true })
                }
            }
        }
        // arriba, el coche (el mismo de Controles)
        CarPicture(car, Modifier.fillMaxWidth().heightIn(max = 170.dp).aspectRatio(2.6f).padding(horizontal = 14.dp))
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pill("Todas", filter == null) { filter = null }
            EventCategory.entries.forEach { c -> Pill(c.label, filter == c) { filter = c } }
        }
        val shown = events.filter { filter == null || it.kind.category == filter }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (shown.isEmpty()) item {
                Panel { Text("Todavía no hay alertas. Los avisos que detecte tu servidor SentryEye aparecerán aquí.", color = pal.muted, fontSize = 14.sp) }
            }
            groupByDay(shown, now).forEach { (day, list) ->
                item { Text(day, color = pal.muted, fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp, bottom = 2.dp)) }
                items(list, key = { it.id }) { e ->
                    Row(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(pal.panel).clickable { detail = e }.padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(Modifier.width(36.dp), contentAlignment = Alignment.Center) { EventIcon(e.kind, 28.dp) }
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(e.title, color = pal.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                            Text(e.description, color = pal.muted, fontSize = 13.sp)
                            Text(time(e.time), color = pal.muted, fontSize = 13.sp)
                        }
                        Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                    }
                }
            }
        }
    }
    detail?.let { e ->
        AlertDialog(
            onDismissRequest = { detail = null },
            confirmButton = { TextButton(onClick = { detail = null }) { Text("Cerrar", color = Red) } },
            dismissButton = { TextButton(onClick = { detail = null; onDelete(e) }) { Text("Borrar") } },
            icon = { EventIcon(e.kind, 32.dp) },
            title = { Text(e.title) },
            text = { Text("${e.description}\n\n${SimpleDateFormat("EEEE d 'de' MMMM, HH:mm", ES_LOCALE).format(Date(e.time))}\nCategoría: ${e.kind.category.label}") },
        )
    }
}

@Composable
private fun Pill(label: String, selected: Boolean, onClick: () -> Unit) {
    val pal = LocalPal.current
    Box(
        Modifier.clip(RoundedCornerShape(50)).background(if (selected) Red else pal.chip).clickable(onClick = onClick).padding(horizontal = 14.dp, vertical = 8.dp)
    ) { Text(label, color = if (selected) Color.White else pal.text, fontSize = 13.sp, fontWeight = FontWeight.Medium) }
}

// ---------- 4. Historial ----------

@Composable
private fun HistoryScreen(events: List<VehicleEvent>, now: Long) {
    val pal = LocalPal.current
    val context = LocalContext.current
    var filter by remember { mutableStateOf<EventCategory?>(null) }
    var menu by remember { mutableStateOf(false) }
    val shown = events.filter { filter == null || it.kind.category == filter }
    val export = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { uri ->
        if (uri != null) runCatching {
            context.contentResolver.openOutputStream(uri)?.bufferedWriter()?.use { it.write(toCsv(shown)) }
        }.onSuccess { Toast.makeText(context, "Historial exportado", Toast.LENGTH_SHORT).show() }
            .onFailure { Toast.makeText(context, "No se pudo exportar el historial", Toast.LENGTH_LONG).show() }
    }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(R.drawable.se_chart, "Historial") {
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.FilterList, "Filtrar", tint = if (filter != null) Red else pal.text) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Todos los eventos") }, onClick = { filter = null; menu = false })
                    EventCategory.entries.forEach { c -> DropdownMenuItem(text = { Text(c.label) }, onClick = { filter = c; menu = false }) }
                }
            }
        }
        LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 14.dp, vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Text("Eventos recientes", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(vertical = 6.dp)) }
            if (shown.isEmpty()) item { Panel { Text("Todavía no hay eventos registrados.", color = pal.muted, fontSize = 14.sp) } }
            groupByDay(shown, now).forEach { (day, list) ->
                item {
                    Text(day, color = pal.muted, fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp, bottom = 4.dp))
                    Panel(padding = 6.dp) {
                        list.forEach { e ->
                            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                                Box(Modifier.width(30.dp), contentAlignment = Alignment.Center) { EventIcon(e.kind, 22.dp) }
                                Spacer(Modifier.width(12.dp))
                                Text(e.title, color = pal.text, fontSize = 15.sp, modifier = Modifier.weight(1f))
                                Text(time(e.time), color = pal.text, fontSize = 14.sp)
                            }
                        }
                    }
                }
            }
        }
        OutlinedButton(
            onClick = { export.launch("sentryeye-historial-${SimpleDateFormat("yyyyMMdd", ES_LOCALE).format(Date(now))}.csv") },
            enabled = shown.isNotEmpty(),
            shape = RoundedCornerShape(12.dp),
            border = androidx.compose.foundation.BorderStroke(1.dp, pal.muted.copy(alpha = .6f)),
            modifier = Modifier.fillMaxWidth().padding(14.dp).height(50.dp),
        ) {
            Icon(Icons.Filled.Download, null, tint = pal.text, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(10.dp))
            Text("Exportar historial (CSV)", color = pal.text, fontSize = 15.sp)
        }
    }
}

private fun toCsv(events: List<VehicleEvent>): String {
    val date = SimpleDateFormat("yyyy-MM-dd", ES_LOCALE)
    val hour = SimpleDateFormat("HH:mm:ss", ES_LOCALE)
    fun q(v: String) = "\"" + v.replace("\"", "\"\"") + "\""
    return buildString {
        append("fecha,hora,categoria,evento,descripcion\n")
        events.sortedByDescending { it.time }.forEach { e ->
            append(listOf(date.format(Date(e.time)), hour.format(Date(e.time)), e.kind.category.label, e.title, e.description).joinToString(",") { q(it) }).append('\n')
        }
    }
}

// ---------- 5. Ajustes ----------

@Composable
private fun SettingsScreen(
    car: ImageBitmap?, carColor: String, carModel: String, onColor: (String) -> Unit,
    callAlerts: Boolean, onCallAlerts: (Boolean) -> Unit, permsOk: Boolean, onPerms: () -> Unit,
    theme: String, onTheme: (String) -> Unit, connected: Boolean, onRelink: () -> Unit, onUnlink: () -> Unit,
    server: ServerSettings?, onRange: (String) -> Unit, onRoute: (String, String, Boolean) -> Unit,
) {
    val pal = LocalPal.current
    val context = LocalContext.current
    var accountDialog by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(R.drawable.se_gear, "Ajustes")
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 14.dp)) {
            Text("Personalización", color = pal.muted, fontSize = 15.sp, modifier = Modifier.padding(bottom = 8.dp))
            Panel {
                Text("Vehículo", color = pal.text, fontSize = 15.sp)
                Text("$carModel · el mismo coche que Pantalla en el panel web", color = pal.muted, fontSize = 13.sp)
                CarPicture(car, Modifier.fillMaxWidth().aspectRatio(2.08f).padding(vertical = 6.dp))
                Text("Color del vehículo", color = pal.text, fontSize = 15.sp)
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    // si en el panel se eligió un color a medida, también sale aquí (marcado)
                    val custom = carColor.isNotEmpty() && CarStyle.COLORS.none { it.first == carColor }
                    (if (custom) CarStyle.COLORS + (carColor to "A medida") else CarStyle.COLORS).forEach { (hex, name) ->
                        val selected = hex == carColor
                        Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.width(54.dp).clickable { onColor(hex) }) {
                            Box(
                                Modifier.size(34.dp).clip(CircleShape)
                                    .background(
                                        if (hex.isEmpty()) Brush.linearGradient(listOf(Color(0xFFC8102E), Color(0xFF6E0006)))
                                        else Brush.linearGradient(listOf(Color(android.graphics.Color.parseColor(hex)), Color(android.graphics.Color.parseColor(hex))))
                                    )
                                    .border(if (selected) 2.dp else 1.dp, if (selected) Red else pal.divider, CircleShape),
                                contentAlignment = Alignment.Center,
                            ) {
                                if (selected) Icon(Icons.Filled.Check, null, tint = Color.White, modifier = Modifier.size(16.dp))
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(name, color = if (selected) pal.text else pal.muted, fontSize = 11.sp, maxLines = 1)
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
                Text("Tema de la app", color = pal.text, fontSize = 15.sp)
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    ThemeOption("Oscuro", theme == "dark", Brush.linearGradient(listOf(Color(0xFF1B1C1F), Color(0xFF050506)))) { onTheme("dark") }
                    ThemeOption("Claro", theme == "light", Brush.linearGradient(listOf(Color.White, Color(0xFFD9DADD)))) { onTheme("light") }
                    ThemeOption("Automático", theme == "auto", Brush.linearGradient(0f to Color(0xFF1446A0), .5f to Color(0xFF1446A0), .5f to Color(0xFF0B0C0E), 1f to Color(0xFF0B0C0E))) { onTheme("auto") }
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("Servidor SentryEye", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 8.dp))
            Panel(Modifier.clickable { accountDialog = true }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    SeIcon(R.drawable.se_carside, Red, 34.dp)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(if (connected) "Conectada" else "Token no válido", color = pal.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                        Text(if (connected) "Recibiendo datos de tu servidor" else "Toca para volver a vincular", color = if (connected) Green else Yellow, fontSize = 13.sp)
                    }
                    Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("Alertas con la app cerrada", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 8.dp))
            Panel(padding = 6.dp) {
                AlertToggle({ Icon(Icons.Filled.PhoneInTalk, null, tint = pal.text, modifier = Modifier.size(20.dp)) },
                    "Alarmas como una llamada", callAlerts) { onCallAlerts(it) }
                Text("Intrusiones, alarma y Centinela salen a pantalla completa con sonido de alarma, aunque el móvil esté bloqueado.",
                    color = pal.muted, fontSize = 13.sp, modifier = Modifier.padding(start = 44.dp, end = 8.dp, bottom = 8.dp))
                Row(Modifier.fillMaxWidth().clickable(onClick = onPerms).padding(horizontal = 8.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(if (permsOk) Icons.Filled.CheckCircle else Icons.Filled.Warning, null, tint = if (permsOk) Green else Red, modifier = Modifier.size(22.dp))
                    Spacer(Modifier.width(12.dp))
                    Text(if (permsOk) "Permisos concedidos" else "Faltan permisos", color = pal.text, fontSize = 15.sp, modifier = Modifier.weight(1f))
                    Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                }
                TextButton(onClick = {
                    val now = System.currentTimeMillis()
                    Notifier.show(context, VehicleEvent(now, EventKind.ALARM, "Prueba de alarma", "Así saldrá una alarma de tu coche con el móvil bloqueado.", now), urgent = true)
                }, modifier = Modifier.padding(start = 4.dp)) { Text("Probar la alarma", color = Red) }
            }
            Spacer(Modifier.height(18.dp))
            Text("Autonomía", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 8.dp))
            Panel {
                Text("Cómo se calculan los km (igual que en Ajustes del servidor)", color = pal.muted, fontSize = 13.sp)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Pill("Típica", server?.rangeMode != "rated") { onRange("typical") }
                    Pill("Nominal", server?.rangeMode == "rated") { onRange("rated") }
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("Alertas", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 2.dp))
            Text("Se guardan en tu servidor: lo que cambies aquí o en el panel web se ve en los dos.", color = pal.muted, fontSize = 13.sp, modifier = Modifier.padding(bottom = 8.dp))
            if (server == null) Panel { Text("Cargando las alertas del servidor…", color = pal.muted, fontSize = 14.sp) }
            else server.alerts.groupBy { it.group }.forEach { (group, list) ->
                Text(group, color = pal.muted, fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp, bottom = 6.dp))
                Panel(padding = 12.dp) {
                    list.forEachIndexed { idx, a ->
                        if (idx > 0) HorizontalDivider(color = pal.divider, thickness = 0.5.dp, modifier = Modifier.padding(vertical = 8.dp))
                        Text(a.name, color = pal.text, fontSize = 15.sp)
                        Spacer(Modifier.height(6.dp))
                        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            server.channels.forEach { (key, name) ->
                                val on = a.channels[key] == true
                                Pill(name, on) { onRoute(a.key, key, !on) }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
            }
            TextButton(onClick = {
                Notifier.show(context, VehicleEvent(System.currentTimeMillis(), EventKind.LOCKED, "Notificación de prueba", "Así verás las alertas de tu Tesla.", System.currentTimeMillis()))
            }) { Text("Enviar notificación de prueba", color = pal.muted, fontSize = 13.sp) }
            Spacer(Modifier.height(16.dp))
        }
    }
    if (accountDialog) AlertDialog(
        onDismissRequest = { accountDialog = false },
        title = { Text("Servidor SentryEye") },
        text = { Text(if (connected) "La app recibe los datos y avisos de tu servidor SentryEye. Puedes cambiar el servidor o el token, o desconectar este teléfono." else "El servidor ha rechazado el token (quizá se regeneró en SentryEye). Vuelve a vincular la app.") },
        confirmButton = { TextButton(onClick = { accountDialog = false; onRelink() }) { Text("Cambiar servidor o token", color = Red) } },
        dismissButton = { TextButton(onClick = { accountDialog = false; onUnlink() }) { Text("Desconectar") } },
    )
}

@Composable
private fun ThemeOption(label: String, selected: Boolean, brush: Brush, onClick: () -> Unit) {
    val pal = LocalPal.current
    Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.clickable(onClick = onClick)) {
        Box(
            Modifier.size(width = 76.dp, height = 48.dp).clip(RoundedCornerShape(8.dp)).background(brush)
                .border(if (selected) 2.dp else 1.dp, if (selected) Red else pal.divider, RoundedCornerShape(8.dp))
        ) {
            Canvas(Modifier.fillMaxSize()) {
                val p = Path().apply { moveTo(size.width * .55f, 0f); lineTo(size.width, 0f); lineTo(size.width, size.height * .2f); lineTo(size.width * .35f, size.height); lineTo(0f, size.height); close() }
                drawPath(p, Color.White.copy(alpha = .06f))
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(label, color = pal.text, fontSize = 13.sp)
    }
}

@Composable
private fun AlertToggle(icon: @Composable () -> Unit, label: String, checked: Boolean, onLabel: (() -> Unit)? = null, onChange: (Boolean) -> Unit) {
    val pal = LocalPal.current
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.width(26.dp), contentAlignment = Alignment.Center) { icon() }
        Spacer(Modifier.width(10.dp))
        Text(label, color = pal.text, fontSize = 15.sp, modifier = Modifier.weight(1f).then(if (onLabel != null) Modifier.clickable(onClick = onLabel) else Modifier))
        Switch(
            checked, onChange,
            colors = SwitchDefaults.colors(checkedThumbColor = Color.White, checkedTrackColor = Red, checkedBorderColor = Red, uncheckedTrackColor = pal.chip),
        )
    }
}

// ---------- Info ----------

@Composable
private fun InfoDialog(onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Entendido", color = Red) } },
        title = { Text("Cómo funciona SentryEye") },
        text = {
            Text(
                "Esta app se conecta a tu propio servidor SentryEye, que recibe la telemetría de tu Tesla en tiempo real.\n\n" +
                    "1. En el panel web de SentryEye, ve a Servidor → «Vincular la app» y abre en este móvil el enlace «Vincular la app nativa».\n" +
                    "2. O pulsa «Conectar con SentryEye» y escribe la dirección del servidor y el token de la app.\n\n" +
                    "Los avisos llegan al instante aunque cierres la app: SentryEye se queda conectado a tu servidor (verás una notificación fija «SentryEye vigilando»). " +
                    "Las alertas y la autonomía se configuran igual aquí que en el panel web. Ningún dato pasa por servidores de terceros."
            )
        },
    )
}

// ---------- Time helpers ----------

private fun relative(time: Long, now: Long): String {
    val minutes = ((now - time) / 60_000).coerceAtLeast(0)
    return when {
        minutes < 1 -> "Ahora mismo"
        minutes < 60 -> "Hace $minutes min"
        minutes < 24 * 60 -> "Hace ${minutes / 60} h"
        else -> SimpleDateFormat("d MMM, HH:mm", ES_LOCALE).format(Date(time))
    }
}

private fun time(t: Long) = SimpleDateFormat("HH:mm", ES_LOCALE).format(Date(t))

private fun groupByDay(events: List<VehicleEvent>, now: Long): List<Pair<String, List<VehicleEvent>>> {
    fun dayKey(t: Long) = Calendar.getInstance().apply { timeInMillis = t }.let { it.get(Calendar.YEAR) * 1000 + it.get(Calendar.DAY_OF_YEAR) }
    val today = dayKey(now)
    val yesterday = dayKey(now - 86_400_000)
    return events.sortedByDescending { it.time }.groupBy { dayKey(it.time) }.map { (key, list) ->
        val label = when (key) {
            today -> "Hoy"
            yesterday -> "Ayer"
            else -> SimpleDateFormat("EEEE d 'de' MMMM", ES_LOCALE).format(Date(list.first().time)).replaceFirstChar { it.uppercase() }
        }
        label to list
    }
}


@Composable
private fun PairDialog(
    url: String, onUrl: (String) -> Unit, token: String, onToken: (String) -> Unit,
    busy: Boolean, onConnect: () -> Unit, onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Conectar con SentryEye") },
        text = {
            Column {
                Text("Los datos están en SentryEye → Servidor → «Vincular la app».", fontSize = 13.sp)
                Spacer(Modifier.height(12.dp))
                OutlinedTextField(url, onUrl, label = { Text("Dirección del servidor") }, placeholder = { Text("https://tu-dominio.com o 192.168.1.50:8787") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(token, onToken, label = { Text("Token de la app") }, singleLine = true,
                    visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            TextButton(onClick = onConnect, enabled = !busy && url.isNotBlank() && token.isNotBlank()) {
                if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("Conectar", color = Red)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar") } },
    )
}


@Composable
private fun PermsDialog(items: List<Permissions.Item>, onOpen: (String) -> Unit, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Para que las alertas salgan siempre") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text("Con la app cerrada y el móvil bloqueado, SentryEye necesita estos permisos:", fontSize = 14.sp)
                Spacer(Modifier.height(10.dp))
                items.forEach { it ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(if (it.ok) Icons.Filled.CheckCircle else Icons.Filled.Warning, null,
                            tint = if (it.ok) Green else if (it.required) Red else Yellow, modifier = Modifier.size(22.dp))
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text(it.title + if (it.required) "" else " (recomendado)", fontSize = 15.sp, fontWeight = FontWeight.Medium)
                            Text(it.why, fontSize = 12.sp)
                        }
                        if (!it.ok) TextButton(onClick = { onOpen(it.key) }) { Text("Activar", color = Red) }
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text("En Xiaomi, Huawei, Oppo o Samsung activa también el «Inicio automático» / «Sin restricciones» de SentryEye en los ajustes del móvil.", fontSize = 12.sp)
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Hecho", color = Red) } },
    )
}
