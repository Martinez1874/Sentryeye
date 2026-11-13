package com.centryalert

/** UI + PDF strings for the consent flow, per language. */
data class ConsentStrings(
    val checkbox: String,
    val link: String,
    val dialogTitle: String,
    val scrollHint: String,
    val accept: String,
    val later: String,
    val mustAccept: String,
    val accepted: String,
    val settingsItem: String,
    val settingsSubtitle: String,
    val pdfSaved: String,
    val pdfNone: String,
    val pdfError: String,
    // PDF
    val pdfTitle: String,
    val pdfIntro: String,
    val fId: String,
    val fAction: String,
    val fActionValue: String,
    val fWhenUtc: String,
    val fWhenLocal: String,
    val fVersion: String,
    val fLanguage: String,
    val fHashText: String,
    val fHashRecord: String,
    val pdfTextHeader: String,
    val pdfDisclaimerHeader: String,
    val fDisclaimerVersion: String,
    val pdfFooter: String,
)

fun strings(lang: String): ConsentStrings = when (lang) {
    "es" -> ConsentStrings(
        checkbox = "He leído y acepto la política de privacidad y el descargo de responsabilidad de SentryAlert.",
        link = "Consulta la política completa de privacidad y protección de datos",
        dialogTitle = "Política de privacidad y protección de datos",
        scrollHint = "Desliza hasta el final para poder aceptar",
        accept = "He leído y acepto",
        later = "Ahora no",
        mustAccept = "Para vincular tu cuenta Tesla primero debes leer y aceptar la política de privacidad.",
        accepted = "Consentimiento registrado. Gracias.",
        settingsItem = "Descargar y leer consentimiento",
        settingsSubtitle = "Guarda el PDF de lo que has aceptado",
        pdfSaved = "Consentimiento descargado en la carpeta Descargas",
        pdfNone = "Aún no has aceptado la política de privacidad.",
        pdfError = "No se pudo generar el PDF.",
        pdfTitle = "Certificado de consentimiento (RGPD / LOPDGDD)",
        pdfIntro = "Este documento acredita que has aceptado de forma expresa la política de privacidad de SentryAlert. Conserva una copia para tus registros.",
        fId = "Identificador de aceptación",
        fAction = "Acción",
        fActionValue = "Aceptación expresa mediante el botón «He leído y acepto»",
        fWhenUtc = "Fecha y hora (UTC)",
        fWhenLocal = "Fecha y hora (hora local)",
        fVersion = "Versión del texto aceptado",
        fLanguage = "Idioma mostrado",
        fHashText = "Huella SHA-256 del texto",
        fHashRecord = "Huella SHA-256 del registro",
        pdfTextHeader = "Texto aceptado",
        pdfDisclaimerHeader = "Descargo de responsabilidad aceptado",
        fDisclaimerVersion = "Versión del descargo aceptado",
        pdfFooter = "SentryAlert · Documento generado en tu dispositivo.",
    )
    "ca" -> ConsentStrings(
        checkbox = "He llegit i accepto la política de privadesa i el descàrrec de responsabilitat de SentryAlert.",
        link = "Consulta la política completa de privadesa i protecció de dades",
        dialogTitle = "Política de privadesa i protecció de dades",
        scrollHint = "Llisca fins al final per poder acceptar",
        accept = "He llegit i accepto",
        later = "Ara no",
        mustAccept = "Per vincular el teu compte Tesla primer has de llegir i acceptar la política de privadesa.",
        accepted = "Consentiment registrat. Gràcies.",
        settingsItem = "Descarregar i llegir el consentiment",
        settingsSubtitle = "Desa el PDF del que has acceptat",
        pdfSaved = "Consentiment desat a la carpeta Baixades",
        pdfNone = "Encara no has acceptat la política de privadesa.",
        pdfError = "No s'ha pogut generar el PDF.",
        pdfTitle = "Certificat de consentiment (RGPD / LOPDGDD)",
        pdfIntro = "Aquest document acredita que has acceptat de manera expressa la política de privadesa de SentryAlert. Conserva'n una còpia per als teus registres.",
        fId = "Identificador d'acceptació",
        fAction = "Acció",
        fActionValue = "Acceptació expressa amb el botó «He llegit i accepto»",
        fWhenUtc = "Data i hora (UTC)",
        fWhenLocal = "Data i hora (hora local)",
        fVersion = "Versió del text acceptat",
        fLanguage = "Idioma mostrat",
        fHashText = "Empremta SHA-256 del text",
        fHashRecord = "Empremta SHA-256 del registre",
        pdfTextHeader = "Text acceptat",
        pdfDisclaimerHeader = "Descàrrec de responsabilitat acceptat",
        fDisclaimerVersion = "Versió del descàrrec acceptat",
        pdfFooter = "SentryAlert · Document generat al teu dispositiu.",
    )
    else -> ConsentStrings(
        checkbox = "I have read and accept the SentryAlert privacy policy and liability disclaimer.",
        link = "Read the full privacy and data protection policy",
        dialogTitle = "Privacy and data protection policy",
        scrollHint = "Scroll to the end to be able to accept",
        accept = "I have read and accept",
        later = "Not now",
        mustAccept = "To link your Tesla account you must first read and accept the privacy policy.",
        accepted = "Consent recorded. Thank you.",
        settingsItem = "Download and read consent",
        settingsSubtitle = "Save the PDF of what you accepted",
        pdfSaved = "Consent saved to your Downloads folder",
        pdfNone = "You have not accepted the privacy policy yet.",
        pdfError = "The PDF could not be generated.",
        pdfTitle = "Consent certificate (GDPR)",
        pdfIntro = "This document certifies that you expressly accepted the SentryAlert privacy policy. Keep a copy for your records.",
        fId = "Acceptance identifier",
        fAction = "Action",
        fActionValue = "Express acceptance via the \"I have read and accept\" button",
        fWhenUtc = "Date and time (UTC)",
        fWhenLocal = "Date and time (local)",
        fVersion = "Version of the accepted text",
        fLanguage = "Language shown",
        fHashText = "SHA-256 fingerprint of the text",
        fHashRecord = "SHA-256 fingerprint of the record",
        pdfTextHeader = "Accepted text",
        pdfDisclaimerHeader = "Accepted liability disclaimer",
        fDisclaimerVersion = "Version of the accepted disclaimer",
        pdfFooter = "SentryAlert · Document generated on your device.",
    )
}

/** The versioned policy text. Honest and complete: it discloses every category processed. */
fun legalText(lang: String): String = when (lang) {
    "es" -> ES_LEGAL
    "ca" -> CA_LEGAL
    else -> EN_LEGAL
}

private val ES_LEGAL = """
POLÍTICA DE PRIVACIDAD Y PROTECCIÓN DE DATOS DE SENTRYALERT
Versión ${Consent.LEGAL_VERSION} · ${Consent.LEGAL_DATE}

Esta política explica qué datos trata SentryAlert, con qué finalidad y qué derechos tienes. Al pulsar «He leído y acepto» das tu consentimiento expreso e informado al tratamiento aquí descrito.

1. RESPONSABLE DEL TRATAMIENTO
El responsable es el titular de la aplicación SentryAlert. Contacto: [correo de contacto del responsable].

2. QUÉ DATOS TRATAMOS
a) Identificadores de cuenta y de dispositivo: un identificador interno que asocia tu teléfono con tu autorización, sin recoger tu nombre.
b) Datos técnicos de conexión: cada vez que la app se comunica con el servidor se registran datos técnicos necesarios para prestar y proteger el servicio, incluidos la dirección IP desde la que te conectas, una ubicación aproximada (país y ciudad) derivada de esa IP, el sistema operativo, el modelo del teléfono, la versión de la app y la fecha y hora.
c) Datos del vehículo Tesla: con la autorización que concedes en la web oficial de Tesla, la app consulta mediante la Fleet API oficial el estado del vehículo (nombre y VIN, estado de conexión, nivel de batería y autonomía, bloqueo, Modo Centinela, temperaturas interior y exterior y presión de los neumáticos). SentryAlert NO solicita el permiso de ubicación del vehículo ni muestra su posición en un mapa.
d) Evidencia de consentimiento: para acreditar el cumplimiento legal se guarda un registro de tu aceptación (identificador único, fecha y hora, versión del texto, idioma, dispositivo, datos técnicos de conexión y una huella criptográfica).

3. FINALIDAD
Tratamos estos datos para: prestar el servicio de avisos y estado del vehículo; enviarte notificaciones; mantener la seguridad del servicio y prevenir abusos; y acreditar que disponemos de tu consentimiento.

4. BASE JURÍDICA (art. 6 RGPD)
El tratamiento de los datos del vehículo Tesla se basa en tu consentimiento (art. 6.1.a), que puedes retirar en cualquier momento. El tratamiento de los datos técnicos de conexión se basa en la ejecución del servicio que solicitas y en el interés legítimo en mantenerlo seguro y funcional (art. 6.1.b y 6.1.f).

5. DESTINATARIOS Y ENCARGADOS
Para funcionar, el servicio se apoya en proveedores que actúan como encargados del tratamiento: Cloudflare (infraestructura del servidor), Tesla (origen de los datos del vehículo, bajo tu propia cuenta), Google Firebase (envío de notificaciones) y un servidor propio del responsable para la recepción de telemetría. No vendemos tus datos ni los cedemos a terceros con fines publicitarios.

6. TRANSFERENCIAS INTERNACIONALES
Algunos encargados (como Cloudflare o Google) pueden tratar datos fuera del Espacio Económico Europeo, siempre con las garantías adecuadas previstas en el RGPD.

7. CONSERVACIÓN
Conservamos los datos del vehículo mientras tu cuenta esté vinculada; los registros técnicos de conexión durante un máximo de 90 días; y la evidencia de consentimiento durante el tiempo necesario para acreditar el cumplimiento. Al desvincular la cuenta se eliminan tus datos del vehículo.

8. TUS DERECHOS
Puedes ejercer en cualquier momento tus derechos de acceso, rectificación, supresión, oposición, limitación y portabilidad, así como retirar tu consentimiento, sin que ello afecte a la licitud del tratamiento previo. Para retirar el consentimiento, desvincula tu cuenta desde Ajustes o revoca el acceso en auth.tesla.com/user/revoke/consent. También puedes descargar desde Ajustes el certificado de lo que aceptaste. Si consideras que no se respetan tus derechos, puedes reclamar ante la Agencia Española de Protección de Datos (www.aepd.es).

9. SEGURIDAD
Los datos viajan cifrados y el token de acceso se guarda cifrado en tu teléfono. SentryAlert no sustituye a la app oficial de Tesla ni a un sistema de alarma; los avisos pueden retrasarse o no llegar.

Al pulsar «He leído y acepto» confirmas que has leído esta política en su totalidad y aceptas el tratamiento de tus datos tal y como aquí se describe.
""".trim()

private val CA_LEGAL = """
POLÍTICA DE PRIVADESA I PROTECCIÓ DE DADES DE SENTRYALERT
Versió ${Consent.LEGAL_VERSION} · ${Consent.LEGAL_DATE}

Aquesta política explica quines dades tracta SentryAlert, amb quina finalitat i quins drets tens. En prémer «He llegit i accepto» dones el teu consentiment exprés i informat al tractament que s'hi descriu.

1. RESPONSABLE DEL TRACTAMENT
El responsable és el titular de l'aplicació SentryAlert. Contacte: [correu de contacte del responsable].

2. QUINES DADES TRACTEM
a) Identificadors de compte i de dispositiu: un identificador intern que associa el teu telèfon amb la teva autorització, sense recollir el teu nom.
b) Dades tècniques de connexió: cada cop que l'app es comunica amb el servidor es registren dades tècniques necessàries per prestar i protegir el servei, incloses l'adreça IP des de la qual et connectes, una ubicació aproximada (país i ciutat) derivada d'aquesta IP, el sistema operatiu, el model del telèfon, la versió de l'app i la data i hora.
c) Dades del vehicle Tesla: amb l'autorització que concedeixes al web oficial de Tesla, l'app consulta mitjançant la Fleet API oficial l'estat del vehicle (nom i VIN, estat de connexió, nivell de bateria i autonomia, bloqueig, Mode Sentinella, temperatures interior i exterior i pressió dels pneumàtics). SentryAlert NO sol·licita el permís d'ubicació del vehicle ni mostra la seva posició en un mapa.
d) Evidència de consentiment: per acreditar el compliment legal es desa un registre de la teva acceptació (identificador únic, data i hora, versió del text, idioma, dispositiu, dades tècniques de connexió i una empremta criptogràfica).

3. FINALITAT
Tractem aquestes dades per: prestar el servei d'avisos i estat del vehicle; enviar-te notificacions; mantenir la seguretat del servei i prevenir abusos; i acreditar que disposem del teu consentiment.

4. BASE JURÍDICA (art. 6 RGPD)
El tractament de les dades del vehicle Tesla es basa en el teu consentiment (art. 6.1.a), que pots retirar en qualsevol moment. El tractament de les dades tècniques de connexió es basa en l'execució del servei que sol·licites i en l'interès legítim a mantenir-lo segur i funcional (art. 6.1.b i 6.1.f).

5. DESTINATARIS I ENCARREGATS
Per funcionar, el servei es recolza en proveïdors que actuen com a encarregats del tractament: Cloudflare (infraestructura del servidor), Tesla (origen de les dades del vehicle, sota el teu compte), Google Firebase (enviament de notificacions) i un servidor propi del responsable per a la recepció de telemetria. No venem les teves dades ni les cedim a tercers amb finalitats publicitàries.

6. TRANSFERÈNCIES INTERNACIONALS
Alguns encarregats (com Cloudflare o Google) poden tractar dades fora de l'Espai Econòmic Europeu, sempre amb les garanties adequades previstes al RGPD.

7. CONSERVACIÓ
Conservem les dades del vehicle mentre el teu compte estigui vinculat; els registres tècnics de connexió durant un màxim de 90 dies; i l'evidència de consentiment durant el temps necessari per acreditar el compliment. En desvincular el compte s'eliminen les teves dades del vehicle.

8. ELS TEUS DRETS
Pots exercir en qualsevol moment els drets d'accés, rectificació, supressió, oposició, limitació i portabilitat, i retirar el teu consentiment, sense que això afecti la licitud del tractament previ. Per retirar el consentiment, desvincula el compte des d'Ajustaments o revoca l'accés a auth.tesla.com/user/revoke/consent. També pots descarregar des d'Ajustaments el certificat del que vas acceptar. Si consideres que no es respecten els teus drets, pots reclamar davant l'Agència Espanyola de Protecció de Dades (www.aepd.es).

9. SEGURETAT
Les dades viatgen xifrades i el token d'accés es desa xifrat al teu telèfon. SentryAlert no substitueix l'app oficial de Tesla ni un sistema d'alarma; els avisos es poden retardar o no arribar.

En prémer «He llegit i accepto» confirmes que has llegit aquesta política en la seva totalitat i acceptes el tractament de les teves dades tal com aquí es descriu.
""".trim()

private val EN_LEGAL = """
SENTRYALERT PRIVACY AND DATA PROTECTION POLICY
Version ${Consent.LEGAL_VERSION} · ${Consent.LEGAL_DATE}

This policy explains what data SentryAlert processes, for what purpose and what rights you have. By tapping "I have read and accept" you give your express, informed consent to the processing described here.

1. DATA CONTROLLER
The controller is the owner of the SentryAlert application. Contact: [controller contact email].

2. WHAT DATA WE PROCESS
a) Account and device identifiers: an internal identifier linking your phone to your authorization, without collecting your name.
b) Technical connection data: every time the app talks to the server, technical data needed to provide and secure the service is recorded, including the IP address you connect from, an approximate location (country and city) derived from that IP, the operating system, phone model, app version and the date and time.
c) Tesla vehicle data: with the authorization you grant on Tesla's official website, the app queries the official Fleet API for the vehicle's state (name and VIN, connection state, battery level and range, lock status, Sentry Mode, inside and outside temperatures and tyre pressures). SentryAlert does NOT request the vehicle's location permission and does not show its position on a map.
d) Consent evidence: to demonstrate legal compliance, a record of your acceptance is stored (unique identifier, date and time, text version, language, device, technical connection data and a cryptographic fingerprint).

3. PURPOSE
We process this data to: provide the vehicle alerts and status service; send you notifications; keep the service secure and prevent abuse; and demonstrate that we have your consent.

4. LEGAL BASIS (Art. 6 GDPR)
Processing of Tesla vehicle data is based on your consent (Art. 6.1.a), which you can withdraw at any time. Processing of technical connection data is based on performance of the service you request and the legitimate interest in keeping it secure and functional (Art. 6.1.b and 6.1.f).

5. RECIPIENTS AND PROCESSORS
To operate, the service relies on providers acting as data processors: Cloudflare (server infrastructure), Tesla (source of the vehicle data, under your own account), Google Firebase (notification delivery) and a server owned by the controller for telemetry reception. We do not sell your data or share it with third parties for advertising.

6. INTERNATIONAL TRANSFERS
Some processors (such as Cloudflare or Google) may process data outside the European Economic Area, always with the appropriate safeguards required by the GDPR.

7. RETENTION
We keep vehicle data while your account is linked; technical connection logs for up to 90 days; and consent evidence for as long as needed to demonstrate compliance. Unlinking the account deletes your vehicle data.

8. YOUR RIGHTS
You may exercise at any time your rights of access, rectification, erasure, objection, restriction and portability, and withdraw your consent, without affecting the lawfulness of prior processing. To withdraw consent, unlink your account from Settings or revoke access at auth.tesla.com/user/revoke/consent. You can also download the certificate of what you accepted from Settings. If you believe your rights are not respected, you may lodge a complaint with your data protection authority (in Spain, the AEPD, www.aepd.es).

9. SECURITY
Data travels encrypted and the access token is stored encrypted on your phone. SentryAlert does not replace Tesla's official app or an alarm system; alerts may be delayed or fail to arrive.

By tapping "I have read and accept" you confirm that you have read this policy in full and accept the processing of your data as described here.
""".trim()

/** The versioned liability disclaimer, accepted together with the privacy policy. */
fun disclaimerText(lang: String): String = when (lang) {
    "es" -> ES_DISCLAIMER
    "ca" -> CA_DISCLAIMER
    else -> EN_DISCLAIMER
}

private val ES_DISCLAIMER = """
DESCARGO DE RESPONSABILIDAD Y CONDICIONES DE USO DE SENTRYALERT
Versión ${Consent.DISCLAIMER_VERSION} · ${Consent.LEGAL_DATE}

Al pulsar «He leído y acepto» declaras haber leído y aceptado este descargo de responsabilidad, además de la política de privacidad.

1. APLICACIÓN INDEPENDIENTE
SentryAlert es una aplicación independiente y no oficial. No está afiliada, patrocinada ni respaldada por Tesla, Inc. ni por ninguna de sus filiales. «Tesla», «Model S/3/X/Y», «Cybertruck» y «Modo Centinela» son marcas de sus respectivos titulares y se usan solo con fines descriptivos.

2. HERRAMIENTA INFORMATIVA, NO UN SISTEMA DE SEGURIDAD
SentryAlert es una herramienta meramente informativa y de conveniencia. NO es un sistema de alarma, de seguridad, antirrobo, de emergencia ni de respuesta rápida, y no sustituye a la aplicación oficial de Tesla ni a ningún dispositivo o servicio de seguridad. No debes confiar en ella para la protección de personas o bienes.

3. SIN GARANTÍA DE DISPONIBILIDAD NI DE AVISOS
El funcionamiento depende de terceros ajenos al responsable (la Fleet API y los servidores de Tesla, la cobertura de datos, Google Firebase y la red del dispositivo). Por ello, los avisos pueden retrasarse, llegar incompletos, duplicados o no llegar, y los datos mostrados pueden ser inexactos o no estar actualizados. El servicio puede interrumpirse o finalizar en cualquier momento.

4. EXENCIÓN DE GARANTÍAS
El servicio se presta «tal cual» y «según disponibilidad», sin garantías de ningún tipo, expresas o implícitas, incluidas las de idoneidad para un fin concreto, exactitud o funcionamiento ininterrumpido, en la máxima medida permitida por la ley.

5. LIMITACIÓN DE RESPONSABILIDAD
En la máxima medida permitida por la ley aplicable, el responsable no será responsable de daños o perjuicios directos o indirectos, incidentales o consecuentes (como robo, hurto, daños al vehículo, pérdidas económicas o un aviso no recibido o recibido con retraso) derivados del uso o de la imposibilidad de uso de SentryAlert. Nada de lo aquí dispuesto excluye la responsabilidad que no pueda excluirse legalmente ni afecta a los derechos que te reconozca como consumidor la normativa imperativa.

6. RESPONSABILIDAD DEL USUARIO
Eres responsable del uso lícito de la app, de tu cuenta Tesla y de las autorizaciones que concedes. Declaras que solo vincularás y vigilarás vehículos de tu propiedad o para los que tengas autorización expresa del titular. El uso para vigilar vehículos ajenos sin autorización queda prohibido.

7. ACEPTACIÓN
La aceptación de este descargo es condición necesaria para usar SentryAlert. Si no estás de acuerdo, no vincules tu cuenta ni utilices la aplicación.
""".trim()

private val CA_DISCLAIMER = """
DESCÀRREC DE RESPONSABILITAT I CONDICIONS D'ÚS DE SENTRYALERT
Versió ${Consent.DISCLAIMER_VERSION} · ${Consent.LEGAL_DATE}

En prémer «He llegit i accepto» declares haver llegit i acceptat aquest descàrrec de responsabilitat, a més de la política de privadesa.

1. APLICACIÓ INDEPENDENT
SentryAlert és una aplicació independent i no oficial. No està afiliada, patrocinada ni avalada per Tesla, Inc. ni per cap de les seves filials. «Tesla», «Model S/3/X/Y», «Cybertruck» i «Mode Sentinella» són marques dels seus titulars respectius i s'usen només amb finalitats descriptives.

2. EINA INFORMATIVA, NO UN SISTEMA DE SEGURETAT
SentryAlert és una eina merament informativa i de conveniència. NO és un sistema d'alarma, de seguretat, antirobatori, d'emergència ni de resposta ràpida, i no substitueix l'aplicació oficial de Tesla ni cap dispositiu o servei de seguretat. No hi has de confiar per a la protecció de persones o béns.

3. SENSE GARANTIA DE DISPONIBILITAT NI D'AVISOS
El funcionament depèn de tercers aliens al responsable (la Fleet API i els servidors de Tesla, la cobertura de dades, Google Firebase i la xarxa del dispositiu). Per això, els avisos es poden retardar, arribar incomplets, duplicats o no arribar, i les dades mostrades poden ser inexactes o no estar actualitzades. El servei es pot interrompre o finalitzar en qualsevol moment.

4. EXEMPCIÓ DE GARANTIES
El servei es presta «tal com és» i «segons disponibilitat», sense garanties de cap mena, expresses o implícites, incloses les d'idoneïtat per a una finalitat concreta, exactitud o funcionament ininterromput, en la màxima mesura permesa per la llei.

5. LIMITACIÓ DE RESPONSABILITAT
En la màxima mesura permesa per la llei aplicable, el responsable no serà responsable de danys o perjudicis directes o indirectes, incidentals o conseqüents (com ara robatori, furt, danys al vehicle, pèrdues econòmiques o un avís no rebut o rebut amb retard) derivats de l'ús o de la impossibilitat d'ús de SentryAlert. Res del que aquí es disposa no exclou la responsabilitat que no es pugui excloure legalment ni afecta els drets que et reconegui com a consumidor la normativa imperativa.

6. RESPONSABILITAT DE L'USUARI
Ets responsable de l'ús lícit de l'app, del teu compte Tesla i de les autoritzacions que concedeixes. Declares que només vincularàs i vigilaràs vehicles de la teva propietat o per als quals tinguis autorització expressa del titular. L'ús per vigilar vehicles aliens sense autorització queda prohibit.

7. ACCEPTACIÓ
L'acceptació d'aquest descàrrec és condició necessària per usar SentryAlert. Si no hi estàs d'acord, no vinculis el teu compte ni utilitzis l'aplicació.
""".trim()

private val EN_DISCLAIMER = """
SENTRYALERT LIABILITY DISCLAIMER AND TERMS OF USE
Version ${Consent.DISCLAIMER_VERSION} · ${Consent.LEGAL_DATE}

By tapping "I have read and accept" you declare that you have read and accepted this liability disclaimer, in addition to the privacy policy.

1. INDEPENDENT APPLICATION
SentryAlert is an independent, unofficial application. It is not affiliated with, sponsored by or endorsed by Tesla, Inc. or any of its affiliates. "Tesla", "Model S/3/X/Y", "Cybertruck" and "Sentry Mode" are trademarks of their respective owners and are used for descriptive purposes only.

2. INFORMATIONAL TOOL, NOT A SECURITY SYSTEM
SentryAlert is a purely informational, convenience tool. It is NOT an alarm, security, anti-theft, emergency or rapid-response system, and it does not replace Tesla's official app or any security device or service. You must not rely on it for the protection of people or property.

3. NO GUARANTEE OF AVAILABILITY OR ALERTS
Operation depends on third parties outside the controller's control (Tesla's Fleet API and servers, data coverage, Google Firebase and the device network). Alerts may therefore be delayed, incomplete, duplicated or fail to arrive, and the data shown may be inaccurate or out of date. The service may be interrupted or discontinued at any time.

4. DISCLAIMER OF WARRANTIES
The service is provided "as is" and "as available", without warranties of any kind, express or implied, including fitness for a particular purpose, accuracy or uninterrupted operation, to the maximum extent permitted by law.

5. LIMITATION OF LIABILITY
To the maximum extent permitted by applicable law, the controller shall not be liable for any direct or indirect, incidental or consequential loss or damage (such as theft, vehicle damage, financial loss or an alert not received or received late) arising from the use of, or inability to use, SentryAlert. Nothing herein excludes liability that cannot be excluded by law or affects your mandatory consumer rights.

6. USER RESPONSIBILITY
You are responsible for the lawful use of the app, your Tesla account and the authorizations you grant. You declare that you will only link and monitor vehicles that you own or for which you have the owner's express authorization. Using it to monitor other people's vehicles without authorization is prohibited.

7. ACCEPTANCE
Acceptance of this disclaimer is a condition for using SentryAlert. If you do not agree, do not link your account or use the application.
""".trim()
