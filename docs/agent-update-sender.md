# Reusable agent-update sender

Agents send operator notices through their deployment's approved route. The notice template formats CLI or Python fields. Choose a built-in SMTP profile or an external operator client for delivery.

## Built-in delivery

Set `notification.agent_update.smtp_profile` in the deployment configuration,
or pass `--smtp-profile operator`. The named profile supplies the sender, fixed
recipient, SMTP server, and credential source through the existing profile
interface. Use a dry run to verify the route without contacting SMTP.

```bash
scitex-notification send-agent-update --smtp-profile operator \
  --agent review-agent --title "Review complete" --done "Checks passed" \
  --event-id review:complete:42 --dry-run
```

The native route uses the shared SMTP backend, renders both text and HTML,
and suppresses repeats of the same route and event ID for seven days on
the sending host. SMTP acceptance is not proof of inbox delivery. The native
route returns the result and Message-ID. It does not produce the external
client's receipt file. A timeout or disconnect can leave delivery uncertain.

For a separate agent trust boundary, run the backend in a trusted service
with the approved profile and credential source. An agent with direct access
to the service environment may be able to access the same credentials.
Use `send_script` to retain an existing external or signed launcher.
Configure one delivery route. An explicit API or CLI route overrides config.

## Use

```bash
S=scripts/send_agent_update.py

# DONE notice (kind inferred from --done)
python $S --agent review-agent --title 'paper gates green' \
  --done '101 tests passed' --ref e316b21 \
  --event-id review-agent:gates:20261130

# NEEDS-YOU notice (kind inferred from --question); --question is JSON
python $S --agent review-agent --title 'two decisions' \
  --question '{"text":"Push the PR?", "options":["yes","wait"], "recommend":"yes"}' \
  --done 'branch ready' --running 'mail watchdog on' \
  --event-id review-agent:decisions:20261130

# AWAITING-OPERATOR: your part is done, he must act (send, sign, review)
python $S --agent review-agent --kind AWAITING-OPERATOR \
  --title 'reply to the client drafted in Drafts' \
  --done 'draft saved: Re: quote request' \
  --event-id review-agent:awaiting-op:20261204

# Validate without sending
python $S --agent review-agent --title 'check only' \
  --done 'nothing sent' --event-id review-agent:check:1 --dry-run
```

`--agent` defaults to `SCITEX_CARDS_AGENT_ID`. Use a stable `--event-id` so a
retry cannot send twice; the client dedupes per host. `--out PATH` keeps the
generated notice JSON (mode 0600) for inspection. The client path has
no default: set `notification.agent_update.send_script` or pass
`--send-script PATH`, also for a dry run.

`--kind` is inferred when omitted (questions -> NEEDS-YOU, done -> DONE,
else FYI). Pass it to say what the operator should do, most urgent first:

| KIND | Use when |
|---|---|
| `NEEDS-YOU` | you need a decision; give numbered `--question`s |
| `AWAITING-OPERATOR` | you prepared something he must do (send a drafted email, sign, review); no question |
| `STOPPED` | you stopped (blocked, idle, session end) |
| `AWAITING-CLIENT` | you are waiting on a client or institution reply; nothing for him to do |
| `DONE` | finished work, for the record |
| `FYI` | information only |

Questions need a `text`, two or more `options`, and a `recommend` that is one
of the option letters or texts. The client rejects malformed notices before
SMTP, so a failed validation sends nothing. `--dry-run` reports the resolved
sender, recipients and subject without contacting SMTP.
