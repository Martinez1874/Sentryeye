package com.centryalert

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

/** Lo que hace falta para que las alertas salgan siempre, con la app cerrada y el móvil bloqueado. */
object Permissions {
    data class Item(val key: String, val title: String, val why: String, val ok: Boolean, val required: Boolean)

    fun items(context: Context): List<Item> {
        val nm = context.getSystemService(NotificationManager::class.java)
        val pm = context.getSystemService(PowerManager::class.java)
        val notif = (Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
            NotificationManagerCompat.from(context).areNotificationsEnabled()
        val full = Build.VERSION.SDK_INT < 34 || nm.canUseFullScreenIntent()
        val battery = pm.isIgnoringBatteryOptimizations(context.packageName)
        val dnd = nm.isNotificationPolicyAccessGranted
        return listOf(
            Item("notif", "Notificaciones", "Sin esto no puede salir ningún aviso.", notif, true),
            Item("full", "Alertas a pantalla completa", "Para que la alarma salga como una llamada con el móvil bloqueado.", full, true),
            Item("battery", "Sin restricciones de batería", "Para que Android no corte la conexión con tu servidor con la app cerrada.", battery, true),
            Item("dnd", "Saltar el «No molestar»", "Para que las alarmas suenen aunque tengas el «No molestar» puesto.", dnd, false),
        )
    }

    fun missing(context: Context) = items(context).any { it.required && !it.ok }

    fun open(context: Context, key: String) {
        val pkg = Uri.parse("package:" + context.packageName)
        val intent = when (key) {
            "notif" -> Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
            "full" -> if (Build.VERSION.SDK_INT >= 34) Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, pkg) else null
            "battery" -> { AlertService.askBatteryExemption(context); null }
            "dnd" -> Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)
            else -> null
        } ?: return
        runCatching { context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.onFailure {
            runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }
    }
}
