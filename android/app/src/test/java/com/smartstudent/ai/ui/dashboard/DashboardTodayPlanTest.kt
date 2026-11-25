package com.smartstudent.ai.ui.dashboard

import com.smartstudent.ai.data.AppException
import com.smartstudent.ai.domain.model.StudyPlan
import com.smartstudent.ai.domain.model.StudyPlanStatus
import com.smartstudent.ai.domain.model.StudySession
import com.smartstudent.ai.testing.MainDispatcherRule
import com.smartstudent.ai.testing.StubAuthRepository
import com.smartstudent.ai.testing.StubStudyPlanRepository
import com.smartstudent.ai.testing.StubTaskRepository
import com.smartstudent.ai.ui.common.UiState
import com.smartstudent.ai.ui.common.UserMessage
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import java.time.Clock
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZoneOffset

class DashboardTodayPlanTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val today = LocalDate.of(2026, 11, 30)
    private val now = today.atTime(12, 0)

    private fun session(id: String, day: LocalDate, startHour: Int, endHour: Int, endMinute: Int = 0) =
        StudySession(id, "1", "Session $id", day.atTime(startHour, 0), day.atTime(endHour, endMinute))

    private fun plan(vararg sessions: StudySession) =
        StudyPlan(id = "p1", status = StudyPlanStatus.CONFIRMED, sessions = sessions.toList())

    @Test
    fun `only today's sessions that haven't ended are shown, earliest first, at most three`() {
        val plan = plan(
            session("tomorrow", today.plusDays(1), 9, 10),
            session("late", today, 18, 19),
            session("done", today, 9, 11),
            session("running", today, 11, 12, 30),
            session("ended-now", today, 11, 12),
            session("next", today, 14, 15),
            session("evening", today, 20, 21),
        )

        assertEquals(listOf("running", "next", "late"), sessionsLeftToday(plan, now).map { it.id })
    }

    @Test
    fun `the dashboard loads today's sessions, and loads them again each time it's shown`() {
        var calls = 0
        val viewModel = viewModel(
            StubStudyPlanRepository(current = { if (++calls == 1) null else plan(session("next", today, 14, 15)) }),
        )
        assertEquals(UiState.Loading, viewModel.todayPlan.value)

        viewModel.loadTodayPlan()
        assertEquals(UiState.Empty, viewModel.todayPlan.value)

        viewModel.loadTodayPlan()
        assertEquals(listOf("next"), (viewModel.todayPlan.value as UiState.Success).data.map { it.id })
    }

    @Test
    fun `a plan with nothing left today is a success with no sessions, and a failure says why`() {
        val finished = viewModel(StubStudyPlanRepository(current = { plan(session("done", today, 9, 10)) }))
        finished.loadTodayPlan()
        assertEquals(UiState.Success(emptyList<StudySession>()), finished.todayPlan.value)

        val failing = viewModel(StubStudyPlanRepository(current = { throw AppException.Network() }))
        failing.loadTodayPlan()
        assertEquals(UiState.Error(UserMessage.Network), failing.todayPlan.value)
    }

    private fun viewModel(plans: StubStudyPlanRepository) = DashboardViewModel(
        StubTaskRepository(),
        StubAuthRepository(),
        plans,
        Clock.fixed(now.toInstant(ZoneOffset.UTC), ZoneId.of("UTC")),
    )
}
