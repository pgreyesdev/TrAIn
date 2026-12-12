package es.ull.train.ui.common

import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val ENGLISH = Locale.ENGLISH

/** "Sunday, December 6". */
fun todayLabel(date: LocalDate = LocalDate.now()): String =
    date.format(DateTimeFormatter.ofPattern("EEEE, MMMM d", ENGLISH))

/** "2026-12-06" -> "Dec 6". */
fun shortDate(iso: String): String = runCatching {
    LocalDate.parse(iso.take(10)).format(DateTimeFormatter.ofPattern("MMM d", ENGLISH)).trimEnd('.')
}.getOrDefault(iso)
