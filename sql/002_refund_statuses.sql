-- For databases created with the original 001 schema. Safe to run more than once.

-- Allow refund statuses on orders.
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_status_check;
ALTER TABLE orders ADD CONSTRAINT orders_status_check
  CHECK (status IN ('placed', 'shipped', 'delivered', 'cancelled', 'partially_refunded', 'refunded'));

-- Refund statuses: 'cancelled' retires a pending refund without deleting the record.
ALTER TABLE refunds DROP CONSTRAINT IF EXISTS refunds_status_check;
ALTER TABLE refunds ADD CONSTRAINT refunds_status_check
  CHECK (status IN ('pending_approval', 'done', 'cancelled'));

-- Only one pending refund per order, enforced by the database too.
-- (If this fails, cancel the extra pending refunds first:
--  UPDATE refunds SET status = 'cancelled' WHERE id = <id>;)
CREATE UNIQUE INDEX IF NOT EXISTS refunds_one_pending_per_order
  ON refunds (order_id) WHERE status = 'pending_approval';
