"""Exercise the local application with a temporary profile and real services."""
import argparse
import asyncio
from datetime import date, timedelta
from io import BytesIO
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

import streamlit as st
import uvicorn
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from runai.api import app, connect_database
from runai.telegram_bot import TelegramBot
from runai.activity_ocr import scan_capture


async def check_mcp():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(command=sys.executable, args=["-m", "runai.mcp_server"],
                                  env={key: os.environ[key] for key in ("RUNAI_API_URL", "RUNAI_LOCAL_PROFILE_FILE")})
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            methods = {tool.name for tool in (await session.list_tools()).tools}
            assert {"get_runner_profile", "get_active_plan", "get_activity_history",
                    "get_preparation_kpis", "apply_plan_revision"} <= methods
            result = await session.call_tool("get_preparation_kpis", {})
            assert not result.isError and "distance_km" in str(result.structuredContent or result.content)
            history = await session.call_tool("get_activity_history", {})
            assert not history.isError and "7.2" in str(history.structuredContent or history.content)


def click(ui, text):
    next(button for button in ui.button if button.label.startswith(text)).click().run()
    assert not ui.exception, ui.exception


def verify_beginner_form(race):
    ui = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"), default_timeout=35).run()
    ui.button(key="start_profile").click().run()
    click(ui, "Continuer")
    ui.number_input[0].set_value(0)
    ui.selectbox[0].select(2)
    click(ui, "Continuer")
    click(ui, "Continuer")
    ui.date_input[0].set_value(race).run()
    click(ui, "Continuer")
    click(ui, "Continuer")
    assert ui.session_state["step"] == "review" and ui.session_state["answers"]["level"] == "beginner"


def run(capture_path):
    capture = capture_path.read_bytes()
    scanned = scan_capture(capture)
    assert (scanned.day, scanned.distance, scanned.duration_seconds) == (date(2026, 12, 7), 7.2, 2535)
    start = scanned.day - timedelta(days=2)
    race = start + timedelta(weeks=12)
    upload = None
    test_client = TestClient(app)
    socket_server = socket.socket()
    socket_server.bind(("127.0.0.1", 0))
    port = socket_server.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = Thread(target=server.run, kwargs={"sockets": [socket_server]}, daemon=True)
    thread.start()
    limit = monotonic() + 10
    while not server.started and monotonic() < limit:
        sleep(.05)
    assert server.started

    def uploader(*args, **kwargs):
        return BytesIO(upload) if upload else None

    runner = None
    try:
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "RUNAI_API_URL": f"http://127.0.0.1:{port}",
            "RUNAI_LOCAL_PROFILE_FILE": str(Path(tmp) / "profile"),
        }), patch.object(st, "file_uploader", uploader), patch(
            "runai.preparation.local_today", return_value=start
        ) as clock, patch("runai.workspace_store.local_today", return_value=start) as api_clock:
            verify_beginner_form(race)
            ui = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"), default_timeout=185)
            ui.session_state["step"] = "review"
            ui.session_state["answers"] = {"level": "experienced", "distance": "half", "date": race,
                                           "intent": "improve", "target_seconds": 6300, "records": {"half": 6540},
                                           "weekly_km": 34, "current_sessions": 3, "desired_sessions": 3, "recent_long_km": 12}
            ui.run()
            click(ui, "Enregistrer mon objectif")
            runner = ui.session_state["runner_id"]
            auth = {"Authorization": "Bearer " + ui.session_state["resume_code"]}
            assert test_client.get("/workspace").status_code == 401
            click(ui, "Générer le programme avec")
            baseline = test_client.get("/workspace", headers=auth).json()["plan"]
            assert baseline["source"] == "llm" and len(baseline["weeks"]) == 12
            clock.return_value = api_clock.return_value = start + timedelta(days=7)
            ui.button(key="training_nav_calendar").click().run()
            assert ui.button(key=f"training_day_{scanned.day}")
            ui.button(key="training_nav_activity").click().run()
            upload = capture
            ui.run()
            click(ui, "Scanner la capture")
            assert [item.value for item in ui.number_input] == [7.2, 42, 15]
            next(field for field in ui.selectbox if field.label == "Ressenti").select("Difficile")
            click(ui, "Enregistrer l’activité")
            assert ui.success
            upload = None
            ui.run()
            for field in ui.selectbox:
                if (field.key or "").startswith("week_outcome"):
                    field.select("réalisée")
            ui.run()
            click(ui, "Proposer une adaptation")
            draft = ui.session_state["pending_revision"][1]
            assert any(heading.value == "Avant / après" for heading in ui.subheader)
            assert {"Volume actuel", "Volume proposé"} <= {metric.label for metric in ui.metric}
            assert draft["sources"] and test_client.get("/workspace", headers=auth).json()["plan"] == baseline
            click(ui, "Refuser la proposition")
            assert test_client.get("/workspace", headers=auth).json()["plan"] == baseline
            click(ui, "Proposer une adaptation")
            draft = ui.session_state["pending_revision"][1]
            click(ui, "Appliquer la révision")
            restored = test_client.get("/workspace", headers=auth).json()
            assert restored["plan"] == draft["plan"] and restored["plan"]["weeks"][0] == baseline["weeks"][0]
            fresh = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"), default_timeout=100).run()
            assert not fresh.exception and fresh.session_state["runner_id"] == runner
            fresh.button(key="training_nav_progress").click().run()
            assert fresh.metric[2].value == "7.2 km" and fresh.metric[3].value == "42 min 15 s"
            fresh.button(key="training_nav_assistant").click().run()
            fresh.text_input[0].input("Que prévoit la première séance de la semaine 2 du programme NHS ?")
            click(fresh, "Chercher une réponse")
            assert fresh.get("link_button")
            asyncio.run(check_mcp())
            bot = TelegramBot("1:local-test", 1234)
            assert bot.reply({"chat": {"type": "private", "id": 4321}, "text": "/progress"}) is None
            with patch("runai.assistant_channels.local_today", return_value=clock.return_value):
                reply = bot.reply({"chat": {"type": "private", "id": 1234}, "text": "/progress"})
            assert "7.2 km" in reply and "42 min 15 s" in reply
            print("PASS: profile confirmation, Ollama plan, calendar, OCR, revision refusal/approval, auto restore, KPI, sourced assistant, MCP stdio, Telegram adapter")
    finally:
        if runner:
            with connect_database() as connection:
                connection.execute("DELETE FROM runners WHERE id = %s", (runner,))
        server.should_exit = True
        thread.join(6)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "tests/fixtures/2026-12-07-activity-fr.png",
                        help="Fictional capture: 2026-12-07, 7.20 km, 42:15.")
    run(parser.parse_args().capture)
