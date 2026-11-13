package com.centryalert

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Renders every screen with sample data into docs/capturas/ (run: gradle :app:recordRoborazziDebug). */
@RunWith(AndroidJUnit4::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class ScreensTest {
    private val now = 1_763_030_000_000L // 13 nov 2026, ~11:33 (Madrid)
    private val min = 60_000L

    private val car = VehicleSummary(
        vin = "5YJSA7E2XHF000000", name = "Model S", model = "Model S", state = "online", live = false,
        dataTimestamp = now / 1000, batteryLevel = 78, rangeKm = 402, chargingState = "Disconnected", chargeLimit = 90,
        minutesToFull = null, locked = true, doorsOpen = false, trunkOpen = false, frunkOpen = false, windowsOpen = false,
        sentryMode = true, insideTemp = 21.5, outsideTemp = 12.0, climateOn = false, shiftState = null,
        latitude = null, longitude = null, tpmsFl = 2.9, tpmsFr = 2.9, tpmsRl = 2.8, tpmsRr = 2.9, telemetry = true,
    )

    private val events = listOf(
        VehicleEvent(1, EventKind.MOTION, "Movimiento detectado", "El Modo Centinela ha detectado movimiento cerca del vehículo.", now - 20 * min),
        VehicleEvent(2, EventKind.SENTRY_ON, "Modo Centinela activado", "El vehículo está vigilando su entorno.", now - 75 * min),
        VehicleEvent(3, EventKind.LOCKED, "Vehículo bloqueado", "El vehículo se ha bloqueado.", now - 76 * min),
        VehicleEvent(4, EventKind.UNLOCKED, "Vehículo desbloqueado", "El vehículo se ha desbloqueado.", now - 180 * min),
        VehicleEvent(5, EventKind.ALARM, "¡Alarma de seguridad!", "Se ha disparado la alarma del vehículo.", now - 14 * 60 * min),
        VehicleEvent(6, EventKind.LOW_BATTERY, "Batería baja (20 %)", "El nivel de batería es del 19 %.", now - 16 * 60 * min),
        VehicleEvent(7, EventKind.SENTRY_OFF, "Modo Centinela desactivado", "El Modo Centinela se ha desactivado.", now - 17 * 60 * min),
    )

    @Composable
    private fun Frame(tab: String?, content: @Composable () -> Unit) {
        CompositionLocalProvider(LocalPal provides DarkPalette) {
            MaterialTheme(colorScheme = darkColorScheme(primary = Color(0xFFE82127))) {
                Column(Modifier.fillMaxSize().background(DarkPalette.bg)) {
                    Box(Modifier.weight(1f)) { content() }
                    if (tab != null) BottomNav(tab, paintAccent("red")) {}
                }
            }
        }
    }

    @Test fun bienvenida() = captureRoboImage("../docs/capturas/1-bienvenida.png") {
        Frame(null) { WelcomeScreen(linking = false, consentAccepted = false, onLink = {}, onOpenPolicy = {}, onInfo = {}) }
    }

    @Test fun inicio() = captureRoboImage("../docs/capturas/2-inicio.png") {
        Frame("Inicio") {
            HomeScreen(car, "Model S", "red", 0xFFC8102E.toInt(), now, now, null, false, false, 20, {}, {}, {}, {})
        }
    }

    @Test fun alertas() = captureRoboImage("../docs/capturas/3-alertas.png") {
        Frame("Alertas") { AlertsScreen(events, now) {} }
    }

    @Test fun historial() = captureRoboImage("../docs/capturas/4-historial.png") {
        Frame("Historial") { HistoryScreen(events, now) }
    }

    @Test fun ajustes() = captureRoboImage("../docs/capturas/5-ajustes.png") {
        Frame("Ajustes") {
            SettingsScreen(
                model = "Model S", onModel = { _, _ -> }, paint = "red", paintColor = 0xFFC8102E.toInt(), onPaint = {}, onPaintColor = {}, theme = "dark", onTheme = {},
                connected = true, onRelink = {}, onUnlink = {},
                toggles = EventKind.entries.associateWith { true }, onToggle = { _, _ -> },
                lowBattery = 20, onLowBattery = {},
            )
        }
    }

    @Config(qualifiers = "w411dp-h1500dp-xxhdpi")
    @Test fun ajustesCompleto() = captureRoboImage("../docs/capturas/6-ajustes-completo.png") {
        Frame("Ajustes") {
            SettingsScreen(
                model = "Model S", onModel = { _, _ -> }, paint = "red", paintColor = 0xFFC8102E.toInt(), onPaint = {}, onPaintColor = {}, theme = "dark", onTheme = {},
                connected = true, onRelink = {}, onUnlink = {},
                toggles = EventKind.entries.associateWith { it != EventKind.SENTRY_OFF }, onToggle = { _, _ -> },
                lowBattery = 20, onLowBattery = {},
            )
        }
    }

    @Config(qualifiers = "w411dp-h1300dp-xxhdpi")
    @Test fun inicioCompleto() = captureRoboImage("../docs/capturas/7-inicio-completo.png") {
        Frame("Inicio") {
            HomeScreen(car, "Model S", "red", 0xFFC8102E.toInt(), now, now, null, false, false, 20, {}, {}, {}, {})
        }
    }
}
