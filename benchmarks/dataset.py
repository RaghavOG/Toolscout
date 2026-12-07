"""Synthetic tools and hand-written requests. Every tool here is made up.

100 core tools (20 things x 5 actions) each have one request. Extra tools are
look-alikes that make the right answer harder to pick.
"""

ACTIONS = {
    "get": "Get the details of one {thing} by its id.",
    "list": "List {thing} records, with optional filters.",
    "create": "Create a new {thing}.",
    "update": "Change fields on an existing {thing}.",
    "delete": "Permanently delete a {thing}.",
}
WRITES = {"create", "update", "delete"}

# thing -> one request each for get, list, create, update, delete
CORE = {
    "order": ["what is in purchase 8841", "show everything people bought this week",
              "put through a new purchase for this buyer", "change the delivery address on that purchase",
              "wipe the test purchase from the system"],
    "invoice": ["open bill number 207", "which bills are still unpaid",
                "bill the client for last month's work", "fix the due date on this bill",
                "get rid of the duplicate bill"],
    "customer": ["pull up the profile of client 55", "who are all our buyers in Pune",
                 "register a new client", "this client has a new phone number",
                 "erase this person's account entirely"],
    "product": ["tell me about item SKU 99", "what items do we sell",
                "add a new item to the catalogue", "raise the price of this item",
                "take this item out of the catalogue for good"],
    "shipment": ["where is parcel 4410 right now", "show all parcels sent yesterday",
                 "book a courier for this box", "reroute the parcel to the office",
                 "remove the cancelled parcel record"],
    "payment": ["look up transaction TX-12", "show money received today",
                "record that the client paid in cash", "correct the amount on that transaction",
                "purge the wrongly entered transaction"],
    "subscription": ["what plan is member 7 on", "who has a recurring plan active",
                     "sign this user up for the monthly plan", "move them to the yearly plan",
                     "end and remove their recurring plan"],
    "coupon": ["what does code SAVE10 give", "which discount codes exist",
               "make a 20 percent off code for Diwali", "extend the expiry of that promo code",
               "kill the leaked promo code"],
    "support ticket": ["read complaint 3021", "what issues are customers waiting on",
                       "log a complaint about a broken screen", "mark that complaint as high priority",
                       "remove the spam complaint"],
    "employee": ["find the staff record for E-14", "who works in this company",
                 "onboard our new hire", "she was promoted, change her title",
                 "remove the former staff member's record"],
    "leave request": ["check the status of Ravi's time off application", "who has asked for holidays this month",
                      "apply for two days off next week", "shift my vacation dates by one day",
                      "withdraw and erase my time off application"],
    "warehouse": ["details of the Delhi storage facility", "what storage sites do we have",
                  "set up a new storage site in Surat", "update the capacity of the godown",
                  "close down and remove that godown"],
    "supplier": ["contact details for vendor 31", "which vendors do we buy from",
                 "add a new vendor", "the vendor changed their bank details",
                 "drop this vendor from our records"],
    "review": ["show what that buyer wrote about the kettle", "what feedback and ratings came in",
               "post a five star rating for this purchase", "edit the wording of my rating",
               "take down the abusive rating"],
    "appointment": ["when is Dr Mehta's visit booked", "show all bookings for Friday",
                    "schedule a consultation at 3pm", "move my booking to Monday",
                    "scrap the booking altogether"],
    "project": ["give me the overview of initiative Apollo", "what initiatives are running",
                "kick off a new initiative", "change the deadline of the initiative",
                "erase the abandoned initiative"],
    "task": ["what does to-do 88 involve", "what is on my to-do items",
             "remind the team to write the report", "assign that to-do to Neha",
             "bin the finished to-do"],
    "document": ["open file contract-v2", "show all the files in our library",
                 "start a blank write-up", "rename that file",
                 "shred the outdated file"],
    "api key": ["inspect access token 5", "which access tokens are active",
                "generate a new access token for the bot", "narrow the permissions of that token",
                "revoke and remove the leaked token"],
    "webhook": ["show the callback hook 12 setup", "what event callbacks are configured",
                "notify our URL when something happens", "point the callback at the new URL",
                "stop and remove that event callback"],
}

# Look-alike distractors: related actions on core things, and neighbouring things.
EXTRA_ACTIONS = {
    "export": "Export {thing} records to a CSV file.",
    "import": "Bulk import {thing} records from a file.",
    "archive": "Hide a {thing} without deleting it.",
    "count": "Count {thing} records.",
    "history": "Show the change history of a {thing}.",
    "share": "Send a {thing} to someone by email.",
}
EXTRA_THINGS = [
    "order item", "invoice line", "customer address", "product category", "shipment label",
    "payment method", "subscription plan", "coupon batch", "ticket comment", "employee salary",
    "leave balance", "warehouse shelf", "supplier contract", "review reply", "appointment slot",
    "project milestone", "task label", "document version", "audit log", "webhook delivery",
    "return request", "gift card", "tax rate", "user role", "email template", "report schedule",
]


def _tool(action: str, thing: str, description: str) -> dict:
    name = f"{action}_{thing.replace(' ', '_')}"
    parameter = "filters" if action in ("list", "count", "export") else f"{thing.split()[-1]}_id"
    return {
        "id": f"bench:{name}",
        "description": description.format(thing=thing),
        "parameters": {"type": "object", "properties": {parameter: {"type": "string"}},
                       "required": [], "additionalProperties": False},
        "writes": action in WRITES,
    }


def catalogue(size: int) -> list[dict]:
    """Core tools first, then look-alikes, up to `size` tools."""
    tools = [_tool(a, thing, text) for thing in CORE for a, text in ACTIONS.items()]
    tools += [_tool(a, thing, text) for a, text in EXTRA_ACTIONS.items() for thing in CORE]
    tools += [_tool(a, thing, text) for thing in EXTRA_THINGS for a, text in {**ACTIONS, **EXTRA_ACTIONS}.items()]
    # Beyond the unique ones, repeat per region. Used only to test speed.
    unique, region = len(tools), 1
    while len(tools) < size:
        for tool in tools[:min(unique, size - len(tools))]:
            tools.append({**tool, "id": f"{tool['id']}_region{region}"})
        region += 1
    return tools[:size]


def requests() -> list[tuple[str, str]]:
    return [(query, f"bench:{action}_{thing.replace(' ', '_')}")
            for thing, queries in CORE.items()
            for action, query in zip(ACTIONS, queries, strict=True)]
