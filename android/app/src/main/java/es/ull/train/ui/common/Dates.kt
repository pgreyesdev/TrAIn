package es.ull.train.ui.common

import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val SPANISH = Locale("es", "ES")

/** "domingo, 6 de diciembre". */
fun todayLabel(date: LocalDate = LocalDate.now()): String =
    date.format(DateTimeFormatter.ofPattern("EEEE, d 'de' MMMM", SPANISH))

/** "2026-12-06" -> "6 dic". */
fun shortDate(iso: String): String = runCatching {
    LocalDate.parse(iso.take(10)).format(DateTimeFormatter.ofPattern("d MMM", SPANISH)).trimEnd('.')
}.getOrDefault(iso)
