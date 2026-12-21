<p align="center"><img src="assets/banner.png" alt="Away: approve your coding agent from your phone" width="720"></p>

<p align="center"><img src="assets/demo.gif" alt="Demo: a task is sent from WhatsApp, a live progress message updates, an approval is tapped in a poll, and the summary and answer arrive" width="800"></p>

# Away CLI

A Python 3.11+ foreground controller for Linux and macOS. One process starts one new coding session in your current project. Keep the computer awake. This does not attach to an existing terminal. The Node 20+ bridge owns the Baileys connection and optional calls.

## Quick start

Keep the extracted folder in place. Install the prerequisites below and run these commands from the extracted directory.

    sh install.sh
    ~/.local/bin/away check

Scan the QR in WhatsApp under Linked devices. In Message yourself, quote the approval card and reply yes or no. Only a direct quote of a pending card is accepted for these short replies. You can also type /approve or /deny followed by the exact ID. The check runs only /bin/pwd if approved. It uses a local test process without any AI account. Send /stop to finish. For a phone call test use a separate paired account and your real destination number.

    away check --owner 15551234567 --call-after 30 --timeout 120

For offline use, run sh install.sh --local then away check --local and enter the displayed command in the terminal. Add ~/.local/bin to PATH if needed. The local install skips all npm packages.

From a trusted project run away claude, away codex, away cursor, away antigravity or away opencode. Run python3 smoke.py from the extracted folder to test local startup for the installed CLIs. It opens a fresh session for each without sending a model prompt. A successful startup alone cannot confirm model access.

## Setup

Install Node.js, npm, espeak-ng and ffmpeg with libopus, plus the desired coding CLI. Log into the CLI locally and check it works in your project. Use a trusted project. From the directory containing this file run

    npm install
    npm ls baileys baileys-voip node-datachannel
    python3 -m unittest
    node filter.test.mjs

The last two packages are optional for messaging, required for calls. Review and retain the generated package-lock.json before deployment. No working dependency resolution has been verified here. See https://baileys.wiki/calls/overview for platform requirements.

## Launch

From the project directory, adjust the script path if needed.

    ~/away-cli/away.py claude
    ~/away-cli/away.py codex "Review the README"
    ~/away-cli/away.py cursor --local
    ~/away-cli/away.py opencode
    ~/away-cli/away.py antigravity

Choose one. The local flag uses terminal commands without WhatsApp. For WhatsApp, scan the terminal QR from Linked devices. Default mode uses your paired account's Message yourself conversation. Wait for Ready, send /status and verify a reply before starting work. Some linked devices deliver self messages differently. If self-chat fails, use a dedicated paired account and set --owner to your personal WhatsApp number in international digits without +. Only that direct chat is accepted in this mode. Away ignores messages with missing direction or conflicting IDs. If the terminal warns that no linked ID was found, verify /status before relying on remote commands.

    ~/away-cli/away.py codex --owner 15551234567 --call-after 120 --timeout 900

Replace the example number. This pairs a different account and calls the owner after 120 seconds per unanswered approval. It does not change the account already paired on disk. To change accounts, stop Away, unlink the device in WhatsApp, and move the old ~/.local/share/away/auth directory to a private backup before restarting. Never share this directory or the QR. The multi-file auth store is for a personal prototype. Baileys is unofficial and WhatsApp can restrict accounts.

## Chat commands

- /prompt Review this project's tests — starts a new turn when idle
- /status — lists pending IDs
- yes or no — answers the open approval. With several open, quote the card you mean
- /approve kqmtzrwahcpe or /deny kqmtzrwahcpe — use the actual ID from the message
- Poll buttons — each approval card comes with a poll: ✅ Approve, ❌ Deny and, where safe, ♾️ Always allow this. Tap one. A controls poll (Status, Voice note, Always-rules, Stop) arrives when the session is ready; /menu sends a fresh one. To pick the same option twice, remove your vote and vote again
- /always <id> — approves and auto-approves the exact same request for the rest of this session. Not offered for permission grants, root access, or claude-away. /rules lists the rules, /forget clears them
- /voice — sends an eSpeak NG voice note for the pending alert or the first 600 characters of the last answer
- /stop — terminates the foreground session and disconnects the bridge

Calls are off by default. A call plays a short local alert, never accepts spoken decisions, and hangs up. Reply in chat. Concurrent call attempts are skipped. An unanswered request expires with a denial after 900 seconds by default. Decisions tell the CLI what to do, without confirming execution. Output is limited to 3600 characters per message. Missed messages are possible during reconnects. Check /status. Stop with Ctrl+C if needed.

## Trust and limitations

Anyone controlling the owner account or a linked device can issue prompts and approvals. Use a dedicated low-privilege OS account and isolate the agent from WhatsApp credentials when deploying. The controller itself is not a sandbox. Commands, tool inputs and agent output may contain secrets and are forwarded to WhatsApp. Treat model and tool text as untrusted. Verify each action independently. Never paste approval commands suggested by an agent. Use only the actual approval request. Keep each CLI's permission settings restrictive.

Only requests exposed by Claude stream-json can_use_tool, Codex app-server command/file/permission requests, or ACP session/request_permission (Cursor, Antigravity and OpenCode) are handled. The CLI decides which actions need approval. Codex starts with workspace-write and on-request. Explicit permissions apply for the turn. Root grants, oversized approvals and ACP requests lacking an allow-once option are denied. File requests may lack a diff. Deny if details are insufficient. Other interactive questions, login challenges and native dialogs may require local attention.

## Live verification checklist

Use a disposable workspace. Check /status, then /prompt Reply with hello, then /voice. Trigger a harmless action configured to require permission. Confirm denial prevents it, then repeat with a fresh ID and approve. Verify a duplicate reply is ignored. With two accounts test a short call delay and confirm answering plays the alert and chat denial stops the call. Repeat separately for each CLI.

Local checks covered synthetic requests and timing, sender filtering, voice generation and encoding. Claude and Codex completed their startup handshakes and status checks with temporary writable configuration directories. Process tests verified the fixed command on approval, denial and expiry. Cursor ACP initialized. Its backend DNS lookup failed during session creation. Away retries that startup error twice, without replaying prompts. Check connectivity and agent status if the error persists. Agent startup times out after 60 seconds and initial WhatsApp pairing after 180 seconds.

The offline integration test uses simulated WhatsApp and call modules in a temporary directory. It exercises the real controller, bridge, eSpeak NG, FFmpeg and fixed command, including a quoted reply and call cancellation. Registry access was unavailable. Live pairing, WhatsApp calls and model-backed agent actions remain unverified.

## Interactive Claude Code

Run python3 install_claude.py from this directory after installing Away and pairing WhatsApp. Use claude-away in your project for an interactive Claude Code session. The launcher opts into the PermissionRequest hook. Plain claude keeps its local prompts. Keep the installation directory in place.

Each permission request opens the paired self-chat bridge, forwards the project path, tool name and input, and waits up to 15 minutes after connection. Reply by quoting the card with yes or no. Expiry denies the action. Oversized requests are denied. Local questions and plan-mode exits stay in the terminal. If unpaired, disconnected or another session holds the lock, the hook defers to Claude's local permission flow. No approval is granted on a connection error. Do not run away check at the same time. For remote prompts or phone calls use away claude separately. Run python3 install_claude.py --remove to remove this launcher and hook.

## Artwork

The logo, banner and demo GIF in assets/ are generated from code. Run python3 assets/make_art.py assets to rebuild them (needs rsvg-convert and ffmpeg).

## License

MIT. See LICENSE.
