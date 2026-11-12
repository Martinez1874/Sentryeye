package com.centryalert

import android.os.Bundle
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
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

private val Red = Color(0xFFE82127)
private val Bg = Color(0xFF080A0C)
private val Panel = Color(0xFF171B1F)
private val Muted = Color(0xFF9AA1A8)
private val Green = Color(0xFF32D26A)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { SentryAlertApp() }
    }
}

@Composable fun SentryAlertApp() {
    val context = LocalContext.current
    val scope = androidx.compose.runtime.rememberCoroutineScope()
    var linking by remember { mutableStateOf(false) }
    var tab by remember { mutableStateOf("Inicio") }
    var model by remember { mutableStateOf("Model S") }
    var paint by remember { mutableStateOf("Rojo") }
    var theme by remember { mutableStateOf("Oscuro") }
    var connected by remember { mutableStateOf(false) }
    var threshold by remember { mutableIntStateOf(20) }
    var alerts by remember { mutableStateOf(mapOf("Seguridad" to true, "Carga" to true, "Batería baja" to true, "Puertas y ventanas" to true)) }
    MaterialTheme(colorScheme = darkColorScheme(primary = Red, background = Bg, surface = Panel)) {
        Scaffold(containerColor = Bg, bottomBar = {
            NavigationBar(containerColor = Color(0xFF101316)) {
                listOf("Inicio", "Alertas", "Historial", "Ajustes").forEach { name ->
                    NavigationBarItem(selected = tab == name, onClick = { tab = name },
                        icon = { Icon(when(name) { "Inicio" -> Icons.Default.Home; "Alertas" -> Icons.Default.Notifications; "Historial" -> Icons.Default.History; else -> Icons.Default.Settings }, null) },
                        label = { Text(name) }, colors = NavigationBarItemDefaults.colors(selectedIconColor = Red, selectedTextColor = Red, indicatorColor = Panel))
                }
            }
        }) { pad ->
            Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).padding(bottom = 16.dp)) {
                Row(Modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text("◉  Sentry", color = Color.White, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                    Text("Alert", color = Red, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                }
                when(tab) {
                    "Inicio" -> HomeScreen(model, connected, threshold) {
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
                    else -> SettingsScreen(model, { model = it }, paint, { paint = it }, theme, { theme = it }, connected, { connected = it }, threshold, { threshold = it }, alerts, { alerts = it })
                }
            }
        }
    }
}

@Composable fun PanelCard(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp).background(Panel, RoundedCornerShape(18.dp)).padding(16.dp), content = content)
}
@Composable fun HomeScreen(model: String, connected: Boolean, threshold: Int, onSetup: () -> Unit) {
    Text("$model", color = Color.White, fontSize = 27.sp, fontWeight = FontWeight.Bold)
    Text(if(connected) "Conectado · datos de demostración" else "Sin vincular · modo de configuración", color = if(connected) Green else Muted)
    PanelCard {
        Text("◉", color = Red, fontSize = 48.sp, modifier = Modifier.align(Alignment.CenterHorizontally))
        Text("Vista previa del vehículo", color = Muted, modifier = Modifier.align(Alignment.CenterHorizontally))
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("▰  78 %", color = Color.White, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            Text("402 km\nAutonomía ilustrativa", color = Muted)
        }
        LinearProgressIndicator(progress = { .78f }, modifier = Modifier.fillMaxWidth(), color = Green, trackColor = Color.DarkGray)
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        PanelCard { Text("Carga", color = Muted); Text("En reposo", color = Color.White) }
        PanelCard { Text("Seguridad", color = Muted); Text("Estado pendiente", color = Color.White) }
    }
    PanelCard {
        Text(if(connected) "Cuenta Tesla vinculada (estado local)" else "Conecta tu cuenta Tesla", color = Color.White, fontWeight = FontWeight.Bold)
        Button(onClick = onSetup, colors = ButtonDefaults.buttonColors(containerColor = Red), modifier = Modifier.fillMaxWidth()) { Text("Vincular cuenta Tesla") }
    }
    Text("Nota: los valores visibles son demostrativos, no datos reales del vehículo.", color = Muted, fontSize = 11.sp)
}
@Composable fun AlertsScreen() {
    listOf("Carga iniciada", "Carga finalizada", "Vehículo bloqueado", "Batería baja").forEachIndexed { i, s ->
        PanelCard { Text(s, color = Color.White, fontWeight = FontWeight.Bold); Text("Ejemplo visual · sin evento real", color = Muted) }
    }
}
@Composable fun HistoryScreen() {
    PanelCard { Text("Todavía no hay eventos reales", color = Color.White); Text("Cuando la integración esté activa, aquí aparecerán los avisos recibidos.", color = Muted) }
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
            Text(if(connected) "Estado local: marcada como conectada (demostración)" else "Pendiente de configuración OAuth", color = Muted)
            Button(onClick = { setConnected(false) }, colors = ButtonDefaults.buttonColors(containerColor = Red)) { Text("Desvincular / reiniciar estado") }
            Text("La vinculación real se habilitará al configurar Client ID, callback y Worker.", color = Muted, fontSize = 11.sp)
        } }
    }
}
