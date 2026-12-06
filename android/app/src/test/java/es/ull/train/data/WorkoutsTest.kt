package es.ull.train.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalTime

class WorkoutsTest {
    private val program = Program(
        id = 101, userId = 7, split = "torso_pierna", startDate = "2026-09-01", nextDay = 2,
        days = listOf(
            ProgramDay(1, emptyList()),
            ProgramDay(
                2,
                listOf(
                    ProgramExercise(2, 9, "Dominadas", "corporal_lastre", 3, 6, 8.0),
                    ProgramExercise(1, 1, "Press banca con barra", "externa", 2, 8, 8.0),
                    ProgramExercise(3, 42, "Plancha", "tiempo", 2, 45, null),
                    ProgramExercise(4, 40, "Elevaciones de piernas", "corporal", 1, 12, null),
                ),
            ),
        ),
    )
    private val rec = Recommendation(
        userId = 7, date = "2026-12-06", programDay = 2, status = DayStatus.TRAIN,
        statusProbabilities = StatusProbabilities(0.8, 0.15, 0.05), fatigue = 30.0,
        loads = listOf(
            LoadRecommendation(1, "Press banca con barra", "externa", 2, 8, 8.0, "2026-12-03", 80.0, 2.5, 82.5, false),
            LoadRecommendation(9, "Dominadas", "corporal_lastre", 3, 6, 8.0, "2026-12-03", 5.0, null, null, false),
        ),
        explanation = "", questionnaireUsed = false, modelVersion = "x", generatedAt = "2026-12-06T08:00:00Z",
    )

    private fun started() = Workouts.start(7, program, rec, now = 0, date = LocalDate.of(2026, 12, 6), time = LocalTime.of(18, 30, 12, 5))

    @Test
    fun startFillsTheDayWithSuggestedLoads() {
        val d = started()
        assertEquals("2026-12-06", d.date)
        assertEquals("18:30:12", d.startTime)
        assertEquals(2, d.programDay)
        assertEquals(listOf(1, 9, 42, 40), d.exercises.map { it.exerciseId })
        val bench = d.exercises[0]
        assertEquals(listOf("82,5", "82,5"), bench.sets.map { it.load })
        assertEquals("8", bench.sets[0].reps)
        // Sin sugerencia, la última carga; sin carga en peso corporal o tiempo.
        assertEquals("5", d.exercises[1].sets[0].load)
        assertEquals("", d.exercises[2].sets[0].load)
        assertEquals("45", d.exercises[2].sets[0].reps)
        assertEquals(0, d.doneSets)
        assertEquals(8, d.totalSets)
    }

    @Test
    fun nothingDoneCannotBeSaved() {
        assertEquals(listOf("Marca como hecha al menos una serie."), Workouts.problems(started()))
    }

    @Test
    fun problemsPointToTheSet() {
        val d = started()
        val bad = d.copy(
            exercises = d.exercises.mapIndexed { i, e ->
                if (i == 0) e.copy(sets = listOf(DraftSet(load = "", reps = "8", done = true), DraftSet(load = "80", reps = "", done = true))) else e
            },
        )
        assertEquals(
            listOf("Press banca con barra, serie 1: falta la carga.", "Press banca con barra, serie 2: faltan las repeticiones."),
            Workouts.problems(bad),
        )
    }

    @Test
    fun toSessionMapsEachLoadType() {
        val d = started()
        val done = d.copy(
            exercises = d.exercises.map { e ->
                e.copy(sets = e.sets.mapIndexed { i, s -> if (i == 0) s.copy(done = true, rpe = 8.5) else s })
            },
        )
        assertTrue(Workouts.problems(done).isEmpty())
        val q = Questionnaire(sleep = 3)
        val session = Workouts.toSession(done, q, hardness = 3, notes = "  bien ", now = 65 * 60_000L)
        assertEquals(65, session.durationMin)
        assertEquals("bien", session.notes)
        assertEquals(q, session.questionnaire)
        assertEquals(101L, session.programId)
        assertEquals("18:30:12", session.startTime)
        val (bench, pullups, plank, legs) = session.sets
        assertEquals(SetIn(1, 1, 1, targetReps = 8, reps = 8, loadKg = 82.5, rpe = 8.5), bench)
        assertEquals(SetIn(9, 2, 1, targetReps = 6, reps = 6, addedKg = 5.0, rpe = 8.5), pullups)
        assertEquals(SetIn(42, 3, 1, durationS = 45, rpe = 8.5), plank)
        assertEquals(SetIn(40, 4, 1, targetReps = 12, reps = 12, rpe = 8.5), legs)
        // Cuestionario sin respuestas: no se envía.
        assertNull(Workouts.toSession(done, Questionnaire(), null, null).questionnaire)
    }

    @Test
    fun addSetCopiesThePreviousOne() {
        val e = started().exercises[0]
        val more = Workouts.addSet(e.copy(sets = e.sets.dropLast(1) + DraftSet("85", "6", 9.0, done = true)))
        assertEquals(DraftSet("85", "6", 9.0, done = false), more.sets.last())
    }

    @Test
    fun numbersAcceptCommaOrDot() {
        assertEquals(82.5, parseNumber("82,5")!!, 0.0)
        assertEquals(82.5, parseNumber(" 82.5 ")!!, 0.0)
        assertNull(parseNumber(""))
        assertEquals("82,5", numberText(82.5))
        assertEquals("80", numberText(80.0))
    }
}
