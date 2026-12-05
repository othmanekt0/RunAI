"""Opt-in Telegram adapter. It serves one configured private chat."""
from datetime import date
from subprocess import SubprocessError
import json
import os
import re
from time import sleep
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import UUID

from runai.activity_ocr import scan_capture
from runai.assistant_channels import activities_of, kpis_of, local_code, propose_from_workspace, sourced_question
from runai.preparation import local_today
from runai.program import format_seconds
from runai.workspace_client import persist_activity, request_workspace


class TelegramBot:
    def __init__(self, token, chat_id):
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) or chat_id <= 0:
            raise ValueError("Identifiants Telegram invalides.")
        self.token = token
        self.chat_id = chat_id
        self.capture = None

    def telegram(self, method, payload):
        request = Request(f"https://api.telegram.org/bot{self.token}/{method}",
                          data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=40) as response:
            return json.load(response)["result"]

    def read_photo(self, file_id):
        file = self.telegram("getFile", {"file_id": file_id})
        with urlopen(f"https://api.telegram.org/file/bot{self.token}/{quote(file['file_path'])}", timeout=30) as response:
            data = response.read(10 * 1024 * 1024 + 1)
        scan = scan_capture(data)
        self.capture = data
        return (f"Scan · {scan.day or 'date à compléter'} · {scan.distance or 'distance à compléter'} km · "
                f"{format_seconds(scan.duration_seconds) if scan.duration_seconds else 'durée à compléter'}. "
                + ("Activité partagée : vérifie qu’elle te correspond. " if scan.tagged else "")
                + "Confirme avec /save AAAA-MM-JJ distance secondes effort (1 facile à 4 très difficile).")

    def reply(self, message):
        chat = message.get("chat", {})
        if chat.get("type") != "private" or chat.get("id") != self.chat_id:
            return None
        if message.get("photo"):
            return self.read_photo(message["photo"][-1]["file_id"])
        command, _, argument = message.get("text", "").strip().partition(" ")
        command = command.split("@", 1)[0]
        if command in ("/start", "/help", "/upload"):
            return "/today · /plan · /history · /progress · /race · /ask question · /adapt · /approve ID · /cancel ID. Envoie une photo pour la scanner."
        if command == "/ask":
            result = sourced_question(argument)
            return "\n".join([result["answer"], *(f"{s['title']} · page {s['page']} · {s['url']}" for s in result["sources"])])
        code = local_code()
        if command == "/save":
            if self.capture is None:
                return "Envoie d’abord une capture."
            day, km, seconds, effort = argument.split()
            minutes, remainder = divmod(int(seconds), 60)
            rating = int(effort)
            if not 1 <= rating <= 4:
                raise ValueError("Ressenti hors limites.")
            persist_activity(code, date.fromisoformat(day), {
                "distance": float(km.replace(",", ".")), "duration": minutes, "extra_seconds": remainder,
                "effort": ("Facile", "Modérée", "Difficile", "Très difficile")[rating - 1],
                "note": "", "image": self.capture,
            })
            self.capture = None
            return "Sortie enregistrée. /progress affiche les indicateurs."
        if command in ("/approve", "/cancel"):
            draft_id = UUID(argument.strip())
            result = request_workspace(code, f"/revision-proposals/{draft_id}/decision",
                                       {"accept": command == "/approve"}, method="POST")
            return "Révision appliquée." if result["decision"] == "accepted" else "Proposition refusée."
        workspace = request_workspace(code)
        if command in ("/today", "/plan"):
            today = local_today().isoformat()
            sessions = [f"{s['day']} · {s['label']} · {s['duration']}"
                        for week in (workspace["plan"] or {}).get("weeks", [])
                        for s in week["sessions"] if s["day"] >= today]
            return "\n".join((sessions[:7] if command == "/plan" else [s for s in sessions if s.startswith(today)])
                             or ["Aucune séance à afficher."])
        if command == "/history":
            return "\n".join(f"{a['day']} · {a['distance'] or '—'} km · "
                             f"{format_seconds(a['duration'] * 60 + (a['extra_seconds'] or 0))}"
                             for a in activities_of(workspace, 6)) or "Aucune sortie enregistrée."
        if command == "/race":
            return f"Objectif · {workspace['goal']['distance']} · {workspace['goal']['race_date']}."
        if command == "/progress":
            kpi = kpis_of(workspace)
            return f"{kpi['completed']} / {kpi['due']} séances · {kpi['distance_km']} km · {format_seconds(kpi['duration_seconds'])}."
        if command == "/adapt":
            translations = {"faite": "réalisée", "courte": "écourtée", "manquee": "manquée"}
            reports = {date.fromisoformat(day).isoformat(): translations[value] for day, value in
                       (item.split("=") for item in argument.split())}
            draft = propose_from_workspace(code, workspace, reports)
            return self.render_draft(workspace["plan"], draft)
        return "Commande inconnue. Utilise /help."

    @staticmethod
    def render_draft(old, draft):
        plan = draft["plan"]
        changes = []
        for index, (before, after) in enumerate(zip(old["weeks"], plan["weeks"], strict=True)):
            before_row = old["distance_rows"][index] if old["distance_rows"] is not None else None
            after_row = plan["distance_rows"][index] if plan["distance_rows"] is not None else None
            for slot, (before_session, after_session) in enumerate(zip(before["sessions"], after["sessions"], strict=True)):
                original = f"{before_row[slot] / 10:g} km" if before_row is not None else before_session["duration"]
                revised = f"{after_row[slot] / 10:g} km" if after_row is not None else after_session["duration"]
                if before_session != after_session or original != revised:
                    changes.append(f"{before_session['day']} · {before_session['label']} {original} → {after_session['label']} {revised}")
        result = "\n".join([draft["proposal"]["reason"], *changes,
                            *(source["url"] for source in draft["sources"]),
                            f"/approve {draft['id']} ou /cancel {draft['id']}"])
        return result if len(result) <= 4000 else "Ouvre RunAI pour générer et examiner toutes les modifications."

    def run(self):
        offset = 0
        while True:
            try:
                updates = self.telegram("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]})
                for update in updates:
                    offset = update["update_id"] + 1
                    try:
                        answer = self.reply(update.get("message", {}))
                    except (OSError, ValueError, KeyError, TypeError, SubprocessError):
                        chat = update.get("message", {}).get("chat", {})
                        answer = ("Action indisponible. Vérifie le programme et les mesures dans RunAI."
                                  if chat.get("id") == self.chat_id and chat.get("type") == "private" else None)
                    if answer:
                        self.telegram("sendMessage", {"chat_id": self.chat_id, "text": answer[:4000]})
            except (OSError, ValueError, KeyError):
                sleep(3)


if __name__ == "__main__":
    TelegramBot(os.environ["RUNAI_TELEGRAM_TOKEN"], int(os.environ["RUNAI_TELEGRAM_CHAT_ID"])).run()
