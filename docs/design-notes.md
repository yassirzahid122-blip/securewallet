# Design notes

Three decisions carry most of SecureWallet's correctness. Each section says what the
problem is, what the code does, what it costs, and which test proves it.

## 1. Why a double-entry ledger

**The problem.** The obvious design stores a `balance` column and runs
`UPDATE wallets SET balance = balance - 100`. Then the balance is the only record of
what happened: a bug, a crash between two updates or a bad manual fix changes money,
and nothing shows where it went.

**What SecureWallet does.**

- **No balance column.** A wallet's balance is the sum of its rows in
  `ledger_entries` ([`balance`](../app/repositories/wallets.py)).
- **Two entries per movement.** Every movement writes one transfer row and exactly two
  entries, `-amount` from the sender and `+amount` to the receiver. They always sum to 0.
  Only one function writes entries: [`record_movement`](../app/services/ledger.py).
- **Deposits come from a system wallet.** That wallet's balance is allowed to go
  negative. So across all wallets, including the system one, the ledger always sums to 0.
- **Rows are never changed.** A PostgreSQL trigger refuses any `UPDATE` or `DELETE` on
  ledger entries, even from the table's owner. A mistake would be fixed by a new,
  opposite movement, as in accounting.
- **The database checks the basics too.** `CHECK` constraints refuse a zero entry, a
  transfer that isn't positive, and a transfer from a wallet to itself.
- **Amounts are integer centimes.** `0.1 + 0.2` is not `0.3` in floating point; with
  whole centimes, rounding can't create or lose money.

**What it costs.** Every balance is a `SUM` over the wallet's entries. The index
`(wallet_id, id)` keeps that fast at this size. A wallet with millions of entries
would need a periodic snapshot, so the sum only covers the entries made after it.

**Proof.** `test_ledger_always_sums_to_total_deposited` runs random transfers and
checks the totals. The k6 load test checks that the money in the system is unchanged
after 500 transfers fired at once.

## 2. Why idempotency keys

**The problem.** A phone sends "pay 100 MAD", the server pays, and the connection
drops before the answer arrives. The app can't tell whether the payment happened, so it
retries. Without protection, Sara gets paid twice.

**What SecureWallet does** ([app/api/idempotency.py](../app/api/idempotency.py)):

1. **The client sends a key.** Every money request (deposit or transfer) needs an
   `Idempotency-Key` header, a UUID the client picks once per payment and resends on
   every retry. A request without a valid one gets 422.
2. **A repeat gets the saved answer.** If the key was already used by this user for the
   same request, the saved answer is returned and no money moves.
3. **The key is saved with the payment.** It is saved in the same database transaction
   as the transfer, just before commit. Both are saved or neither is, so a crash can't
   leave a payment without its key, or a key without its payment.
4. **Two copies at the same moment.** Both requests can pass step 2 before either has
   committed. A unique index on `(user_id, key)` lets only one commit. The other is
   rolled back whole, transfer included, and answers with the winner's response.
5. **The same key for a different request is refused** (422). That's a client bug, and
   replaying an unrelated answer would hide it. Keys belong to one user, so they
   can't collide between users.
6. **A refused payment can be retried with the same key.** Only successful payments
   save their key, so after a 409 (not enough money) the retry runs for real.

**What it costs.** One extra row per payment. Keys are kept forever for now; a real
service would delete keys older than, say, 24 hours with a scheduled job.

**Proof.** `test_same_key_sent_20_times_at_once_pays_once` sends 20 copies at the same
moment to a real server: one payment, 20 identical answers. The rest of the rules are in
[tests/integration/test_idempotency.py](../tests/integration/test_idempotency.py).

## 3. How the locks avoid double spending and deadlocks

**The problem, part 1: double spending.** Ali has 100 MAD and sends two payments of
80 MAD at the same moment. Both read "100 MAD", both decide there's enough, and both
pay. That's a check-then-act race.

**The fix.** A transfer locks both wallet rows with `SELECT ... FOR UPDATE` before
checking anything ([`lock`](../app/repositories/wallets.py)). The second transfer waits
until the first commits, then reads the new balance, 20 MAD, and is refused. The
checks (status, currency, balance) and the writes all happen under the lock, in one
transaction ([`transfer`](../app/services/transfers.py)).

**The problem, part 2: deadlock.** Ali pays Sara while Sara pays Ali. If each
transfer locks the sender first, the first holds Ali's wallet and waits for Sara's, and
the second holds Sara's and waits for Ali's. Neither can finish. PostgreSQL notices
after a second and kills one of them with an error.

**The fix.** Every transfer locks its two wallets in the same order: **lowest id
first**, whoever is sending. Both transfers try to lock the lower id first, so one gets
it and the other waits before holding anything. A cycle of waiting can't form.

**Details that matter.**

- **Locks are released at commit or rollback,** never in between. Any error before the
  commit rolls back, which releases them.
- **Fresh data after the lock.** The locked rows are reloaded (`populate_existing`), so
  the checks see the data as it is now, not a copy cached before the wait.
- **Deposits lock only the user's wallet.** Locking the system wallet too would put
  every deposit in the app in one queue, and its balance is never checked anyway.
- **Fraud rules run after the commit,** in their own transaction, so a slow rule never
  holds a wallet lock.

**What it costs.** Payments from the same wallet run one at a time. Payments between
different wallets don't wait for each other. The load test reached 117 transfer
requests per second on a laptop, with 50 wallets.

**Proof.** `test_200_transfers_at_once_from_one_wallet_never_overdraw` and
`test_opposite_transfers_at_once_do_not_deadlock` (200 transfers, half each way, no
errors).
