# Execution lifecycle and adapter contract

## Important boundary

The repository does not include the official Yubi evaluator specification. The
following is the project's **canonical normalized event contract**, not a
claim that the external platform uses identical field names or semantics.
Map the official schema to this contract only after inspecting the official
instructions. Do not enable outbound cancels until the evaluator confirms the
response shape.

## Order state machine

An order moves through these states:

```text
pending_ack -> open -> partially_filled -> filled
      |          |              |
      +--------> rejected       +----> cancel_pending -> cancelled
                                 \\                    -> open (cancel rejected)
```

The implementation guards invalid transitions, negative remaining quantities,
overfills, unknown order IDs, and duplicate execution IDs. Terminal orders are
not eligible for subsequent fills. `OrderManager.clean()` removes terminal
orders while retaining live and cancel-pending orders.

## Canonical inbound JSON examples

### Order acknowledgement

```json
{"type":"order_ack","timestamp":10,"order_id":"venue-order-1","status":"open","side":"buy","price":100.0,"size":10}
```

An acknowledgement for an order not previously registered must include `side`,
`price`, and `size` (or `order_size`) so the order can be tracked without
inventing missing information. Rejections use `status: "rejected"` or
`accepted: false`.

### Fill

```json
{"type":"fill","timestamp":11,"order_id":"venue-order-1","fill_id":"execution-1","side":"buy","price":100.0,"quantity":3,"fee":0.01,"remaining":7}
```

`fill_id` (or `execution_id`) should be a unique venue execution identifier.
If it is absent, the agent uses a best-effort key built from order ID, event
timestamp, side, quantity, and price. Two legitimate identical fills sharing
all those values could be mistaken for a duplicate; a unique fill ID is
strongly preferred. For an externally created order's first fill, `remaining`
or `order_size` / `original_size` should be supplied if it is a partial fill.

A fill with an unknown order ID is accepted only when the event identifies the
side. Without a side, the fill is rejected rather than guessed.

### Cancellation acknowledgement

```json
{"type":"cancel","timestamp":12,"order_id":"venue-order-1","status":"cancelled"}
```

In this project's canonical model, inbound `type: "cancel"` is a cancellation
acknowledgement. `accepted: false` or a rejected/open status means the order
remains active. Confirm that this interpretation matches the official Yubi
protocol before connecting it to the platform.

## Outbound cancellation

Individual cancel actions are implemented as:

```json
{"action":"cancel","timestamp":12,"order_id":"venue-order-1"}
```

They are disabled by default. To enable the adapter's canonical cancel output
for a local integration test, set:

```powershell
$env:YUBI_EMIT_CANCEL_ACTIONS = "1"
python -m market_maker.main
```

The controller emits at most one individual cancel action per market event
when an acknowledged tracked order is on a side whose desired size has been
blocked. The order moves to `cancel_pending` and is not treated as cancelled
until a cancellation acknowledgement arrives. A failed cancel acknowledgement
returns it to `open` or `partially_filled`.

**Do not enable this setting for official submission until the Yubi response
schema and cancel acknowledgement semantics have been confirmed.** The regular
quote response remains the existing two-sided quote format.

## Account snapshots and reconciliation

`inventory` and `cash` are optional on normalized events. An event that omits
them does not reset internal account state to zero. If either value is present,
that field is reconciled from the external snapshot. When a fill event includes
an authoritative account snapshot, the snapshot is applied after the local fill
accounting and becomes authoritative.

## Local validation

```powershell
python -m pytest tests/ -v
python tools/final_validation.py
```

These checks validate this repository's canonical event model and JSON-lines
process. They do not prove compatibility with the official evaluator.
