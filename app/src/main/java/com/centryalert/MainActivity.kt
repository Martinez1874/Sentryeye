package com.centryalert

import android.os.Bundle
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.ui.graphics.Brush
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.platform.LocalContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.delay

private val Red = Color(0xFFE82127)
private val Bg = Color(0xFF080A0C)
private val Panel = Color(0xFF171B1F)
private val Muted = Color(0xFF9AA1A8)
private val Green = Color(0xFF32D26A)

class MainActivity : ComponentActivity() {
    private var oauthReturn by mutableStateOf(false)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        oauthReturn = intent?.data?.scheme == "sentryalert"
        setContent { SentryAlertApp(oauthReturn) { oauthReturn = false } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        oauthReturn = intent.data?.scheme == "sentryalert"
    }
}

@Composable fun SentryAlertApp(oauthReturn: Boolean = false, onOAuthReturnHandled: () -> Unit = {}) {
    val context = LocalContext.current
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    var linking by remember { mutableStateOf(false) }
    var showSplash by remember { mutableStateOf(true) }
    var tab by remember { mutableStateOf("Inicio") }
    var model by remember { mutableStateOf("Model S") }
    var paint by remember { mutableStateOf("Rojo") }
    var theme by remember { mutableStateOf("Oscuro") }
    var connected by remember { mutableStateOf(false) }
    var checkingConnection by remember { mutableStateOf(true) }
    var threshold by remember { mutableIntStateOf(20) }
    var alerts by remember { mutableStateOf(mapOf("Seguridad" to true, "Carga" to true, "Batería baja" to true, "Puertas y ventanas" to true)) }

    LaunchedEffect(Unit) {
        delay(5_000)
        showSplash = false
    }
    LaunchedEffect(Unit) {
        checkingConnection = true
        connected = withContext(Dispatchers.IO) { runCatching { DeviceAuth.isTeslaLinked(context) }.getOrDefault(false) }
        checkingConnection = false
    }
    LaunchedEffect(oauthReturn) {
        if (oauthReturn) {
            checkingConnection = true
            connected = withContext(Dispatchers.IO) { runCatching { DeviceAuth.isTeslaLinked(context) }.getOrDefault(false) }
            checkingConnection = false
            Toast.makeText(
                context,
                if (connected) "Cuenta Tesla vinculada correctamente" else "No se ha podido confirmar la vinculación con Tesla",
                Toast.LENGTH_LONG
            ).show()
            onOAuthReturnHandled()
        }
    }

    MaterialTheme(colorScheme = darkColorScheme(primary = Red, background = Bg, surface = Panel)) {
        if (showSplash) {
            SentrySplashScreen()
        } else Scaffold(
            containerColor = Bg,
            topBar = {
                Row(
                    Modifier.fillMaxWidth().background(Bg).statusBarsPadding().padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    IconButton(onClick = { tab = "Inicio" }) {
                        Icon(Icons.Default.Menu, contentDescription = "Menú", tint = Color.White)
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Sentry", color = Color.White, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                        Text("Alert", color = Red, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                    }
                    IconButton(onClick = {
                        scope.launch {
                            checkingConnection = true
                            connected = withContext(Dispatchers.IO) { runCatching { DeviceAuth.isTeslaLinked(context) }.getOrDefault(false) }
                            checkingConnection = false
                        }
                    }) {
                        Icon(Icons.Default.Refresh, contentDescription = "Actualizar", tint = Color.White)
                    }
                }
            },
            bottomBar = {
                NavigationBar(containerColor = Color(0xFF101316)) {
                    listOf("Inicio", "Alertas", "Historial", "Ajustes").forEach { name ->
                        NavigationBarItem(
                            selected = tab == name,
                            onClick = { tab = name },
                            icon = {
                                Icon(when(name) {
                                    "Inicio" -> Icons.Default.Home
                                    "Alertas" -> Icons.Default.Notifications
                                    "Historial" -> Icons.Default.History
                                    else -> Icons.Default.Settings
                                }, contentDescription = name)
                            },
                            label = { Text(name) },
                            colors = NavigationBarItemDefaults.colors(
                                selectedIconColor = Red, selectedTextColor = Red,
                                indicatorColor = Panel
                            )
                        )
                    }
                }
            }
        ) { padding ->
            Box(
                Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding)
                    .imePadding()
            ) {
                when(tab) {
                    "Inicio" -> HomeScreen(model, connected, threshold, checkingConnection) {
                        if (!linking) {
                            scope.launch {
                                linking = true
                                try {
                                    val authorizationUrl = withContext(Dispatchers.IO) {
                                        DeviceAuth.startTeslaAuthorization(context)
                                    }
                                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(authorizationUrl)))
                                } catch (error: Exception) {
                                    Toast.makeText(context, error.message ?: "No se pudo iniciar la conexión Tesla", Toast.LENGTH_LONG).show()
                                } finally {
                                    linking = false
                                }
                            }
                        }
                    }
                    "Alertas" -> AlertsScreen()
                    "Historial" -> HistoryScreen()
                    else -> SettingsScreen(
                        model, { model = it }, paint, { paint = it }, theme, { theme = it },
                        connected, { connected = it }, threshold, { threshold = it },
                        alerts, { alerts = it }
                    )
                }
            }
        }
    }
}


@Composable
private fun EyeLogo(size: androidx.compose.ui.unit.Dp, modifier: Modifier = Modifier) {
    androidx.compose.foundation.Canvas(modifier.size(size)) {
        val cx = this.size.width / 2f
        val cy = this.size.height / 2f
        val radius = this.size.minDimension * 0.34f
        drawCircle(color = Red.copy(alpha = 0.18f), radius = radius * 1.55f, center = androidx.compose.ui.geometry.Offset(cx, cy))
        drawCircle(color = Red, radius = radius * 1.25f, center = androidx.compose.ui.geometry.Offset(cx, cy), style = androidx.compose.ui.graphics.drawscope.Stroke(width = 2.5.dp.toPx()))
        drawCircle(brush = Brush.radialGradient(listOf(Color(0xFFFFF1F1), Color(0xFFFF252B), Color(0xFF650006)), center = androidx.compose.ui.geometry.Offset(cx - radius * .22f, cy - radius * .22f), radius = radius * 1.25f), radius = radius, center = androidx.compose.ui.geometry.Offset(cx, cy))
        drawCircle(color = Color.White.copy(alpha = .8f), radius = radius * .16f, center = androidx.compose.ui.geometry.Offset(cx - radius * .28f, cy - radius * .3f))
        drawArc(color = Color.White, startAngle = 205f, sweepAngle = 130f, useCenter = false, topLeft = androidx.compose.ui.geometry.Offset(cx - radius * 1.9f, cy - radius * 1.55f), size = androidx.compose.ui.geometry.Size(radius * 3.8f, radius * 2.4f), style = androidx.compose.ui.graphics.drawscope.Stroke(width = 2.dp.toPx()))
    }
}

@Composable
private fun SentrySplashScreen() {
    Box(
        modifier = Modifier.fillMaxSize().background(
            Brush.verticalGradient(listOf(Color(0xFF050607), Color(0xFF15191D), Color(0xFF050607)))
        ),
        contentAlignment = Alignment.Center
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
            modifier = Modifier.fillMaxWidth().padding(28.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                EyeLogo(58.dp)
                Spacer(Modifier.width(10.dp))
                Text("Sentry", color = Color.White, fontSize = 34.sp, fontWeight = FontWeight.Bold)
                Text("Alert", color = Red, fontSize = 34.sp, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.height(34.dp))
            Box(
                modifier = Modifier.fillMaxWidth().height(210.dp)
                    .background(Panel, RoundedCornerShape(28.dp)),
                contentAlignment = Alignment.Center
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(
                        imageVector = Icons.Default.DirectionsCar,
                        contentDescription = "Ilustración de vehículo",
                        tint = Color(0xFFE6E8EA),
                        modifier = Modifier.size(124.dp)
                    )
                    Text("TESLA VEHICLE MONITOR", color = Muted, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 2.sp)
                }
            }
            Spacer(Modifier.height(28.dp))
            Text("Protección y alertas inteligentes", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(8.dp))
            Text("Preparando SentryAlert…", color = Muted, fontSize = 14.sp)
            Spacer(Modifier.height(22.dp))
            LinearProgressIndicator(
                modifier = Modifier.width(150.dp),
                color = Red,
                trackColor = Color(0xFF34383D)
            )
        }
        Text("SENTRYALERT", color = Color(0xFF70777E), fontSize = 10.sp, letterSpacing = 3.sp,
            modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 36.dp))
    }
}

@Composable fun PanelCard(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp).background(Panel, RoundedCornerShape(18.dp)).padding(16.dp), content = content)
}
@Composable fun HomeScreen(model: String, connected: Boolean, threshold: Int, checkingConnection: Boolean, onSetup: () -> Unit) {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp)
    ) {
        item {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column {
                    Text(model, color = Color.White, fontSize = 25.sp, fontWeight = FontWeight.Bold)
                    Text(
                        when { checkingConnection -> "Comprobando conexión…"; connected -> "Conectado · datos pendientes"; else -> "Sin conexión Tesla" },
                        color = if (connected) Green else Muted, fontSize = 12.sp
                    )
                }
                Text("•••", color = Muted, fontSize = 22.sp)
            }
        }
        item {
            Column(
                Modifier.fillMaxWidth()
                    .background(Brush.verticalGradient(listOf(Color(0xFF20262B), Color(0xFF111519))), RoundedCornerShape(20.dp))
                    .padding(15.dp)
            ) {
                Box(Modifier.fillMaxWidth().height(150.dp), contentAlignment = Alignment.Center) {
                    Icon(Icons.Default.DirectionsCar, contentDescription = "Tesla", tint = Color(0xFFE9ECEF), modifier = Modifier.size(150.dp))
                    Text("SENTRY", color = Red.copy(alpha = .75f), fontSize = 10.sp, letterSpacing = 4.sp, modifier = Modifier.align(Alignment.BottomCenter))
                }
                Spacer(Modifier.height(8.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Default.BatteryFull, contentDescription = null, tint = Green)
                        Text("-- %", color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Text("Autonomía", color = Muted, fontSize = 11.sp)
                        Text("— km", color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.Bold)
                    }
                }
                Spacer(Modifier.height(8.dp))
                Box(Modifier.fillMaxWidth().height(7.dp).background(Color(0xFF343A40), RoundedCornerShape(8.dp)))
                Spacer(Modifier.height(7.dp))
                Text("Los datos aparecerán cuando la API de Tesla esté integrada.", color = Muted, fontSize = 11.sp)
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusTile("Carga", "Sin datos", Icons.Default.Bolt, Green, Modifier.weight(1f))
                StatusTile("Seguridad", "Sin datos", Icons.Default.Lock, Color(0xFF25BCEB), Modifier.weight(1f))
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusTile("Interior", "-- °C", Icons.Default.Thermostat, Color.White, Modifier.weight(1f))
                StatusTile("Alertas", "Sin alertas", Icons.Default.Notifications, Color.White, Modifier.weight(1f))
            }
        }
        item {
            Column(Modifier.fillMaxWidth().background(Panel, RoundedCornerShape(16.dp)).padding(15.dp)) {
                Text("Conexión Tesla", color = Color.White, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(5.dp))
                Text(
                    when { checkingConnection -> "Comprobando la autorización…"; connected -> "Autorización guardada. Falta completar la consulta de datos del vehículo."; else -> "Vincula tu cuenta Tesla para autorizar el acceso." },
                    color = Muted, fontSize = 12.sp
                )
                Spacer(Modifier.height(10.dp))
                Button(onClick = onSetup, enabled = !connected && !checkingConnection, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = Red)) {
                    Text(if (connected) "Cuenta autorizada" else "Vincular cuenta Tesla")
                }
            }
        }
        item { Text("Umbral de batería baja: $threshold %", color = Muted, fontSize = 11.sp) }
    }
}

@Composable
private fun StatusTile(title: String, value: String, image: androidx.compose.ui.graphics.vector.ImageVector, tint: Color, modifier: Modifier = Modifier) {
    Column(modifier.background(Panel, RoundedCornerShape(16.dp)).padding(14.dp)) {
        Icon(image, contentDescription = null, tint = tint, modifier = Modifier.size(23.dp))
        Spacer(Modifier.height(9.dp))
        Text(title, color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
        Text(value, color = Muted, fontSize = 11.sp)
    }
}
@Composable fun AlertsScreen() {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        item { Text("Alertas", color = Color.White, fontSize = 24.sp, fontWeight = FontWeight.Bold) }
        item {
            PanelCard {
                Text("Seguridad", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Los avisos aparecerán cuando la conexión con Tesla esté activa.", color = Muted)
            }
        }
        item {
            PanelCard {
                Text("Carga", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Los avisos aparecerán cuando la conexión con Tesla esté activa.", color = Muted)
            }
        }
        item {
            PanelCard {
                Text("Batería baja", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Los avisos aparecerán cuando la conexión con Tesla esté activa.", color = Muted)
            }
        }
        item {
            PanelCard {
                Text("Puertas y ventanas", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Los avisos aparecerán cuando la conexión con Tesla esté activa.", color = Muted)
            }
        }
    }
}
@Composable fun HistoryScreen() {
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp)
    ) {
        item {
            PanelCard {
                Text("Historial", color = Color.White, fontWeight = FontWeight.Bold)
                Text("Todavía no hay eventos reales. Cuando se reciban alertas, aparecerán aquí.", color = Muted)
            }
        }
    }
}

@Composable fun SettingsScreen(model: String, setModel: (String)->Unit, paint: String, setPaint: (String)->Unit, theme: String, setTheme: (String)->Unit, connected: Boolean, setConnected:(Boolean)->Unit, threshold:Int, setThreshold:(Int)->Unit, alerts:Map<String,Boolean>, setAlerts:(Map<String,Boolean>)->Unit) {
    LazyColumn {
        item { Text("Personalización", color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.Bold) }
        item { PanelCard {
            Text("Vehículo", color = Muted)
            listOf("Model S","Model 3","Model X","Model Y","Cybertruck").forEach { Row(verticalAlignment = Alignment.CenterVertically) { RadioButton(model == it, { setModel(it) }, colors = RadioButtonDefaults.colors(selectedColor = Red)); Text(it, color = Color.White) } }
        } }
        item { PanelCard {
            Text("Color del vehículo", color = Muted)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { listOf("Rojo","Blanco","Gris","Negro","Azul").forEach { FilterChip(selected = paint == it, onClick = { setPaint(it) }, label = { Text(it) }) } }
        } }
        item { PanelCard {
            Text("Tema", color = Muted)
            Row { listOf("Oscuro","Claro","Automático").forEach { FilterChip(selected = theme == it, onClick = { setTheme(it) }, label = { Text(it) }) } }
        } }
        item { PanelCard {
            Text("Batería baja: $threshold %", color = Color.White)
            Slider(value = threshold.toFloat(), onValueChange = { setThreshold(it.toInt()) }, valueRange = 5f..50f, colors = SliderDefaults.colors(thumbColor = Red, activeTrackColor = Red))
        } }
        item { PanelCard {
            Text("Notificaciones", color = Color.White, fontWeight = FontWeight.Bold)
            alerts.forEach { (name, enabled) -> Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) { Text(name, color = Color.White); Switch(enabled, { setAlerts(alerts + (name to it)) }, colors = SwitchDefaults.colors(checkedThumbColor = Color.White, checkedTrackColor = Red)) } }
        } }
        item { PanelCard {
            Text("Cuenta Tesla", color = Color.White, fontWeight = FontWeight.Bold)
            Text(if (connected) "Autorización Tesla confirmada." else "Cuenta Tesla sin vincular.", color = Muted)
            Text("La lectura de batería, autonomía, carga y seguridad aún está pendiente de integrar con la API de vehículos Tesla. No se muestran valores ficticios.", color = Muted, fontSize = 12.sp)
        } }
    }
}
