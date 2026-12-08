CREATE TABLE IF NOT EXISTS orders (
  order_id text PRIMARY KEY,
  email    text NOT NULL,
  status   text NOT NULL CHECK (status IN ('placed', 'shipped', 'delivered', 'cancelled', 'partially_refunded', 'refunded')),
  eta      date,
  total    numeric(10, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS refunds (
  id         bigserial PRIMARY KEY,
  order_id   text NOT NULL REFERENCES orders(order_id),
  amount     numeric(10, 2) NOT NULL CHECK (amount > 0),
  reason     text NOT NULL,
  status     text NOT NULL CHECK (status IN ('pending_approval', 'done', 'cancelled')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Only one pending refund per order, enforced by the database too.
CREATE UNIQUE INDEX IF NOT EXISTS refunds_one_pending_per_order
  ON refunds (order_id) WHERE status = 'pending_approval';

INSERT INTO orders VALUES
  ('1042', 'sam@example.com', 'shipped',   '2026-12-02',  59.00),
  ('1043', 'sam@example.com', 'placed',    '2026-12-09', 240.00),
  ('1050', 'lee@example.com', 'delivered', '2026-11-20',  18.50)
ON CONFLICT DO NOTHING;