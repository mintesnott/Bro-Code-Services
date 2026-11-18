from bot.events import TERMINAL, change_message_key, state_key


def test_payment_verified_sends_the_paid_message_once():
    start = state_key("payment_submitted", "pending")
    assert change_message_key(start, "paid", "verified") == "n_paid"
    assert change_message_key(state_key("paid", "verified"), "paid", "verified") is None


def test_review_and_rejection_messages():
    assert change_message_key(state_key("payment_submitted", "pending"), "payment_submitted", "needs_review") == "n_review"
    assert change_message_key(state_key("payment_submitted", "needs_review"), "cancelled", "rejected") == "n_rejected"


def test_ordinary_cancellation_sends_cancelled_message():
    assert change_message_key(
        state_key("pending_payment", None),
        "cancelled",
        None,
    ) == "n_cancelled"


def test_fulfilment_steps():
    paid = state_key("paid", "verified")
    assert change_message_key(paid, "processing", "verified") == "n_processing"
    assert change_message_key(state_key("processing", "verified"), "completed", "verified") == "n_completed"


def test_end_states():
    assert change_message_key(state_key("pending_payment", None), "expired", None) == "n_expired"
    assert change_message_key(state_key("pending_payment", None), "cancelled", None) == "n_cancelled"
    assert change_message_key(state_key("paid", "verified"), "refunded", "verified") == "n_refunded"


def test_a_new_claim_alone_is_not_announced_again():
    assert change_message_key(state_key("pending_payment", None), "payment_submitted", "pending") is None


def test_terminal_states():
    assert TERMINAL == {"completed", "cancelled", "expired", "refunded"}
