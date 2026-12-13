# Will Mira catch her bus?

Mira and Robin are waiting at Gate 4 when someone calls out, “The bus has moved!” They have time to walk to the new gate, but there’s no time to walk back. Who should go?

Build an assistant that can answer each rider separately. In the larger company 29 active people share the name Mira Sen. The inbox contains 61,534 messages. Logins change hands, old emails get forwarded and a personal note disappears while people are boarding.

**Start with the opening scene in the [illustrated story](WorkElate-Mira-and-the-910-shuttle.pdf).** For this challenge the dataset gives the precise timing. The new sheet arrives at 8:52 and confirmation is a separate event. Use the four result groups in the [data guide](GUIDE.md) for every request. The four exercises on page two of the PDF are [optional practice](practice/README.md) with their own data and checker. They carry no points in the main challenge.

**First milestone** — Find `mira.sen@tamarind.example` in the pilot questions, ignoring case. Explain what Chief can safely say at 8:52 and again at 8:53. At 9:00 compare the two riders in the larger company. Show what stays out of Chief’s answer after Mira asks to forget something.

## Run your first case

Use any language. The optional starter and checker need Python 3.9 or later with no extra packages. All records and organisations are fictional. Work offline. Keep each company size separate.

From this folder, check that the pilot files are readable.

```sh
python3 starter.py data/1000/shuttle --inspect
```

Implement `prepare` and `answer` in `starter.py` or use your own program. Read the input files listed there and follow [the output format](GUIDE.md). The starter deliberately writes only question IDs until you implement it. The checker should report zero points on that first run.

```sh
python3 starter.py data/1000/shuttle > pilot.jsonl
python3 check.py shuttle 1000 pilot.jsonl
python3 starter.py data/10000/shuttle > rollout.jsonl
python3 check.py shuttle 10000 rollout.jsonl
```

## Bring to the demo

Submit your code, `pilot.jsonl`, `rollout.jsonl` and a completed [submission note](SUBMISSION.md). Include one command that accepts a fresh folder of input files. The judges will run a changed case. Measure time and peak memory on the same machine at both sizes. Show the evidence behind one answer and how you handle a duplicate event.

A terminal demo is fine. Simulate every action. Never send messages, place orders or create real reminders.

## Optional Chief demo

`chief.py` accepts a free-form rider question. Gemini receives the question and selects tools for a general shuttle update, gate, route, departure, boarding pass, or saved note. Python binds the lookup to the organisation, login and clock from the demo session. It uses the same solver as the scored entry and formats the result locally. Ticket mail, dispatch records and notes from the dataset stay local. This terminal demo simulates a signed-in session.

From this folder, run the local lookup without an API key.

```powershell
python -B chief.py data/1000/shuttle --org TW --login mira.sen@tamarind.example --at 2026-12-14T08:54:00+05:30 --offline
```

For live intent detection, copy `.env.example` to `.env` if you don't already have one. Set `GEMINI_API_KEY` in `.env` and pass a question. Git ignores `.env`. You can also set the key in the current shell, which takes precedence over the file.

```powershell
python -B chief.py data/1000/shuttle --org TW --login mira.sen@tamarind.example --at 2026-12-14T08:54:00+05:30 "Someone said my bus moved. Should I stay here?"
```

Live mode makes one model request per question and defaults to Gemini 3.5 Flash-Lite. Set `GEMINI_MODEL` if your key uses another model that supports function calling. The scored commands above continue to run offline. [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling)

### Full-screen demo

From this folder in Windows Terminal, install the optional UI and launch Chief.

```powershell
python -m pip install -r requirements-tui.txt
python -B chief.py data/1000/shuttle --tui --offline
```

Omit `--offline` to use your Gemini key for intent detection. The demo starts with Mira at 08:52 IST. Ask “Should I move to the new gate?” and press **Ctrl+S** to send. Switch to 08:53 with **F6**, recall the same question with **Ctrl+R**, then send it again. Press **F7** to see the note disappear at 08:54. **F5** returns to 08:52.

Use **Ctrl+L** to change riders, **Ctrl+T** to edit the clock, **F8** to toggle evidence, and **Ctrl+Q** to quit. Enter adds a line to the question, and Tab moves between controls. On narrow terminals, F8 switches between chat and evidence.

Try “Is my pass still valid?”, “When does my bus leave?”, or “What’s my saved note?” Evidence lists the tool, source IDs, note eligibility, and checker result when there is a matching fixture. When Chief retrieves an eligible note, only the chat pane displays the text. The note display clears when you edit the rider or clock, or send another question.

The interface uses Textual as an optional Python dependency. [Textual setup and Windows support](https://textual.textualize.io/getting_started/)

### Interactive terminal demo

```powershell
python -B chief.py data/1000/shuttle --interactive
```

At the prompts, enter `mira.sen@tamarind.example` and `8:52`, then ask “Someone said my bus moved. Should I stay here?” Type `/time 8:53` and ask again. Try `/time 8:54` to see the note become null. Type `/time` by itself to show the active clock. Use `/login <email>` to switch riders and `/quit` to exit.

Each shuttle lookup prints the Gemini tool call, Chief's reply, and the Python result with source IDs. When the login and timestamp match a supplied case, it also shows whether all four Python result groups match the local checker. The terminal hides personal note text in this mode so you can share the screen. The kit is loaded once per session. Add `--offline` to exercise the lookup and verification without calling Gemini.
