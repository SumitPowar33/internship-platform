"""Web Push to installed phones and browsers (free, VAPID keys, no paid service).

A notification row is the source of truth; push is a best-effort extra. Pushes go out only
after the database commit (so nothing is pushed for work that was rolled back), on a small
thread pool so requests never wait on the push services. Subscriptions are accepted only for
the browsers' real push services, so the server never posts to an address a user typed in.
Gone subscriptions (404/410) are deleted.
"""

import base64
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import PushSubscription

log = logging.getLogger(__name__)
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com",
              ".push.apple.com", ".notify.windows.com", "push.services.mozilla.com")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="webpush")


def enabled() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key)


def allowed_endpoint(url: str) -> bool:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password or (u.port not in (None, 443)):
        return False
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


def _send(subs: list[tuple[int, str, str, str]], payload: str) -> None:
    from pywebpush import WebPushException, webpush

    s = get_settings()
    gone = []
    for sid, endpoint, p256dh, auth in subs:
        try:
            webpush({"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, payload,
                    vapid_private_key=s.vapid_private_key, vapid_claims={"sub": s.vapid_subject}, timeout=10)
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                gone.append(sid)
            else:
                log.warning("push failed: %s", exc)
        except Exception as exc:  # network trouble must never break anything
            log.warning("push failed: %s", exc)
    if gone:
        with SessionLocal() as db:
            db.execute(delete(PushSubscription).where(PushSubscription.id.in_(gone)))
            db.commit()


def queue(db: Session, user_ids: list[int], title: str, body: str = "", link: str = "") -> None:
    """Send a push to these users once the current transaction commits."""
    if not enabled() or not user_ids:
        return
    subs = [tuple(r) for r in db.execute(
        select(PushSubscription.id, PushSubscription.endpoint, PushSubscription.p256dh, PushSubscription.auth)
        .where(PushSubscription.user_id.in_(user_ids))
    ).all()]
    if not subs:
        return
    payload = json.dumps({"title": title[:120], "body": body[:240], "link": link if link.startswith("/") else "/"})

    def after_commit(_session):
        _pool.submit(_send, subs, payload)

    event.listen(db, "after_commit", after_commit, once=True)


def generate_keys() -> tuple[str, str]:
    """(public, private) VAPID keys in the base64url form browsers and pywebpush expect."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw_priv = key.private_numbers().private_value.to_bytes(32, "big")
    raw_pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return b64(raw_pub), b64(raw_priv)


if __name__ == "__main__":  # pragma: no cover
    pub, priv = generate_keys()
    print(f"VAPID_PUBLIC_KEY={pub}\nVAPID_PRIVATE_KEY={priv}")
