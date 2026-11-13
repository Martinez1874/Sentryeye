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
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import android.graphics.drawable.GradientDrawable
import org.osmdroid.config.Configuration
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.BoundingBox
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.CustomZoomButtonsController
import org.osmdroid.views.MapView
import org.osmdroid.views.overlay.Marker
import org.osmdroid.views.overlay.Polyline
import org.osmdroid.views.overlay.TilesOverlay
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
import androidx.compose.ui.text.font.FontWeight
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

// ---------- Colours (taken from the reference design) ----------

private val Red = Color(0xFFE82127)
private val Green = Color(0xFF34C759)
private val Blue = Color(0xFF2F80ED)
private val Yellow = Color(0xFFF5C518)

data class Palette(
    val bg: Color, val panel: Color, val chip: Color, val text: Color, val muted: Color,
    val divider: Color, val nav: Color, val dark: Boolean,
)

private val DarkPalette = Palette(
    bg = Color(0xFF070708), panel = Color(0xFF16171A), chip = Color(0xFF26272B), text = Color.White,
    muted = Color(0xFF9A9CA2), divider = Color(0xFF26272B), nav = Color(0xFF18191B), dark = true,
)
private val LightPalette = Palette(
    bg = Color(0xFFF2F3F5), panel = Color.White, chip = Color(0xFFE4E5E8), text = Color(0xFF111214),
    muted = Color(0xFF63666C), divider = Color(0xFFE1E2E5), nav = Color.White, dark = false,
)
private val LocalPal = staticCompositionLocalOf { DarkPalette }

private val Paints = listOf(
    "red" to Color(0xFFC8102E), "white" to Color(0xFFF2F2F2), "gray" to Color(0xFF6E7176),
    "black" to Color(0xFF0E0E10), "blue" to Color(0xFF1446A0), "silver" to Color(0xFFB4B8BE),
)

private fun carImage(paint: String) = when (paint) {
    "white" -> R.drawable.car_white
    "gray" -> R.drawable.car_gray
    "black" -> R.drawable.car_black
    "blue" -> R.drawable.car_blue
    "silver" -> R.drawable.car_silver
    else -> R.drawable.car_red
}

private val Tabs = listOf("Inicio", "Alertas", "Historial", "Ajustes")

/** Accent used for the selected tab: the colour of the car (kept visible on the dark bar). */
private fun paintAccent(paint: String) = when (paint) {
    "white" -> Color(0xFFF2F2F2)
    "gray" -> Color(0xFFA4A7AC)
    "black" -> Color(0xFFC9CCD1)
    "blue" -> Color(0xFF3D7BFF)
    "silver" -> Color(0xFFD3D6DA)
    else -> Red
}

class MainActivity : ComponentActivity() {
    private var oauthResult by mutableStateOf<Uri?>(null)
    private var requestedTab by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        Notifier.createChannel(this)
        Configuration.getInstance().apply {
            load(applicationContext, getSharedPreferences("osmdroid", MODE_PRIVATE))
            userAgentValue = "CentryAlert/$packageName"
            osmdroidBasePath = filesDir
            osmdroidTileCache = java.io.File(cacheDir, "osm-tiles")
        }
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
        if (intent?.data?.scheme == "sentryalert") oauthResult = intent.data
        intent?.getStringExtra("open_tab")?.let { requestedTab = it }
    }
}

// ---------- App state ----------

@Composable
fun CentryAlertApp(oauthResult: Uri?, onOAuthHandled: () -> Unit, requestedTab: String?, onTabHandled: () -> Unit) {
    val context = LocalContext.current
    val store = remember { Store(context) }
    val scope = rememberCoroutineScope()

    var linked by remember { mutableStateOf(store.linked) }
    var summary by remember { mutableStateOf(store.snapshot) }
    var events by remember { mutableStateOf(store.events) }
    var lastSync by remember { mutableLongStateOf(store.lastSync) }
    var error by remember { mutableStateOf<String?>(null) }
    var needsRelink by remember { mutableStateOf(false) }
    var refreshing by remember { mutableStateOf(false) }
    var linking by remember { mutableStateOf(false) }
    val pager = rememberPagerState { Tabs.size }
    fun goTo(name: String) { scope.launch { pager.animateScrollToPage(Tabs.indexOf(name).coerceAtLeast(0)) } }
    var paint by remember { mutableStateOf(store.paint) }
    var theme by remember { mutableStateOf(store.theme) }
    var model by remember { mutableStateOf(store.model) }
    var lowBattery by remember { mutableIntStateOf(store.lowBattery) }
    var alertToggles by remember { mutableStateOf(EventKind.entries.associateWith { store.alertEnabled(it) }) }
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
                val s = VehicleSync.run(context, force)
                summary = s
                if (store.modelFromCar) { model = s.model; store.model = s.model }
                events = store.events
                lastSync = store.lastSync
                linked = true
                error = null
                needsRelink = false
            } catch (e: Exception) {
                val code = (e as? DeviceAuth.ApiException)?.code
                when (code) {
                    "tesla_not_linked", "device_auth_required" -> { linked = false; store.linked = false; SyncWorker.cancel(context) }
                    "tesla_reauth_required", "tesla_scope_missing" -> needsRelink = true
                }
                error = DeviceAuth.describeError(e)
            } finally {
                refreshing = false
            }
        }
    }

    fun startLink() {
        if (linking) return
        scope.launch {
            linking = true
            try {
                val url = withContext(Dispatchers.IO) { DeviceAuth.startTeslaAuthorization(context) }
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
            } catch (e: Exception) {
                Toast.makeText(context, e.message ?: "No se pudo iniciar la conexión con Tesla", Toast.LENGTH_LONG).show()
            } finally {
                linking = false
            }
        }
    }

    fun unlink() {
        scope.launch {
            runCatching { withContext(Dispatchers.IO) { DeviceAuth.unlinkTesla(context) } }
            SyncWorker.cancel(context)
            store.linked = false
            store.clearVehicleData()
            LocationTrack(context).clear()
            linked = false; summary = null; events = emptyList(); lastSync = 0; error = null; goTo("Inicio")
        }
    }

    // Auto-connect as soon as Tesla redirects back after the owner authorizes.
    LaunchedEffect(oauthResult) {
        val uri = oauthResult ?: return@LaunchedEffect
        if (uri.getQueryParameter("result") == "success") {
            store.linked = true
            linked = true
            goTo("Inicio")
            SyncWorker.schedule(context)
            askNotificationPermission()
            Toast.makeText(context, "Cuenta Tesla vinculada. Conectando con tu vehículo…", Toast.LENGTH_SHORT).show()
            refresh(force = true)
        } else {
            val reason = uri.getQueryParameter("reason")
            Toast.makeText(context, "No se pudo vincular la cuenta Tesla" + (reason?.let { " ($it)" } ?: ""), Toast.LENGTH_LONG).show()
        }
        onOAuthHandled()
    }
    LaunchedEffect(requestedTab) { requestedTab?.let { if (it in Tabs) goTo(it); onTabHandled() } }
    LaunchedEffect(Unit) {
        if (linked) { SyncWorker.schedule(context); refresh(force = false) }
        while (true) { delay(30_000); now = System.currentTimeMillis() }
    }

    val pal = when (theme) { "light" -> LightPalette; "auto" -> if (isSystemInDarkTheme()) DarkPalette else LightPalette; else -> DarkPalette }
    CompositionLocalProvider(LocalPal provides pal) {
        MaterialTheme(colorScheme = if (pal.dark) darkColorScheme(primary = Red) else lightColorScheme(primary = Red)) {
            Box(Modifier.fillMaxSize().background(pal.bg)) {
                if (!linked) {
                    WelcomeScreen(linking = linking, onLink = ::startLink, onInfo = { showInfo = true })
                } else {
                    Column(Modifier.fillMaxSize().systemBarsPadding()) {
                        HorizontalPager(pager, Modifier.weight(1f), beyondViewportPageCount = 1, key = { Tabs[it] }) { page ->
                            when (Tabs[page]) {
                                "Inicio" -> HomeScreen(
                                    summary, model, paint, lastSync, now, error, needsRelink, refreshing, lowBattery,
                                    onRefresh = { refresh(force = true) }, onRelink = ::startLink,
                                    onInfo = { showInfo = true }, onUnlink = ::unlink,
                                )
                                "Alertas" -> AlertsScreen(events, now, onClear = { store.events = emptyList(); events = emptyList() })
                                "Historial" -> HistoryScreen(events, now)
                                else -> SettingsScreen(
                                    model = model, onModel = { m, auto -> store.modelFromCar = auto; val v = if (auto) summary?.model ?: m else m; model = v; store.model = v },
                                    paint = paint, onPaint = { paint = it; store.paint = it },
                                    theme = theme, onTheme = { theme = it; store.theme = it },
                                    connected = !needsRelink, onRelink = ::startLink, onUnlink = ::unlink,
                                    toggles = alertToggles, onToggle = { k, v -> store.setAlertEnabled(k, v); alertToggles = alertToggles + (k to v); if (v) askNotificationPermission() },
                                    lowBattery = lowBattery, onLowBattery = { lowBattery = it; store.lowBattery = it },
                                )
                            }
                        }
                        BottomNav(Tabs[pager.currentPage], paintAccent(paint)) { goTo(it) }
                    }
                }
                if (showInfo) InfoDialog { showInfo = false }
            }
        }
    }
}

// ---------- Shared pieces ----------

@Composable
private fun Brand(size: Int, modifier: Modifier = Modifier) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        Text("Centry", color = LocalPal.current.text, fontSize = size.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp)
        Text("Alert", color = Red, fontSize = size.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp)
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

@Composable
private fun Panel(modifier: Modifier = Modifier, padding: Dp = 14.dp, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalPal.current.panel).padding(padding), content = content)
}

@Composable
private fun ScreenHeader(icon: ImageVector, title: String, action: (@Composable () -> Unit)? = null) {
    val pal = LocalPal.current
    Row(Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, tint = pal.text, modifier = Modifier.size(24.dp))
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
private fun AppIcon(res: Int, tint: Color, size: Dp, description: String? = null) {
    Icon(painterResource(res), description, tint = tint, modifier = Modifier.size(size))
}

@Composable
private fun EventIcon(kind: EventKind, size: Dp = 26.dp) {
    when (kind) {
        EventKind.LOW_BATTERY -> BatteryGlyph(15, Yellow, Modifier.size(width = size, height = size * 0.55f))
        EventKind.CHARGE_STARTED, EventKind.CHARGE_COMPLETE, EventKind.CHARGE_STOPPED -> AppIcon(R.drawable.ic_bolt, Green, size)
        EventKind.LOCKED -> AppIcon(R.drawable.ic_lock, Blue, size)
        EventKind.UNLOCKED -> AppIcon(R.drawable.ic_lock_open, Yellow, size)
        EventKind.DOOR_OPEN, EventKind.TRUNK_OPEN, EventKind.ALARM -> AppIcon(R.drawable.ic_car_front, Red, size)
        else -> {
            val (icon, tint) = when (kind) {
                EventKind.CLIMATE_ON, EventKind.CLIMATE_OFF -> Icons.Filled.AcUnit to Color(0xFF56CCF2)
                EventKind.SENTRY_ON -> Icons.Filled.Visibility to Red
                EventKind.SENTRY_OFF -> Icons.Filled.VisibilityOff to Color(0xFF9A9CA2)
                else -> Icons.Filled.LocationOn to Color(0xFFB0B3B8)
            }
            Icon(icon, null, tint = tint, modifier = Modifier.size(size))
        }
    }
}

@Composable
private fun BottomNav(selected: String, accent: Color, onSelect: (String) -> Unit) {
    val pal = LocalPal.current
    Column(Modifier.fillMaxWidth().background(pal.nav)) {
        HorizontalDivider(color = pal.divider, thickness = 0.5.dp)
        Row(Modifier.fillMaxWidth().height(62.dp)) {
            Tabs.forEach { name ->
                val active = name == selected
                val tint = if (active) accent else pal.muted
                Column(
                    Modifier.weight(1f).fillMaxHeight().clickable { onSelect(name) },
                    horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                ) {
                    when (name) {
                        "Alertas" -> AppIcon(R.drawable.ic_nav_alert, tint, 24.dp, name)
                        else -> Icon(
                            when (name) {
                                "Inicio" -> if (active) Icons.Filled.Home else Icons.Outlined.Home
                                "Historial" -> if (active) Icons.Filled.EventNote else Icons.Outlined.EventNote
                                else -> if (active) Icons.Filled.Settings else Icons.Outlined.Settings
                            }, name, tint = tint, modifier = Modifier.size(24.dp)
                        )
                    }
                    Spacer(Modifier.height(3.dp))
                    Text(name, color = tint, fontSize = 11.sp)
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
                Image(painterResource(R.drawable.car_front_dark), "Vehículo", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                Box(Modifier.fillMaxSize().background(Brush.verticalGradient(0f to Color(0xFF050506), .15f to Color.Transparent, .8f to Color.Transparent, 1f to Color(0xFF050506))))
                Box(Modifier.fillMaxSize().background(Brush.horizontalGradient(0f to Color(0xFF050506), .1f to Color.Transparent, .9f to Color.Transparent, 1f to Color(0xFF050506))))
            }
            Text(
                "Monitoriza tu Tesla y recibe\nalertas en tiempo real", color = Color.White, fontSize = 18.sp,
                textAlign = TextAlign.Center, lineHeight = 24.sp,
            )
            Spacer(Modifier.height(22.dp))
            Feature(Icons.Outlined.NotificationsActive, "Alertas del vehículo", "Estado, seguridad y batería")
            Feature(Icons.Outlined.Bolt, "Carga y energía", "Inicio, fin y progreso de carga")
            Feature(Icons.Filled.BarChart, "Estado en tiempo real", "Batería, autonomía y ubicación")
            Spacer(Modifier.height(22.dp))
            Button(
                onClick = onLink, enabled = !linking,
                colors = ButtonDefaults.buttonColors(containerColor = Red, contentColor = Color.White, disabledContainerColor = Red.copy(alpha = .5f)),
                shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth().height(54.dp),
            ) {
                if (linking) CircularProgressIndicator(Modifier.size(22.dp), color = Color.White, strokeWidth = 2.dp)
                else Text("Vincular cuenta Tesla", fontSize = 17.sp, fontWeight = FontWeight.Medium)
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
private fun Feature(icon: ImageVector, title: String, subtitle: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(42.dp).background(Red.copy(alpha = .14f), CircleShape), contentAlignment = Alignment.Center) {
            Icon(icon, null, tint = Red, modifier = Modifier.size(24.dp))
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
    s: VehicleSummary?, model: String, paint: String, lastSync: Long, now: Long, error: String?, needsRelink: Boolean,
    refreshing: Boolean, lowBattery: Int, onRefresh: () -> Unit, onRelink: () -> Unit, onInfo: () -> Unit, onUnlink: () -> Unit,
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
                    DropdownMenuItem(text = { Text("Desvincular cuenta Tesla") }, onClick = { menu = false; onUnlink() })
                }
            }
            Brand(22, Modifier.align(Alignment.Center))
            Box(Modifier.align(Alignment.CenterEnd).size(48.dp), contentAlignment = Alignment.Center) {
                if (refreshing) CircularProgressIndicator(Modifier.size(20.dp), color = pal.text, strokeWidth = 2.dp)
                else IconButton(onClick = onRefresh) { Icon(Icons.Filled.Refresh, "Actualizar", tint = pal.text) }
            }
        }
        LazyColumn(
            Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 14.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (error != null) item {
                Panel(Modifier.border(1.dp, Red.copy(alpha = .6f), RoundedCornerShape(14.dp))) {
                    Text(error, color = pal.text, fontSize = 14.sp)
                    if (needsRelink) TextButton(onClick = onRelink, contentPadding = PaddingValues(0.dp)) { Text("Vincular de nuevo", color = Red) }
                }
            }
            // Coche pequeño + estado + batería
            item {
                Panel(padding = 14.dp) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Image(painterResource(carImage(paint)), model, Modifier.size(width = 120.dp, height = 61.dp), contentScale = ContentScale.Fit)
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(s?.name?.takeIf { it.isNotBlank() } ?: model, color = pal.text, fontSize = 22.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            val (status, color) = when {
                                s == null && refreshing -> "Conectando…" to pal.muted
                                s == null -> "Sin datos todavía" to pal.muted
                                s.state == "online" -> "Conectado" to Green
                                s.state == "asleep" -> "En reposo" to Yellow
                                s.state == "offline" -> "Sin conexión" to Red
                                else -> s.state to pal.muted
                            }
                            val ref = s?.let { if (!it.live && it.dataTimestamp != null) it.dataTimestamp * 1000 else null } ?: lastSync
                            Text(status + if (s != null && ref > 0) " · ${relative(ref, now)}" else "", color = color, fontSize = 13.sp, maxLines = 1)
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Bottom) {
                        BatteryGlyph(s?.batteryLevel, pal.text, Modifier.padding(bottom = 6.dp).size(width = 24.dp, height = 13.dp))
                        Spacer(Modifier.width(10.dp))
                        Text(s?.batteryLevel?.let { "$it %" } ?: "-- %", color = pal.text, fontSize = 24.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                        Column(horizontalAlignment = Alignment.End) {
                            Text(s?.rangeKm?.let { "$it km" } ?: "-- km", color = pal.text, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
                            Text("de autonomía", color = pal.muted, fontSize = 12.sp)
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    val level = (s?.batteryLevel ?: 0) / 100f
                    val barColor = if ((s?.batteryLevel ?: 100) < lowBattery) Yellow else Green
                    Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(pal.chip)) {
                        Box(Modifier.fillMaxWidth(level).fillMaxHeight().clip(RoundedCornerShape(3.dp)).background(barColor))
                    }
                }
            }
            // Mapa con ubicación y recorrido
            item { RouteCard(s, lastSync, paintAccent(paint)) }
            // Estado
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    val (cTitle, cSub) = chargeText(s)
                    Tile(Modifier.weight(1f), { AppIcon(R.drawable.ic_bolt, if (s?.isCharging == true) Green else pal.muted, 26.dp) }, cTitle, cSub)
                    val lockTitle = when (s?.locked) { true -> "Bloqueado"; false -> "Desbloqueado"; null -> "--" }
                    val lockSub = when (s?.doorsOpen) { true -> "Puertas abiertas"; false -> "Puertas cerradas"; null -> "Sin datos" }
                    Tile(Modifier.weight(1f), {
                        if (s?.locked == false) AppIcon(R.drawable.ic_lock_open, pal.text, 26.dp)
                        else AppIcon(R.drawable.ic_lock, pal.muted, 26.dp)
                    }, lockTitle, lockSub)
                }
            }
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    TemperatureTile(Modifier.weight(1f), s?.insideTemp, s?.outsideTemp)
                    val issue = issueOf(s, lowBattery)
                    Tile(Modifier.weight(1f), { AppIcon(R.drawable.ic_car_front, if (issue == null) pal.text else Yellow, 28.dp) },
                        if (s == null) "--" else if (issue == null) "Ok" else "Atención", issue ?: if (s == null) "Sin datos" else "Sin alertas")
                }
            }
            item { TyreCard(s) }
            item { Spacer(Modifier.height(6.dp)) }
        }
    }
}

private fun formatTemp(v: Double?) = v?.let { String.format(ES_LOCALE, "%.1f °C", it) } ?: "-- °C"

@Composable
private fun TemperatureTile(modifier: Modifier, inside: Double?, outside: Double?) {
    val pal = LocalPal.current
    Column(modifier.clip(RoundedCornerShape(14.dp)).background(pal.panel).padding(14.dp)) {
        Icon(Icons.Outlined.Thermostat, null, tint = pal.text, modifier = Modifier.size(24.dp))
        Spacer(Modifier.height(10.dp))
        Row {
            Column(Modifier.weight(1f)) {
                Text(formatTemp(inside), color = pal.text, fontSize = 16.sp, fontWeight = FontWeight.Medium, maxLines = 1)
                Text("Interior", color = pal.muted, fontSize = 12.sp)
            }
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.End) {
                Text(formatTemp(outside), color = pal.text, fontSize = 16.sp, fontWeight = FontWeight.Medium, maxLines = 1)
                Text("Exterior", color = pal.muted, fontSize = 12.sp)
            }
        }
    }
}

@Composable
private fun TyreCard(s: VehicleSummary?) {
    val pal = LocalPal.current
    fun value(v: Double?) = v?.let { String.format(ES_LOCALE, "%.1f bar", it) } ?: "--"
    @Composable
    fun Tyre(label: String, v: Double?, key: String, alignEnd: Boolean) {
        val warn = s?.tpmsWarning?.contains(key) == true
        Column(horizontalAlignment = if (alignEnd) Alignment.End else Alignment.Start) {
            Text(value(v), color = if (warn) Yellow else pal.text, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            Text(label, color = pal.muted, fontSize = 12.sp)
        }
    }
    Panel {
        Text("Presión de neumáticos", color = pal.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Tyre("Delantera izq.", s?.tpmsFl, "fl", false)
                Tyre("Trasera izq.", s?.tpmsRl, "rl", false)
            }
            AppIcon(R.drawable.ic_car_front, pal.muted.copy(alpha = .5f), 56.dp)
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Tyre("Delantera dcha.", s?.tpmsFr, "fr", true)
                Tyre("Trasera dcha.", s?.tpmsRr, "rr", true)
            }
        }
        if (s != null && s.tpmsFl == null && s.tpmsFr == null) {
            Spacer(Modifier.height(8.dp))
            Text("Tesla aún no ha enviado presiones. Aparecen tras conducir unos minutos.", color = pal.muted, fontSize = 12.sp)
        }
    }
}

private val Periods = listOf("Hoy", "Semana", "Mes", "Año")

private fun periodStart(period: String, now: Long): Long = when (period) {
    "Hoy" -> Calendar.getInstance().apply { timeInMillis = now; set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0) }.timeInMillis
    "Semana" -> now - 7L * 86_400_000
    "Mes" -> now - 30L * 86_400_000
    else -> now - 365L * 86_400_000
}

@Composable
private fun RouteCard(s: VehicleSummary?, lastSync: Long, accent: Color) {
    val pal = LocalPal.current
    val context = LocalContext.current
    var period by remember { mutableStateOf("Hoy") }
    val track = remember(period, lastSync) {
        val now = System.currentTimeMillis()
        LocationTrack(context).since(periodStart(period, now))
    }
    val current = if (s?.latitude != null && s.longitude != null) GeoPoint(s.latitude, s.longitude)
        else LocationTrack(context).all().lastOrNull()?.let { GeoPoint(it.lat, it.lon) }
    val km = remember(track) {
        track.zipWithNext { a, b -> LocationTrack.distance(a.lat, a.lon, b.lat, b.lon) }.sum() / 1000
    }
    Panel(padding = 10.dp) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Periods.forEach { p -> Box(Modifier.weight(1f)) { PeriodButton(p, p == period) { period = p } } }
        }
        Spacer(Modifier.height(10.dp))
        Box(Modifier.fillMaxWidth().height(300.dp).clip(RoundedCornerShape(12.dp)).background(pal.chip)) {
            if (current == null) {
                Text(
                    "Ubicación no disponible.\nAutoriza el permiso de ubicación al vincular tu cuenta Tesla.",
                    color = pal.muted, fontSize = 13.sp, textAlign = TextAlign.Center, modifier = Modifier.align(Alignment.Center).padding(20.dp),
                )
            } else {
                CarMap(current, track.map { GeoPoint(it.lat, it.lon) }, accent, pal.dark)
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            if (track.size < 2) "Sin desplazamientos registrados en este periodo"
            else String.format(ES_LOCALE, "%.1f km recorridos · %d posiciones", km, track.size),
            color = pal.muted, fontSize = 12.sp,
        )
    }
}

@Composable
private fun PeriodButton(label: String, selected: Boolean, onClick: () -> Unit) {
    val pal = LocalPal.current
    Box(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(if (selected) Red else pal.chip).clickable(onClick = onClick).padding(vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) { Text(label, color = if (selected) Color.White else pal.text, fontSize = 13.sp, fontWeight = FontWeight.Medium) }
}

@Composable
private fun CarMap(current: GeoPoint, route: List<GeoPoint>, accent: Color, dark: Boolean) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val context = LocalContext.current
    val map = remember {
        MapView(context).apply {
            setTileSource(TileSourceFactory.MAPNIK)
            setMultiTouchControls(true)
            zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
            isTilesScaledToDpi = true
            controller.setZoom(15.0)
            // Keep finger drags on the map instead of swiping to the next screen.
            setOnTouchListener { v, _ -> v.parent?.requestDisallowInterceptTouchEvent(true); false }
        }
    }
    DisposableEffect(lifecycle) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> map.onResume()
                Lifecycle.Event.ON_PAUSE -> map.onPause()
                else -> {}
            }
        }
        lifecycle.addObserver(observer)
        map.onResume()
        onDispose { lifecycle.removeObserver(observer); map.onPause(); map.onDetach() }
    }
    AndroidView({ map }, Modifier.fillMaxSize()) { m ->
        m.overlayManager.tilesOverlay.setColorFilter(if (dark) TilesOverlay.INVERT_COLORS else null)
        m.overlays.clear()
        val argb = android.graphics.Color.argb((accent.alpha * 255).toInt(), (accent.red * 255).toInt(), (accent.green * 255).toInt(), (accent.blue * 255).toInt())
        if (route.size >= 2) {
            m.overlays.add(Polyline(m).apply {
                setPoints(route)
                outlinePaint.color = argb
                outlinePaint.strokeWidth = 9f
                outlinePaint.strokeCap = android.graphics.Paint.Cap.ROUND
            })
        }
        m.overlays.add(Marker(m).apply {
            position = current
            setAnchor(Marker.ANCHOR_CENTER, Marker.ANCHOR_CENTER)
            icon = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(android.graphics.Color.rgb(232, 33, 39))
                setStroke(6, android.graphics.Color.WHITE)
                setSize(46, 46)
            }
            title = "Tu coche"
        })
        val all = route + current
        if (all.size >= 2) {
            val box = BoundingBox.fromGeoPointsSafe(all)
            if (box.latitudeSpan > 0.0005 || box.longitudeSpanWithDateLine > 0.0005) {
                m.post { m.zoomToBoundingBox(box.increaseByScale(1.25f), false) }
            } else m.controller.setCenter(current)
        } else {
            m.controller.setZoom(16.0)
            m.controller.setCenter(current)
        }
        m.invalidate()
    }
}

private fun chargeText(s: VehicleSummary?): Pair<String, String> = when (s?.chargingState) {
    null -> (if (s == null) "--" else "Sin carga") to (if (s == null) "Sin datos" else "En reposo")
    "Charging", "Starting" -> "Cargando" to (s.minutesToFull?.takeIf { it > 0 }?.let { m -> if (m >= 60) "${m / 60} h ${m % 60} min restantes" else "$m min restantes" } ?: "Hasta ${s.chargeLimit ?: 100} %")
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
private fun Tile(modifier: Modifier, icon: @Composable () -> Unit, title: String, subtitle: String) {
    val pal = LocalPal.current
    Column(modifier.clip(RoundedCornerShape(14.dp)).background(pal.panel).padding(14.dp)) {
        icon()
        Spacer(Modifier.height(10.dp))
        Text(title, color = pal.text, fontSize = 17.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(subtitle, color = pal.muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

// ---------- 3. Alertas ----------

@Composable
private fun AlertsScreen(events: List<VehicleEvent>, now: Long, onClear: () -> Unit) {
    val pal = LocalPal.current
    var filter by remember { mutableStateOf<EventCategory?>(null) }
    var menu by remember { mutableStateOf(false) }
    var detail by remember { mutableStateOf<VehicleEvent?>(null) }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(Icons.Filled.Notifications, "Alertas") {
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "Más", tint = pal.text) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Borrar alertas") }, onClick = { menu = false; onClear() })
                }
            }
        }
        Row(Modifier.padding(horizontal = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pill("Todas", filter == null) { filter = null }
            EventCategory.entries.forEach { c -> Pill(c.label, filter == c) { filter = c } }
        }
        val shown = events.filter { filter == null || it.kind.category == filter }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (shown.isEmpty()) item {
                Panel { Text("Todavía no hay alertas. Cuando tu Tesla cambie de estado (carga, bloqueo, batería…), aparecerán aquí.", color = pal.muted, fontSize = 14.sp) }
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
        ScreenHeader(Icons.Outlined.EventNote, "Historial") {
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
            onClick = { export.launch("centryalert-historial-${SimpleDateFormat("yyyyMMdd", ES_LOCALE).format(Date(now))}.csv") },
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
    model: String, onModel: (String, Boolean) -> Unit, paint: String, onPaint: (String) -> Unit,
    theme: String, onTheme: (String) -> Unit, connected: Boolean, onRelink: () -> Unit, onUnlink: () -> Unit,
    toggles: Map<EventKind, Boolean>, onToggle: (EventKind, Boolean) -> Unit,
    lowBattery: Int, onLowBattery: (Int) -> Unit,
) {
    val pal = LocalPal.current
    val context = LocalContext.current
    var modelMenu by remember { mutableStateOf(false) }
    var accountDialog by remember { mutableStateOf(false) }
    var batteryDialog by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(Icons.Filled.Settings, "Ajustes")
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 14.dp)) {
            Text("Personalización", color = pal.muted, fontSize = 15.sp, modifier = Modifier.padding(bottom = 8.dp))
            Panel {
                Box {
                    Row(Modifier.fillMaxWidth().clickable { modelMenu = true }, verticalAlignment = Alignment.CenterVertically) {
                        Image(painterResource(carImage(paint)), null, Modifier.size(width = 92.dp, height = 46.dp), contentScale = ContentScale.Fit)
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text("Vehículo", color = pal.text, fontSize = 15.sp)
                            Text(model, color = pal.muted, fontSize = 14.sp)
                        }
                        Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                    }
                    DropdownMenu(expanded = modelMenu, onDismissRequest = { modelMenu = false }) {
                        DropdownMenuItem(text = { Text("Detectar automáticamente") }, onClick = { modelMenu = false; onModel(model, true) })
                        listOf("Model S", "Model 3", "Model X", "Model Y", "Cybertruck").forEach { m ->
                            DropdownMenuItem(text = { Text(m) }, onClick = { modelMenu = false; onModel(m, false) })
                        }
                    }
                }
                Spacer(Modifier.height(14.dp))
                Text("Color del vehículo", color = pal.text, fontSize = 15.sp)
                Spacer(Modifier.height(10.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Paints.forEach { (key, color) ->
                        val selected = key == paint
                        Box(
                            Modifier.size(32.dp).clip(CircleShape)
                                .background(if (key == "silver") Brush.linearGradient(listOf(Color(0xFFE4E6E9), Color(0xFF8C9096))) else Brush.linearGradient(listOf(color, color)))
                                .border(if (selected) 2.dp else 1.dp, if (selected) Color.White else pal.divider, CircleShape)
                                .clickable { onPaint(key) },
                            contentAlignment = Alignment.Center,
                        ) {
                            if (selected) Box(Modifier.size(20.dp).background(Red, CircleShape), contentAlignment = Alignment.Center) {
                                Icon(Icons.Filled.Check, null, tint = Color.White, modifier = Modifier.size(14.dp))
                            }
                        }
                    }
                    Spacer(Modifier.weight(1f))
                    Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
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
            Text("Cuenta Tesla", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 8.dp))
            Panel(Modifier.clickable { accountDialog = true }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    AppIcon(R.drawable.ic_car_front, if (connected) Green else Red, 36.dp)
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(if (connected) "Conectada" else "Requiere autorización", color = pal.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                        Text(if (connected) "Autorización activa" else "Toca para volver a vincular", color = if (connected) Green else Yellow, fontSize = 13.sp)
                    }
                    Icon(Icons.Filled.ChevronRight, null, tint = pal.muted)
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("Alertas", color = pal.text, fontSize = 18.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(bottom = 4.dp))
            EventCategory.entries.forEach { category ->
                Text(category.label, color = pal.muted, fontSize = 14.sp, modifier = Modifier.padding(top = 8.dp, bottom = 6.dp))
                Panel(padding = 6.dp) {
                    EventKind.entries.filter { it.category == category }.forEach { kind ->
                        val label = if (kind == EventKind.LOW_BATTERY) "Batería baja ($lowBattery %)" else kind.label
                        AlertToggle(
                            icon = { EventIcon(kind, 20.dp) },
                            label = label,
                            subtitle = when {
                                !kind.available -> "No disponible: requiere telemetría en tiempo real"
                                kind == EventKind.LOW_BATTERY -> "Toca el texto para cambiar el umbral"
                                else -> null
                            },
                            checked = toggles[kind] == true,
                            enabled = kind.available,
                            onLabel = if (kind == EventKind.LOW_BATTERY) ({ batteryDialog = true }) else null,
                        ) { onToggle(kind, it) }
                    }
                }
            }
            TextButton(onClick = {
                Notifier.show(context, VehicleEvent(System.currentTimeMillis(), EventKind.LOCKED, "Notificación de prueba", "Así verás las alertas de tu Tesla.", System.currentTimeMillis()))
            }) { Text("Enviar notificación de prueba", color = pal.muted, fontSize = 13.sp) }
            Spacer(Modifier.height(16.dp))
        }
    }
    if (accountDialog) AlertDialog(
        onDismissRequest = { accountDialog = false },
        title = { Text("Cuenta Tesla") },
        text = { Text(if (connected) "Tu cuenta está autorizada. Puedes volver a autorizarla para cambiar permisos o desvincularla de este teléfono." else "La autorización ha caducado o falta un permiso. Vuelve a vincular tu cuenta.") },
        confirmButton = { TextButton(onClick = { accountDialog = false; onRelink() }) { Text("Volver a autorizar", color = Red) } },
        dismissButton = { TextButton(onClick = { accountDialog = false; onUnlink() }) { Text("Desvincular") } },
    )
    if (batteryDialog) {
        var value by remember { mutableFloatStateOf(lowBattery.toFloat()) }
        AlertDialog(
            onDismissRequest = { batteryDialog = false },
            title = { Text("Avisar con batería baja") },
            text = {
                Column {
                    Text("Avisar cuando la batería baje del ${value.toInt()} %")
                    Slider(value, { value = it }, valueRange = 5f..50f, steps = 8, colors = SliderDefaults.colors(thumbColor = Red, activeTrackColor = Red))
                }
            },
            confirmButton = { TextButton(onClick = { batteryDialog = false; onLowBattery(value.toInt()) }) { Text("Guardar", color = Red) } },
            dismissButton = { TextButton(onClick = { batteryDialog = false }) { Text("Cancelar") } },
        )
    }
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
private fun AlertToggle(
    icon: @Composable () -> Unit, label: String, checked: Boolean, subtitle: String? = null, enabled: Boolean = true,
    onLabel: (() -> Unit)? = null, onChange: (Boolean) -> Unit,
) {
    val pal = LocalPal.current
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.width(26.dp), contentAlignment = Alignment.Center) { icon() }
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f).then(if (onLabel != null) Modifier.clickable(onClick = onLabel) else Modifier).padding(vertical = 6.dp)) {
            Text(label, color = if (enabled) pal.text else pal.muted, fontSize = 15.sp)
            if (subtitle != null) Text(subtitle, color = pal.muted, fontSize = 11.sp)
        }
        Switch(
            checked, onChange, enabled = enabled,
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
        title = { Text("Cómo funciona CentryAlert") },
        text = {
            Text(
                "1. Pulsa «Vincular cuenta Tesla» e inicia sesión en la web oficial de Tesla.\n" +
                    "2. Autoriza el acceso a los datos del vehículo (y a la ubicación si quieres avisos de movimiento).\n" +
                    "3. Al volver, la app se conecta sola y empieza a vigilar el estado del coche.\n\n" +
                    "CentryAlert consulta tu Tesla mediante la Fleet API oficial cada 15 minutos aproximadamente (el mínimo que permite Android en segundo plano), " +
                    "sin despertar el coche cuando está dormido. Los avisos no son instantáneos y no sustituyen a la app oficial ni a un sistema de alarma.\n\n" +
                    "Puedes revocar el acceso cuando quieras desde Ajustes o en auth.tesla.com/user/revoke/consent."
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
