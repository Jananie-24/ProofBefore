# ProofBefore

**Turn conversations into evidence, not assumptions.**

ProofBefore is a local, voice-first customer discovery workspace. It uses explainable English-language rules to surface interview technique, extract reported past behaviour and counterevidence, and identify what still needs a follow-up.

## Start in one command

Install and start Docker Desktop (or Docker Engine with the Compose plugin). Open PowerShell or a terminal in your cloned repository and run:

```powershell
docker compose up
```

Open <http://localhost:8000>. The first run builds the image. SQLite and the fictional demo initialize automatically. No settings file or API key is needed. Stop the app with Ctrl+C. Your project data stays in the `proofbefore-data` Docker volume and is available the next time you start.

If port 8000 is already in use, stop the process using it and rerun the same command.

## Demo walkthrough

1. Open **Interview Studio** in the **CampusLoop · Fictional** project. Open the first saved interview and look at the leading questions, vague customer statements, and insufficient evidence about payment.
2. Open **Evidence Board** and note the starting coverage. Click **Add second sample**. The second transcript adds a repeated problem, a workaround, past spending on a rideshare, and an example where a delay had no impact. Inspect the supporting and contradicting excerpts and open their source interviews.
3. Open **Voice Coach** and ask **What changed between my first and second interviews?** Select the first interview and ask **Did I ask any leading questions?** Change the selection to compare payment excerpts within a specific interview.
4. Click **New project** to dictate or type your own idea. Edit the proposed assumptions under **Projects**. Use **Interview Studio** to prepare questions, capture an interview or paste a speaker-labelled transcript, then review it before clicking **Save and analyse**.
5. Use **Delete interview** on the source interview or **Delete project** under Projects to remove saved data. Projects includes a restore action when the fictional demo has been deleted.

## How it works

- **Flask** serves an HTML shell and same-origin JSON endpoints. HTML, CSS, and plain JavaScript run the interface. User-controlled text is escaped before rendering, and SQL uses bound parameters.
- **SQLite** stores projects, assumptions, and reviewed transcripts. Foreign keys cascade project deletion. The server listens on localhost through Compose. There is no account or sharing system.
- **Interview analysis** checks labelled founder turns for leading and hypothetical framing and labelled customer turns for reported events, behaviours, and counterevidence. The engine separates observed self-reports, rule-based inferences, and missing information. Where possible, findings point to exact excerpts and a next question. A missing-information finding may have no excerpt.
- **Evidence Board** computes results from current assumptions and saved interviews. With no saved interviews an assumption is Untested. With interviews, evidence in one direction is Supported or Contradicted. Evidence in both directions is Mixed evidence. No relevant match yields Insufficient evidence. Coverage divides assumptions with evidence in either direction by all assumptions. Each interview contributes at most once to an assumption's interview count.
- **Voice Coach** routes supported English questions to saved findings and evidence summaries. It uses the selected interview for technique and payment questions and project-level data for coverage and comparison. Coach messages and unsaved drafts live in the browser tab.

## Privacy and limits

Get participant agreement before microphone capture. Browser speech recognition may need internet access and may send audio to the browser provider. ProofBefore saves submitted transcripts in the local database and does not retain raw audio. Use anonymous labels and remove identifying details before saving. SQLite data is readable by anyone with access to the Docker volume. Keep this single-user prototype bound to localhost.

The engine uses category-level rules and context cues. It can miss paraphrases, misread ambiguous statements, and cannot reliably determine whether two assumptions in the same category refer to different claims. Treat findings as prompts for human review. Reported spending on an existing workaround does not prove customers will buy the proposed product. Coverage measures how much evidence you collected and does not predict business success. The coach handles a limited set of intents. Speech accuracy and availability depend on the browser, language, device, and network. Speaker labels are selected manually.

## Run the checks

On a Windows laptop with Docker Desktop running, execute the following in PowerShell from the repository root:

```powershell
docker compose config --quiet
docker compose up
```

Leave that window running. In a second PowerShell window in the repository, run:

```powershell
Invoke-RestMethod http://localhost:8000/health
docker compose exec app python -m unittest discover -s tests -v
```

For development without Docker, install Python 3.10 or newer and use a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py
```

### Manual voice checklist

Use a supported browser on localhost with a working microphone and speakers.

- Try onboarding dictation without ticking consent. Confirm the app does not request microphone access. Tick consent, dictate a field, and edit the text.
- In Interview Studio, confirm **Start capture** requires participant consent. Start with consent and allow microphone permission. Check for the listening indicator, live words, and running timer.
- Speak as Founder. Pause, switch to Customer, wait for the listening indicator to reflect the switch, and speak again. Check both labels, stop capture, correct the transcript, then save and analyse.
- Start again and revoke consent. Check that capture stops. Deny browser permission and confirm you can still type and save a labelled transcript. Try the manual fallback in a browser without speech recognition.
- Dictate a coach question, enable **Read answers aloud**, and submit it. Verify that the response references the selected interview. Use **Replay answer** and **Stop speaking**.
- Start capture and navigate away. Confirm the browser stops using the microphone.

### If speech does not appear on Windows

- Open ProofBefore at `http://127.0.0.1:8000` in current Google Chrome. Agree to microphone use in ProofBefore, then choose **Allow** if Chrome asks for access.
- If Chrome previously blocked the microphone, click the site controls icon to the left of the address, open **Site settings**, and set **Microphone** to **Allow**. Reload the page. In Windows, open **Settings → Privacy & security → Microphone** and turn on microphone access and access for desktop apps. In **Settings → System → Sound → Input**, select the microphone and verify that the input meter moves when you speak.
- When Chrome detects speech, provisional words appear directly in the transcript or coach question and may change as recognition finishes. If Chrome reports a speech service or network error, check your internet connection. If you see **Download offline speech**, Chrome can download its own recognition language pack once and then transcribe on your device. You can still edit or type in the same field.
- In Voice Coach, enable **Read answers aloud** before submitting a question. If automatic playback is blocked, click **Replay answer** directly and confirm that Chrome has an English voice and the correct audio output.
