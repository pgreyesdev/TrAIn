package es.ull.train.ui

import es.ull.train.data.Exercise
import es.ull.train.data.MuscleGroup
import es.ull.train.data.Program
import es.ull.train.data.ProgramDay
import es.ull.train.data.ProgramExercise
import es.ull.train.ui.routine.RoutineExercise
import es.ull.train.ui.routine.RoutineRules
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Reglas del editor de la rutina (T26), las mismas que valida el backend. */
class RoutineRulesTest {
    private fun exercise(id: Int, mechanics: String = "compuesto", loadType: String = "externa", repsMax: Int? = 12) =
        Exercise(
            id = id, name = "Ejercicio $id", nameEn = "Exercise $id", muscleGroup = MuscleGroup(1, "Chest"),
            pattern = "p", mechanics = mechanics, equipment = "barra", loadType = loadType, laterality = "bilateral",
            incrementKg = 2.5, repsMin = 3, repsMax = repsMax, lowerBody = false, inLoadModel = true,
        )

    private fun ex(id: Int) = RoutineExercise(id, "Exercise $id")

    @Test
    fun problemsMatchTheBackendRules() {
        assertTrue(RoutineRules.problems(listOf(listOf(ex(1)), listOf(ex(2)))).isEmpty())
        assertEquals(1, RoutineRules.problems(listOf(listOf(ex(1)))).size) // one day
        assertTrue(RoutineRules.problems(listOf(listOf(ex(1)), emptyList())).single().contains("Day 2"))
        assertTrue(RoutineRules.problems(listOf(listOf(ex(1), ex(1)), listOf(ex(2)))).single().contains("repeats"))
        assertEquals(1, RoutineRules.problems(List(7) { listOf(ex(1)) }).size)
    }

    @Test
    fun defaultsDependOnGoalAndType() {
        val strength = RoutineRules.defaults(exercise(1), "fuerza")
        assertEquals(Triple(4, 5, 8.0), Triple(strength.sets, strength.reps, strength.rpe))
        val plank = RoutineRules.defaults(exercise(9, "aislamiento", "tiempo", null), "hipertrofia")
        assertEquals(30, plank.reps)
        assertTrue(plank.timed)
        // Reps fitted to the exercise range.
        assertEquals(8, RoutineRules.defaults(exercise(3, repsMax = 8), "perdida_grasa").reps)
    }

    @Test
    fun roundTripToTheRequest() {
        val program = Program(
            id = 1, userId = 1, split = "full_body", startDate = "2026-12-01", nextDay = 1,
            days = listOf(
                ProgramDay(2, listOf(ProgramExercise(1, 7, "Row", "externa", 3, 10, null))),
                ProgramDay(1, listOf(
                    ProgramExercise(2, 13, "Squat", "externa", 4, 6, 8.0),
                    ProgramExercise(1, 1, "Bench", "externa", 3, 8, 8.5),
                )),
            ),
        )
        val days = RoutineRules.fromProgram(program, mapOf(1 to exercise(1)))
        assertEquals(listOf(listOf(1, 13), listOf(7)), days.map { d -> d.map { it.exerciseId } })
        assertEquals("Exercise 1", days[0][0].name) // English name from the catalog
        val update = RoutineRules.toUpdate(days)
        assertEquals(listOf(3, 4), update.days[0].exercises.map { it.targetSets })
        assertEquals(null, update.days[1].exercises[0].targetRpe)
    }
}
