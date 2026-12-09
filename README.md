# Power Grid Fault Locator: Government and Client Control Room

CA4 Data Structures (DBTE 7544), extension of the existing project.
Your original CLO 1-5 code (`grid_fault.py`) and your Streamlit dashboard (`dashboard.py`) are included and NOT modified.
Everything new sits on top of them.

## Run it (Windows)

1. Install Python 3.9 or newer.
2. Double-click `run.bat` (or in a terminal: `pip install -r requirements.txt` then `streamlit run app.py`).
3. The browser opens at http://localhost:8501.

No API key and no account is needed for any part of the demo.

## What sir asked for, and how it is done

| Requirement | How it works here |
|---|---|
| Fault happens, notification goes to the government side | Control room creates a fault, the engine finds the outage (DFS, BFS), an ALERT is created and pushed to the Government portal by email, SMS and Telegram |
| Authorised person sends a message | Officer logs in (ID + PIN), reviews the alert, edits the message, presses "Approve and dispatch crew". Only an authorised role can approve |
| Message displayed on the client side | Client portal shows "Message from the authorised officer" with name, ID and time |
| Online live map with the vehicle location | Street map (Leaflet + OpenStreetMap, no key) with the repair truck moving along the real route, live ETA. There is also an offline schematic map |
| Email and phone number integration | See "Email and phone" below |

## Open three browser tabs (they share one live system)

1. Control room: plays the grid and creates faults.
2. Government portal: login `GOV001` / PIN `4321` (can approve). `GOV002` / PIN `1111` is an observer who cannot dispatch.
3. Client portal: choose meter `1021` (or any 1000-1042). It updates by itself every 2 seconds.

You can also open a role directly: `http://localhost:8501/?role=gov`, `?role=client&meter=1021`, `?role=lab`.

## 5 minute demo script

1. Control room: inject line `T1-N1`. Show the engine log: DFS finds 470 customers, BFS rejects N1-S1 (capacity 300) and picks N3-S2.
2. Government tab: the alert is already there with a hospital priority tag. Show the SMS on the mock phone and the email in the inbox.
3. Press "Approve and dispatch crew". Show the route, the distance and the Dijkstra ETA.
4. Client tab: officer message appears, the truck moves on the map, SMS and email arrive. Scan the QR code with a phone (same Wi-Fi).
5. Control room: press "Fast-forward crews" (or wait), then on the government tab press "Confirm repair complete". Switches are restored.
6. Control room, Reliability tab: SAIDI and CAIDI now use real crew travel time instead of the fixed 120 minutes.
7. Data structures lab: heap, hash table, queue, trie, audit chain. Press the tamper button to show the chain break.

To show the priority queue, inject a small south fault first (for example line `T2-S1`), then a hospital fault (line `N1-N2`). The hospital alert jumps to the top.

## New data structures and algorithms (extensions, CLO tags are suggestions)

| New concept | Where it is used | Related CLO |
|---|---|---|
| Binary min-heap (priority queue) | Government triage queue, hospital first, then biggest outage | CLO2, CLO3 |
| Dijkstra shortest path (heap) | Crew route over a weighted road graph, drive time and ETA | CLO5, CLO2 |
| Hash table (separate chaining, resize) | Officer accounts (salted SHA-256 PIN hashes), customer contacts, alert index | CLO2 |
| Linked FIFO queue | Notification outbox: oldest message is delivered first | CLO4 |
| Trie (prefix tree) | Client finds an area by typing the first letters | CLO5 |
| Hash-chained linked list | Tamper-evident audit log of every login, alert and approval | CLO4 |
| BST (existing) | Client portal looks up the meter ID | CLO5 |
| Existing linked lists | Outage history, switching undo/redo and crew rotation still drive the engine | CLO4 |

Complexity table for the new structures is on the lab page. Add a slide: "BFS reroutes power by hops, Dijkstra routes the truck by kilometres".

## Email and phone

Works with no setup:
- Email: every email is saved as a real `.eml` file in `outbox/emails/` and shown in the in-app inbox.
- SMS: shown on a mock phone screen, plus a button that opens the SMS app on a real phone with the text filled in.
- WhatsApp: button that opens WhatsApp (click-to-chat link) with the message filled in. No API.
- QR code: opens the live tracking page on a phone. The phone must be on the same Wi-Fi as the laptop (allow Python through the Windows firewall when asked).

For REAL delivery, copy `settings.example.json` to `settings.json` and fill it in:
- Email: set `smtp.enabled` to true. For Gmail create an App Password (needs 2-step verification) and put it in `app_password`. Put your own address in `gov_contact.email` and `client_contact.email`.
- Telegram: create a free bot with @BotFather, put the token in `telegram.bot_token`, send your bot a message, and put your chat id in `gov_contact.telegram_chat_id`.
- SMS: a Twilio trial account works (`twilio` block).
Real messages are only sent to the contacts you put in `settings.json`. Everyone else stays on the demo channels. Do not share `settings.json`.

## Files

```
app.py            Streamlit app (roles, auto refresh)
hub.py            shared brain: alerts, dispatch, notifications, reliability
ds_extra.py       heap, hash table, FIFO queue, trie, audit chain
geo.py            coordinates, road graph, Dijkstra, BFS comparison
maps.py           Leaflet map and offline SVG map
channels.py       email, SMS, Telegram, WhatsApp, QR
view_*.py         the four screens
grid_fault.py     your original engine (unchanged)
dashboard.py      your original dashboard (unchanged): streamlit run dashboard.py
tests.py          python tests.py
```

## Notes and limits

- Map coordinates are fictional positions placed over Dubai. Distances come from them, so the ETA is a simulation (40 km/h), not real traffic.
- Demo speed: by default 1 real second = 20 simulated seconds, adjustable on the control room page.
- The street map needs internet for the tiles. The schematic tab works offline.
- State is kept in memory. "Full restart" or restarting the server clears it.
- If you change code while the server runs, stop it (Ctrl+C) and start again.
