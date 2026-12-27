"""Tell the database who the current request is for, so row-level security can apply.

The setting lasts for one transaction only. A pooled connection therefore never carries
one user's identity into the next request. With no identity set, the policies match nothing.
"""

import uuid

from sqlalchemy import Connection, event, text
from sqlalchemy.orm import Session

# set_config(..., true) is SET LOCAL, but it accepts a bound parameter.
_SET_USER = text("SELECT set_config('app.user_id', :user_id, true)")


def act_as(session: Session, user_id: uuid.UUID) -> None:
    """Use this identity for everything the session does from now on."""
    session.info["user_id"] = user_id
    if session.in_transaction():
        session.execute(_SET_USER, {"user_id": str(user_id)})


@event.listens_for(Session, "after_begin")
def _restore_identity(session: Session, transaction, connection: Connection) -> None:
    # A commit ends the transaction and the setting with it, so set it again on the next one.
    if user_id := session.info.get("user_id"):
        connection.execute(_SET_USER, {"user_id": str(user_id)})
