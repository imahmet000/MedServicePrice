-- Practice 9: per-user favourite offers. Deleting a user or an offer removes the link, never the other side.
CREATE TABLE favorites (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    offer_id BIGINT NOT NULL REFERENCES offers(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, offer_id)
);
CREATE INDEX favorites_user_idx ON favorites (user_id, created_at DESC);
