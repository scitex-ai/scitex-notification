# Reusable agent-update sender

Agents send the operator status notices through the fixed `agent@scitex.ai`
route. `scripts/send_agent_update.py` composes the notice template payload
from simple CLI fields and delegates delivery to the installed operator
client (`send.sh`), which owns the signed launcher, fixed recipients, format
validation, receipts and dedupe. Nothing in this helper reads or prints
credentials.

## Use

```bash
S=scripts/send_agent_update.py

# DONE notice (kind inferred from --done)
python $S --agent paper-scitex-clew --title 'paper gates green' \
  --done '101 tests passed' --ref e316b21 \
  --event-id paper-scitex-clew:gates:20261130

# NEEDS-YOU notice (kind inferred from --question); --question is JSON
python $S --agent paper-scitex-clew --title 'two decisions' \
  --question '{"text":"Push the PR?", "options":["yes","wait"], "recommend":"yes"}' \
  --done 'branch ready' --running 'mail watchdog on' \
  --event-id paper-scitex-clew:decisions:20261130

# AWAITING-OPERATOR: your part is done, he must act (send, sign, review)
python $S --agent paper-scitex-clew --kind AWAITING-OPERATOR \
  --title 'reply to the client drafted in Drafts' \
  --done 'draft saved: Re: quote request' \
  --event-id paper-scitex-clew:awaiting-op:20261204

# Validate without sending
python $S --agent paper-scitex-clew --title 'check only' \
  --done 'nothing sent' --event-id paper-scitex-clew:check:1 --dry-run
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
