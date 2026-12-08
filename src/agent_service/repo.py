from dataclasses import asdict, dataclass, replace
from typing import Protocol


@dataclass
class Order:
    order_id: str
    email: str
    status: str  # placed | shipped | delivered | cancelled | partially_refunded | refunded
    eta: str | None        # ISO date
    total: float


class OrderRepo(Protocol):
    async def get(self, order_id: str) -> Order | None: ...
    async def for_email(self, email: str) -> list[Order]: ...
    async def create_refund(self, order_id: str, amount: float, reason: str, approved: bool) -> str: ...
    async def list_pending_refunds(self) -> list[dict]: ...
    async def approve_refund(self, refund_id: str) -> bool: ...

class InMemoryRepo:
    """Used by tests and local demos. Same interface as PostgresRepo."""

    def __init__(self, orders: list[Order]):
        self.orders = {o.order_id: replace(o) for o in orders}   # own copies: don't mutate seed data
        self.refunds: list[dict] = []

    async def get(self, order_id: str) -> Order | None:
        return self.orders.get(order_id)

    async def for_email(self, email: str) -> list[Order]:
        return [o for o in self.orders.values() if o.email == email.strip().lower()]

    async def create_refund(
        self, order_id: str, amount: float, reason: str, approved: bool) -> str:
        order = self.orders.get(order_id)

        if order is None:
            raise ValueError(f"Order {order_id} not found.")

        if order.status == "refunded":
            raise ValueError(f"Order {order_id} has already been fully refunded.")

        pending = any(
            r["order_id"] == order_id
            and r["status"] == "pending_approval"
            for r in self.refunds
        )

        if pending:
            raise ValueError(f"Order {order_id} already has a pending refund.")

        completed_amount = sum(
            r["amount"]
            for r in self.refunds
            if r["order_id"] == order_id and r["status"] == "done"
        )

        remaining = round(order.total - completed_amount, 2)

        if amount > remaining:
            raise ValueError(
                f"Refund exceeds the remaining refundable amount: {remaining}."
            )

        refund_id = f"R{len(self.refunds) + 1:04d}"

        self.refunds.append({
            "id": refund_id,
            "order_id": order_id,
            "amount": amount,
            "reason": reason,
            "status": "done" if approved else "pending_approval",
        })

        if approved:
            new_total = completed_amount + amount
            order.status = (
                "refunded"
                if new_total >= order.total
                else "partially_refunded"
            )

        return refund_id
    async def list_pending_refunds(self) -> list[dict]:
        return [
            refund.copy()
            for refund in self.refunds
            if refund["status"] == "pending_approval"
        ]
    async def approve_refund(self, refund_id: str) -> bool:
        for refund in self.refunds:
            if refund["id"] == refund_id:
                if refund["status"] != "pending_approval":
                    return False

                order = self.orders.get(refund["order_id"])

                if order is None:
                    return False

                completed_amount = sum(
                    r["amount"]
                    for r in self.refunds
                    if r["order_id"] == refund["order_id"]
                    and r["status"] == "done"
                )

                if completed_amount + refund["amount"] > order.total:
                    return False

                refund["status"] = "done"

                new_total = completed_amount + refund["amount"]

                order.status = (
                    "refunded"
                    if new_total >= order.total
                    else "partially_refunded"
                )

                return True

        return False

class PostgresRepo:
    def __init__(self, pool):          # an asyncpg connection pool
        self.pool = pool

    async def get(self, order_id: str) -> Order | None:
        row = await self.pool.fetchrow(
            "SELECT order_id, email, status, eta::text AS eta, total::float8 AS total "
            "FROM orders WHERE order_id = $1", order_id)
        return Order(**dict(row)) if row else None

    async def for_email(self, email: str) -> list[Order]:
        rows = await self.pool.fetch(
            "SELECT order_id, email, status, eta::text AS eta, total::float8 AS total "
            "FROM orders WHERE email = $1 ORDER BY order_id DESC LIMIT 10", email.strip().lower())
        return [Order(**dict(r)) for r in rows]

    async def create_refund(
        self, order_id: str, amount: float, reason: str, approved: bool
    ) -> str:
        async with self.pool.acquire() as conn, conn.transaction():
            order = await conn.fetchrow(
                """
                    SELECT total, status
                    FROM orders
                    WHERE order_id = $1
                    FOR UPDATE
                    """,
                order_id,
            )

            if order is None:
                raise ValueError(f"Order {order_id} not found.")

            if order["status"] == "refunded":
                raise ValueError("This order has already been refunded.")

            pending = await conn.fetchval(
                """
                    SELECT EXISTS(
                        SELECT 1 FROM refunds
                        WHERE order_id = $1
                        AND status = 'pending_approval'
                    )
                    """,
                order_id,
            )

            if pending:
                raise ValueError("This order already has a pending refund.")

            completed = await conn.fetchval(
                """
                    SELECT COALESCE(SUM(amount), 0)
                    FROM refunds
                    WHERE order_id = $1 AND status = 'done'
                    """,
                order_id,
            )

            remaining = round(float(order["total"]) - float(completed), 2)

            if amount <= 0 or amount > remaining:
                raise ValueError(
                    f"Refund exceeds remaining refundable amount: {remaining}."
                )

            status = "done" if approved else "pending_approval"

            refund_id = await conn.fetchval(
                """
                    INSERT INTO refunds (order_id, amount, reason, status)
                    VALUES ($1, $2, $3, $4)
                    RETURNING 'R' || lpad(id::text, 4, '0')
                    """,
                order_id,
                amount,
                reason,
                status,
            )

            if approved:
                new_total = float(completed) + amount

                new_status = (
                    "refunded"
                    if new_total >= float(order["total"])
                    else "partially_refunded"
                )

                await conn.execute(
                    """
                        UPDATE orders
                        SET status = $1
                        WHERE order_id = $2
                        """,
                    new_status,
                    order_id,
                )

            return refund_id
    async def list_pending_refunds(self) -> list[dict]:
        rows = await self.pool.fetch(
            """
            SELECT
            'R' || lpad(id::text, 4, '0') AS id,
            order_id,
            amount,
            reason,
            status
            FROM refunds
            WHERE status = 'pending_approval'
            ORDER BY id
            """
        )
        return [dict(row) for row in rows]
    
    async def approve_refund(self, refund_id: str) -> bool:
        numeric_id = refund_id.removeprefix("R")

        if not numeric_id.isdigit():
            return False

        async with self.pool.acquire() as conn, conn.transaction():
            refund = await conn.fetchrow(
                """
                    SELECT id, order_id, amount, status
                    FROM refunds
                    WHERE id = $1
                    FOR UPDATE
                    """,
                int(numeric_id),
            )

            if refund is None or refund["status"] != "pending_approval":
                return False

            order = await conn.fetchrow(
                """
                    SELECT total
                    FROM orders
                    WHERE order_id = $1
                    FOR UPDATE
                    """,
                refund["order_id"],
            )

            if order is None:
                return False

            completed = await conn.fetchval(
                """
                    SELECT COALESCE(SUM(amount), 0)
                    FROM refunds
                    WHERE order_id = $1 AND status = 'done'
                    """,
                refund["order_id"],
            )

            new_total = float(completed) + float(refund["amount"])

            if new_total > float(order["total"]):
                return False

            await conn.execute(
                """
                    UPDATE refunds
                    SET status = 'done'
                    WHERE id = $1
                    """,
                int(numeric_id),
            )

            new_status = (
                "refunded"
                if new_total >= float(order["total"])
                else "partially_refunded"
            )

            await conn.execute(
                """
                    UPDATE orders
                    SET status = $1
                    WHERE order_id = $2
                    """,
                new_status,
                refund["order_id"],
            )

            return True
    
SEED_ORDERS = [
    Order("1042", "sam@example.com", "shipped", "2026-12-02", 59.0),
    Order("1043", "sam@example.com", "placed", "2026-12-09", 240.0),
    Order("1050", "lee@example.com", "delivered", "2026-11-20", 18.5),
]


def order_to_dict(o: Order) -> dict:
    d = asdict(o)
    d.pop("email")                     # don't send personal data to the model unless needed
    return d