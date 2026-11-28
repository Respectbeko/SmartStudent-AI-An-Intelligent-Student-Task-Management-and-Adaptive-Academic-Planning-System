import pytest

from app.agents.chat_orchestrator import detect_chat_intents


def test_task_list_question_does_not_extract():
    result = detect_chat_intents("What tasks do I have?")

    assert result.retrieve_tasks is True
    assert result.extract_tasks is False


def test_greeting_does_not_extract_or_retrieve():
    result = detect_chat_intents("Hello, how are you?")

    assert result.retrieve_tasks is False
    assert result.extract_tasks is False


def test_unrelated_question_does_not_extract_or_retrieve():
    result = detect_chat_intents("What's the weather like today?")

    assert result.retrieve_tasks is False
    assert result.extract_tasks is False


def test_clear_academic_task_triggers_extraction():
    result = detect_chat_intents(
        "I have a Database project due December 4."
    )

    assert result.retrieve_tasks is False
    assert result.extract_tasks is True


def test_exam_message_triggers_extraction():
    result = detect_chat_intents("I have a networking exam next week.")

    assert result.extract_tasks is True


def test_message_with_both_intents():
    result = detect_chat_intents(
        "I have an exam next week. What other tasks do I have?"
    )

    assert result.retrieve_tasks is True
    assert result.extract_tasks is True


def test_show_unfinished_tasks_is_retrieval_only():
    result = detect_chat_intents("Show my unfinished tasks.")

    assert result.retrieve_tasks is True
    assert result.extract_tasks is False


def test_due_question_is_retrieval_only():
    result = detect_chat_intents("What is due?")

    assert result.retrieve_tasks is True
    assert result.extract_tasks is False


def test_polite_phrase_is_not_an_academic_task():
    result = detect_chat_intents("Of course, thanks!")

    assert result.extract_tasks is False


def test_question_about_an_existing_exam_does_not_extract():
    result = detect_chat_intents("When is my exam?")

    assert result.extract_tasks is False


def test_yes_no_question_about_an_exam_does_not_extract():
    result = detect_chat_intents("Do I have an exam tomorrow?")

    assert result.extract_tasks is False


def test_how_to_study_question_does_not_extract():
    result = detect_chat_intents("How should I study?")

    assert result.extract_tasks is False


def test_explicit_add_request_does_extract():
    result = detect_chat_intents("Can you add my exam to the list?")

    assert result.extract_tasks is True


def test_submit_question_is_retrieval_only():
    result = detect_chat_intents("What do I have to submit?")

    assert result.retrieve_tasks is True
    assert result.extract_tasks is False


def test_follow_up_uses_history_context():
    history = [
        {
            "role": "user",
            "content": "I have a database project and a networking exam.",
        },
        {
            "role": "assistant",
            "content": "I identified 2 potential academic task(s).",
        },
    ]

    result = detect_chat_intents(
        "The second one is due Friday.",
        history=history,
    )

    assert result.extract_tasks is True


def test_follow_up_without_history_does_not_extract():
    result = detect_chat_intents("The second one is due Friday.")

    assert result.extract_tasks is False


# --- Work the student actually has to do ------------------------------------


def test_need_to_finish_assignment_extracts():
    result = detect_chat_intents("I need to finish my assignment.")

    assert result.extract_tasks is True


def test_have_to_submit_report_tomorrow_extracts():
    result = detect_chat_intents("I have to submit the report tomorrow.")

    assert result.extract_tasks is True


def test_open_lab_with_time_marker_extracts():
    result = detect_chat_intents("I have a chemistry lab on Tuesday.")

    assert result.extract_tasks is True


def test_negated_completed_work_still_extracts():
    result = detect_chat_intents("I haven't finished my assignment yet.")

    assert result.extract_tasks is True


def test_remind_me_request_extracts():
    result = detect_chat_intents("Remind me to submit my report.")

    assert result.extract_tasks is True


def test_declarative_add_request_extracts():
    result = detect_chat_intents("Add my exam to the list.")

    assert result.extract_tasks is True


# --- False positives: academic context, not a task --------------------------


def test_studying_a_subject_does_not_extract():
    result = detect_chat_intents("I study computer science.")

    assert result.extract_tasks is False


def test_mentioning_a_professor_does_not_extract():
    result = detect_chat_intents("I met my professor today.")

    assert result.extract_tasks is False


def test_general_academic_interest_does_not_extract():
    result = detect_chat_intents("I'm interested in AI research.")

    assert result.extract_tasks is False


def test_describing_lectures_does_not_extract():
    result = detect_chat_intents("My professor gives great lectures.")

    assert result.extract_tasks is False


def test_enrolling_in_a_course_does_not_extract():
    result = detect_chat_intents(
        "I'm taking a computer science course this semester."
    )

    assert result.extract_tasks is False


def test_asking_about_research_does_not_extract():
    result = detect_chat_intents("What research are you working on?")

    assert result.extract_tasks is False


# --- False positives: work that is already done -----------------------------


def test_finished_assignment_does_not_extract():
    result = detect_chat_intents("I finished my assignment yesterday.")

    assert result.extract_tasks is False


def test_submitted_assignment_does_not_extract():
    result = detect_chat_intents("I submitted my assignment.")

    assert result.extract_tasks is False


def test_done_with_project_does_not_extract():
    result = detect_chat_intents("I am done with my project.")

    assert result.extract_tasks is False


def test_attended_lecture_does_not_extract():
    result = detect_chat_intents("I attended the lecture last week.")

    assert result.extract_tasks is False


# --- Follow-up history must name a real deliverable ------------------------


def test_follow_up_with_academic_context_history_does_not_extract():
    history = [
        {"role": "user", "content": "I study computer science."},
    ]

    result = detect_chat_intents(
        "The second one is due Friday.",
        history=history,
    )

    assert result.extract_tasks is False


def test_follow_up_with_deliverable_history_extracts():
    history = [
        {
            "role": "user",
            "content": "I have to submit two reports this week.",
        },
    ]

    result = detect_chat_intents(
        "The second one is due Friday.",
        history=history,
    )

    assert result.extract_tasks is True


def test_follow_up_with_professor_history_does_not_extract():
    history = [
        {"role": "user", "content": "I met my professor today."},
    ]

    result = detect_chat_intents(
        "The second one is due Friday.",
        history=history,
    )

    assert result.extract_tasks is False


@pytest.mark.parametrize(
    "message",
    [
        # The splitter cuts at "also"/"and", leaving "have a quiz ..."
        # without its subject; that is a statement, not a question.
        "I also have a chemistry quiz on Friday",
        "Help me plan my week, I also have a chemistry quiz on Friday",
        "I study physics and have an exam next week",
        "I also have to submit my lab report by Monday",
        "She said I also have another essay due tomorrow",
    ],
)
def test_a_clause_cut_off_its_subject_still_extracts(message):
    assert detect_chat_intents(message).extract_tasks is True


@pytest.mark.parametrize(
    "message",
    [
        "Have I got any exams?",
        "Has the exam been graded?",
        "Have a look at my essay",
        "have a go at my lab report",
        "I also have a question about recursion",
    ],
)
def test_questions_and_requests_still_do_not_extract(message):
    assert detect_chat_intents(message).extract_tasks is False
