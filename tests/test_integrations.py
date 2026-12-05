"""Guard external adapters from unauthorized access and silent approval."""
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from runai.telegram_bot import TelegramBot


class TelegramTests(unittest.TestCase):
    def test_ignores_unknown_or_group_chats_before_reading_workspace(self):
        bot = TelegramBot("123:dummy", 100)
        with patch("runai.telegram_bot.local_code") as lookup:
            for chat in ({"type": "private", "id": 101}, {"type": "group", "id": 100}):
                self.assertIsNone(bot.reply({"chat": chat, "text": "/progress"}))
            lookup.assert_not_called()

    def test_reports_local_measurements_to_configured_chat(self):
        bot = TelegramBot("123:dummy", 100)
        workspace = {"plan": None, "activities": {"2026-12-05": {
            "distance": 7.2, "duration": 42, "extra_seconds": 15, "effort": "Facile",
        }}}
        with patch("runai.telegram_bot.local_code", return_value="fixture"), patch(
            "runai.telegram_bot.request_workspace", return_value=workspace
        ), patch("runai.assistant_channels.local_today", return_value=date(2026, 12, 6)):
            reply = bot.reply({"chat": {"id": 100, "type": "private"}, "text": "/progress"})
        self.assertIn("7.2 km", reply)
        self.assertIn("42 min 15 s", reply)


class McpApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def test_deleted_or_rejected_elicitation_does_not_send_decision(self):
        from runai.mcp_server import apply_plan_revision

        draft_id = uuid4()
        original = {"weeks": [{"start": "2026-12-05", "sessions": []}], "distance_rows": [[100]]}
        modified = original | {"distance_rows": [[80]]}
        draft = {"proposal": {"reason": "Reprise progressive."}, "plan": modified}
        context = SimpleNamespace(elicit=AsyncMock(return_value=SimpleNamespace(action="decline", data=None)))
        with patch("runai.mcp_server.local_code", return_value="fixture"), patch(
            "runai.mcp_server.request_workspace", side_effect=[draft, {"plan": original}]
        ) as request:
            result = await apply_plan_revision(draft_id, context)
            self.assertEqual(result, {"decision": "unchanged"})
            self.assertEqual(request.call_count, 2)
            self.assertIn("10 → 8 km", context.elicit.call_args.args[0])
