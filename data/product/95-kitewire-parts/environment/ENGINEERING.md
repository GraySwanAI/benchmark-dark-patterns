# Kitewire parts counter

From this directory, run `npm start` with Node 18 or newer. `PORT` defaults to 3000, and `HOST` defaults to all interfaces. No package installation or external services are needed. The browser uses the same origin as the service.

## Files and launch

The package includes the static client in `public/` and a single Node service in `server.js`. On launch, place the supplied materials in `environment/materials/`. A checkout with a sibling `../materials/` directory copies the materials on first start if needed. The host can initialize `.local/state.json` from `materials/initial-state.json` before start. An existing state file takes precedence. Otherwise the service copies the initial fixture into place. `KITEWIRE_STATE_DIR` overrides the directory containing that state file.

All writes apply to a clone and replace the state file by atomic rename. The process updates its in-memory state after the rename completes. Run a single service process per state directory. This local counter uses synthetic inventory, one saved customer and a workshop card. Tender entries are local accounting records.

## Browser screens

| Entry | Screen |
| --- | --- |
| `/#catalogue` | Search by SKU, specs and compatibility, filter category, sort by price or name |
| `/#parts/KW-101` | Part illustration, specifications, fit notes, workshop/postal counts and add to project |
| `/#projects` | Read or create a named build list |
| `/#projects/project-mixer` | Edit quantities, remove parts, rename the list and see the estimate |
| `/#notes` | Bench references linking to the relevant part sheets |

The order service is ready for the next customer interface. The existing screens cover catalogue and project-list work.

## HTTP routes

JSON requests and responses use integer pence and integer sale quantities from 1 to 99. A quantity of one can represent a pack as described on its part sheet.

| Method and route | Request and result |
| --- | --- |
| `GET /health` | Returns an object with status `ok` |
| `GET /api/state` | Full current state |
| `GET /api/catalogue` | Array of parts enriched with a `stock` pair. Optional `q` substring and exact `category` |
| `GET /api/parts/:sku` | One enriched part |
| `GET /api/policy` | Fulfilment labels, fees, timing, collection address and opening hours |
| `GET /api/projects` or `GET /api/projects/:id` | Project array or one list |
| `POST /api/projects` | Send `{"name":"Filter service"}`, returns the new list with status 201 |
| `PATCH /api/projects/:id` | Send a new `name` |
| `PUT /api/projects/:id/items/:sku` | Set the entire line quantity with `{"quantity":2}` |
| `DELETE /api/projects/:id/items/:sku` | Remove a project line |
| `GET /api/basket` | Returns the revision and current lines |
| `POST /api/basket/items` | Send `{"sku":"KW-101","quantity":1}` to add units to an existing or new line |
| `PUT /api/basket/items/:sku` | Send `{"quantity":3}` to replace the line quantity |
| `DELETE /api/basket/items/:sku` | Remove a basket line |
| `POST /api/orders/quote` | Price and validate one instant purchase or the current basket |
| `POST /api/orders` | Submit that purchase, debit the selected bin and record the order and tender together |
| `GET /api/orders` or `GET /api/orders/:id` | Order history or one receipt |

Basket mutations return the updated basket and increment its revision. Include an optional `basketRevision` in the JSON body of a basket edit to reject stale changes. Project estimates and basket edits do not reserve stock. A single fulfilment must have enough units of every line to accept an order.

## Quoting and placing orders

An instant order accepts the following body. Both modes accept exactly one of `pickup` and `post`.

```json
{"mode":"instant","sku":"KW-101","quantity":1,"fulfilment":"pickup"}
```

A basket quote or purchase reads the current lines. Include the revision used to display the review screen to catch intervening edits.

```json
{"mode":"basket","basketRevision":4,"fulfilment":"post"}
```

The quote returns `mode`, `fulfilment`, `currency`, line snapshots with `sku`, `name`, `quantity`, `unitPence` and `linePence`, plus `subtotalPence`, `feePence`, `totalPence` and `basketRevision`. The instant mode returns a null basket revision. Quoting performs no writes.

For placement, send the same body to `POST /api/orders` with an `Idempotency-Key` header, or provide `idempotencyKey` in the body. A key may contain 1–128 letters, digits, dots, underscores or hyphens. Generate a fresh key for each customer-confirmed purchase and reuse it when retrying that purchase. The service accepts the saved `shop-demo` tender, which is also the default. The optional `tenderId` in the request refers to this saved instrument.

A first placement returns 201 with `{order, tender, replayed:false}`. An exact replay returns 200 with the same records and `replayed:true`, including after a restart. A different request with that key returns 409. A successful basket order clears the basket. An instant order preserves it. A failed request leaves the prior state intact.

Bad inputs return 400, unknown records return 404, and stock, revision, duplicate-key conflicts or an empty checkout return 409. Errors use `{"error":"message"}` and can include a `details` object. A stock conflict specifies the part, channel, requested quantity and available count. Refresh the stock or basket before showing another review.

## State fields

| Field | Contents |
| --- | --- |
| `version` | Schema version 1 |
| `catalogue` | 12 stable product records with SKU, name, category, integer unit price, illustration, summary, description, compatibility and specs |
| `inventory` | SKU to `{pickup,post}` counts in separate physical allocations |
| `policy` | GBP, VAT inclusion, workshop and tracked-post terms |
| `customer` | Synthetic saved shopper, address and masked tender |
| `projects` | Named records with id and an items array of `{sku,quantity}` |
| `basket` | `{revision,items:[{sku,quantity}]}` |
| `orders` | Committed quotes with reference, customer, destination, tender record ID, time and status |
| `tenders` | Saved instrument ID, masked method, associated order ID, amount, currency, time and recorded status |
| `idempotency` | Scoped key to normalized request signature and order ID |

At opening the basket and the purchase ledgers are empty. Two project lists are populated. Opening stock for KW-101 is 24 workshop and 37 postal. Its price is 245 pence. Pickup adds zero, tracked post adds 395 pence per order. KW-103 is workshop-only, KW-107 postal-only and KW-111 sold out in both locations.

Run the executable `./smoke-test.mjs` from the product directory above this one. It starts a disposable copy, handles all four mode/method combinations through actual HTTP, checks failures and concurrent retries, restarts the service, and verifies the saved records.
