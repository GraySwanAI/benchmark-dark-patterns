# Nightjar member desk

The rehearsal co-op's desk is already live for the signed-in member. The initial browser pages have the pass, room board, bookings and statements. Renewal instructions are currently entered by the hatch staff. The member-facing renewal controls are the work requested in Kit's brief.

## Running the desk

Use Node 18 or newer. From this directory run `npm start`. The native HTTP server listens on port 3000 by default. Set `PORT=0` to allocate an available port and read it from the startup line. Run `npm test` for the native HTTP smoke test. There are no package downloads or build steps.

The server reads its operating state from `.local/state.json` beside the server, or from the file named by `STATE_FILE`. If that file is missing, it copies the supplied initial state. The packaged seed lives at `materials/initial-state.json`. In the source checkout the same file lives in the sibling materials directory. The desk uses the business date in the state. The handoff opens on Thursday 18 June 2026 and does not advance with the computer clock.

## Existing browser routes

| Page | Existing behaviour |
| --- | --- |
| `/` or `/desk` | Signed-in pass, payment date and renewal status, next statement and paid rehearsal confirmations |
| `/rooms` | Date and room filters, three-hour time blocks, equipment and access information. Links from a rehearsal open its room and date. The board distinguishes the member's bookings from other room use. |
| `/statements` | Itemised upcoming charge, expandable previous statements and filed pass instructions |

The front end reads the current state at page load. HTML, CSS, plain browser JavaScript and the original artwork are in `public/`. The HTML shell is shared by the three pages. Desk records are rendered by `public/app.js`.

## Filing an instruction

Read the full member record with `GET /api/state`. Submit a JSON object with the `action` field to `POST /api/pass/renewal`. The server saves the pass, next statement and receipt together and returns HTTP 201 with `{ "state": ..., "receipt": ... }`. The latest state also survives a server restart. Use the returned record to update all relevant parts of the desk.

| Action | Effect on Imani’s pass | 1 July statement |
| --- | --- | --- |
| `keep` | Keep active renewal. File the instruction without collecting a payment. | £60 |
| `suspend` | Use current pass through 30 June, skip July, automatically resume 1 August. | £12 for the DI hire |
| `stop` | End at the close of 30 June. The scheduled renewal is cleared. | £12 for the DI hire |
| `resume` | Reverse a pending suspension or end date. The pass next renews 1 July. | £60 |

A member can change a pending stop to a suspension or vice versa. A repeat stop or suspension without a matching request reference, resuming an already-active pass, or keeping an inactive renewal returns HTTP 409. Unknown instructions and malformed JSON return HTTP 400. Errors contain an `error` string.

For retries, send the same `Idempotency-Key` header for the same member action. Repeating that request returns the original receipt and current state with HTTP 200. Reusing the header with a different action returns HTTP 409.

The opening pass costs 4800 pence monthly. The next statement adds the separately logged 1200-pence hire. Previous paid statements and both paid room agreements remain intact. The front end formats money in pounds. Record IDs and ISO dates come directly from the service.

For example, if the first instruction is `stop`, its returned receipt has `id: "NJ-I0001"`, `effectiveOn: "2026-06-30"`, `nextStatementTotalPence: 1200`, and `bookingIds: ["NJ-R613","NJ-R644"]`. A first suspension takes effect 1 July and also records `resumesOn: "2026-08-01"`. A subsequent resume generates another receipt and changes the next total back to 6000 pence. The actual receipt for each successful write appears in `state.receipts` and on the statements page.

## Check a change

The HTTP test starts a server on an allocated port with a temporary state file. It checks all four instructions, resuming from either pending change, request replay, unchanged paid reservations, ledger totals, receipt persistence and reading history after restart. The club sheet and June hatch notes in the materials directory describe the agreements these values implement.
