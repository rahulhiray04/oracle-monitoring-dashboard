import unittest

from assistant.intent_parser import parse_intent
from assistant.models import AssistantIntent


class IntentParserTests(unittest.TestCase):
    def test_controlled_phrase_variants_map_to_blockers(self):
        for phrase in ("show blockers", "blocking sessions", "who is blocking", "show blocking chain"):
            with self.subTest(phrase=phrase):
                self.assertIs(parse_intent(phrase).intent, AssistantIntent.BLOCKING_SESSIONS)

    def test_supported_read_requests(self):
        examples = {
            "show database health": AssistantIntent.DATABASE_HEALTH,
            "show active sessions": AssistantIntent.ACTIVE_SESSIONS,
            "show session 412": AssistantIntent.SESSION_DETAILS,
            "show SQL details for SQL ID abc123": AssistantIntent.SQL_DETAILS,
            "show the execution plan for SQL ID abc123": AssistantIntent.DISPLAY_CURSOR_PLAN,
            "estimate completion time for SID 412 serial 19827 instance 1": AssistantIntent.QUERY_ETA,
            "show tablespaces above 80 percent": AssistantIntent.TABLESPACE_STATUS,
            "show recent Oracle errors": AssistantIntent.RECENT_ALERTS,
        }
        for phrase, intent in examples.items():
            with self.subTest(phrase=phrase):
                self.assertIs(parse_intent(phrase).intent, intent)

    def test_action_missing_identifiers_are_not_guessed(self):
        request = parse_intent("prepare kill session SID 412")
        self.assertIs(request.intent, AssistantIntent.PREPARE_KILL_SESSION)
        self.assertEqual(request.missing_parameters, ("serial_number", "instance_id"))

    def test_unmapped_and_unsupported_commands_are_not_executable(self):
        self.assertIs(parse_intent("do whatever you think is best").intent, AssistantIntent.UNKNOWN)
        unsupported = parse_intent("drop tablespace REPORTING")
        self.assertIs(unsupported.intent, AssistantIntent.UNKNOWN)
        self.assertEqual(unsupported.unsupported_operation, "DROP TABLESPACE")


if __name__ == "__main__":
    unittest.main()