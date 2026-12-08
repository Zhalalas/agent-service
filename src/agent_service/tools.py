from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field, field_validator

from agent_service.repo import OrderRepo, order_to_dict

SearchFn = Callable[[str, int], Awaitable[list[dict]]]


@dataclass
class ToolContext:
    repo: OrderRepo
    search: SearchFn | None = None
    refund_auto_limit: float = 100.0


@dataclass
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    fn: Callable[[Any, ToolContext], Awaitable[dict]]

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": self.args.model_json_schema()}}


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, args: type[BaseModel]):
    """Decorator: register an async function as a tool the model can call."""
    def register(fn):
        REGISTRY[name] = Tool(name, description, args, fn)
        return fn
    return register


class OrderIdArgs(BaseModel):
    order_id: str = Field(description="Order number, digits only, e.g. 1042")

    @field_validator("order_id")
    @classmethod
    def digits_only(cls, v: str) -> str:
        v = v.strip().lstrip("#").strip()
        if not v.isdigit():
            raise ValueError("order_id must contain digits only, e.g. 1042")
        return v


@tool("get_order", "Look up one order's status, delivery date and total. "
      "Use whenever the customer mentions an order number.", OrderIdArgs)
async def get_order(args: OrderIdArgs, ctx: ToolContext) -> dict:
    order = await ctx.repo.get(args.order_id)

    if order is None:
        return {"error": f"No order {args.order_id}. Ask the customer to check the number."}

    result = order_to_dict(order)

    if order.status == "refunded":
        result["eta"] = None
        result["message"] = "This order has been fully refunded. No delivery is expected."

    elif order.status == "partially_refunded":
        result["message"] = "This order has been partially refunded."

    return result


class EmailArgs(BaseModel):
    email: str = Field(description="The customer's email address")


@tool("find_orders_by_email", "List a customer's recent orders when they don't know the order number.",
      EmailArgs)
async def find_orders_by_email(args: EmailArgs, ctx: ToolContext) -> dict:
    orders = await ctx.repo.for_email(args.email)
    return {"orders": [order_to_dict(o) for o in orders]} if orders else {"orders": [], "note": "no orders found"}


class RefundArgs(OrderIdArgs):
    amount: float = Field(gt=0, description="Amount to refund in the order's currency")
    reason: str = Field(description="Short reason in the customer's words")


@tool("request_refund", "Refund all or part of an order. Refunds above the auto-approval limit "
      "wait for a human; tell the customer that.", RefundArgs)
async def request_refund(args: RefundArgs, ctx: ToolContext) -> dict:
    order = await ctx.repo.get(args.order_id)

    if order is None:
        return {"error": f"No order {args.order_id}."}

    if args.amount > order.total:
        return {
            "error": f"Refund {args.amount} is more than the order total {order.total}."
        }

    approved = args.amount <= ctx.refund_auto_limit

    try:
        refund_id = await ctx.repo.create_refund(
            args.order_id,
            args.amount,
            args.reason,
            approved,
        )
    except ValueError as exc:
        return {"error": str(exc)}

    return {
        "refund_id": refund_id,
        "status": "refunded" if approved else "pending_human_approval",
        "order_id": args.order_id,
    }

class SearchArgs(BaseModel):
    query: str = Field(description="What to look up, as a standalone question")


@tool("search_help_center", "Search help-center articles about policies, shipping, returns and accounts. "
      "Cite the article ids you use like [doc-3].", SearchArgs)
async def search_help_center(args: SearchArgs, ctx: ToolContext) -> dict:
    if ctx.search is None:
        return {"error": "Help-center search is unavailable right now."}
    return {"results": await ctx.search(args.query, 4)}


class EscalateArgs(BaseModel):
    summary: str = Field(description="One-paragraph summary for the human agent")


@tool("escalate_to_human", "Hand the conversation to a human when you can't help, "
      "or when the customer asks for a person.", EscalateArgs)
async def escalate_to_human(args: EscalateArgs, ctx: ToolContext) -> dict:
    return {"status": "escalated", "message": "A human agent will reply within 1 business day."}