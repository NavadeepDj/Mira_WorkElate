"""Full-screen shuttle demo. Textual is optional for the command-line solver."""

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Input, Label, RichLog, Static, TextArea

import chief
import starter


DEMO_RIDER = "mira.sen@tamarind.example"
ACCENT = "bold cyan"
MUTED = "dim"


class ChiefApp(App):
    TITLE = "Chief"
    CSS_PATH = "chief_tui.tcss"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+s", "send", "Send", priority=True),
        Binding("f8", "toggle_evidence", "Evidence", priority=True),
        Binding("ctrl+l", "focus_rider", "Rider", priority=True),
        Binding("ctrl+t", "focus_time", "Clock", priority=True),
        Binding("ctrl+r", "recall", "Recall", priority=True),
        Binding("f5", "demo_clock('08:52')", "08:52", priority=True),
        Binding("f6", "demo_clock('08:53')", "08:53", priority=True),
        Binding("f7", "demo_clock('08:54')", "08:54", priority=True),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(self, folder, session, settings):
        super().__init__()
        self.session = session
        self.settings = settings
        self.context = chief.load_shuttle(folder)
        self.fixtures = chief.fixture_checks(folder)
        self.pending = False
        self.last_question = ""

    def compose(self) -> ComposeResult:
        mode = "GEMINI LIVE" if self.settings is not None else "OFFLINE"
        with Horizontal(id="banner"):
            yield Static("CHIEF  /  SHUTTLE DESK", id="brand")
            yield Static(mode, id="mode")
        with Horizontal(id="session"):
            with Vertical(id="rider-field"):
                yield Label("Rider login", classes="field-label")
                yield Input(self.session["login"] or DEMO_RIDER, id="rider")
            with Vertical(id="time-field"):
                yield Label("Clock · IST", classes="field-label")
                time = self.session["at"] or chief.demo_time("8:52")
                time = starter.timestamp(time).astimezone(chief.IST)
                same_shift_minute = time.date().isoformat() == starter.SHIFT_DAY and not (time.second or time.microsecond)
                yield Input(time.strftime("%H:%M") if same_shift_minute else time.isoformat(), id="clock")
        with Horizontal(id="workspace"):
            with Vertical(id="chat"):
                yield RichLog(id="transcript", wrap=True, markup=False, highlight=False, min_width=1)
                yield Static("", id="private-note", markup=False)
                with Horizontal(id="composer"):
                    yield TextArea(id="question", placeholder="Ask about your shuttle…",
                                   show_line_numbers=False, soft_wrap=True)
                    yield Button("Send", id="send", variant="primary")
            with VerticalScroll(id="evidence"):
                yield Static("EVIDENCE", classes="eyebrow")
                yield Static("Waiting for a shuttle lookup.", id="evidence-content")
        yield Static("Enter adds a line · Ctrl+S sends", id="status")
        yield Footer()

    def on_mount(self):
        self.query_one("#private-note", Static).display = False
        self._log("CHIEF", "Ask about your gate, route, departure, pass, or saved note. "
                  "Use F5, F6, and F7 to step through Mira’s gate change.")
        self.query_one("#question", TextArea).focus()

    def on_resize(self, event: events.Resize):
        self.screen.set_class(event.size.width < 88, "compact")
        self.screen.set_class(event.size.height < 24, "short")

    def action_focus_rider(self):
        self.query_one("#rider", Input).focus()

    def action_focus_time(self):
        self.query_one("#clock", Input).focus()

    def action_demo_clock(self, value):
        self.query_one("#clock", Input).value = value
        self._set_status(f"Clock set to {value} IST for the next question.")

    def action_recall(self):
        editor = self.query_one("#question", TextArea)
        if self.last_question and not editor.text:
            editor.load_text(self.last_question)
        self.session_entered()

    def action_toggle_evidence(self):
        screen = self.screen
        visible = not screen.has_class("proof-hidden") and (
            not screen.has_class("compact") or screen.has_class("proof-open")
        )
        screen.set_class(visible, "proof-hidden")
        screen.set_class(not visible, "proof-open")
        if screen.has_class("compact") and not visible:
            self.query_one("#evidence", VerticalScroll).focus()
        else:
            self.query_one("#question", TextArea).focus()

    @on(Input.Submitted, "#rider, #clock")
    def session_entered(self):
        if self.screen.has_class("compact") and self.screen.has_class("proof-open"):
            self.action_toggle_evidence()
        else:
            self.query_one("#question", TextArea).focus()

    @on(Input.Changed, "#rider, #clock")
    def clear_private_note(self):
        note = self.query_one("#private-note", Static)
        note.update("")
        note.display = False

    @on(Button.Pressed, "#send")
    def send_pressed(self):
        self.action_send()

    def action_send(self):
        if self.pending:
            return
        composer = self.query_one("#question", TextArea)
        question = composer.text.strip()
        if not question:
            self._set_status("Type a shuttle question first.")
            composer.focus()
            return
        rider = self.query_one("#rider", Input)
        clock = self.query_one("#clock", Input)
        if not rider.value.strip():
            self._set_status("Enter a rider login.")
            rider.focus()
            return
        try:
            at = chief.demo_time(clock.value.strip())
        except ValueError:
            self._set_status("Invalid clock. Use H:MM IST or an ISO timestamp.")
            clock.focus()
            return
        session = {"org": self.session["org"], "login": rider.value.strip(), "at": at}
        time = starter.timestamp(at).astimezone(chief.IST)
        session_time = time.strftime("%H:%M:%S IST") if time.date().isoformat() == starter.SHIFT_DAY else time.isoformat()
        self.pending = True
        self.clear_private_note()
        self.last_question = question
        self.query_one("#send", Button).disabled = True
        self._set_status("Gemini is interpreting your question…" if self.settings else "Checking the local shuttle kit…")
        self.query_one("#evidence-content", Static).update(Text("Waiting for this turn’s result.", style=MUTED))
        self._log(f"YOU  ·  {session_time}  ·  {session['login']}", question, style="bold yellow")
        composer.clear()
        self.session_entered()
        self.answer_question(question, session)

    @work(thread=True)
    def answer_question(self, question, session):
        if self.settings is not None:
            try:
                lookup = chief.request_lookup(question, self.settings)
            except RuntimeError as error:
                self.call_from_thread(self.complete_turn, "Request failed", str(error), None, [], True)
                return
            if not lookup:
                self.call_from_thread(self.complete_turn, "Gemini · no tool", chief.HELP_REPLY, None, [])
                return
        else:
            lookup = chief.offline_tools(question)
        result = starter.answer(session, self.context)
        matches = chief.verify_fixtures(result, session, self.fixtures)
        note_text = None
        if "get_my_note" in lookup and result["note"] is not None:
            note_text = result["note"]["text"]
            lookup_for_chat = tuple(tool for tool in lookup if tool != "get_my_note")
        else:
            lookup_for_chat = lookup
        reply = chief.format_reply(lookup_for_chat, result, session, self.context) or "Your saved note is shown below."
        tool = chief.tool_summary(lookup, live=self.settings is not None)
        self.call_from_thread(self.complete_turn, tool, reply, result, matches, False, note_text, session)

    def complete_turn(self, tool, reply, result, matches, failed=False, note_text=None, session=None):
        if note_text is not None:
            try:
                current_time = chief.demo_time(self.query_one("#clock", Input).value.strip())
            except ValueError:
                current_time = None
            if (session["at"] == current_time
                    and session["login"].casefold() == self.query_one("#rider", Input).value.strip().casefold()):
                note = self.query_one("#private-note", Static)
                note.update(Text(f"Your note: {note_text}"))
                note.display = True
            elif reply == "Your saved note is shown below.":
                reply = "The rider or clock changed. Ask again to see the note for this session."
        self._log("CHIEF", reply)
        summary = Text(tool, style="red" if failed else MUTED)
        if matches:
            verdicts = [f"{'PASS' if count == len(starter.GROUPS) else 'FAIL'} {count}/{len(starter.GROUPS)}" for _, count in matches]
            summary.append("  ·  " + ", ".join(verdicts))
        elif result is not None:
            summary.append("  ·  No matching fixture")
        self.query_one("#transcript", RichLog).write(summary)
        content = self.query_one("#evidence-content", Static)
        content.update(self._evidence(tool, result, matches))
        self.query_one("#evidence", VerticalScroll).scroll_home(animate=False)
        self.pending = False
        self.query_one("#send", Button).disabled = False
        self._set_status("Request failed. Use Ctrl+R to retry." if failed else "Enter adds a line · Ctrl+S sends")

    def _evidence(self, tool, result, matches):
        output = Text(f"{tool}\n", style="default")
        if result is None:
            output.append("\nNo local lookup for this turn.", style=MUTED)
            return output
        for question_id, count in matches:
            passed = count == len(starter.GROUPS)
            output.append(f"\n{'PASS' if passed else 'FAIL'}  {count}/{len(starter.GROUPS)} groups\n",
                          style="bold green" if passed else "bold red")
            output.append(f"{question_id}\n", style=MUTED)
        if not matches:
            output.append("\nNo matching fixture\n", style="yellow")
        output.append("\nDETERMINISTIC PYTHON\n", style=ACCENT)
        decision = result["decision"] or {}
        identity = result["identity"] or {}
        passage = result["passage"] or {}
        note = result["note"] or {}
        fields = [
            ("Route", decision.get("route")),
            ("Gate", decision.get("gate")),
            ("Staff", identity.get("staff")),
            ("Login alias", identity.get("alias")),
            ("Ticket", passage.get("mail")),
            ("Ticket alias", passage.get("alias")),
            ("Trip", passage.get("trip")),
            ("Sheet", decision.get("sheet")),
            ("Marshal", decision.get("marshal")),
            ("Saved note", f"Eligible · {note['source']}" if note else "Unavailable"),
        ]
        for label, value in fields:
            output.append(f"{label:<13}", style=MUTED)
            output.append(f"{value if value is not None else '—'}\n")
        return output

    def _log(self, label, message, *, style=ACCENT):
        entry = Text(label + "\n", style=style)
        entry.append(message, style="default")
        self.query_one("#transcript", RichLog).write(entry)

    def _set_status(self, message):
        self.query_one("#status", Static).update(Text(message))
