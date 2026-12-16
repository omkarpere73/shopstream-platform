-- OLTP source schema for the CDC path (ticket #102).
-- Two tables only (ADR-009). Addresses live in customers: there is no addresses table.
-- Every table has a primary key, which Datastream needs to apply updates and deletes.
-- applied_at is the real database time of the last write. It is how the CDC latency (goal G3)
-- is measured, because created_at and updated_at come from the simulated clock.

CREATE TABLE IF NOT EXISTS customers (
    customer_id bigint PRIMARY KEY,
    full_name   text NOT NULL,
    email       text NOT NULL,
    phone       text NOT NULL,
    address     text NOT NULL,
    city        text NOT NULL,
    state       text NOT NULL,
    created_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS orders (
    order_id     bigint PRIMARY KEY,
    customer_id  bigint NOT NULL REFERENCES customers (customer_id),
    status       text NOT NULL
        CHECK (status IN ('placed', 'paid', 'shipped', 'delivered', 'refunded')),
    total_amount numeric(12, 2) NOT NULL,
    created_at   timestamptz NOT NULL,
    updated_at   timestamptz NOT NULL,
    applied_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);
