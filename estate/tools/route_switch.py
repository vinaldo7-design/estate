"""switch_route: Alfred moves himself between the Claude plan and the API.

Only when Vinay asks. Going back to the plan is free, so Alfred switches
straight away. Going to the API costs money, so the first call (without
`confirmed`) changes nothing and returns the cost warning for Alfred to put
to Vinay; Alfred calls again with `confirmed` only after Vinay says yes.
The work is done by integrations.switch_route, shared with the dashboard.
"""

from __future__ import annotations

from estate.tools.registry import Tool

DESCRIPTION = (
    "Switch which route your turns run on: 'plan' (Vinay's Claude subscription, "
    "already paid for) or 'api' (billed per token to his API key). Call this ONLY "
    "when Vinay asks in his latest message; never on your own initiative. For 'api', "
    "call first without confirmed, tell Vinay the cost warning it returns, and call "
    "again with confirmed=true only after he says yes. Applies from the next message.")


def make_tool() -> Tool:
    def switch_route(route: str = "", confirmed: bool = False) -> str:
        from estate import integrations  # noqa: PLC0415 -- heavy import, only when used

        _, message = integrations.switch_route(route, confirmed=bool(confirmed))
        return message

    return Tool(
        name="switch_route",
        description=DESCRIPTION,
        input_schema={
            "type": "object",
            "properties": {
                "route": {"type": "string", "enum": ["plan", "api"]},
                "confirmed": {"type": "boolean",
                              "description": "true only after Vinay said yes to the API cost"},
            },
            "required": ["route"],
        },
        fn=switch_route,
    )


MODEL_DESCRIPTION = (
    "List the models you can run on now (no model), or switch to one when Vinay "
    "names it, such as 'use haiku'; a short name is matched to the list. The switch "
    "applies from the next message, and his choice wins over model routing until "
    "he says 'auto': call it with model 'auto' to hand the choice back. Only switch "
    "when Vinay asks.")


def make_model_tool() -> Tool:
    def choose_model(model: str = "") -> str:
        from estate import integrations  # noqa: PLC0415 -- heavy import, only when used

        _, message = integrations.switch_model(model)
        return message

    return Tool(
        name="choose_model",
        description=MODEL_DESCRIPTION,
        input_schema={"type": "object",
                      "properties": {"model": {"type": "string",
                                               "description": "a model id or short name; empty to list"}}},
        fn=choose_model,
    )
