# TODO for the MVP

Submission is Sunday 14:00. Code freeze at 12:00.

## Foundation

- [ ] Fix the backend import error so `setup.sh` and `run-mcp.sh` start
- [ ] Import the remaining data into ClickHouse: conversations, smart locks, jobs, people, emails
- [ ] Add `cases`, `tasks` and `case_events` tables, seeded from `frontend/src/data/snapshot.json`
- [ ] Add a small HTTP API: list cases, get a case, post an event, post a decision, send a reply
- [ ] Write the playbook file for 5–6 categories: steps, owning team, escalation trigger, cost limit, guest wording
- [ ] Point the frontend at the API instead of the static snapshot file

## Layer 1: solve it without a person

- [ ] Let the voice agent release the Wi-Fi password and the key-box fallback after verification
- [ ] Add a lock status tool that reads battery and online state for the guest's unit (optional)
- [ ] Add `create_case` and `get_case_status` tools, and drop the "never claim you created a ticket" rule from the prompt
- [ ] Make the agent follow the playbook: try the self-serve steps, close the case if they work, escalate if they don't
- [ ] Show solved calls in "Done today" on the board

## Layer 2: help the person who takes over

- [ ] Send each call turn from the voice agent to the API as a case event
- [ ] Show the live transcript on the case screen (optional)
- [ ] Call Gemini with the transcript, booking facts and playbook to produce a suggested reply and next step
- [ ] Put that suggestion in the reply dock, refreshed on each new guest message

## Layer 3: manage what is behind the problem

- [ ] Write the detectors as ClickHouse queries: double booking, check-out/check-in clash, low lock battery before an arrival, same issue across one building
- [ ] Run them on import and on each event, opening "Found by AI" cases
- [ ] Build the rule engine: an incoming event plus the playbook updates urgency, owner and tasks
- [ ] Use Gemini only to classify free-text guest messages into an event type
- [ ] Save decisions, ticked tasks and sent replies through the API
- [ ] Show on each automatic change which rule caused it (optional)
- [ ] Wire the replay bar to post real events, so the board changes by itself in the demo

## Submission

- [ ] Fourth partner technology: connect Aikido, fix the findings, add the result to the README
- [ ] Rewrite the README: what it is, architecture, setup, tools and APIs used
- [ ] Add a licence
- [ ] Make the repository public
- [ ] Record the 2-minute video

## Partner technologies

- [x] Gradium (voice)
- [x] ClickHouse (data, events, detectors)
- [x] Gemini (voice agent, classification, drafts)
- [ ] Aikido (security scan)
- [ ] Tavily (optional: real outage check for the internet case)
