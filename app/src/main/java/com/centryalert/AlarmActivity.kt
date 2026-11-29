package com.centryalert

import android.app.KeyguardManager
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.os.Build
import android.os.Bundle
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date

/**
 * Alerta a pantalla completa, como una llamada: se enciende la pantalla aunque esté bloqueada,
 * suena con el volumen de alarma (también en silencio) y vibra hasta que se pulsa o pasa un minuto.
 */
class AlarmActivity : ComponentActivity() {
    private var player: MediaPlayer? = null
    private var vibrator: Vibrator? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON or
                    WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD
            )
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        show(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        show(intent)
    }

    private fun show(intent: Intent) {
        val title = intent.getStringExtra(EXTRA_TITLE) ?: "Aviso de SentryEye"
        val detail = intent.getStringExtra(EXTRA_DETAIL).orEmpty()
        val time = intent.getLongExtra(EXTRA_TIME, System.currentTimeMillis())
        val id = intent.getIntExtra(EXTRA_NOTIF, 0)
        ring()
        setContent {
            LaunchedEffect(time) { delay(60_000); silence() }
            Box(
                Modifier.fillMaxSize()
                    .background(Brush.verticalGradient(listOf(Color(0xFF5A0508), Color(0xFF161819), Color(0xFF0B0C0D))))
                    .systemBarsPadding()
                    .padding(28.dp)
            ) {
                Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
                    Spacer(Modifier.height(36.dp))
                    Text("SentryEye", color = Color.White.copy(alpha = .75f), fontSize = 17.sp)
                    Spacer(Modifier.height(28.dp))
                    Image(painterResource(R.drawable.app_icon), null, Modifier.size(132.dp).clip(RoundedCornerShape(30.dp)))
                    Spacer(Modifier.height(28.dp))
                    Text(title, color = Color.White, fontSize = 30.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center, lineHeight = 36.sp)
                    Spacer(Modifier.height(12.dp))
                    if (detail.isNotBlank()) Text(detail, color = Color.White.copy(alpha = .85f), fontSize = 17.sp, textAlign = TextAlign.Center, lineHeight = 23.sp)
                    Spacer(Modifier.height(10.dp))
                    Text(SimpleDateFormat("HH:mm · d MMM", ES_LOCALE).format(Date(time)), color = Color.White.copy(alpha = .6f), fontSize = 15.sp)
                    Spacer(Modifier.weight(1f))
                    Button(
                        onClick = { close(id, open = true) },
                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFE82127), contentColor = Color.White),
                        shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth().height(58.dp),
                    ) { Text("Ver en la app", fontSize = 18.sp, fontWeight = FontWeight.SemiBold) }
                    Spacer(Modifier.height(12.dp))
                    OutlinedButton(
                        onClick = { close(id, open = false) },
                        shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth().height(54.dp),
                    ) { Text("Silenciar", color = Color.White, fontSize = 17.sp) }
                    Spacer(Modifier.height(18.dp))
                    Box(Modifier.size(6.dp).background(Color.White.copy(alpha = .3f), CircleShape))
                }
            }
        }
    }

    private fun ring() {
        silence()
        runCatching {
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM) ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
            player = MediaPlayer().apply {
                setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                setDataSource(this@AlarmActivity, uri)
                isLooping = true
                prepare()
                start()
            }
        }
        runCatching {
            vibrator = if (Build.VERSION.SDK_INT >= 31) getSystemService(VibratorManager::class.java).defaultVibrator
            else @Suppress("DEPRECATION") getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
            vibrator?.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 700, 400, 700, 400, 1200, 800), 0))
        }
    }

    private fun silence() {
        runCatching { player?.stop(); player?.release() }
        player = null
        runCatching { vibrator?.cancel() }
    }

    private fun close(id: Int, open: Boolean) {
        silence()
        getSystemService(NotificationManager::class.java).cancel(id)
        if (open) {
            val km = getSystemService(KeyguardManager::class.java)
            val go = { startActivity(Intent(this, MainActivity::class.java).putExtra("open_tab", "Alertas").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)) }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && km.isKeyguardLocked) {
                km.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
                    override fun onDismissSucceeded() { go(); finish() }
                    override fun onDismissCancelled() { finish() }
                })
                return
            }
            go()
        }
        finish()
    }

    override fun onDestroy() {
        silence()
        super.onDestroy()
    }

    companion object {
        const val EXTRA_TITLE = "title"
        const val EXTRA_DETAIL = "detail"
        const val EXTRA_TIME = "time"
        const val EXTRA_NOTIF = "notif"
    }
}
